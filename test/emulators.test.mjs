import assert from "node:assert/strict";
import { existsSync, writeFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import {
  evaluateOnTv,
  logOfTv,
  pressOnTv,
  shotOfTv,
  startOnTv,
  stopOnTv,
  tvs
} from "../src/emulators.mjs";

// tvs, without a TV: it notes each command and gives the answer for it.
function fake(answers) {
  const asked = [];
  const run = async (...args) => {
    asked.push(args);
    const answer = answers[args[0]];
    return typeof answer === "function" ? answer(args) : (answer ?? "");
  };
  return { asked, run };
}
const list = (state, downloaded = true) => JSON.stringify([{ version: "9", state, downloaded }]);
const installed = "Tizen 9    Abcdefghij.App  installed and open\n";

test("an app starts on a TV that runs, and a TV that is off starts first", async () => {
  const on = fake({ list: list("on"), install: installed });
  const theirs = { shared: true };
  assert.deepEqual(await startOnTv("a.wgt", "9", theirs, on.run), {
    version: "9",
    id: "Abcdefghij.App",
    devtools: true
  });
  assert.deepEqual(on.asked.slice(1), [["install", "a.wgt", "9", "--devtools"]]);
  const off = fake({ list: list("off"), install: installed });
  const ours = new Set();
  await startOnTv("a.wgt", "9", { ours }, off.run);
  assert.deepEqual(off.asked[1], ["start", "9"]);
  assert.deepEqual([...ours], ["9"]);
  const ended = fake({ list: list("ended"), install: installed });
  await startOnTv("a.wgt", "9", {}, ended.run);
  assert.deepEqual(ended.asked[1], ["start", "9"]);
});

test("a TV that somebody else started is not used without a word", async () => {
  const { asked, run } = fake({ list: list("on"), install: installed });
  await assert.rejects(startOnTv("a.wgt", "9", {}, run), /somebody may use it/);
  assert.equal(asked.length, 1);
  await startOnTv("a.wgt", "9", { ours: new Set(["9"]) }, run);
});

test("a TV that is not on this computer is not downloaded", async () => {
  const { asked, run } = fake({ list: list("off", false) });
  await assert.rejects(startOnTv("a.wgt", "9", {}, run), /A person downloads it once/);
  await assert.rejects(startOnTv("a.wgt", "2.4", {}, run), /no Tizen 2.4/);
  assert.equal(asked.length, 2);
});

test("keys get the names of the TV, and Enter needs what must have focus", async () => {
  const tv = { version: "9", id: "Abcdefghij.App", devtools: true };
  const { asked, run } = fake({});
  await pressOnTv(tv, "ArrowDown", 2, undefined, run);
  await pressOnTv(tv, "Enter", 2, "#play:focus", run);
  await assert.rejects(pressOnTv(tv, "Enter", 1, undefined, run), /needs expect/);
  await assert.rejects(pressOnTv(tv, "F5", 1, undefined, run), /no key F5/);
  await stopOnTv(tv, run);
  assert.deepEqual(asked, [
    ["key", "9", "Down", "Down"],
    ["key", "9", "OK", "--expect=#play:focus"],
    ["key", "9", "OK", "--expect=#play:focus"],
    ["close", "Abcdefghij.App", "9"]
  ]);
});

test("an expression gives its value, a picture its bytes, and no file stays", async () => {
  let folder;
  const { asked, run } = fake({
    eval: '{"a": 1}',
    shot: (args) => {
      folder = args[3];
      writeFileSync(path.join(folder, "tizen-9.png"), "png");
    }
  });
  assert.deepEqual(await evaluateOnTv({ version: "9", devtools: true }, "-1", run), { a: 1 });
  assert.deepEqual(asked[0], ["eval", "9", "--", "-1"]);
  assert.equal(String(await shotOfTv({ version: "9" }, 960, run)), "png");
  assert.equal(existsSync(folder), false);
});

test("an app that is on the TV opens as from Home, and has a log but no DevTools", async () => {
  const { asked, run } = fake({ list: list("on"), log: "a line\n" });
  const tv = await startOnTv("Abcdefghij.App", "9", { shared: true }, run);
  await pressOnTv(tv, "Enter", 1, undefined, run);
  assert.equal(await logOfTv(tv, "-x|y", 5, run), "a line\n");
  assert.deepEqual(asked.slice(1), [
    ["close", "Abcdefghij.App", "9"],
    ["open", "Abcdefghij.App", "9"],
    ["key", "9", "OK"],
    ["log", "9", "--lines=5", "--only=-x|y"]
  ]);
  await assert.rejects(evaluateOnTv(tv, "1", run), /without DevTools/);
  await assert.rejects(pressOnTv(tv, "Enter", 1, "#play", run), /without DevTools/);
});

test("what tvs says is the error", async () => {
  assert.match(await tvs("--help"), /tvs/);
  await assert.rejects(tvs("start", "2.4"), /no Tizen 2.4/);
});
