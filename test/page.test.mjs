import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { chromium } from "playwright-core";
import { loadProfile } from "../src/profiles.mjs";

const script = readFileSync(new URL("../src/page/tv.js", import.meta.url), "utf8");

async function page() {
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext();
  await context.addInitScript({
    content: `window.__TV_HARNESS__ = ${JSON.stringify({
      profile: loadProfile("tizen-9"),
      app: { appId: "Example001.App", packageId: "Example001", version: "1.0.0", services: [] },
      control: "http://127.0.0.1:9/__harness"
    })};\n${script}`
  });
  const tab = await context.newPage();
  // A real navigation: setContent's document.open() would drop the
  // listeners the shim installed on window.
  await tab.route("http://tv.test/", (route) =>
    route.fulfill({
      contentType: "text/html",
      body: `<input id="field"><script>window.codes = []; document.addEventListener("keydown", (e) => codes.push(e.keyCode));</script>`
    })
  );
  await tab.goto("http://tv.test/");
  return { browser, tab };
}

test("laptop keys arrive as the remote's key codes", async () => {
  const { browser, tab } = await page();
  try {
    for (const key of ["ArrowDown", "Enter", "Escape", "Backspace", " ", "r"]) {
      await tab.keyboard.press(key);
    }
    assert.deepEqual(await tab.evaluate(() => window.codes), [40, 13, 10009, 10009, 10252, 403]);
  } finally {
    await browser.close();
  }
});

test("typing in a field keeps Backspace as Backspace", async () => {
  const { browser, tab } = await page();
  try {
    await tab.focus("#field");
    await tab.keyboard.type("ab");
    await tab.keyboard.press("Backspace");
    assert.equal(await tab.inputValue("#field"), "a");
  } finally {
    await browser.close();
  }
});

test("the page sees a Samsung TV", async () => {
  const { browser, tab } = await page();
  try {
    const seen = await tab.evaluate(() => ({
      app: tizen.application.getCurrentApplication().appInfo.id,
      back: tizen.tvinputdevice.getKey("Back").code,
      model: webapis.productinfo.getModel(),
      avplay: typeof webapis.avplay.prepareAsync,
      state: webapis.avplay.getState(),
      cores: navigator.hardwareConcurrency,
      memory: navigator.deviceMemory
    }));
    assert.deepEqual(seen, {
      app: "Example001.App",
      back: 10009,
      model: "QN55QN90C",
      avplay: "function",
      state: "NONE",
      cores: 4,
      memory: 2
    });
  } finally {
    await browser.close();
  }
});

test("the page reads its private folder through tizen.filesystem, read-only", async () => {
  const { browser, tab } = await page();
  try {
    const seen = await tab.evaluate(
      () =>
        new Promise((resolve) => {
          let openFile = "";
          try {
            tizen.filesystem.openFile("wgt-private/none", "r");
          } catch (error) {
            openFile = error.name;
          }
          let write = "";
          try {
            tizen.filesystem.openFile("wgt-private/none", "w");
          } catch (error) {
            write = error.name;
          }
          tizen.filesystem.resolve(
            "wgt-private/none",
            () => resolve({ openFile, write, resolve: "found" }),
            (error) => resolve({ openFile, write, resolve: error.name }),
            "r"
          );
        })
    );
    // No harness answers in this test, so nothing is found.
    assert.deepEqual(seen, {
      openFile: "NotFoundError",
      write: "NotSupportedError",
      resolve: "NotFoundError"
    });
  } finally {
    await browser.close();
  }
});
