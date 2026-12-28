---
name: test-on-tizen-versions
description: Use when an app must be tried on a real Tizen system (Tizen 3.0 to 10) without a TV - does it install, start and work on a 2017 or a 2024 TV - or when a fault shows only on some TV years.
---

# Test an app on real Tizen systems

`emulators/tvs` runs Samsung's own TV systems. [The guide](../../../emulators/README.md) has every command.
With the MCP server, `start_app` with `tizen` does steps 3 and 4 and `stop_app` step 11, for one version at a
time; the other tools stay the same.

1. `emulators/tvs list` shows what is downloaded and what runs. Someone may use a TV that runs: do not stop
   a TV that you did not start.
2. A version that is not downloaded needs about 1 GB and the person's yes to Samsung's licence. Ask them to
   run `emulators/tvs get <version>`. Do not accept the licence for them.
3. `emulators/tvs start <versions>`. Start the oldest version that the app supports, 5.5 and the newest.
   Each TV takes up to 1.8 GB of memory.
4. `emulators/tvs install app.wgt <versions>` signs, installs and opens the app.
5. `emulators/tvs shot <versions> --width 960 --folder <folder>`, and look at each picture. "installed and open" is not a
   proof that the app works: only the picture shows what is on the screen.
6. Drive it with `emulators/tvs key <version> Right`, and take a picture after each step. Before OK, say what
   must have the focus: `--expect '<selector>'`. This needs an app that was installed with `--devtools`.
   `emulators/tvs eval <version> '<javascript>'` reads the page.
7. If it fails, or the screen is black, read the log before you try again:
   `emulators/tvs log <version> --only 'ConsoleMessage|CONSOLE' --lines 40` (MCP: `tv_log`) is the app's
   console. Tizen 6.0 and 6.5 do not log it: there, and when an app does not start, use its package id.
8. A fault that comes only sometimes, or "does it start every time?": `emulators/tvs check <app.wgt or app id>
<versions> --starts 20`. It prints one line for each TV, and names each failed start **app**, **TV** or **tool**
   with a folder of pictures and the TV's log. Fix what is named app; report what is named TV with its line.
9. A video that stays black: `emulators/tvs check --video <versions>` says for each TV which kinds of film play. A film
   that the TV "says yes, does not play" (AV1 from Tizen 5.5, adaptive sound on 7) is a fault of Samsung's emulator, not of the app. For a website's
   own video: `emulators/tvs check --video <app id> <version>` answers "no" to AV1 in the page, then choose a video.
10. What does a power cut do to the app's data? `emulators/tvs restart <version>`, then `emulators/tvs open <app id> <version>`
    and a picture.
11. Stop the TVs that you started: `emulators/tvs stop <versions>`.

An emulator shows about 30 pictures a second, so it says nothing about smoothness. Use the skill
find-a-slow-screen for that.
