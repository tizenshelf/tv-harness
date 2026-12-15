# Profiles

A profile describes one TV: its browser, its APIs, its speed. Pick one with
`run --profile <id>`; `tv-harness profiles` lists them.

## Built-in profiles

| Profile     | TV                         | Browser      | Web Services' Node.js |
| ----------- | -------------------------- | ------------ | --------------------- |
| `tizen-9`   | Tizen 9.0 TV               | Chromium 120 | 18.18.2               |
| `tizen-5.5` | Samsung 2020 TV, Tizen 5.5 | Chromium 69  | 4.4.3                 |
| `tizen-3.0` | Samsung 2017 TV, Tizen 3.0 | Chromium 47  | 4.4.3                 |

They live in [`profiles/`](../profiles). Only `tizen-9` has performance
figures; `tizen-5.5` and `tizen-3.0` run at full speed.

The harness runs one modern Chromium for every profile. A profile's `missing`
list names the APIs its TV's browser lacks (`Object.values`,
`String.prototype.padStart`, a global as `createImageBitmap`); they are
removed before the app's scripts run, so a page that needs one fails as on
that TV. `tizen-3.0` lists what Chromium 47 does not have. Syntax and CSS are
not emulated: a newer syntax still runs. `globalThis` and `Object.entries`
stay, as the browser driver needs them in the page.

## What a profile emulates

- The TV's browser: user agent, 1920x1080 viewport, language.
- `tizen.application` (launch, app controls, the current application),
  `tizen.tvinputdevice`, `tizen.systeminfo`.
- `webapis.productinfo`, `webapis.network`, `webapis.appcommon` and AVPlay,
  played by a video element under the page as the TV plays it under the web
  layer.
- Remote control key codes.
- Web Services from `config.xml`. They start when the app launches them, on
  the Node.js version of the TV (through Volta, when it is installed). Each
  app control reaches the service's `onRequest`; its `replyResult` reaches the
  page 2 s after the request when the request started the service, 1 s when it
  already ran, as on the TV. `TV_HARNESS_SERVICE_REPLY_MS` sets other times
  (`cold,warm`, or one number; `0` for none). A service runs until it calls
  `exit()` or the harness stops; `POST /__harness/services` lists the ones
  that run.
- Privileges from `config.xml`: without `filesystem.read`, the page's and the
  services' `tizen.filesystem` throws `SecurityError` ("Permission denied"),
  as the TV does.
- The `<access>` rules from `config.xml`: the app reaches only the origins
  they allow, as on the TV. No rule refuses every origin but the app's own,
  `origin="*"` allows all, an origin allows its scheme, host and port, and
  `subdomains="true"` the hosts under it. What they allow is not held to CORS.
- The TV's `/home/owner`, kept with the profile. Web Services read and write
  `/home/owner/...` (and `/opt/usr/home/owner/...`) there. This includes the
  shared folder that apps use to pass files, and the app's private data
  folder. The page reads that folder as `tizen.filesystem`'s `wgt-private`
  (read-only).
- Other apps on the TV: a profile's `installed` list names their app IDs
  (`"installed": ["TizenShelf.App"]`). Launching one succeeds, the harness
  logs `<id> in front`, and the page goes to the background:
  `document.hidden` becomes true and `visibilitychange` fires, as on the TV.
  The other app itself does not run.

Not emulated yet:

- sdbd and the package manager (installing, updating, launching apps).
- AVPlay tracks, DRM and streaming properties.

## Private profiles

A private profile lives outside the repository, in
`~/.local/share/tv-harness/profiles/<id>/profile.json`. It can extend a
built-in one and bring an app's saved storage, which is loaded into a fresh
browser profile:

```json
{
  "id": "my-tv",
  "extends": "tizen-9",
  "apps": { "nuvio": { "storage": "storage.json" } }
}
```

Its browser data stays in the same folder between runs, like the app's data
on a TV. `--reset-storage` loads the saved storage again, and
`--storage-app` picks which app's storage to load (default `nuvio`).

### Its own browser build

A private profile can name its own browser build instead of Playwright's.
An example is the TV's Chromium version from Chrome for Testing:

```json
{ "browser": "~/.cache/tv-harness/chromium-120.0.6099.5/chrome-linux64/chrome" }
```

Run such a profile with `--headless` when the laptop's display is not
60 Hz. In a window, frames follow the display's refresh rate: 7 ms per frame
on a 144 Hz display. Headless, they come at 60 Hz, as on the TV. Headless
composites in software on the laptop, where the TV uses its GPU.

### Read-only hosts

A private profile can keep hosts read-only, so trying features with a real
account's mirrored storage never changes the account:

```json
{
  "readOnlyHosts": ["api.example.com"],
  "readOnlyReadPaths": ["/rest/v1/rpc/sync_pull_"]
}
```

