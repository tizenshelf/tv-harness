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

// How long the TV takes to hand a service's reply to the page that asked: about 1.9 s when the
// request starts the service, 1.0 s when it already runs. TV_HARNESS_SERVICE_REPLY_MS="cold,warm"
// (or one number for both, 0 for none) changes it for a run.
export const SERVICE_REPLY_MS = { cold: 2000, warm: 1000 };

export function replyDelay(value = process.env.TV_HARNESS_SERVICE_REPLY_MS) {
  if (value === undefined || value === "") return SERVICE_REPLY_MS;
  if (typeof value === "object") return value;
  if (typeof value === "number") return { cold: value, warm: value };
  const [cold, warm = cold] = String(value).split(",").map(Number);
  if (!(cold >= 0 && warm >= 0)) throw new Error(`Bad service reply delay: ${value}`);
  return { cold, warm };
}

export function createServices({
  app,
  profile,
  log,
  fullSpeed = false,
  ownerHome = null,
  serviceReplyMs = replyDelay()
}) {
  const delays = replyDelay(serviceReplyMs);
  const running = new Map();
  const pending = new Map();
  const answers = new Map();
  let lastRequest = 0;
  const node = serviceCommand(profile.serviceNode);
  if (node[0] === process.execPath && profile.serviceNode) {
    log(`services run on Node ${process.version}, not ${profile.serviceNode} (install Volta)`);
  }
  const percent = fullSpeed ? 0 : profile.performance?.serviceCpuPercent;
  const [command, prefix] = throttledCommand(node, percent);
  if (percent && command !== "systemd-run") log("services run at full speed (no systemd-run)");

  function settle(id, answer) {
    const request = pending.get(id);
    if (!request) return;
    pending.delete(id);
    setTimeout(() => request.resolve(answer), Math.max(0, request.due - Date.now()));
  }

  function spawnService(id, service) {
    const env = {
      ...process.env,
      TV_HARNESS_APP_ID: id,
      TV_HARNESS_PACKAGE_ID: app.packageId || "",
      TV_HARNESS_PRIVILEGES: (app.privileges || []).join(" ")
    };
    if (ownerHome) env.TV_HARNESS_OWNER_HOME = ownerHome;
    // Its own process group: through Volta a service is a wrapper with a
    // Node child, and both have to stop with the harness. Requests go in on
    // its stdin, replies come back on a pipe of their own.
    const child = spawn(command, [...prefix, runner, path.join(app.dir, service.src)], {
      cwd: app.dir,
      env,
      stdio: ["pipe", "pipe", "pipe", "pipe"],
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
    let replies = "";
    child.stdio[3].on("data", (chunk) => {
      replies += chunk;
      const lines = replies.split("\n");
      replies = lines.pop();
      lines.forEach((line) => {
        const reply = JSON.parse(line);
        settle(reply.request, reply.data ? { data: reply.data } : { failure: true });
      });
    });
    child.stdin.on("error", () => {});
    child.on("exit", (code) => {
      running.delete(id);
      // What it never answered fails, as on the TV.
      pending.forEach((request, key) => {
        if (request.service === id) settle(key, { failure: true });
      });
      log(`[${name}] stopped (${code})`);
    });
    running.set(id, child);
    log(`[${name}] started`);
    return child;
  }

  // An app control for a service: starts it if it does not run, hands it the
  // request (its onRequest), and resolves with its reply, no sooner than the
  // TV would. False when the app has no such service.
  function request(id, data = []) {
    const service = app.services.find((entry) => entry.id === id);
    if (!service) return false;
    const cold = !running.has(id);
    const child = running.get(id) || spawnService(id, service);
    lastRequest += 1;
    const key = lastRequest;
    const reply = new Promise((resolve) =>
      pending.set(key, {
        service: id,
        due: Date.now() + (cold ? delays.cold : delays.warm),
        resolve
      })
    );
    answers.set(key, reply);
    child.stdin.write(`${JSON.stringify({ request: key, data })}\n`);
    return { request: key, reply };
  }

  function start(id) {
    return Boolean(request(id));
  }

  // The reply to a request, once: what the page waits on.
  function reply(key) {
    const answer = answers.get(key);
    answers.delete(key);
    return answer || Promise.resolve({ failure: true });
  }

  function list() {
    return [...running.keys()];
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

  return { start, request, reply, list, stopAll };
}
