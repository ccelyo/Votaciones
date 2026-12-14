// API Gateway: enrutamiento REST/JSON, validación de JWT, CORS y límites de tasa.
//
// Es el reverse proxy de aplicación del sistema (escenario de seguridad 2): el único
// intermediario entre los clientes externos (detrás del WAF) y los servicios. Además
// de la allowlist de rutas, revalida cada sesión contra identity (mediación completa)
// y sanea las respuestas para no revelar servicios, hosts ni frameworks internos.

import { randomUUID } from "node:crypto";
import type { IncomingMessage, ServerResponse } from "node:http";
import type { TLSSocket } from "node:tls";

import { CircuitOpenError, createCircuitBreakers, type UpstreamTrace } from "./circuitBreaker.ts";
import type { GatewayConfig } from "./config.ts";
import { createJwksResolver, JwksUnavailableError, JwtError, type Principal, verifyJwt } from "./jwt.ts";
import { readCacheKey, type ReadCache } from "./cache.ts";
import type { RateDecision, RateLimiter } from "./rateLimit.ts";
import { buildUpstreamPath, Router } from "./router.ts";
import { HEALTH_PATHS, type RouteDefinition, ROUTES, type ServiceName } from "./routes.ts";
import { createSessionVerifier, hashToken, SessionRevokedError, SessionUnavailableError } from "./session.ts";

export interface GatewayDeps {
  fetch?: typeof fetch;
  rateLimiter?: RateLimiter;
  readCache?: ReadCache;
  cacheEventsConnected?: () => boolean;
  cacheEventsReady?: () => boolean;
  redisReady?: () => Promise<boolean>;
  /** Transporte hacia las otras réplicas del Gateway (por defecto, `fetch`). */
  peerFetch?: typeof fetch;
  /** ¿La petición viene de otra réplica del Gateway? Por defecto, por el certificado mTLS. */
  isPeer?: (req: IncomingMessage) => boolean;
  now?: () => number;
  log?: (entry: Record<string, unknown>) => void;
}

// Cabeceras que el Gateway reenvía. Todo lo demás (cookies, X-Forwarded-*,
// cabeceras de identidad enviadas por el cliente, etc.) se descarta.
const REQUEST_HEADERS = ["accept", "accept-language", "content-type"];
// `Location` no está aquí: se filtra aparte para no revelar hosts internos.
const RESPONSE_HEADERS = ["content-type", "cache-control", "etag", "last-modified", "retry-after", "vary"];
const ALLOWED_METHODS = "GET, POST, PATCH, PUT, DELETE, OPTIONS";
const ALLOWED_HEADERS = "Authorization, Content-Type, Accept, Accept-Language";
// Un cliente de otro origen (la app web en :8092) solo puede leer las cabeceras listadas.
const EXPOSED_HEADERS = "X-Request-Id";
// Aviso de invalidación entre réplicas del Gateway. No está en el catálogo de rutas
// y solo lo acepta otra réplica (certificado mTLS con `DNS:gateway`): una petición
// externa, que llega con el certificado del balanceador (`DNS:lb-gateway`), recibe un 404.
const PEER_INVALIDATE_PATH = "/internal/sessions/invalidate";
const TOKEN_HASH = /^[0-9a-f]{64}$/;

/** Otra réplica del Gateway: conexión TLS autorizada con `DNS:gateway` en el SAN. */
function peerByCertificate(req: IncomingMessage): boolean {
  const socket = req.socket as TLSSocket;
  if (typeof socket.getPeerCertificate !== "function" || !socket.authorized) return false;
  const sans = socket.getPeerCertificate().subjectaltname?.split(", ") ?? [];
  return sans.includes("DNS:gateway");
}

// `/readyz` es público y cada consulta abre una petición mTLS por servicio: se reutiliza
// el resultado unos segundos y las consultas simultáneas comparten la misma ronda.
const READINESS_CACHE_MS = 2_000;

// Código genérico para los 4xx del servicio que no traen el formato de error acordado
// (p. ej. el 422 de validación del framework o el "404 page not found" en texto plano).
const CLIENT_ERRORS: Record<number, [string, string]> = {
  400: ["invalid_request", "La solicitud no es válida."],
  401: ["unauthenticated", "Se requiere autenticación."],
  403: ["forbidden", "No tienes permiso para esta operación."],
  404: ["not_found", "Recurso no encontrado."],
  409: ["conflict", "La solicitud entra en conflicto con el estado actual."],
  422: ["invalid_request", "La solicitud no es válida."],
};

