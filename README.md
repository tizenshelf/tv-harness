<div align="center">

<img src="https://raw.githubusercontent.com/tizenshelf/tv-harness/main/docs/assets/mark.png" width="88" height="88" alt="TizenShelf logo" />

# tv-harness

Run a Samsung TV web app on a laptop the way a given TV runs it.

[![CI on main](https://img.shields.io/github/actions/workflow/status/tizenshelf/tv-harness/ci.yml?branch=main&label=CI)](https://github.com/tizenshelf/tv-harness/actions/workflows/ci.yml)
[![OpenSSF Scorecard](https://img.shields.io/ossf-scorecard/github.com/tizenshelf/tv-harness?label=OpenSSF)](https://securityscorecards.dev/viewer/?uri=github.com/tizenshelf/tv-harness)
[![Licence](https://img.shields.io/github/license/tizenshelf/tv-harness?label=licence)](LICENSE)

</div>

![The Settings screen of the TizenShelf store on a TV, rendered by the harness's Chromium at the TV's 1920x1080.](https://raw.githubusercontent.com/tizenshelf/tv-harness/main/docs/assets/hero.jpg)

tv-harness opens a Tizen TV web app (a `.wgt` file or an unpacked folder) in
Chromium on a laptop, the way a given TV runs it. It gives the app the TV's
user agent, a 1920x1080 viewport, `tizen.*` and `webapis.*`, the remote's key
codes, and its Web Services on the TV's Node.js version. A profile slows the
page, the browser and the network down to figures measured on a real TV, so
stutters show on the laptop too.

From another terminal, `shot`, `key`, `eval` and `perf` drive the running
app. `perf` reports the time from a key press to the screen, dropped
frames, long tasks and raster work per key. A budget file turns those
figures into limits that fail a build.

It is for people who build Samsung TV apps and want to try a change, or
measure it, without walking to the TV. TizenShelf's store is built and
measured with it.

## Get started

You need Node.js 20 or newer. The harness is developed on Linux.

```sh
git clone https://github.com/tizenshelf/tv-harness.git
cd tv-harness
npm ci
npx playwright-core install chromium
node bin/tv-harness.mjs run --app path/to/App.wgt --profile tizen-9
```

`--app` takes a `.wgt` or an unpacked app folder. The app opens in a window.
The laptop's keys are the remote:

| Laptop              | Remote                   |
| ------------------- | ------------------------ |
| Arrow keys, Enter   | Arrows, OK               |
| Escape or Backspace | Back                     |
| Space               | Play/Pause               |
| r, g, y, b          | Red, green, yellow, blue |
| i                   | Info                     |
| PageUp, PageDown    | Channel up, down         |

When it starts, the harness says which TV it plays and how much it slows the
app down. For the TizenShelf store on the `tizen-9` profile:

```text
speed: CPU 7x slower, 22x while the app starts, 92 Mbit/s, 347 MB JavaScript heap, browser at 120% of a core, services at 24% of a core
TizenShelf.App 0.0.1 on Samsung 2025 TV, Tizen 9.0 at http://127.0.0.1:46479
```

## Drive it from another terminal

```sh
node bin/tv-harness.mjs shot screen.png       # screenshot at TV resolution
node bin/tv-harness.mjs key ArrowDown 3       # remote key presses
node bin/tv-harness.mjs eval "location.href"  # JavaScript in the app
node bin/tv-harness.mjs perf "ArrowDown*10"   # what each key press costs
```

- `run --app <wgt|dir>`: opens the app the way the profile's TV runs it.
- `shot <file.png>`: a screenshot at TV resolution.
- `key <name> [times]`: a remote key, such as `ArrowUp`, `Enter` or `Back`.
- `eval <expression>`: JavaScript in the running app, with the result as
  JSON.
- `perf <keys>`: presses keys and reports time to screen, frames and long
  tasks.
- `marks`: the app's performance marks.
- `profiles`: lists the TV profiles.

`perf`, its `--render` and `--budget` options and network replay are in
[docs/measuring.md](docs/measuring.md).

### Options of `run`

- `--profile <id>`: the TV to run as, `tizen-9` by default. See
  [docs/profiles.md](docs/profiles.md).
- `--headless`: no window.
- `--scale <n>`: the window's first size, as a share of the TV screen
  (default `0.5`).
- `--full-speed`: turns off the profile's slowdown.
- `--reset-storage`: loads the profile's saved app storage again.
- `--storage-app <name>`: which app's saved storage to load (default
  `nuvio`).
- `--writes`: lets requests through to the profile's read-only hosts.
- `--record <name>`, `--replay <name>`: saves the app's internet traffic, or
  serves it again.
- `--instance <name>`: runs beside other harnesses, with `--port` and
  `--cdp-port` (default `default`).
- `--port <n>`, `--cdp-port <n>`: the page's port and the DevTools port,
  4180 and 9333 by default; 0 picks a free one.
- `--verbose`: logs every console line of the page.

With `--port 0` the app's origin changes every run, and its storage with it.

## The window

The app runs in a frame of the TV's screen size, scaled to fit the window
and centered. So the app always sees exactly the TV's 1920x1080 viewport.
You can resize the window. A normal window keeps the TV's 16:9 shape. A
maximized or fullscreen window on a screen of another shape shows thin black
bars, as a TV picture does.

## Several at once

Each harness gets its own window, session, ports and browser data:

```sh
node bin/tv-harness.mjs run --app App.wgt --instance two --port 4181 --cdp-port 9334
node bin/tv-harness.mjs shot two.png --instance two
```

An app's own Web Service ports are fixed in the app. Instances of the same
app share its services. So two builds of one app cannot run at the same
time.

## Profiles

Two profiles are built in: `tizen-9` (Tizen 9.0, Chromium 120) and
`tizen-5.5` (Tizen 5.5, a 2020 TV, Chromium 69). A private profile outside the repository can
extend one. It can add an app's saved storage, its own browser build and
read-only account hosts. [docs/profiles.md](docs/profiles.md) explains how
the harness emulates each part, and the speed knobs. It also shows how
`tizen-9` was measured against a real TV.

Not emulated yet: sdbd and the package manager, and AVPlay tracks, DRM and
streaming properties.

## How it stays safe

tv-harness is a development tool. It gives the app a TV's freedoms, not a
browser's. There is no CORS. Web Services run as your user. A DevTools port
listens on `127.0.0.1`. So run only apps that you trust. Private profiles and
recordings stay in your home folder, readable by you only.
[What the harness trusts](SECURITY.md#what-the-harness-trusts) has the
details.

## Where to go next

- [Profiles](docs/profiles.md) and [measuring](docs/measuring.md).
- Questions: [SUPPORT.md](SUPPORT.md).
- Bugs and ideas: the [issues](https://github.com/tizenshelf/tv-harness/issues).
- Code, profiles and measurements: [CONTRIBUTING.md](CONTRIBUTING.md).
- Vulnerabilities: report them privately, as [SECURITY.md](SECURITY.md) says.

## Licence and credits

MIT ([LICENSE](LICENSE)). Not affiliated with Samsung. tv-harness builds on
[Playwright](https://playwright.dev) and Chromium.
