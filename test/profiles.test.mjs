import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";

const home = mkdtempSync(path.join(os.tmpdir(), "tv-harness-"));
process.env.TV_HARNESS_HOME = home;
const { listProfiles, loadProfile } = await import("../src/profiles.mjs");
const { serviceCommand } = await import("../src/services.mjs");

test.after(() => rmSync(home, { recursive: true, force: true }));

test("built-in profiles describe a TV", () => {
  const profile = loadProfile("tizen-9");
  assert.equal(profile.tizen, "9.0");
  assert.match(profile.userAgent, /Tizen 9\.0/);
  assert.deepEqual(profile.viewport, { width: 1920, height: 1080 });
  assert.equal(profile.dir, null);
});

test("a private profile extends a built-in one and points at its storage", () => {
  const dir = path.join(home, "home-tv");
  mkdirSync(dir);
  writeFileSync(
    path.join(dir, "profile.json"),
    JSON.stringify({
      extends: "tizen-9",
      name: "Home TV",
      language: "it-IT",
      apps: { nuvio: { storage: "storage.json" } }
    })
  );
  const profile = loadProfile("home-tv");
  assert.equal(profile.name, "Home TV");
  assert.equal(profile.language, "it-IT");
  assert.equal(profile.tizen, "9.0");
  assert.equal(profile.storage.nuvio, path.join(dir, "storage.json"));
  assert.ok(listProfiles().includes("home-tv"));
});

test("an unknown profile names the known ones", () => {
  assert.throws(() => loadProfile("nope"), /Known: .*tizen-9/);
});

test("services run on the profile's Node.js through Volta", () => {
  assert.deepEqual(serviceCommand("18.18.2", { volta: true }), [
    "volta",
    ["run", "--node", "18.18.2", "node"]
  ]);
  assert.deepEqual(serviceCommand("18.18.2", { volta: false }), [process.execPath, []]);
});

test("writes to a read-only host are refused, reads pass", async () => {
  const { isBlockedWrite } = await import("../src/run.mjs");
  const hosts = ["example.invalid"];
  assert.equal(
    isBlockedWrite({ method: "POST", url: "https://api.example.invalid/x" }, hosts),
    true
  );
  assert.equal(isBlockedWrite({ method: "PATCH", url: "https://example.invalid/x" }, hosts), true);
  assert.equal(
    isBlockedWrite({ method: "GET", url: "https://api.example.invalid/x" }, hosts),
    false
  );
  assert.equal(isBlockedWrite({ method: "POST", url: "https://other.invalid/x" }, hosts), false);
  assert.equal(
    isBlockedWrite({ method: "POST", url: "https://notexample.invalid/x" }, hosts),
    false
  );
});

test("each instance has its own session file", async () => {
  const { sessionFile } = await import("../src/run.mjs");
  assert.match(sessionFile(), /session\.json$/);
  assert.match(sessionFile("second"), /session-second\.json$/);
});
