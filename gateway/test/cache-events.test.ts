import assert from "node:assert/strict";
import { describe, test } from "node:test";

import { decodeCacheEvent } from "../src/cache-events.ts";

function body(eventType: string, electionId: string): Buffer {
  return Buffer.from(
    JSON.stringify({
      event_id: "event-1",
      event_type: eventType,
      schema_version: 1,
      data: { election_id: electionId },
    }),
  );
}

describe("eventos de invalidación", () => {
  test("mapea election.* al namespace de elecciones", () => {
    assert.deepEqual(decodeCacheEvent("election.closed", body("election.closed", "e-1")), {
      eventId: "event-1",
      namespace: "elections",
    });
  });

  test("mapea tally.completed al namespace de resultados", () => {
    assert.deepEqual(decodeCacheEvent("tally.completed", body("tally.completed", "e-1")), {
      eventId: "event-1",
      namespace: "tally",
    });
  });

  test("rechaza routing keys, versiones y election_id no compatibles", () => {
    assert.throws(() => decodeCacheEvent("election.closed", body("election.opened", "e-1")));
    assert.throws(() =>
      decodeCacheEvent(
        "tally.completed",
        Buffer.from(JSON.stringify({
          event_id: "event-1",
          event_type: "tally.completed",
          schema_version: 2,
          data: { election_id: "e-1" },
        })),
      ),
    );
    assert.throws(() => decodeCacheEvent("tally.completed", body("tally.completed", "")));
  });
});
