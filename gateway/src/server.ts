import { createServer as createHttpServer } from "node:http";
import { createServer as createHttpsServer } from "node:https";

import { CacheEventConsumer } from "./cache-events.ts";
import { createGateway } from "./app.ts";
import { loadConfig } from "./config.ts";
import { RateLimiter } from "./rateLimit.ts";
import { GatewayRedisStore } from "./redis-store.ts";
import { createPeerTransport, createUpstreamTransport, loadGatewayTlsOptions } from "./transport.ts";

const config = loadConfig();
if (!config.redisUrl || !config.rabbitmqUrl) {
  throw new Error("GATEWAY_REDIS_URL and GATEWAY_RABBITMQ_URL are required");
}

const log = (entry: Record<string, unknown>) => console.log(JSON.stringify(entry));
const redisStore = new GatewayRedisStore(config, log);
const invalidationConsumer = new CacheEventConsumer(config.rabbitmqUrl, redisStore, log);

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
    void gateway.handle(req, res);
  };
  const tlsOptions = loadGatewayTlsOptions(config);
  const server = tlsOptions
    ? createHttpsServer(tlsOptions, handler)
    : createHttpServer(handler);

  if (tlsOptions) {
    server.on("secureConnection", (socket) => {
      const sans: string[] = socket.getPeerCertificate().subjectaltname?.split(", ") ?? [];
      // Prototipo 4 (D1): el WAF y Platform ya no llaman a las réplicas, entran por
      // lb-gateway, que es quien presenta su certificado. `DNS:gateway` son las otras
      // réplicas (aviso de invalidación de sesiones). lb-gateway NO lleva ese SAN, así
      // que desde fuera no se puede invocar la ruta interna.
      if (!socket.authorized || !sans.some((san) => san === "DNS:lb-gateway" || san === "DNS:gateway")) {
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
