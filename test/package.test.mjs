import assert from "node:assert/strict";
import test from "node:test";
import { readConfig } from "../src/package.mjs";

const CONFIG = `<?xml version="1.0" encoding="UTF-8"?>
<widget xmlns="http://www.w3.org/ns/widgets" xmlns:tizen="http://tizen.org/ns/widgets" id="http://example.invalid/app" version="1.2.3">
  <tizen:application id="Example001.App" package="Example001" required_version="2.3"/>
  <content src="main.html"/>
  <tizen:service id="Example001.Worker" type="ui">
    <tizen:content src="services/worker.js"/>
  </tizen:service>
</widget>`;

test("config.xml gives the ids, version, start page and services", () => {
  assert.deepEqual(readConfig(CONFIG), {
    version: "1.2.3",
    appId: "Example001.App",
    packageId: "Example001",
    start: "main.html",
    services: [{ id: "Example001.Worker", src: "services/worker.js" }]
  });
});

test("an app without a content element starts at index.html", () => {
  assert.equal(readConfig("<widget></widget>").start, "index.html");
});
