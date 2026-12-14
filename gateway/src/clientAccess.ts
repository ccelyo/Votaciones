/**
 * Qué clientes mTLS acepta el Gateway, según el SAN de su certificado.
 *
 * - `full`: WAF, Platform y las otras réplicas del Gateway (avisos de invalidación).
 * - `health`: Consul (Prototipo 4, Service Discovery). Ejecuta el health check
 *   HTTPS de cada réplica con su propio certificado y solo puede pedir
 *   `GET /healthz`; cualquier otra petición recibe 404 sin llegar al Gateway.
 * - `null`: la conexión se cierra al terminar el handshake.
 */
export type ClientAccess = "full" | "health" | null;

const FULL_ACCESS = new Set(["DNS:waf", "DNS:platform", "DNS:gateway"]);
const HEALTH_ONLY = new Set(["DNS:consul"]);

export function clientAccess(authorized: boolean, subjectAltName: string | undefined): ClientAccess {
  if (!authorized) return null;
  const sans = subjectAltName?.split(", ") ?? [];
  if (sans.some((san) => FULL_ACCESS.has(san))) return "full";
  if (sans.some((san) => HEALTH_ONLY.has(san))) return "health";
  return null;
}

export function healthOnlyAllows(method: string | undefined, url: string | undefined): boolean {
  if (method !== "GET") return false;
  const path = (url ?? "").split("?", 1)[0];
  return path === "/healthz";
}
