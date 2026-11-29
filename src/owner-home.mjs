import { mkdirSync, readFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";

// The TV's /home/owner as a folder of the profile: the shared folder apps
// hand files through (/home/owner/share) and each app's private data folder
// (/home/owner/apps_rw/<package>/data, also reached as /opt/usr/home/owner).
// Web Services see it at the TV's paths (service-runner.cjs), the page reads
// its app's private folder as tizen.filesystem's "wgt-private".
export function ownerHome(profile) {
  const dir = path.join(
    profile.dir || path.join(os.homedir(), ".cache", "tv-harness", "profiles", profile.id),
    "owner"
  );
  mkdirSync(dir, { recursive: true, mode: 0o700 });
  return dir;
}

// "wgt-private/<name>" -> the file in the app's private data folder, or
// null for anything else (other roots, a way out of the folder).
export function privateFile(home, packageId, virtualPath) {
  const match = /^wgt-private\/(.+)$/.exec(String(virtualPath || ""));
  if (!match) return null;
  const dataDir = path.join(home, "apps_rw", packageId, "data");
  const file = path.resolve(dataDir, match[1]);
  return file.startsWith(dataDir + path.sep) ? file : null;
}

export function readPrivateText(home, packageId, virtualPath) {
  const file = privateFile(home, packageId, virtualPath);
  if (!file) return null;
  try {
    return readFileSync(file, "utf8");
  } catch {
    return null;
  }
}

export function ensureAppDataDir(home, packageId) {
  mkdirSync(path.join(home, "apps_rw", packageId, "data"), { recursive: true, mode: 0o700 });
  mkdirSync(path.join(home, "share"), { recursive: true, mode: 0o700 });
}
