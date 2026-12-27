// The page of "tvs view" (emulators/view.html), against a server that says what the service says.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import http from "node:http";
import test from "node:test";
import { launch } from "./browser.mjs";

const html = readFileSync(new URL("../emulators/view.html", import.meta.url));
const on = (version, display) => ({
  version,
  display,
  year: 2025,
  state: "on",
  picture: true,
  age: 99,
  downloaded: true
});

// The page with these TVs. view.silent: the network went, so nobody answers and nobody closes
async function open(t, tvs, { far, ...options } = {}) {
  const view = { silent: false, feeds: 0, posts: [], tell: null };
  const server = http.createServer((request, answer) => {
    if (view.silent) return;
    if (request.url === "/") return answer.setHeader("Content-Type", "text/html").end(html);
    if (request.url === "/events") {
      view.tell = (changed) =>
        view.silent ||
        answer.write(`data: ${JSON.stringify({ tvs: changed, far, computer: "desk" })}\n\n`);
      answer.setHeader("Content-Type", "text/event-stream");
      setInterval(() => view.tell([]), 1000).unref();
      return view.tell(tvs);
    }
    if (request.url.startsWith("/feed")) {
      view.feeds += 1;
      return answer.write(Buffer.alloc(8));
    }
    if (request.method === "POST") view.posts.push(request.url);
    if (request.url.startsWith("/install/")) return; // a slow network: the app is still on its way
    answer.end();
  });
  await new Promise((done) => server.listen(0, "127.0.0.1", done));
  const { browser, close } = await launch();
  t.after(async () => {
    await close();
    server.closeAllConnections();
    server.close();
  });
  const page = await browser.newPage(options);
  await page.goto(`http://127.0.0.1:${server.address().port}/`);
  await page.waitForFunction("tiles['9']");
  return { page, view };
}

test("a phone says that the computer does not answer, comes back by itself, and sends no old key", async (t) => {
  const { page, view } = await open(t, [on("9", 77)], {
    far: true,
    viewport: { width: 412, height: 812 },
    hasTouch: true
  });
  await page.locator(".pic").tap();
  await page.waitForTimeout(500);
  const feeds = view.feeds;

  view.silent = true;
  await page.evaluate("press('OK'); release(); press('Up'); release()");
  await page.locator("#lost").waitFor({ state: "visible", timeout: 10_000 });
  assert.match(await page.locator("#lost").innerText(), /No answer from desk/);
  await page.waitForTimeout(3000);

  view.silent = false;
  await page.locator("#lost").waitFor({ state: "hidden", timeout: 10_000 });
  await page.evaluate("press('Home'); release(); line");
  assert.ok(!view.posts.includes("/press/9/Up"), "a key from before arrives late");
  assert.ok(view.posts.includes("/press/9/Home"));
  await page.waitForTimeout(3000);
  assert.ok(view.feeds > feeds, "the pictures are not asked for again");

  await page.goBack();
  assert.equal(await page.evaluate("mode"), "wall", "Back does not go to all TVs");
});

test("a TV that opens turns round from where it stands, and one that did not start offers one way out", async (t) => {
  const { page, view } = await open(t, [on("7", 78), on("9", 77)], {
    viewport: { width: 1280, height: 800 }
  });
  await page.keyboard.press("ArrowUp");
  assert.match(await page.locator("#hint").innerText(), /Choose a TV first/);
  const [before, after] = await page.evaluate(async () => {
    const width = () => globalThis.tiles9().getBoundingClientRect().width;
    globalThis.eval("tiles9 = () => tiles['9'].el; open('9')");
    await new Promise((done) => setTimeout(done, 100));
    const now = width();
    globalThis.eval("close()");
    return [now, width()];
  });
  assert.ok(Math.abs(before - after) < 2, `it jumps from ${before} to ${after}`);

  const reason = { code: "no-memory", free: 1126, needs: 2458, unused: "7", seconds: 2460 };
  view.tell([{ ...on("8", null), state: "failed", age: 0, picture: false, reason }]);
  await page.getByText("Nobody used Tizen 7 for 41 minutes").waitFor();
  await page.getByRole("button", { name: "Stop Tizen 7 and start" }).click();
  await page.evaluate("line");
  assert.ok(view.posts.includes("/instead/8/7"));
});

test("a reason that this page does not know is shown and stops nothing", async (t) => {
  const { page, view } = await open(t, [on("9", 77)]);
  const reason = { code: "from-tomorrow", free: 3 };
  view.tell([{ ...on("8", null), state: "failed", age: 0, picture: false, reason }]);
  await page.getByText("From-tomorrow.").waitFor();
  view.tell([{ ...on("7", 79) }]);
  await page.waitForFunction("tiles['7']");
});

test("keys go on while an app is sent, and an app that nobody takes ends", async (t) => {
  const { page, view } = await open(t, [on("9", 77)]);
  await page.locator(".pic").click();
  const sent = page.waitForRequest((request) => request.url().endsWith("/install/9"));
  await page.locator("input[type=file]").setInputFiles({
    name: "a.wgt",
    mimeType: "application/zip",
    buffer: Buffer.from("PK")
  });
  await sent;
  await page.keyboard.press("ArrowRight");
  await page.evaluate("line");
  // the app and the keys have a connection each, so either can arrive first
  assert.ok(view.posts.includes("/install/9"));
  assert.deepEqual(
    view.posts.filter((url) => /^\/(press|release)/.test(url)),
    ["/press/9/Right", "/release/9"]
  );
  // the computer still answers each second, which the page must not count here
  await page.waitForFunction("answered = Date.now() - 31000, !sending.size");
  await page.getByText("The app did not reach Tizen 9. Send it again.").waitFor();
});
