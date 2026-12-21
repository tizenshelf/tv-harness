// The TV side of the page: the tizen and webapis objects a Samsung TV gives a
// web app, remote control keys and AVPlay. Runs before the app's own scripts.
// window.__TV_HARNESS__ is set by the harness: { profile, app, control }.
(function installTv() {
  "use strict";
  var harness = window.__TV_HARNESS__;
  // The harness's own pages (the window's screen) are not the TV app.
  if (location.pathname.indexOf("/__harness/") === 0) return;
  var profile = harness.profile;
  var app = harness.app;

  // The TV's CPU cores and memory as the page reads them: apps size worker
  // pools and pick their performance paths from these.
  if (profile.hardware) {
    [
      ["hardwareConcurrency", profile.hardware.cores],
      ["deviceMemory", profile.hardware.deviceMemoryGB]
    ].forEach(function (entry) {
      if (entry[1] == null) return;
      Object.defineProperty(Navigator.prototype, entry[0], {
        configurable: true,
        get: function () {
          return entry[1];
        }
      });
    });
  }

  // An older TV's browser lacks newer APIs. The profile names them ("Object.values",
  // "String.prototype.padStart", a global as "createImageBitmap") and they are taken away before
  // the app runs, so a page that leans on one fails here as it does on that TV.
  (profile.missing || []).forEach(function (name) {
    var parts = name.split(".");
    var owner = window;
    for (var i = 0; i < parts.length - 1 && owner; i += 1) owner = owner[parts[i]];
    if (owner) delete owner[parts[parts.length - 1]];
  });

  function control(action, body) {
    return fetch(harness.control + "/" + action, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {})
    }).then(function (response) {
      return response.json();
    });
  }

  // Synchronous, as tizen.filesystem.openFile is on the TV.
  function readPrivate(location) {
    try {
      var request = new XMLHttpRequest();
      request.open("POST", harness.control + "/file-read", false);
      request.setRequestHeader("Content-Type", "application/json");
      request.send(JSON.stringify({ path: String(location) }));
      var text = JSON.parse(request.responseText).text;
      return typeof text === "string" ? text : null;
    } catch (_error) {
      return null;
    }
  }

  function later(callback, value) {
    if (typeof callback === "function") {
      setTimeout(function () {
        callback(value);
      }, 0);
    }
  }

  function webApiError(name, message) {
    var error = new Error(message);
    error.name = name;
    return error;
  }

  // Remote keys: what a Samsung remote sends, and the laptop keys for them.
  var KEYS = {
    ArrowLeft: 37,
    ArrowUp: 38,
    ArrowRight: 39,
    ArrowDown: 40,
    Enter: 13,
    Back: 10009,
    MediaPlayPause: 10252,
    MediaPlay: 415,
    MediaPause: 19,
    MediaStop: 413,
    MediaFastForward: 417,
    MediaRewind: 412,
    MediaTrackNext: 10233,
    MediaTrackPrevious: 10232,
    ColorF0Red: 403,
    ColorF1Green: 404,
    ColorF2Yellow: 405,
    ColorF3Blue: 406,
    ChannelUp: 427,
    ChannelDown: 428,
    Info: 457,
    Exit: 10182
  };
  for (var digit = 0; digit <= 9; digit += 1) KEYS[String(digit)] = 48 + digit;
  var LAPTOP_KEYS = {
    Escape: "Back",
    Backspace: "Back",
    " ": "MediaPlayPause",
    r: "ColorF0Red",
    g: "ColorF1Green",
    y: "ColorF2Yellow",
    b: "ColorF3Blue",
    i: "Info",
    PageUp: "ChannelUp",
    PageDown: "ChannelDown",
    ".": "MediaFastForward",
    ",": "MediaRewind"
  };

  function editing(target) {
    var tag = target.tagName;
    return tag === "INPUT" || tag === "TEXTAREA" || target.isContentEditable;
  }

  // A key event as the TV sends it: the TV's key code on keydown/keyup.
  function tvKeyEvent(type, name, source) {
    var event = new KeyboardEvent(type, {
      key: name,
      code: source ? source.code : name,
      bubbles: true,
      cancelable: true,
      repeat: source ? source.repeat : false
    });
    Object.defineProperty(event, "keyCode", { value: KEYS[name] });
    Object.defineProperty(event, "which", { value: KEYS[name] });
    Object.defineProperty(event, "__tvHarness", { value: true });
    return event;
  }

  function translate(event) {
    if (event.__tvHarness) return;
    var name = LAPTOP_KEYS[event.key];
    if (!name || editing(event.target)) return;
    event.stopImmediatePropagation();
    event.preventDefault();
    event.target.dispatchEvent(tvKeyEvent(event.type, name, event));
  }
  window.addEventListener("keydown", translate, true);
  window.addEventListener("keyup", translate, true);
  // For agents and the CLI: window.__tvKey("Back").
  window.__tvKey = function (name) {
    if (!Object.prototype.hasOwnProperty.call(KEYS, name))
      throw new Error('Unknown remote key "' + name + '". Keys: ' + Object.keys(KEYS).join(", "));
    var target = document.activeElement || document;
    target.dispatchEvent(tvKeyEvent("keydown", name));
    target.dispatchEvent(tvKeyEvent("keyup", name));
  };

  function ApplicationControl(operation, uri, mime, category, data) {
    this.operation = operation;
    this.uri = uri || null;
    this.mime = mime || null;
    this.category = category || null;
    this.data = data || [];
  }

  // As the TV: another app the TV has (the profile's "installed") comes to
  // the front, and this page goes to the background behind it.
  function launchInstalled(appId, success) {
    control("app-launch", { id: appId });
    later(success);
    later(function () {
      Object.defineProperty(document, "hidden", { configurable: true, value: true });
      Object.defineProperty(document, "visibilityState", { configurable: true, value: "hidden" });
      document.dispatchEvent(new Event("visibilitychange"));
    });
  }

  // As the TV: success once the service is asked, then its reply (if the
  // caller wants one), no sooner than the TV hands it over.
  function launchApp(appId, success, failure, data, reply) {
    if ((profile.installed || []).indexOf(appId) >= 0) {
      launchInstalled(appId, success);
      return;
    }
    if (app.services.indexOf(appId) < 0) {
      later(failure, webApiError("NotFoundError", "No application " + appId));
      return;
    }
    control("service-start", { id: appId, data: data || [] }).then(
      function (started) {
        later(success);
        if (!reply) return;
        control("service-reply", { request: started.request }).then(function (answer) {
          if (answer.data) later(reply.onsuccess, answer.data);
          else later(reply.onfailure);
        });
      },
      function (error) {
        later(failure, webApiError("UnknownError", String(error)));
      }
    );
  }

  // Without filesystem.read in its config.xml, the TV refuses an app every file.
  function mayRead() {
    if (app.privileges.indexOf("http://tizen.org/privilege/filesystem.read") < 0)
      throw webApiError("SecurityError", "Permission denied");
  }

  var currentApplication = {
    appInfo: {
      id: app.appId,
      name: app.appId,
      packageId: app.packageId,
      version: app.version
    },
    contextId: "1",
    exit: function () {
      control("app-exit");
      document.documentElement.innerHTML =
        '<body style="background:#000;color:#888;font:32px sans-serif;display:flex;' +
        'align-items:center;justify-content:center;height:100vh;margin:0">' +
        "The app exited. Reload to open it again.</body>";
    },
    hide: function () {
      control("app-hide");
    },
    getRequestedAppControl: function () {
      return {
        appControl: new ApplicationControl("http://tizen.org/appcontrol/operation/default")
      };
    }
  };

  window.tizen = {
    ApplicationControl: ApplicationControl,
    ApplicationControlData: function (key, value) {
      this.key = key;
      this.value = value;
    },
    application: {
      getCurrentApplication: function () {
        return currentApplication;
      },
      launch: function (appId, success, failure) {
        launchApp(appId, success, failure);
      },
      launchAppControl: function (appControl, appId, success, failure, reply) {
        launchApp(appId, success, failure, appControl && appControl.data, reply);
      },
      getAppInfo: function (appId) {
        return appId && appId !== app.appId ? null : currentApplication.appInfo;
      }
    },
    tvinputdevice: {
      getSupportedKeys: function () {
        return Object.keys(KEYS).map(function (name) {
          return { name: name, code: KEYS[name] };
        });
      },
      getKey: function (name) {
        return KEYS[name] ? { name: name, code: KEYS[name] } : null;
      },
      registerKey: function () {},
      unregisterKey: function () {},
      registerKeyBatch: function (names, success) {
        later(success);
      },
      unregisterKeyBatch: function (names, success) {
        later(success);
      }
    },
    // Read-only, the app's private folder ("wgt-private"), which the
    // harness keeps with the profile (owner-home.mjs) where the app's Web
    // Services write it.
    filesystem: {
      openFile: function (location, mode) {
        mayRead();
        if (mode !== "r") throw webApiError("NotSupportedError", "The harness only reads files");
        var text = readPrivate(location);
        if (text == null) throw webApiError("NotFoundError", "No file " + location);
        return {
          readString: function () {
            return text;
          },
          close: function () {}
        };
      },
      resolve: function (location, success, error) {
        mayRead();
        var text = readPrivate(location);
        if (text == null) {
          later(error, webApiError("NotFoundError", "No file " + location));
          return;
        }
        later(success, {
          readAsText: function (onText) {
            later(onText, text);
          }
        });
      }
    },
    systeminfo: {
      getCapability: function (key) {
        if (key === "http://tizen.org/feature/screen.width") return profile.viewport.width;
        if (key === "http://tizen.org/feature/screen.height") return profile.viewport.height;
        if (key === "http://tizen.org/feature/platform.version") return profile.tizen;
        return null;
      },
      getPropertyValue: function (property, success, failure) {
        if (property === "BUILD") {
          later(success, {
            model: profile.model,
            manufacturer: "Samsung",
            buildVersion: profile.firmware
          });
        } else if (property === "DISPLAY") {
          later(success, {
            resolutionWidth: profile.viewport.width,
            resolutionHeight: profile.viewport.height
          });
        } else {
          later(failure, webApiError("NotSupportedError", property + " is not emulated"));
        }
      }
    }
  };

  // AVPlay: the TV plays media on a layer under the page; here a video
  // element under the page stands in for it.
  function createAvPlay() {
    var video = null;
    var state = "NONE";
    var listener = {};
    var timer = null;

    function emit(name, value) {
      if (typeof listener[name] === "function") listener[name](value);
    }

    function ensureVideo() {
      if (video) return video;
      video = document.createElement("video");
      video.setAttribute("data-tv-harness-avplay", "");
      video.style.cssText =
        "position:fixed;left:0;top:0;width:100vw;height:100vh;z-index:-1;background:#000;object-fit:contain";
      video.addEventListener("waiting", function () {
        emit("onbufferingstart");
      });
      video.addEventListener("playing", function () {
        emit("onbufferingcomplete");
      });
      video.addEventListener("ended", function () {
        emit("onstreamcompleted");
      });
      video.addEventListener("error", function () {
        emit("onerror", "PLAYER_ERROR_CONNECTION_FAILED");
      });
      (document.body || document.documentElement).appendChild(video);
      return video;
    }

    function ticking(on) {
      clearInterval(timer);
      timer = on
        ? setInterval(function () {
            emit("oncurrentplaytime", Math.round(video.currentTime * 1000));
          }, 500)
        : null;
    }

    return {
      open: function (url) {
        ensureVideo().src = url;
        state = "IDLE";
      },
      close: function () {
        ticking(false);
        if (video) {
          video.removeAttribute("src");
          video.load();
          video.remove();
          video = null;
        }
        state = "NONE";
      },
      prepare: function () {
        state = "READY";
      },
      prepareAsync: function (success, failure) {
        var media = ensureVideo();
        // One answer only: a stream that fails after it was prepared
        // reaches the listener's onerror, not this failure callback.
        var failed = function () {
          media.removeEventListener("loadedmetadata", done);
          later(failure, webApiError("PLAYER_ERROR_CONNECTION_FAILED", "Cannot open the stream"));
        };
        var done = function () {
          media.removeEventListener("error", failed);
          state = "READY";
          later(success);
        };
        if (media.readyState >= 1) {
          done();
          return;
        }
        media.addEventListener("loadedmetadata", done, { once: true });
        media.addEventListener("error", failed, { once: true });
      },
      play: function () {
        ensureVideo().play();
        state = "PLAYING";
        ticking(true);
      },
      pause: function () {
        if (video) video.pause();
        state = "PAUSED";
        ticking(false);
      },
      stop: function () {
        if (video) video.pause();
        state = "IDLE";
        ticking(false);
      },
      suspend: function () {
        if (video) video.pause();
      },
      restore: function () {},
      seekTo: function (ms, success) {
        ensureVideo().currentTime = ms / 1000;
        later(success);
      },
      jumpForward: function (ms, success) {
        ensureVideo().currentTime += ms / 1000;
        later(success);
      },
      jumpBackward: function (ms, success) {
        ensureVideo().currentTime = Math.max(0, ensureVideo().currentTime - ms / 1000);
        later(success);
      },
      getCurrentTime: function () {
        return video ? Math.round(video.currentTime * 1000) : 0;
      },
      getDuration: function () {
        return video && isFinite(video.duration) ? Math.round(video.duration * 1000) : 0;
      },
      getState: function () {
        return state;
      },
      setListener: function (value) {
        listener = value || {};
      },
      setDisplayRect: function (x, y, width, height) {
        var media = ensureVideo();
        var scale = window.innerWidth / profile.viewport.width;
        media.style.left = x * scale + "px";
        media.style.top = y * scale + "px";
        media.style.width = width * scale + "px";
        media.style.height = height * scale + "px";
      },
      setDisplayMethod: function () {},
      setSpeed: function (speed) {
        ensureVideo().playbackRate = speed;
      },
      getTotalTrackInfo: function () {
        return [];
      },
      getCurrentStreamInfo: function () {
        return [];
      },
      setSelectTrack: function () {},
      setStreamingProperty: function () {},
      getStreamingProperty: function () {
        return "";
      },
      setTimeoutForBuffering: function () {},
      setBufferingParam: function () {},
      setSilentSubtitle: function () {},
      setExternalSubtitlePath: function () {},
      setSubtitlePosition: function () {},
      setDrm: function () {}
    };
  }

  window.webapis = {
    avplay: createAvPlay(),
    productinfo: {
      getModel: function () {
        return profile.model;
      },
      getRealModel: function () {
        return profile.model;
      },
      getFirmware: function () {
        return profile.firmware;
      },
      getVersion: function () {
        return profile.tizen;
      },
      getDuid: function () {
        return "TVHARNESS" + profile.id.replace(/[^A-Za-z0-9]/g, "").toUpperCase();
      },
      isUdPanelSupported: function () {
        return true;
      }
    },
    network: {
      getIp: function () {
        return "127.0.0.1";
      },
      isConnectedToGateway: function () {
        return navigator.onLine;
      }
    },
    appcommon: {
      AppCommonScreenSaverState: { SCREEN_SAVER_OFF: 0, SCREEN_SAVER_ON: 1 },
      setScreenSaver: function (state, success) {
        later(success);
      },
      getVersion: function () {
        return profile.tizen;
      }
    }
  };
  window.webapis.avPlay = window.webapis.avplay;
})();
