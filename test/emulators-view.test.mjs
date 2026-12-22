// The page of "tvs view" (emulators/view.html) on a phone whose network goes: nobody answers and nobody closes.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import http from "node:http";
import test from "node:test";
import { launch } from "./browser.mjs";

const html = readFileSync(new URL("../emulators/view.html", import.meta.url));

test("a phone says that the computer does not answer, comes back by itself, and sends no old key", async (t) => {
  let silent = false;
  let feeds = 0;
  const pressed = [];
  const tv = { version: "9", year: 2025, state: "on", display: 77, age: 9, downloaded: true };
  const server = http.createServer((request, answer) => {
    if (silent) return;
    if (request.url === "/") return answer.setHeader("Content-Type", "text/html").end(html);
    if (request.url === "/events") {
      const tell = (tvs) =>
        silent || answer.write(`data: ${JSON.stringify({ tvs, far: true })}\n\n`);
      answer.setHeader("Content-Type", "text/event-stream");
      setInterval(tell, 1000, []).unref();
      return tell([tv]);
    }
    if (request.url.startsWith("/feed")) {
      feeds += 1;
      return answer.write(Buffer.alloc(8));
    }
    if (request.method === "POST") pressed.push(request.url);
    answer.end();
  });
  await new Promise((done) => server.listen(0, "127.0.0.1", done));
  const { browser, close } = await launch();
  t.after(async () => {
    await close();
    server.closeAllConnections();
    server.close();
  });
  const page = await browser.newPage();
  await page.goto(`http://127.0.0.1:${server.address().port}/`);
  await page.waitForFunction("tiles['9']");
  assert.equal(feeds, 1);

  silent = true;
  await page.evaluate("press('OK'); release(); press('Up'); release()");
  await page.locator("#door").waitFor({ state: "visible", timeout: 10_000 });
  assert.match(await page.locator("#door").innerText(), /does not answer/);
  await page.waitForTimeout(3000);

  silent = false;
  await page.locator("#door").waitFor({ state: "hidden", timeout: 10_000 });
  await page.evaluate("press('Home'); release(); line");
  assert.ok(!pressed.includes("/press/9/Up"), "a key from before arrives late");
  assert.ok(pressed.includes("/press/9/Home"));
  await page.waitForTimeout(3000);
  assert.ok(feeds > 1, "the pictures are not asked for again");
});
