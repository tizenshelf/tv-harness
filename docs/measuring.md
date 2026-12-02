# Measuring

Start the app with `run`, bring it to the screen you want to measure, then
measure from another terminal.

## What a key press feels like

```sh
node bin/tv-harness.mjs perf "ArrowDown*10,ArrowUp*10" --interval 500
node bin/tv-harness.mjs perf "ArrowDown*6" --profile down.cpuprofile
node bin/tv-harness.mjs marks
```

`perf` presses the keys from inside the app and reports what a person at the
TV feels:

- each key's time to the screen (to the second frame after it),
- frame pacing while the keys are pressed,
- long main-thread tasks,
- the renderer's own counters per key: style and layout passes and their
  cost, script time.

`--interval` sets the time between keys and `--settle` the wait after the
last one (ms). `--profile` also records a CPU profile (open it in DevTools)
and lists the functions that kept the main thread busiest. `marks` lists the
performance marks the app set, such as its startup stages.

## Raster, layers and animations

A TV that rasterizes in software stutters on work those frame figures cannot
see. `perf --render` also traces the compositor while the keys are pressed
and reports, per key:

- raster tiles (256x256, as on the TV) and the layers that own them,
- compositor layers created,
- CSS transitions or animations started on properties the compositor cannot
  run alone (anything but `transform` and `opacity`),
- Chromium's own count of the frames per vsync: complete, partial and
  dropped;
- the frames dropped at most 50 ms after a shown frame, as a share of the
  shown frames plus those;
- freezes of 4 or more dropped vsyncs in a row.

Tracing and following the layer tree cost the main thread time, so take
frame timing from a run without `--render`.

## Budgets

```sh
node bin/tv-harness.mjs perf --budget budgets/nuvio.json --screen details
```

`--budget` checks the `--render` figures against a screen's limits in a
budget file. It takes the screen's keys from the file when you give none. It
exits 1 when a figure is over a limit, so it can fail a build. Bring the app to that
screen first.

| Key                           | Limit                                   |
| ----------------------------- | --------------------------------------- |
| `rasterTilesPerKey`           | Raster tiles per key, at most.          |
| `layerBirthsPerKey`           | Compositor layers created per key.      |
| `mainThreadTransitionsPerKey` | Main-thread transitions per key.        |
| `longTaskMs`                  | Long main-thread tasks, whole run (ms). |
| `framesCompletePct`           | Complete frames, at least (%).          |

A screen can also set its `keys`, `interval` and `settle`.

[`budgets/nuvio.json`](../budgets/nuvio.json) holds Nuvio's: what each
screen does now, so a change that makes it worse fails. Home, Streams and
Player are set from Nuvio 1.5.303 with some room for run-to-run spread;
Details and Streams are tightened to 1.5.309's raster tiles (15 and 12 per
key). Measure Home after its rows have loaded, and Streams on a movie's list.
Measure Player over a playing stream with the controls hidden. Each key
shows the controls, and the 5 s interval lets them hide again.

## Record and replay the network

Runs differ when the network does. `run --record <name>` saves the app's
internet traffic. `run --replay <name>` serves it again. So you can compare
two builds on the same answers. Missing requests go to the network.

Only the internet is recorded, not the app's own files or Web Services. A
recording holds account data: it is kept with the private profile, readable
by its owner only, and never committed. Even replayed, response times vary
between runs; the style and layout passes per key are steadier.

## Calibration benchmark

[`bench/`](../bench) runs the same JavaScript, DOM, image and network work on
a TV and in the harness. So a profile's figures come from numbers, not
guesses. Its [README](../bench/README.md) has the steps.
