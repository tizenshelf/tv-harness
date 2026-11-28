import { readFileSync, writeFileSync } from "node:fs";
import { chromium } from "playwright-core";
import { SESSION_FILE } from "./run.mjs";

// Drives a running harness from another process (CLI, agents): the app is
// the screen page's frame in a window, or the page itself when headless.
async function withApp(callback) {
  const session = JSON.parse(readFileSync(SESSION_FILE, "utf8"));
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

export function shot(file) {
  return withApp(async ({ page, frame }) => {
    if (frame === page.mainFrame()) {
      writeFileSync(file, await page.screenshot({ scale: "css" }));
      return file;
    }
    await page.evaluate(() => globalThis.__tvScreen.unscaled(true));
    try {
      writeFileSync(file, await page.locator("#tv").screenshot({ scale: "css" }));
    } finally {
      await page.evaluate(() => globalThis.__tvScreen.unscaled(false));
    }
    return file;
  });
}

export function key(name, times = 1) {
  return withApp(async ({ frame }) => {
    for (let index = 0; index < times; index += 1) {
      await frame.evaluate((keyName) => globalThis.__tvKey(keyName), name);
      await frame.waitForTimeout(120);
    }
  });
}

export function evaluate(expression) {
  return withApp(({ frame }) => frame.evaluate(expression));
}
