import { readFileSync, writeFileSync } from "node:fs";
import { chromium } from "playwright-core";
import { parseKeys, pressAndMeasure, readMarks, summarize, topFunctions } from "./perf.mjs";
import { sessionFile } from "./run.mjs";

// Drives a running harness from another process (CLI, agents): the app is
// the screen page's frame in a window, or the page itself when headless.
async function withApp(callback, instance = "default") {
  const session = JSON.parse(readFileSync(sessionFile(instance), "utf8"));
  const browser = await chromium.connectOverCDP(session.cdp);
  try {
    const page = browser
      .contexts()
      .flatMap((context) => context.pages())
      .find((candidate) => candidate.url().startsWith(session.origin));
    if (!page) throw new Error("No app page in the running harness");
    const frame =
      page.frames().find((candidate) => candidate !== page.mainFrame()) || page.mainFrame();
    return await callback({ page, frame });
  } finally {
    await browser.close();
  }
}

export function shot(file, instance) {
  return withApp(async ({ page, frame }) => {
    if (frame === page.mainFrame()) {
      writeFileSync(file, await page.screenshot({ scale: "css" }));
      return file;
    }
    // The frame at its real size in the top left corner, captured beyond the
    // window's edges, whatever the window's size.
    const { width, height } = await frame.evaluate(() => ({
      width: globalThis.innerWidth,
      height: globalThis.innerHeight
    }));
    await page.evaluate(() => globalThis.__tvScreen.unscaled(true));
    try {
      const session = await page.context().newCDPSession(page);
      const { data } = await session.send("Page.captureScreenshot", {
        format: "png",
        captureBeyondViewport: true,
        clip: { x: 0, y: 0, width, height, scale: 1 }
      });
      writeFileSync(file, Buffer.from(data, "base64"));
    } finally {
      await page.evaluate(() => globalThis.__tvScreen.unscaled(false));
    }
    return file;
  }, instance);
}

export function key(name, times = 1, instance) {
  return withApp(async ({ frame }) => {
    for (let index = 0; index < times; index += 1) {
      await frame.evaluate((keyName) => globalThis.__tvKey(keyName), name);
      await frame.waitForTimeout(120);
    }
  }, instance);
}

export function evaluate(expression, instance) {
  return withApp(({ frame }) => frame.evaluate(expression), instance);
}

// Presses keys in the app and reports how it kept up (perf.mjs).
function metricMap({ metrics }) {
  return Object.fromEntries(metrics.map((metric) => [metric.name, metric.value]));
}

// The renderer's own counters over the run, per key: how many style and
// layout passes each key caused and what they and scripts cost.
function perKeyWork(before, after, keys) {
  const delta = (name) => (after[name] || 0) - (before[name] || 0);
  const per = (value) => Math.round((value / Math.max(1, keys)) * 10) / 10;
  return {
    layouts: per(delta("LayoutCount")),
    styleRecalcs: per(delta("RecalcStyleCount")),
    layoutMs: per(delta("LayoutDuration") * 1000),
    styleMs: per(delta("RecalcStyleDuration") * 1000),
    scriptMs: per(delta("ScriptDuration") * 1000),
    domNodes: after.Nodes
  };
}

// With `profile` (a file name) it also records a CPU profile of the run,
// saved there for DevTools, and lists the busiest functions.
export function perf(spec, { interval = 300, settleMs = 1000, profile = null } = {}, instance) {
  const keys = parseKeys(spec);
  return withApp(async ({ page, frame }) => {
    const session = await page.context().newCDPSession(page);
    await session.send("Performance.enable");
    const before = metricMap(await session.send("Performance.getMetrics"));
    if (profile) {
      await session.send("Profiler.enable");
      await session.send("Profiler.setSamplingInterval", { interval: 500 });
      await session.send("Profiler.start");
    }
    const raw = await frame.evaluate(pressAndMeasure, { keys, interval, settleMs });
    const report = summarize(raw);
    report.perKey = perKeyWork(
      before,
      metricMap(await session.send("Performance.getMetrics")),
      keys.length
    );
    if (profile) {
      const { profile: cpuProfile } = await session.send("Profiler.stop");
      writeFileSync(profile, JSON.stringify(cpuProfile));
      report.busiest = topFunctions(cpuProfile);
    }
    return report;
  }, instance);
}

export function marks(instance) {
  return withApp(({ frame }) => frame.evaluate(readMarks), instance);
}