interface Authenticated {
  principal: Principal | null;
  token: string;
}

class HttpError extends Error {
  readonly status: number;
  readonly code: string;
  readonly headers: Record<string, string>;

  constructor(status: number, code: string, message: string, headers: Record<string, string> = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.headers = headers;
  }
}

export function createGateway(config: GatewayConfig, deps: GatewayDeps = {}) {
  const doFetch = deps.fetch ?? fetch;
  const peerFetch = deps.peerFetch ?? fetch;
  const isPeer = deps.isPeer ?? peerByCertificate;
  const now = deps.now ?? Date.now;
  const log = deps.log ?? ((entry) => console.log(JSON.stringify(entry)));
  const router = new Router(ROUTES);
  if (!deps.rateLimiter) throw new Error("A shared rate limiter dependency is required");
  const limiter = deps.rateLimiter;
  const jwks = config.jwksUrl
    ? createJwksResolver({ url: config.jwksUrl, fetch: doFetch, now })
    : undefined;
  // Mediación completa: misma conexión mTLS que el resto de upstreams (deps.fetch).
  const sessions =
    config.sessionCheck === "identity" && config.upstreams.auth
      ? createSessionVerifier({
          url: config.upstreams.auth,
          fetch: doFetch,
          now,
          ttlMs: config.sessionCacheTtlMs,
          maxEntries: config.sessionCacheMax,
        })
      : undefined;
  // Circuit Breaker (Prototipo 4): solo envuelve la llamada al servicio de destino.
  // La sesión, el JWKS y los avisos entre réplicas conservan su manejo actual.
  const breakers = config.circuitBreaker.enabled ? createCircuitBreakers(config.circuitBreaker, { now, log }) : undefined;

  function clientKey(req: IncomingMessage): string {
    if (config.trustForwardedFor) {
      const forwarded = req.headers["x-forwarded-for"];
      const first = (Array.isArray(forwarded) ? forwarded[0] : forwarded)?.split(",")[0]?.trim();
      if (first) return first;
    }
    return req.socket.remoteAddress ?? "unknown";
  }

  function applyCors(req: IncomingMessage, res: ServerResponse): void {
    const origin = req.headers.origin;
    res.setHeader("Vary", "Origin");
    if (origin && config.allowedOrigins.includes(origin)) {
      res.setHeader("Access-Control-Allow-Origin", origin);
      res.setHeader("Access-Control-Expose-Headers", EXPOSED_HEADERS);
    }
  }

  async function authenticate(
    req: IncomingMessage,
    route: RouteDefinition,
    requestId: string,
  ): Promise<Authenticated | null> {
    // Las rutas públicas y la zona anónima de votación salen aquí: Ballot nunca
    // provoca una consulta de sesión ni recibe el JWT.
    if (route.access === "public" || route.access === "anonymous") return null;

    const header = req.headers.authorization ?? "";
    const [scheme, token] = header.split(" ", 2);
    if (scheme?.toLowerCase() !== "bearer" || !token) {
      throw new HttpError(401, "unauthenticated", "Se requiere autenticación.");
    }
    // Modo de transición: el servicio valida la sesión y los roles.
    if (config.authMode === "passthrough" || !jwks) return { principal: null, token };

    let principal: Principal;
    try {
      principal = await verifyJwt(token, {
        keys: jwks,
        issuer: config.jwtIssuer,
        audience: config.jwtAudience,
        now,
      });
    } catch (error) {
      if (error instanceof JwtError) {
        throw new HttpError(401, "invalid_token", "El token de sesión no es válido o expiró.");
      }
      if (error instanceof JwksUnavailableError) {
        log({ level: "error", message: error.message });
        throw new HttpError(503, "auth_unavailable", "No se pudo validar la sesión. Intenta más tarde.");
      }
      throw error;
    }
    // `/auth/me` ya lo valida identity contra la sesión: no hace falta preguntarle dos veces.
    if (sessions && route.upstreamPath !== "/auth/me") {
      try {
        principal = await sessions.verify(token, principal);
      } catch (error) {
        if (error instanceof SessionRevokedError) {
          throw new HttpError(401, "invalid_token", "La sesión no es válida o fue revocada.");
        }
        if (error instanceof SessionUnavailableError) {
          log({ level: "error", requestId, message: error.message });
          throw new HttpError(503, "auth_unavailable", "No se pudo validar la sesión. Intenta más tarde.");
        }
        throw error;
      }
    }
    // Con la comprobación de sesión activa, el rol es el vigente en identity, no el del claim.
    if (route.access === "admin" && !principal.roles.includes("admin")) {
      throw new HttpError(403, "forbidden", "Se requiere el rol de administrador.");
    }
    return { principal, token };
  }

  async function readBody(req: IncomingMessage): Promise<Buffer | undefined> {
    if (req.method === "GET" || req.method === "HEAD") return undefined;
    const declared = Number(req.headers["content-length"] ?? 0);
    if (declared > config.maxBodyBytes) {
      throw new HttpError(413, "request_too_large", "El cuerpo de la petición es demasiado grande.");
    }
    const chunks: Buffer[] = [];
    let size = 0;
    for await (const chunk of req) {
      size += (chunk as Buffer).length;
      if (size > config.maxBodyBytes) {
        throw new HttpError(413, "request_too_large", "El cuerpo de la petición es demasiado grande.");
      }
      chunks.push(chunk as Buffer);
    }
    return Buffer.concat(chunks);
  }

  function upstreamHeaders(
    req: IncomingMessage,
    route: RouteDefinition,
    principal: Principal | null,
    requestId: string,
  ): Headers {
    const headers = new Headers();
    for (const name of REQUEST_HEADERS) {
      const value = req.headers[name];
      if (typeof value === "string") headers.set(name, value);
    }
    // La ruta de votación no lleva nada que permita vincular la papeleta con el votante.
    // La zona de votación es anónima: Ballot nunca recibe el JWT ni datos de identidad,
    // aunque en el futuro se le añada una ruta que no sea `anonymous`.
    if (route.access === "anonymous" || route.service === "ballot") return headers;

    headers.set("x-request-id", requestId);
    if (req.headers.authorization) headers.set("authorization", req.headers.authorization);
    if (principal) {
      headers.set("x-user-id", principal.userId);
      headers.set("x-user-roles", principal.roles.join(","));
    }
    return headers;
  }

  async function forward(
    req: IncomingMessage,
    res: ServerResponse,
    route: RouteDefinition,
    params: Record<string, string>,
    search: string,
    requestId: string,
    trace: { forwarded: boolean; cache?: string },
  ): Promise<number> {
    const auth = await authenticate(req, route, requestId);
    const principal = auth?.principal ?? null;
    const base = config.upstreams[route.service];
    if (!base) {
      log({ level: "warn", requestId, message: "service not configured", service: route.service });
      throw new HttpError(503, "service_not_configured", "El servicio no está disponible.");
    }
    const body = await readBody(req);
    const upstreamPath = buildUpstreamPath(route.upstreamPath, params);
    const target = `${base}${upstreamPath}${search}`;

    let responseCacheKey: string | undefined;
    if (route.method === "GET" && route.cache && config.readCacheTtlMs > 0 && deps.readCache) {
      if (deps.cacheEventsConnected && !deps.cacheEventsConnected()) {
        trace.cache = "bypass";
      } else {
        try {
          const versions = await deps.readCache.getVersions(route.cache);
          responseCacheKey = readCacheKey({
            routePath: route.path,
            params,
            search,
            accept: req.headers.accept,
            acceptLanguage: req.headers["accept-language"],
            access: route.access,
            principal,
            versions,
          });
          if (responseCacheKey) {
            const cached = await deps.readCache.get(responseCacheKey);
            if (cached) {
              res.statusCode = 200;
              for (const [name, value] of Object.entries(cached.headers)) res.setHeader(name, value);
              if (!res.hasHeader("cache-control")) res.setHeader("Cache-Control", "no-store");
              res.end(cached.body);
              trace.cache = "hit";
              return 200;
            }
            trace.cache = "miss";
          } else {
            trace.cache = "bypass";
          }
        } catch (error) {
          responseCacheKey = undefined;
          trace.cache = "bypass";
          log({ level: "warn", requestId, message: "read cache unavailable; forwarding to upstream", error: String(error) });
        }
      }
    }

    let upstream: Response;
    let received: Buffer | undefined;
    const send = (signal: AbortSignal) =>
      doFetch(target, {
        method: route.method,
        headers: upstreamHeaders(req, route, principal, requestId),
        body: body ? new Uint8Array(body) : undefined,
        redirect: "manual",
        signal,
      });
    try {
      if (breakers) {
        // Marca `forwarded` y `attempts` solo cuando un intento sale de verdad.
        ({ response: upstream, payload: received } = await breakers.call({
          service: route.service,
          method: route.method,
          writeTimeoutMs: config.upstreamTimeoutMs,
          send,
          trace,
          requestId,
        }));
      } else {
        // Desde aquí la petición sale hacia el servicio: queda en la línea de acceso del log
        // (`forwarded: true`), que es la evidencia de si un rechazo llegó o no al destino.
        trace.forwarded = true;
        trace.attempts = 1;
        upstream = await send(AbortSignal.timeout(config.upstreamTimeoutMs));
      }
    } catch (error) {
      if (error instanceof CircuitOpenError) {
        // Falla rápida: no se contacta el servicio. Ni su nombre ni el estado interno salen al cliente.
        throw new HttpError(503, "service_unavailable", "El servicio no está disponible temporalmente. Intenta más tarde.", {
          "Retry-After": String(error.retryAfterSeconds),
        });
      }
      // El nombre del servicio y la causa van solo al log, nunca al cliente.
      log({ level: "warn", requestId, message: "upstream request failed", service: route.service, error: String(error) });
      if (error instanceof Error && error.name === "TimeoutError") {
        throw new HttpError(504, "upstream_timeout", "El servicio no respondió a tiempo.");
      }
      throw new HttpError(502, "upstream_unavailable", "El servicio no está disponible.");
    }

    const payload = received ?? Buffer.from(await upstream.arrayBuffer());
    const status = upstream.status;

    // 5xx: el cuerpo puede llevar trazas, hosts o nombres de dependencias internas.
    if (status >= 500) {
      log({ level: "warn", requestId, message: "upstream error", upstreamStatus: status, service: route.service });
      const retryAfter = upstream.headers.get("retry-after");
      if (retryAfter) res.setHeader("Retry-After", retryAfter);
      sendJson(res, status === 503 || status === 504 ? status : 502, {
        error: { code: "upstream_error", message: "El servicio no pudo completar la solicitud.", requestId },
      });
      return status === 503 || status === 504 ? status : 502;
    }

    if (status >= 400) {
      // Solo sale el código (y un mensaje de texto) del formato acordado: cualquier otro
      // campo del servicio se descarta y se añade el requestId para correlacionar.
      const agreed = agreedError(payload);
      if (!agreed) {
        log({ level: "info", requestId, message: "upstream error normalized", upstreamStatus: status, service: route.service });
      }
      const [code, message] = CLIENT_ERRORS[status] ?? ["request_error", "No se pudo completar la solicitud."];
      const retryAfter = upstream.headers.get("retry-after");
      if (retryAfter) res.setHeader("Retry-After", retryAfter);
      if (agreed && agreed.message === undefined) {
        // `{"error":"<código>"}` (Ballot, Tally, Analytics): los clientes leen `error` como cadena.
        sendJson(res, status, { error: agreed.code, requestId });
      } else {
        sendJson(res, status, {
          error: { code: agreed?.code ?? code, message: agreed?.message || message, requestId },
        });
      }
      return status;
    }

    res.statusCode = status;
    for (const name of RESPONSE_HEADERS) {
      const value = upstream.headers.get(name);
      if (value) res.setHeader(name, value);
    }
    const location = upstream.headers.get("location");
    if (location) {
      if (location.startsWith("/api/") && !location.startsWith("//")) {
        res.setHeader("Location", location);
      } else {
        log({ level: "warn", requestId, message: "upstream Location dropped", service: route.service });
      }
    }
    if (!res.hasHeader("cache-control")) res.setHeader("Cache-Control", "no-store");

    const cacheControl = upstream.headers.get("cache-control")?.toLowerCase() ?? "";
    const vary = upstream.headers.get("vary");
    // Origin is handled by the Gateway's CORS layer and is not forwarded upstream.
    const cacheableVary =
      !vary ||
      vary.split(",").every((header) => ["accept", "accept-language", "origin"].includes(header.trim().toLowerCase()));
    const responseHeaders: Record<string, string> = {};
    for (const name of ["content-type", "cache-control", "etag", "last-modified", "vary"]) {
      const value = upstream.headers.get(name);
      if (value) responseHeaders[name] = value;
    }
    if (
      responseCacheKey &&
      deps.readCache &&
      status === 200 &&
      payload.length <= config.readCacheMaxBytes &&
      upstream.headers.get("content-type")?.toLowerCase().includes("application/json") &&
      !/(?:^|,)\s*(?:private|no-store|no-cache)\b/.test(cacheControl) &&
      !/(?:^|,)\s*(?:s-maxage|max-age)=0(?:,|$)/.test(cacheControl) &&
      cacheableVary &&
      !upstream.headers.has("set-cookie")
    ) {
      try {
        await deps.readCache.set(
          responseCacheKey,
          { body: payload.toString("utf8"), headers: responseHeaders },
          config.readCacheTtlMs,
        );
      } catch (error) {
        log({ level: "warn", requestId, message: "read cache write failed", error: String(error) });
      }
    }

    // La revocación se aplica en todas las réplicas ANTES de responder: cuando el
    // cliente recibe el 2xx del logout, ninguna réplica acepta ya el token.
    if (sessions && auth && status >= 200 && status < 300) {
      if (route.path === "/api/auth/logout") {
        sessions.invalidateToken(auth.token);
        await notifyPeers({ tokenHash: hashToken(auth.token) }, requestId);
      }
      if (route.method === "PATCH" && route.path === "/api/auth/users/:userId") {
        const userId = patchedUserId(payload, params.userId);
        if (userId) {
          sessions.invalidateUser(userId);
          await notifyPeers({ userId }, requestId);
        }
      }
    }
    res.end(payload);
    return status;
  }

  /**
   * Avisa a las réplicas del Gateway para que vacíen la sesión de su caché. Un fallo
   * no bloquea la respuesta: una réplica apagada no atiende tráfico y una reiniciada
   * arranca con la caché vacía. Solo viaja el hash del token, nunca el token.
   */
  async function notifyPeers(change: { tokenHash?: string; userId?: string }, requestId: string): Promise<void> {
    if (config.peerUrls.length === 0) return;
    const results = await Promise.allSettled(
      config.peerUrls.map(async (peer) => {
        const response = await peerFetch(`${peer}${PEER_INVALIDATE_PATH}`, {
          method: "POST",
          headers: { "content-type": "application/json", "x-request-id": requestId },
          body: JSON.stringify(change),
          redirect: "manual",
          signal: AbortSignal.timeout(config.peerTimeoutMs),
        });
        await response.body?.cancel();
        if (response.status !== 204) throw new Error(`http ${response.status}`);
      }),
    );
    results.forEach((result, index) => {
      if (result.status === "rejected") {
        log({
          level: "warn",
          requestId,
          message: "session invalidation not delivered to peer",
          peer: config.peerUrls[index],
          error: String(result.reason),
        });
      }
    });
  }

  /** `POST /internal/sessions/invalidate` desde otra réplica: `{tokenHash?, userId?}`. */
  async function receivePeerInvalidation(req: IncomingMessage, requestId: string): Promise<void> {
    const body = await readBody(req);
    let change: { tokenHash?: unknown; userId?: unknown };
    try {
      change = JSON.parse(body?.toString("utf8") ?? "") as typeof change;
    } catch {
      throw new HttpError(400, "invalid_request", "La solicitud no es válida.");
    }
    const tokenHash = change?.tokenHash;
    const userId = change?.userId;
    const validHash = typeof tokenHash === "string" && TOKEN_HASH.test(tokenHash);
    const validUser = typeof userId === "string" && userId.length > 0 && userId.length <= 64;
    if ((tokenHash !== undefined && !validHash) || (userId !== undefined && !validUser) || (!validHash && !validUser)) {
      throw new HttpError(400, "invalid_request", "La solicitud no es válida.");
    }
    if (validHash) sessions?.invalidateTokenHash(tokenHash);
    if (validUser) sessions?.invalidateUser(userId);
    log({ level: "info", requestId, message: "session invalidated by peer", token: validHash, user: validUser });
  }

  /**
   * Id del usuario modificado, tal como lo indexa la caché (`sub` del JWT). Se toma del
   * cuerpo 2xx de identity (`{id, ...}`): el parámetro de la ruta puede venir como
   * `05` o `+5` y identity lo interpreta como 5. Si el cuerpo no lo trae, se normaliza
   * el parámetro cuando es un entero decimal.
   */
  function patchedUserId(payload: Buffer, param: string | undefined): string | undefined {
    try {
      const id = (JSON.parse(payload.toString("utf8")) as { id?: unknown }).id;
      if (typeof id === "number" || (typeof id === "string" && id)) return String(id);
    } catch {
      // Cuerpo no JSON: se usa el parámetro.
    }
    const match = /^\s*([+-]?)(\d+)\s*$/.exec(param ?? "");
    if (!match) return param;
    const digits = String(BigInt(match[2] ?? "0"));
    return match[1] === "-" && digits !== "0" ? `-${digits}` : digits;
  }

  /**
   * Formato de error que los clientes ya interpretan y que no revela tecnología:
   * `{"error":"<código>"}` (Ballot, Tally, Analytics; platform decide con esos códigos)
   * o `{"error":{"code":...,"message":...}}` (Identity). Devuelve solo el código y, en
   * el segundo caso, el mensaje si es una cadena (`""` si no lo es); el resto se descarta.
   * `undefined` si el cuerpo no tiene ese formato y debe reescribirse por completo.
   */
  function agreedError(payload: Buffer): { code: string; message?: string } | undefined {
    let body: unknown;
    try {
      body = JSON.parse(payload.toString("utf8"));
    } catch {
      return undefined;
    }
    if (body === null || typeof body !== "object" || Array.isArray(body)) return undefined;
    const error = (body as { error?: unknown }).error;
    if (typeof error === "string") return { code: error };
    if (error === null || typeof error !== "object") return undefined;
    const { code, message } = error as { code?: unknown; message?: unknown };
    if (typeof code !== "string") return undefined;
    return { code, message: typeof message === "string" ? message : "" };
  }

  type Readiness = { ok: boolean; services: Record<string, string> };
  let readinessCache: { at: number; result: Promise<Readiness> } | undefined;

  function cachedReadiness(): Promise<Readiness> {
    if (!readinessCache || now() - readinessCache.at >= READINESS_CACHE_MS) {
      readinessCache = { at: now(), result: readiness() };
    }
    return readinessCache.result;
  }

  async function readiness(): Promise<Readiness> {
    // El detalle por servicio solo va al log: hacia afuera revelaría la topología.
    const services: Record<string, string> = {};
    const entries = Object.entries(config.upstreams) as [ServiceName, string][];
    await Promise.all(
      entries.map(async ([service, base]) => {
        try {
          const response = await doFetch(`${base}${HEALTH_PATHS[service]}`, {
            signal: AbortSignal.timeout(2000),
          });
          services[service] = response.ok ? "ok" : `http ${response.status}`;
        } catch {
          services[service] = "unreachable";
        }
      }),
    );
    if (deps.redisReady) {
      try {
        services.redis = (await deps.redisReady()) ? "ok" : "unreachable";
      } catch {
        services.redis = "unreachable";
      }
    }
    if (deps.cacheEventsReady) {
      services.cacheInvalidation = deps.cacheEventsReady() ? "ok" : "unavailable";
    }
    return { ok: Object.values(services).every((s) => s === "ok"), services };
  }

  /** Catálogo público: qué operaciones existen y qué acceso exigen, sin topología interna. */
  function catalog() {
    return {
      routes: ROUTES.map((route) => ({
        method: route.method,
        path: route.path,
        access: route.access,
        description: route.description,
      })),
    };
  }

  function sendJson(res: ServerResponse, status: number, body: unknown): void {
    res.statusCode = status;
    res.setHeader("Content-Type", "application/json; charset=utf-8");
    res.setHeader("Cache-Control", "no-store");
    res.end(JSON.stringify(body));
  }

  async function handle(req: IncomingMessage, res: ServerResponse): Promise<void> {
    const started = now();
    const requestId = randomUUID();
    const url = new URL(req.url ?? "/", "http://gateway.local");
    const method = (req.method ?? "GET").toUpperCase();
    let route: RouteDefinition | undefined;
    let status = 500;
    const trace: { forwarded: boolean; cache?: string } = { forwarded: false };

    res.setHeader("X-Content-Type-Options", "nosniff");
    // Correlaciona la respuesta con el log del Gateway, que guarda el detalle que se oculta.
    res.setHeader("X-Request-Id", requestId);
    applyCors(req, res);

    try {
      if (method === "OPTIONS") {
        res.setHeader("Access-Control-Allow-Methods", ALLOWED_METHODS);
        res.setHeader("Access-Control-Allow-Headers", ALLOWED_HEADERS);
        res.setHeader("Access-Control-Max-Age", "600");
        res.statusCode = status = 204;
        res.end();
        return;
      }

      if (method === "GET" && url.pathname === "/healthz") {
        sendJson(res, (status = 200), { status: "ok" });
        return;
      }
      if (method === "GET" && url.pathname === "/readyz") {
        const result = await cachedReadiness();
        if (!result.ok) log({ level: "warn", requestId, message: "readiness degraded", services: result.services });
        sendJson(res, (status = result.ok ? 200 : 503), { status: result.ok ? "ready" : "degraded" });
        return;
      }
      if (method === "POST" && url.pathname === PEER_INVALIDATE_PATH && isPeer(req)) {
        await receivePeerInvalidation(req, requestId);
        res.statusCode = status = 204;
        res.end();
        return;
      }
      if (method === "GET" && url.pathname === "/api") {
        sendJson(res, (status = 200), catalog());
        return;
      }

      const result = router.match(method, url.pathname);
      if (result.kind === "not-found") {
        throw new HttpError(404, "not_found", "Ruta no encontrada.");
      }
      if (result.kind === "method-not-allowed") {
        throw new HttpError(405, "method_not_allowed", "Método no permitido.", {
          Allow: result.allow.join(", "),
        });
      }
      route = result.match.route;

      let decision: RateDecision;
      try {
        decision = await limiter.check(route.rateTier ?? "default", clientKey(req));
      } catch (error) {
        log({ level: "error", requestId, message: "shared rate limiter unavailable", error: String(error) });
        throw new HttpError(503, "rate_limit_unavailable", "No se pudo aplicar el límite de tasa. Intenta más tarde.");
      }
      res.setHeader("RateLimit-Limit", String(decision.limit));
      res.setHeader("RateLimit-Remaining", String(decision.remaining));
      if (!decision.allowed) {
        throw new HttpError(429, "rate_limited", "Demasiadas peticiones. Intenta más tarde.", {
          "Retry-After": String(decision.resetSeconds),
        });
      }

      status = await forward(req, res, route, result.match.params, url.search, requestId, trace);
    } catch (error) {
      const httpError =
        error instanceof HttpError
          ? error
          : new HttpError(500, "internal_error", "Error interno del Gateway.");
      if (!(error instanceof HttpError)) {
        log({ level: "error", requestId, message: String(error) });
      }
      status = httpError.status;
      if (!res.headersSent) {
        for (const [name, value] of Object.entries(httpError.headers)) res.setHeader(name, value);
        sendJson(res, status, { error: { code: httpError.code, message: httpError.message, requestId } });
      } else {
        res.end();
      }
    } finally {
      // Nunca se registran IP, cuerpo ni la ruta concreta de la papeleta.
      log({
        level: "info",
        requestId,
        method,
        route: route?.path ?? url.pathname,
        service: route?.service,
        // true solo si la petición salió hacia el servicio destino.
        forwarded: trace.forwarded,
        cache: trace.cache,
        status,
        // Intentos HTTP reales hacia el servicio y estado del circuito (si el patrón está activo).
        attempts: trace.attempts ?? 0,
        circuit: trace.circuit,
        ms: now() - started,
      });
    }
  }

  return { handle, catalog };
}
