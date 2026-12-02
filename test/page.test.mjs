import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import test from "node:test";
import { openApp } from "../src/package.mjs";
import { loadProfile } from "../src/profiles.mjs";
import { tvScript } from "../src/run.mjs";
import { createServer } from "../src/server.mjs";
import { launch } from "./browser.mjs";

// The fixture app served the way run serves it, with the control routes
// answered by the test.
const app = openApp(fileURLToPath(new URL("fixtures/app", import.meta.url)));
const calls = [];
const files = {};
const server = createServer({
  app,
  screen: { width: 1920, height: 1080 },
  onControl(action, body) {
    calls.push({ action, body });
    if (action === "file-read") return { text: files[body.path] };
    return {};
  }
});
await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const origin = `http://127.0.0.1:${server.address().port}`;
const browser = await launch();
test.after(async () => {
  await browser.close();
  server.close();
});

async function tv(profileId = "tizen-9", options = {}) {
  const tab = await browser.newPage(options);
  await tab.addInitScript({
    content: tvScript(loadProfile(profileId), app, `${origin}/__harness`)
  });
  await tab.goto(`${origin}/index.html`);
  return tab;
}

test("laptop keys arrive as the remote's key codes", async () => {
  const tab = await tv();
  for (const key of ["ArrowDown", "Enter", "Escape", "Backspace", " ", "r"]) {
    await tab.keyboard.press(key);
  }
  assert.deepEqual(await tab.evaluate(() => window.codes), [40, 13, 10009, 10009, 10252, 403]);
});

test("typing in a field keeps Backspace as Backspace", async () => {
  const tab = await tv();
  await tab.focus("#field");
  await tab.keyboard.type("ab");
  await tab.keyboard.press("Backspace");
  assert.equal(await tab.inputValue("#field"), "a");
});

test("the page sees a Samsung TV", async () => {
  const tab = await tv();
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
});

test("the page reads its private folder through tizen.filesystem, read-only", async () => {
  const tab = await tv();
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
  assert.deepEqual(seen, {
    openFile: "NotFoundError",
    write: "NotSupportedError",
    resolve: "NotFoundError"
  });
});
