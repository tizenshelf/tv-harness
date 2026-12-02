"use strict";
// Starts one Tizen Web Service the way the TV does: requires its file and
// calls onStart(). Stops it with onStop() on SIGTERM.
// The TV's /home/owner lives in a folder of the profile (owner-home.mjs):
// paths under it, as the TV spells them, are mapped there.
var home = process.env.TV_HARNESS_OWNER_HOME;
if (home) {
  var fs = require("fs");
  var PREFIXES = ["/opt/usr/home/owner/", "/home/owner/"];
  var mapPath = function (value) {
    if (typeof value !== "string") return value;
    for (var i = 0; i < PREFIXES.length; i += 1) {
      if (value.indexOf(PREFIXES[i]) === 0) return home + "/" + value.slice(PREFIXES[i].length);
      if (value === PREFIXES[i].slice(0, -1)) return home;
    }
    return value;
  };
  var twoPaths = {
    rename: 1,
    renameSync: 1,
    copyFile: 1,
    copyFileSync: 1,
    link: 1,
    linkSync: 1,
    symlink: 1,
    symlinkSync: 1
  };
  Object.keys(fs).forEach(function (name) {
    var original = fs[name];
    if (typeof original !== "function" || /^[A-Z]/.test(name) || name === "watch") return;
    fs[name] = function () {
      var args = Array.prototype.slice.call(arguments);
      args[0] = mapPath(args[0]);
      if (twoPaths[name]) args[1] = mapPath(args[1]);
      return original.apply(fs, args);
    };
  });
}
// The TV runs a service's .js files as CommonJS, whatever a package.json
// around the app says (an app kept in an ES module project would
// otherwise fail to start).
var Module = require("module");
var readFileSync = require("fs").readFileSync;
Module._extensions[".js"] = function (module, filename) {
  module._compile(readFileSync(filename, "utf8").replace(/^\uFEFF/, ""), filename);
};
// Listening before the service starts: a stop that comes while it is
// still starting runs its onStop once it has.
var service = {};
process.on("SIGTERM", function () {
  try {
    if (typeof service.onStop === "function") service.onStop();
  } finally {
    process.exit(0);
  }
});
service = require(process.argv[2]);
if (typeof service.onStart === "function") service.onStart();
