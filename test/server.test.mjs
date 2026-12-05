import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import test from "node:test";
import { openApp } from "../src/package.mjs";
import { createServer } from "../src/server.mjs";

const app = openApp(fileURLToPath(new URL("fixtures/app", import.meta.url)));
const calls = [];
const server = createServer({
  app,
  screen: { width: 1280, height: 720 },
  onControl(action, body) {
    calls.push({ action, body });
    return action === "answer" ? { answer: 42 } : undefined;
  }
});
await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const origin = `http://127.0.0.1:${server.address().port}`;
// fetch keeps its connections open; close them with the server.
test.after(() => {
  server.close();
  server.closeAllConnections();
});

test("the app's files are served as the TV reads them, never cached", async () => {
  const page = await fetch(`${origin}/index.html`);
  assert.equal(page.status, 200);
  assert.equal(page.headers.get("content-type"), "text/html; charset=utf-8");
  assert.equal(page.headers.get("cache-control"), "no-store");
  assert.match(await page.text(), /<title>Example TV<\/title>/);
  const script = await fetch(`${origin}/app.js`);
  assert.equal(script.headers.get("content-type"), "application/javascript; charset=utf-8");
  const config = await fetch(`${origin}/config.xml`);
  assert.equal(config.headers.get("content-type"), "application/xml; charset=utf-8");
});

test("a file of a type the harness does not know is served as bytes", async () => {
  const response = await fetch(`${origin}/strings.dat`);
  assert.equal(response.headers.get("content-type"), "application/octet-stream");
  assert.equal(await response.text(), "resource of a type the harness does not know\n");
});

test("missing files, folders and paths out of the app are not found", async () => {
  for (const name of [
    "/missing.js",
    "/",
    "/service",
    "/..%2fpackage.json",
    "/%2e%2e/%2e%2e/package.json"
  ]) {
    const response = await fetch(`${origin}${name}`);
    assert.equal(response.status, 404, name);
    await response.arrayBuffer();
  }
});

test("a malformed path is a bad request, and the harness keeps serving", async () => {
  const response = await fetch(`${origin}/%E0%A4%A`);
  assert.equal(response.status, 400);
  await response.arrayBuffer();
  assert.equal((await fetch(`${origin}/index.html`)).status, 200);
});

test("the window's screen page frames the app at the TV's size", async () => {
  const response = await fetch(`${origin}/__harness/screen`);
  assert.equal(response.headers.get("content-type"), "text/html; charset=utf-8");
  const html = await response.text();
  assert.match(html, /<iframe id="tv" src="\/index.html"/);
  assert.match(html, /width:1280px;height:720px/);
  const blank = await fetch(`${origin}/__harness/blank`);
  assert.match(await blank.text(), /background:#000/);
});

test("the TV's own webapis script is an empty stand-in", async () => {
  const response = await fetch(`${origin}/$WEBAPIS/webapis/webapis.js`);
  assert.equal(response.headers.get("content-type"), "application/javascript; charset=utf-8");
  assert.match(await response.text(), /webapis comes from the TV harness/);
});

test("control requests reach the harness and get its answer", async () => {
  calls.length = 0;
  const post = (action, body) =>
    fetch(`${origin}/__harness/${action}`, { method: "POST", body }).then((response) =>
      response.json()
    );
  assert.deepEqual(await post("answer", JSON.stringify({ id: "x" })), { answer: 42 });
  assert.deepEqual(await post("app-exit"), {});
  assert.deepEqual(calls, [
    { action: "answer", body: { id: "x" } },
    { action: "app-exit", body: {} }
  ]);
});

test("a control request that is not JSON is a bad request, and the harness keeps serving", async () => {
  calls.length = 0;
  const response = await fetch(`${origin}/__harness/app-exit`, { method: "POST", body: "{" });
  assert.equal(response.status, 400);
  await response.arrayBuffer();
  assert.deepEqual(calls, []);
  assert.equal((await fetch(`${origin}/index.html`)).status, 200);
});

// DNS rebinding: a website whose name points at 127.0.0.1 reaches the port, but its requests name
// its own host, and a page of another origin says so in Origin.
test("a request for another host name, or a control call from another origin, is refused", async () => {
  const port = server.address().port;
  const http = await import("node:http");
  const status = (method, path, headers) =>
    new Promise((resolve, reject) => {
      const request = http.request(
        { host: "127.0.0.1", port, method, path, headers },
        (response) => {
          response.resume();
          resolve(response.statusCode);
        }
      );
      request.on("error", reject);
      request.end(method === "POST" ? "{}" : undefined);
    });
  assert.equal(await status("GET", "/index.html", { Host: "evil.example:" + port }), 403);
  assert.equal(await status("GET", "/index.html", { Host: "localhost:" + port }), 200);
  // A request that names no host at all, as HTTP/1.0 allows.
  const net = await import("node:net");
  const bare = await new Promise((resolve, reject) => {
    const socket = net.connect(port, "127.0.0.1", () =>
      socket.write("GET /index.html HTTP/1.0\r\n\r\n")
    );
    let text = "";
    socket.on("data", (chunk) => (text += chunk));
    socket.on("end", () => resolve(text));
    socket.on("error", reject);
  });
  assert.match(bare, /^HTTP\/1\.1 403/);
  assert.equal(
    await status("POST", "/__harness/answer", { Origin: "http://evil.example:" + port }),
    403
  );
  assert.equal(
    await status("POST", "/__harness/answer", { Origin: "http://127.0.0.1:" + port }),
    200
  );
});
