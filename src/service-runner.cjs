"use strict";
// Starts one Tizen Web Service the way the TV does: requires its file,
// calls onStart(), then onRequest() for each app control. Stops it with
// onStop() on SIGTERM.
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
// The tizen object a Web Service sees: its own app, the request that
// called it (answered with replyResult), exit, and filesystem, held to the
// privileges the app's config.xml declares, as on the TV.
var service = {};
var privileges = (process.env.TV_HARNESS_PRIVILEGES || "").split(" ");
var packageId = process.env.TV_HARNESS_PACKAGE_ID || "";
var current = { request: 0, data: [] };

function webApiError(name, message) {
  var error = new Error(message);
  error.name = name;
  return error;
}

function later(callback, value) {
  if (typeof callback === "function") {
    setTimeout(function () {
      callback(value);
    }, 0);
  }
}

function sendReply(request, data) {
  // No harness to hear it (the service run on its own): nothing to answer.
  try {
    require("fs").writeSync(3, JSON.stringify({ request: request, data: data }) + "\n");
  } catch (_error) {
    return;
  }
}

var ROOTS = {
  "wgt-private": "/opt/usr/home/owner/apps_rw/" + packageId + "/data",
  "wgt-private-tmp": "/opt/usr/home/owner/apps_rw/" + packageId + "/tmp"
};

global.tizen = {
  ApplicationControl: function (operation, uri, mime, category, data) {
    this.operation = operation;
    this.uri = uri || null;
    this.mime = mime || null;
    this.category = category || null;
    this.data = data || [];
  },
  ApplicationControlData: function (key, value) {
    this.key = key;
    this.value = value;
  },
  application: {
    getCurrentApplication: function () {
      return {
        appInfo: { id: process.env.TV_HARNESS_APP_ID || "", packageId: packageId },
        getRequestedAppControl: function () {
          var request = current.request;
          return {
            appControl: {
              operation: "http://tizen.org/appcontrol/operation/service",
              data: current.data
            },
            replyResult: function (data) {
              sendReply(request, data || []);
            },
            replyFailure: function () {
              sendReply(request, null);
            }
          };
        },
        exit: function () {
          try {
            if (typeof service.onExit === "function") service.onExit();
          } finally {
            process.exit(0);
          }
        }
      };
    }
  },
  filesystem: {
    resolve: function (location, success, failure) {
      if (privileges.indexOf("http://tizen.org/privilege/filesystem.read") < 0)
        throw webApiError("SecurityError", "Permission denied");
      var parts = String(location).split("/");
      var root = ROOTS[parts[0]];
      if (!root) {
        later(failure, webApiError("NotFoundError", "No location " + location));
        return;
      }
      var full = [root].concat(parts.slice(1)).join("/");
      later(success, {
        fullPath: full,
        toURI: function () {
          return "file://" + full;
        }
      });
    }
  }
};

// Listening before the service starts: a stop that comes while it is
// still starting runs its onStop once it has.
process.on("SIGTERM", function () {
  try {
    if (typeof service.onStop === "function") service.onStop();
  } finally {
    process.exit(0);
  }
});
service = require(process.argv[2]);
if (typeof service.onStart === "function") service.onStart();
// Each request the harness hands in is one app control: onRequest, once
// the service has started. While the harness holds stdin open the service
// runs, as on the TV, until it exits itself or is stopped.
var waiting = "";
process.stdin.setEncoding("utf8");
process.stdin.on("data", function (chunk) {
  var lines = (waiting + chunk).split("\n");
  waiting = lines.pop();
  lines.forEach(function (line) {
    var message = JSON.parse(line);
    current = { request: message.request, data: message.data };
    if (typeof service.onRequest === "function") service.onRequest();
  });
});
