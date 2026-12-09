import { createReadStream, existsSync, statSync } from "node:fs";
import http from "node:http";
import path from "node:path";

const TYPES = {
  ".css": "text/css; charset=utf-8",
  ".html": "text/html; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".mjs": "application/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".svg": "image/svg+xml",
  ".webp": "image/webp",
  ".gif": "image/gif",
  ".woff": "font/woff",
  ".woff2": "font/woff2",
  ".ttf": "font/ttf",
  ".xml": "application/xml; charset=utf-8",
  ".wasm": "application/wasm"
};

// Serves the app's files like the TV's file:// root, plus the harness's own
// control routes under /__harness/.
// The window's page: the TV screen as a frame of the profile's size, scaled
// to fit the window and centered on black, as a TV letterboxes. The app in
// the frame sees exactly the TV's viewport.
export function screenPage({ width, height }, src) {
  return `<!doctype html>
<html><head><meta charset="utf-8"><title>TV</title><style>
html,body{margin:0;height:100%;background:#000;overflow:hidden}
iframe{position:absolute;left:50%;top:50%;width:${width}px;height:${height}px;border:0;transform-origin:0 0;background:#000}
</style></head><body>
<iframe id="tv" src="${src}" allow="autoplay; fullscreen; encrypted-media"></iframe>
<script>
(function () {
  var frame = document.getElementById("tv");
  var forced = null;
  function fit() {
    if (forced) {
      frame.style.left = "0";
      frame.style.top = "0";
      frame.style.transform = "none";
      return;
    }
    var scale = Math.min(innerWidth / ${width}, innerHeight / ${height});
    frame.style.left = "50%";
    frame.style.top = "50%";
    frame.style.transform =
      "translate(" + (-${width} * scale) / 2 + "px," + (-${height} * scale) / 2 + "px) scale(" + scale + ")";
  }
  addEventListener("resize", fit);
  // Keys belong to the TV: keep the focus in the frame.
  frame.addEventListener("load", function () {
    frame.focus();
    // The window shows the app's own title.
    try { document.title = frame.contentDocument.title || document.title; } catch (error) {}
  });
  addEventListener("mouseup", function () { setTimeout(function () { frame.focus(); }); });
  addEventListener("keydown", function () { frame.focus(); }, true);
  // Screenshots at TV resolution show the frame unscaled for a moment.
  window.__tvScreen = { unscaled: function (on) { forced = on ? 1 : null; fit(); } };
  fit();
})();
</script></body></html>`;
}

// A request the harness cannot read (a malformed path, a control body
// that is not JSON) is refused; thrown, it would stop the harness.
function badRequest(response) {
  response.writeHead(400);
  response.end();
}

// The harness listens on 127.0.0.1 only, but a website whose name resolves there (DNS rebinding)
// can still reach it: such a request names the website's host, and its page sends its own Origin.
const LOCAL = /^(127\.0\.0\.1|localhost)(:\d+)?$/;

function foreign(request) {
  const host = request.headers.host || "";
  if (!LOCAL.test(host)) return true;
  const origin = request.headers.origin;
  return origin !== undefined && origin !== `http://${host}`;
}

export function createServer({ app, screen, onControl }) {
  return http.createServer((request, response) => {
    if (foreign(request)) {
      response.writeHead(403);
      response.end();
      return;
    }
    const url = new URL(request.url, "http://localhost");
    if (url.pathname.startsWith("/__harness/") && request.method === "POST") {
      let body = "";
      request.on("data", (chunk) => (body += chunk));
      request.on("end", () => {
        let parsed;
        try {
          parsed = JSON.parse(body || "{}");
        } catch {
          return badRequest(response);
        }
        // An answer may take a while (a service's reply).
        Promise.resolve(onControl(url.pathname.slice("/__harness/".length), parsed)).then(
          (answer) => {
            response.writeHead(200, { "Content-Type": "application/json" });
            response.end(JSON.stringify(answer ?? {}));
          }
        );
      });
      return;
    }
    if (url.pathname === "/__harness/screen") {
      response.writeHead(200, { "Content-Type": TYPES[".html"] });
      response.end(screenPage(screen, `/${app.start}`));
      return;
    }
    // The page the window opens on, at the app's origin, before the app.
    if (url.pathname === "/__harness/blank") {
      response.writeHead(200, { "Content-Type": TYPES[".html"] });
      response.end('<!doctype html><body style="background:#000"></body>');
      return;
    }
    // The TV injects webapis itself; the page shim already defined it.
    if (url.pathname === "/$WEBAPIS/webapis/webapis.js") {
      response.writeHead(200, { "Content-Type": TYPES[".js"] });
      response.end("/* webapis comes from the TV harness */\n");
      return;
    }
    let name;
    try {
      name = decodeURIComponent(url.pathname);
    } catch {
      return badRequest(response);
    }
    const file = path.join(app.dir, path.normalize(name));
    if (!file.startsWith(app.dir) || !existsSync(file) || !statSync(file).isFile()) {
      response.writeHead(404);
      response.end();
      return;
    }
    response.writeHead(200, {
      "Content-Type": TYPES[path.extname(file).toLowerCase()] || "application/octet-stream",
      "Cache-Control": "no-store"
    });
    createReadStream(file).pipe(response);
  });
}
