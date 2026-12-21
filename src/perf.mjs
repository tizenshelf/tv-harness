// What a person at the TV feels, measured in the running app: how long each
// remote key takes to show on screen, how evenly frames come while keys are
// pressed, and the main-thread tasks long enough to drop frames. The keys
// are pressed from inside the page, so the timing has no CDP round trips.

// "ArrowRight*3,Enter" -> ["ArrowRight", "ArrowRight", "ArrowRight", "Enter"]
export function parseKeys(spec) {
  return String(spec || "")
    .split(",")
    .map((part) => part.trim())
    .filter(Boolean)
    .flatMap((part) => {
      const [name, times = "1"] = part.split("*");
      const count = Number(times);
      if (!name || !Number.isInteger(count) || count < 1) throw new Error(`Bad key "${part}"`);
      return Array(count).fill(name);
    });
}

function percentile(sorted, fraction) {
  if (!sorted.length) return 0;
  return sorted[Math.min(sorted.length - 1, Math.floor(fraction * sorted.length))];
}

const round = (value) => Math.round(value * 10) / 10;

// Frames: intervals between animation frames. Responses: per key, the time
// from the key to the second frame after it (the frame that shows what the
// key's handler and the frame it scheduled changed).
export function summarize({ frames = [], responses = [], longTasks = [] }) {
  const sortedFrames = frames.slice().sort((a, b) => a - b);
  const sortedResponses = responses.map((entry) => entry.paint).sort((a, b) => a - b);
  const share = (limit) =>
    frames.length
      ? Math.round((100 * frames.filter((gap) => gap > limit).length) / frames.length)
      : 0;
  return {
    keys: responses.length,
    response: {
      p50: round(percentile(sortedResponses, 0.5)),
      p95: round(percentile(sortedResponses, 0.95)),
      max: round(sortedResponses[sortedResponses.length - 1] || 0),
      slowest: responses
        .slice()
        .sort((a, b) => b.paint - a.paint)
        .slice(0, 3)
        .map(
          (entry) =>
            `${entry.key}#${entry.index} ${round(entry.paint)} ms (handler ${round(entry.handler)})`
        )
    },
    frames: {
      count: frames.length,
      p50: round(percentile(sortedFrames, 0.5)),
      p95: round(percentile(sortedFrames, 0.95)),
      max: round(sortedFrames[sortedFrames.length - 1] || 0),
      over20: share(20),
      over34: share(34)
    },
    longTasks: {
      count: longTasks.length,
      totalMs: Math.round(longTasks.reduce((sum, value) => sum + value, 0)),
      max: Math.round(Math.max(0, ...longTasks))
    }
  };
}

// Runs in the app's frame.
/* global document, requestAnimationFrame */
export async function pressAndMeasure({ keys, interval, settleMs, expect }) {
  const frames = [];
  const longTasks = [];
  const responses = [];
  let running = true;
  let last = performance.now();
  const loop = (at) => {
    frames.push(at - last);
    last = at;
    if (running) requestAnimationFrame(loop);
  };
  requestAnimationFrame(loop);
  let observer;
  try {
    observer = new PerformanceObserver((list) =>
      list.getEntries().forEach((entry) => longTasks.push(entry.duration))
    );
    observer.observe({ type: "longtask" });
  } catch {
    // An engine without long task timing still reports frames and keys.
  }
  const nextFrame = () => new Promise((resolve) => requestAnimationFrame(resolve));
  for (let index = 0; index < keys.length; index += 1) {
    // Enter acts on whatever has focus (remote.mjs, key).
    if (keys[index] === "Enter" && !document.querySelector(expect)) {
      running = false;
      throw new Error(`key Enter not sent, after ${index} keys: nothing matches ${expect}`);
    }
    const startedAt = performance.now();
    globalThis.__tvKey(keys[index]);
    const handler = performance.now() - startedAt;
    await nextFrame();
    await nextFrame();
    responses.push({ key: keys[index], index, handler, paint: performance.now() - startedAt });
    const rest = interval - (performance.now() - startedAt);
    if (rest > 0) await new Promise((resolve) => setTimeout(resolve, rest));
  }
  await new Promise((resolve) => setTimeout(resolve, settleMs));
  running = false;
  observer?.disconnect();
  // The first interval runs from before the first frame.
  return { frames: frames.slice(1), responses, longTasks };
}

// Performance marks the app set, in ms since its page started.
export function readMarks() {
  return performance
    .getEntriesByType("mark")
    .map((mark) => ({ name: mark.name, at: Math.round(mark.startTime) }));
}

// The functions that kept the main thread busiest in a CPU profile (CDP
// Profiler format): self time per function and place, largest first.
export function topFunctions(profile, limit = 15) {
  const byId = new Map(profile.nodes.map((node) => [node.id, node]));
  const self = new Map();
  const deltas = profile.timeDeltas || [];
  (profile.samples || []).forEach((id, index) => {
    const node = byId.get(id);
    const frame = node?.callFrame;
    if (!frame || ["(idle)", "(program)", "(root)"].includes(frame.functionName)) return;
    const place = `${frame.functionName || "(anonymous)"} ${frame.url.split("/").pop()}:${frame.lineNumber + 1}`;
    self.set(place, (self.get(place) || 0) + (deltas[index + 1] || 0) / 1000);
  });
  return [...self.entries()]
    .sort((a, b) => b[1] - a[1])
    .slice(0, limit)
    .map(([place, ms]) => ({ place, ms: round(ms) }));
}
