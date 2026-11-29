"use strict";
// Benchmark service: GET /run on :2790 runs the Node side (CPU like the
// Plugin Service's scrapers, network like their fetches) and answers JSON.
var http = require("http"),
  https = require("https"),
  os = require("os");
var Compute = require(__dirname + "/../compute.js");
var BASE = "";
function now() {
  return Number(process.hrtime.bigint()) / 1e6;
}
function get(url, redirects, cb) {
  var t0 = now(),
    mod = url.indexOf("https:") === 0 ? https : http;
  var req = mod.get(url, { headers: { "User-Agent": "bench" } }, function (res) {
    var ttfb = now() - t0;
    if (res.statusCode >= 300 && res.statusCode < 400 && res.headers.location && redirects > 0) {
      res.resume();
      return get(res.headers.location, redirects - 1, function (e, r) {
        if (r) r.redirectMs = ttfb;
        cb(e, r);
      });
    }
    var bytes = 0;
    res.on("data", function (d) {
      bytes += d.length;
    });
    res.on("end", function () {
      cb(null, {
        status: res.statusCode,
        ttfb: Math.round(ttfb),
        ms: Math.round(now() - t0),
        bytes: bytes
      });
    });
  });
  req.setTimeout(30000, function () {
    req.destroy(new Error("timeout"));
  });
  req.on("error", function (e) {
    cb(e);
  });
}
function seq(tasks, done) {
  var out = [];
  (function next(i) {
    if (i >= tasks.length) return done(out);
    tasks[i](function (r) {
      out.push(r);
      next(i + 1);
    });
  })(0);
}
function measure(url) {
  return function (cb) {
    get(url, 3, function (e, r) {
      cb(
        e
          ? { url: url, error: String(e.message) }
          : Object.assign({ url: url.replace(/\?.*/, "") }, r)
      );
    });
  };
}
function run(cb) {
  var res = {
    node: process.version,
    cpus: os.cpus().length,
    cpuModel: (os.cpus()[0] || {}).model,
    freeMemMB: Math.round(os.freemem() / 1048576),
    totalMemMB: Math.round(os.totalmem() / 1048576)
  };
  res.compute = Compute.run(5);
  var hosts = [
    "https://api.github.com/",
    "https://image.tmdb.org/t/p/w92/wwemzKWzjKYJFfCeiB57q3r4Bcm.png",
    "https://v3-cinemeta.strem.io/manifest.json",
    "https://www.google.com/generate_204"
  ];
  var tasks = [measure(BASE + "/big.bin?d=" + Date.now())];
  hosts.forEach(function (h) {
    tasks.push(measure(h));
    tasks.push(measure(h));
  });
  tasks.push(
    measure(
      "https://github.com/voidnpe/NuvioTVSmart/releases/download/1.5.108/NuvioTV-Tizen-1.5.108.wgt"
    )
  );
  seq(tasks, function (out) {
    var lan = out[0];
    res.lanMbps = lan.bytes ? Math.round((lan.bytes * 8) / (lan.ms - lan.ttfb) / 1000) : lan.error;
    res.hosts = out.slice(1, 1 + hosts.length * 2);
    var cdn = out[out.length - 1];
    res.internetMbps = cdn.bytes
      ? Math.round((cdn.bytes * 8) / (cdn.ms - cdn.ttfb) / 1000)
      : cdn.error;
    res.internet = cdn;
    cb(res);
  });
}
var server = null;
function handle(req, res) {
  res.setHeader("Access-Control-Allow-Origin", "*");
  var base = /[?&]base=([^&]+)/.exec(req.url);
  if (base) BASE = decodeURIComponent(base[1]);
  if (req.url.indexOf("/run") === 0)
    return run(function (r) {
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(JSON.stringify(r, null, 1));
    });
  res.writeHead(200);
  res.end("ok");
}
module.exports.onStart = function () {
  if (server) return;
  server = http.createServer(handle);
  server.listen(2790);
};
if (require.main === module) {
  module.exports.onStart();
}
