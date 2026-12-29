# tvs: real Samsung TVs on your computer

`tvs` starts Samsung's own TV systems, from Tizen 3.0 (2017) to Tizen 10 (2026), in virtual machines.
You see them in the browser, control them with the keyboard, and install your apps on them. You do not
need a TV, a Samsung account, Tizen Studio or a certificate.

The harness in this repository shows how an app looks and how fast it is. The emulators show if it
works on the real system of each year.

## What your computer needs

An Intel or AMD processor with virtualisation, 8 GB of memory, 9 GB of free disk for the first TV and 4 to 6 GB for each
other version, and Python 3.9 or newer. Then, in this folder:

```sh
./tvs setup
```

It looks at the computer and says what is there and what is missing. After one yes it installs that with your
system's package manager (`sudo` asks for your password), starts a TV and looks at its picture. You can
run it again at any time: when nothing is missing, it changes nothing.

Each TV that you start takes 1.8 GB of memory, and 3 GB must stay free for your other programs. At most ten TVs run.

| Computer                                                                       | Does it work?                                                                                                        |
| ------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------- |
| Linux: Fedora 44, Ubuntu 24.04 and 26.04, Debian 13, Arch, openSUSE Tumbleweed | Works. Run without a graphics card, and with one from AMD on Fedora and Arch                                         |
| Linux with NVIDIA or Intel graphics                                            | Should work: when the card fails the test picture, the processor draws. Not run                                      |
| Linux in a virtual machine that has `/dev/kvm`                                 | Works, drawn by the processor                                                                                        |
| Linux that cannot be changed (Silverblue, SteamOS, NixOS), Alpine              | In a box with Fedora: `tvs setup` gives the commands                                                                 |
| Windows 11                                                                     | Should work, [with one command](#windows-11). Not run                                                                |
| Windows 10                                                                     | No: it gives its Linux no virtualisation. [Use the TVs of another computer](#the-tvs-of-another-computer)            |
| Mac, Intel or Apple                                                            | No. [Use the TVs of another computer](#the-tvs-of-another-computer)                                                  |
| Linux on ARM, or without virtualisation                                        | No: without it a TV showed no picture in 24 minutes. [Use the TVs of another computer](#the-tvs-of-another-computer) |

"Not run" means that nobody has told us yet: please do, in an [issue](https://github.com/tizenshelf/tv-harness/issues).

### Windows 11

Open PowerShell and run:

```powershell
irm https://raw.githubusercontent.com/tizenshelf/tv-harness/main/emulators/windows.ps1 -OutFile windows.ps1
powershell -ExecutionPolicy Bypass -File windows.ps1
```

It checks Windows first. Then it installs Microsoft's Linux for Windows (WSL 2) when it is not there, which needs an
administrator and a restart: run the same command again after it. It makes a Linux of its own for the TVs, named `tvs`, runs
`tvs setup` in it, and opens the view in your browser. It asks before each of these steps. `-Remove` removes that Linux.

### The TVs of another computer

A Mac, a small laptop or a tablet can use the TVs of a computer that runs them.

- **In the same network**: run `tvs share` on the computer with the TVs, and open the address or scan the QR code
  ([The view](view.md#on-your-phone-or-another-computer)).
- **Everywhere else**, also for a rented Linux computer in the cloud: use SSH, and never `tvs share`. The TVs then
  stay closed to the internet, and the connection is encrypted. On the computer in front of you:

  ```sh
  ssh -L 8790:127.0.0.1:8790 you@the-other-computer
  ```

  In that login, run `tv-harness/emulators/tvs view --no-browser`, and open the address that it prints on the computer in
  front of you. Leave the login open: the view goes through it. The rented computer must give `/dev/kvm`: ask for "nested virtualisation" or for a
  computer without virtualisation ("bare metal"). Close the emulator's control ports to the internet
  ([How it works](how-it-works.md#what-tvs-changes-and-what-it-opens)): let the firewall of the cloud pass SSH only.

## Start

```sh
cd emulators
./tvs setup                   # once: looks at this computer, installs what is missing
./tvs start 9                 # the first time it downloads Tizen 9 (about 1 GB)
./tvs view                    # see and control it in the browser
./tvs install my-app.wgt 9    # sign the app, install it and open it
./tvs stop all                # stop every TV
```

The first start asks you to accept Samsung's licence, and downloads the TV from Samsung. The
first start of a version also saves a TV that has almost finished its start, which takes about half a minute (`tvs get`
does it too, when a TV can run then). Later starts go on from there: the TV
runs after 2 to 4 seconds, and its start is complete after 4 to 6 seconds, on Tizen 3.0 and
4.0 after 13 to 18. `install`, `open`, `devmode` and `check`
wait for that end. This takes longer when several TVs start together. `./tvs` alone shows every version and its state.
A start goes on when you close the terminal. `Ctrl-C` ends it.

To use `tvs` from every folder: `ln -s "$PWD/tvs" ~/.local/bin/tvs`.

## Commands

| Command                                                                          | What it does                                                |
| -------------------------------------------------------------------------------- | ----------------------------------------------------------- |
| `tvs setup`                                                                      | Looks at this computer, and installs what is missing        |
| `tvs start [version ...]`                                                        | Starts TVs, and downloads them if necessary                 |
| `tvs stop [version ...]`                                                         | Stops TVs. A stopped TV forgets all: `tvs keep` it first    |
| `tvs restart [version ...]`                                                      | Cuts the power and starts again. Apps and data stay         |
| `tvs keep <version> <name>`                                                      | Keeps a TV as it is now, to start from it later             |
| `tvs start [version ...] --from <name>`                                          | Starts a TV that was kept                                   |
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
| `tvs shell <version> '<command>'`                                                | A root command in the TV: `date -s 23:29` sets its clock    |
| `tvs log [version] --only <text>`                                                | Shows the system log of the TV                              |
| `tvs check <app.wgt or app id> [version ...]`                                    | Starts an app again and again, and names what fails         |
| `tvs get [version ...]`                                                          | Downloads versions now, so that a later start does not wait |

`all` means every version. When one TV runs, you can leave out the version (not in `key` and `shell`).
`tvs <command> --help` explains each command.

## Keep a TV as it is

A TV with your app installed, signed in and set up can be kept, and each later start begins there:

```bash
./tvs keep 9 signed-in          # the TV goes on
./tvs start 9 --from signed-in  # later, after tvs stop 9
```

Close the app before you keep the TV: a TV writes what a page saved to its disk some seconds later. The first start from a
kept TV prepares its quick start and takes some seconds more. Each kept TV then takes about half a GB. `tvs keep 9 signed-in
--replace` puts the TV of now in its place. To remove one, delete the folder `images/<version>/kept/<name>` in the folder of
the TVs.

## The view

`tvs view` shows the TVs side by side in the browser. Click a version below them to start it. Click a TV:
your keyboard is then its remote. Drop a `.wgt` file on a TV to install it. [The view](view.md) has the keys.

## Where to go next

| You want to                                           | Read                              |
| ----------------------------------------------------- | --------------------------------- |
| Inspect your app, or test that it starts every time   | [Check an app](check-an-app.md)   |
| Know which video each Tizen version plays             | [Video](video.md)                 |
| Use the view on a phone or another computer           | [The view](view.md)               |
| Repair a start, or know where an emulator is not a TV | [When it fails](when-it-fails.md) |
| Know what `tvs` changes and how the quick start works | [How it works](how-it-works.md)   |
