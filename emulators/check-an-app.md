# Check an app on the emulators

For a person who made a TV app: look inside the app while it runs on one of Samsung's TV systems, and test
that it starts every time. [The emulators](README.md) tells how to start a TV.

## Look inside your app

```sh
./tvs devtools 9 AbCdEfGhIj.App                         # Chrome's DevTools: elements, console, network
./tvs install my-app.wgt 9 --devtools                   # install and open it, for the commands below
./tvs eval 9 'document.activeElement.id'                # run JavaScript in it
./tvs key 9 OK --expect '#play:focus'                   # press OK only if this has the focus
```

This works on every version. The app starts again when it opens with DevTools. `tvs devtools` keeps the TV's
developer port for itself: an app that uses this port, such as a store, waits until you end it.

## Check that an app starts every time

```sh
./tvs check my-app.wgt 5.0 9 --starts 20       # or the id of an app that is installed
```

For each TV, `tvs check` starts the app 20 times from nothing, then 20 times from Home while it runs. It reads the
screen 20 times a second and prints one line for each TV:

```
Tizen 9    20 starts: 19 good, first picture 1.4 s (1.1 to 2.0), black in 2 (up to 0.15 s) | 20 returns: 20 good, first picture 0.3 s (0.2 to 0.4)
    start 7: TV: its process ended: the TV's browser got SIGILL  tvs-check/tizen-9-start-07
```

- **first picture**: the time from the launch to the first picture that is not the TV's own, not black and not white.
  The TV's own fade to the app counts as the app.
- **black**, **white**: in how many starts the screen was black or white (but for a small mark of the TV, such as the
  sign for no sound) after the TV's own picture went, and
  for how long. Compare with an app that only shows a colour: some TVs show black between Home and each app.
- A return is tested only when the TV's window manager says that Home took the keys from the app, and the app's
  picture has gone from the screen (on Tizen 6.0 Home takes the keys and leaves the picture). A TV whose
  Home does not take the screen gets no returns: after three such returns the line says "returns not tested".
  On Tizen 6.5 Home answers late, the first time after some minutes and then after about 20 seconds: returns take longer there.
- A start fails when the app has no picture after 30 seconds, when its process ends in the 8 seconds after its
  first picture (`--watch`), or when a return gets another process. The line names who failed:
  - **app**: the process ended without a fault in the TV, or it ran and showed nothing.
  - **TV**: the kernel ended the TV's browser for a fault (the signal is named), the TV did not start the app, or
    another program of the TV crashed and nothing came to the screen, or Home did not come for a return.
  - **tool**: `tvs` could not reach the TV or read its screen.
- The pictures of a start that failed or showed black or white, and the TV's log of a start that failed (`tv.log`),
  are in `tvs-check/` (`--folder`). `--json` prints everything for a program. The exit code is 1 when a start failed.

`tvs check` closes the app and presses Home. Do not use the TV for other work while it runs.

To test which video a TV plays, see [Video](video.md).
