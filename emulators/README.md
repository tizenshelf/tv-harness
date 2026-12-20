# tvs: real Samsung TVs on your computer

`tvs` starts Samsung's own TV systems, from Tizen 3.0 (2017) to Tizen 10 (2026), in virtual machines.
You see them in the browser, control them with the keyboard, and install your apps on them. You do not
need a TV, a Samsung account, Tizen Studio or a certificate.

The harness in this repository shows how an app looks and how fast it is. The emulators show if it
works on the real system of each year.

## Start

```sh
cd emulators
./tvs start 9                 # the first time it downloads Tizen 9 (about 1 GB)
./tvs view                    # see and control it in the browser
./tvs install my-app.wgt 9    # sign the app, install it and open it
./tvs stop all                # stop every TV
```

The first start asks you to accept Samsung's licence, and downloads the TV from Samsung. The
first start of a version also saves a TV that has almost finished its start, which takes about half a minute. Later
starts go on from there: after 3 to 6 seconds you can install an app, and Home is complete after 5 to 15 seconds. This
takes longer when several TVs start together. `./tvs` alone shows every version and its state.

To use `tvs` from every folder: `ln -s "$PWD/tvs" ~/.local/bin/tvs`.

## Commands

| Command                                                                          | What it does                                                |
| -------------------------------------------------------------------------------- | ----------------------------------------------------------- |
| `tvs start [version ...]`                                                        | Starts TVs, and downloads them if necessary                 |
| `tvs stop [version ...]`                                                         | Stops TVs. A stopped TV forgets everything                  |
| `tvs list`                                                                       | Shows each version and its state. `--json` is for programs  |
| `tvs view`                                                                       | Opens the live view                                         |
| `tvs share [on\|off]`                                                            | Opens the view to your phone or another computer            |
| `tvs install <app.wgt> [version ...]`                                            | Signs, installs and opens an app                            |
| `tvs open <app id>`, `tvs close <app id>`, `tvs remove <package id>`, `tvs apps` | Work with the installed apps                                |
| `tvs devtools <version> <app id>`                                                | Opens an app and lets Chrome inspect it                     |
| `tvs eval <version> '<javascript>'`                                              | Runs JavaScript in an app that was opened with `--devtools` |
| `tvs key <version> Right Right OK`                                               | Presses keys of the remote                                  |
| `tvs shot [version ...]`                                                         | Saves a picture of the screen, 1920x1080                    |
| `tvs shell <version> '<command>'`                                                | Runs a command as root in the TV                            |
| `tvs log [version] --only <text>`                                                | Shows the system log of the TV                              |
| `tvs check <app.wgt or app id> [version ...]`                                    | Starts an app again and again, and names what fails         |
| `tvs get [version ...]`                                                          | Downloads versions now, so that a later start does not wait |

`all` means every version. When one TV runs, you can leave out the version (not in `key` and `shell`).
`tvs <command> --help` explains each command.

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

### Which video a TV plays

```sh
./tvs check --video 5.0 9
```

`tvs check --video` installs a small app that plays six films of 3 seconds, made on this computer with `ffmpeg`:
MP4 with H.264, WebM with VP9, and as adaptive streaming (Media Source Extensions) H.264, VP9, H.264 with AAC sound, and
AV1. Only that one film has sound. For each TV it prints one line. Each film **plays**, is **refused** (the TV says that it cannot play it), or the TV **says yes,
does not play**. The last one is a fault of the TV: a website that asks first, as YouTube does, then sends a film
that stays black. Samsung's emulators from Tizen 5.5 say yes to AV1 and have no decoder for it, so YouTube's
player stays black there. Tizen 7 says yes to sound in adaptive streaming, and its player then looks only for the sound
decoder of a real TV, which the emulator does not have. These are not faults of your app.

What the emulators play (December 2026):

| Tizen | MP4 H.264 | WebM VP9                | adaptive H.264 | adaptive VP9 | with AAC sound          | adaptive AV1            |
| ----- | --------- | ----------------------- | -------------- | ------------ | ----------------------- | ----------------------- |
| 3.0   | plays     | plays                   | plays          | refused      | plays                   | refused                 |
| 4.0   | plays     | plays                   | plays          | plays        | plays                   | refused                 |
| 5.0   | plays     | plays                   | plays          | plays        | plays                   | refused                 |
| 5.5   | plays     | plays                   | plays          | plays        | plays                   | says yes, does not play |
| 6.0   | plays     | plays                   | plays          | plays        | plays                   | says yes, does not play |
| 6.5   | plays     | plays                   | plays          | plays        | plays                   | says yes, does not play |
| 7     | plays     | plays                   | plays          | plays        | says yes, does not play | says yes, does not play |
| 8     | plays     | plays                   | plays          | plays        | plays                   | says yes, does not play |
| 9     | plays     | plays                   | plays          | plays        | plays                   | says yes, does not play |
| 10    | plays     | says yes, does not play | plays          | plays        | plays                   | says yes, does not play |

