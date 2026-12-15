import assert from "node:assert/strict";
import { createServer, type IncomingMessage, type Server, type ServerResponse } from "node:http";
import type { AddressInfo } from "node:net";
import { after, afterEach, before, beforeEach, describe, test } from "node:test";

import { createGateway } from "../src/app.ts";
import { CircuitBreaker, CircuitOpenError, classifyStatus, type CircuitState, type Permit } from "../src/circuitBreaker.ts";
import { loadConfig } from "../src/config.ts";
import { RateLimiter, type RateLimitCounter } from "../src/rateLimit.ts";
import { identityClaims, jwks, newKey, signRs256 } from "./keys.ts";

const delay = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

// --- Unidad: máquina de estados ------------------------------------------------

describe("CircuitBreaker (máquina de estados)", () => {
  let clock = 0;
  let transitions: [CircuitState, CircuitState][] = [];
  const breaker = () =>
    new CircuitBreaker("analytics", {
      failureThreshold: 3,
      openMs: 10_000,
      now: () => clock,
      onTransition: (_service, from, to) => transitions.push([from, to]),
    });

  beforeEach(() => {
    clock = 0;
    transitions = [];
  });

  function fail(b: CircuitBreaker, times: number): void {
    for (let i = 0; i < times; i += 1) b.record(b.acquire(), "failure");
  }

  test("se abre tras N fallas consecutivas; un éxito reinicia la cuenta", () => {
    const b = breaker();
    fail(b, 2);
    b.record(b.acquire(), "success");
    fail(b, 2);
    assert.equal(b.state, "closed");
    fail(b, 1);
    assert.equal(b.state, "open");
    assert.deepEqual(transitions, [["closed", "open"]]);
  });

  test("las respuestas neutras (500) ni suman ni reinician la cuenta", () => {
    const b = breaker();
    fail(b, 2);
    b.record(b.acquire(), "neutral");
    fail(b, 1);
    assert.equal(b.state, "open");
  });

  test("abierto rechaza con Retry-After y pasa a half-open al vencer el periodo", () => {
    const b = breaker();
    fail(b, 3);
    clock = 2_500;
    assert.throws(() => b.acquire(), (error: unknown) => error instanceof CircuitOpenError && error.retryAfterSeconds === 8);
    clock = 10_000;
    const permit = b.acquire();
    assert.equal(permit.probe, true);
    assert.equal(b.state, "half-open");
  });

  test("half-open admite una sola prueba a la vez", () => {
    const b = breaker();
    fail(b, 3);
    clock = 10_000;
    b.acquire();
    assert.throws(() => b.acquire(), CircuitOpenError);
    assert.throws(() => b.acquire(), CircuitOpenError);
  });

  test("una prueba exitosa cierra el circuito", () => {
    const b = breaker();
    fail(b, 3);
    clock = 10_000;
    b.record(b.acquire(), "success");
    assert.equal(b.state, "closed");
    assert.deepEqual(transitions, [["closed", "open"], ["open", "half-open"], ["half-open", "closed"]]);
  });

  test("una prueba fallida reabre el circuito y renueva el periodo", () => {
    const b = breaker();
    fail(b, 3);
    clock = 10_000;
    b.record(b.acquire(), "failure");
    assert.equal(b.state, "open");
    clock = 19_999;
    assert.throws(() => b.acquire(), CircuitOpenError);
    clock = 20_000;
    assert.equal(b.acquire().probe, true);
  });

  test("una prueba que recibe un 500 (neutral) cierra el circuito: no queda en half-open", () => {
    const b = breaker();
    fail(b, 3);
    clock = 10_000;
    b.record(b.acquire(), "neutral");
    assert.equal(b.state, "closed");
    assert.equal(b.acquire().probe, false);
  });

  test("liberar la prueba sin resultado deja pasar otra", () => {
    const b = breaker();
    fail(b, 3);
    clock = 10_000;
    b.release(b.acquire());
    assert.equal(b.state, "half-open");
    assert.equal(b.acquire().probe, true);
  });

  test("el resultado de una petición de otra época no altera el circuito", () => {
    const b = breaker();
    const slow: Permit = b.acquire(); // petición lenta emitida con el circuito cerrado
    fail(b, 3);
    clock = 10_000;
    b.record(b.acquire(), "success"); // open -> half-open -> closed
    b.record(slow, "failure");
    b.record(slow, "failure");
    b.record(slow, "failure");
    assert.equal(b.state, "closed");
    // Tampoco un éxito antiguo cierra un circuito que se abrió después.
    const old = b.acquire();
    fail(b, 3);
    b.record(old, "success");
    assert.equal(b.state, "open");
  });

  test("clasificación de respuestas", () => {
    for (const status of [502, 503, 504]) assert.equal(classifyStatus(status), "failure", String(status));
    for (const status of [500, 501, 505]) assert.equal(classifyStatus(status), "neutral", String(status));
    for (const status of [200, 201, 204, 301, 400, 401, 403, 404, 409, 422, 429]) {
      assert.equal(classifyStatus(status), "success", String(status));
    }
  });
});

