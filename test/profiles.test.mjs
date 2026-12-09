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
  // What the TV would keep goes to the cache.
  assert.equal(profile.dir, path.join(os.homedir(), ".cache", "tv-harness", "profiles", "tizen-9"));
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

test("the DevTools port is read once Chromium wrote it, within a bound", async () => {
  const { devToolsPort } = await import("../src/run.mjs");
  const dir = mkdtempSync(path.join(os.tmpdir(), "tv-harness-port-"));
  const file = path.join(dir, "DevToolsActivePort");
  try {
    // Written after the read began, and first empty, as Chromium may leave it.
    setTimeout(() => writeFileSync(file, ""), 100);
    setTimeout(() => writeFileSync(file, "45123\n/devtools/browser/x\n"), 250);
    assert.equal(await devToolsPort(file), 45123);
    await assert.rejects(devToolsPort(path.join(dir, "never"), 200), /wrote no DevTools port/);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("an app reaches only what its <access> rules allow", async () => {
  const { isAllowedByAccess } = await import("../src/run.mjs");
  const app = "http://127.0.0.1:4000";
  const allowed = (url, rules) => isAllowedByAccess(url, rules, app);
  // No rule: every other origin is refused; the app's own files and data: load.
  assert.equal(allowed("http://127.0.0.1:2790/health", []), false);
  assert.equal(allowed("https://example.invalid/x", []), false);
  assert.equal(allowed(`${app}/index.html`, []), true);
  assert.equal(allowed("data:text/plain,x", []), true);
  // "*": everything.
  const all = [{ origin: "*", subdomains: true }];
  assert.equal(allowed("http://127.0.0.1:2790/health", all), true);
  assert.equal(allowed("wss://example.invalid/x", all), true);
  // An origin: its scheme, host and port; no port is the scheme's default.
  const api = [{ origin: "https://api.example.invalid", subdomains: false }];
  assert.equal(allowed("https://api.example.invalid/v1", api), true);
  assert.equal(allowed("https://api.example.invalid:443/v1", api), true);
  assert.equal(allowed("https://api.example.invalid:8443/v1", api), false);
  assert.equal(allowed("http://api.example.invalid/v1", api), false);
  assert.equal(allowed("https://cdn.api.example.invalid/v1", api), false);
  assert.equal(allowed("https://notapi.example.invalid/v1", api), false);
  const service = [{ origin: "http://127.0.0.1:2790", subdomains: false }];
  assert.equal(allowed("http://127.0.0.1:2790/health", service), true);
  assert.equal(allowed("http://127.0.0.1:2791/health", service), false);
  // subdomains="true" adds the hosts under it.
  const tree = [{ origin: "https://example.invalid", subdomains: true }];
  assert.equal(allowed("https://cdn.example.invalid/x", tree), true);
  assert.equal(allowed("https://badexample.invalid/x", tree), false);
  // A rule that is no origin allows nothing.
  assert.equal(
    allowed("https://example.invalid/x", [{ origin: "example", subdomains: true }]),
    false
  );
});

test("each instance has its own session file", async () => {
  const { sessionFile } = await import("../src/run.mjs");
  assert.match(sessionFile(), /session\.json$/);
  assert.match(sessionFile("second"), /session-second\.json$/);
});

test("the Tizen 9 profile carries the measured speed of its TV", async () => {
  const { chromiumArgs, describe } = await import("../src/performance.mjs");
  const { performance } = loadProfile("tizen-9");
  assert.ok(performance.cpuSlowdown > 1);
  assert.ok(chromiumArgs(performance).includes("--js-flags=--max-old-space-size=347"));
  assert.ok(chromiumArgs(performance).includes("--disable-gpu"));
  assert.match(describe(performance), /CPU 7x slower, 22x while the app starts, 92 Mbit\/s/);
  assert.match(describe(null), /full speed/);
  assert.match(describe({ chromiumArgs: ["--disable-gpu"] }), /full speed/);
  assert.deepEqual(chromiumArgs(null), []);
});

test("services and the browser run under a CPU quota only when asked and possible", async () => {
  const { throttledCommand } = await import("../src/services.mjs");
  const { browserExecutable } = await import("../src/performance.mjs");
  const node = ["node", ["--x"]];
  assert.deepEqual(throttledCommand(node, 0, { systemd: true }), node);
  assert.deepEqual(throttledCommand(node, 24, { systemd: false }), node);
  const [command, args] = throttledCommand(node, 24, { systemd: true });
  assert.equal(command, "systemd-run");
  assert.ok(args.includes("CPUQuota=24%"));
  assert.deepEqual(args.slice(-2), ["node", "--x"]);
  assert.equal(
    browserExecutable({ browserCpuPercent: 80 }, "/c", home, { systemd: false }),
    undefined
  );
  assert.equal(browserExecutable({}, "/c", home, { systemd: true }), undefined);
  const wrapper = browserExecutable({ browserCpuPercent: 80 }, "/c", home, { systemd: true });
  const { readFileSync } = await import("node:fs");
  assert.match(readFileSync(wrapper, "utf8"), /CPUQuota=80% .* "\/c" "\$@"/);
});

test("perf reads key specs and sums up frames, keys and long tasks", async () => {
  const { parseKeys, summarize } = await import("../src/perf.mjs");
  assert.deepEqual(parseKeys("ArrowRight*2, Enter"), ["ArrowRight", "ArrowRight", "Enter"]);
  assert.throws(() => parseKeys("Enter*0"));
  const report = summarize({
    frames: [16, 17, 40, 16],
    responses: [
      { key: "ArrowRight", index: 0, handler: 2, paint: 30 },
      { key: "ArrowRight", index: 1, handler: 50, paint: 90 }
    ],
    longTasks: [60, 120]
  });
  assert.equal(report.keys, 2);
  assert.equal(report.response.max, 90);
  assert.match(report.response.slowest[0], /ArrowRight#1 90 ms \(handler 50\)/);
  assert.equal(report.frames.over20, 25);
  assert.deepEqual(report.longTasks, { count: 2, totalMs: 180, max: 120 });
});

test("a CPU profile is summed up as self time per function, idle left out", async () => {
  const { topFunctions } = await import("../src/perf.mjs");
  const frame = (functionName, lineNumber) => ({
    functionName,
    url: "http://x/app.js",
    lineNumber
  });
  const busiest = topFunctions({
    nodes: [
      { id: 1, callFrame: frame("(idle)", 0) },
      { id: 2, callFrame: frame("focusNode", 9) },
      { id: 3, callFrame: frame("render", 19) }
    ],
    // Each sample lasts until the next one: the next delta is its time.
    samples: [1, 2, 2, 3, 1],
    timeDeltas: [0, 4000, 6000, 1000, 2000]
  });
  assert.deepEqual(busiest, [
    { place: "focusNode app.js:10", ms: 7 },
    { place: "render app.js:20", ms: 2 }
  ]);
});

test("recordings cover the internet only and are named safely", async () => {
  const { INTERNET_ONLY, harFile } = await import("../src/run.mjs");
  assert.ok(INTERNET_ONLY.test("https://image.tmdb.org/t/p/w342/x.jpg"));
  assert.ok(!INTERNET_ONLY.test("http://127.0.0.1:4180/index.html"));
  assert.ok(!INTERNET_ONLY.test("http://localhost:2710/health"));
  assert.ok(!INTERNET_ONLY.test("http://[::1]:2711/"));
  // Kept with the private profile, never in the repository.
  mkdirSync(path.join(home, "rec-tv"));
  writeFileSync(path.join(home, "rec-tv", "profile.json"), JSON.stringify({ extends: "tizen-9" }));
  const profile = loadProfile("rec-tv");
  assert.equal(harFile(profile, "home-1"), path.join(home, "rec-tv", "recordings", "home-1.zip"));
  assert.throws(() => harFile(profile, "../x"));
});

test("the TV's /home/owner is a profile folder for services and the page", async () => {
  const { spawnSync } = await import("node:child_process");
  const { readFileSync } = await import("node:fs");
  const { privateFile, readPrivateText, ensureAppDataDir } = await import("../src/owner-home.mjs");
  const owner = path.join(home, "owner-test");
  ensureAppDataDir(owner, "Example001");
  // A service writes where the TV keeps the app's data and the share folder.
  const service = path.join(home, "write-service.cjs");
  writeFileSync(
    service,
    `module.exports.onStart = function () {
      var fs = require("fs");
      fs.writeFileSync("/home/owner/apps_rw/Example001/data/token", "secret");
      fs.mkdirSync("/opt/usr/home/owner/share/app", { recursive: true });
      fs.writeFileSync("/opt/usr/home/owner/share/app/plan.json", "{}");
      process.exit(0);
    };`
  );
  const run = spawnSync(process.execPath, [path.resolve("src/service-runner.cjs"), service], {
    env: { ...process.env, TV_HARNESS_OWNER_HOME: owner },
    encoding: "utf8"
  });
  assert.equal(run.status, 0, run.stderr);
  assert.equal(readFileSync(path.join(owner, "share", "app", "plan.json"), "utf8"), "{}");
  // The page reads the private file as wgt-private, and nothing outside it.
  assert.equal(readPrivateText(owner, "Example001", "wgt-private/token"), "secret");
  assert.equal(readPrivateText(owner, "Example001", "wgt-private/missing"), null);
  assert.equal(privateFile(owner, "Example001", "wgt-private/../../Other001/data/x"), null);
  assert.equal(privateFile(owner, "Example001", "documents/x"), null);
});

test("an app starts under a harder CPU slowdown, then runs at the steady one", async () => {
  const { startupPlan } = await import("../src/performance.mjs");
  assert.deepEqual(startupPlan({ cpuSlowdown: 7, startupCpuSlowdown: 22, startupMs: 3500 }), {
    steady: 7,
    startup: 22,
    startupMs: 3500
  });
  assert.deepEqual(startupPlan({ cpuSlowdown: 7 }), { steady: 7, startup: 7, startupMs: 0 });
  assert.deepEqual(startupPlan(null), { steady: 1, startup: 1, startupMs: 0 });
});

test("replay leaves out images recorded with an empty body", async () => {
  const { withoutEmptyImages } = await import("../src/run.mjs");
  const entry = (url, mimeType, file, status = 200) => ({
    request: { url },
    response: { status, content: { mimeType, _file: file } }
  });
  const har = {
    log: {
      entries: [
        entry("https://img.example.invalid/cut.jpg", "image/jpeg", "empty.jpg"),
        entry("https://img.example.invalid/ok.jpg", "image/jpeg", "full.jpg"),
        entry("https://api.example.invalid/empty", "application/json", "empty.json"),
        entry("https://img.example.invalid/moved.jpg", "image/jpeg", "empty.jpg", 304),
        // Cut short before any body came: no file at all.
        {
          request: { url: "https://img.example.invalid/cut.png" },
          response: { status: 200, content: { mimeType: "image/png" } }
        },
        // Small enough to be kept in the recording itself.
        {
          request: { url: "https://img.example.invalid/inline.gif" },
          response: { status: 200, content: { mimeType: "image/gif", text: "R0lGOD" } }
        },
        // No type at all: not an image.
        { request: { url: "https://api.example.invalid/blank" }, response: { status: 200 } }
      ]
    }
  };
  const sizes = { "empty.jpg": 0, "full.jpg": 1200, "empty.json": 0 };
  const { har: kept, dropped } = withoutEmptyImages(har, (name) => sizes[name]);
  assert.equal(dropped, 2);
  assert.deepEqual(
    kept.log.entries.map((item) => item.request.url),
    [
      "https://img.example.invalid/ok.jpg",
      "https://api.example.invalid/empty",
      "https://img.example.invalid/moved.jpg",
      "https://img.example.invalid/inline.gif",
      "https://api.example.invalid/blank"
    ]
  );
});

test("perf without keys, frames or long tasks reports zeros", async () => {
  const { parseKeys, summarize, topFunctions } = await import("../src/perf.mjs");
  assert.deepEqual(parseKeys(undefined), []);
  assert.deepEqual(summarize({}), {
    keys: 0,
    response: { p50: 0, p95: 0, max: 0, slowest: [] },
    frames: { count: 0, p50: 0, p95: 0, max: 0, over20: 0, over34: 0 },
    longTasks: { count: 0, totalMs: 0, max: 0 }
  });
  // A profile without samples has no busiest function; the last sample
  // has no time after it.
  assert.deepEqual(topFunctions({ nodes: [] }), []);
  const frame = { functionName: "", url: "http://x/app.js", lineNumber: 0 };
  assert.deepEqual(
    topFunctions({ nodes: [{ id: 1, callFrame: frame }], samples: [1, 1], timeDeltas: [0, 3000] }),
    [{ place: "(anonymous) app.js:1", ms: 3 }]
  );
});

test("speed figures stand alone: a heap without arguments, a start-up without its length", async () => {
  const { chromiumArgs, startupPlan } = await import("../src/performance.mjs");
  assert.deepEqual(chromiumArgs({ jsHeapMB: 256 }), ["--js-flags=--max-old-space-size=256"]);
  assert.deepEqual(startupPlan({ cpuSlowdown: 2, startupCpuSlowdown: 4 }), {
    steady: 2,
    startup: 4,
    startupMs: 2500
  });
});
