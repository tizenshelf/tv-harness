import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";
import { openApp } from "./package.mjs";
import { loadProfile } from "./profiles.mjs";
import { createServer } from "./server.mjs";
import { createServices } from "./services.mjs";

const pageScript = path.join(path.dirname(fileURLToPath(import.meta.url)), "page", "tv.js");
export const SESSION_FILE = path.join(os.homedir(), ".cache", "tv-harness", "session.json");
const CDP_PORT = 9333;

function log(line) {
  console.log(`${new Date().toISOString().slice(11, 19)} ${line}`);
}

// Keeps the page a TV screen (profile.viewport in CSS pixels) shown whole,
// centered, at the largest scale that fits the window, with black bars like
// a TV's, however the window is resized.
async function fitTvScreen(context, page, viewport) {
  const session = await context.newCDPSession(page);
  const { windowId } = await session.send("Browser.getWindowForTarget");
  let lastBounds = "";
  const fit = async () => {
    const { bounds } = await session.send("Browser.getWindowBounds", { windowId });
    const key = `${bounds.width}x${bounds.height}:${bounds.windowState}`;
    if (key === lastBounds) return;
    lastBounds = key;
    // The window's real content size, read without the emulation on.
    await session.send("Emulation.clearDeviceMetricsOverride");
    const measured = await session.send("Runtime.evaluate", {
      expression: "[window.innerWidth, window.innerHeight]",
      returnByValue: true
    });
    const [width, height] = measured.result.value;
    const scale = Math.min(width / viewport.width, height / viewport.height);
    await session.send("Emulation.setDeviceMetricsOverride", {
      width: viewport.width,
      height: viewport.height,
      deviceScaleFactor: 1,
      mobile: false,
      scale,
      positionX: Math.max(0, Math.floor((width - viewport.width * scale) / 2)),
      positionY: Math.max(0, Math.floor((height - viewport.height * scale) / 2)),
      screenWidth: viewport.width,
      screenHeight: viewport.height
    });
  };
  await session.send("Emulation.setDefaultBackgroundColorOverride", {
    color: { r: 0, g: 0, b: 0, a: 1 }
  });
  await fit();
  const timer = setInterval(() => fit().catch(() => {}), 400);
  page.on("close", () => clearInterval(timer));
}

// The app's own storage, as a TV that has used it would have it. Only the
// key count is ever printed.
async function seedStorage(page, origin, file) {
  const saved = JSON.parse(readFileSync(file, "utf8"));
  const entries = Object.entries(saved.localStorage || saved);
  // The window opens on the blank page itself; wait for that navigation
  // before writing, or it would discard the context.
  await page
    .waitForURL(`${origin}/__harness/blank`)
    .catch(() => page.goto(`${origin}/__harness/blank`));
  await page.waitForLoadState("load");
  await page.evaluate((list) => {
    localStorage.clear();
    list.forEach(([key, value]) => localStorage.setItem(key, value));
  }, entries);
  log(`storage seeded from the profile (${entries.length} entries)`);
}

export async function run(options) {
  const profile = loadProfile(options.profile);
  const app = openApp(options.app);
  const services = createServices({ app, profile, log });
  const server = createServer({
    app,
    onControl(action, body) {
      if (action === "service-start") return { started: services.start(body.id) };
      if (action === "app-exit") log("app exited");
      if (action === "app-hide") log("app hidden");
      return {};
    }
  });
  await new Promise((resolve) => server.listen(options.port, "127.0.0.1", resolve));
  const origin = `http://127.0.0.1:${options.port}`;

  // One browser profile per TV profile, kept between runs like the TV keeps
  // the app's data.
  const userDataDir = path.join(
    profile.dir || path.join(os.homedir(), ".cache", "tv-harness", "profiles", profile.id),
    "browser"
  );
  const fresh = !existsSync(userDataDir);
  mkdirSync(userDataDir, { recursive: true, mode: 0o700 });
  const context = await chromium.launchPersistentContext(userDataDir, {
    headless: options.headless,
    // Headless: the TV screen itself. In a window: the window's own size,
    // with the TV screen scaled into it (fitTvScreen).
    viewport: options.headless ? profile.viewport : null,
    userAgent: profile.userAgent,
    locale: profile.language,
    args: [
      `--window-size=${Math.round(profile.viewport.width * options.scale)},${Math.round(
        profile.viewport.height * options.scale
      )}`,
      `--remote-debugging-port=${CDP_PORT}`,
      "--autoplay-policy=no-user-gesture-required",
      // A TV web app with <access origin="*"> is not held to CORS.
      "--disable-web-security",
      `--app=${origin}/__harness/blank`
    ]
  });
  await context.addInitScript({
    content: `window.__TV_HARNESS__ = ${JSON.stringify({
      profile,
      app: {
        appId: app.appId,
        packageId: app.packageId,
        version: app.version,
        services: app.services.map((service) => service.id)
      },
      control: `${origin}/__harness`
    })};\n${readFileSync(pageScript, "utf8")}`
  });
  const page = context.pages()[0] || (await context.newPage());
  page.on("console", (message) => {
    if (message.type() === "error" || options.verbose) log(`[page] ${message.text()}`);
  });
  page.on("pageerror", (error) => log(`[page] ${error.message}`));

  const storage = profile.storage[options.storageApp];
  if (storage && (fresh || options.resetStorage)) await seedStorage(page, origin, storage);
  if (!options.headless) await fitTvScreen(context, page, profile.viewport);
  await page.goto(`${origin}/${app.start}`);

  mkdirSync(path.dirname(SESSION_FILE), { recursive: true });
  writeFileSync(
    SESSION_FILE,
    JSON.stringify({
      cdp: `http://127.0.0.1:${CDP_PORT}`,
      origin,
      profile: profile.id,
      pid: process.pid
    })
  );
  log(`${app.appId} ${app.version} on ${profile.name} at ${origin}`);

  const stop = async () => {
    services.stopAll();
    server.close();
    await context.close().catch(() => {});
    process.exit(0);
  };
  context.on("close", stop);
  process.on("SIGINT", stop);
  process.on("SIGTERM", stop);
  return { context, page, stop };
}
