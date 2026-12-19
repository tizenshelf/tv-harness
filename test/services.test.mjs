import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { EventEmitter, once } from "node:events";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";
import { ensureAppDataDir, ownerHome, privateFile, readPrivateText } from "../src/owner-home.mjs";
import { createServices, replyDelay } from "../src/services.mjs";

const runner = fileURLToPath(new URL("../src/service-runner.cjs", import.meta.url));
const dir = mkdtempSync(path.join(os.tmpdir(), "tv-harness-services-"));
test.after(() => rmSync(dir, { recursive: true, force: true }));

test("a service runs as CommonJS even inside an ES module project", () => {
  const app = path.join(dir, "module-project", "app");
  mkdirSync(path.join(app, "service"), { recursive: true });
  writeFileSync(path.join(dir, "module-project", "package.json"), '{ "type": "module" }');
  writeFileSync(path.join(app, "service", "lib.js"), "﻿module.exports = 'lib';\n");
  writeFileSync(
    path.join(app, "service", "service.js"),
    `module.exports.onStart = function () {
      console.log("started with " + require("./lib.js"));
    };`
  );
  const run = spawnSync(process.execPath, [runner, path.join(app, "service", "service.js")], {
    encoding: "utf8"
  });
  assert.equal(run.stderr, "");
  assert.equal(run.stdout, "started with lib\n");
});

test("a service run on its own replies to no one, and does not fail for it", () => {
  const service = path.join(dir, "alone.js");
  writeFileSync(
    service,
    `module.exports.onStart = function () {
      tizen.application.getCurrentApplication().getRequestedAppControl().replyResult();
      console.log("still here");
    };`
  );
  const run = spawnSync(process.execPath, [runner, service], { encoding: "utf8" });
  assert.equal(run.stderr, "");
  assert.equal(run.stdout, "still here\n");
});

test("a service reaches the TV's /home/owner through any file call", () => {
  const owner = path.join(dir, "owner");
  ensureAppDataDir(owner, "Example001");
  const service = path.join(dir, "owner-service.js");
  writeFileSync(
    service,
    `var fs = require("fs");
    module.exports.onStart = function () {
      fs.writeFileSync("/home/owner/share/a", "moved");
      fs.renameSync("/home/owner/share/a", "/opt/usr/home/owner/share/b");
      var fd = fs.openSync("/home/owner/share/b", "r");
      fs.closeSync(fd);
      console.log(fs.readdirSync("/home/owner").sort() + " " + fs.readdirSync("/opt/usr/home/owner/share"));
    };`
  );
  const run = spawnSync(process.execPath, [runner, service], {
    env: { ...process.env, TV_HARNESS_OWNER_HOME: owner },
    encoding: "utf8"
  });
  assert.equal(run.stderr, "");
  assert.equal(run.stdout, "apps_rw,share b\n");
  assert.equal(readFileSync(path.join(owner, "share", "b"), "utf8"), "moved");
});

test("the TV's /home/owner is the profile's, readable by its owner only", () => {
  const owner = ownerHome({ dir: path.join(dir, "home-profile") });
  assert.equal(owner, path.join(dir, "home-profile", "owner"));
  assert.equal(statSync(owner).mode & 0o777, 0o700);
  // The page reads its private folder only.
  assert.equal(privateFile(owner, "Example001", undefined), null);
  assert.equal(readPrivateText(owner, "Example001", "documents/x"), null);
});

test("without Volta or systemd-run, services run on this Node.js at full speed, and say so", () => {
  const lines = [];
  const searchPath = process.env.PATH;
  process.env.PATH = "";
  try {
    createServices({
      app: { dir, services: [] },
      profile: { serviceNode: "4.4.3", performance: { serviceCpuPercent: 24 } },
      log: (line) => lines.push(line)
    });
  } finally {
    process.env.PATH = searchPath;
  }
  assert.deepEqual(lines, [
    `services run on Node ${process.version}, not 4.4.3 (install Volta)`,
    "services run at full speed (no systemd-run)"
  ]);
});

test("a service is started once, only if the app has it, and stopped even when its group is gone", async (t) => {
  writeFileSync(
    path.join(dir, "sleeper.js"),
    `module.exports.onStart = function () { setInterval(function () {}, 1000); console.log("up"); };`
  );
  const seen = new EventEmitter();
  const services = createServices({
    app: { dir, services: [{ id: "Example001.Sleeper", src: "sleeper.js" }] },
    profile: {},
    log: (line) => seen.emit("line", line)
  });
  const line = (pattern) =>
    new Promise((resolve) => {
      const check = (entry) => {
        if (!pattern.test(entry)) return;
        seen.off("line", check);
        resolve(entry);
      };
      seen.on("line", check);
    });
  const up = line(/\[Sleeper\] up$/);
  assert.equal(services.start("Example001.Sleeper"), true);
  assert.equal(services.start("Example001.Sleeper"), true);
  assert.equal(services.start("Example001.Other"), false);
  await up;
  const stopped = line(/\[Sleeper\] stopped/);
  // The group was already gone: the service itself is stopped.
  t.mock.method(process, "kill", () => {
    throw Object.assign(new Error("kill ESRCH"), { code: "ESRCH" });
  });
  services.stopAll();
  t.mock.restoreAll();
  assert.equal(await stopped, "[Sleeper] stopped (0)");
});

