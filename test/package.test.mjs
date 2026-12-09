import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, rmSync, statSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";
import { openApp, readConfig } from "../src/package.mjs";

const fixture = fileURLToPath(new URL("fixtures/app", import.meta.url));
// The cache .wgt files are unpacked into lives in this home.
const home = mkdtempSync(path.join(os.tmpdir(), "tv-harness-package-"));
process.env.HOME = home;
test.after(() => rmSync(home, { recursive: true, force: true }));

const CONFIG = `<?xml version="1.0" encoding="UTF-8"?>
<widget xmlns="http://www.w3.org/ns/widgets" xmlns:tizen="http://tizen.org/ns/widgets" id="http://example.invalid/app" version="1.2.3">
  <tizen:application id="Example001.App" package="Example001" required_version="2.3"/>
  <content src="main.html"/>
  <tizen:privilege name="http://tizen.org/privilege/filesystem.read"/>
  <access origin="https://api.example.invalid" subdomains="true"/>
  <tizen:service id="Example001.Worker" type="ui">
    <tizen:content src="services/worker.js"/>
  </tizen:service>
</widget>`;

test("config.xml gives the ids, version, start page, privileges and services", () => {
  assert.deepEqual(readConfig(CONFIG), {
    version: "1.2.3",
    appId: "Example001.App",
    packageId: "Example001",
    start: "main.html",
    privileges: ["http://tizen.org/privilege/filesystem.read"],
    access: [{ origin: "https://api.example.invalid", subdomains: true }],
    services: [{ id: "Example001.Worker", src: "services/worker.js" }]
  });
});

test("an app without a content element starts at index.html", () => {
  assert.equal(readConfig("<widget></widget>").start, "index.html");
});

test("an app folder is used where it is", () => {
  const app = openApp(fixture);
  assert.equal(app.dir, fixture);
  assert.equal(app.appId, "Example001.App");
  assert.deepEqual(app.services, [{ id: "Example001.Worker", src: "service/service.js" }]);
});

test("a .wgt is unpacked once into the cache, by its content", () => {
  const wgt = path.join(home, "Example.wgt");
  execFileSync("zip", ["-q", "-r", wgt, "."], { cwd: fixture });
  const app = openApp(wgt);
  assert.equal(path.dirname(app.dir), path.join(home, ".cache", "tv-harness", "apps"));
  assert.equal(app.packageId, "Example001");
  assert.equal(statSync(path.join(app.dir, "app.js")).isFile(), true);
  // Opened again, the unpacked copy is reused as it is.
  rmSync(path.join(app.dir, "app.js"));
  assert.equal(openApp(wgt).dir, app.dir);
  assert.throws(() => statSync(path.join(app.dir, "app.js")));
});

test("a folder without config.xml is no app", () => {
  assert.throws(() => openApp(path.join(fixture, "service")), /No config.xml in .*service/);
});

test("a config.xml missing parts gives empty values, not an error", () => {
  assert.deepEqual(readConfig(`<tizen:service id="Example001.Worker"></tizen:service>`), {
    version: "",
    appId: "",
    packageId: "",
    start: "index.html",
    privileges: [],
    access: [],
    services: [{ id: "Example001.Worker", src: "" }]
  });
});
