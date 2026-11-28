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
export function createServer({ app, onControl }) {
  return http.createServer((request, response) => {
    const url = new URL(request.url, "http://localhost");
    if (url.pathname.startsWith("/__harness/") && request.method === "POST") {
      let body = "";
      request.on("data", (chunk) => (body += chunk));
      request.on("end", () => {
        const answer = onControl(
          url.pathname.slice("/__harness/".length),
          JSON.parse(body || "{}")
        );
        response.writeHead(200, { "Content-Type": "application/json" });
        response.end(JSON.stringify(answer ?? {}));
      });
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
    const file = path.join(app.dir, path.normalize(decodeURIComponent(url.pathname)));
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
