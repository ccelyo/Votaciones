import assert from "node:assert/strict";
import { test } from "node:test";

import { clientAccess, healthOnlyAllows } from "../src/clientAccess.ts";

test("WAF, Platform y otras réplicas del Gateway tienen acceso completo", () => {
  assert.equal(clientAccess(true, "DNS:waf, DNS:localhost, IP Address:127.0.0.1"), "full");
  assert.equal(clientAccess(true, "DNS:platform, DNS:localhost"), "full");
  assert.equal(clientAccess(true, "DNS:gateway, DNS:gateway-1, DNS:gateway-2, DNS:localhost"), "full");
});

test("Consul solo obtiene acceso al health check", () => {
  assert.equal(clientAccess(true, "DNS:consul, DNS:localhost, IP Address:127.0.0.1"), "health");
});

test("cualquier otro certificado o uno no autorizado se rechaza", () => {
  assert.equal(clientAccess(true, "DNS:identity, DNS:identity-1, DNS:localhost"), null);
  assert.equal(clientAccess(true, "DNS:lb-gateway, DNS:localhost"), null);
  assert.equal(clientAccess(true, "DNS:consulx"), null);
  assert.equal(clientAccess(true, undefined), null);
  assert.equal(clientAccess(false, "DNS:waf"), null);
  assert.equal(clientAccess(false, "DNS:consul"), null);
});

test("con acceso de health check solo se permite GET /healthz", () => {
  assert.equal(healthOnlyAllows("GET", "/healthz"), true);
  assert.equal(healthOnlyAllows("GET", "/healthz?x=1"), true);
  assert.equal(healthOnlyAllows("POST", "/healthz"), false);
  assert.equal(healthOnlyAllows("GET", "/readyz"), false);
  assert.equal(healthOnlyAllows("GET", "/api/elections/open"), false);
  assert.equal(healthOnlyAllows("GET", "/internal/sessions/invalidate"), false);
  assert.equal(healthOnlyAllows("GET", "/healthz/../api/users"), false);
  assert.equal(healthOnlyAllows(undefined, undefined), false);
});
