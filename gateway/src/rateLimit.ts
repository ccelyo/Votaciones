// Límite de tasa compartido con ventana fija por cliente y cuota.

import { createHash } from "node:crypto";

import type { RateTier } from "./routes.ts";

export type RateLimits = Record<RateTier, number>;

export interface RateDecision {
  allowed: boolean;
  limit: number;
  remaining: number;
  resetSeconds: number;
}

export interface RateLimitCounter {
  increment(key: string, windowMs: number): Promise<{ count: number; ttlMs: number }>;
}

const WINDOW_MS = 60_000;

export class RateLimiter {
  readonly #limits: RateLimits;
  readonly #counter: RateLimitCounter;

  constructor(limits: RateLimits, counter: RateLimitCounter) {
    this.#limits = limits;
    this.#counter = counter;
  }

  async check(tier: RateTier, clientKey: string): Promise<RateDecision> {
    const limit = this.#limits[tier];
    if (limit <= 0) return { allowed: true, limit, remaining: 0, resetSeconds: 0 };

    const clientHash = createHash("sha256").update(clientKey).digest("hex");
    const { count, ttlMs } = await this.#counter.increment(`${tier}:${clientHash}`, WINDOW_MS);
    return {
      allowed: count <= limit,
      limit,
      remaining: Math.max(0, limit - count),
      resetSeconds: Math.ceil(Math.max(0, ttlMs) / 1000),
    };
  }
}
