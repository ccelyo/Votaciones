import amqp, { type Channel, type ConsumeMessage } from "amqplib";

import type { CacheNamespace } from "./routes.ts";

export interface CacheInvalidator {
  invalidate(namespace: CacheNamespace): Promise<void>;
  invalidateAll(): Promise<void>;
}

export interface CacheEvent {
  eventId: string;
  namespace: CacheNamespace;
}

export function decodeCacheEvent(routingKey: string, body: Buffer): CacheEvent {
  let value: unknown;
  try {
    value = JSON.parse(body.toString("utf8"));
  } catch {
    throw new Error("event body is not valid JSON");
  }
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    throw new Error("event envelope must be an object");
  }
  const envelope = value as {
    event_id?: unknown;
    event_type?: unknown;
    schema_version?: unknown;
    data?: unknown;
  };
  const version = envelope.schema_version === undefined ? 1 : envelope.schema_version;
  if (
    typeof envelope.event_id !== "string" ||
    envelope.event_id.length === 0 ||
    envelope.event_type !== routingKey ||
    version !== 1 ||
    envelope.data === null ||
    typeof envelope.data !== "object" ||
    Array.isArray(envelope.data)
  ) {
    throw new Error("event envelope does not match the supported contract");
  }
  const electionId = (envelope.data as { election_id?: unknown }).election_id;
  if (typeof electionId !== "string" || electionId.length === 0 || electionId.length > 256) {
    throw new Error("event data has no valid election_id");
  }
  if (/^election\.[^.]+$/.test(routingKey)) {
    return { eventId: envelope.event_id, namespace: "elections" };
  }
  if (routingKey === "tally.completed") {
    return { eventId: envelope.event_id, namespace: "tally" };
  }
  throw new Error("unsupported cache invalidation routing key");
}

export class CacheEventConsumer {
  readonly #urls: string[];
  readonly #queue: string;
  readonly #deadLetterExchange: string;
  readonly #invalidator: CacheInvalidator;
  readonly #log: (entry: Record<string, unknown>) => void;
  #stopped = false;
  #connected = false;
  #urlIndex = 0;
  #connection: Awaited<ReturnType<typeof amqp.connect>> | undefined;
  #task: Promise<void> | undefined;
  #wakeSleep: (() => void) | undefined;

  constructor(
    urls: string[],
    invalidator: CacheInvalidator,
    log: (entry: Record<string, unknown>) => void,
    queue = "gateway.cache-invalidation",
    deadLetterExchange = "gateway.cache-invalidation.dlx",
  ) {
    if (urls.length === 0) throw new Error("rabbitmq: no AMQP URL configured");
    this.#urls = urls;
    this.#invalidator = invalidator;
    this.#log = log;
    this.#queue = queue;
    this.#deadLetterExchange = deadLetterExchange;
  }

  get isConnected(): boolean {
    return this.#connected;
  }

  start(): void {
    if (this.#task) throw new Error("cache event consumer already started");
    this.#stopped = false;
    this.#task = this.#run();
  }

  async close(): Promise<void> {
    this.#stopped = true;
    this.#wakeSleep?.();
    await this.#connection?.close().catch(() => undefined);
    await this.#task;
  }

  async #run(): Promise<void> {
    let delayMs = 500;
    while (!this.#stopped) {
      try {
        await this.#consumeConnection(this.#urls[this.#urlIndex % this.#urls.length]!);
        delayMs = 500;
      } catch (error) {
        this.#log({ level: "warn", message: "RabbitMQ cache consumer disconnected", error: String(error) });
        this.#urlIndex += 1;
      } finally {
        this.#connected = false;
        const connection = this.#connection;
        this.#connection = undefined;
        await connection?.close().catch(() => undefined);
      }
      if (!this.#stopped) {
        await this.#sleep(delayMs);
        delayMs = Math.min(delayMs * 2, 5_000);
      }
    }
  }

  async #consumeConnection(url: string): Promise<void> {
    const connection = await amqp.connect(url);
    this.#connection = connection;
    const channel = await connection.createChannel();
    await channel.assertExchange("election.events", "topic", { durable: true });
    await channel.assertExchange("tally.events", "topic", { durable: true });
    await channel.assertExchange(this.#deadLetterExchange, "fanout", { durable: true });
    await channel.assertQueue(`${this.#queue}.dlq`, {
      durable: true,
      arguments: { "x-queue-type": "quorum" },
    });
    await channel.bindQueue(`${this.#queue}.dlq`, this.#deadLetterExchange, "");
    await channel.assertQueue(this.#queue, {
      durable: true,
      arguments: {
        "x-dead-letter-exchange": this.#deadLetterExchange,
        "x-queue-type": "quorum",
      },
    });
    await channel.bindQueue(this.#queue, "election.events", "election.*");
    await channel.bindQueue(this.#queue, "tally.events", "tally.completed");
    await channel.prefetch(1);
    await this.#invalidator.invalidateAll();
    await channel.consume(this.#queue, (message) => {
      if (message) void this.#process(channel, connection, message);
    });
    this.#connected = true;
    await new Promise<void>((resolve, reject) => {
      connection.once("close", resolve);
      channel.once("close", resolve);
      connection.once("error", (error) => {
        this.#log({ level: "warn", message: "RabbitMQ cache consumer connection error", error: String(error) });
        reject(error);
      });
      channel.once("error", (error) => {
        this.#log({ level: "warn", message: "RabbitMQ cache consumer channel error", error: String(error) });
        reject(error);
      });
    });
  }

  async #process(channel: Channel, connection: Awaited<ReturnType<typeof amqp.connect>>, message: ConsumeMessage) {
    let event: CacheEvent;
    try {
      event = decodeCacheEvent(message.fields.routingKey, message.content);
    } catch (error) {
      this.#log({ level: "error", message: "rejecting malformed cache invalidation event", error: String(error) });
      channel.nack(message, false, false);
      return;
    }
    try {
      await this.#invalidator.invalidate(event.namespace);
      channel.ack(message);
      this.#log({ level: "info", message: "read cache invalidated", namespace: event.namespace, eventId: event.eventId });
    } catch (error) {
      this.#log({ level: "error", message: "cache invalidation failed; requeueing event", error: String(error) });
      channel.nack(message, false, true);
      await connection.close().catch(() => undefined);
    }
  }

  #sleep(delayMs: number): Promise<void> {
    return new Promise((resolve) => {
      const timer = setTimeout(() => {
        this.#wakeSleep = undefined;
        resolve();
      }, delayMs);
      this.#wakeSleep = () => {
        clearTimeout(timer);
        this.#wakeSleep = undefined;
        resolve();
      };
    });
  }
}