test("a service stopped while it is still starting is stopped with its onStop", async () => {
  const service = path.join(dir, "slow-start.js");
  // It serves (a timer here), says so, then is still busy starting.
  writeFileSync(
    service,
    `module.exports.onStart = function () {
      setInterval(function () {}, 1000);
      console.log("up");
      var until = Date.now() + 300;
      while (Date.now() < until);
    };
    module.exports.onStop = function () { console.log("down"); };`
  );
  const child = spawn(process.execPath, [runner, service], {
    stdio: ["ignore", "pipe", "inherit"]
  });
  let output = "";
  child.stdout.on("data", (chunk) => {
    output += chunk;
    if (output === "up\n") child.kill("SIGTERM");
  });
  const [code] = await once(child, "close");
  assert.equal(code, 0);
  assert.equal(output, "up\ndown\n");
});

// A service that answers each request with the command it was given and the
// private folder it may have, and exits when told to.
function answeringService(name) {
  writeFileSync(
    path.join(dir, `${name}.js`),
    `module.exports.onRequest = function () {
      var request = tizen.application.getCurrentApplication().getRequestedAppControl();
      var cmd = request.appControl.data[0].value[0];
      var reply = function (value) {
        request.replyResult([new tizen.ApplicationControlData("answer", [cmd, value])]);
      };
      if (cmd === "exit") return tizen.application.getCurrentApplication().exit();
      if (cmd === "silent") return;
      if (cmd === "refuse") return request.replyFailure();
      if (cmd === "twice") {
        reply(new tizen.ApplicationControl("op").operation);
        return reply("again");
      }
      try {
        tizen.filesystem.resolve(
          cmd === "documents" ? "documents" : "wgt-private",
          function (dir) { reply(dir.toURI()); },
          function (error) { reply(error.name); }
        );
      } catch (error) {
        reply(error.name + ": " + error.message);
      }
    };
    module.exports.onExit = function () {
      console.log("exits");
    };`
  );
}

function servicesFor(name, { app, ...options } = {}) {
  return createServices({
    app: {
      dir,
      packageId: "Example001",
      services: [{ id: `Example001.${name}`, src: `${name}.js` }],
      ...app
    },
    profile: {},
    log: () => {},
    ...options
  });
}

const ask = async (services, id, cmd) => {
  const started = Date.now();
  const { reply } = services.request(id, [{ key: "cmd", value: [cmd] }]);
  const answer = await reply;
  return { answer: answer.data?.[0].value ?? answer, ms: Date.now() - started };
};

test("a service's reply comes as late as on the TV: later on its first start", async (t) => {
  answeringService("Replier");
  const services = servicesFor("Replier", { serviceReplyMs: { cold: 600, warm: 300 } });
  t.after(() => services.stopAll());
  const cold = await ask(services, "Example001.Replier", "start");
  assert.deepEqual(cold.answer, ["start", "SecurityError: Permission denied"]);
  // A timer can end a millisecond early by the clock.
  assert.ok(cold.ms >= 598, `cold ${cold.ms} ms`);
  const warm = await ask(services, "Example001.Replier", "notice");
  assert.equal(warm.answer[0], "notice");
  assert.ok(warm.ms >= 298 && warm.ms < 600, `warm ${warm.ms} ms`);
});

test("a service with filesystem.read resolves its private folder at the TV's path", async (t) => {
  answeringService("Reader");
  const services = servicesFor("Reader", {
    serviceReplyMs: 0,
    app: { privileges: ["http://tizen.org/privilege/filesystem.read"] }
  });
  t.after(() => services.stopAll());
  const { answer } = await ask(services, "Example001.Reader", "start");
  assert.deepEqual(answer, ["start", "file:///opt/usr/home/owner/apps_rw/Example001/data"]);
  // A root the harness does not keep is not found; a refusal and a second reply are the TV's.
  const other = await ask(services, "Example001.Reader", "documents");
  assert.deepEqual(other.answer, ["documents", "NotFoundError"]);
  assert.deepEqual((await ask(services, "Example001.Reader", "refuse")).answer, { failure: true });
  assert.deepEqual((await ask(services, "Example001.Reader", "twice")).answer, ["twice", "op"]);
});

test("a service runs, with nothing to do, until it exits; then it is gone", async () => {
  answeringService("Idler");
  const services = servicesFor("Idler", { serviceReplyMs: 0 });
  assert.deepEqual(services.list(), []);
  await ask(services, "Example001.Idler", "start");
  await new Promise((resolve) => setTimeout(resolve, 300));
  assert.deepEqual(services.list(), ["Example001.Idler"]);
  // What it never answers, and what is pending as it goes, fails.
  const silent = services.request("Example001.Idler", [{ key: "cmd", value: ["silent"] }]);
  const exit = await ask(services, "Example001.Idler", "exit");
  assert.deepEqual(exit.answer, { failure: true });
  assert.deepEqual(await silent.reply, { failure: true });
  assert.deepEqual(services.list(), []);
  assert.deepEqual(await services.reply(99), { failure: true });
  assert.equal(services.request("Example001.Other"), false);
});

test("the reply delay is the TV's unless a run sets it", () => {
  assert.deepEqual(replyDelay(undefined), { cold: 2000, warm: 1000 });
  assert.deepEqual(replyDelay(""), { cold: 2000, warm: 1000 });
  assert.deepEqual(replyDelay("0"), { cold: 0, warm: 0 });
  assert.deepEqual(replyDelay("1900,1000"), { cold: 1900, warm: 1000 });
  assert.deepEqual(replyDelay(0), { cold: 0, warm: 0 });
  assert.deepEqual(replyDelay({ cold: 5, warm: 1 }), { cold: 5, warm: 1 });
  assert.throws(() => replyDelay("soon"), /Bad service reply delay: soon/);
});
