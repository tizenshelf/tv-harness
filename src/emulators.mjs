// An app on Samsung's own TV systems (emulators/), for the MCP server: each call is a tvs command.
import { execFile } from "node:child_process";
import { mkdtempSync, readdirSync, readFileSync, rmSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const cli = fileURLToPath(new URL("../emulators/tvs", import.meta.url));
const KEYS = {
  ArrowUp: "Up",
  ArrowDown: "Down",
  ArrowLeft: "Left",
  ArrowRight: "Right",
  Enter: "OK",
  MediaPlayPause: "Play",
  VolumeUp: "VolumeUp",
  VolumeDown: "VolumeDown",
  ChannelUp: "ChannelUp",
  ChannelDown: "ChannelDown",
  ColorF0Red: "XF86Red",
  ColorF1Green: "XF86Green",
  ColorF2Yellow: "XF86Yellow",
  ColorF3Blue: "XF86Blue",
  Info: "XF86Info",
  Back: "Back",
  Home: "Home"
};
for (let digit = 0; digit <= 9; digit += 1) KEYS[digit] = String(digit);

/** Runs a tvs command; what it says on failure is the error. */
export function tvs(...args) {
  return new Promise((resolve, reject) => {
    execFile(cli, args, { maxBuffer: 1 << 26 }, (error, stdout, stderr) => {
      if (error) reject(new Error([stderr, stdout, error.message].find(Boolean).trim()));
      else resolve(stdout);
    });
  });
}

const APP_ID = /^[A-Za-z0-9]{10}\.[A-Za-z0-9_.]+$/;

/**
 * `app`: a .wgt, or the id of an app on the TV, which opens as from Home and so without DevTools.
 * `ours`: the versions that this server started; a TV that runs and is not one of them is somebody's.
 */
export async function startOnTv(
  app,
  version,
  { ours = new Set(), shared = false } = {},
  run = tvs
) {
  const tv = JSON.parse(await run("list", "--json")).find((one) => one.version === version);
  if (!tv) throw new Error(`There is no Tizen ${version} emulator`);
  if (!tv.downloaded) {
    throw new Error(
      `Tizen ${version} is not on this computer. A person downloads it once and accepts Samsung's licence: emulators/tvs start ${version}`
    );
  }
  if (["off", "failed", "ended"].includes(tv.state)) {
    ours.add(version);
    await run("start", version);
  } else if (!ours.has(version) && !shared) {
    throw new Error(
      `Tizen ${version} runs already, so somebody may use it. Take another version; if the TV is yours or the person agrees, pass shared: true`
    );
  }
  if (APP_ID.test(app)) {
    await run("close", app, version);
    await run("open", app, version);
    return { version, id: app, devtools: false };
  }
  const said = await run("install", app, version, "--devtools");
  const [, id] = /^Tizen \S+ +(\S+) +installed/m.exec(said);
  return { version, id, devtools: true };
}

export const stopOnTv = ({ version, id }, run = tvs) => run("close", id, version);

export const stopTv = (version, run = tvs) => run("stop", version);

const NO_DEVTOOLS =
  "The app was opened by its id, so without DevTools: use screenshot and tv_log, or start its .wgt";

export const logOfTv = ({ version }, only, lines, run = tvs) =>
  run("log", version, `--lines=${lines}`, ...(only ? [`--only=${only}`] : []));

export async function evaluateOnTv({ version, devtools }, expression, run = tvs) {
  if (!devtools) throw new Error(NO_DEVTOOLS);
  return JSON.parse(await run("eval", version, "--", expression));
}

export async function pressOnTv({ version, devtools }, name, times, expect, run = tvs) {
  const key = KEYS[name];
  if (!key) throw new Error(`The TV has no key ${name}: ${Object.keys(KEYS).join(", ")}`);
  if (expect && !devtools) throw new Error(NO_DEVTOOLS);
  if (name === "Enter" && !expect && devtools) {
    throw new Error("Enter needs expect: what must have focus");
  }
  // tvs looks for expect once in each run, so an Enter that repeats is a run for each press.
  const [runs, keys] = expect ? [times, 1] : [1, times];
  for (let done = 0; done < runs; done += 1) {
    await run("key", version, ...Array(keys).fill(key), ...(expect ? [`--expect=${expect}`] : []));
  }
}

export async function shotOfTv({ version }, width, run = tvs) {
  const folder = mkdtempSync(path.join(os.tmpdir(), "tvs-shot-"));
  try {
    await run("shot", version, "--folder", folder, `--width=${width}`);
    return readFileSync(path.join(folder, readdirSync(folder)[0]));
  } finally {
    rmSync(folder, { recursive: true });
  }
}
