# tv-harness

![The Settings screen of the TizenShelf store on a TV, rendered by the harness's Chromium at the TV's 1920x1080.](https://raw.githubusercontent.com/tizenshelf/tv-harness/main/docs/assets/hero.jpg)

Run and measure a Samsung Tizen TV web app on a laptop, the way a given TV
runs it.

[![CI](https://img.shields.io/github/actions/workflow/status/tizenshelf/tv-harness/ci.yml?branch=main&label=CI)](https://github.com/tizenshelf/tv-harness/actions/workflows/ci.yml)
[![CodeQL](https://img.shields.io/github/actions/workflow/status/tizenshelf/tv-harness/codeql.yml?branch=main&label=CodeQL)](https://github.com/tizenshelf/tv-harness/actions/workflows/codeql.yml)
[![OpenSSF Scorecard](https://img.shields.io/ossf-scorecard/github.com/tizenshelf/tv-harness?label=OpenSSF%20Scorecard)](https://scorecard.dev/viewer/?uri=github.com/tizenshelf/tv-harness)
[![Licence: MIT](https://img.shields.io/github/license/tizenshelf/tv-harness?label=licence)](LICENSE)
[![Conventional Commits](https://img.shields.io/badge/Conventional%20Commits-1.0.0-informational)](https://www.conventionalcommits.org/en/v1.0.0/)

tv-harness opens a Samsung TV web app (a `.wgt` file or an unpacked folder) in
Chromium on a laptop, the way a given TV runs it: the TV's user agent, a
1920x1080 viewport, `tizen.*` and `webapis.*`, the remote's key codes, and
the app's Web Services on the TV's Node.js version. A profile slows the page,
the browser and the network down to figures measured on a real TV, so
stutters show on the laptop too, and `perf` turns them into numbers a build
can fail on. The TizenShelf store is built and measured with it.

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

tv-harness is a development tool. It gives the app a TV's freedoms, not a
browser's: there is no CORS, Web Services run as your user, and a DevTools
port listens on `127.0.0.1`. Run only apps that you trust.
[What the harness trusts](SECURITY.md#what-the-harness-trusts) has the
details.

## Commands

From another terminal, these drive the running app:

```sh
node bin/tv-harness.mjs shot screen.png       # screenshot at TV resolution
node bin/tv-harness.mjs key ArrowDown 3       # remote key presses
node bin/tv-harness.mjs eval "location.href"  # JavaScript in the app
node bin/tv-harness.mjs perf "ArrowDown*10"   # what each key press costs
```

- `run --app <wgt|dir>`: opens the app the way the profile's TV runs it.
- `shot <file.png>`: a screenshot at TV resolution.
- `key <name> [times]`: a remote key, such as `ArrowUp`, `Enter` or `Back`. Enter needs
  `--expect <selector>`, a CSS selector that matches only while the right element has focus;
  when it matches nothing, no key is sent and the command fails.
- `eval <expression>`: JavaScript in the running app, with the result as
  JSON.
- `perf <keys>`: presses keys and reports time to screen, frames and long
  tasks.
- `marks`: the app's performance marks.
- `profiles`: lists the TV profiles.

`perf`, its `--render` and `--budget` options and network replay are in
[docs/measuring.md](docs/measuring.md).

Options of `run`:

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

The app runs in a frame of the TV's screen size, scaled to fit the window
and centered. So the app always sees exactly the TV's 1920x1080 viewport.
You can resize the window. A normal window keeps the TV's 16:9 shape. A
maximized or fullscreen window on a screen of another shape shows thin black
bars, as a TV picture does.

To run several harnesses at once, give each its own instance and ports. Each
one gets its own window, session and browser data:

```sh
node bin/tv-harness.mjs run --app App.wgt --instance two --port 4181 --cdp-port 9334
node bin/tv-harness.mjs shot two.png --instance two
```

An app's own Web Service ports are fixed in the app, so instances of the
same app share its services, and two builds of one app cannot run at the
same time.

## Profiles

Three profiles are built in: `tizen-9` (Tizen 9.0, a 2025 TV, Chromium 120),
`tizen-5.5` (Tizen 5.5, a 2020 TV, Chromium 69) and `tizen-3.0` (Tizen 3.0,
a 2017 TV, Chromium 47). A private profile outside
the repository can extend one. It can add an app's saved storage, its own browser build and
read-only account hosts. [docs/profiles.md](docs/profiles.md) explains how
the harness emulates each part, and the speed knobs. It also shows how
`tizen-9` was measured against a real TV.

Not emulated yet: sdbd and the package manager, and AVPlay tracks, DRM and
streaming properties.

## Licence

MIT ([LICENSE](LICENSE)). Not affiliated with Samsung. tv-harness builds on
[Playwright](https://playwright.dev) and Chromium.
