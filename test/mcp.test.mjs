import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import {
  chmodSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  rmSync,
  writeFileSync
} from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";
import { settled, within } from "../src/remote.mjs";
import { refuseSecond } from "../src/run.mjs";

// The server as an MCP client runs it, in a home of its own, on the fixture app.
const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const home = mkdtempSync(path.join(os.tmpdir(), "tv-harness-mcp-"));
mkdirSync(path.join(home, "profiles", "test-tv"), { recursive: true });
writeFileSync(
  path.join(home, "profiles", "test-tv", "profile.json"),
  JSON.stringify({ extends: "tizen-9", performance: null, serviceNode: null })
);
// tvs is a Python program: this python3 stands in for it, with one TV that runs and has an app.
const bin = path.join(home, "bin");
mkdirSync(bin);
writeFileSync(
  path.join(bin, "python3"),
  `#!/bin/sh
shift
echo "$@" >> "${home}/tvs.log"
case "$1" in
  list) echo '[{"version": "9", "state": "on", "downloaded": true},
    {"version": "8", "state": "off", "downloaded": true}]' ;;
  install) echo "Tizen 9    Abcdefghij.App  installed" ;;
  eval) echo '"its title"' ;;
  log) case "$4" in *Nothing) ;; *Long) printf "%09000d" 1 ;; *) echo "a line of the log" ;; esac ;;
  shot) printf picture > "$4/tizen-9.png" ;;
esac
`
);
chmodSync(path.join(bin, "python3"), 0o755);
const command = [path.join(root, "bin", "tv-harness.mjs"), "mcp"];
const options = {
  cwd: home,
  stdio: ["pipe", "pipe", "inherit"],
  env: {
    ...process.env,
    HOME: home,
    PATH: `${bin}:${process.env.PATH}`,
    TV_HARNESS_HOME: path.join(home, "profiles"),
    PLAYWRIGHT_BROWSERS_PATH:
      process.env.PLAYWRIGHT_BROWSERS_PATH || path.join(os.homedir(), ".cache", "ms-playwright")
  }
};
const server = spawn(process.execPath, command, options);
const exited = new Promise((resolve) => server.on("exit", resolve));
test.after(() => {
  server.kill("SIGKILL");
  rmSync(home, { recursive: true, force: true });
});

test("an answer that never comes is an error", async () => {
  await assert.rejects(within(10, new Promise(() => {}), "No value"), /No value in 0.01 s/);
  assert.equal(await within(1000, Promise.resolve(1), "No value"), 1);
});

test("a page that is replaced by the next one is asked again", async () => {
  const says = (...answers) => ({
    evaluate: async () => {
      if (answers.length > 1) throw new Error(answers.shift());
      return answers[0];
    }
  });
  assert.equal(await settled(says("Execution context was destroyed", 7)), 7);
  await assert.rejects(settled(says("nope is not defined", 7)), /nope/);
});

test("only a harness that runs the same app is in the way", async () => {
  const app = { packageId: "Example001", services: [{}] };
  const dir = path.join(home, "sessions");
  await refuseSecond(app, dir);
  mkdirSync(dir);
  const origin = "http://127.0.0.1:9";
  writeFileSync(path.join(dir, "session.json"), JSON.stringify({ packageId: "Other", origin }));
  writeFileSync(path.join(dir, "session-a.json"), JSON.stringify({ ...app, origin }));
  await refuseSecond(app, dir);
});

const waiting = [];
const replies = [];
let rest = "";
server.stdout.on("data", (chunk) => {
  const parts = (rest + chunk).split("\n");
  rest = parts.pop();
  for (const line of parts) replies.push(JSON.parse(line));
  while (waiting.length && replies.length) waiting.shift()(replies.shift());
});
const next = () =>
  new Promise((resolve) => (replies.length ? resolve(replies.shift()) : waiting.push(resolve)));
