// Circuit Breaker por servicio lógico (Prototipo 4, escenario de confiabilidad 4).
//
// Cada réplica del Gateway guarda en memoria un circuito por servicio lógico
// (`auth`, `election`, `analytics`...). No se comparte entre réplicas: así el
// patrón no añade una dependencia (Redis) al camino de la falla. Cada réplica
// cuenta solo las peticiones que ella atiende, así que N fallas en total no abren
// todos los circuitos: cada réplica necesita N fallas consecutivas propias, y el
// reparto entre réplicas lo decide quien las balancea.
//
//   closed    -> las peticiones pasan. N fallas consecutivas lo abren.
//   open      -> se responde 503 sin contactar el servicio durante `openMs`.
//   half-open -> pasa UNA sola petición de prueba, sin reintentos. Si el servicio
//                responde (también con un 500: está disponible), el circuito se
//                cierra; si hay una falla de disponibilidad, se vuelve a abrir.
//
// Qué es una falla de disponibilidad (cuenta para abrir el circuito):
//   - error de red (conexión rechazada, DNS, TLS cortado) o timeout;
//   - respuesta 502, 503 o 504 del servicio.
// Qué no lo es:
//   - cualquier respuesta < 500 (401, 403, 404, 409, 422...): el servicio respondió
//     según su contrato. Cuenta como éxito y reinicia el contador de fallas;
//   - 500 y los demás 5xx: el servicio está arriba y falló esa petición concreta.
//     Ni suma ni resta: si contara, un cliente que provoque un 500 con una entrada
//     concreta podría abrir el circuito para todos.
// Los 401/403/429/413 que genera el propio Gateway nunca llegan aquí: la
// autenticación, la autorización y el límite de tasa se aplican antes.
//
// Se cuenta UNA falla por petición lógica, después de agotar los reintentos, no
// una por intento HTTP: con 5 fallas y 2 reintentos, el circuito de una réplica se
// abre tras 5 peticiones fallidas consecutivas que ella atendió (hasta 15 intentos).

import type { ServiceName } from "./routes.ts";

export type CircuitState = "closed" | "open" | "half-open";

export interface CircuitBreakerSettings {
  enabled: boolean;
  /** Fallas consecutivas (peticiones lógicas) que abren el circuito. */
  failureThreshold: number;
  /** Tiempo que el circuito permanece abierto antes de admitir una prueba. */
  openMs: number;
  /** Timeout de cada intento de una lectura (GET). Las escrituras usan el global. */
  readTimeoutMs: number;
  /** Reintentos máximos de una lectura (GET). Las escrituras nunca se reintentan. */
  readRetries: number;
  /** Base del backoff exponencial entre reintentos. */
  backoffMs: number;
}

/** Lo que el Gateway registra de cada petición en su línea de acceso. */
export interface UpstreamTrace {
  /** true si al menos un intento HTTP salió hacia el servicio. */
  forwarded: boolean;
  /** Intentos HTTP reales hacia el servicio (con el patrón desactivado, 0 o 1). */
  attempts?: number;
  /** Estado del circuito al decidir la petición. */
  circuit?: CircuitState;
  /** Resultado de la caché de lectura (Cache-Aside): hit, miss o bypass. */
  cache?: string;
}

/** El circuito no admite la petición: se responde 503 sin contactar el servicio. */
export class CircuitOpenError extends Error {
  readonly service: ServiceName;
  readonly retryAfterSeconds: number;

