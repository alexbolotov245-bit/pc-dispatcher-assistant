const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const crypto = require("node:crypto");

async function runDiagnostic() {
  let started = false, handler, report, terminated = false, calls = 0;
  const secrets = {
    DISPATCHER_GATEWAY_URL: "https://example.invalid",
    DISPATCHER_GATEWAY_SECRET: "test-key",
    DISPATCHER_CALLER_ID: "default",
    OPENAI_API_KEY: "test-key"
  };
  const context = {
    require() {}, Modules: {OpenAI: "openai", ApplicationStorage: "storage"},
    AppEvents: {Started: "started"},
    VoxEngine: {
      addEventListener(_, fn) { handler = fn; },
      customData() { assert.ok(started); return "diag:00000000-0000-0000-0000-000000000001"; },
      getSecretValue(key) { assert.ok(started); return secrets[key]; },
      callPSTN() { calls++; throw Error("Unexpected phone call"); },
      terminate() { terminated = true; }
    },
    Crypto: {hmac_sha256(key, data) { return crypto.createHmac("sha256", key).update(data).digest("hex"); }},
    Net: {async httpRequestAsync(url) { return {code: url.endsWith("/healthz") ? 200 : 404}; }},
    ApplicationStorage: {async put(_, value) { report = JSON.parse(value); }},
    Logger: {write() {}}
  };
  vm.runInNewContext(fs.readFileSync("voximplant/dispatcher.js", "utf8"), context);
  started = true;
  await handler();
  assert.equal(report.stage, "complete");
  assert.equal(report.hmacHex, true);
  assert.equal(report.health, 200);
  assert.equal(report.bootstrap, 404);
  assert.equal(calls, 0);
  assert.equal(terminated, true);
}
runDiagnostic().catch(error => { console.error(error); process.exitCode = 1; });