Requests that would change something there (anything but GET, HEAD and
OPTIONS) are refused and logged. They fail like a lost connection, so the
app never takes an invented answer for data. POSTs that only read, listed in
`readOnlyReadPaths`, pass. `run --writes` lets everything through.

## Performance

A profile's `performance` block makes the harness about as slow as its TV.
So stutters and slow paths show on the laptop too:

| Key                               | What it slows                                                                                                                                                        |
| --------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `cpuSlowdown`                     | The page's main thread, through DevTools CPU throttling.                                                                                                             |
| `startupCpuSlowdown`, `startupMs` | The main thread for the first `startupMs` after each load of the app, instead of `cpuSlowdown`.                                                                      |
| `browserCpuPercent`               | The whole browser, under a CPU quota (systemd user scope). With `chromiumArgs` `--disable-gpu` and `--num-raster-threads=1`, painting costs what it costs on the TV. |
| `chromiumArgs`                    | Extra browser flags, such as `--slow-down-raster-scale-factor=N` (each tile is rastered N times).                                                                    |
| `networkMbps`                     | The page's bandwidth. TV Ethernet ports are 100 Mbit/s.                                                                                                              |
| `jsHeapMB`                        | The page's JavaScript heap limit.                                                                                                                                    |
| `serviceCpuPercent`               | Web Services, under a CPU quota.                                                                                                                                     |

`run --full-speed` turns it all off. Run at `--scale 1` when frame pacing
matters: a smaller window rasterizes fewer pixels than the TV does. Without
systemd the quotas are skipped, and the run says so.

Per-thread speed comes from three knobs, calibrated against TV traces of the
same keys: `cpuSlowdown` (main thread), `--slow-down-raster-scale-factor`
(raster) and `browserCpuPercent` (the whole browser). The compositor thread
has no knob of its own and runs faster than on the TV.

### How `tizen-9` was calibrated

The figures come from a QN90C (Tizen 9, 4-core ARMv7, 1.7 GB RAM) and
[`bench/`](../bench). The first round compared the TV with the harness at 5x
and 80 % of a core:

| Benchmark                                  | TV          | Harness     |
| ------------------------------------------ | ----------- | ----------- |
| JavaScript work, page (objects, regex)     | 368, 143 ms | 432, 145 ms |
| JavaScript work, service (objects, regex)  | 419, 133 ms | 460, 129 ms |
| Scroll with focus moves, frames over 20 ms | 70 %        | 58 %        |
| Same without card shadows                  | 10 %        | 29 %        |
| Build 400 cards, 200 forced reflows        | 190, 213 ms | 121, 99 ms  |
| Image decode, poster and backdrop          | 15, 33 ms   | 9, 20 ms    |
| Download                                   | 89 Mbit/s   | 79 Mbit/s   |

The second round tuned them against Nuvio itself. The same build ran on the
TV and in the harness, in its reduced-effects mode, with the same key
presses. The harness measured with `perf`, the TV with the same measurement
over DevTools:

| Nuvio 1.5.108                           | TV        | Harness  |
| --------------------------------------- | --------- | -------- |
| Script bundle evaluated (ms after load) | 1590-1827 | 1739     |
| First screen (profile picker)           | 2586      | 2361     |
| Down on Home: time to screen p50        | 44 ms     | 41-50 ms |
| Down: frames over 20 ms                 | 35 %      | 22-25 %  |
| Down: style passes per key              | 9.0       | 6.5-7.1  |
| Up on Home: time to screen p50          | 31 ms     | 26-33 ms |
| Full garbage collections in 20 s        | 5         | 2-3      |

A TV compiles a fresh script bundle relatively slower than it runs the app,
hence `startupCpuSlowdown`. Below about one core for the whole browser, the
page's main thread starves and key times double. So `browserCpuPercent`
stays at 120. At these settings, frame pacing under heavy painting (the benchmark's
blurred shadows) is milder than on the TV. The TV also collects garbage more
often.

### What the calibration does not cover

These limits were measured on 14 December 2026, with traces of the
TizenShelf store on the same TV and in the harness:

- The slowdown slows only the page's main thread. Raster, image decode and
  the compositor's draw run at the laptop's speed. On Home the draw takes
  2 to 3 ms per frame in the harness and 17 ms on the TV. A change that adds
  drawing work can look smooth in the harness and drop frames on the TV.
- Where the harness's draw is long, its size comes from the software
  renderer, not from the TV's graphics chip. On one screen with many cards,
  15 % of the frames were late in the harness and 2 to 4 % on the TV.
- `cpuSlowdown` is a fixed factor, tuned on one laptop. On a faster or slower
  machine, or under load, the page runs faster or slower than the TV. A
  tool that compares timings across machines must scale the factor itself:
  time a fixed reference workload, and divide.
