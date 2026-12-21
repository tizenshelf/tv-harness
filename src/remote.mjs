/* global document, requestAnimationFrame */
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { chromium } from "playwright-core";
import { parseKeys, pressAndMeasure, readMarks, summarize, topFunctions } from "./perf.mjs";
import { summarizeRender, watchAnimations } from "./render.mjs";
import { sessionFile } from "./run.mjs";

// An app that keeps its main thread busy, or a promise that never ends, answers nothing at all.
export async function within(ms, answer, what) {
  let timer;
  const late = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(`${what} in ${ms / 1000} s`)), ms);
  });
  try {
    return await Promise.race([answer, late]);
  } finally {
    clearTimeout(timer);
  }
}

// What the page said, without the harness's own lines of the stack.
const inShort = (error) =>
  new Error(error.message.split("\n    at ")[0].replace(/^(page|frame)\.\w+: (Error: )?/, ""));

// A page that goes on to its next page, as a packed module does at its start, forgets the question.
// Only for a question that changes nothing: it is asked again, for 2 seconds.
export async function settled(target, question) {
  for (let tries = 1; ; tries += 1) {
    try {
      return await target.evaluate(question);
    } catch (error) {
      if (tries === 10 || !/context was destroyed/.test(error.message)) throw error;
      await new Promise((resolve) => setTimeout(resolve, 200));
    }
  }
}

// Drives a running harness from another process (CLI, agents): the app is
// the screen page's frame in a window, or the page itself when headless.
async function withApp(callback, instance = "default") {
  const file = sessionFile(instance);
  if (!existsSync(file)) throw new Error(`No harness is running as instance "${instance}"`);
  const session = JSON.parse(readFileSync(file, "utf8"));
  const browser = await chromium.connectOverCDP(session.cdp, { timeout: 15000 }).catch((error) => {
    const gone = /ECONNREFUSED/.test(error.message);
    /* c8 ignore next 2 -- takes the 15 seconds */
    if (/Timeout/.test(error.message))
      throw new Error("The app does not answer: its main thread is busy. Stop it and start again");
    throw gone ? new Error(`The harness "${instance}" no longer runs. Start the app again`) : error;
  });
  try {
    const page = browser
      .contexts()
      .flatMap((context) => context.pages())
      .find((candidate) => candidate.url().startsWith(session.origin));
    if (!page) throw new Error("No app page in the running harness");
    // In a window the app is the screen page's own frame; headless, the page is the app,
    // and frames inside the app (an embedded player, for example) are never the app.
    const windowed = await settled(page, () => Boolean(globalThis.__tvScreen));
    const frame = windowed ? page.mainFrame().childFrames()[0] : page.mainFrame();
    return await callback({ page, frame });
  } catch (error) {
    throw inShort(error);
  } finally {
    await browser.close();
  }
}

// The screen at the TV's resolution, or smaller with a scale under 1, as PNG bytes.
export function shotBytes(instance, scale = 1) {
  return withApp(async ({ page, frame }) => {
    const framed = frame !== page.mainFrame();
    if (!framed && scale === 1) return page.screenshot({ scale: "css" });
    // The frame at its real size in the top left corner, captured beyond the
    // window's edges, whatever the window's size.
    const { width, height } = await settled(frame, () => ({
      width: globalThis.innerWidth,
      height: globalThis.innerHeight
    }));
    if (framed) await page.evaluate(() => globalThis.__tvScreen.unscaled(true));
    try {
      const session = await page.context().newCDPSession(page);
      const { data } = await session.send("Page.captureScreenshot", {
        format: "png",
        captureBeyondViewport: true,
        clip: { x: 0, y: 0, width, height, scale }
      });
      return Buffer.from(data, "base64");
    } finally {
      if (framed) await page.evaluate(() => globalThis.__tvScreen.unscaled(false));
    }
  }, instance);
}

export async function shot(file, instance) {
  writeFileSync(file, await shotBytes(instance));
  return file;
}

// Enter acts on whatever has focus (an install, a purchase, a delete): it is only sent when the
// caller names what must have focus, a CSS selector that matches only then (the focused element,
// or one the app marks as focused), and nothing is sent when it does not match. Each press is
// checked: the one before it can have moved the focus.
const NEEDS_EXPECT = "key Enter needs --expect <selector>: what must have focus";

export function key(name, times = 1, instance, expect) {
  return withApp(async ({ frame }) => {
    if (name === "Enter" && !expect) throw new Error(NEEDS_EXPECT);
    for (let index = 0; index < times; index += 1) {
      const found =
        !expect ||
        (await frame.evaluate((selector) => document.querySelector(selector) !== null, expect));
      if (!found) {
        const sent = index ? `, after ${index} of ${times}` : "";
        throw new Error(
          `key ${name} not sent${sent}: nothing matches ${expect} (focus is elsewhere)`
        );
      }
      await frame.evaluate((keyName) => globalThis.__tvKey(keyName), name);
      await frame.waitForTimeout(120);
    }
  }, instance);
}

