import { spawn, spawnSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const runner = path.join(path.dirname(fileURLToPath(import.meta.url)), "service-runner.cjs");

// The Node.js the profile's TV runs Web Services with, through Volta when it
// is installed; otherwise this Node.js, with a warning.
export function serviceCommand(version, { volta = hasVolta() } = {}) {
  if (version && volta) return ["volta", ["run", "--node", version, "node"]];
  return [process.execPath, []];
}

// A service as slow as on the TV: the whole process under a CPU quota
// (systemd user scope, short periods so it runs evenly instead of in bursts).
export function throttledCommand([command, prefix], percent, { systemd = hasSystemdRun() } = {}) {
  if (!percent || !systemd) return [command, prefix];
  return [
    "systemd-run",
    [
      "--user",
      "--scope",
      "--quiet",
      "-p",
      `CPUQuota=${percent}%`,
      "-p",
      "CPUQuotaPeriodSec=10ms",
      command,
      ...prefix
    ]
  ];
}

export function hasSystemdRun() {
  return spawnSync("systemd-run", ["--version"], { stdio: "ignore" }).status === 0;
}

function hasVolta() {
  return spawnSync("volta", ["--version"], { stdio: "ignore" }).status === 0;
}

export function createServices({ app, profile, log, fullSpeed = false, ownerHome = null }) {
  const running = new Map();
  const node = serviceCommand(profile.serviceNode);
  if (node[0] === process.execPath && profile.serviceNode) {
    log(`services run on Node ${process.version}, not ${profile.serviceNode} (install Volta)`);
  }
  const percent = fullSpeed ? 0 : profile.performance?.serviceCpuPercent;
  const [command, prefix] = throttledCommand(node, percent);
  if (percent && command !== "systemd-run") log("services run at full speed (no systemd-run)");

  function start(id) {
    if (running.has(id)) return true;
    const service = app.services.find((entry) => entry.id === id);
    if (!service) return false;
    // Its own process group: through Volta a service is a wrapper with a
    // Node child, and both have to stop with the harness.
    const child = spawn(command, [...prefix, runner, path.join(app.dir, service.src)], {
      cwd: app.dir,
      env: ownerHome ? { ...process.env, TV_HARNESS_OWNER_HOME: ownerHome } : process.env,
      stdio: ["ignore", "pipe", "pipe"],
      detached: true
    });
    const name = id.split(".").pop();
    const forward = (stream) =>
      stream.on("data", (chunk) =>
        String(chunk)
          .split("\n")
          .filter(Boolean)
          .forEach((line) => log(`[${name}] ${line}`))
      );
    forward(child.stdout);
    forward(child.stderr);
    child.on("exit", (code) => {
      running.delete(id);
      log(`[${name}] stopped (${code})`);
    });
    running.set(id, child);
    log(`[${name}] started`);
    return true;
  }

  function stopAll() {
    running.forEach((child) => {
      try {
        process.kill(-child.pid, "SIGTERM");
      } catch {
        child.kill("SIGTERM");
      }
    });
  }

  return { start, stopAll };
}
