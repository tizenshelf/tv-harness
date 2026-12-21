---
name: find-a-slow-screen
description: Use when a Samsung TV app feels slow or stutters, when a change must be compared before and after, or when a number for key response, frames or paint work is needed.
---

# Find a slow screen

1. Bring the app to the screen with the keys that a person presses. Look at a picture to be sure.
2. Measure the keys that feel slow: `perf "ArrowDown*10"` (MCP: `measure_keys`). Do it three times, with
   the profile `tizen-9`: the older ones run at full speed. Nothing else heavy may run on the computer
   meanwhile. An `Enter` in the keys needs `expect`, as for a key press.
3. Read in this order:
   - `response`: key to screen. Above 100 ms a person sees it.
   - `longTasks`: the main thread was busy. Run again with `--profile out.cpuprofile` (MCP: `busiest`);
     `busiest` names the functions, with file and line.
   - `perKey.layouts` and `styleRecalcs`: more than a few for each key means that the code reads a
     size after it wrote a style.
   - `frames.over34`: frames that were missed.
4. Paint work needs its own run with `--render`: tiles for each key, new layers, and animations that
   the main thread must run. Only `transform` and `opacity` animate without it.
5. Ask if the slow thing must exist in this form. Removing it is better than scheduling it.
6. Change one thing. Measure in the same way. Report both sets of numbers, with the profile.

The harness slows the main thread, not the drawing. An effect that only costs drawing (shadows, blur,
large layers) can look good here and stutter on a TV.