export function evaluate(expression, instance) {
  return withApp(
    ({ frame }) => within(30000, frame.evaluate(expression), "The expression gave no value"),
    instance
  );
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

// Follows the compositor's layers and traces raster and frames while keys
// are pressed (render.mjs). The page is repainted once first so the layer
// tree is known before the first key: layers that exist then are no births.
async function watchRender(session, frame) {
  const layers = new Map();
  let current = null;
  let births = null;
  const nodes = new Map();
  session.on("LayerTree.layerTreeDidChange", ({ layers: list }) => {
    /* c8 ignore next -- the browser sends this without a list only on some frames */
    if (!list) return;
    const now = new Set();
    for (const layer of list) {
      if (!layer.drawsContent) continue;
      now.add(layer.layerId);
      nodes.set(layer.layerId, layer);
      if (births && current && !current.has(layer.layerId)) births.push(layer.layerId);
    }
    current = now;
  });
  await session.send("DOM.getDocument", { depth: 0 });
  await session.send("LayerTree.enable");
  for (let attempt = 0; attempt < 10 && !current; attempt += 1) {
    await frame.evaluate(() => {
      const probe = document.createElement("div");
      probe.style.cssText = "position:fixed;left:0;top:0;width:1px;height:1px;background:#010101";
      document.body.appendChild(probe);
      requestAnimationFrame(() => requestAnimationFrame(() => probe.remove()));
    });
    await frame.waitForTimeout(300);
  }
  const events = [];
  let traced;
  const complete = new Promise((resolve) => (traced = resolve));
  session.on("Tracing.dataCollected", ({ value }) => events.push(...value));
  session.on("Tracing.tracingComplete", () => traced());
  await frame.evaluate(watchAnimations);
  births = [];
  await session.send("Tracing.start", {
    categories: "cc,benchmark,gpu,viz,disabled-by-default-devtools.timeline",
    transferMode: "ReportEvents"
  });
  return async (keys) => {
    await session.send("Tracing.end");
    await complete;
    const animations = await frame.evaluate(() => globalThis.__tvAnimationsDone());
    const name = async (id) => {
      const layer = nodes.get(id);
      let owner = "?";
      try {
        const { node } = await session.send("DOM.describeNode", {
          backendNodeId: layer.backendNodeId
        });
        const at = (node.attributes || []).indexOf("class");
        const classes = at >= 0 ? node.attributes[at + 1].trim().split(/\s+/).slice(0, 2) : [];
        owner = [node.nodeName.toLowerCase(), ...classes].join(".");
      } catch {
        // A layer without a DOM node (scrollbars, the root of the frame).
      }
      return `${owner} ${Math.round(layer.width)}x${Math.round(layer.height)}`;
    };
    for (const id of nodes.keys()) layers.set(String(id), await name(id));
    const born = births.map((id) => layers.get(String(id)));
    await session.send("LayerTree.disable");
    return summarizeRender({ events, layers, births: born, animations }, keys);
  };
}

// With `profile` (a file name, or true for no file) it also records a CPU profile of
// the run, saved there for DevTools, and lists the busiest functions. With `render`
// it also reports raster, layer births and main-thread animations per key.
export function perf(
  spec,
  { interval = 300, settleMs = 1000, profile = null, render = false, expect } = {},
  instance
) {
  const keys = parseKeys(spec);
  if (!keys.length) throw new Error('No keys to press: "ArrowRight*5,ArrowDown"');
  if (keys.includes("Enter") && !expect) throw new Error(NEEDS_EXPECT);
  return withApp(async ({ page, frame }) => {
    const session = await page.context().newCDPSession(page);
    await session.send("Performance.enable");
    const finishRender = render ? await watchRender(session, frame) : null;
    const before = metricMap(await session.send("Performance.getMetrics"));
    if (profile) {
      await session.send("Profiler.enable");
      await session.send("Profiler.setSamplingInterval", { interval: 500 });
      await session.send("Profiler.start");
    }
    const raw = await frame.evaluate(pressAndMeasure, { keys, interval, settleMs, expect });
    const report = summarize(raw);
    report.perKey = perKeyWork(
      before,
      metricMap(await session.send("Performance.getMetrics")),
      keys.length
    );
    if (profile) {
      const { profile: cpuProfile } = await session.send("Profiler.stop");
      if (profile !== true) writeFileSync(profile, JSON.stringify(cpuProfile));
      report.busiest = topFunctions(cpuProfile);
    }
    if (finishRender) report.render = await finishRender(keys.length);
    return report;
  }, instance);
}

export function marks(instance) {
  return withApp(({ frame }) => frame.evaluate(readMarks), instance);
}
