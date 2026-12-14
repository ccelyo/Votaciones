import { createHash } from "node:crypto";

import type { Principal } from "./jwt.ts";
import type { CacheNamespace } from "./routes.ts";

export interface CachedResponse {
  body: string;
  headers: Record<string, string>;
}

export interface ReadCache {
  getVersions(namespaces: readonly CacheNamespace[]): Promise<Record<string, string>>;
  get(key: string): Promise<CachedResponse | undefined>;
  set(key: string, response: CachedResponse, ttlMs: number): Promise<void>;
}

export interface CacheKeyInput {
  routePath: string;
  params: Record<string, string>;
  search: string;
  accept?: string;
  acceptLanguage?: string;
  access: string;
  principal: Principal | null;
  versions: Record<string, string>;
}

export function readCacheKey(input: CacheKeyInput): string | undefined {
  if ((input.access === "user" || input.access === "admin") && !input.principal) return undefined;
  const scope =
    input.principal === null
      ? input.access
      : {
          userId: input.principal.userId,
          roles: [...input.principal.roles].sort(),
        };
  const keyMaterial = JSON.stringify({
    route: input.routePath,
    params: Object.entries(input.params).sort(([a], [b]) => a.localeCompare(b)),
    search: input.search,
    accept: input.accept ?? "",
    acceptLanguage: input.acceptLanguage ?? "",
    scope,
    versions: input.versions,
  });
  const digest = createHash("sha256").update(keyMaterial).digest("hex");
  return `gateway:read:v1:${digest}`;
}
