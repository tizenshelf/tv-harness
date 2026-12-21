import { execFileSync } from "node:child_process";
import {
  chmodSync,
  existsSync,
  mkdirSync,
  readdirSync,
  readFileSync,
  rmSync,
  statSync,
  writeFileSync
} from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";
import { applyToPage, browserExecutable, chromiumArgs, describe } from "./performance.mjs";
import { ensureAppDataDir, ownerHome, readPrivateText } from "./owner-home.mjs";
import { openApp } from "./package.mjs";
import { loadProfile } from "./profiles.mjs";
import { createServer } from "./server.mjs";
import { createServices } from "./services.mjs";

const pageScript = path.join(path.dirname(fileURLToPath(import.meta.url)), "page", "tv.js");
// Each running harness is an instance with its own session file, CDP port,
// page port and browser data, so several can run side by side.
export function sessionFile(instance = "default") {
  const name = instance === "default" ? "session.json" : `session-${instance}.json`;
  return path.join(os.homedir(), ".cache", "tv-harness", name);
}

// The ports of an app's Web Services are fixed in the app. A second harness with the same app
// would talk to the services of the first, perhaps of another build, and nothing would show it.
export async function refuseSecond(app, dir = path.dirname(sessionFile())) {
  if (!app.services.length || !existsSync(dir)) return;
  for (const name of readdirSync(dir).filter((file) => /^session.*\.json$/.test(file))) {
    const { packageId, origin, pid } = JSON.parse(readFileSync(path.join(dir, name), "utf8"));
    if (packageId !== app.packageId) continue;
    const runs = await fetch(`${origin}/__harness/blank`).catch(() => null);
    if (runs?.ok) {
      throw new Error(
        `Another harness (process ${pid}) runs ${app.packageId}, and both would use its services. Stop it first, if it is yours`
      );
    }
  }
}

// What every page runs before the app: the harness's settings and the TV
// side of the page (page/tv.js).
export function tvScript(profile, app, control) {
  return `window.__TV_HARNESS__ = ${JSON.stringify({
    profile,
    app: {
      appId: app.appId,
      packageId: app.packageId,
      version: app.version,
      privileges: app.privileges,
      services: app.services.map((service) => service.id)
    },
    control
  })};\n${readFileSync(pageScript, "utf8")}`;
}

function log(line) {
  console.log(`${new Date().toISOString().slice(11, 19)} ${line}`);
}

// Keeps a normal (not maximized or fullscreen) window at the TV screen's
// shape: once a resize settles, the height follows the width, so the TV
// screen fills the window without bars.
async function keepTvShape(context, page, viewport) {
  const session = await context.newCDPSession(page);
  const { windowId } = await session.send("Browser.getWindowForTarget");
  const ratio = viewport.height / viewport.width;
  let seen = "";
  let stableSince = 0;
  const check = async () => {
    const { bounds } = await session.send("Browser.getWindowBounds", { windowId });
    const key = `${bounds.width}x${bounds.height}:${bounds.windowState}`;
    if (key !== seen) {
      seen = key;
      stableSince = Date.now();
      return;
    }
    if (bounds.windowState !== "normal" || Date.now() - stableSince < 400) return;
    const [innerWidth, innerHeight] = await page.evaluate(() => [
      globalThis.innerWidth,
      globalThis.innerHeight
    ]);
    const wanted = Math.round(innerWidth * ratio);
    if (Math.abs(wanted - innerHeight) <= 1) return;
    await session.send("Browser.setWindowBounds", {
      windowId,
      bounds: { height: bounds.height - innerHeight + wanted }
    });
  };
  const timer = setInterval(() => check().catch(() => {}), 200);
  page.on("close", () => clearInterval(timer));
}

// Hosts the profile keeps read-only (a real account behind a mirrored
// storage): reads pass, writes are refused, so trying things out never
// changes the account. --writes lets them through.
// Paths that are reads although they are POSTs (the profile lists them, for
// example an API's "pull" procedures) pass as well.
export function isBlockedWrite(request, hosts = [], readPaths = []) {
  if (!hosts.length || ["GET", "HEAD", "OPTIONS"].includes(request.method)) return false;
  const url = new URL(request.url);
  if (readPaths.some((prefix) => url.pathname.startsWith(prefix))) return false;
  return hosts.some((entry) => url.hostname === entry || url.hostname.endsWith(`.${entry}`));
}

