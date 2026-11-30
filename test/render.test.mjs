/* global document */
import assert from "node:assert/strict";
import test from "node:test";
import { chromium } from "playwright-core";
import { overBudget, summarizeRender, watchAnimations } from "../src/render.mjs";

test("raster is counted per key and by the layer that owns the tiles", () => {
  const tile = (layerId) => ({
    name: "RasterTask",
    ph: "X",
    dur: 2000,
    args: { tileData: { layerId } }
  });
  // Live traces name the reporter frame_reporter, converted ones chrome_frame_reporter.
  const frame = (state, name = "frame_reporter") => ({
    name: "PipelineReporter",
    ph: "b",
    args: { [name]: { state } }
  });
  const render = summarizeRender(
    {
      events: [
        tile(7),
        tile(7),
        tile(7),
        tile(9),
        frame("STATE_PRESENTED_ALL"),
        frame("STATE_DROPPED", "chrome_frame_reporter")
      ],
      layers: new Map([["7", "div.backdrop 1920x1080"]]),
      births: ["div.backdrop 1920x1080", "div.backdrop 1920x1080"],
      animations: [
        { properties: ["opacity"], target: "div.backdrop" },
        { properties: ["width"], target: "div.ring" },
        { properties: ["transform", "backgroundColor"], target: "div.card" }
      ]
    },
    2
  );
  assert.deepEqual(render.perKey, {
    rasterTiles: 2,
    rasterMs: 4,
    layerBirths: 1,
    mainThreadTransitions: 1,
    compositorTransitions: 0.5
  });
  assert.deepEqual(render.rasterByLayer, ["div.backdrop 1920x1080: 3 tiles", "layer 9: 1 tiles"]);
  assert.deepEqual(render.births, ["div.backdrop 1920x1080 x2"]);
  assert.deepEqual(render.mainThreadTransitions, [
    "width div.ring x1",
    "transform+backgroundColor div.card x1"
  ]);
  assert.deepEqual(render.frames, {
    count: 2,
    completePct: 50,
    partialPct: 0,
    droppedPct: 50,
    motionDroppedPct: 50,
    freezes: 0
  });
});

test("frames are counted per vsync, with misses in motion and freezes", () => {
  const frame = (frame_sequence, state, ts = frame_sequence * 16667) => ({
    name: "PipelineReporter",
    ph: "b",
    ts,
    args: { chrome_frame_reporter: { frame_sequence, state } }
  });
  const { frames } = summarizeRender(
    {
      events: [
        // One vsync, main frame and compositor reporters: complete.
        frame(1, "STATE_PRESENTED_PARTIAL"),
        frame(1, "STATE_PRESENTED_ALL"),
        // Two reporters dropped in one vsync count once, in motion.
        frame(2, "STATE_DROPPED"),
        frame(2, "STATE_DROPPED"),
        frame(3, "STATE_PRESENTED_PARTIAL"),
        frame(4, "STATE_NO_UPDATE_DESIRED"),
        // Four in a row, more than 50 ms after the last shown vsync: a freeze at rest.
        ...[10, 11, 12, 13].map((sequence) => frame(sequence, "STATE_DROPPED")),
        frame(14, "STATE_PRESENTED_ALL")
      ]
    },
    1
  );
  assert.deepEqual(frames, {
    count: 8,
    completePct: 25,
    partialPct: 13,
    droppedPct: 63,
    motionDroppedPct: 25,
    freezes: 1
  });
});

test("a budget names what went over and ignores what it does not limit", () => {
  const render = { perKey: { rasterTiles: 12, layerBirths: 0, mainThreadTransitions: 0.5 } };
  assert.deepEqual(overBudget(render, { rasterTilesPerKey: 20, layerBirthsPerKey: 0 }), []);
  assert.deepEqual(overBudget(render, { rasterTilesPerKey: 10, mainThreadTransitionsPerKey: 0 }), [
    "rasterTilesPerKey 12 > 10",
    "mainThreadTransitionsPerKey 0.5 > 0"
  ]);
  const summary = { longTasks: { totalMs: 240 } };
  assert.deepEqual(overBudget(render, { longTaskMs: 300 }, summary), []);
  assert.deepEqual(overBudget(render, { longTaskMs: 200 }, summary), ["longTaskMs 240 > 200"]);
  const framed = { ...render, frames: { count: 4, completePct: 50 } };
  assert.deepEqual(overBudget(framed, { framesCompletePct: 50 }), []);
  assert.deepEqual(overBudget(framed, { framesCompletePct: 60 }), ["framesCompletePct 50 < 60"]);
});

test("the page reports the properties each started transition and animation moves", async () => {
  const browser = await chromium.launch({ headless: true });
  try {
    const tab = await browser.newPage();
    await tab.setContent(`<style>
      #a { width: 10px; height: 10px; transition: width 1s, opacity 1s; }
      #a.on { width: 20px; opacity: 0.5; }
      @keyframes spin { to { transform: rotate(1turn); } }
      #b.on { animation: spin 1s; }
    </style><div id="a" class="box"></div><div id="b"></div>`);
    await tab.evaluate(watchAnimations);
    await tab.evaluate(() => {
      document.getElementById("a").classList.add("on");
      document.getElementById("b").classList.add("on");
    });
    await tab.waitForTimeout(200);
    const started = await tab.evaluate(() => globalThis.__tvAnimationsDone());
    assert.deepEqual(
      started.map((entry) => `${entry.properties.join("+")} ${entry.target}`).sort(),
      ["opacity div.box.on", "transform div.on", "width div.box.on"]
    );
  } finally {
    await browser.close();
  }
});
