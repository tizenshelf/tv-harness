#!/usr/bin/env node
/* global document */
// rtl: Samsung Remote Test Lab (real TVs in Korea) from the command line.
// One browser with a profile of its own runs in the background; each command
// connects to it over the DevTools protocol, does one step and disconnects.
// See docs/remote-test-lab.md.
import { execFileSync, spawn } from "node:child_process";
import {
  copyFileSync,
  existsSync,
  mkdirSync,
  readdirSync,
  readFileSync,
  realpathSync,
  rmSync,
  statSync,
  writeFileSync
} from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";
import { parseArgs } from "node:util";
import { parseKeys } from "../src/perf.mjs";

const SITE = "https://developer.samsung.com/remotetestlab/";
const API = SITE + "rtl/api/v1/";
const HOME = path.join(os.homedir(), ".local", "share", "tv-harness");
const PROFILE = path.join(HOME, "rtl-profile");
const SDB_DIR = path.join(HOME, "rtl-sdb");
const SAMSUNG_TOOLS = path.join(os.homedir(), ".sdbproxy");
const SDB = path.join(SAMSUNG_TOOLS, "sdb");
const BRIDGE = path.join(SDB_DIR, "bridge.json");
const CLI = fileURLToPath(import.meta.url);
const say = (text) => console.log(text);

export class Problem extends Error {
  // again: the one command that repeats the failed step.
  constructor(message, again) {
    super(again ? `${message}\n  Again: ${again}` : message);
  }
}

// ---- what the site answers -------------------------------------------------

// The TVs in the public device list: a TV is a device with the "ctd" client.
export function televisions(devices) {
  return devices.filter((device) => device.clientType === "ctd");
}

// One line per model: year, Tizen version, free now, all, soonest wait in seconds.
export function models(devices) {
  const rows = new Map();
  for (const tv of televisions(devices)) {
    const row = rows.get(tv.productName) || {
      model: tv.productName.replace(/\(\d{4}\)$/, ""),
      year: (tv.productName.match(/\((\d{4})\)$/) || [])[1] || "",
      tizen: String(tv.osVersionName || "").replace(/^Tizen\s*/, ""),
      free: 0,
      all: 0,
      wait: Infinity
    };
    row.all += 1;
    if (!tv.waiting) row.free += 1;
    else row.wait = Math.min(row.wait, tv.waiting);
    rows.set(tv.productName, row);
  }
  return [...rows.values()].sort((a, b) => b.year - a.year || a.model.localeCompare(b.model));
}

// The first free TV whose model, device name or Tizen version is what was asked:
// "QN80F", "QN55QN80F(2025)" or "9.0".
export function pick(devices, wanted) {
  const want = String(wanted).toLowerCase();
  const matches = televisions(devices).filter(
    (tv) =>
      tv.productName.toLowerCase().includes(want) ||
      tv.deviceName.toLowerCase().includes(want) ||
      String(tv.osVersionName).toLowerCase() === `tizen ${want}`
  );
  if (!matches.length) throw new Problem(`no TV matches "${wanted}"`, "rtl list");
  const free = matches.find((tv) => !tv.waiting);
  if (free) return free;
  const soonest = Math.min(...matches.map((tv) => tv.waiting));
  throw new Problem(
    `every "${wanted}" TV is in use; the first is free in ${Math.ceil(soonest / 60)} min`
  );
}

// Booked time in the site's unit: slots of 15 minutes, one credit each, 30 minutes or more.
export function slots(minutes) {
  const value = Number(minutes);
  if (!Number.isInteger(value) || value < 30 || value > 600 || value % 15)
    throw new Problem("--minutes: 30 to 600, in steps of 15");
  return value / 15;
}

// A start answers "redirect:<viewer address>" on the site's own host.
export function viewerAddress(answer) {
  const address = String(answer).replace(/^redirect:/, "");
  if (!address.startsWith(SITE))
    throw new Problem(`the site answered: ${String(answer).slice(0, 200)}`);
  return address;
}

