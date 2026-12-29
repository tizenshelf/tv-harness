# How tvs works

For a person who wants to know what `tvs` does to Samsung's images and to the computer, or who changes
`tvs`: what it changes and opens, the quick start, the memory, and what each file does.

## What tvs changes, and what it opens

- `tvs` makes a copy of Samsung's disk and changes the copy: it adds test certificates that it makes on
  your computer, a root shell that only your computer can reach, and the setting for round corners, which
  Samsung's emulator has off. It also stops the copy of the error log on the serial port, which used much of the
  processor, and adds a wait before the window manager, for the quick start.
- The kernel of a TV writes only what stops it to the serial port (`logs/serial.log` in the TV's folder). `dmesg` in the TV
  has every line.
- When a TV starts, `tvs` repairs two faults of Samsung's images. It removes from the TV's list the DRM systems
  (Widevine, PlayReady, on some versions ClearKey) whose library is not in the image: the browser crashed when a
  page used one, which ended YouTube in some of its starts. Now the TV refuses them, so no video with DRM plays. On
  Tizen 9 and 10 it lets every program read the file with the emulator's model name, as on Tizen 6.0: Home's side bar
  ended at each start without it.
- The images and the emulator are Samsung's. They come from Samsung's servers, under Samsung's licence, and
  you may not give them to other people. Nothing of them is in this repository.
- Samsung's emulator opens three ports for each TV on all network cards. `tvs` opens the first two again for this
  computer only: the developer port (26101, 26111, and so on), which installs apps, and the one after it. The third, the
  emulator's control port (26103, 26113, and so on), stays open to the network. Do not run a TV in a network that
  you do not trust, or close these ports in the firewall.
- Everything is in `~/.local/share/tv-harness/emulators`. `TVS_HOME` names another folder. The programs
  cannot read a path with a space, a comma or a sign such as `[` or `&`, or a very long one: such a folder gets a link
  in `/tmp`, by which `tvs` names it. Delete a folder in `images` to remove a version.

## The service

The first `tvs` command starts one program for your TVs, the service. It alone starts, stops and watches the TVs, and
serves the view. `tvs`, the view and a phone only ask it. It ends by itself after 10 minutes without a TV, a view or a
phone. It can be killed at any time: the TVs go on, and the next command starts a new service, which finds them again.
Only a start or a stop that was under way must be done again.

- `tvs` talks to it over `service.sock` in the folder of the TVs, which only you can open. What it says on a fault is in `service.log`.
- What cannot be seen in a TV that runs is in `tvs/<version>.json`: its state, since when, and why it ended.
- `tvs/times.json` has the last times from a start to the first picture: the view shows the usual one.
- `tvs/devices.json` has the devices that came in with a code, for 30 days: a name and a hash of the cookie, never the
  cookie. The file does not let anybody in.
- Each TV has one queue: a command waits for the one before it, and `tvs` says for what. The keys of the drawn
  remote wait for nothing.
- When you delete `service.sock`, the service makes it again. When you move the folder of the TVs, the service ends, and
  the next command starts one in the new place.
- A program in the network can hold at most 64 connections to the view, and one that says nothing is closed after 30 seconds.
- When you use `tvs` from two folders with different code, the service with the other code is replaced as soon as it has
  nothing to do. `tvs list` names the other folder.

## The quick start

Once for each version, in `tvs get` or in the first start, `tvs` boots the TV without Samsung's own devices (the screen, OpenGL, the
remote) and stops it before its window manager starts. QEMU cannot save what these devices hold, and here they hold
nothing yet. The memory and the disk of this TV go to `images/<version>/saved-*`. Each start loads them into a TV that
has the devices, sets the clock, and lets the window manager start. `tvs` makes a new save when the disk, the settings
or your processor change. The programs in a save were started for the graphics card or for the processor, so each of
the two has a save of its own (`-gpu`, `-software`; about 3 GB each). With less than 4 GB of free disk only the one in
use is kept. A save that does not load in time is tried once more at the next start, because the computer can have been
busy; one that is damaged is made again. You can delete a `saved-*` folder at any time.

