import assert from "node:assert/strict";
import { execFile, spawn } from "node:child_process";
import {
  cpSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  rmSync,
  statSync,
  symlinkSync,
  writeFileSync
} from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";
import { chromium } from "playwright-core";
import { measure } from "./browser.mjs";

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
const running = new Set();
test.after(() => {
  for (const child of running) child.kill("SIGKILL");
  rmSync(home, { recursive: true, force: true });
});

function profile(id, settings) {
  mkdirSync(path.join(profiles, id), { recursive: true });
  writeFileSync(path.join(profiles, id, "profile.json"), JSON.stringify(settings));
}

// Profiles without the TV's speed, so the tests run at the laptop's.
const AT_LAPTOP_SPEED = { extends: "tizen-9", performance: null, serviceNode: null };
profile("test-tv", AT_LAPTOP_SPEED);

function tvHarness(...args) {
  return new Promise((resolve) =>
    execFile(process.execPath, [cli, ...args], { env, cwd: home }, (error, stdout, stderr) =>
      resolve({ code: error ? error.code : 0, stdout, stderr })
    )
  );
}

// A running harness: its output lines, a wait for one of them, and a stop.
function start(...args) {
  return startApp(fixture, ...args);
}

function startApp(app, ...args) {
  const child = spawn(
    process.execPath,
    [cli, "run", "--app", app, "--port", "0", "--cdp-port", "0", ...args],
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
  running.add(child);
  const exited = new Promise((resolve) => child.on("exit", resolve));
  exited.then(() => running.delete(child));
  // A line that never comes fails after 30 s instead of hanging the run.
  const line = (pattern) =>
    new Promise((resolve, reject) => {
      const fail = (why) => {
        waiting.delete(check);
        clearTimeout(timer);
        reject(new Error(`No line ${pattern} ${why}:\n${lines.join("\n")}`));
      };
      const check = () => {
        const found = lines.find((entry) => pattern.test(entry));
        if (found === undefined) return;
        waiting.delete(check);
        clearTimeout(timer);
        resolve(found);
      };
      const timer = setTimeout(() => fail("within 30 s"), 30000);
      waiting.add(check);
      exited.then(() => fail("before the harness stopped"));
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
  // The TV's own figures, turned off by --full-speed.
  profile("fast-tv", { extends: "tizen-9", serviceNode: null });
  const harness = start("--headless", "--profile", "fast-tv", "--instance", "free", "--full-speed");
  try {
    const ready = await harness.ready;
    assert.ok(harness.lines.some((line) => / speed: full speed/.test(line)));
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
    // An expression without a value still answers JSON.
    const nothing = await tvHarness("eval", "void 0", "--instance", "free");
    assert.equal(nothing.stdout, "null\n");
    // An app that navigated away from the harness can no longer be driven.
    await tvHarness("eval", "location.href = 'about:blank'", "--instance", "free");
    const away = await tvHarness("eval", "1", "--instance", "free");
    assert.equal(away.code, 1);
    assert.equal(away.stderr, "No app page in the running harness\n");
  } finally {
    assert.equal(await harness.stop(), 0, harness.lines.join("\n"));
  }
  const after = await tvHarness("eval", "1", "--instance", "free");
  assert.equal(after.code, 1);
  assert.equal(after.stderr, 'No harness is running as instance "free"\n');
  const none = await tvHarness("shot", "tv.png");
  assert.equal(none.stderr, 'No harness is running as instance "default"\n');
});

// A storage seeded on the blank page waited 30 s headless for a window
// that never opens, in two of these three runs; well within that, the
// app is up.
test(
  "a fresh browser profile gets the app's saved storage, kept until reset",
  { timeout: 45000 },
  async () => {
    profile("stored-tv", {
      ...AT_LAPTOP_SPEED,
      apps: { example: { storage: "example.json" }, plain: { storage: "plain.json" } }
    });
    writeFileSync(
      path.join(profiles, "stored-tv", "example.json"),
      JSON.stringify({ localStorage: { seeded: "from the profile" } })
    );
    writeFileSync(
      path.join(profiles, "stored-tv", "plain.json"),
      JSON.stringify({ seeded: "plain" })
    );
    const run = async (args, script) => {
      const harness = start(
        "--headless",
        "--profile",
        "stored-tv",
        "--instance",
        "stored",
        ...args
      );
      try {
        const port = new URL(/at (http:\S+)$/.exec(await harness.ready)[1]).port;
        const result = await tvHarness("eval", script, "--instance", "stored");
        assert.equal(result.code, 0, result.stderr);
        return { port, result: JSON.parse(result.stdout), lines: harness.lines };
      } finally {
        assert.equal(await harness.stop(), 0, harness.lines.join("\n"));
      }
    };
    // The first run also records the network and the second replays it:
    // the app reached nothing outside, so nothing is left out.
    const first = await run(
      ["--storage-app", "example", "--record", "stored"],
      "[window.startedWith, localStorage.setItem('seeded', 'changed by the app')][0]"
    );
    assert.equal(first.result, "from the profile");
    assert.ok(
      first.lines.some((line) => /storage seeded from the profile \(1 entries\)/.test(line))
    );
    // Storage belongs to the origin: the next run takes the port the first
    // one was given.
    const second = await run(
      ["--storage-app", "example", "--port", first.port, "--replay", "stored"],
      "window.startedWith"
    );
    assert.equal(second.result, "changed by the app");
    assert.ok(second.lines.some((line) => /replaying the network from "stored"/.test(line)));
    assert.ok(!second.lines.some((line) => /empty image answers/.test(line)));
    const reset = await run(["--storage-app", "plain", "--reset-storage"], "window.startedWith");
    assert.equal(reset.result, "plain");
  }
);

// The harness's own browser, reached as the commands reach it, with its
// page measured for coverage while the commands run.
async function attach(instance) {
  const session = JSON.parse(
    readFileSync(path.join(home, ".cache", "tv-harness", `session-${instance}.json`), "utf8")
  );
  const browser = await chromium.connectOverCDP(session.cdp);
  const [page] = browser.contexts()[0].pages();
  const saved = await measure(page);
  return {
    page,
    session,
    async detach() {
      await saved();
      await browser.close();
    }
  };
}

// For what happens after the harness answered: a file a service writes
// when it stops, a window the harness resizes.
async function until(check, what) {
  for (let tries = 0; tries < 400; tries += 1) {
    if (await check()) return;
    await new Promise((resolve) => setTimeout(resolve, 25));
  }
  throw new Error(`Gave up waiting for ${what}`);
}

const pngSize = (file) => {
  const png = readFileSync(file);
  return [png.readUInt32BE(16), png.readUInt32BE(20)];
};

// "The internet" for the app: a server outside the hosts the harness
// treats as its own, which counts the answers it gives.
async function internet() {
  let count = 0;
  const server = http.createServer((request, response) => {
    count += 1;
    if (request.url === "/empty.png") {
      response.writeHead(200, { "Content-Type": "image/png" });
      response.end();
      return;
    }
    response.writeHead(200, { "Content-Type": "text/plain", "Access-Control-Allow-Origin": "*" });
    response.end(`${request.method} ${request.url} ${count}`);
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.2", resolve));
  return { url: `http://127.0.0.2:${server.address().port}`, server };
}

// The profile names its browser build under ~, as a private profile does.
symlinkSync(chromium.executablePath(), path.join(home, "chrome"));
profile("main-tv", {
  ...AT_LAPTOP_SPEED,
  browser: "~/chrome",
  readOnlyHosts: ["127.0.0.2"],
  readOnlyReadPaths: ["/pull"]
});

test("a running harness is driven from the command line", async (t) => {
  const net = await internet();
  let watched;
  const harness = start("--headless", "--profile", "main-tv", "--instance", "main");
  const run = (...args) => tvHarness(...args, "--instance", "main");
  const evaluate = async (expression) => {
    const result = await run("eval", expression);
    assert.equal(result.code, 0, result.stderr);
    return JSON.parse(result.stdout);
  };
  try {
    await harness.ready;
    assert.ok(harness.lines.some((line) => /speed: full speed/.test(line)));
    watched = await attach("main");

    await t.test("eval answers with the expression's value as JSON", async () => {
      assert.deepEqual(await evaluate("({ width: innerWidth, ua: navigator.userAgent })"), {
        width: 1920,
        ua: "Mozilla/5.0 (SMART-TV; LINUX; Tizen 9.0) AppleWebKit/537.36 (KHTML, like Gecko) 120.0.6099.5/9.0 TV Safari/537.36"
      });
      // A frame inside the app is not the app.
      await evaluate(
        "(function () { var f = document.createElement('iframe'); f.src = 'about:blank'; document.body.appendChild(f); return true; })()"
      );
      assert.equal(await evaluate("window.codes !== undefined"), true);
      const failed = await run("eval", "missing.value");
      assert.equal(failed.code, 1);
      assert.match(failed.stderr, /missing is not defined/);
    });

    await t.test("key presses remote keys in the app", async () => {
      await evaluate("window.codes.length = 0");
      const pressed = await run("key", "ArrowDown", "3");
      assert.equal(pressed.code, 0, pressed.stderr);
      assert.equal((await run("key", "Back")).code, 0);
      assert.deepEqual(await evaluate("window.codes"), [40, 40, 40, 10009]);
      const typo = await run("key", "Down");
      assert.equal(typo.code, 1);
      assert.match(typo.stderr, /Unknown remote key "Down"/);
    });

    await t.test("Enter is only sent while what the caller names has focus", async () => {
      await evaluate("window.codes.length = 0");
      const blind = await run("key", "Enter");
      assert.equal(blind.code, 1);
      assert.match(blind.stderr, /needs --expect/);
      const wrong = await run("key", "Enter", "--expect", "#no-such-button");
      assert.equal(wrong.code, 1);
      assert.match(wrong.stderr, /not sent/);
      assert.deepEqual(await evaluate("window.codes"), []);
      const right = await run("key", "Enter", "--expect", "body");
      assert.equal(right.code, 0, right.stderr);
      assert.deepEqual(await evaluate("window.codes"), [13]);
    });

    await t.test("shot saves the screen at the TV's resolution", async () => {
      const named = await run("shot", path.join(home, "named.png"));
      assert.equal(named.stdout, `${path.join(home, "named.png")}\n`);
      assert.deepEqual(pngSize(path.join(home, "named.png")), [1920, 1080]);
      assert.equal((await run("shot")).stdout, "tv.png\n");
      assert.deepEqual(pngSize(path.join(home, "tv.png")), [1920, 1080]);
    });

    await t.test("marks lists the app's performance marks", async () => {
      const result = await run("marks");
      const [mark] = JSON.parse(result.stdout);
      assert.equal(mark.name, "app-ready");
      assert.ok(Number.isInteger(mark.at));
    });

    await t.test("perf reports each key, the frames and long tasks", async () => {
      // Enter keeps the main thread busy, as a slow screen would.
      await evaluate(`document.addEventListener("keydown", function busyEnter(event) {
        const until = Date.now() + 120;
        if (event.keyCode === 13) while (Date.now() < until);
      })`);
      const result = await run(
        "perf",
        "ArrowRight*2,Enter",
        "--interval",
        "50",
        "--settle",
        "500",
        "--expect",
        "body"
      );
      assert.equal(result.code, 0, result.stderr);
      const report = JSON.parse(result.stdout);
      assert.equal(report.keys, 3);
      assert.equal(report.response.slowest.length, 3);
      assert.match(report.response.slowest[0], /^Enter#2 /);
      assert.ok(report.frames.count > 0);
      assert.ok(report.longTasks.count >= 1 && report.longTasks.max >= 100, report.longTasks);
      assert.ok(report.perKey.domNodes > 0);
      assert.equal(report.busiest, undefined);
      assert.equal(report.render, undefined);
      assert.deepEqual((await evaluate("window.codes")).slice(-3), [39, 39, 13]);
      const refused = await run("perf", "ArrowRight,Enter", "--expect", "#nowhere");
      assert.equal(refused.code, 1);
      assert.match(refused.stderr, /Enter not sent, after 1 keys/);
    });

    await t.test("perf --profile saves a CPU profile and lists the busiest functions", async () => {
      // Its profiler ends the browser's precise coverage as it leaves, so
      // the measurement is restarted after it.
      await watched.detach();
      const cpuProfile = path.join(home, "keys.cpuprofile");
      const result = await run(
        "perf",
        "Enter",
        "--expect",
        "body",
        "--settle",
        "100",
        "--profile",
        cpuProfile
      );
      watched = await attach("main");
      assert.equal(result.code, 0, result.stderr);
      const report = JSON.parse(result.stdout);
      // Busiest first (the busy handler, or the dispatch that ran it, as
      // the sampler sees it).
      const times = report.busiest.map((entry) => entry.ms);
      assert.ok(times.length > 0 && times[0] > 0, JSON.stringify(report.busiest));
      assert.deepEqual(
        times,
        [...times].sort((a, b) => b - a)
      );
      assert.ok(JSON.parse(readFileSync(cpuProfile, "utf8")).nodes.length > 0);
    });

    await t.test("perf --render adds raster, layers and animations per key", async () => {
      await evaluate(`(() => {
        const box = document.createElement("div");
        box.style.cssText = "width:400px;height:300px;background:#123;transition:width 0.2s";
        document.body.appendChild(box);
        document.addEventListener("keydown", () => {
          box.style.width = box.style.width === "500px" ? "400px" : "500px";
          const layer = document.createElement("div");
          layer.className = " card  focused extra";
          layer.style.cssText = "will-change:transform;width:200px;height:200px;background:#321";
          document.body.appendChild(layer);
        });
      })()`);
      const result = await run(
        "perf",
        "ArrowUp*2",
        "--interval",
        "250",
        "--settle",
        "300",
        "--render"
      );
      assert.equal(result.code, 0, result.stderr);
      const { render } = JSON.parse(result.stdout);
      assert.ok(render.perKey.rasterTiles > 0);
      assert.ok(render.perKey.layerBirths > 0);
      assert.ok(render.perKey.mainThreadTransitions > 0);
      // A layer is named by its element and first two classes.
      assert.ok(render.births.some((name) => /^div\.card\.focused 200x200 x\d+$/.test(name)));
      assert.ok(render.frames.count > 0);
    });

    await t.test("perf --budget checks a screen's budget and fails over it", async () => {
      const budgets = path.join(home, "budgets.json");
      writeFileSync(
        budgets,
        JSON.stringify({
          roomy: {
            keys: "ArrowDown*2",
            interval: 50,
            settle: 100,
            rasterTilesPerKey: 1e6,
            longTaskMs: 1e6,
            framesCompletePct: 0
          },
          tight: { keys: "ArrowDown", interval: 50, settle: 100, layerBirthsPerKey: -1 }
        })
      );
      const roomy = await run("perf", "--budget", budgets, "--screen", "roomy");
      assert.equal(roomy.code, 0, roomy.stderr);
      const report = JSON.parse(roomy.stdout);
      assert.equal(report.keys, 2);
      assert.deepEqual(report.budget, { screen: "roomy", over: [] });
      // Keys given on the command line replace the screen's.
      const tight = await run(
        "perf",
        "Enter*3",
        "--expect",
        "body",
        "--budget",
        budgets,
        "--screen",
        "tight"
      );
      assert.equal(tight.code, 1);
      const over = JSON.parse(tight.stdout);
      assert.equal(over.keys, 3);
      assert.match(over.budget.over[0], /^layerBirthsPerKey \S+ > -1$/);
      const missing = await run("perf", "--budget", budgets, "--screen", "nope");
      assert.equal(missing.code, 1);
      assert.match(missing.stderr, /No budget for screen "nope"/);
    });

    await t.test("perf still measures keys on an engine without long task timing", async () => {
      await evaluate("window.PerformanceObserver = function () { throw new TypeError(); }");
      const result = await run("perf", "ArrowLeft", "--interval", "50", "--settle", "100");
      assert.equal(result.code, 0, result.stderr);
      const report = JSON.parse(result.stdout);
      assert.equal(report.keys, 1);
      assert.deepEqual(report.longTasks, { count: 0, totalMs: 0, max: 0 });
    });

    await t.test("the app's Web Service runs with the TV's /home/owner", async () => {
      const launched = await evaluate(`new Promise((resolve, reject) =>
        tizen.application.launch("Example001.Worker", () => resolve("launched"), reject))`);
      assert.equal(launched, "launched");
      const port = /listening on (\d+)$/.exec(await harness.line(/\[Worker\] listening on/))[1];
      assert.ok(harness.lines.some((line) => /\[Worker\] started$/.test(line)));
      const share = path.join(profiles, "main-tv", "owner", "share");
      assert.equal(readFileSync(path.join(share, "worker-port"), "utf8"), port);
      assert.equal(await (await fetch(`http://127.0.0.1:${port}/ping`)).text(), "service /ping");
      // Launched again, it is the same service.
      assert.equal(
        await evaluate(`new Promise((resolve) =>
          tizen.application.launch("Example001.Worker", () => resolve("launched")))`),
        "launched"
      );
      assert.equal(harness.lines.filter((line) => /\[Worker\] started$/.test(line)).length, 1);
      // A test can ask which services run.
      assert.deepEqual(
        await evaluate(`fetch("/__harness/services", { method: "POST" }).then((r) => r.json())`),
        { running: ["Example001.Worker"] }
      );
      // The page reads what the service keeps in the app's private folder.
      assert.equal(
        await evaluate(`tizen.filesystem.openFile("wgt-private/token", "r").readString()`),
        "from the service"
      );
    });

    await t.test("the profile's read-only hosts refuse writes, unless they are reads", async () => {
      const call = (method, route) =>
        evaluate(`fetch("${net.url}${route}", { method: "${method}" }).then(
          (response) => response.text(),
          () => "refused"
        )`);
      assert.match(await call("GET", "/data"), /^GET \/data \d+$/);
      assert.equal(await call("POST", "/data"), "refused");
      assert.match(await call("POST", "/pull/list"), /^POST \/pull\/list \d+$/);
      await harness.line(/\[read-only\] POST 127\.0\.0\.2\/data refused/);
    });

    await t.test("the page's errors show in the harness's output", async () => {
      await evaluate(
        `console.error("broken"); setTimeout(() => { throw new Error("thrown later"); })`
      );
      await harness.line(/\[page error\] broken$/);
      await harness.line(/\[page error\] thrown later$/);
    });

    await t.test("hiding and exiting the app show in the output", async () => {
      await evaluate("tizen.application.getCurrentApplication().hide()");
      await harness.line(/ app hidden$/);
      await evaluate("tizen.application.getCurrentApplication().exit()");
      await harness.line(/ app exited$/);
    });
  } finally {
    await watched?.detach();
    assert.equal(await harness.stop(), 0, harness.lines.join("\n"));
    net.server.close();
  }
  // Stopping the harness stops the services it started.
  const stopped = path.join(profiles, "main-tv", "owner", "share", "worker-stopped");
  await until(() => existsSync(stopped), "the service to stop");
});

test("in a window the app runs in a TV-sized frame that keeps the TV's shape", async () => {
  // A window without a display: new headless Chromium keeps real windows.
  profile("window-tv", {
    ...AT_LAPTOP_SPEED,
    performance: { chromiumArgs: ["--headless=new"] },
    apps: { example: { storage: "example.json" } }
  });
  writeFileSync(
    path.join(profiles, "window-tv", "example.json"),
    JSON.stringify({ seeded: "in a window" })
  );
  const harness = start(
    "--profile",
    "window-tv",
    "--instance",
    "window",
    "--storage-app",
    "example"
  );
  const run = (...args) => tvHarness(...args, "--instance", "window");
  const evaluate = async (expression) => JSON.parse((await run("eval", expression)).stdout);
  let watched;
  try {
    await harness.ready;
    watched = await attach("window");
    const { page } = watched;
    const cdp = await page.context().newCDPSession(page);
    const { windowId } = await cdp.send("Browser.getWindowForTarget");
    const inner = () => page.evaluate(() => [globalThis.innerWidth, globalThis.innerHeight]);
    // The window opens at half the TV's size (--scale 0.5) on the screen
    // page, which shows the app's title; the app sees the whole TV.
    assert.deepEqual(await inner(), [960, 540]);
    assert.match(page.url(), /\/__harness\/screen$/);
    await page.frameLocator("#tv").locator("#field").waitFor();
    assert.equal(await page.title(), "Example TV");
    assert.deepEqual(await evaluate("[innerWidth, innerHeight, window.startedWith]"), [
      1920,
      1080,
      "in a window"
    ]);
    // Keys typed in the window go to the app.
    await page.keyboard.press("Escape");
    await run("key", "Enter", "--expect", "#field");
    assert.deepEqual(await evaluate("window.codes"), [10009, 13]);
    // A screenshot is at the TV's resolution, and the window is scaled
    // back afterwards.
    const file = path.join(home, "window.png");
    assert.equal((await run("shot", file)).code, 0);
    assert.deepEqual(pngSize(file), [1920, 1080]);
    assert.match(await page.$eval("#tv", (frame) => frame.style.transform), /scale\(0\.5\)/);
    // Resized, the window settles back at the TV's 16:9.
    await cdp.send("Browser.setWindowBounds", { windowId, bounds: { width: 1000, height: 700 } });
    await until(async () => {
      const [width, height] = await inner();
      return width === 1000 && height === 563;
    }, "the window to take the TV's shape");
  } finally {
    await watched?.detach();
    assert.equal(await harness.stop(), 0, harness.lines.join("\n"));
  }
  assert.ok(harness.lines.some((line) => /storage seeded from the profile/.test(line)));
  assert.ok(harness.lines.some((line) => /speed: full speed/.test(line)));
});

test("a recording replays the internet's answers, the rest goes to the network", async () => {
  const net = await internet();
  const fetchText = (route, method = "GET") =>
    `fetch("${net.url}${route}", { method: "${method}" }).then((response) => response.text(), () => "refused")`;
  const recording = start(
    "--headless",
    "--profile",
    "main-tv",
    "--instance",
    "rec",
    "--record",
    "home",
    "--verbose"
  );
  try {
    await recording.ready;
    await recording.line(/recording the network as "home"/);
    const answer = await tvHarness("eval", fetchText("/data"), "--instance", "rec");
    assert.match(JSON.parse(answer.stdout), /^GET \/data \d+$/);
    await tvHarness(
      "eval",
      `fetch("${net.url}/empty.png").then((r) => r.status)`,
      "--instance",
      "rec"
    );
    // --verbose logs every console line, not just errors.
    await tvHarness("eval", `console.log("said")`, "--instance", "rec");
    await recording.line(/\[page\] said$/);
    var recorded = JSON.parse(answer.stdout);
  } finally {
    assert.equal(await recording.stop(), 0);
  }
  const file = path.join(profiles, "main-tv", "recordings", "home.zip");
  assert.equal(statSync(file).mode & 0o777, 0o600);

  const replay = start(
    "--headless",
    "--profile",
    "main-tv",
    "--instance",
    "rec",
    "--replay",
    "home",
    "--writes"
  );
  try {
    await replay.ready;
    await replay.line(/replaying the network from "home"/);
    // The image recorded without a body comes from the network again.
    await replay.line(/replay: 1 empty image answers go to the network/);
    const evaluate = async (expression) =>
      JSON.parse((await tvHarness("eval", expression, "--instance", "rec")).stdout);
    // The server would count on; the recording answers as it did.
    assert.equal(await evaluate(fetchText("/data")), recorded);
    assert.match(await evaluate(fetchText("/fresh")), /^GET \/fresh \d+$/);
    // --writes lets writes through to the read-only hosts.
    assert.match(await evaluate(fetchText("/data", "POST")), /^POST \/data \d+$/);
  } finally {
    assert.equal(await replay.stop(), 0);
    net.server.close();
  }

  const missing = await tvHarness(
    "run",
    "--app",
    fixture,
    "--profile",
    "main-tv",
    "--replay",
    "nope",
    "--headless",
    "--port",
    "0",
    "--cdp-port",
    "0",
    "--instance",
    "nope"
  );
  assert.equal(missing.code, 1);
  assert.match(missing.stderr, /No recording "nope" for this profile/);
});

test("an app without <access> rules cannot reach its service or the internet", async () => {
  const net = await internet();
  const app = path.join(home, "no-access-app");
  cpSync(fixture, app, { recursive: true });
  const config = path.join(app, "config.xml");
  writeFileSync(config, readFileSync(config, "utf8").replace(/\s*<access\b[^>]*>/, ""));
  const harness = startApp(app, "--headless", "--instance", "closed");
  const evaluate = async (expression) =>
    JSON.parse((await tvHarness("eval", expression, "--instance", "closed")).stdout);
  try {
    await harness.ready;
    await harness.line(/access rules: none$/);
    await evaluate(
      `new Promise((resolve) => tizen.application.launch("Example001.Worker", resolve))`
    );
    const port = /listening on (\d+)$/.exec(await harness.line(/\[Worker\] listening on/))[1];
    const reach = (url) => evaluate(`fetch("${url}").then(() => "reached", () => "refused")`);
    assert.equal(await reach(`http://127.0.0.1:${port}/ping`), "refused");
    assert.equal(await reach(`${net.url}/data`), "refused");
    await harness.line(new RegExp(`\\[access\\] http://127\\.0\\.0\\.1:${port} refused`));
    // Its own files still load.
    assert.equal(await evaluate(`fetch("config.xml").then((r) => r.status)`), 200);
  } finally {
    await harness.stop();
    net.server.close();
  }
});

test("the command line explains itself and refuses what it cannot run", async () => {
  const usage = await tvHarness();
  assert.equal(usage.code, 0);
  assert.match(usage.stdout, /^tv-harness <command>/);
  const unknown = await tvHarness("dance");
  assert.equal(unknown.code, 2);
  assert.match(unknown.stdout, /^tv-harness <command>/);
  const listed = await tvHarness("profiles");
  // Built-in and private ones, sorted.
  const names = listed.stdout.trim().split("\n");
  assert.deepEqual(names, [...names].sort());
  for (const name of ["test-tv", "tizen-3.0", "tizen-5.5", "tizen-9"])
    assert.ok(names.includes(name), name);
  const noApp = await tvHarness("run");
  assert.equal(noApp.code, 1);
  assert.equal(noApp.stderr, "run needs --app <wgt|dir>\n");
  const badInstance = await tvHarness("run", "--app", fixture, "--instance", "../x");
  assert.equal(badInstance.code, 1);
  assert.equal(badInstance.stderr, "--instance: letters, digits, - and _\n");
  for (const count of ["0", "two", "1.5"]) {
    const refused = await tvHarness("key", "Enter", count);
    assert.equal(refused.code, 1);
    assert.equal(refused.stderr, `key: "${count}" is no count\n`);
  }
  // The commands that drive a harness check it too, and want one.
  for (const args of [["--instance", "../x"], ["--instance"]]) {
    const refused = await tvHarness("eval", "1", ...args);
    assert.equal(refused.code, 1);
    assert.equal(refused.stderr, "--instance: letters, digits, - and _\n");
  }
  profile("lost-browser-tv", { ...AT_LAPTOP_SPEED, browser: "~/missing/chrome" });
  const lost = await tvHarness(
    "run",
    "--app",
    fixture,
    "--profile",
    "lost-browser-tv",
    "--headless",
    "--port",
    "0"
  );
  assert.equal(lost.code, 1);
  assert.equal(lost.stderr, `The profile's browser is missing: ${home}/missing/chrome\n`);
  const badName = await tvHarness(
    "run",
    "--app",
    fixture,
    "--profile",
    "test-tv",
    "--record",
    "../x",
    "--headless",
    "--port",
    "0",
    "--cdp-port",
    "0",
    "--instance",
    "badname"
  );
  assert.equal(badName.code, 1);
  assert.match(badName.stderr, /recording names: letters, digits, - and _/);
});