  constructor(service: ServiceName, retryAfterSeconds: number) {
    super(`circuit open for ${service}`);
    this.service = service;
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

/** Autorización para una petición, ligada a la "época" del circuito en que se emitió. */
export interface Permit {
  readonly generation: number;
  readonly probe: boolean;
}

export type Outcome = "success" | "failure" | "neutral";

/** Respuestas que indican que el servicio (o su intermediario) no está disponible. */
export function isAvailabilityFailure(status: number): boolean {
  return status === 502 || status === 503 || status === 504;
}

export function classifyStatus(status: number): Outcome {
  if (isAvailabilityFailure(status)) return "failure";
  return status >= 500 ? "neutral" : "success";
}

type TransitionListener = (service: ServiceName, from: CircuitState, to: CircuitState, reason: string) => void;

export class CircuitBreaker {
  readonly service: ServiceName;
  readonly #failureThreshold: number;
  readonly #openMs: number;
  readonly #now: () => number;
  readonly #onTransition: TransitionListener;
  #state: CircuitState = "closed";
  #failures = 0;
  #openedAt = 0;
  // Cambia en cada transición. El resultado de una petición autorizada en otra
  // época (p. ej. una lenta que termina después de que el circuito se abrió y se
  // cerró de nuevo) se descarta: no puede alterar el estado actual.
  #generation = 0;
  #probeInFlight = false;

  constructor(
    service: ServiceName,
    options: { failureThreshold: number; openMs: number; now: () => number; onTransition: TransitionListener },
  ) {
    this.service = service;
    this.#failureThreshold = Math.max(1, options.failureThreshold);
    this.#openMs = options.openMs;
    this.#now = options.now;
    this.#onTransition = options.onTransition;
  }

  get state(): CircuitState {
    return this.#state;
  }

  /** Pide paso para una petición. Lanza CircuitOpenError si el circuito no la admite. */
  acquire(): Permit {
    if (this.#state === "open") {
      const remaining = this.#openedAt + this.#openMs - this.#now();
      if (remaining > 0) throw new CircuitOpenError(this.service, Math.max(1, Math.ceil(remaining / 1000)));
      this.#transition("half-open", "open period elapsed");
    }
    if (this.#state === "half-open") {
      // Node atiende las peticiones en un solo hilo: comprobar y marcar la prueba
      // ocurre sin interrupciones, así que solo una petición la obtiene.
      if (this.#probeInFlight) throw new CircuitOpenError(this.service, 1);
      this.#probeInFlight = true;
      return { generation: this.#generation, probe: true };
    }
    return { generation: this.#generation, probe: false };
  }

  /** ¿El circuito sigue en la misma época en que se emitió el permiso? */
  isCurrent(permit: Permit): boolean {
    return permit.generation === this.#generation;
  }

  record(permit: Permit, outcome: Outcome): void {
    if (!this.isCurrent(permit)) return;
    if (permit.probe) {
      // La prueba solo pregunta si el servicio responde. Un 500 (neutral) también es
      // una respuesta: cierra el circuito en lugar de dejarlo en half-open sin fin.
      if (outcome === "failure") this.#transition("open", "probe failed");
      else this.#transition("closed", outcome === "success" ? "probe succeeded" : "probe got a response");
      return;
    }
    if (outcome === "neutral") return;
    if (outcome === "success") {
      this.#failures = 0;
      return;
    }
    this.#failures += 1;
    if (this.#failures >= this.#failureThreshold) {
      this.#transition("open", `${this.#failures} consecutive failures`);
    }
  }

  /** La petición terminó sin respuesta del servicio (error del propio Gateway): libera la prueba. */
  release(permit: Permit): void {
    if (this.isCurrent(permit) && permit.probe) this.#probeInFlight = false;
  }

  #transition(to: CircuitState, reason: string): void {
    const from = this.#state;
    this.#state = to;
    this.#generation += 1;
    this.#probeInFlight = false;
    if (to === "open") this.#openedAt = this.#now();
    if (to === "closed") this.#failures = 0;
    this.#onTransition(this.service, from, to, reason);
  }
}

export interface UpstreamResult {
  response: Response;
  /** Cuerpo ya leído dentro del timeout del intento. */
  payload: Buffer;
}

export interface UpstreamCall {
  service: ServiceName;
  /** Solo las lecturas (GET) se reintentan y usan el timeout corto. */
  method: string;
  /** Timeout global del Gateway: lo conservan las escrituras. */
  writeTimeoutMs: number;
  send: (signal: AbortSignal) => Promise<Response>;
  trace: UpstreamTrace;
  requestId: string;
}

export interface CircuitBreakerDeps {
  now: () => number;
  log: (entry: Record<string, unknown>) => void;
  sleep?: (ms: number) => Promise<void>;
  random?: () => number;
}

export function createCircuitBreakers(settings: CircuitBreakerSettings, deps: CircuitBreakerDeps) {
  const sleep = deps.sleep ?? ((ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms)));
  const random = deps.random ?? Math.random;
  const breakers = new Map<ServiceName, CircuitBreaker>();

  function breakerFor(service: ServiceName): CircuitBreaker {
    let breaker = breakers.get(service);
    if (!breaker) {
      breaker = new CircuitBreaker(service, {
        failureThreshold: settings.failureThreshold,
        openMs: settings.openMs,
        now: deps.now,
        onTransition: (svc, from, to, reason) =>
          deps.log({ level: "warn", message: "circuit state changed", service: svc, from, to, reason }),
      });
      breakers.set(service, breaker);
    }
    return breaker;
  }

  /**
   * Envía la petición al servicio bajo el circuito. Devuelve la última respuesta
   * (también un 502/503/504 que no se pudo superar con reintentos) o lanza el error
   * del último intento (un timeout conserva `name === "TimeoutError"`).
   */
  async function call(request: UpstreamCall): Promise<UpstreamResult> {
    const breaker = breakerFor(request.service);
    request.trace.circuit = breaker.state;
    const permit = breaker.acquire();
    request.trace.circuit = breaker.state;

    const isRead = request.method === "GET";
    const retries = isRead && !permit.probe ? settings.readRetries : 0;
    const timeoutMs = isRead ? Math.min(settings.readTimeoutMs, request.writeTimeoutMs) : request.writeTimeoutMs;
    let recorded = false;

    try {
      for (let attempt = 1; ; attempt += 1) {
        request.trace.forwarded = true;
        request.trace.attempts = attempt;
        // El mismo timeout cubre la respuesta y la lectura del cuerpo: un servicio
        // que se cuelga a mitad de la respuesta tampoco retiene la petición.
        const signal = AbortSignal.timeout(timeoutMs);
        let result: UpstreamResult | undefined;
        let error: unknown;
        try {
          const response = await request.send(signal);
          result = { response, payload: Buffer.from(await response.arrayBuffer()) };
        } catch (caught) {
          error = signal.aborted ? signal.reason : caught;
        }

        if (result && !isAvailabilityFailure(result.response.status)) {
          breaker.record(permit, classifyStatus(result.response.status));
          recorded = true;
          return result;
        }

        // Falla de disponibilidad. Se reintenta solo una lectura, si quedan intentos,
        // si el circuito no cambió mientras tanto y si el servicio no pidió esperar.
        const canRetry =
          attempt <= retries && breaker.isCurrent(permit) && !result?.response.headers.has("retry-after");
        if (!canRetry) {
          breaker.record(permit, "failure");
          recorded = true;
          if (result) return result;
          throw error;
        }
        const delay = settings.backoffMs * 2 ** (attempt - 1) + random() * settings.backoffMs;
        deps.log({
          level: "info",
          requestId: request.requestId,
          message: "upstream retry",
          service: request.service,
          attempt,
          reason: result ? `http ${result.response.status}` : errorKind(error),
          delayMs: Math.round(delay),
        });
        await sleep(delay);
      }
    } finally {
      // Un error inesperado del propio Gateway no debe dejar la prueba ocupada.
      if (!recorded) breaker.release(permit);
    }
  }

  return {
    call,
    /** Estado actual de un circuito (para pruebas y diagnóstico). */
    state: (service: ServiceName): CircuitState => breakers.get(service)?.state ?? "closed",
  };
}

export type CircuitBreakers = ReturnType<typeof createCircuitBreakers>;

function errorKind(error: unknown): string {
  return error instanceof Error && error.name === "TimeoutError" ? "timeout" : "network";
}