// The viewer's SDB button gives sdbproxy://connect?sid=...&url=wss://...
// It goes to Samsung's program as one argument, never through a shell.
export function sdbProxyAddress(text) {
  const value = String(text);
  if (value.length > 2000 || !/^sdbproxy:\/\/connect\?[\w%=&.:/?+~-]+$/.test(value))
    throw new Problem(`not an SDB address from the viewer: ${value.slice(0, 100)}`);
  return value;
}

// Samsung's sdbproxy ends with "sdb connect localhost:<port>".
export function proxyPort(output) {
  const found = String(output).match(/connect (?:localhost|127\.0\.0\.1):(\d+)/);
  if (!found) throw new Problem(`sdbproxy gave no port:\n${String(output).slice(-500)}`, "rtl sdb");
  return Number(found[1]);
}

// ---- the browser --------------------------------------------------------------

// The newest Chromium that Playwright installed: a profile cannot go back to an older one.
export function newestChromium(executable = chromium.executablePath()) {
  const revision = executable.match(/^(.*[/\\])chromium-(\d+)([/\\].*)$/);
  if (!revision) return executable;
  const [, folder, , rest] = revision;
  const newest = readdirSync(folder)
    .map((name) => Number((name.match(/^chromium-(\d+)$/) || [])[1]))
    .filter((number) => number && existsSync(`${folder}chromium-${number}${rest}`))
    .sort((a, b) => b - a)[0];
  return newest ? `${folder}chromium-${newest}${rest}` : executable;
}

function cdpPort() {
  try {
    return Number(readFileSync(path.join(PROFILE, "DevToolsActivePort"), "utf8").split("\n")[0]);
  } catch {
    return 0;
  }
}

async function connect() {
  const port = cdpPort();
  return port ? chromium.connectOverCDP(`http://127.0.0.1:${port}`).catch(() => null) : null;
}

// Two settings, written only while no browser uses the profile. Third-party cookies: the TV's
// view is a frame from another site. "Continue where you left off": it keeps the session cookies
// of the sign-in when the browser stops, so one sign-in serves later runs without a window.
function setPreferences() {
  const file = path.join(PROFILE, "Default", "Preferences");
  mkdirSync(path.dirname(file), { recursive: true });
  const preferences = existsSync(file) ? JSON.parse(readFileSync(file, "utf8")) : {};
  preferences.profile = {
    ...preferences.profile,
    cookie_controls_mode: 0,
    block_third_party_cookies: false
  };
  preferences.session = { ...preferences.session, restore_on_startup: 1 };
  writeFileSync(file, JSON.stringify(preferences));
}

async function launch(headless) {
  setPreferences();
  rmSync(path.join(PROFILE, "DevToolsActivePort"), { force: true });
  const args = [
    `--user-data-dir=${PROFILE}`,
    "--remote-debugging-port=0",
    "--no-first-run",
    "--no-default-browser-check",
    // The view draws the TV's picture with WebGL, which a browser without a window has only in
    // software.
    ...(headless
      ? ["--headless=new", "--window-size=1920,1080", "--enable-unsafe-swiftshader"]
      : []),
    SITE + "devices"
  ];
  spawn(newestChromium(), args, { detached: true, stdio: "ignore" }).unref();
  for (let tries = 0; tries < 100; tries += 1) {
    await new Promise((resolve) => setTimeout(resolve, 200));
    const browser = await connect();
    if (browser) return browser;
  }
  throw new Problem("the browser did not start", "rtl login");
}

async function stopBrowser() {
  const browser = await connect();
  if (!browser) return;
  const session = await browser.newBrowserCDPSession();
  await session.send("Browser.close").catch(() => {});
  const port = cdpPort();
  for (let tries = 0; tries < 50; tries += 1) {
    const answer = await fetch(`http://127.0.0.1:${port}/json/version`).catch(() => null);
    if (!answer) break;
    await new Promise((resolve) => setTimeout(resolve, 200));
  }
  rmSync(path.join(PROFILE, "DevToolsActivePort"), { force: true });
}

