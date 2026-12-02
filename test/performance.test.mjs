import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import test from "node:test";
import { loadProfile } from "../src/profiles.mjs";
import { applyToPage } from "../src/performance.mjs";

// A page and its DevTools session as applyToPage sees them: the session
// records what it is sent, the page announces navigations.
function fakes({ failing = [] } = {}) {
  const sent = [];
  const session = {
    async send(method, params) {
      sent.push(params ? `${method} ${JSON.stringify(params)}` : method);
      if (failing.includes(method)) throw new Error("Target closed");
    }
  };
  const page = new EventEmitter();
  const navigate = (url) => page.emit("framenavigated", { url: () => url });
  const context = { newCDPSession: async (target) => (target === page ? session : null) };
  return { sent, page, navigate, context };
}

const isApp = (url) => url.startsWith("http://127.0.0.1:4180/") && !url.includes("/__harness/");

test("the TV's speed is applied to the page: CPU, start-up and network", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const { sent, page, navigate, context } = fakes();
  const { performance } = loadProfile("tizen-9");
  assert.ok(await applyToPage(context, page, performance, isApp));
  const bytesPerSecond = (92 * 1e6) / 8;
  assert.deepEqual(sent, [
    'Emulation.setCPUThrottlingRate {"rate":7}',
    "Network.enable",
    `Network.emulateNetworkConditions {"offline":false,"latency":0,"downloadThroughput":${bytesPerSecond},"uploadThroughput":${bytesPerSecond}}`
  ]);
  sent.length = 0;
  // The harness's own pages are not the app starting.
  navigate("http://127.0.0.1:4180/__harness/screen");
  assert.deepEqual(sent, []);
  // Each load of the app runs harder for startupMs, then at the steady rate.
  navigate("http://127.0.0.1:4180/index.html");
  assert.deepEqual(sent, ['Emulation.setCPUThrottlingRate {"rate":22}']);
  t.mock.timers.tick(3000);
  // A reload restarts the start-up period.
  navigate("http://127.0.0.1:4180/index.html");
  t.mock.timers.tick(3499);
  assert.equal(sent.length, 2);
  t.mock.timers.tick(1);
  assert.deepEqual(sent.slice(2), ['Emulation.setCPUThrottlingRate {"rate":7}']);
});

test("a profile without figures leaves the page alone", async () => {
  const { sent, page, context } = fakes();
  assert.equal(await applyToPage(context, page, null, isApp), null);
  assert.ok(await applyToPage(context, page, { chromiumArgs: ["--disable-gpu"] }, isApp));
  assert.equal(page.listenerCount("framenavigated"), 0);
  assert.deepEqual(sent, []);
});

test("network latency is applied, and a page that went away is no error", async () => {
  const { sent, page, context } = fakes({ failing: ["Emulation.setCPUThrottlingRate"] });
  await applyToPage(context, page, { cpuSlowdown: 3, networkMbps: 8, latencyMs: 40 }, isApp);
  assert.match(sent[0], /rate":3/);
  assert.match(sent.at(-1), /"latency":40,"downloadThroughput":1000000,/);
});
