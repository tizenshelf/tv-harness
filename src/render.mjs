// What a key press costs after the main thread: tiles the rasterizer redraws
// (by the layer that owns them), compositor layers created, and CSS
// animations the compositor cannot run alone. On a TV that rasterizes in
// software these decide whether motion is smooth; frame timing measured
// with requestAnimationFrame cannot see them.

// Properties the compositor animates without the main thread.
const COMPOSITOR = new Set(["transform", "opacity", "translate", "scale", "rotate"]);

const round = (value) => Math.round(value * 10) / 10;

// Frame reporter states that count, worst first.
const RANK = { STATE_DROPPED: 0, STATE_PRESENTED_PARTIAL: 1, STATE_PRESENTED_ALL: 2 };

function counted(names, limit) {
  const counts = new Map();
  for (const name of names) counts.set(name, (counts.get(name) || 0) + 1);
  return [...counts.entries()]
    .sort((a, b) => b[1] - a[1])
    .slice(0, limit)
    .map(([name, count]) => `${name} x${count}`);
}

// events: trace events of the run (Tracing, JSON format). layers: every
// layer seen during the run, id -> name ("div.backdrop 1920x1080").
// births: names of layers that appeared while the keys were pressed.
// animations: [{ properties: [...], target: "div.ring" }] started then.
export function summarizeRender(
  { events = [], layers = new Map(), births = [], animations = [] },
  keys
) {
  const per = (value) => round(value / Math.max(1, keys));
  const tiles = new Map();
  let rasterMs = 0;
  let rasterTiles = 0;
  // Chromium opens up to two reporters per vsync (main frame and compositor)
  // plus backfills, so reporters are grouped by frame_sequence: a vsync is
  // complete if any reporter presented it all, else partial, else dropped.
  const vsyncs = new Map();
  for (const event of events) {
    if (event.name === "RasterTask" && event.ph === "X") {
      rasterTiles += 1;
      rasterMs += (event.dur || 0) / 1000;
      const id = String(event.args?.tileData?.layerId ?? "?");
      tiles.set(id, (tiles.get(id) || 0) + 1);
    } else if (event.name === "PipelineReporter" && event.ph === "b") {
      // Chromium's own accounting of each frame the page wanted to show
      // (named chrome_frame_reporter in traces converted from Perfetto).
      const reporter = event.args?.frame_reporter || event.args?.chrome_frame_reporter;
      const rank = RANK[reporter?.state];
      if (rank === undefined) continue;
      const key = reporter.frame_sequence ?? `reporter ${vsyncs.size}`;
      const seen = vsyncs.get(key);
      if (!seen) vsyncs.set(key, { seq: reporter.frame_sequence, ts: event.ts ?? 0, rank });
      else {
        seen.rank = Math.max(seen.rank, rank);
        seen.ts = Math.min(seen.ts, event.ts ?? 0);
      }
    }
  }
  const frames = { complete: 0, partial: 0, dropped: 0, motionDropped: 0, freezes: 0 };
  let lastShown = -Infinity;
  let run = 0;
  let previous = null;
  const ordered = [...vsyncs.values()].sort((a, b) => (a.seq ?? 0) - (b.seq ?? 0) || a.ts - b.ts);
  for (const vsync of ordered) {
    const dropped = vsync.rank === RANK.STATE_DROPPED;
    if (dropped) {
      frames.dropped += 1;
      // Missed in motion: a shown frame at most 50 ms earlier.
      if (vsync.ts - lastShown <= 50000) frames.motionDropped += 1;
      run = previous?.dropped && vsync.seq === previous.seq + 1 ? run + 1 : 1;
      // A freeze: 4 dropped vsyncs in a row (67 ms).
      if (run === 4) frames.freezes += 1;
    } else {
      frames[vsync.rank === RANK.STATE_PRESENTED_ALL ? "complete" : "partial"] += 1;
      lastShown = vsync.ts;
    }
    previous = { seq: vsync.seq, dropped };
  }
  const mainThread = animations.filter((animation) =>
    animation.properties.some((property) => !COMPOSITOR.has(property))
  );
  const shown = frames.complete + frames.partial;
  const frameCount = shown + frames.dropped;
  return {
    perKey: {
      rasterTiles: per(rasterTiles),
      rasterMs: per(rasterMs),
      layerBirths: per(births.length),
      mainThreadTransitions: per(mainThread.length),
      compositorTransitions: per(animations.length - mainThread.length)
    },
    frames: frameCount
      ? {
          count: frameCount,
          completePct: Math.round((100 * frames.complete) / frameCount),
          partialPct: Math.round((100 * frames.partial) / frameCount),
          droppedPct: Math.round((100 * frames.dropped) / frameCount),
          motionDroppedPct: round(
            (100 * frames.motionDropped) / (shown + frames.motionDropped || 1)
          ),
          freezes: frames.freezes
        }
      : null,
    rasterByLayer: [...tiles.entries()]
      .sort((a, b) => b[1] - a[1])
      .slice(0, 8)
      .map(([id, count]) => `${layers.get(id) || `layer ${id}`}: ${count} tiles`),
    births: counted(births, 10),
    mainThreadTransitions: counted(
      mainThread.map((animation) => `${animation.properties.join("+")} ${animation.target}`),
      10
    )
  };
}

