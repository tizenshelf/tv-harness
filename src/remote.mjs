import { readFileSync, writeFileSync } from "node:fs";
import { chromium } from "playwright-core";
import { SESSION_FILE } from "./run.mjs";

// Drives a running harness from another process (CLI, agents).
async function withPage(callback) {
  const session = JSON.parse(readFileSync(SESSION_FILE, "utf8"));
  const browser = await chromium.connectOverCDP(session.cdp);
  try {
    const page = browser
      .contexts()
      .flatMap((context) => context.pages())
      .find((candidate) => candidate.url().startsWith(session.origin));
    if (!page) throw new Error("No app page in the running harness");
    return await callback(page);
  } finally {
    await browser.close();
  }
}

export function shot(file) {
  return withPage(async (page) => {
    writeFileSync(file, await page.screenshot({ scale: "css" }));
    return file;
  });
}

export function key(name, times = 1) {
  return withPage(async (page) => {
    for (let index = 0; index < times; index += 1) {
      await page.evaluate((keyName) => globalThis.__tvKey(keyName), name);
      await page.waitForTimeout(120);
    }
  });
}

export function evaluate(expression) {
  return withPage((page) => page.evaluate(expression));
}