async function keepHostsReadOnly(context, hosts = [], readPaths = [], allowWrites = false) {
  if (!hosts.length || allowWrites) return;
  await context.route("**/*", (route) => {
    const request = route.request();
    if (!isBlockedWrite({ method: request.method(), url: request.url() }, hosts, readPaths)) {
      return route.fallback();
    }
    const url = new URL(request.url());
    log(`[read-only] ${request.method()} ${url.hostname}${url.pathname} refused`);
    // As if the network failed: an invented answer could be taken for data.
    return route.abort("connectionfailed");
  });
  log(`read-only hosts: ${hosts.length}, read paths: ${readPaths.length}`);
}

// The DevTools port Chromium picked for port 0. It writes the file once its
// DevTools server listens, which can be after Playwright's own connection is
// up, so the file is waited for, within a bound.
export async function devToolsPort(file, timeoutMs = 10000) {
  const until = Date.now() + timeoutMs;
  for (;;) {
    const port = existsSync(file) ? Number(readFileSync(file, "utf8").split("\n")[0]) : 0;
    if (port > 0) return port;
    if (Date.now() > until) throw new Error(`Chromium wrote no DevTools port to ${file}`);
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
}

// The TV lets a web app reach only the origins its config.xml names in
// <access> elements: none refuses all, "*" allows all, an origin allows its
// scheme, host and port (none named is the scheme's default), and with
// subdomains="true" its subdomains too. The app's own files always load.
export function isAllowedByAccess(url, rules = [], appOrigin = "") {
  const target = new URL(url);
  if (!/^(https?|wss?):$/.test(target.protocol) || target.origin === appOrigin) return true;
  return rules.some(({ origin, subdomains }) => {
    if (origin === "*") return true;
    let rule;
    try {
      rule = new URL(origin);
    } catch {
      return false;
    }
    if (rule.protocol !== target.protocol || rule.port !== target.port) return false;
    return (
      rule.hostname === target.hostname ||
      (subdomains && target.hostname.endsWith(`.${rule.hostname}`))
    );
  });
}

async function holdToAccess(context, rules, appOrigin) {
  // "*" refuses nothing; such an app's requests are not intercepted at all.
  if (rules.some((rule) => rule.origin === "*")) return;
  await context.route("**/*", (route) => {
    const url = route.request().url();
    if (isAllowedByAccess(url, rules, appOrigin)) return route.fallback();
    const { origin } = new URL(url);
    log(`[access] ${origin} refused: not in the app's <access> rules`);
    return route.abort("accessdenied");
  });
  log(`access rules: ${rules.map((rule) => rule.origin).join(", ") || "none"}`);
}

// The app's network, recorded once and replayed, so two runs see the same
// answers at the same speed and can be compared. Only the internet is
// recorded: the app's own files and its Web Services stay live. A recording
// holds account data, so it lives with the private profile. Registered
// before the read-only guard, which therefore still sees every request first.
export function harFile(profile, name) {
  if (!/^[A-Za-z0-9_-]+$/.test(name)) throw new Error("recording names: letters, digits, - and _");
  mkdirSync(path.join(profile.dir, "recordings"), { recursive: true, mode: 0o700 });
  return path.join(profile.dir, "recordings", `${name}.zip`);
}

export const INTERNET_ONLY = /^https?:\/\/(?!(127\.0\.0\.1|localhost|\[::1\])[:/])/;

// An image the recording caught while its request was cut short (a hero
// preload the app replaced, for example) is saved as a 200 with an empty
// body: an empty attached file, or no body at all. Replayed, it fails to
// decode and the app shows its fallback, which the TV never does. Such
// entries are left out of the replay, so those images come from the
// network as they do on the TV.
export function withoutEmptyImages(har, bodySize) {
  const entries = har.log.entries.filter((entry) => {
    const { status, content = {} } = entry.response;
    const image = /^image\//i.test(content.mimeType || "");
    const empty = content._file ? bodySize(content._file) === 0 : !content.text;
    return !(image && status === 200 && empty);
  });
  return {
    har: { ...har, log: { ...har.log, entries } },
    dropped: har.log.entries.length - entries.length
  };
}

// The replay reads an unpacked copy of the recording (private, next to it)
// whose HAR has the empty images left out.
function replayCopy(file) {
  const dir = path.join(path.dirname(file), `.${path.basename(file, ".zip")}-replay`);
  rmSync(dir, { recursive: true, force: true });
  mkdirSync(dir, { recursive: true, mode: 0o700 });
  execFileSync("unzip", ["-q", "-o", file, "-d", dir]);
  const harName = readdirSync(dir).find((name) => name.endsWith(".har"));
  const harPath = path.join(dir, harName);
  const { har, dropped } = withoutEmptyImages(JSON.parse(readFileSync(harPath, "utf8")), (name) =>
    existsSync(path.join(dir, name)) ? statSync(path.join(dir, name)).size : -1
  );
  writeFileSync(harPath, JSON.stringify(har), { mode: 0o600 });
  return { harPath, dropped };
}

async function routeRecording(context, profile, { record, replay }) {
  const name = record || replay;
  if (!name) return;
  let file = harFile(profile, name);
  if (replay && !existsSync(file)) throw new Error(`No recording "${name}" for this profile`);
  if (replay) {
    const copy = replayCopy(file);
    file = copy.harPath;
    if (copy.dropped) log(`replay: ${copy.dropped} empty image answers go to the network`);
  }
  await context.routeFromHAR(file, {
    url: INTERNET_ONLY,
    update: Boolean(record),
    updateContent: "attach",
    updateMode: "minimal",
    // Anything the recording does not have goes to the network.
    notFound: "fallback"
  });
  log(record ? `recording the network as "${name}"` : `replaying the network from "${name}"`);
  return record ? file : null;
}

// The app's own storage, as a TV that has used it would have it. Only the
// key count is ever printed.
async function seedStorage(page, origin, file, headless) {
  const saved = JSON.parse(readFileSync(file, "utf8"));
  const entries = Object.entries(saved.localStorage || saved);
  const blank = `${origin}/__harness/blank`;
  // A window opens on the blank page itself; wait for that navigation
  // before writing, or it would discard the context. Headless, no window
  // opens it.
  if (headless) await page.goto(blank);
  /* c8 ignore start -- needs a window, which the test machines do not have */
  else await page.waitForURL(blank).catch(() => page.goto(blank));
  /* c8 ignore stop */
  await page.waitForLoadState("load");
  await page.evaluate((list) => {
    localStorage.clear();
    list.forEach(([key, value]) => localStorage.setItem(key, value));
  }, entries);
  log(`storage seeded from the profile (${entries.length} entries)`);
}

// A profile may name its own browser build ("browser": "~/.cache/.../chrome"),
// the TV's Chromium version, instead of the one Playwright bundles.
function browserPath(profile) {
  if (!profile.browser) return null;
  const file = profile.browser.replace(/^~(?=\/)/, os.homedir());
  if (!existsSync(file)) throw new Error(`The profile's browser is missing: ${file}`);
  return file;
}

export async function run(options) {
  const profile = loadProfile(options.profile);
  const app = openApp(options.app);
  await refuseSecond(app);
  const performance = options.fullSpeed ? null : profile.performance;
  const home = ownerHome(profile);
  ensureAppDataDir(home, app.packageId);
  const services = createServices({
    app,
    profile,
    log,
    fullSpeed: options.fullSpeed,
    ownerHome: home,
    serviceReplyMs: options.serviceReplyMs
  });
  const server = createServer({
    app,
    screen: profile.viewport,
    onControl(action, body) {
      if (action === "service-start") {
        const started = services.request(body.id, body.data);
        return started ? { started: true, request: started.request } : { started: false };
      }
      if (action === "service-reply") return services.reply(body.request);
      if (action === "services") return { running: services.list() };
      if (action === "file-read") return { text: readPrivateText(home, app.packageId, body.path) };
      if (action === "app-exit") log("app exited");
      if (action === "app-hide") log("app hidden");
      if (action === "app-launch") log(`${body.id} in front`);
      return {};
    }
  });
  await new Promise((resolve) => server.listen(options.port, "127.0.0.1", resolve));
  // Port 0 leaves the choice to the system.
  const origin = `http://127.0.0.1:${server.address().port}`;

  // One browser profile per TV profile, kept between runs like the TV keeps
  // the app's data.
  const userDataDir = path.join(
    profile.dir,
    options.instance === "default" ? "browser" : `browser-${options.instance}`
  );
  const fresh = !existsSync(userDataDir);
  mkdirSync(userDataDir, { recursive: true, mode: 0o700 });
  // Chromium writes the DevTools port it listens on here, the one it
  // picked when asked for port 0; a stale copy is removed first.
  const portFile = path.join(userDataDir, "DevToolsActivePort");
  rmSync(portFile, { force: true });
  const context = await chromium.launchPersistentContext(userDataDir, {
    headless: options.headless,
    // The harness stops the browser itself (stop below), after saving.
    handleSIGINT: false,
    handleSIGTERM: false,
    handleSIGHUP: false,
    executablePath:
      browserExecutable(
        performance,
        browserPath(profile) || chromium.executablePath(),
        path.dirname(userDataDir)
      ) ||
      browserPath(profile) ||
      undefined,
    // Headless: the TV screen itself. In a window: the window's own size.
    viewport: options.headless ? profile.viewport : null,
    userAgent: profile.userAgent,
    locale: profile.language,
    args: [
      `--window-size=${Math.round(profile.viewport.width * options.scale)},${Math.round(
        profile.viewport.height * options.scale
      )}`,
      `--remote-debugging-port=${options.cdpPort}`,
      "--autoplay-policy=no-user-gesture-required",
      // A TV web app is not held to CORS for the origins its <access> rules
      // allow; holdToAccess refuses the rest.
      "--disable-web-security",
      ...chromiumArgs(performance),
      `--app=${origin}/__harness/blank`
    ]
  });
  // A fixed port is the port; Chromium may not write the file at all, for example
  // under a wrapper that starts it in another scope. Only port 0 needs the file.
  const cdpPort = options.cdpPort || (await devToolsPort(portFile));
  await context.addInitScript({ content: tvScript(profile, app, `${origin}/__harness`) });
  const recording = await routeRecording(context, profile, options);
  await keepHostsReadOnly(
    context,
    profile.readOnlyHosts,
    profile.readOnlyReadPaths,
    options.writes
  );
  // Last registered, first to see each request.
  await holdToAccess(context, app.access, origin);
  // A persistent context opens with its page.
  const [page] = context.pages();
  page.on("console", (message) => {
    const failed = message.type() === "error";
    if (failed || options.verbose) log(`[page${failed ? " error" : ""}] ${message.text()}`);
  });
  page.on("pageerror", (error) => log(`[page error] ${error.message}`));

  const storage = profile.storage[options.storageApp];
  if (storage && (fresh || options.resetStorage))
    await seedStorage(page, origin, storage, options.headless);
  // In a window the app runs in a TV-sized frame that the screen page
  // scales into the window (server.mjs); headless, it is the page itself.
  await applyToPage(
    context,
    page,
    performance,
    (url) => url.startsWith(origin) && !url.includes("/__harness/")
  );
  await page.goto(options.headless ? `${origin}/${app.start}` : `${origin}/__harness/screen`);
  if (!options.headless) await keepTvShape(context, page, profile.viewport);
  log(`speed: ${describe(performance)}`);

  const session = sessionFile(options.instance);
  // Before anybody can know that the harness runs: a stop that comes first would leave the session file.
  // Once: closing the context fires "close" again, and exiting from that
  // second call would cut short what the first is still saving (a recording).
  let stopping = null;
  // Started by the MCP server, over a channel that closes when the server ends in any way.
  const owned = Boolean(process.send);
  const stop = () => {
    stopping ||= (async () => {
      services.stopAll();
      server.close();
      // Commands then say no harness runs, instead of reaching for its ports.
      rmSync(session, { force: true });
      await context.close().catch(() => {});
      // The MCP server's browser data has no second use: its name and its address are new each time.
      if (owned) rmSync(userDataDir, { recursive: true, force: true });
      // Account data: readable by its owner only.
      if (recording && existsSync(recording)) chmodSync(recording, 0o600);
      process.exit(0);
    })();
    return stopping;
  };
  context.on("close", stop);
  process.on("SIGINT", stop);
  process.on("SIGTERM", stop);
  if (owned) process.on("disconnect", stop);
  /* c8 ignore next -- the server ended while the app was starting */
  if (owned && !process.connected) stop();
  process.on("exit", () => services.stopAll());

  mkdirSync(path.dirname(session), { recursive: true });
  writeFileSync(
    session,
    JSON.stringify({
      cdp: `http://127.0.0.1:${cdpPort}`,
      origin,
      packageId: app.packageId,
      profile: profile.id,
      pid: process.pid
    })
  );
  log(`${app.appId} ${app.version} on ${profile.name} at ${origin}`);

  return { context, page, stop };
}
