# tvs: real Samsung TVs on your computer

`tvs` starts Samsung's own TV systems, from Tizen 3.0 (2017) to Tizen 10 (2026), in virtual machines.
You see them in the browser, control them with the keyboard, and install your apps on them. You do not
need a TV, a Samsung account, Tizen Studio or a certificate.

The harness in this repository shows how an app looks and how fast it is. The emulators show if it
works on the real system of each year.

## What your computer needs

- Linux on an Intel or AMD processor, with virtualisation (`/dev/kvm`) and Python 3.9 or newer.
- 1.8 GB of free memory for each TV that you start, and 3 GB more for your other programs. 4 to 6 GB of disk for each
  version. At most ten TVs run.
- Some programs, which `tvs start` names when they are missing.
  [The commands to install them](when-it-fails.md#a-program-is-missing).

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
A start goes on when you close the terminal. `Ctrl-C` ends it.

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
| `tvs key <version> Right Right OK`, `tvs key 9 1 2 3 4 5`                        | Presses keys of the remote, digits too                      |
| `tvs type <version> <digits>`                                                    | Types digits with the remote                                |
| `tvs devmode <version> on <address>`, `tvs devmode <version> address 127.0.0.1`  | Sets Developer Mode in Apps with the keys, as a person does |
| `tvs standin <version>`                                                          | Answers on port 8001 as a real TV: REST and remote control  |
| `tvs shot [version ...]`                                                         | Saves a picture of the screen, 1920x1080                    |
| `tvs shell <version> '<command>'`                                                | Runs a command as root in the TV                            |
| `tvs log [version] --only <text>`                                                | Shows the system log of the TV                              |
| `tvs check <app.wgt or app id> [version ...]`                                    | Starts an app again and again, and names what fails         |
| `tvs get [version ...]`                                                          | Downloads versions now, so that a later start does not wait |

`all` means every version. When one TV runs, you can leave out the version (not in `key` and `shell`).
`tvs <command> --help` explains each command.

## The view

`tvs view` shows the TVs side by side in the browser. Click a version in the bar to start it. Click a TV:
your keyboard is then its remote. Drop a `.wgt` file on a TV to install it. [The view](view.md) has the keys.

## Where to go next

| You want to                                           | Read                              |
| ----------------------------------------------------- | --------------------------------- |
| Inspect your app, or test that it starts every time   | [Check an app](check-an-app.md)   |
| Know which video each Tizen version plays             | [Video](video.md)                 |
| Use the view on a phone or another computer           | [The view](view.md)               |
| Repair a start, or know where an emulator is not a TV | [When it fails](when-it-fails.md) |
| Know what `tvs` changes and how the quick start works | [How it works](how-it-works.md)   |