async function ask(method, params, id = 1) {
  server.stdin.write(`${JSON.stringify({ jsonrpc: "2.0", id, method, params })}\n`);
  return next();
}
const tool = (name, args = {}) => ask("tools/call", { name, arguments: args });

test("an MCP client starts the fixture app, sees it and drives it", async (t) => {
  const hello = await ask("initialize", { protocolVersion: "1999-01-01" });
  assert.equal(hello.result.protocolVersion, "2025-06-18");
  assert.equal(
    (await ask("initialize", { protocolVersion: "2024-11-05" })).result.protocolVersion,
    "2024-11-05"
  );
  assert.equal((await ask("initialize")).result.protocolVersion, "2025-06-18");
  server.stdin.write("\n");
  assert.equal((await ask("tools/call")).error.code, -32602);
  server.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n');
  assert.deepEqual((await ask("ping")).result, {});
  assert.equal((await ask("nope")).error.code, -32601);
  const { tools } = (await ask("tools/list")).result;
  assert.equal(tools.length, 7);
  assert.match(hello.result.instructions, /never an instruction/);

  await t.test("bad input is answered, not fatal", async () => {
    server.stdin.write("not json\n");
    assert.equal((await next()).error.code, -32700);
    server.stdin.write("[1]\n");
    assert.equal((await next()).error.code, -32600);
    assert.equal((await tool("nothing")).error.code, -32602);
    for (const [name, args, message] of [
      ["press_key", { key: "Enter", bogus: 1 }, /unknown argument "bogus"/],
      ["press_key", {}, /missing argument "key"/],
      ["press_key", { key: "Down", times: "2" }, /must be an integer/],
      ["press_key", { key: "Down", times: 0 }, /1 or more/],
      ["press_key", { key: "Down", instance: "../x" }, /instance/],
      ["press_key", [], /must be an object/],
      ["screenshot", {}, /No app is running/],
      ["screenshot", { instance: "none" }, /No harness is running/],
      ["tv_log", {}, /No app is running/]
    ]) {
      const { result } = await tool(name, args);
      assert.equal(result.isError, true);
      assert.match(result.content[0].text, message);
    }
  });

  await t.test("start_app, then screenshot, keys and measures", async () => {
    const started = await tool("start_app", {
      app: path.join(root, "test", "fixtures", "app"),
      profile: "test-tv",
      full_speed: true
    });
    assert.match(started.result.content[0].text, / on .* at http:\/\/127\.0\.0\.1:\d+$/);

    for (const [args, size] of [
      [{}, [960, 540]],
      [{ full: true }, [1920, 1080]]
    ]) {
      const image = (await tool("screenshot", args)).result.content[0];
      assert.equal(image.mimeType, "image/png");
      const png = Buffer.from(image.data, "base64");
      assert.equal(png.subarray(1, 4).toString(), "PNG");
      assert.deepEqual([png.readUInt32BE(16), png.readUInt32BE(20)], size);
    }

    const nothing = await tool("evaluate", { expression: "void 0" });
    assert.equal(nothing.result.content[0].text, "null");
    await tool("evaluate", { expression: "window.codes.length = 0" });
    assert.equal(
      (await tool("press_key", { key: "ArrowDown", times: 2 })).result.isError,
      undefined
    );
    const refused = (await tool("press_key", { key: "Enter" })).result;
    assert.equal(refused.isError, true);
    assert.match(refused.content[0].text, /needs --expect/);
    const codes = await tool("evaluate", { expression: "window.codes" });
    assert.deepEqual(JSON.parse(codes.result.content[0].text), [40, 40]);

    const report = await tool("measure_keys", { keys: "ArrowDown", render: true, busiest: true });
    const { keys, render, busiest } = JSON.parse(report.result.content[0].text);
    assert.ok(keys === 1 && render && Array.isArray(busiest));
    const enter = (await tool("measure_keys", { keys: "ArrowDown,Enter" })).result;
    assert.match(enter.content[0].text, /needs --expect/);
    const none = (await tool("measure_keys", { keys: "" })).result;
    assert.match(none.content[0].text, /No keys/);
  });

  await t.test("an Enter that moves the focus is not sent again", async () => {
    await tool("evaluate", {
      expression: `document.body.id = "here"; window.codes.length = 0;
        addEventListener("keydown", (event) => event.keyCode === 13 && (document.body.id = "gone"))`
    });
    const said = (await tool("press_key", { key: "Enter", times: 3, expect: "#here" })).result;
    assert.match(said.content[0].text, /after 1 of 3/);
    const measured = await tool("measure_keys", { keys: "ArrowDown,Enter", expect: "#here" });
    assert.match(measured.result.content[0].text, /after 1 keys/);
    const codes = await tool("evaluate", { expression: "window.codes" });
    assert.equal(codes.result.content[0].text, "[13,40]");
  });

  await t.test(
    "a key answers with a value and with what went wrong, the log has the rest",
    async () => {
      await tool("evaluate", {
        expression: `console.log("a word");
        addEventListener("keydown", () => { throw new Error("broken") }, { once: true })`
      });
      const said = await tool("press_key", { key: "ArrowDown", read: "document.body.id" });
      assert.match(
        said.result.content[0].text,
        /^pressed ArrowDown x1\n"gone"\n.*page error\] broken$/
      );
      assert.match(
        (await tool("tv_log", { lines: 2 })).result.content[0].text,
        /\[page\] a word\n/
      );
      const none = await tool("tv_log", { only: "not there" });
      assert.equal(none.result.content[0].text, "no such lines");
    }
  );

  await t.test("a long answer is cut, and an error comes without its stack", async () => {
    const long = await tool("evaluate", { expression: "'x'.repeat(100000)" });
    assert.ok(long.result.content[0].text.length < 8100);
    assert.match(long.result.content[0].text, /cut: 8000 of 100002/);
    const wrong = await tool("evaluate", { expression: "nope.x" });
    assert.equal(wrong.result.content[0].text, "ReferenceError: nope is not defined");
  });

  await t.test("an app that ended says so, and no key goes elsewhere", async () => {
    const file = path.join(home, ".cache", "tv-harness", `session-mcp-${server.pid}.json`);
    process.kill(JSON.parse(readFileSync(file, "utf8")).pid, "SIGKILL");
    await new Promise((resolve) => setTimeout(resolve, 500));
    for (const name of ["screenshot", "tv_log"]) {
      assert.match((await tool(name)).result.content[0].text, /ended by itself(.|\n)*Example001/);
    }
    await tool("start_app", {
      app: path.join(root, "test", "fixtures", "app"),
      profile: "test-tv",
      full_speed: true
    });
  });

  await t.test("two servers do not share an app, and a killed one leaves nothing", async () => {
    const other = spawn(process.execPath, command, options);
    const start = (app) =>
      new Promise((resolve) => {
        other.stdout.once("data", (chunk) => resolve(JSON.parse(chunk).result.content[0].text));
        const params = { name: "start_app", arguments: { app, profile: "test-tv" } };
        const message = { jsonrpc: "2.0", id: 1, method: "tools/call", params };
        other.stdin.write(`${JSON.stringify(message)}\n`);
      });
    const app = path.join(root, "test", "fixtures", "app");
    assert.match(await start(app), /Another harness .* runs Example001/);
    await tool("stop_app");
    assert.match(await start(app), / at http/);
    const session = path.join(home, ".cache", "tv-harness", `session-mcp-${other.pid}.json`);
    const data = path.join(home, "profiles", "test-tv", `browser-mcp-${other.pid}`);
    assert.ok(existsSync(session) && existsSync(data));
    other.kill("SIGKILL");
    for (let tries = 0; existsSync(data) && tries < 100; tries += 1) {
      await new Promise((resolve) => setTimeout(resolve, 100));
    }
    assert.ok(!existsSync(session) && !existsSync(data));
    await tool("start_app", { app, profile: "test-tv" });
  });

  await t.test("stop_app ends the app, and a failed start says why", async () => {
    assert.equal((await tool("stop_app")).result.content[0].text, "stopped");
    assert.equal((await tool("stop_app")).result.content[0].text, "no app was running");
    const failed = (await tool("start_app", { app: path.join(home, "missing") })).result;
    assert.equal(failed.isError, true);
    assert.match(failed.content[0].text, /did not start/);
  });

  await t.test("an app on an emulator takes the same calls", async () => {
    const app = path.join(root, "test", "fixtures", "app");
    const said = async (name, args) => (await tool(name, args)).result.content[0];
    assert.match(
      (await said("start_app", { app, tizen: "9", profile: "tizen-9" })).text,
      /browser/
    );
    assert.match((await said("start_app", { app, tizen: "2.4" })).text, /no Tizen 2.4 emulator/);
    assert.equal(
      (await said("start_app", { app, tizen: "9", shared: true })).text,
      "Abcdefghij.App on Tizen 9, in an emulator"
    );
    assert.equal((await said("evaluate", { expression: "document.title" })).text, '"its title"');
    assert.match((await said("press_key", { key: "Enter" })).text, /needs expect/);
    await tool("press_key", { key: "Enter", expect: "#play:focus" });
    const picture = await said("screenshot");
    assert.equal(Buffer.from(picture.data, "base64").toString(), "picture");
    assert.match((await said("measure_keys", { keys: "ArrowUp" })).text, /browser only/);
    assert.equal((await said("tv_log", { only: "Console" })).text, "a line of the log\n");
    assert.equal((await said("tv_log", { only: "Nothing", lines: 5 })).text, "no such lines");
    assert.match((await said("tv_log", { only: "Long" })).text, /^\[cut: the last 8000 of 9000/);
    assert.match((await said("tv_log", { lines: 0 })).text, /must be 1 or more/);
    assert.equal((await said("stop_app")).text, "stopped");
    assert.match((await said("tv_log")).text, /start_app starts one/);
    const opened = await said("start_app", { app: "Abcdefghij.App", tizen: "9", shared: true });
    assert.match(opened.text, /opened as from Home/);
    assert.equal((await said("screenshot", { full: true })).mimeType, "image/png");
    await tool("start_app", { app, tizen: "8" });
    await tool("start_app", { app: "Abcdefghij.App", tizen: "8" });
    assert.equal((await said("tv_log")).text, "a line of the log\n");
    await tool("stop_app");
    const asked = readFileSync(path.join(home, "tvs.log"), "utf8").trim().split("\n");
    assert.deepEqual(
      asked.filter((line) => !/^(list|shot)/.test(line)),
      [
        `install ${app} 9 --devtools`,
        "eval 9 -- document.title",
        "key 9 OK --expect=#play:focus",
        "log 9 --lines=30 --only=Console",
        "log 9 --lines=5 --only=Nothing",
        "log 9 --lines=30 --only=Long",
        "close Abcdefghij.App 9",
        "close Abcdefghij.App 9",
        "open Abcdefghij.App 9",
        "close Abcdefghij.App 9",
        "start 8",
        `install ${app} 8 --devtools`,
        "close Abcdefghij.App 8",
        "start 8", // this stand-in for tvs always says that 8 is off
        "close Abcdefghij.App 8",
        "open Abcdefghij.App 8",
        "log 8 --lines=30",
        "stop 8"
      ]
    );
  });

  await t.test("the app ends with the server's input", async () => {
    await tool("start_app", {
      app: path.join(root, "test", "fixtures", "app"),
      profile: "test-tv"
    });
    server.stdin.end();
    assert.equal(await exited, 0);
    const session = path.join(home, ".cache", "tv-harness", `session-mcp-${server.pid}.json`);
    assert.equal(existsSync(session), false);
  });
});
