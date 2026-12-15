import { createServer as createHttpServer } from "node:http";
import { createServer as createHttpsServer } from "node:https";

import type { TLSSocket } from "node:tls";

import { CacheEventConsumer } from "./cache-events.ts";
import { clientAccess, healthOnlyAllows } from "./clientAccess.ts";
import { createGateway } from "./app.ts";
import { loadConfig } from "./config.ts";
import { RateLimiter } from "./rateLimit.ts";
import { GatewayRedisStore } from "./redis-store.ts";
import { createPeerTransport, createUpstreamTransport, loadGatewayTlsOptions } from "./transport.ts";

const config = loadConfig();
if (!config.redisUrl || config.rabbitmqUrls.length === 0) {
  throw new Error("GATEWAY_REDIS_URL and GATEWAY_RABBITMQ_URL/URIS are required");
}

const log = (entry: Record<string, unknown>) => console.log(JSON.stringify(entry));
const redisStore = new GatewayRedisStore(config, log);
const invalidationConsumer = new CacheEventConsumer(config.rabbitmqUrls, redisStore, log);

async function start(): Promise<void> {
  await redisStore.connect();
  invalidationConsumer.start();

  const upstreamTransport = createUpstreamTransport(config);
  const peerTransport = createPeerTransport(config);
  const gateway = createGateway(config, {
    fetch: upstreamTransport.fetch,
    peerFetch: peerTransport.fetch,
    rateLimiter: new RateLimiter(config.rateLimits, redisStore),
    readCache: redisStore,
    cacheEventsConnected: () => invalidationConsumer.isConnected,
    cacheEventsReady: () => invalidationConsumer.isConnected,
    redisReady: () => redisStore.ping(),
    log,
  });

  const handler = (req: Parameters<typeof gateway.handle>[0], res: Parameters<typeof gateway.handle>[1]) => {
    // Consul (health check de Service Discovery) solo puede pedir GET /healthz.
    const socket = req.socket as TLSSocket;
    if (
      typeof socket.getPeerCertificate === "function" &&
      clientAccess(socket.authorized, socket.getPeerCertificate().subjectaltname) === "health" &&
      !healthOnlyAllows(req.method, req.url)
    ) {
      res.writeHead(404, { "content-type": "application/json" });
      res.end(JSON.stringify({ error: { code: "not_found", message: "Recurso no encontrado." } }));
      return;
    }
    void gateway.handle(req, res);
  };
  const tlsOptions = loadGatewayTlsOptions(config);
  const server = tlsOptions
    ? createHttpsServer(tlsOptions, handler)
    : createHttpServer(handler);

  if (tlsOptions) {
    server.on("secureConnection", (socket) => {
      // El balanceador de capa 4 no abre el TLS: la réplica sigue viendo el certificado
      // del cliente (WAF, Platform, otra réplica o Consul). Ver clientAccess.ts.
      if (clientAccess(socket.authorized, socket.getPeerCertificate().subjectaltname) === null) {
        socket.destroy();
      }
    });
  }

  server.listen(config.port, () => {
    log({
      level: "info",
      message: "gateway listening",
      port: config.port,
      authMode: config.authMode,
      services: config.upstreams,
      tls: Boolean(tlsOptions),
    });
    if (config.authMode === "passthrough") {
      log({
        level: "warn",
        message: "GATEWAY_AUTH_MODE=passthrough: los servicios validan la sesión; define GATEWAY_JWKS_URL para validar el JWT RS256 de identity",
      });
    }
  });

  let stopping = false;
  for (const signal of ["SIGINT", "SIGTERM"] as const) {
    process.on(signal, () => {
      if (stopping) return;
      stopping = true;
      server.close(() => {
        void (async () => {
          const resourceNames = ["upstream transport", "peer transport", "cache event consumer", "Redis client"];
          const results = await Promise.allSettled([
            upstreamTransport.close(),
            peerTransport.close(),
            invalidationConsumer.close(),
            redisStore.close(),
          ]);
          results.forEach((result, index) => {
            if (result.status === "rejected") {
              log({
                level: "error",
                message: "Gateway shutdown resource failed",
                resource: resourceNames[index],
                error: String(result.reason),
              });
            }
          });
          process.exitCode = 0;
        })();
      });
    });
  }
}

start().catch(async (error: unknown) => {
  log({ level: "fatal", message: "Gateway startup failed", error: String(error) });
  const results = await Promise.allSettled([invalidationConsumer.close(), redisStore.close()]);
  results.forEach((result, index) => {
    if (result.status === "rejected") {
      log({
        level: "error",
        message: "Gateway startup cleanup failed",
        resource: index === 0 ? "cache event consumer" : "Redis client",
        error: String(result.reason),
      });
    }
  });
  process.exitCode = 1;
});
