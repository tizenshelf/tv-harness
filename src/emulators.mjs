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
  Back: "Back",
  Home: "Home"
};

/** Runs a tvs command; what it says on failure is the error. */
export function tvs(...args) {
  return new Promise((resolve, reject) => {
    execFile(cli, args, { maxBuffer: 1 << 26 }, (error, stdout, stderr) => {
      if (error) reject(new Error([stderr, stdout, error.message].find(Boolean).trim()));
      else resolve(stdout);
    });
  });
}

export async function startOnTv(app, version, run = tvs) {
  const tv = JSON.parse(await run("list", "--json")).find((one) => one.version === version);
  if (!tv) throw new Error(`There is no Tizen ${version} emulator`);
  if (!tv.downloaded) {
    throw new Error(
      `Tizen ${version} is not on this computer. A person downloads it once and accepts Samsung's licence: emulators/tvs start ${version}`
    );
  }
  if (tv.state !== "on") await run("start", version);
  const said = await run("install", app, version, "--devtools");
  const [, id] = /^Tizen \S+ +(\S+) +installed/m.exec(said);
  return { version, id };
}

export const stopOnTv = ({ version, id }, run = tvs) => run("close", id, version);

export async function evaluateOnTv({ version }, expression, run = tvs) {
  return JSON.parse(await run("eval", version, "--", expression));
}

export async function pressOnTv({ version }, name, times, expect, run = tvs) {
  const key = KEYS[name];
  if (!key) throw new Error(`The TV has no key ${name}: ${Object.keys(KEYS).join(", ")}`);
  if (name === "Enter" && !expect) throw new Error("Enter needs expect: what must have focus");
  await run(
    "key",
    version,
    ...Array.from({ length: times }, () => key),
    ...(expect ? [`--expect=${expect}`] : [])
  );
}

export async function shotOfTv({ version }, run = tvs) {
  const folder = mkdtempSync(path.join(os.tmpdir(), "tvs-shot-"));
  try {
    await run("shot", version, "--folder", folder);
    return readFileSync(path.join(folder, readdirSync(folder)[0]));
  } finally {
    rmSync(folder, { recursive: true });
  }
}