// --- Integración: Gateway con servicios falsos -----------------------------------

type Handler = (req: IncomingMessage, res: ServerResponse, hit: number) => void | Promise<void>;

interface FakeService {
  url: string;
  hits: number;
  methods: string[];
  handler: Handler;
  server: Server;
}

const ok: Handler = (_req, res) => {
  res.setHeader("Content-Type", "application/json");
  res.end(JSON.stringify({ ok: true }));
};

function respond(status: number, headers: Record<string, string> = {}): Handler {
  return (_req, res) => {
    res.statusCode = status;
    res.setHeader("Content-Type", "application/json");
    for (const [name, value] of Object.entries(headers)) res.setHeader(name, value);
    res.end(JSON.stringify({ error: { code: "upstream_detail", message: "analytics-db at 10.0.0.9 failed" } }));
  };
}

async function fakeService(): Promise<FakeService> {
  const service = { url: "", hits: 0, methods: [] as string[], handler: ok } as FakeService;
  service.server = createServer(async (req, res) => {
    for await (const _chunk of req);
    service.hits += 1;
    service.methods.push(req.method ?? "");
    await service.handler(req, res, service.hits);
  });
  await new Promise<void>((resolve) => service.server.listen(0, "127.0.0.1", resolve));
  service.url = `http://127.0.0.1:${(service.server.address() as AddressInfo).port}`;
  return service;
}

const KEY = newKey("identity-cb");
let flaky: FakeService; // analytics, ballot, tally (y election en la prueba de RBAC)
let healthy: FakeService; // auth, identity, election
let jwksServer: Server;
let jwksUrl: string;
let logs: Record<string, unknown>[] = [];
let clock = Date.now();
const gateways: Server[] = [];

before(async () => {
  flaky = await fakeService();
  healthy = await fakeService();
  jwksServer = createServer((_req, res) => {
    res.setHeader("Content-Type", "application/json");
    res.end(JSON.stringify(jwks(KEY)));
  });
  await new Promise<void>((resolve) => jwksServer.listen(0, "127.0.0.1", resolve));
  jwksUrl = `http://127.0.0.1:${(jwksServer.address() as AddressInfo).port}/.well-known/jwks.json`;
});

after(() => {
  for (const server of [flaky.server, healthy.server, jwksServer]) {
    server.closeAllConnections();
    server.close();
  }
});

beforeEach(() => {
  for (const service of [flaky, healthy]) {
    service.hits = 0;
    service.methods = [];
    service.handler = ok;
  }
  logs = [];
  clock = Date.now();
});

afterEach(() => {
  // Cierra las respuestas que una prueba dejó colgadas a propósito.
  flaky.server.closeAllConnections();
  while (gateways.length) {
    const server = gateways.pop()!;
    server.closeAllConnections();
    server.close();
  }
});

