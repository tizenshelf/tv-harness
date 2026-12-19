---
name: run-a-tv-app
description: Use when a Samsung TV app (.wgt or an unpacked folder) must be run, looked at or driven with the remote on a computer, or when a change to such an app must be checked.
---

# Run a TV app

1. Start it. MCP: `start_app`. Commands: `run --app <path> --headless --instance <name> --port 0
--cdp-port 0` in the background; it is ready when it prints `<app> on <TV> at <address>`.
2. Take a picture and look at it. A black picture is an app that did not start: run with `--verbose`
   and read what the page logs.
3. Press one key, then look again. The focus is the state: read it with
   `document.activeElement`, or with the class that the app puts on the focused element.
4. Send `Enter` only with `expect`: a CSS selector that matches only while the right element has the
   focus. When it refuses, the focus is elsewhere. Find out where; do not choose a wider selector.
5. Try the edges: Back on each screen, the last item of each row, a fast row of presses.
6. Check an old TV with the profile `tizen-3.0`. It takes functions away, but newer syntax still
   runs, so a pass does not prove that the syntax works there.
7. Stop it.

Not in the harness: installing apps, protected video, and how smooth a real TV draws. Say so when the
question needs one of them.
