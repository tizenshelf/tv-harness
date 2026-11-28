import { readFileSync, writeFileSync } from "node:fs";
import { chromium } from "playwright-core";
import { sessionFile } from "./run.mjs";

// Drives a running harness from another process (CLI, agents): the app is
// the screen page's frame in a window, or the page itself when headless.
async function withApp(callback, instance = "default") {
  const session = JSON.parse(readFileSync(sessionFile(instance), "utf8"));
  const browser = await chromium.connectOverCDP(session.cdp);
  try {
    const page = browser
      .contexts()
      .flatMap((context) => context.pages())
      .find((candidate) => candidate.url().startsWith(session.origin));
    if (!page) throw new Error("No app page in the running harness");
    const frame =
      page.frames().find((candidate) => candidate !== page.mainFrame()) || page.mainFrame();
    return await callback({ page, frame });
  } finally {
    await browser.close();
  }
}

export function shot(file, instance) {
  return withApp(async ({ page, frame }) => {
    if (frame === page.mainFrame()) {
      writeFileSync(file, await page.screenshot({ scale: "css" }));
      return file;
    }
    // The frame at its real size in the top left corner, captured beyond the
    // window's edges, whatever the window's size.
    const { width, height } = await frame.evaluate(() => ({
      width: globalThis.innerWidth,
      height: globalThis.innerHeight
    }));
    await page.evaluate(() => globalThis.__tvScreen.unscaled(true));
    try {
      const session = await page.context().newCDPSession(page);
      const { data } = await session.send("Page.captureScreenshot", {
        format: "png",
        captureBeyondViewport: true,
        clip: { x: 0, y: 0, width, height, scale: 1 }
      });
      writeFileSync(file, Buffer.from(data, "base64"));
    } finally {
      await page.evaluate(() => globalThis.__tvScreen.unscaled(false));
    }
    return file;
  }, instance);
}

export function key(name, times = 1, instance) {
  return withApp(async ({ frame }) => {
    for (let index = 0; index < times; index += 1) {
      await frame.evaluate((keyName) => globalThis.__tvKey(keyName), name);
      await frame.waitForTimeout(120);
    }
  }, instance);
}

export function evaluate(expression, instance) {
  return withApp(({ frame }) => frame.evaluate(expression), instance);
}
