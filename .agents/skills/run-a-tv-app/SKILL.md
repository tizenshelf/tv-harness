---
name: run-a-tv-app
description: Use when a Samsung TV app (.wgt or an unpacked folder) must be run, looked at or driven with the remote on a computer, or when a change to such an app must be checked.
---

# Run a TV app

1. Start it. MCP: `start_app`. Commands: `run --app <path> --headless --instance <name> --port 0
--cdp-port 0` in the background; it is ready when it prints `<app> on <TV> at <address>`.
2. Take a picture and look at it. Black after a second picture: read why. MCP: `tv_log`. Commands: run
   with `--verbose` and read its output.
3. Press one key, then read the focus: it is the state. MCP: `press_key` with `read`, in one call.
   Commands: `key ArrowDown`, then `eval`. Read `document.activeElement.id`, or the class that the app puts
   on the focused element. Take a picture when the question is how it looks.
4. Send `Enter` only with `expect`: a CSS selector that matches only while the right element has the
   focus. When it refuses, the focus is elsewhere. Find out where; do not choose a wider selector.
5. Try the edges: Back on each screen, the last item of each row, a fast row of presses.
6. Check an old TV with the profile `tizen-3.0`. It takes functions away, but newer syntax, CSS and
   `Object.entries` still work, so a pass is not a proof: use the skill test-on-tizen-versions.
7. Stop it.

"Another harness runs ...": the services of an app have fixed ports, so one app runs once on a computer.
Ask whose it is. Do not stop a harness that you did not start.

Not in the harness: installing apps, protected video, and how smooth a real TV draws. Say so when the
question needs one of them.
