"use strict";
// Starts one Tizen Web Service the way the TV does: requires its file and
// calls onStart(). Stops it with onStop() on SIGTERM.
var service = require(process.argv[2]);
if (typeof service.onStart === "function") service.onStart();
process.on("SIGTERM", function () {
  try {
    if (typeof service.onStop === "function") service.onStop();
  } finally {
    process.exit(0);
  }
});
