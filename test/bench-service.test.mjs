import assert from "node:assert/strict";
import { cpSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

// The service is CommonJS as the TV runs it; this package is ESM, so it is loaded from a copy.
const bench = fileURLToPath(new URL("../bench", import.meta.url));
const dir = mkdtempSync(path.join(tmpdir(), "bench-service-"));
test.after(() => rmSync(dir, { recursive: true, force: true }));
mkdirSync(path.join(dir, "service"));
cpSync(path.join(bench, "service", "service.js"), path.join(dir, "service", "service.js"));
cpSync(path.join(bench, "compute.js"), path.join(dir, "compute.js"));
writeFileSync(path.join(dir, "package.json"), '{"type":"commonjs"}');
const { handle } = createRequire(import.meta.url)(path.join(dir, "service", "service.js"));

function call(headers) {
  const out = { headers: {} };
  const res = {
    setHeader: (name, value) => (out.headers[name.toLowerCase()] = value),
    writeHead: (status) => (out.status = status),
    end: () => {}
  };
  handle({ url: "/", headers, socket: { remoteAddress: "127.0.0.1" } }, res);
  return out;
}

test("the bench service answers curl, not web pages", () => {
  const plain = call({});
  assert.equal(plain.status, 200);
  assert.equal(plain.headers["access-control-allow-origin"], undefined);
  assert.equal(call({ origin: "https://evil.example" }).status, 403);
});