To test the video of a website's app on such a TV, give its id:

```sh
./tvs check --video AbCdEfGhIj.App 9      # then choose a video: tvs view, or tvs key 9 OK
```

`tvs` opens the app with DevTools and makes its page answer "no" to AV1, as a TV without AV1 does. The website
then sends a kind of film that the emulator can play. `tvs` waits 120 seconds (`--wait`) and says whether a video
played. The answer is changed only in this command: every other command, and `tvs check` without `--video`, leaves
the page as the TV made it. It also works when the app shows the website in a frame, if the app's page may look into
that frame. On Tizen 7 no YouTube video plays, also with this answer, because of the sound.

While `tvs check --video` waits, do not use `tvs eval` or `tvs devtools` on that TV: its developer port has room for one
program.

## The view

- **All** shows the TVs side by side. **One** shows one TV, large. `G` changes between them.
- Click a TV to choose it. Your keyboard is then its remote: arrows, `Enter` is OK, `Esc` is Back, `H` is
  Home, `Space` is Play, `+` and `-` are the volume. `A` sends your keys to every TV.
- On a touch screen, swipe for an arrow key and tap for OK.
- Drop a `.wgt` file on a TV to install it.

Only your computer can open the view, until you say otherwise.

## On your phone or another computer

`tvs share`, or **Share** in the view, opens the TVs to the other devices in your network:

- **Phone or tablet**: scan the QR code. **All** is a page of TVs: pinch for more or fewer of them, tap one to
  open it. There, swipe on the picture for an arrow key and tap it for OK. The button with the remote hides it.
- **Another computer**: open the address that `tvs share` shows, and type the six digits.

Who has the code can control the TVs and install apps on them. Use it only in a network that you trust: the
connection is not encrypted. After ten wrong codes, only the QR code opens it.

`tvs share off` closes it at once, also for a device that is connected. It closes by itself when nobody used it
for two hours. The next time there are new codes. It does not open on a computer that is on the internet
without a router.

The device does not reach it: allow TCP port 8790 in your computer's firewall, and check that the Wi-Fi is not a
guest network.

## What your computer needs

- Linux on an Intel or AMD processor, with virtualisation (`/dev/kvm`) and Python 3.9 or newer.
- 2.3 GB of free memory for each TV that you start, and 3 GB more for your other programs. 4 to 6 GB of disk for each
  version. At most ten TVs run.
- Some programs. `tvs start` names those that are missing:

| System         | Command                                                                                                                          |
| -------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| Fedora         | `sudo dnf install weston xorg-x11-server-Xwayland xorg-x11-server-Xvfb ffmpeg-free e2fsprogs openssl sdl12-compat libv4l pixman` |
| Debian, Ubuntu | `sudo apt install weston xwayland xvfb ffmpeg e2fsprogs openssl libsdl1.2debian libv4l-0 libpixman-1-0 libxtst6`                 |
| Arch           | `sudo pacman -S weston xorg-xwayland xorg-server-xvfb ffmpeg e2fsprogs openssl sdl12-compat v4l-utils pixman libxtst`            |

The graphics card draws the TVs when a test picture on it is correct. If not, the processor draws, and
`tvs list` gives the reason. `TVS_GRAPHICS=software tvs start 9` does not use the card.

