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
let requests = 0;
const server = createServer({
  app,
  screen: { width: 1920, height: 1080 },
  onControl(action, body) {
    calls.push({ action, body });
    if (action === "file-read") return { text: files[body.path] };
    if (action === "service-start") return { started: true, request: ++requests };
    if (action === "service-reply")
      return body.request === 1 ? { data: [{ key: "answer", value: ["fresh"] }] } : {};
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

async function tv(profile = loadProfile("tizen-9"), options = {}) {
  const tab = await browser.newPage(options);
  await tab.addInitScript({ content: tvScript(profile, app, `${origin}/__harness`) });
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

test("the remote's other keys come from the laptop too, the rest pass unchanged", async () => {
  const tab = await tv();
  for (const key of ["g", "y", "b", "i", "PageUp", "PageDown", ".", ",", "a", "ArrowLeft"]) {
    await tab.keyboard.press(key);
  }
  assert.deepEqual(
    await tab.evaluate(() => window.codes),
    [404, 405, 406, 457, 427, 428, 417, 412, 65, 37]
  );
});

test("an editable element keeps its keys", async () => {
  const tab = await tv();
  await tab.focus("#note");
  await tab.keyboard.type("ry");
  assert.equal(await tab.textContent("#note"), "ry");
  assert.deepEqual(await tab.evaluate(() => window.codes), [82, 89]);
});

test("a key event carries the TV's key code on keydown and keyup", async () => {
  const tab = await tv();
  const seen = await tab.evaluate(() => {
    const events = [];
    const note = (event) =>
      events.push(`${event.type} ${event.key} ${event.keyCode} ${event.which} ${event.repeat}`);
    document.addEventListener("keydown", note);
    document.addEventListener("keyup", note);
    globalThis.__tvKey("MediaPlayPause");
    return events;
  });
  assert.deepEqual(seen, [
    "keydown MediaPlayPause 10252 10252 false",
    "keyup MediaPlayPause 10252 10252 false"
  ]);
  // Held down on the laptop, the key repeats as a held remote key does.
  await tab.evaluate(() => {
    window.repeats = [];
    document.addEventListener("keydown", (event) => window.repeats.push(event.repeat));
  });
  await tab.keyboard.down("i");
  await tab.keyboard.down("i");
  await tab.keyboard.up("i");
  assert.deepEqual(await tab.evaluate(() => window.repeats), [false, true]);
});

test("a key goes to the focused element", async () => {
  const tab = await tv();
  await tab.focus("#field");
  const target = await tab.evaluate(
    () =>
      new Promise((resolve) => {
        document.addEventListener("keydown", (event) => resolve(event.target.id), { once: true });
        globalThis.__tvKey("Enter");
      })
  );
  assert.equal(target, "field");
});

test("before the page has a body, a key goes to the document", async () => {
  const tab = await tv();
  const seen = await tab.evaluate(() => {
    document.body.remove();
    const codes = [];
    document.addEventListener("keydown", (event) => codes.push(event.keyCode));
    globalThis.__tvKey("Back");
    return codes;
  });
  assert.deepEqual(seen, [10009]);
});

test("an unknown key name is refused", async () => {
  const tab = await tv();
  await assert.rejects(
    tab.evaluate(() => globalThis.__tvKey("Down")),
    /Unknown remote key "Down"/
  );
});

test("the TV's input device lists the remote's keys", async () => {
  const tab = await tv();
  const seen = await tab.evaluate(
    () =>
      new Promise((resolve) => {
        const device = tizen.tvinputdevice;
        device.registerKey("ColorF0Red");
        device.unregisterKey("ColorF0Red");
        const keys = device.getSupportedKeys();
        device.registerKeyBatch(["MediaPlay"], () =>
          device.unregisterKeyBatch(["MediaPlay"], () =>
            resolve({
              count: keys.length,
              digit: keys.find((key) => key.name === "7"),
              exit: device.getKey("Exit"),
              unknown: device.getKey("Power")
            })
          )
        );
      })
  );
  assert.deepEqual(seen, {
    count: 32,
    digit: { name: "7", code: 55 },
    exit: { name: "Exit", code: 10182 },
    unknown: null
  });
});

test("the app knows itself and how it was launched", async () => {
  const tab = await tv();
  const seen = await tab.evaluate(() => {
    const current = tizen.application.getCurrentApplication();
    const data = new tizen.ApplicationControlData("key", ["value"]);
    return {
      info: tizen.application.getAppInfo(),
      same: tizen.application.getAppInfo("Example001.App") === current.appInfo,
      other: tizen.application.getAppInfo("Other001.App"),
      contextId: current.contextId,
      operation: current.getRequestedAppControl().appControl.operation,
      data: [data.key, data.value]
    };
  });
  assert.deepEqual(seen, {
    info: {
      id: "Example001.App",
      name: "Example001.App",
      packageId: "Example001",
      version: "1.0.0"
    },
    same: true,
    other: null,
    contextId: "1",
    operation: "http://tizen.org/appcontrol/operation/default",
    data: ["key", ["value"]]
  });
});

test("an app control carries what the app gives it", async () => {
  const tab = await tv();
  const seen = await tab.evaluate(() => {
    const plain = new tizen.ApplicationControl("op");
    const full = new tizen.ApplicationControl("op", "uri", "mime", "category", ["data"]);
    return [plain, full].map((control) => ({ ...control }));
  });
  assert.deepEqual(seen, [
    { operation: "op", uri: null, mime: null, category: null, data: [] },
    { operation: "op", uri: "uri", mime: "mime", category: "category", data: ["data"] }
  ]);
});

test("launching the app's service starts it through the harness", async () => {
  const tab = await tv();
  calls.length = 0;
  const seen = await tab.evaluate(() => {
    const launch = (start) =>
      new Promise((resolve) =>
        start(
          () => resolve("started"),
          (error) => resolve(error.name)
        )
      );
    const control = new tizen.ApplicationControl("http://tizen.org/appcontrol/operation/service");
    return Promise.all([
      launch((ok, failed) => tizen.application.launch("Example001.Worker", ok, failed)),
      launch((ok, failed) =>
        tizen.application.launchAppControl(control, "Example001.Worker", ok, failed)
      ),
      launch((ok, failed) => tizen.application.launch("Other001.Worker", ok, failed))
    ]);
  });
  assert.deepEqual(seen, ["started", "started", "NotFoundError"]);
  assert.deepEqual(calls, [
    { action: "service-start", body: { id: "Example001.Worker", data: [] } },
    { action: "service-start", body: { id: "Example001.Worker", data: [] } }
  ]);
});

test("a service's reply reaches the page that asked for one", async () => {
  const tab = await tv();
  calls.length = 0;
  requests = 0;
  const seen = await tab.evaluate(async () => {
    const control = new tizen.ApplicationControl(
      "http://tizen.org/appcontrol/operation/service",
      null,
      null,
      null,
      [new tizen.ApplicationControlData("cmd", ["start"])]
    );
    const ask = () =>
      new Promise((resolve) =>
        tizen.application.launchAppControl(control, "Example001.Worker", null, null, {
          onsuccess: (data) => resolve(data),
          onfailure: () => resolve("failed")
        })
      );
    return [await ask(), await ask()];
  });
  assert.deepEqual(seen, [[{ key: "answer", value: ["fresh"] }], "failed"]);
  assert.deepEqual(calls, [
    {
      action: "service-start",
      body: { id: "Example001.Worker", data: [{ key: "cmd", value: ["start"] }] }
    },
    { action: "service-reply", body: { request: 1 } },
    {
      action: "service-start",
      body: { id: "Example001.Worker", data: [{ key: "cmd", value: ["start"] }] }
    },
    { action: "service-reply", body: { request: 2 } }
  ]);
});

test("launching another app the TV has puts the page behind it", async () => {
  const tab = await tv({ ...loadProfile("tizen-9"), installed: ["Other001.App"] });
  calls.length = 0;
  const launched = tab.waitForResponse("**/__harness/app-launch");
  const seen = await tab.evaluate(
    () =>
      new Promise((resolve) => {
        const order = [];
        document.addEventListener("visibilitychange", () => {
          order.push(document.visibilityState);
          resolve(order);
        });
        tizen.application.launch(
          "Other001.App",
          () => order.push("started"),
          (error) => resolve(error.name)
        );
      })
  );
  assert.deepEqual(seen, ["started", "hidden"]);
  await launched;
  assert.deepEqual(calls, [{ action: "app-launch", body: { id: "Other001.App" } }]);
});

test("a service launch the harness cannot answer fails as on the TV", async () => {
  const tab = await tv();
  await tab.route("**/__harness/service-start", (route) => route.abort());
  const seen = await tab.evaluate(
    () =>
      new Promise((resolve) => {
        tizen.application.launch("Example001.Worker", null, (error) => resolve(error.name));
      })
  );
  assert.equal(seen, "UnknownError");
});

test("exiting the app tells the harness and leaves a blank screen; hiding tells it", async () => {
  const tab = await tv();
  calls.length = 0;
  const hidden = tab.waitForResponse("**/__harness/app-hide");
  await tab.evaluate(() => tizen.application.getCurrentApplication().hide());
  await hidden;
  const exited = tab.waitForResponse("**/__harness/app-exit");
  await tab.evaluate(() => tizen.application.getCurrentApplication().exit());
  await exited;
  assert.match(await tab.textContent("body"), /The app exited/);
  assert.deepEqual(
    calls.map((call) => call.action),
    ["app-hide", "app-exit"]
  );
});

test("files the app's services wrote are read from its private folder", async () => {
  const tab = await tv();
  files["wgt-private/token"] = "secret";
  const seen = await tab.evaluate(
    () =>
      new Promise((resolve) => {
        const handle = tizen.filesystem.openFile("wgt-private/token", "r");
        const opened = handle.readString();
        handle.close();
        tizen.filesystem.resolve("wgt-private/token", (file) =>
          file.readAsText((resolved) => resolve({ opened, resolved }))
        );
      })
  );
  assert.deepEqual(seen, { opened: "secret", resolved: "secret" });
});

test("an app without filesystem.read is refused every file, as on the TV", async () => {
  const tab = await browser.newPage();
  await tab.addInitScript({
    content: tvScript(loadProfile("tizen-9"), { ...app, privileges: [] }, `${origin}/__harness`)
  });
  await tab.goto(`${origin}/index.html`);
  const seen = await tab.evaluate(() =>
    [
      () => tizen.filesystem.openFile("wgt-private/token", "r"),
      () => tizen.filesystem.resolve("wgt-private", () => {}),
      () => tizen.filesystem.resolve("documents", () => {})
    ].map((call) => {
      try {
        call();
        return "allowed";
      } catch (error) {
        return `${error.name}: ${error.message}`;
      }
    })
  );
  assert.deepEqual(seen, Array(3).fill("SecurityError: Permission denied"));
});

test("without the harness to answer, no private file is found", async () => {
  const tab = await tv();
  await tab.route("**/__harness/file-read", (route) => route.abort());
  const seen = await tab.evaluate(() => {
    try {
      tizen.filesystem.openFile("wgt-private/token", "r");
      return "found";
    } catch (error) {
      return error.name;
    }
  });
  assert.equal(seen, "NotFoundError");
});

test("the system info is the profile's TV", async () => {
  const tab = await tv();
  const seen = await tab.evaluate(() => {
    const property = (name) =>
      new Promise((resolve) =>
        tizen.systeminfo.getPropertyValue(name, resolve, (error) => resolve(error.name))
      );
    const capability = (name) => tizen.systeminfo.getCapability(`http://tizen.org/feature/${name}`);
    return Promise.all([property("BUILD"), property("DISPLAY"), property("BATTERY")]).then(
      ([build, display, battery]) => ({
        build,
        display,
        battery,
        width: capability("screen.width"),
        height: capability("screen.height"),
        version: capability("platform.version"),
        other: capability("network.wifi")
      })
    );
  });
  assert.deepEqual(seen, {
    build: { model: "QN55QN90C", manufacturer: "Samsung", buildVersion: "T-PTMDEUC-0000.0" },
    display: { resolutionWidth: 1920, resolutionHeight: 1080 },
    battery: "NotSupportedError",
    width: 1920,
    height: 1080,
    version: "9.0",
    other: null
  });
});

test("product info, network and app common are the profile's TV", async () => {
  const tab = await tv();
  const seen = await tab.evaluate(
    () =>
      new Promise((resolve) => {
        const { productinfo, network, appcommon } = webapis;
        appcommon.setScreenSaver(appcommon.AppCommonScreenSaverState.SCREEN_SAVER_OFF, () =>
          resolve({
            model: productinfo.getModel(),
            realModel: productinfo.getRealModel(),
            firmware: productinfo.getFirmware(),
            version: productinfo.getVersion(),
            duid: productinfo.getDuid(),
            uhd: productinfo.isUdPanelSupported(),
            ip: network.getIp(),
            online: network.isConnectedToGateway(),
            appcommon: appcommon.getVersion(),
            sameAvPlay: webapis.avPlay === webapis.avplay
          })
        );
      })
  );
  assert.deepEqual(seen, {
    model: "QN55QN90C",
    realModel: "QN55QN90C",
    firmware: "T-PTMDEUC-0000.0",
    version: "9.0",
    duid: "TVHARNESSTIZEN9",
    uhd: true,
    ip: "127.0.0.1",
    online: true,
    appcommon: "9.0",
    sameAvPlay: true
  });
});

test("a profile without hardware figures leaves the laptop's", async () => {
  const plain = await browser.newPage();
  await plain.goto(`${origin}/index.html`);
  const laptop = await plain.evaluate(() => navigator.hardwareConcurrency);
  const tab = await tv(loadProfile("tizen-5.5"));
  assert.equal(await tab.evaluate(() => navigator.hardwareConcurrency), laptop);
  assert.equal(
    await tab.evaluate(() =>
      tizen.systeminfo.getCapability("http://tizen.org/feature/platform.version")
    ),
    "5.5"
  );
});

test("an older TV's profile takes away the APIs its browser lacks", async () => {
  const old = await tv(loadProfile("tizen-3.0"));
  const has = (tab) =>
    tab.evaluate(() => [
      typeof Object.values,
      typeof "".padStart,
      typeof window.createImageBitmap,
      typeof Object.keys,
      typeof tizen
    ]);
  assert.deepEqual(await has(old), ["undefined", "undefined", "undefined", "function", "object"]);
  assert.deepEqual(await has(await tv()), [
    "function",
    "function",
    "function",
    "function",
    "object"
  ]);
});

test("a profile sets only the hardware figures it names", async () => {
  const plain = await browser.newPage();
  await plain.goto(`${origin}/index.html`);
  const laptop = await plain.evaluate(() => navigator.deviceMemory);
  const tab = await tv({ ...loadProfile("tizen-9"), hardware: { cores: 2 } });
  assert.deepEqual(
    await tab.evaluate(() => [navigator.hardwareConcurrency, navigator.deviceMemory]),
    [2, laptop]
  );
});

test("the harness's own pages get no TV objects", async () => {
  const tab = await tv();
  await tab.goto(`${origin}/__harness/blank`);
  assert.equal(await tab.evaluate(() => typeof window.tizen), "undefined");
});

// A short silent WAV, which every Chromium build plays.
function wav(seconds) {
  const rate = 8000;
  const samples = Math.round(rate * seconds);
  const file = Buffer.alloc(44 + samples, 128);
  file.write("RIFF", 0);
  file.writeUInt32LE(36 + samples, 4);
  file.write("WAVEfmt ", 8);
  file.writeUInt32LE(16, 16);
  file.writeUInt16LE(1, 20);
  file.writeUInt16LE(1, 22);
  file.writeUInt32LE(rate, 24);
  file.writeUInt32LE(rate, 28);
  file.writeUInt16LE(1, 32);
  file.writeUInt16LE(8, 34);
  file.write("data", 36);
  file.writeUInt32LE(samples, 40);
  return file;
}

async function player(options) {
  const tab = await tv(loadProfile("tizen-9"), options);
  await tab.route("**/media/*.wav", (route) =>
    route.fulfill({
      contentType: "audio/wav",
      body: wav(Number(/(\d+)ms/.exec(route.request().url())[1]) / 1000)
    })
  );
  await tab.route("**/media/missing", (route) => route.fulfill({ status: 404 }));
  return tab;
}

test("AVPlay plays a stream on a video under the page and reports its state", async () => {
  const tab = await player();
  const seen = await tab.evaluate(async () => {
    const avplay = webapis.avplay;
    const events = [];
    const states = [avplay.getState()];
    const done = new Promise((resolve) =>
      avplay.setListener({
        onbufferingstart: () => events.push("bufferingstart"),
        onbufferingcomplete: () => events.push("bufferingcomplete"),
        oncurrentplaytime: () => events.push("currentplaytime"),
        onstreamcompleted: () => resolve(events.push("streamcompleted"))
      })
    );
    avplay.open("/media/1500ms.wav");
    states.push(avplay.getState());
    await new Promise((resolve, reject) => avplay.prepareAsync(resolve, reject));
    states.push(avplay.getState());
    const video = document.querySelector("video[data-tv-harness-avplay]");
    const duration = avplay.getDuration();
    avplay.setSpeed(2);
    const rate = video.playbackRate;
    video.dispatchEvent(new Event("waiting"));
    avplay.play();
    states.push(avplay.getState());
    await done;
    const at = avplay.getCurrentTime();
    avplay.pause();
    states.push(avplay.getState());
    avplay.stop();
    states.push(avplay.getState());
    avplay.close();
    states.push(avplay.getState());
    return {
      states,
      duration,
      rate,
      at,
      events: [...new Set(events)],
      gone: !document.querySelector("video[data-tv-harness-avplay]"),
      after: [avplay.getCurrentTime(), avplay.getDuration()]
    };
  });
  assert.deepEqual(seen, {
    states: ["NONE", "IDLE", "READY", "PLAYING", "PAUSED", "IDLE", "NONE"],
    duration: 1500,
    rate: 2,
    at: 1500,
    events: ["bufferingstart", "bufferingcomplete", "currentplaytime", "streamcompleted"],
    gone: true,
    after: [0, 0]
  });
});

test("AVPlay seeks and jumps in milliseconds, never before the start", async () => {
  const tab = await player();
  // In memory, so the stream can seek without range requests.
  const url = `data:audio/wav;base64,${wav(3).toString("base64")}`;
  const seen = await tab.evaluate(async (url) => {
    const avplay = webapis.avplay;
    const step = (call) => new Promise((resolve) => call(resolve));
    avplay.open(url);
    // Prepared already: a second prepare answers at once.
    await step((done) => avplay.prepareAsync(done));
    await step((done) => avplay.prepareAsync(done));
    const times = [];
    await step((done) => avplay.seekTo(1000, done));
    times.push(avplay.getCurrentTime());
    await step((done) => avplay.jumpForward(500, done));
    times.push(avplay.getCurrentTime());
    await step((done) => avplay.jumpBackward(400, done));
    times.push(avplay.getCurrentTime());
    await step((done) => avplay.jumpBackward(5000, done));
    times.push(avplay.getCurrentTime());
    avplay.close();
    return times;
  }, url);
  assert.deepEqual(seen, [1000, 1500, 1100, 0]);
});

test("AVPlay works before the page has a body", async () => {
  const tab = await player();
  const parent = await tab.evaluate(() => {
    document.body.remove();
    webapis.avplay.open("/media/500ms.wav");
    const parent = document.querySelector("video[data-tv-harness-avplay]").parentNode.localName;
    webapis.avplay.close();
    return parent;
  });
  assert.equal(parent, "html");
});

test("AVPlay places its video at the TV's coordinates, scaled to the window", async () => {
  const tab = await player({ viewport: { width: 960, height: 540 } });
  const seen = await tab.evaluate(() => {
    webapis.avplay.setDisplayRect(192, 108, 960, 540);
    const { left, top, width, height } = document.querySelector(
      "video[data-tv-harness-avplay]"
    ).style;
    webapis.avplay.close();
    return [left, top, width, height];
  });
  assert.deepEqual(seen, ["96px", "54px", "480px", "270px"]);
});

test("AVPlay reports a stream it cannot open", async () => {
  const tab = await player();
  const seen = await tab.evaluate(
    () =>
      new Promise((resolve) => {
        const avplay = webapis.avplay;
        const seen = {};
        avplay.setListener({ onerror: (error) => (seen.listener = error) });
        avplay.open("/media/missing");
        avplay.prepareAsync(null, (error) => resolve({ ...seen, prepare: error.name }));
      })
  );
  assert.deepEqual(seen, {
    listener: "PLAYER_ERROR_CONNECTION_FAILED",
    prepare: "PLAYER_ERROR_CONNECTION_FAILED"
  });
});

test("a stream that fails after it was prepared reaches the listener only", async () => {
  const tab = await player();
  const seen = await tab.evaluate(async () => {
    const avplay = webapis.avplay;
    const seen = [];
    avplay.open("/media/500ms.wav");
    await new Promise((resolve) => avplay.prepareAsync(resolve, () => seen.push("prepare failed")));
    await new Promise((resolve) => {
      avplay.setListener({ onerror: () => resolve(seen.push("listener")) });
      avplay.open("/media/missing");
    });
    // Callbacks answer on a later turn: give them two.
    for (const turn of [1, 2]) await new Promise((resolve) => setTimeout(resolve, 0, turn));
    avplay.close();
    return seen;
  });
  assert.deepEqual(seen, ["listener"]);
});

test("AVPlay takes the set-up calls an app makes, prepared or not", async () => {
  const tab = await player();
  const seen = await tab.evaluate(() => {
    const avplay = webapis.avplay;
    avplay.setListener(null);
    avplay.pause();
    avplay.stop();
    avplay.suspend();
    avplay.open("/media/500ms.wav");
    avplay.prepare();
    const state = avplay.getState();
    avplay.setDisplayMethod("PLAYER_DISPLAY_MODE_LETTER_BOX");
    avplay.setStreamingProperty("ADAPTIVE_INFO", "x");
    avplay.setTimeoutForBuffering(10);
    avplay.setBufferingParam("PLAYER_BUFFER_FOR_PLAY", "PLAYER_BUFFER_SIZE_IN_SECOND", 4);
    avplay.setSilentSubtitle(true);
    avplay.setExternalSubtitlePath("/subs.srt");
    avplay.setSubtitlePosition(0);
    avplay.setSelectTrack("AUDIO", 1);
    avplay.setDrm("PLAYREADY", "SetProperties", "{}");
    avplay.suspend();
    avplay.restore();
    const info = [
      avplay.getTotalTrackInfo(),
      avplay.getCurrentStreamInfo(),
      avplay.getStreamingProperty("AVAILABLE_BITRATE")
    ];
    avplay.close();
    return { state, info };
  });
  assert.deepEqual(seen, { state: "READY", info: [[], [], ""] });
});
