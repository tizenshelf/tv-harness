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

export function describe(performance) {
  if (!performance) return "full speed (the profile has no performance figures)";
  const parts = [];
  if (performance.cpuSlowdown > 1) parts.push(`CPU ${performance.cpuSlowdown}x slower`);
  if (performance.networkMbps) parts.push(`${performance.networkMbps} Mbit/s`);
  if (performance.jsHeapMB) parts.push(`${performance.jsHeapMB} MB JavaScript heap`);
  if (performance.browserCpuPercent)
    parts.push(`browser at ${performance.browserCpuPercent}% of a core`);
  if (performance.serviceCpuPercent)
    parts.push(`services at ${performance.serviceCpuPercent}% of a core`);
  return parts.join(", ");
}

// The CDP session stays open: the emulation lasts as long as it does. The
// app's frame shares the page's renderer, so it is slowed down with it.
export async function applyToPage(context, page, performance) {
  if (!performance) return null;
  const session = await context.newCDPSession(page);
  if (performance.cpuSlowdown > 1) {
    await session.send("Emulation.setCPUThrottlingRate", { rate: performance.cpuSlowdown });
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
