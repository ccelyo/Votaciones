import { readFileSync } from "node:fs";
import { createClient } from "redis";

import type { CachedResponse, ReadCache } from "./cache.ts";
import type { GatewayConfig } from "./config.ts";
import type { RateLimitCounter } from "./rateLimit.ts";
import type { CacheNamespace } from "./routes.ts";

const RATE_LIMIT_SCRIPT = `
local count = redis.call('INCR', KEYS[1])
local ttl = redis.call('PTTL', KEYS[1])
if count == 1 or ttl < 0 then
  redis.call('PEXPIRE', KEYS[1], ARGV[1])
  ttl = redis.call('PTTL', KEYS[1])
end
return {count, ttl}
`;

const CACHED_RESPONSE_HEADERS = new Set(["content-type", "cache-control", "etag", "last-modified", "vary"]);

export class GatewayRedisStore implements ReadCache, RateLimitCounter {
  readonly #client: ReturnType<typeof createClient>;
  readonly #log: (entry: Record<string, unknown>) => void;
  readonly #maxCacheBytes: number;

  constructor(config: GatewayConfig, log: (entry: Record<string, unknown>) => void) {
    if (!config.redisUrl || !config.redisCaFile || !config.redisCertFile || !config.redisKeyFile) {
      throw new Error("GATEWAY_REDIS_URL and Redis TLS material are required");
    }
    this.#log = log;
    this.#maxCacheBytes = config.readCacheMaxBytes;
    this.#client = createClient({
      url: config.redisUrl,
      disableOfflineQueue: true,
      socket: {
        tls: true,
        servername: new URL(config.redisUrl).hostname,
        ca: readFileSync(config.redisCaFile),
        cert: readFileSync(config.redisCertFile),
        key: readFileSync(config.redisKeyFile),
        rejectUnauthorized: true,
        reconnectStrategy: (retries) => Math.min(1000 * 2 ** Math.min(retries, 5), 30_000),
      },
    });
    this.#client.on("error", (error) => this.#log({ level: "error", message: "Redis client error", error: String(error) }));
  }

  async connect(): Promise<void> {
    await this.#client.connect();
  }

  async close(): Promise<void> {
    if (this.#client.isOpen) await this.#client.quit();
  }

  async ping(): Promise<boolean> {
    return (await this.#client.ping()) === "PONG";
  }

  async increment(key: string, windowMs: number): Promise<{ count: number; ttlMs: number }> {
    const result = await this.#client.eval(RATE_LIMIT_SCRIPT, {
      keys: [`gateway:rate:v1:${key}`],
      arguments: [String(windowMs)],
    });
    if (
      !Array.isArray(result) ||
      typeof result[0] !== "number" ||
      typeof result[1] !== "number"
    ) {
      throw new Error("Redis returned an invalid rate-limit counter response");
    }
    return { count: result[0], ttlMs: result[1] };
  }

  async getVersions(namespaces: readonly CacheNamespace[]): Promise<Record<string, string>> {
    const uniqueNamespaces = [...new Set(namespaces)];
    const names = ["global", ...uniqueNamespaces];
    const values = await this.#client.mGet(names.map((name) => this.#versionKey(name)));
    return Object.fromEntries(names.map((name, index) => [name, values[index] ?? "0"]));
  }

  async get(key: string): Promise<CachedResponse | undefined> {
    const value = await this.#client.get(key);
    if (value === null) return undefined;
    try {
      const parsed: unknown = JSON.parse(value);
      if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
        throw new Error("cached response has an invalid shape");
      }
      const body = (parsed as { body?: unknown }).body;
      const headerValue = (parsed as { headers?: unknown }).headers;
      if (typeof body !== "string" || Buffer.byteLength(body, "utf8") > this.#maxCacheBytes) {
        throw new Error("cached response body has an invalid size");
      }
      if (headerValue === null || typeof headerValue !== "object" || Array.isArray(headerValue)) {
        throw new Error("cached response headers have an invalid shape");
      }
      const headers: Record<string, string> = {};
      for (const [name, header] of Object.entries(headerValue)) {
        if (!CACHED_RESPONSE_HEADERS.has(name) || typeof header !== "string" || /[\r\n]/.test(header)) {
          throw new Error("cached response header has an invalid shape");
        }
        headers[name] = header;
      }
      return { body, headers };
    } catch (error) {
      this.#log({ level: "warn", message: "discarding invalid Redis cache entry", error: String(error) });
      await this.#client.del(key);
      return undefined;
    }
  }

  async set(key: string, response: CachedResponse, ttlMs: number): Promise<void> {
    if (ttlMs <= 0) return;
    await this.#client.set(key, JSON.stringify(response), { PX: ttlMs });
  }

  async invalidate(namespace: CacheNamespace): Promise<void> {
    await this.#client.incr(this.#versionKey(namespace));
  }

  async invalidateAll(): Promise<void> {
    await this.#client.incr(this.#versionKey("global"));
  }

  #versionKey(namespace: string): string {
    return `gateway:cache:v1:epoch:${namespace}`;
  }
}
