import { existsSync, readFileSync, readdirSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const builtInDir = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "profiles");

// Private data (a mirror of a real TV's app storage, its device answer) lives
// outside this repository: never committed, never printed.
export function privateRoot() {
  return (
    process.env.TV_HARNESS_HOME ||
    path.join(os.homedir(), ".local", "share", "tv-harness", "profiles")
  );
}

function readJson(file) {
  return JSON.parse(readFileSync(file, "utf8"));
}

export function listProfiles() {
  const ids = new Set(
    readdirSync(builtInDir)
      .filter((name) => name.endsWith(".json"))
      .map((name) => name.slice(0, -5))
  );
  if (existsSync(privateRoot())) readdirSync(privateRoot()).forEach((id) => ids.add(id));
  return [...ids].sort();
}

// A built-in profile, a private one, or a private one that extends a
// built-in one ("extends": "tizen-9").
export function loadProfile(id) {
  const privateDir = path.join(privateRoot(), id);
  const privateFile = path.join(privateDir, "profile.json");
  const own = existsSync(privateFile) ? readJson(privateFile) : null;
  const baseId = own?.extends || id;
  const builtInFile = path.join(builtInDir, `${baseId}.json`);
  const base = existsSync(builtInFile) ? readJson(builtInFile) : null;
  if (!own && !base) {
    throw new Error(`Unknown profile "${id}". Known: ${listProfiles().join(", ")}`);
  }
  const profile = { ...base, ...own, id };
  // Where the harness keeps what the TV would: browser data, /home/owner,
  // recordings. A built-in profile keeps it in the cache.
  profile.dir = existsSync(privateDir)
    ? privateDir
    : path.join(os.homedir(), ".cache", "tv-harness", "profiles", id);
  profile.storage = {};
  const appStorage = own?.apps || {};
  Object.entries(appStorage).forEach(([name, app]) => {
    if (app.storage) profile.storage[name] = path.join(privateDir, app.storage);
  });
  return profile;
}
