import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import {
  endBookings,
  KEY_CODES,
  keyMessage,
  models,
  newestChromium,
  pick,
  proxyPort,
  relay,
  sdbProxyAddress,
  slots,
  viewerAddress
} from "../rtl/rtl.mjs";

// Entries as the public device list gives them (trimmed).
const tv = (productName, deviceName, tizen, waiting = null) => ({
  productName,
  deviceName,
  osVersionName: `Tizen ${tizen}`,
  clientType: "ctd",
  deviceId: deviceName.length,
  waiting
});
const devices = [
  tv("QN55QN80F(2025)", "QN55QN80FAFXZA-1", "9.0", 600),
  tv("QN55QN80F(2025)", "QN55QN80FAFXZA-2", "9.0"),
  tv("QN55Q80R(2019)", "QN55Q80RAFXZA-1", "5.0", 120),
  { productName: "Galaxy S26", deviceName: "SM-S941", clientType: "web", waiting: null }
];

test("lists TV models only, newest first, with free counts and the soonest wait", () => {
  assert.deepEqual(models(devices), [
    { model: "QN55QN80F", year: "2025", tizen: "9.0", free: 1, all: 2, wait: 600 },
    { model: "QN55Q80R", year: "2019", tizen: "5.0", free: 0, all: 1, wait: 120 }
  ]);
});

test("picks a free TV by model or Tizen version, and says when all are busy", () => {
  assert.equal(pick(devices, "qn80f").deviceName, "QN55QN80FAFXZA-2");
  assert.equal(pick(devices, "9.0").deviceName, "QN55QN80FAFXZA-2");
  assert.throws(() => pick(devices, "5.0"), /free in 2 min/);
  assert.throws(() => pick(devices, "S941"), /no TV matches/);
});

test("books 30 minutes or more in slots of 15", () => {
  assert.equal(slots(30), 2);
  assert.equal(slots("45"), 3);
  for (const wrong of [15, 40, 615, "x"]) assert.throws(() => slots(wrong), /--minutes/);
});

test("opens only a viewer on Samsung's site", () => {
  const address = "https://developer.samsung.com/remotetestlab/tvclient/target";
  assert.equal(viewerAddress(`redirect:${address}`), address);
  assert.throws(() => viewerAddress("redirect:https://example.com/"), /answered/);
});

test("passes on only an sdbproxy connect address of a bounded length", () => {
  const good = "sdbproxy://connect?sid=ab12&url=wss%3A%2F%2Fexample.com%2Fws";
  assert.equal(sdbProxyAddress(good), good);
  for (const wrong of ["sdbproxy://connect?sid=a;rm -rf", "https://x", good + "a".repeat(2000)])
    assert.throws(() => sdbProxyAddress(wrong), /not an SDB address/);
});

test("reads the port from what sdbproxy passed to sdb", () => {
  assert.equal(proxyPort("connect localhost:40335"), 40335);
  assert.throws(() => proxyPort("Wrong command"), /no port/);
});

test("uses the newest installed Chromium", () => {
  const folder = mkdtempSync(path.join(os.tmpdir(), "rtl-browsers-"));
  const rest = path.join("chrome-linux64", "chrome");
  try {
    for (const revision of [1255, 1260]) {
      const file = path.join(folder, `chromium-${revision}`, rest);
      mkdirSync(path.dirname(file), { recursive: true });
      writeFileSync(file, "");
    }
    const older = path.join(folder, "chromium-1255", rest);
    assert.equal(newestChromium(older), path.join(folder, "chromium-1260", rest));
    assert.equal(newestChromium("/usr/bin/chromium"), "/usr/bin/chromium");
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
});

test("relays a connection from a unix socket to a TCP port", async () => {
  const folder = mkdtempSync(path.join(os.tmpdir(), "rtl-relay-"));
  const target = net.createServer((socket) => socket.end("CNXN"));
  await new Promise((resolve) => target.listen(0, "127.0.0.1", resolve));
  const socket = path.join(folder, "bridge.sock");
  const server = await relay({ path: socket }, { host: "127.0.0.1", port: target.address().port });
  try {
    const answer = await new Promise((resolve, reject) => {
      const client = net.connect({ path: socket });
      let data = "";
      client.on("data", (chunk) => (data += chunk));
      client.on("end", () => resolve(data));
      client.on("error", reject);
    });
    assert.equal(answer, "CNXN");
  } finally {
    server.close();
    target.close();
    rmSync(folder, { recursive: true, force: true });
  }
});

test("builds the view's remote message as the view sends it", () => {
  const hex = (bytes) => bytes.map((byte) => byte.toString(16).padStart(2, "0")).join(" ");
  // Captured from the view when its Back button was clicked: down, then up.
  assert.equal(
    hex(keyMessage(KEY_CODES.Back, true)),
    "52 43 54 56 00 00 00 00 09 00 00 80 00 00 00 00 00 00 00 00 ad bc ab a9"
  );
  assert.equal(
    hex(keyMessage(KEY_CODES.Back, false)),
    "52 43 54 56 00 00 00 00 09 00 00 00 00 00 00 00 00 00 00 00 ad bc ab a9"
  );
});

test("ends a booking only once its view has closed, and waits until the site lists none", async () => {
  const booked = (workStatus) => ({
    reservationId: 7,
    workStatus,
    deviceName: "QN55QC80",
    durationHour: 0,
    durationMinute: 28
  });
  // As the site answered: in use while the view closes, then free, then gone a moment after the cancel.
  const answers = [[booked(2)], [booked(1)], [booked(1)], []];
  const cancelled = [];
  const ended = await endBookings({
    list: async () => answers.shift(),
    cancel: async (one) => cancelled.push([one.reservationId, answers.length]),
    wait: async () => {}
  });
  assert.deepEqual(ended, [7]);
  assert.deepEqual(cancelled, [[7, 2]]);
  await assert.rejects(
    endBookings({
      list: async () => [booked(2)],
      cancel: async () => {},
      wait: async () => {},
      tries: 3
    }),
    /still booked/
  );
});
