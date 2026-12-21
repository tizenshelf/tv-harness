# Commands

Every command, every option. [The README](../README.md) has the short start.

Start the app with `run`. The other commands work on the app that runs, from
another terminal.

- `run --app <wgt|dir>`: opens the app the way the profile's TV runs it.
- `shot <file.png>`: a screenshot at TV resolution.
- `key <name> [times]`: a remote key, such as `ArrowUp`, `Enter` or `Back`. Enter needs
  `--expect <selector>`, a CSS selector that matches only while the right element has focus;
  when it matches nothing, no key is sent and the command fails. With `times`, it is checked
  before each press. `perf` asks for the same when its keys have an Enter.
- `eval <expression>`: JavaScript in the running app, with the result as
  JSON.
- `perf <keys>`: presses keys and reports time to screen, frames and long
  tasks.
- `marks`: the app's performance marks.
- `profiles`: lists the TV profiles.

`perf`, its `--render` and `--budget` options and network replay are in
[measuring.md](measuring.md).

## Keys

In the window, the keys of the computer are the remote:

| Laptop              | Remote                   |
| ------------------- | ------------------------ |
| Arrow keys, Enter   | Arrows, OK               |
| Escape or Backspace | Back                     |
| Space               | Play/Pause               |
| r, g, y, b          | Red, green, yellow, blue |
| i                   | Info                     |
| PageUp, PageDown    | Channel up, down         |

## Options of `run`

- `--profile <id>`: the TV to run as, `tizen-9` by default. See
  [profiles.md](profiles.md).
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

## Good to know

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

An app's own Web Service ports are fixed in the app. So `run` refuses an app
with services while another harness runs it: both would use the services of
the first, perhaps of another build. Stop the first one, then start again.
