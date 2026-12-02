import { writeFileSync } from "node:fs";
import path from "node:path";
import { hasSystemdRun } from "./services.mjs";

// How fast the profile's TV is, applied to the harness: the app's page gets
// the TV's CPU speed, network bandwidth and JavaScript heap; its services get
// a CPU quota (services.mjs). Measured on the TV with the same benchmark
// (README, "Performance").

export function chromiumArgs(performance) {
  if (!performance) return [];
  const args = [...(performance.chromiumArgs || [])];
  if (performance.jsHeapMB) args.push(`--js-flags=--max-old-space-size=${performance.jsHeapMB}`);
  return args;
}

// The browser as a whole under a CPU quota, like the services: GPU work and
// rasterization run on the laptop's CPU (chromiumArgs: --disable-gpu) and
// get the TV's speed too. A wrapper script starts Chromium in the scope.
export function browserExecutable(
  performance,
  executable,
  dir,
  { systemd = hasSystemdRun() } = {}
) {
  if (!performance?.browserCpuPercent || !systemd) return undefined;
  const wrapper = path.join(dir, "chromium-throttled.sh");
  writeFileSync(
    wrapper,
    `#!/bin/sh\nexec systemd-run --user --scope --quiet -p CPUQuota=${performance.browserCpuPercent}% -p CPUQuotaPeriodSec=10ms ${JSON.stringify(executable)} "$@"\n`,
    { mode: 0o700 }
  );
  return wrapper;
}

const FULL_SPEED = "full speed (the profile has no performance figures)";

export function describe(performance) {
  if (!performance) return FULL_SPEED;
  const parts = [];
  if (performance.cpuSlowdown > 1) parts.push(`CPU ${performance.cpuSlowdown}x slower`);
  if (performance.startupCpuSlowdown > performance.cpuSlowdown)
    parts.push(`${performance.startupCpuSlowdown}x while the app starts`);
  if (performance.networkMbps) parts.push(`${performance.networkMbps} Mbit/s`);
  if (performance.jsHeapMB) parts.push(`${performance.jsHeapMB} MB JavaScript heap`);
  if (performance.browserCpuPercent)
    parts.push(`browser at ${performance.browserCpuPercent}% of a core`);
  if (performance.serviceCpuPercent)
    parts.push(`services at ${performance.serviceCpuPercent}% of a core`);
  // Only browser arguments, for example: nothing slowed down.
  return parts.join(", ") || FULL_SPEED;
}

// The CPU slowdown while an app starts: `startupCpuSlowdown` for the first
// `startupMs` after each load of the app, then `cpuSlowdown`. A TV compiles
// and runs a fresh script bundle relatively slower than it runs the app.
export function startupPlan(performance) {
  const steady = performance?.cpuSlowdown > 1 ? performance.cpuSlowdown : 1;
  const startup = Math.max(steady, performance?.startupCpuSlowdown || 0);
  return { steady, startup, startupMs: startup > steady ? performance.startupMs || 2500 : 0 };
}

// The CDP session stays open: the emulation lasts as long as it does. The
// app's frame shares the page's renderer, so it is slowed down with it.
// Applied before the app first loads, so its start is slowed down too.
export async function applyToPage(context, page, performance, isApp = () => true) {
  if (!performance) return null;
  const session = await context.newCDPSession(page);
  const plan = startupPlan(performance);
  const rate = (value) =>
    session.send("Emulation.setCPUThrottlingRate", { rate: value }).catch(() => {});
  if (plan.steady > 1) await rate(plan.steady);
  if (plan.startupMs) {
    let timer = null;
    page.on("framenavigated", (frame) => {
      if (!isApp(frame.url())) return;
      clearTimeout(timer);
      rate(plan.startup);
      timer = setTimeout(() => rate(plan.steady), plan.startupMs);
    });
  }
  if (performance.networkMbps) {
    const bytesPerSecond = (performance.networkMbps * 1e6) / 8;
    await session.send("Network.enable");
    await session.send("Network.emulateNetworkConditions", {
      offline: false,
      latency: performance.latencyMs || 0,
      downloadThroughput: bytesPerSecond,
      uploadThroughput: bytesPerSecond
    });
  }
  return session;
}