async function startGateway(env: Record<string, string> = {}): Promise<string> {
  const config = loadConfig({
    GATEWAY_AUTH_URL: healthy.url,
    GATEWAY_IDENTITY_URL: healthy.url,
    GATEWAY_ELECTION_URL: healthy.url,
    GATEWAY_ANALYTICS_URL: flaky.url,
    GATEWAY_BALLOT_URL: flaky.url,
    GATEWAY_TALLY_URL: flaky.url,
    GATEWAY_SESSION_CHECK: "off",
    GATEWAY_CIRCUIT_BREAKER: "on",
    GATEWAY_CB_BACKOFF_MS: "1",
    GATEWAY_CB_READ_TIMEOUT_MS: "150",
    GATEWAY_UPSTREAM_TIMEOUT_MS: "3000",
    ...env,
  });
  // Desde el Cache-Aside (#51) el Gateway exige un limitador compartido; en las pruebas, en memoria.
  const counts = new Map<string, number>();
  const counter: RateLimitCounter = {
    async increment(key, windowMs) {
      const count = (counts.get(key) ?? 0) + 1;
      counts.set(key, count);
      return { count, ttlMs: windowMs };
    },
  };
  const gateway = createGateway(config, {
    log: (entry) => logs.push(entry),
    now: () => clock,
    rateLimiter: new RateLimiter(config.rateLimits, counter),
  });
  const server = createServer((req, res) => void gateway.handle(req, res));
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  gateways.push(server);
  return `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
}

// En modo passthrough (sin JWKS) la ruta de usuario solo exige un Bearer.
const SECRET_TOKEN = "token-secreto-de-prueba";
const userHeaders = { authorization: `Bearer ${SECRET_TOKEN}` };
const summary = (gw: string) => fetch(`${gw}/api/analytics/summary`, { headers: userHeaders });

function accessLogs(route: string): Record<string, unknown>[] {
  return logs.filter((entry) => entry.route === route && entry.ms !== undefined);
}

function transitions(): string[] {
  return logs.filter((entry) => entry.message === "circuit state changed").map((e) => `${e.service}:${e.from}->${e.to}`);
}

async function openAnalyticsCircuit(gw: string): Promise<void> {
  flaky.handler = respond(503);
  for (let i = 0; i < 5; i += 1) assert.equal((await summary(gw)).status, 503);
  assert.deepEqual(transitions(), ["analytics:closed->open"]);
}

describe("Gateway con el Circuit Breaker activo", () => {
  test("un GET con 503 se reintenta 2 veces y cuenta una sola falla", async () => {
    const gw = await startGateway();
    flaky.handler = respond(503);
    const response = await summary(gw);
    assert.equal(response.status, 503);
    assert.equal(flaky.hits, 3);
    assert.equal(logs.filter((entry) => entry.message === "upstream retry").length, 2);
    const [access] = accessLogs("/api/analytics/summary");
    assert.equal(access?.attempts, 3);
    assert.equal(access?.forwarded, true);
    assert.equal(access?.circuit, "closed");
    assert.deepEqual(transitions(), []);
  });

  test("tras 5 peticiones fallidas responde 503 rápido sin contactar el servicio", async () => {
    const gw = await startGateway();
    await openAnalyticsCircuit(gw);
    assert.equal(flaky.hits, 15); // 5 peticiones lógicas x 3 intentos

    const started = performance.now();
    const response = await summary(gw);
    const elapsed = performance.now() - started;
    assert.equal(response.status, 503);
    assert.equal(response.headers.get("retry-after"), "10");
    const text = await response.text();
    assert.equal(JSON.parse(text).error.code, "service_unavailable");
    assert.doesNotMatch(text, /analytics|circuit|127\.0\.0\.1|10\.0\.0\.9/i);
    assert.equal(flaky.hits, 15);
    assert.ok(elapsed < 100, `falla rápida: ${elapsed} ms`);

    const last = accessLogs("/api/analytics/summary").at(-1);
    assert.equal(last?.forwarded, false);
    assert.equal(last?.attempts, 0);
    assert.equal(last?.circuit, "open");
  });

  test("un GET que se recupera en un reintento responde 200 y no cuenta falla", async () => {
    const gw = await startGateway({ GATEWAY_CB_FAILURE_THRESHOLD: "1" });
    flaky.handler = (req, res, hit) => (hit < 3 ? respond(502)(req, res, hit) : ok(req, res, hit));
    assert.equal((await summary(gw)).status, 200);
    assert.equal(flaky.hits, 3);
    assert.deepEqual(transitions(), []);
  });

  test("un 503 con Retry-After del servicio no se reintenta", async () => {
    const gw = await startGateway();
    flaky.handler = respond(503, { "Retry-After": "30" });
    const response = await summary(gw);
    assert.equal(response.status, 503);
    assert.equal(response.headers.get("retry-after"), "30");
    assert.equal(flaky.hits, 1);
  });

  test("el timeout de cada intento GET cubre también la lectura del cuerpo", async () => {
    const gw = await startGateway();
    flaky.handler = (_req, res) => {
      // Cabeceras enviadas y cuerpo que nunca termina.
      res.writeHead(200, { "Content-Type": "application/json" });
      res.write('{"partial":');
    };
    const started = performance.now();
    const response = await summary(gw);
    assert.equal(response.status, 504);
    assert.equal(flaky.hits, 3);
    assert.ok(performance.now() - started < 2_000);
    assert.equal(accessLogs("/api/analytics/summary")[0]?.attempts, 3);
  });

  test("POST nunca se reintenta y conserva el timeout global de escritura", async () => {
    const gw = await startGateway();
    flaky.handler = respond(503);
    const vote = () =>
      fetch(`${gw}/api/ballots`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ ballot: "cifrada" }),
      });
    assert.equal((await vote()).status, 503);
    assert.equal(flaky.hits, 1);
    assert.deepEqual(flaky.methods, ["POST"]);

    // 300 ms supera el timeout de lectura (150 ms) pero no el de escritura (3 s).
    flaky.handler = async (req, res, hit) => {
      await delay(300);
      ok(req, res, hit);
    };
    assert.equal((await vote()).status, 200);
    assert.equal((await fetch(`${gw}/api/ballots/elections/1/parameters`)).status, 504);
  });

  test("4xx del servicio no abren el circuito ni se reintentan", async () => {
    const gw = await startGateway();
    for (const status of [400, 401, 403, 404, 409, 422, 429]) {
      flaky.handler = respond(status);
      assert.equal((await summary(gw)).status, status);
    }
    assert.equal(flaky.hits, 7);
    assert.deepEqual(transitions(), []);
  });

  test("un 500 no se reintenta ni cuenta como falla de disponibilidad", async () => {
    const gw = await startGateway();
    flaky.handler = respond(500);
    for (let i = 0; i < 8; i += 1) assert.equal((await summary(gw)).status, 502);
    assert.equal(flaky.hits, 8);
    assert.deepEqual(transitions(), []);
  });

  test("el circuito de un servicio no afecta a los demás", async () => {
    const gw = await startGateway();
    await openAnalyticsCircuit(gw);
    assert.equal((await summary(gw)).status, 503);
    const open = await fetch(`${gw}/api/elections/open`);
    assert.equal(open.status, 200);
    assert.equal(healthy.hits, 1);
    // Tally comparte el servicio falso, pero tiene su propio circuito.
    flaky.handler = ok;
    assert.equal((await fetch(`${gw}/api/tally/elections/1`, { headers: userHeaders })).status, 200);
  });

  test("half-open: una sola prueba concurrente, sin reintentos; si va bien, se cierra", async () => {
    const gw = await startGateway();
    await openAnalyticsCircuit(gw);
    const before = flaky.hits;
    clock += 10_000;
    flaky.handler = async (req, res, hit) => {
      await delay(100);
      ok(req, res, hit);
    };
    const statuses = (await Promise.all([summary(gw), summary(gw), summary(gw)])).map((r) => r.status).sort();
    assert.deepEqual(statuses, [200, 503, 503]);
    assert.equal(flaky.hits - before, 1);
    assert.deepEqual(transitions(), ["analytics:closed->open", "analytics:open->half-open", "analytics:half-open->closed"]);
    assert.equal((await summary(gw)).status, 200);
  });

  test("half-open: si la prueba falla, se reabre sin reintentar", async () => {
    const gw = await startGateway();
    await openAnalyticsCircuit(gw);
    const before = flaky.hits;
    clock += 10_000;
    assert.equal((await summary(gw)).status, 503);
    assert.equal(flaky.hits - before, 1);
    assert.equal(accessLogs("/api/analytics/summary").at(-1)?.circuit, "half-open");
    assert.equal((await summary(gw)).status, 503);
    assert.equal(flaky.hits - before, 1);
    assert.deepEqual(transitions().at(-1), "analytics:half-open->open");
  });

  test("half-open: si la prueba recibe un 500, el circuito se cierra y no se bloquea", async () => {
    const gw = await startGateway();
    await openAnalyticsCircuit(gw);
    const before = flaky.hits;
    clock += 10_000;
    flaky.handler = respond(500);
    assert.equal((await summary(gw)).status, 502);
    assert.equal(transitions().at(-1), "analytics:half-open->closed");
    // Las siguientes peticiones llegan al servicio sin esperar otra prueba.
    flaky.handler = ok;
    const statuses = (await Promise.all([summary(gw), summary(gw)])).map((r) => r.status);
    assert.deepEqual(statuses, [200, 200]);
    assert.equal(flaky.hits - before, 3);
  });

  test("fallas simultáneas abren el circuito una sola vez", async () => {
    const gw = await startGateway({ GATEWAY_CB_READ_RETRIES: "0" });
    flaky.handler = async (req, res, hit) => {
      await delay(50);
      respond(503)(req, res, hit);
    };
    const responses = await Promise.all(Array.from({ length: 12 }, () => summary(gw)));
    assert.ok(responses.every((r) => r.status === 503));
    assert.deepEqual(transitions(), ["analytics:closed->open"]);
  });

  test("con el circuito abierto se siguen aplicando autenticación y RBAC", async () => {
    const gw = await startGateway({ GATEWAY_JWKS_URL: jwksUrl, GATEWAY_ELECTION_URL: flaky.url });
    const admin = signRs256(identityClaims({ sub: "1", role: "admin" }, clock), KEY);
    const voter = signRs256(identityClaims({ sub: "42", role: "voter" }, clock), KEY);
    const elections = (token?: string) =>
      fetch(`${gw}/api/elections`, { headers: token ? { authorization: `Bearer ${token}` } : {} });

    flaky.handler = respond(503);
    for (let i = 0; i < 5; i += 1) assert.equal((await elections(admin)).status, 503);
    assert.deepEqual(transitions(), ["election:closed->open"]);
    const hits = flaky.hits;

    assert.equal((await elections()).status, 401);
    assert.equal((await elections("no-es-un-jwt")).status, 401);
    assert.equal((await elections(voter)).status, 403);
    assert.equal((await elections(admin)).status, 503);
    assert.equal(flaky.hits, hits);
    // Ningún log guarda el token.
    assert.doesNotMatch(JSON.stringify(logs), new RegExp(`${admin}|${voter}`));
  });

  test("los logs no contienen el token del cliente", async () => {
    const gw = await startGateway();
    await openAnalyticsCircuit(gw);
    await summary(gw);
    assert.doesNotMatch(JSON.stringify(logs), new RegExp(SECRET_TOKEN));
  });
});

describe("Gateway con el Circuit Breaker desactivado (comportamiento anterior)", () => {
  test("sin reintentos ni circuito: cada petición llega al servicio", async () => {
    const gw = await startGateway({ GATEWAY_CIRCUIT_BREAKER: "off" });
    flaky.handler = respond(503);
    for (let i = 0; i < 8; i += 1) assert.equal((await summary(gw)).status, 503);
    assert.equal(flaky.hits, 8);
    assert.deepEqual(transitions(), []);
    const access = accessLogs("/api/analytics/summary");
    assert.ok(access.every((entry) => entry.attempts === 1 && entry.circuit === undefined && entry.forwarded === true));
  });

  test("un GET conserva el timeout global, no el de lectura del patrón", async () => {
    const gw = await startGateway({ GATEWAY_CIRCUIT_BREAKER: "off", GATEWAY_CB_READ_TIMEOUT_MS: "50" });
    flaky.handler = async (req, res, hit) => {
      await delay(200);
      ok(req, res, hit);
    };
    assert.equal((await summary(gw)).status, 200);
    assert.equal(flaky.hits, 1);
  });

  test("un servicio caído responde 502 en cada petición, sin falla rápida", async () => {
    const gw = await startGateway({ GATEWAY_CIRCUIT_BREAKER: "off", GATEWAY_ANALYTICS_URL: "http://127.0.0.1:1" });
    for (let i = 0; i < 7; i += 1) assert.equal((await summary(gw)).status, 502);
    assert.equal(accessLogs("/api/analytics/summary").filter((entry) => entry.forwarded === true).length, 7);
  });
});

describe("configuración del Circuit Breaker", () => {
  test("desactivado por defecto, con los valores acordados", () => {
    assert.deepEqual(loadConfig({}).circuitBreaker, {
      enabled: false,
      failureThreshold: 5,
      openMs: 10_000,
      readTimeoutMs: 3_000,
      readRetries: 2,
      backoffMs: 100,
    });
    assert.equal(loadConfig({ GATEWAY_CIRCUIT_BREAKER: "on" }).circuitBreaker.enabled, true);
    assert.equal(loadConfig({ GATEWAY_CIRCUIT_BREAKER: " OFF " }).circuitBreaker.enabled, false);
  });

  test("rechaza valores inválidos", () => {
    assert.throws(() => loadConfig({ GATEWAY_CIRCUIT_BREAKER: "true" }), /on u off/);
    assert.throws(() => loadConfig({ GATEWAY_CB_READ_RETRIES: "-1" }), /entero/);
  });
});
