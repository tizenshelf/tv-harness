import assert from "node:assert/strict";
import test from "node:test";
import { chromium } from "playwright-core";
import { screenPage } from "../src/server.mjs";

const APP = `<title>Example TV</title><body style="margin:0"><div id="probe"></div>
<script>document.getElementById("probe").textContent = innerWidth + "x" + innerHeight;</script>`;

async function screen(width, height) {
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width, height } });
  await page.route("http://tv.test/screen", (route) =>
    route.fulfill({
      contentType: "text/html",
      body: screenPage({ width: 1920, height: 1080 }, "/app")
    })
  );
  await page.route("http://tv.test/app", (route) =>
    route.fulfill({ contentType: "text/html", body: APP })
  );
  await page.goto("http://tv.test/screen");
  await page.frameLocator("#tv").locator("#probe").waitFor();
  return { browser, page };
}

test("the app sees the TV screen whatever the window's size", async () => {
  const { browser, page } = await screen(1000, 700);
  try {
    assert.equal(await page.frameLocator("#tv").locator("#probe").textContent(), "1920x1080");
    assert.equal(await page.title(), "Example TV");
  } finally {
    await browser.close();
  }
});

test("the TV screen is scaled to fit and centered", async () => {
  for (const [width, height] of [
    [1000, 700],
    [1600, 600]
  ]) {
    const { browser, page } = await screen(width, height);
    try {
      const box = await page.locator("#tv").boundingBox();
      const scale = Math.min(width / 1920, height / 1080);
      assert.ok(Math.abs(box.width - 1920 * scale) < 1, `${width}x${height} width`);
      assert.ok(Math.abs(box.height - 1080 * scale) < 1, `${width}x${height} height`);
      assert.ok(Math.abs(box.x - (width - box.width) / 2) < 1, `${width}x${height} centered x`);
      assert.ok(Math.abs(box.y - (height - box.height) / 2) < 1, `${width}x${height} centered y`);
    } finally {
      await browser.close();
    }
  }
});
