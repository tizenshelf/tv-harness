import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

const runner = fileURLToPath(new URL("../src/service-runner.cjs", import.meta.url));
const dir = mkdtempSync(path.join(os.tmpdir(), "tv-harness-services-"));
test.after(() => rmSync(dir, { recursive: true, force: true }));

test("a service runs as CommonJS even inside an ES module project", () => {
  const app = path.join(dir, "module-project", "app");
  mkdirSync(path.join(app, "service"), { recursive: true });
  writeFileSync(path.join(dir, "module-project", "package.json"), '{ "type": "module" }');
  writeFileSync(path.join(app, "service", "lib.js"), "﻿module.exports = 'lib';\n");
  writeFileSync(
    path.join(app, "service", "service.js"),
    `module.exports.onStart = function () {
      console.log("started with " + require("./lib.js"));
    };`
  );
  const run = spawnSync(process.execPath, [runner, path.join(app, "service", "service.js")], {
    encoding: "utf8"
  });
  assert.equal(run.stderr, "");
  assert.equal(run.stdout, "started with lib\n");
});
