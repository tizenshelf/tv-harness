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

function hasVolta() {
  return spawnSync("volta", ["--version"], { stdio: "ignore" }).status === 0;
}

export function createServices({ app, profile, log }) {
  const running = new Map();
  const [command, prefix] = serviceCommand(profile.serviceNode);
  if (command === process.execPath && profile.serviceNode) {
    log(`services run on Node ${process.version}, not ${profile.serviceNode} (install Volta)`);
  }

  function start(id) {
    if (running.has(id)) return true;
    const service = app.services.find((entry) => entry.id === id);
    if (!service) return false;
    // Its own process group: through Volta a service is a wrapper with a
    // Node child, and both have to stop with the harness.
    const child = spawn(command, [...prefix, runner, path.join(app.dir, service.src)], {
      cwd: app.dir,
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