// budget: { rasterTilesPerKey, layerBirthsPerKey, mainThreadTransitionsPerKey,
// longTaskMs (all long tasks of the run), framesCompletePct (a minimum) }, each
// optional. summary: the run's frame and long-task summary (perf.mjs).
// Returns what went over, empty when within budget.
export function overBudget(render, budget = {}, summary = {}) {
  const ceilings = {
    rasterTilesPerKey: render.perKey.rasterTiles,
    layerBirthsPerKey: render.perKey.layerBirths,
    mainThreadTransitionsPerKey: render.perKey.mainThreadTransitions,
    longTaskMs: summary.longTasks?.totalMs ?? 0
  };
  const over = Object.entries(ceilings)
    .filter(([name, value]) => budget[name] !== undefined && value > budget[name])
    .map(([name, value]) => `${name} ${value} > ${budget[name]}`);
  const complete = render.frames?.completePct ?? 0;
  if (budget.framesCompletePct !== undefined && complete < budget.framesCompletePct) {
    over.push(`framesCompletePct ${complete} < ${budget.framesCompletePct}`);
  }
  return over;
}

// Runs in the app's frame: records the CSS transitions and animations that
// start until the returned function is called, which hands them back.
/* global document */
export function watchAnimations() {
  const started = [];
  const name = (element) => {
    // SVG elements keep their class in className.baseVal.
    const classes = String(element.className.baseVal ?? element.className)
      .trim()
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2);
    return [element.localName, ...classes].join(".");
  };
  const onTransition = (event) =>
    started.push({
      properties: [event.propertyName],
      target: name(event.target) + (event.pseudoElement || "")
    });
  const onAnimation = (event) => {
    const animation = event.target
      .getAnimations()
      .find((candidate) => candidate.animationName === event.animationName);
    // An animation already over (0s long) is gone by its start event.
    const keyframes = animation ? animation.effect.getKeyframes() : [];
    const properties = [
      ...new Set(
        keyframes.flatMap((frame) =>
          Object.keys(frame).filter(
            (key) => !["offset", "computedOffset", "easing", "composite"].includes(key)
          )
        )
      )
    ];
    started.push({
      properties: properties.length ? properties : [`@${event.animationName}`],
      target: name(event.target) + (event.pseudoElement || "")
    });
  };
  document.addEventListener("transitionrun", onTransition, true);
  document.addEventListener("animationstart", onAnimation, true);
  globalThis.__tvAnimationsDone = () => {
    document.removeEventListener("transitionrun", onTransition, true);
    document.removeEventListener("animationstart", onAnimation, true);
    return started;
  };
}
