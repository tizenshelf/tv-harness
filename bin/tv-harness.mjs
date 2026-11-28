#!/usr/bin/env node
import { parseArgs } from "node:util";
import { listProfiles } from "../src/profiles.mjs";
import { evaluate, key, shot } from "../src/remote.mjs";
import { run } from "../src/run.mjs";

const USAGE = `tv-harness <command>

  run --app <wgt|dir> [--profile tizen-9] [--headless] [--scale 0.5 (first window size)]
      [--port 4180] [--reset-storage] [--storage-app nuvio] [--verbose] [--writes]
      Opens the app the way the profile's TV runs it, in a window.
  shot <file.png>        Screenshot of the running app at TV resolution.
  key <name> [times]     Presses a remote key: ArrowUp, Enter, Back, MediaPlayPause, ...
  eval <expression>      Evaluates JavaScript in the running app.
  profiles               Lists the TV profiles.

Laptop keys in the window: arrows, Enter, Escape/Backspace = Back, Space =
Play/Pause, r g y b = color keys, i = Info, PageUp/PageDown = Channel.`;

const [command, ...rest] = process.argv.slice(2);
try {
  if (command === "run") {
    const { values } = parseArgs({
      args: rest,
      options: {
        app: { type: "string" },
        profile: { type: "string", default: "tizen-9" },
        headless: { type: "boolean", default: false },
        scale: { type: "string", default: "0.5" },
        port: { type: "string", default: "4180" },
        "reset-storage": { type: "boolean", default: false },
        "storage-app": { type: "string", default: "nuvio" },
        verbose: { type: "boolean", default: false },
        writes: { type: "boolean", default: false }
      }
    });
    if (!values.app) throw new Error("run needs --app <wgt|dir>");
    await run({
      app: values.app,
      profile: values.profile,
      headless: values.headless,
      scale: Number(values.scale),
      port: Number(values.port),
      resetStorage: values["reset-storage"],
      storageApp: values["storage-app"],
      verbose: values.verbose,
      writes: values.writes
    });
  } else if (command === "shot") {
    console.log(await shot(rest[0] || "tv.png"));
  } else if (command === "key") {
    await key(rest[0], Number(rest[1] || 1));
  } else if (command === "eval") {
    console.log(JSON.stringify(await evaluate(rest.join(" ")), null, 2));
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
