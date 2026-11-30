# tv-harness

Runs a Smart TV web app on a laptop the way a given TV runs it, so features
can be built and checked without the TV. The app opens in a window at TV
resolution; the TV's APIs, remote keys and Web Services are emulated.

## Use

```sh
npm install
node bin/tv-harness.mjs run --app path/to/App.wgt --profile tizen-9
```

In the window: arrow keys, Enter, Escape or Backspace for Back, Space for
Play/Pause, r g y b for the color keys, i for Info, PageUp/PageDown for
Channel.

From another terminal, or an agent:

```sh
node bin/tv-harness.mjs shot screen.png       # screenshot at TV resolution
node bin/tv-harness.mjs key ArrowDown 3       # remote key presses
node bin/tv-harness.mjs eval "location.href"  # JavaScript in the app
```

The window can be resized freely: the app runs in a frame of the TV's screen
size (1920x1080), scaled to fit the window and centered on black bars, so the
app always sees exactly the TV's viewport. A normal window keeps the TV's
16:9 shape (after a resize its height follows its width), so there are no
bars; a maximized or fullscreen window on a screen of another shape shows
thin black bars, as a TV picture would. `--scale` sets the window's first size (0.5: half the TV
screen), `--headless` runs without a window, `--reset-storage` reloads the
profile's saved app storage.

Several harnesses can run side by side, each with its own window, session,
page port, CDP port and browser data: `--instance two --port 4181 --cdp-port
9334`, then `shot`, `key` and `eval` with `--instance two`. The app's own Web
Service ports are fixed in the app, so instances running the same app share
its services, and different builds of one app cannot run at the same time.

## Performance

A profile's `performance` block makes the harness about as slow as its TV,
so stutters and slow paths show on the laptop too:

- `cpuSlowdown`: the app page's main thread, through CDP CPU throttling;
  `startupCpuSlowdown` instead for the first `startupMs` after the app loads.
- `browserCpuPercent` with `chromiumArgs` `--disable-gpu`,
  `--num-raster-threads=1`: the whole browser under a CPU quota (systemd user
  scope), so painting and rasterizing cost what they cost on the TV instead of
  running on the laptop's GPU.
- `networkMbps`: the page's bandwidth (TV Ethernet ports are 100 Mbit/s).
- `jsHeapMB`: the page's JavaScript heap limit.
- `serviceCpuPercent`: Web Services under a CPU quota.

`--full-speed` turns it off. Run at `--scale 1` when frame pacing matters: a
smaller window rasterizes fewer pixels than the TV does.

The `tizen-9` figures were measured on a QN90C (Tizen 9, 4-core ARMv7,
1.7 GB RAM) with `bench/`, first against the harness at 5x and 80 % of a core:

| Benchmark                                  | TV          | Harness     |
| ------------------------------------------ | ----------- | ----------- |
| JavaScript work, page (objects, regex)     | 368, 143 ms | 432, 145 ms |
| JavaScript work, service (objects, regex)  | 419, 133 ms | 460, 129 ms |
| Scroll with focus moves, frames over 20 ms | 70 %        | 58 %        |
| Same without card shadows                  | 10 %        | 29 %        |
| Build 400 cards, 200 forced reflows        | 190, 213 ms | 121, 99 ms  |
| Image decode, poster and backdrop          | 15, 33 ms   | 9, 20 ms    |
| Download                                   | 89 Mbit/s   | 79 Mbit/s   |

The figures were then tuned against Nuvio itself, the same build on the TV
and in the harness, in its reduced-effects mode, with the same key
presses (`perf` on the harness, the same measurement on the TV over
DevTools):

| Nuvio 1.5.108                           | TV        | Harness  |
| --------------------------------------- | --------- | -------- |
| Script bundle evaluated (ms after load) | 1590-1827 | 1739     |
| First screen (profile picker)           | 2586      | 2361     |
| Down on Home: time to screen p50        | 44 ms     | 41-50 ms |
| Down: frames over 20 ms                 | 35 %      | 22-25 %  |
| Down: style passes per key              | 9.0       | 6.5-7.1  |
| Up on Home: time to screen p50          | 31 ms     | 26-33 ms |
| Full garbage collections in 20 s        | 5         | 2-3      |

A TV compiles a fresh script bundle relatively slower than it runs the
app, hence `startupCpuSlowdown` for `startupMs` after each load of the
app. Below about one core for the whole browser the page's main thread
starves (key times double), so `browserCpuPercent` stays at 120. Frame
pacing under heavy painting (the benchmark's blurred shadows) is milder
than on the TV at these settings, and the TV collects garbage more often.
Without systemd the quotas are skipped (the run says so).

## Measuring

```sh
node bin/tv-harness.mjs perf "ArrowDown*10,ArrowUp*10" --interval 500
node bin/tv-harness.mjs perf "ArrowDown*6" --profile down.cpuprofile
node bin/tv-harness.mjs marks
```

`perf` presses the keys from inside the app and reports what a person at
the TV feels: each key's time to the screen (to the second frame after it),
frame pacing while the keys are pressed, long main-thread tasks, and the
renderer's own counters per key (style and layout passes and their cost,
script time). `--profile` also records a CPU profile (open it in DevTools)
and lists the functions that kept the main thread busiest. `marks` lists
the performance marks the app set (startup stages, for example).