// The running browser, or a new one without a window. Signing in needs `rtl login` first.
async function withBrowser(callback) {
  if (!existsSync(PROFILE)) throw new Problem("nobody has signed in yet", "rtl login");
  let browser = await connect();
  if (!browser) {
    browser = await launch(true);
    // The restored session reopens old pages: a view's key works only once, and the others pile up.
    for (const page of browser.contexts()[0].pages()) await page.close();
  }
  try {
    return await callback(browser.contexts()[0]);
  } finally {
    await browser.close();
  }
}

async function sitePage(context) {
  const open = context.pages().find((page) => page.url().startsWith(SITE + "devices"));
  if (open) return open;
  const page = await context.newPage();
  await page.goto(SITE + "devices");
  return page;
}

// A call to the site's API as its own pages make it: the session cookie and its XSRF header.
async function call(page, method, endpoint, params = {}) {
  const query = new URLSearchParams({ ...params, _ts: Date.now() }).toString();
  const answer = await page.evaluate(
    async ({ url, method }) => {
      const token = document.cookie.match(/(?:^|; )RTL-XSRF-TOKEN=([^;]*)/);
      const response = await fetch(url, {
        method,
        credentials: "include",
        headers: {
          "content-type": "application/json",
          "Cache-Control": "no-cache",
          ...(token ? { "X-RTL-XSRF-TOKEN": decodeURIComponent(token[1]) } : {})
        }
      });
      return { status: response.status, text: await response.text() };
    },
    { url: `${API}${endpoint}?${query}`, method }
  );
  if (answer.status === 401) throw new Problem("the sign-in has ended", "rtl login");
  if (answer.status >= 400)
    throw new Problem(`${method} ${endpoint}: ${answer.status} ${answer.text.slice(0, 300)}`);
  try {
    return JSON.parse(answer.text);
  } catch {
    return answer.text;
  }
}

async function publicDevices() {
  const all = [];
  for (let page = 1; ; page += 1) {
    const response = await fetch(`${API}devices?pageNum=${page}&pageSize=200`);
    if (!response.ok) throw new Problem(`the device list answered ${response.status}`, "rtl list");
    const { content, totalElement } = await response.json();
    all.push(...content);
    if (!content.length || all.length >= totalElement) return all;
  }
}

function reservations(page) {
  return call(page, "GET", "devices/reservation");
}

function describe(booked) {
  const minutes = booked.durationHour * 60 + booked.durationMinute;
  return `${booked.deviceName} (${booked.osVersionName || booked.osName}), ${minutes} min left, reservation ${booked.reservationId}`;
}

async function viewer(page, timeout = 5_000) {
  const begun = Date.now();
  for (;;) {
    const frame = page.frames().find((candidate) => candidate.parentFrame() === page.mainFrame());
    if (frame) return frame;
    if (Date.now() - begun > timeout) throw new Problem("no TV view in the page", "rtl open");
    await page.waitForTimeout(500);
  }
}

