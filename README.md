<h1 align="center">tv-harness</h1>

<p align="center">
  <b>Run a Samsung TV web app on a laptop the way a given TV runs it.</b>
</p>

<p align="center">
  <a href="https://github.com/voidnpe/tv-harness/actions/workflows/ci.yml"><img src="https://github.com/voidnpe/tv-harness/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="https://github.com/voidnpe/tv-harness/actions/workflows/codeql.yml"><img src="https://github.com/voidnpe/tv-harness/actions/workflows/codeql.yml/badge.svg" alt="CodeQL" /></a>
  <a href="https://securityscorecards.dev/viewer/?uri=github.com/voidnpe/tv-harness"><img src="https://api.securityscorecards.dev/projects/github.com/voidnpe/tv-harness/badge" alt="OpenSSF Scorecard" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-blue.svg" alt="Licence: MIT" /></a>
</p>

<p align="center">
  <a href="docs/profiles.md">Profiles</a> ·
  <a href="docs/measuring.md">Measuring</a> ·
  <a href="SECURITY.md">Security</a> ·
  <a href="CONTRIBUTING.md">Contributing</a>
</p>

<p align="center">
  <img src="docs/assets/hero.webp" width="800" alt="tv-harness: run a TV web app on a laptop the way a given TV runs it. Beside the name, a TV shows the TizenShelf store's Settings screen as the harness captured it." />
</p>

Build and check a Tizen TV app without walking to the TV. The harness opens
your `.wgt` at the TV's resolution, with the TV's APIs, remote keys and Web
Services, and slows the laptop down to the TV's speed.

- **The TV's browser and APIs.** Its user agent, a 1920x1080 viewport,
  `tizen.*` and `webapis.*`, the remote's key codes, and the app's Web
  Services on the TV's Node.js version.
- **As slow as the TV.** A profile throttles the page, the browser and the
  network to figures measured on a real TV, so stutters show on the laptop.
- **Numbers for what a viewer feels.** Time from key press to screen,
  dropped frames, long tasks and raster per key. Budgets fail a build that
  makes a screen slower.
- **Driven from a script.** `shot`, `key`, `eval` and `perf` work on a
  running app from another terminal, or from a coding agent.

## Start

Needs Node.js 20 or newer. Developed on Linux.

```sh
npm ci
npx playwright-core install chromium
node bin/tv-harness.mjs run --app path/to/App.wgt --profile tizen-9
```

`--app` takes a `.wgt` or an unpacked app folder. The app opens in a window.
Use the laptop's keys as the remote:

| Laptop              | Remote                   |
| ------------------- | ------------------------ |
| Arrow keys, Enter   | Arrows, OK               |
| Escape or Backspace | Back                     |
| Space               | Play/Pause               |
| r, g, y, b          | Red, green, yellow, blue |
| i                   | Info                     |
| PageUp, PageDown    | Channel up, down         |

## Drive it from another terminal

```sh
node bin/tv-harness.mjs shot screen.png       # screenshot at TV resolution
node bin/tv-harness.mjs key ArrowDown 3       # remote key presses
node bin/tv-harness.mjs eval "location.href"  # JavaScript in the app
node bin/tv-harness.mjs perf "ArrowDown*10"   # what each key press costs
```

| Command                | What it does                                                    |
| ---------------------- | --------------------------------------------------------------- |
| `run --app <wgt\|dir>` | Opens the app the way the profile's TV runs it.                 |
| `shot <file.png>`      | Screenshot at TV resolution.                                    |
| `key <name> [times]`   | Remote key: `ArrowUp`, `Enter`, `Back`, ...                     |
| `eval <expression>`    | JavaScript in the running app, result as JSON.                  |
| `perf <keys>`          | Presses keys and reports time to screen, frames and long tasks. |
| `marks`                | The app's performance marks.                                    |
| `profiles`             | Lists the TV profiles.                                          |

`perf`, its `--render` and `--budget` options and network replay are in
[docs/measuring.md](docs/measuring.md).

### Options of `run`

| Option                               | Default    | What it does                                                 |
| ------------------------------------ | ---------- | ------------------------------------------------------------ |
| `--profile <id>`                     | `tizen-9`  | The TV to run as. See [docs/profiles.md](docs/profiles.md).  |
| `--headless`                         | off        | No window.                                                   |
| `--scale <n>`                        | `0.5`      | The window's first size, as a share of the TV screen.        |
| `--full-speed`                       | off        | Turns off the profile's slowdown.                            |
| `--reset-storage`                    | off        | Loads the profile's saved app storage again.                 |
| `--storage-app <name>`               | `nuvio`    | Which app's saved storage to load.                           |
| `--writes`                           | off        | Lets requests through to the profile's read-only hosts.      |
| `--record <name>`, `--replay <name>` |            | Saves the app's internet traffic, or serves it again.        |
| `--instance <name>`                  | `default`  | Runs beside other harnesses, with `--port` and `--cdp-port`. |
| `--port <n>`, `--cdp-port <n>`       | 4180, 9333 | The page's port and the DevTools port; 0 picks a free one.   |
| `--verbose`                          | off        | Logs every console line of the page.                         |

With `--port 0` the app's origin changes every run, and its storage with it.

## The window

The app runs in a frame of the TV's screen size, scaled to fit the window
and centered, so the app always sees exactly the TV's 1920x1080 viewport.
Resize the window freely: a normal window keeps the TV's 16:9 shape, and a
maximized or fullscreen one on a screen of another shape shows thin black
bars, as a TV picture would.

## Several at once

Each harness gets its own window, session, ports and browser data:

```sh
node bin/tv-harness.mjs run --app App.wgt --instance two --port 4181 --cdp-port 9334
node bin/tv-harness.mjs shot two.png --instance two
```

An app's own Web Service ports are fixed in the app. Instances of the same
app share its services, so two builds of one app cannot run at the same
time.

## Profiles

`tizen-9` (Samsung 2025 TV, Chromium 120) and `tizen-5.5` (2020, Chromium 69) are built in. A private profile outside the repository can extend one
with an app's saved storage, its own browser build and read-only account
hosts. How each part is emulated, the speed knobs and how `tizen-9` was
measured against a real TV: [docs/profiles.md](docs/profiles.md).

Not emulated yet: sdbd and the package manager, `/home/owner/share` for
Web Services, and AVPlay tracks, DRM and streaming properties.

## Licence

MIT ([LICENSE](LICENSE)). Not affiliated with Samsung.