`tvs` was developed on Fedora with AMD graphics. Other systems are not tested yet: tell us in an
[issue](https://github.com/tizenshelf/tv-harness/issues) how it goes.

## An emulator is not a TV

- It shows about 30 pictures a second. A TV shows 60. Measure speed with the harness or on a TV.
- Live TV goes off when the TV has started: here it only shows a test picture, and it disturbs apps that
  play video ("Resource Allocation Failure"). If your app uses `tizen.tvwindow`, start the TV with `--live-tv`.
- H.264, VP8 and VP9 play from a file, H.264 over HTTP with AVPlay, and H.264 and VP9 through Media Source
  Extensions. These did not work: on Tizen 3.0 VP9 through Media Source Extensions, on 7 each film with sound through them,
  on 8 and 9 VP8 files, on 10 VP8 and VP9 files.
- On Tizen 3.0 and 4.0 the screen is black until you open an app, and the Home key does nothing. This is
  normal here. With `--live-tv`, Tizen 4.0 shows its Home after about a minute.
- On Tizen 10, Home comes over an app that you open before Home is complete. The app still runs: open it again.
- Samsung's Home can show white text on a white button. An arrow key repairs it.

## What tvs changes, and what it opens

- `tvs` makes a copy of Samsung's disk and changes the copy: it adds test certificates that it makes on
  your computer, a root shell that only your computer can reach, and the setting for round corners, which
  Samsung's emulator has off. It also stops the copy of the error log on the serial port, which used much of the
  processor, and adds a wait before the window manager, for the quick start.
- When a TV starts, `tvs` repairs two faults of Samsung's images. It removes from the TV's list the DRM systems
  (Widevine, PlayReady, on some versions ClearKey) whose library is not in the image: the browser crashed when a
  page used one, which ended YouTube in some of its starts. Now the TV refuses them, so no video with DRM plays. On
  Tizen 9 and 10 it lets every program read the file with the emulator's model name, as on Tizen 6.0: Home's side bar
  ended at each start without it.
- The images and the emulator are Samsung's. They come from Samsung's servers, under Samsung's licence, and
  you may not give them to other people. Nothing of them is in this repository.
- Samsung's emulator opens the TV's developer port (26101 to 26191) on all network cards. Do not run it in a
  network that you do not trust, or close these ports in the firewall.
- Everything is in `~/.local/share/tv-harness/emulators`. `TVS_HOME` names another folder. Delete a folder in
  `images` to remove a version.

## If something goes wrong

| You see                                                | Do this                                                                                          |
| ------------------------------------------------------ | ------------------------------------------------------------------------------------------------ |
| A TV does not start                                    | Read `logs/run.log` in `~/.local/share/tv-harness/emulators/tvs/<version>`                       |
| "the quick start failed"                               | Nothing: the TV boots as a real one does, and the next start makes a new save                    |
| `software:` in `tvs list`                              | The text after it gives the reason                                                               |
| "an app with this id from another author is installed" | Add `--replace`. This also removes the data of that app                                          |
| You cannot install programs (an immutable system)      | Put `weston`, `Xwayland` and the libraries in `~/.local/share/tv-harness/emulators/programs/usr` |

## How it works

The quick start: once for each version, `tvs` boots the TV without Samsung's own devices (the screen, OpenGL, the
remote) and stops it before its window manager starts. QEMU cannot save what these devices hold, and here they hold
nothing yet. The memory and the disk of this TV go to `images/<version>/saved-*`. Each start loads them into a TV that
has the devices, sets the clock, and lets the window manager start. `tvs` makes a new save when the disk, the settings
or your processor change. You can delete a `saved-*` folder at any time.

Memory: a TV has 2 GB, and uses about 0.6 GB of it. The emulator keeps each page that the TV ever touched. When your
computer has less than a third of its memory free, each TV gives back what it does not use, once a minute. With systemd,
each TV also has a memory group of its own with a limit: when memory ends, a TV stops, and not your terminal.

| File                                                     | What it does                                                   |
| -------------------------------------------------------- | -------------------------------------------------------------- |
| `tvs`                                                    | The command                                                    |
| `images.py`                                              | Downloads from Samsung, and prepares the disk of a version     |
| `patch-image.sh`, `disk.py`, `guest-agent.sh`            | The changes to the copy of the disk                            |
| `tv.py`, `rootsh.py`                                     | Start and stop a TV, run a command in it, install an app       |
| `check.py`                                               | `tvs check`: starts an app many times and names what fails     |
| `run.sh`, `display.sh`, `gpu-probe.py`                   | Run the emulator on a hidden display, and choose who draws     |
| `devtools.py`                                            | Reaches the DevTools of an app through the TV's developer port |
| `sign.py`                                                | Signs an app                                                   |
| `keys.py`, `view.py`, `view.html`, `enter.html`, `qr.py` | The remote and the live view                                   |
| `test_emulators.py`                                      | Tests that need no TV: `python3 emulators/test_emulators.py`   |
