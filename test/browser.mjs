// Headless browsers for the tests. Under c8 (NODE_V8_COVERAGE set) each
// page's JavaScript coverage is saved next to Node's, mapped back to the
// harness files whose code ran in the page: the page script, and the
// functions the modules hand to page.evaluate.
import { randomUUID } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { chromium } from "playwright-core";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const FILES = [
  "src/page/tv.js",
  "src/perf.mjs",
  "src/remote.mjs",
  "src/render.mjs",
  "src/run.mjs"
].map((name) => {
  const file = path.join(root, name);
  return { url: pathToFileURL(file).href, text: readFileSync(file, "utf8") };
});

// The functions of a page script that are a harness file's code: a function
// whose source occurs once in the file, and every function inside it, moved
// to the file's offsets. V8 lists outer functions before inner ones.
function inFile(entry, file) {
  const found = [];
  // A script gone before its source could be read.
  if (entry.source === undefined) return found;
  let span = null;
  for (const fn of entry.functions) {
    const { startOffset: start, endOffset: end } = fn.ranges[0];
    if (!span || start < span.start || end > span.end) {
      span = null;
      const code = entry.source.slice(start, end);
      const at = file.text.indexOf(code);
      if (code.length < 40 || at < 0 || at !== file.text.lastIndexOf(code)) continue;
      span = { start, end, shift: at - start };
    }
    const shift = span.shift;
    found.push({
      ...fn,
      ranges: fn.ranges.map((range) => ({
        ...range,
        startOffset: range.startOffset + shift,
        endOffset: range.endOffset + shift
      }))
    });
  }
  return found;
}

async function save(page) {
  const entries = await page.coverage.stopJSCoverage();
  const result = [];
  FILES.forEach((file, index) => {
    const functions = entries.flatMap((entry) => inFile(entry, file));
    if (!functions.length) return;
    // The file as a whole counts as run; what the page never called keeps
    // its zero counts, from the page and from Node's coverage of the file.
    const whole = { startOffset: 0, endOffset: file.text.length, count: 1 };
    functions.unshift({ functionName: "", isBlockCoverage: true, ranges: [whole] });
    result.push({ scriptId: String(index), url: file.url, functions });
  });
  writeFileSync(
    path.join(process.env.NODE_V8_COVERAGE, `coverage-page-${randomUUID()}.json`),
    JSON.stringify({ result })
  );
}

// Measures a page, also one of a harness's own browser reached over CDP.
// The returned function saves what was measured.
export async function measure(page) {
  if (!process.env.NODE_V8_COVERAGE) return async () => {};
  await page.coverage.startJSCoverage({ reportAnonymousScripts: true, resetOnNavigation: false });
  return () => save(page);
}

// A browser as the harness starts it. newPage measures the page; close
// saves what was measured.
export async function launch() {
  const browser = await chromium.launch({
    headless: true,
    args: ["--autoplay-policy=no-user-gesture-required"]
  });
  const saves = [];
  return {
    browser,
    async newPage(options) {
      const page = await browser.newPage(options);
      saves.push(await measure(page));
      return page;
    },
    async close() {
      try {
        for (const saved of saves) await saved();
      } finally {
        await browser.close();
      }
    }
  };
}
