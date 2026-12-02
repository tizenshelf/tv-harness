import assert from "node:assert/strict";
import { execFile, spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

// The command line as a developer runs it, in a home of its own: its
// caches, sessions and private profiles stay out of the real ones, so
// these tests run beside a real harness and beside other test runs.
const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const cli = path.join(root, "bin", "tv-harness.mjs");
const fixture = path.join(root, "test", "fixtures", "app");
const home = mkdtempSync(path.join(os.tmpdir(), "tv-harness-cli-"));
const profiles = path.join(home, "profiles");
const env = {
  ...process.env,
  HOME: home,
  TV_HARNESS_HOME: profiles,
  PLAYWRIGHT_BROWSERS_PATH:
    process.env.PLAYWRIGHT_BROWSERS_PATH || path.join(os.homedir(), ".cache", "ms-playwright")
};
test.after(() => rmSync(home, { recursive: true, force: true }));

function profile(id, settings) {
  mkdirSync(path.join(profiles, id), { recursive: true });
  writeFileSync(path.join(profiles, id, "profile.json"), JSON.stringify(settings));
}

// A profile without the TV's speed, so the tests run at the laptop's.
profile("test-tv", { extends: "tizen-9", performance: null, serviceNode: null });

function tvHarness(...args) {
  return new Promise((resolve) =>
    execFile(process.execPath, [cli, ...args], { env, cwd: home }, (error, stdout, stderr) =>
      resolve({ code: error ? error.code : 0, stdout, stderr })
    )
  );
}

// A running harness: its output lines, a wait for one of them, and a stop.
function start(...args) {
  const child = spawn(
    process.execPath,
    [cli, "run", "--app", fixture, "--headless", "--port", "0", "--cdp-port", "0", ...args],
    { env, cwd: home, stdio: ["ignore", "pipe", "pipe"] }
  );
  const lines = [];
  const waiting = new Set();
  let rest = "";
  const read = (chunk) => {
    const parts = (rest + chunk).split("\n");
    rest = parts.pop();
    for (const line of parts) {
      lines.push(line);
      for (const waiter of waiting) waiter();
    }
  };
  child.stdout.on("data", read);
  child.stderr.on("data", read);
  const exited = new Promise((resolve) => child.on("exit", resolve));
  const line = (pattern) =>
    new Promise((resolve, reject) => {
      const check = () => {
        const found = lines.find((entry) => pattern.test(entry));
        if (found === undefined) return;
        waiting.delete(check);
        resolve(found);
      };
      waiting.add(check);
      exited.then(() => {
        waiting.delete(check);
        reject(new Error(`No line ${pattern} before the harness stopped:\n${lines.join("\n")}`));
      });
      check();
    });
  return {
    lines,
    line,
    ready: line(/ on .* at http:\/\/127\.0\.0\.1:\d+$/),
    async stop() {
      child.kill("SIGTERM");
      return exited;
    }
  };
}

test("a harness on free ports says where it runs and is driven there", async () => {
  const harness = start("--profile", "test-tv", "--instance", "free");
  try {
    const ready = await harness.ready;
    const origin = /at (http:\S+)$/.exec(ready)[1];
    assert.notEqual(new URL(origin).port, "0");
    const session = JSON.parse(
      readFileSync(path.join(home, ".cache", "tv-harness", "session-free.json"), "utf8")
    );
    assert.equal(session.origin, origin);
    assert.notEqual(new URL(session.cdp).port, "0");
    const result = await tvHarness("eval", "location.href", "--instance", "free");
    assert.equal(result.code, 0, result.stderr);
    assert.equal(JSON.parse(result.stdout), `${origin}/index.html`);
  } finally {
    assert.equal(await harness.stop(), 0);
  }
});
