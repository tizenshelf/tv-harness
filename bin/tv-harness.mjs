#!/usr/bin/env node
import { parseArgs } from "node:util";
import { listProfiles } from "../src/profiles.mjs";
import { readFileSync } from "node:fs";
import { evaluate, key, shot, marks, perf } from "../src/remote.mjs";
import { overBudget } from "../src/render.mjs";
import { serve } from "../src/mcp.mjs";
import { run } from "../src/run.mjs";

const USAGE = `tv-harness <command>

  run --app <wgt|dir> [--profile tizen-9] [--headless] [--scale 0.5 (first window size)]
      [--port 4180] [--cdp-port 9333] [--instance default] [--reset-storage]
      [--storage-app nuvio] [--verbose] [--writes] [--full-speed]
      [--record name | --replay name]
      Opens the app the way the profile's TV runs it, in a window. Several
      instances can run side by side: give each its own --instance, --port and
      --cdp-port (the app's own service ports stay shared).
  shot <file.png> [--instance name]       Screenshot at TV resolution.
  key <name> [times] [--expect selector] [--instance name]
                                          Remote key: ArrowUp, Enter, Back, ... Enter needs
                                          --expect: a selector that matches only while the
                                          right element has focus; no match sends nothing.
  eval <expression> [--instance name]     JavaScript in the running app.
  perf <keys> [--interval 300] [--settle 1000] [--profile out.cpuprofile] [--render]
       [--budget file.json --screen name] [--expect selector] [--instance name]
      Presses keys ("ArrowRight*5,ArrowDown") and reports each key's time
      to screen, frame pacing and long main-thread tasks. --render adds
      raster tiles by layer, layer births and main-thread animations per
      key; --budget checks them against a screen's budget (exit 1 if over),
      taking its keys from there when none are given.
  marks [--instance name]                 The app's performance marks.
  profiles                                Lists the TV profiles.
  mcp                                     MCP server on stdin and stdout: start_app, screenshot,
                                          press_key, evaluate, measure_keys, ... for agents.

Laptop keys in the window: arrows, Enter, Escape/Backspace = Back, Space =
Play/Pause, r g y b = color keys, i = Info, PageUp/PageDown = Channel.`;

// An instance names a session file: nothing that could leave its folder.
function checkInstance(name) {
  if (!/^[A-Za-z0-9_-]+$/.test(name || "")) throw new Error("--instance: letters, digits, - and _");
  return name;
}

// --instance for the commands that drive a running harness.
function instanceOf(args) {
  const index = args.indexOf("--instance");
  if (index < 0) return { instance: "default", rest: args };
  return {
    instance: checkInstance(args[index + 1]),
    rest: args.filter((_, at) => at !== index && at !== index + 1)
  };
}

const [command, ...args] = process.argv.slice(2);
try {
  if (command === "run") {
    const { values } = parseArgs({
      args,
      options: {
        app: { type: "string" },
        profile: { type: "string", default: "tizen-9" },
        headless: { type: "boolean", default: false },
        scale: { type: "string", default: "0.5" },
        port: { type: "string", default: "4180" },
        "cdp-port": { type: "string", default: "9333" },
        instance: { type: "string", default: "default" },
        "reset-storage": { type: "boolean", default: false },
        "storage-app": { type: "string", default: "nuvio" },
        verbose: { type: "boolean", default: false },
        writes: { type: "boolean", default: false },
        "full-speed": { type: "boolean", default: false },
        record: { type: "string" },
        replay: { type: "string" }
      }
    });
    if (!values.app) throw new Error("run needs --app <wgt|dir>");
    checkInstance(values.instance);
    await run({
      app: values.app,
      profile: values.profile,
      headless: values.headless,
      scale: Number(values.scale),
      port: Number(values.port),
      cdpPort: Number(values["cdp-port"]),
      instance: values.instance,
      resetStorage: values["reset-storage"],
      storageApp: values["storage-app"],
      verbose: values.verbose,
      writes: values.writes,
      fullSpeed: values["full-speed"],
      record: values.record,
      replay: values.replay
    });
  } else if (command === "shot") {
    const { instance, rest } = instanceOf(args);
    console.log(await shot(rest[0] || "tv.png", instance));
  } else if (command === "key") {
    const { instance, rest: all } = instanceOf(args);
    const at = all.indexOf("--expect");
    const expect = at >= 0 ? all[at + 1] : undefined;
    const rest = at >= 0 ? all.filter((_, index) => index !== at && index !== at + 1) : all;
    const times = Number(rest[1] || 1);
    if (!Number.isInteger(times) || times < 1) throw new Error(`key: "${rest[1]}" is no count`);
    await key(rest[0], times, instance, expect);
  } else if (command === "eval") {
    const { instance, rest } = instanceOf(args);
    // undefined, which JSON has not, prints as null.
    console.log(JSON.stringify((await evaluate(rest.join(" "), instance)) ?? null, null, 2));
  } else if (command === "perf") {
    const { instance, rest } = instanceOf(args);
    const { values, positionals } = parseArgs({
      args: rest,
      allowPositionals: true,
      options: {
        interval: { type: "string", default: "300" },
        settle: { type: "string", default: "1000" },
        profile: { type: "string" },
        render: { type: "boolean", default: false },
        expect: { type: "string" },
        budget: { type: "string" },
        screen: { type: "string" }
      }
    });
    let budget = null;
    if (values.budget) {
      budget = JSON.parse(readFileSync(values.budget, "utf8"))[values.screen];
      if (!budget) throw new Error(`No budget for screen "${values.screen}" in ${values.budget}`);
    }
    const report = await perf(
      positionals.join(",") || budget?.keys,
      {
        interval: Number(budget?.interval || values.interval),
        settleMs: Number(budget?.settle || values.settle),
        profile: values.profile,
        render: values.render || Boolean(budget),
        expect: values.expect
      },
      instance
    );
    if (budget)
      report.budget = { screen: values.screen, over: overBudget(report.render, budget, report) };
    console.log(JSON.stringify(report, null, 2));
    if (report.budget?.over.length) process.exit(1);
  } else if (command === "marks") {
    const { instance } = instanceOf(args);
    console.log(JSON.stringify(await marks(instance), null, 2));
  } else if (command === "mcp") {
    await serve();
    process.exit(0);
  } else if (command === "profiles") {
    console.log(listProfiles().join("\n"));
  } else {
    console.log(USAGE);
    process.exit(command ? 2 : 0);
  }
} catch (error) {
  console.error(error.message);
  process.exit(1);
}