A TV that rasterizes in software stutters on work those frame figures cannot
see. `perf --render` also traces the compositor while the keys are pressed
and reports, per key: raster tiles (256x256, as on the TV) and the layers
that own them, compositor layers created, and CSS transitions or animations
started on properties the compositor cannot run alone (anything but
`transform` and `opacity`); plus Chromium's own account of the frames per
vsync (complete, partial, dropped; frames dropped at most 50 ms after a
shown one, as a share of shown plus those; freezes of 4 or more dropped
vsyncs in a row). Tracing and following the layer tree cost the
main thread time, so take frame timing from a run without `--render`.

```sh
node bin/tv-harness.mjs perf --budget budgets/nuvio.json --screen details
```

`--budget` checks those figures against a screen's limits in a budget file
(`rasterTilesPerKey`, `layerBirthsPerKey`, `mainThreadTransitionsPerKey`,
`longTaskMs` for the whole run, and `framesCompletePct` as a minimum),
takes the screen's keys from it when none are given, and exits 1 when a
limit is exceeded. Bring the app to that screen first. `budgets/nuvio.json`
holds Nuvio's: what the screen does now, so a change that makes it worse
fails. Home, Streams and Player are set from Nuvio 1.5.303 with some room
for run-to-run spread, and Details and Streams tightened to 1.5.309's
raster tiles (15 and 12 per key): Home after its rows have loaded, Streams on a
movie's list, Player over a playing stream with the controls hidden (each
key shows them, the 5 s interval lets them hide again).

Runs differ when the network does: `run --record <name>` saves the app's
internet traffic and `run --replay <name>` serves it again, so two builds
can be compared on the same answers (missing requests go to the network).
Only the internet is recorded, not the app's own files or Web Services. A
recording holds account data: it is kept with the private profile,
readable by its owner only, and never committed. Even replayed, response
times vary between runs; the style and layout passes per key are steadier.

## What a profile emulates

- The TV's browser: user agent, 1920x1080 viewport, language.
- `tizen.application` (launch, app controls, the current application),
  `tizen.tvinputdevice`, `tizen.systeminfo`.
- `webapis.productinfo`, `webapis.network`, `webapis.appcommon` and AVPlay,
  played by a video element under the page as the TV plays it under the web
  layer.
- Remote control key codes.
- Web Services from `config.xml`, started when the app launches them, on the
  Node.js version of the TV (through Volta when it is installed).
- No CORS, as for a TV app allowed to reach any origin.
- The TV's `/home/owner`, kept with the profile: Web Services read and write
  `/home/owner/...` (and `/opt/usr/home/owner/...`) there, including the
  shared folder apps hand files through and the app's private data folder,
  which the page reads as `tizen.filesystem`'s `wgt-private` (read-only).

Built-in profiles are in `profiles/`. A private profile lives outside the
repository in `~/.local/share/tv-harness/profiles/<id>/profile.json` and can
extend a built-in one (`"extends": "tizen-9"`) and bring an app's saved
storage (`"apps": { "nuvio": { "storage": "storage.json" } }`), which is
loaded into a fresh browser profile. Its browser data stays in the same
folder between runs, like the app's data on a TV.

A private profile can name its own browser build (`"browser":
"~/.cache/tv-harness/chromium-120.0.6099.5/chrome-linux64/chrome"`), for
example the TV's Chromium version from Chrome for Testing, instead of the
one Playwright bundles. Run such a profile with `--headless` when the
laptop's display is not 60 Hz: in a window frames follow the display's
refresh rate (144 Hz here, 7 ms per frame), headless they come at 60 Hz as on
the TV. Headless composites in software on the laptop, where the TV uses its
GPU.

Per-thread speed comes from three knobs, calibrated against TV traces of the
same keys: `cpuSlowdown` (the page's main thread, DevTools CPU throttling),
`--slow-down-raster-scale-factor=N` in `chromiumArgs` (each tile is
rastered N times) and `browserCpuPercent` (the whole browser). The
compositor thread has no knob of its own and runs faster than on the TV.

A private profile can also keep hosts read-only (`"readOnlyHosts":
["api.example.com"]`): requests that would change something there (anything
but GET, HEAD and OPTIONS) are refused and logged, so trying features with a
real account's mirrored storage never changes the account. Refused requests
fail like a lost connection, so the app never takes an invented answer for
data. POSTs that only read (`"readOnlyReadPaths": ["/rest/v1/rpc/sync_pull_"]`)
pass. `--writes` lets everything through.

## Not emulated yet

- sdbd and the package manager (installing, updating, launching apps).
- `/home/owner/share` for Web Services.
- AVPlay tracks, DRM and streaming properties.