`tvs keep` copies the disk that the TV was started from, and QEMU writes into the copy what the TV changed since then. QEMU
removes the name of the file that it wrote, so `tvs` gives it a second name and keeps the first. The copy has a quick
start of its own beside it, in `images/<version>/kept/<name>`.

The answer to "does the graphics card draw a correct picture?" is kept in `.card` until the computer or the driver
changes. Delete the file to ask again.

## The end of a start

`tvs start` returns when the TV draws and answers commands. Some seconds later Samsung's programs open two more windows: Home,
and the viewer of Live TV. An app that is open by then would be covered, so `tvs install`, `open`, `devmode` and `check`
wait until the TV says that its start is over. You do not have to wait yourself.

The TV says it with the file `/run/tvs.settled`. The program that makes it is [settle.sh](settle.sh). It runs in the TV after
each start of its system, also after a restart from inside, and has a comment for each thing that it repairs. One of them
ends a wait of Samsung's programs for a tuner, which the emulator does not have. Its last steps end Live TV and wait for the
network. To see what it did: `tvs shell <version> 'systemctl status tvs-settle'`.

## A power cut

`tvs restart` cuts the power of a TV, as when somebody pulls the plug. The TV starts again from its own disk: apps and what
they saved are there, and what a program had not written to the disk yet is lost. The emulator itself goes on, because it
holds all that the TV changed since `tvs start`, so the TV keeps its display and its port. It takes 8 to 14 seconds until
Home is there and everything is quiet, on Tizen 3.0 and 4.0 16 to 26.

## Memory

A TV has 2 GB. Of your computer's memory, a TV that does nothing takes 0.8 to 1 GB up to Tizen 6.0 and about 1.5 GB on
Tizen 9 and 10, and 1.7 GB there while a video plays. The emulator keeps each page that the TV ever touched, so a TV
grows when an app uses memory. In its first minute `tvs` counts a TV with 1.5 GB, which it soon has. When your computer has less than a third of its memory free, each TV gives back what it
does not use, once a minute. With systemd, each TV also has a memory group of its own with a limit: when memory ends,
a TV stops, and not your terminal.

Versions that are downloaded or saved at the same time each reserve their disk space first: the one for which there is
no room is refused at once. The files in `images/.promises` say who reserved how much. Homes whose `images` folder is a
link to the same folder count together, and each disk and each save is made once for all of them.

## The files

| File                                                     | What it does                                                   |
| -------------------------------------------------------- | -------------------------------------------------------------- |
| `tvs`                                                    | The command                                                    |
| `service.py`, `client.py`                                | The service that owns the TVs, and the way to it               |
| `computer.py`                                            | `tvs setup`: what this computer needs, and the repair          |
| `windows.ps1`                                            | Sets up a Linux in Windows 11 and runs `tvs setup` in it       |
| `images.py`                                              | Downloads from Samsung, and prepares the disk of a version     |
| `patch-image.sh`, `disk.py`, `guest-agent.sh`            | The changes to the copy of the disk                            |
| `settle.sh`                                              | What a TV needs after each start; it runs in the TV            |
| `tv.py`, `rootsh.py`                                     | Start and stop a TV, run a command in it, install an app       |
| `check.py`                                               | `tvs check`: starts an app many times and names what fails     |
| `run.sh`, `display.sh`, `gpu-probe.py`                   | Run the emulator on a hidden display, and choose who draws     |
| `devtools.py`                                            | Reaches the DevTools of an app through the TV's developer port |
| `sign.py`                                                | Signs an app                                                   |
| `fleet.py`                                               | The state of each TV, its reasons as codes, and the changes    |
| `keys.py`, `view.py`, `view.html`, `enter.html`, `qr.py` | The remote and the live view                                   |
| `standin.py`                                             | `tvs standin`: the REST port and the remote socket of a TV     |
| `test_emulators.py`                                      | Tests that need no TV: `python3 emulators/test_emulators.py`   |