async function viewerPage(context) {
  const page = context.pages().find((candidate) => /\/tvclient\/ctd\//.test(candidate.url()));
  if (!page) throw new Problem("no TV view is open", "rtl open");
  return { page, frame: await viewer(page) };
}

// Opens the TV's view from a start's answer and waits until the view's frame is there.
async function follow(context, answer) {
  await context.addInitScript(keepSockets);
  const page = await context.newPage();
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.goto(viewerAddress(answer));
  say("The TV restarts for the session (about 25 s)...");
  try {
    await page.waitForURL(/\/tvclient\/ctd\//, { timeout: 180_000 });
    const frame = await viewer(page, 60_000);
    // Each view starts with Samsung's notice on personal data; OK closes it.
    const notice = frame.getByRole("button", { name: "OK", exact: true });
    await notice.click({ timeout: 30_000 }).then(
      () => say("Closed the view's notice on personal data (OK)."),
      () => {}
    );
    say(`The TV's view is open: ${page.url()}`);
    say(`Frame: ${await frame.evaluate(() => globalThis.location.origin)}`);
  } catch (error) {
    const text = await page
      .locator("body")
      .innerText()
      .catch(() => "");
    throw new Problem(
      `the view did not open: ${text.trim().slice(0, 300) || error.message}`,
      "rtl open"
    );
  }
}

// ---- commands ------------------------------------------------------------------------

export async function login() {
  await stopBrowser();
  const browser = await launch(false);
  const page = await sitePage(browser.contexts()[0]);
  // The site's own sign-in: its server gives the Samsung account page's parameters.
  await page.evaluate(async (setup) => {
    const back = (where) => encodeURIComponent(`/remotetestlab/${where}`);
    const answer = await fetch(
      `${setup}?redirectOnSuccess=${back("devices")}&redirectOnFailure=${back("errors")}`
    );
    const { params, configs } = await answer.json();
    globalThis.samsung.account.signIn(params, configs);
  }, SITE + "rtl/auth/sa-setup");
  say("Sign in to your Samsung account in the window that opened. This waits until you have.");
  try {
    for (const begun = Date.now(); Date.now() - begun < 15 * 60_000;) {
      const ok = await page
        .context()
        .request.get(API + "users/me")
        .then((response) => response.ok())
        .catch(() => false);
      if (ok) {
        say("Signed in. Later commands run without a window.");
        await stopBrowser();
        return;
      }
      await page.waitForTimeout(3000);
    }
    throw new Problem("no sign-in after 15 minutes", "rtl login");
  } finally {
    await browser.close();
  }
}

export async function list() {
  say("Model             Year  Tizen  Free  Soonest");
  for (const row of models(await publicDevices())) {
    const soonest = row.free ? "now" : `${Math.ceil(row.wait / 60)} min`;
    const free = `${row.free}/${row.all}`;
    say(
      `${row.model.padEnd(17)} ${row.year.padEnd(5)} ${row.tizen.padEnd(6)} ${free.padEnd(5)} ${soonest}`
    );
  }
  if (!existsSync(PROFILE)) return say("Credits: sign in to see them (rtl login).");
  await withBrowser(async (context) => {
    const page = await sitePage(context);
    const me = await call(page, "GET", "users/me");
    say(`Credits: ${me.point} (15 minutes each)`);
    for (const booked of await reservations(page)) say(`Booked: ${describe(booked)}`);
  });
}

export async function book(wanted, minutes = 30) {
  const tsg = slots(minutes);
  const tv = pick(await publicDevices(), wanted);
  await withBrowser(async (context) => {
    const page = await sitePage(context);
    const held = await reservations(page);
    if (held.length)
      throw new Problem(
        `a TV is booked already: ${describe(held[0])}\n  Open it: rtl open    End it: rtl end`
      );
    say(`Booking ${tv.deviceName} (${tv.osVersionName}) for ${minutes} min: ${tsg} credits.`);
    const answer = await call(page, "POST", "devices/webclient/start", { did: tv.deviceId, tsg });
    await follow(context, answer);
  });
}

export async function open() {
  await withBrowser(async (context) => {
    const page = await sitePage(context);
    const [booked] = await reservations(page);
    if (!booked) throw new Problem("no TV is booked", "rtl book <model>");
    say(`Opening ${describe(booked)}.`);
    const answer = await call(page, "POST", "devices/webclient/restart", {
      reservationId: booked.reservationId
    });
    await follow(context, answer);
  });
}

// The view's remote sends X key codes over its control socket: "RCTV", 0, the code (with the top
// bit while the key is down), 8 bytes of 0 and the bytes AD BC AB A9. Codes from the view's remote.
export const KEY_CODES = {
  ...Object.fromEntries([..."1234567890"].map((digit, at) => [digit, 10 + at])),
  Back: 9,
  Enter: 36,
  Home: 71,
  ArrowUp: 111,
  ArrowLeft: 113,
  ArrowRight: 114,
  ArrowDown: 116,
  ChannelList: 73,
  Mute: 74,
  VolumeDown: 75,
  VolumeUp: 76,
  ChannelDown: 95,
  ChannelUp: 96,
  More: 148,
  PlayPause: 528
};

export function keyMessage(code, down) {
  const message = new DataView(new ArrayBuffer(24));
  [..."RCTV"].forEach((letter, at) => message.setUint8(at, letter.charCodeAt(0)));
  message.setUint32(8, (down ? 0x80000000 : 0) | code, true);
  [0xad, 0xbc, 0xab, 0xa9].forEach((byte, at) => message.setUint8(20 + at, byte));
  return [...new Uint8Array(message.buffer)];
}

// Keeps the view's sockets where `rtl key` finds them. Runs in every page and frame before its scripts.
function keepSockets() {
  const Original = globalThis.WebSocket;
  globalThis.WebSocket = class extends Original {
    constructor(...args) {
      super(...args);
      (globalThis.rtlSockets ||= []).push(this);
    }
  };
}

export async function key(spec) {
  const keys = parseKeys(spec);
  for (const name of keys)
    if (!(name in KEY_CODES))
      throw new Problem(`no key "${name}"; keys: ${Object.keys(KEY_CODES).join(" ")}`);
  await withBrowser(async (context) => {
    const { page, frame } = await viewerPage(context);
    for (const name of keys) {
      const sent = await frame.evaluate(
        (messages) => {
          const socket = (globalThis.rtlSockets || []).find(
            (candidate) =>
              candidate.readyState === 1 && /\/ctd\/$/.test(new URL(candidate.url).pathname)
          );
          if (!socket) return false;
          for (const bytes of messages) socket.send(new Uint8Array(bytes));
          return true;
        },
        [keyMessage(KEY_CODES[name], true), keyMessage(KEY_CODES[name], false)]
      );
      if (!sent) throw new Problem("the view has no remote connection", "rtl open");
      say(`Pressed ${name}`);
      await page.waitForTimeout(500);
    }
  });
}

export async function shot(file = "rtl.png") {
  await withBrowser(async (context) => {
    const { page } = await viewerPage(context);
    await page.screenshot({ path: file });
    say(path.resolve(file));
  });
}

// sdb to the booked TV. Samsung's sdb server takes hold of every Tizen emulator on this computer
// (it connects to ports 26101, 26111, ...) and listens on all addresses. So it runs in a network
// namespace of its own, where it reaches the TV through a relay to sdbproxy, and nothing else.
export async function sdb() {
  const original = path.join(SAMSUNG_TOOLS, "sdbproxy");
  if (!existsSync(original))
    throw new Problem(
      `Samsung's RTL TV Tools are not in ${SAMSUNG_TOOLS}: see docs/remote-test-lab.md`
    );
  const address = await withBrowser(async (context) => {
    const { page, frame } = await viewerPage(context);
    // The view's SDB item asks "Are you ready for sdb?"; Confirm opens sdbproxy://connect?...
    // in a hidden frame. That address is taken here and given to sdbproxy below.
    let found = null;
    const seen = (request) => {
      if (request.url().startsWith("sdbproxy:")) found = request.url();
    };
    page.on("request", seen);
    const confirm = frame.getByRole("button", { name: "Confirm" });
    await frame.getByText("SDB", { exact: true }).first().click({ timeout: 10_000 });
    // The question comes once a session; later the address is the one the view builds.
    if (await confirm.isVisible({ timeout: 3_000 }).catch(() => false)) await confirm.click();
    for (let tries = 0; !found && tries < 25; tries += 1) await page.waitForTimeout(200);
    page.off("request", seen);
    found ||= await frame.evaluate(
      () =>
        `sdbproxy://connect?sid=${globalThis.clientInfo.SID}&url=wss://${globalThis.location.host}${globalThis.location.pathname}`
    );
    return sdbProxyAddress(found);
  });
  stopBridge();
  // sdbproxy runs the sdb in its own folder. In this copy's folder a stand-in runs it in the
  // namespace instead, so no sdb server starts outside it.
  mkdirSync(SDB_DIR, { recursive: true });
  const proxy = path.join(SDB_DIR, "sdbproxy");
  if (!existsSync(proxy) || statSync(proxy).size !== statSync(original).size)
    copyFileSync(original, proxy);
  const standIn = `#!/bin/sh\nexec ${JSON.stringify(process.execPath)} ${JSON.stringify(CLI)} _sdb "$@"\n`;
  writeFileSync(path.join(SDB_DIR, "sdb"), standIn, { mode: 0o755 });
  const output = execFileSync(proxy, ["create_sdb_proxy", address], {
    cwd: SDB_DIR,
    input: "\n",
    encoding: "utf8",
    timeout: 120_000
  });
  const devices = existsSync(BRIDGE) ? inNamespace([SDB, "devices"]) : "";
  if (!devices.split("\n").some((line) => /\tdevice/.test(line)))
    throw new Problem(`the TV is not in sdb devices:\n${output.trim().slice(-500)}`, "rtl sdb");
  say(devices.trim());
  say("Ready. For example: rtl ns sdb shell 0 getduid");
}

// The stand-in for sdbproxy's sdb. "connect localhost:<port>" first starts the namespace and its
// relay to that port; every command then runs in the namespace.
export async function standInSdb(args) {
  if (args[0] === "connect") {
    spawn(process.execPath, [CLI, "_bridge", String(proxyPort(args.join(" ")))], {
      detached: true,
      stdio: "ignore"
    }).unref();
    for (let tries = 0; !existsSync(BRIDGE) && tries < 100; tries += 1)
      await new Promise((resolve) => setTimeout(resolve, 100));
  }
  inNamespace([SDB, ...args.map((arg) => arg.replace(/^localhost:/, "127.0.0.1:"))], {
    stdio: "inherit"
  });
}

function inNamespace(command, options = {}) {
  const { inside } = JSON.parse(readFileSync(BRIDGE, "utf8"));
  const program = command[0] === "sdb" ? [SDB, ...command.slice(1)] : command;
  return execFileSync(
    "nsenter",
    [
      "-t",
      String(inside),
      "-U",
      "-n",
      "--preserve-credentials",
      "--wd=" + process.cwd(),
      ...program
    ],
    { encoding: "utf8", ...options }
  );
}

// Any command in the namespace, where sdb and its forwarded ports are:
// rtl ns sdb forward tcp:18001 tcp:8001; rtl ns curl http://127.0.0.1:18001/api/v2/
export function ns(command) {
  if (!existsSync(BRIDGE)) throw new Problem("sdb is not connected", "rtl sdb");
  inNamespace(command, { stdio: "inherit" });
}

function stopBridge() {
  if (!existsSync(BRIDGE)) return;
  const { outside } = JSON.parse(readFileSync(BRIDGE, "utf8"));
  try {
    inNamespace([SDB, "kill-server"], { stdio: "ignore" });
  } catch {
    // The server or the namespace has ended already.
  }
  try {
    process.kill(-outside);
  } catch {
    // It has ended already.
  }
  rmSync(BRIDGE, { force: true });
}

// The site's Return button works only while the TV's view is closed (workStatus 1); while the view
// is still open (2), the cancel answers 403. So each booking is ended once its view has gone, and
// the list is read again until the site has taken it off.
export const ONLINE_FREE = 1;
export async function endBookings({ list, cancel, wait, tries = 60 }) {
  const ended = [];
  for (let attempt = 0; ; attempt += 1) {
    const booked = await list();
    const open = booked.filter((each) => !ended.includes(each.reservationId));
    if (!booked.length) return ended;
    if (attempt === tries) throw new Problem(`still booked: ${describe(booked[0])}`, "rtl end");
    for (const each of open.filter((one) => one.workStatus === ONLINE_FREE)) {
      await cancel(each);
      ended.push(each.reservationId);
    }
    await wait(1000);
  }
}

export async function end() {
  stopBridge();
  const proxy = path.join(SDB_DIR, "sdbproxy");
  if (existsSync(proxy))
    execFileSync(proxy, ["kill_server", "-"], { cwd: SDB_DIR, stdio: "ignore", timeout: 20_000 });
  await withBrowser(async (context) => {
    for (const page of context.pages()) if (/\/tvclient\//.test(page.url())) await page.close();
    const page = await sitePage(context);
    await endBookings({
      list: () => reservations(page),
      cancel: async (booked) => {
        await call(page, "POST", "devices/cancel-reservation", { seq: booked.reservationId });
        say(`Ended ${describe(booked)}. Unused credits come back.`);
      },
      wait: (ms) => page.waitForTimeout(ms)
    });
    say("No TV is booked.");
  });
  await stopBrowser();
}

// ---- the relay between the namespace and sdbproxy ------------------------------------

// Every connection to `from` is joined to a new connection to `to`; both are net options.
export function relay(from, to) {
  const server = net.createServer((incoming) => {
    const outgoing = net.connect(to);
    incoming.pipe(outgoing).pipe(incoming);
    incoming.on("error", () => outgoing.destroy());
    outgoing.on("error", () => incoming.destroy());
  });
  return new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(from, () => resolve(server));
  });
}

// Outside: a unix socket that leads to sdbproxy's port. Inside the namespace: the same port
// leads to that socket, and sdb connects to it. Runs until `rtl end` or the next `rtl sdb`.
export async function bridge(port) {
  const socket = path.join(SDB_DIR, "bridge.sock");
  mkdirSync(SDB_DIR, { recursive: true });
  rmSync(socket, { force: true });
  await relay({ path: socket }, { host: "127.0.0.1", port });
  const inside = spawn("unshare", ["-rn", process.execPath, CLI, "_inside", String(port), socket], {
    stdio: "ignore"
  });
  inside.on("exit", () => process.exit(0));
  writeFileSync(BRIDGE, JSON.stringify({ outside: process.pid, inside: inside.pid, port }));
}

export async function insideNamespace(port, socket) {
  execFileSync("ip", ["link", "set", "lo", "up"]);
  await relay({ host: "127.0.0.1", port }, { path: socket });
}

// ---- the command line ------------------------------------------------------------------

const USAGE = `rtl <command>: real Samsung TVs in Samsung's Remote Test Lab

  login                     Opens a window: sign in to Samsung once. Other commands need no window.
  list                      TVs by model, year and Tizen version; free now; your credits.
  book <model> [--minutes 30]
                            Books a free TV ("QN80F", "9.0") and opens its view.
                            1 credit = 15 minutes, 30 minutes or more.
  open                      Opens the view of the TV that is booked again.
  key <keys>                Remote keys in the view: "ArrowDown*3,Enter".
  shot [file.png]           Screenshot of the view.
  sdb                       Connects sdb to the TV (Samsung's sdbproxy, in a network namespace).
  ns <command...>           A command where sdb runs: "rtl ns sdb shell 0 getduid".
  end                       Ends the session early. Unused credits come back.

docs/remote-test-lab.md has the rest.`;

async function main() {
  const [command, ...args] = process.argv.slice(2);
  try {
    if (command === "login") await login();
    else if (command === "list") await list();
    else if (command === "book") {
      const { values, positionals } = parseArgs({
        args,
        allowPositionals: true,
        options: { minutes: { type: "string", default: "30" } }
      });
      if (!positionals[0]) throw new Error("book needs a model: rtl list shows them");
      await book(positionals[0], values.minutes);
    } else if (command === "open") await open();
    else if (command === "key") await key(args.join(","));
    else if (command === "shot") await shot(args[0]);
    else if (command === "sdb") await sdb();
    else if (command === "ns") ns(args);
    else if (command === "end") await end();
    else if (command === "_sdb") await standInSdb(args);
    else if (command === "_bridge") await bridge(Number(args[0]));
    else if (command === "_inside") await insideNamespace(Number(args[0]), args[1]);
    else {
      console.log(USAGE);
      process.exit(command ? 2 : 0);
    }
  } catch (error) {
    console.error(error.message);
    process.exit(1);
  }
}

if (process.argv[1] && realpathSync(process.argv[1]) === CLI) await main();
