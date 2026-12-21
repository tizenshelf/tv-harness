# Real TVs: Samsung's REST server and Remote Test Lab

This page tells what a Samsung TV gives a program on its network, how the emulators give the same,
and how to use real TVs in Samsung's Remote Test Lab from a script.

## Samsung's REST server in the emulator images

A real TV answers on port 8001: `GET /api/v2/` gives the TV's data, and
`/api/v2/channels/samsung.remote.control` is the remote-control socket.

| Tizen         | Server in the image                               | What `tvs` does                                                                          |
| ------------- | ------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| 3.0 to 5.0    | Samsung's `msf-server`. It needs `remote-server`. | The start runs `systemctl start remote-server msf-server`. `tvs standin` forwards to it. |
| 5.5 and later | Removed from the image.                           | `tvs standin` answers from the TV's own state.                                           |

- `developerMode` and `developerIP` in `GET /api/v2/` are the values that the TV had when it
  started last. Samsung's server reads them when it starts. A change in the Developer Mode dialog
  shows only after a restart (measured on 5.0). The stand-in gives the same.
- The remote socket is silent: a key gets no answer.
  A program cannot see from the socket if a key had an effect. Read the screen or `GET /api/v2/`.
- Port 8002 (TLS) needs Samsung's certificate. The stand-in does not serve it. An installer then
  uses 8001, as with a TV from before 2018.

## Remote Test Lab

Samsung's Remote Test Lab (<https://developer.samsung.com/remotetestlab>) lends real TVs over the
internet. You see the screen in the browser, you have a remote, and you can connect `sdb`.

- The TVs are in Suwon, Korea: 2019 Q80 (Tizen 5.0), 2020 QT80 (5.5), 2021 QA80 (6.0), 2022 QB80
  and The Sero (6.5), 2023 QC80 (7.0), 2024 Q80D (8.0), 2025 QN80F (9.0), 2026 QN80H (10.0). There
  is no Tizen 3.0, 4.0 or 7.5. `rtl list` shows the list of today.
- You need a Samsung account. You get 20 credits each day. 1 credit is 15 minutes. A booking is
  30 minutes or more. When you end a session early, the full unused credits come back.
- Each session starts with a restart of the TV (about 25 seconds).
- The TV has its own network. It cannot reach your computer or your phone.

### Install Samsung's RTL TV Tools on Linux

`sdb` to a Remote Test Lab TV goes through Samsung's `sdbproxy`. It comes in the "RTL TV Tools"
extension of Tizen Studio.

1. Install the Tizen Studio command-line tools (the "web CLI" installer, not the IDE):

   ```sh
   sh web-cli_Tizen_Studio_6.1_ubuntu-64.bin --accept-license ~/tizen-studio
   ```

   The installer is at <https://download.tizen.org/sdk/Installer/tizen-studio_6.1/>.

2. Download the Ubuntu zip of the RTL TV Tools from the SDB guide page of Remote Test Lab.
3. Add it and install it with the package manager:

   ```sh
   cd ~/tizen-studio/package-manager
   ./package-manager-cli.bin extra --add -n RTL-TV-Tools -f /path/to/the.zip
   ./package-manager-cli.bin install --accept-license TV-SAMSUNG-Extension-RTL-TV-Tools
   ```

   This puts `sdbproxy` and its own `sdb` in `~/.sdbproxy/`.

### The `rtl` command

`rtl` (`rtl/rtl.mjs` in this repository) does the steps of the web page from a script. It uses a
Chromium with a browser profile of its own in `~/.local/share/tv-harness/rtl-profile`. You sign in
one time; after that, the commands need no window and no person. The profile keeps the sign-in as
any browser does. `rtl` never reads or keeps your password.

```sh
node rtl/rtl.mjs login            # a window opens: sign in to Samsung; it closes when you are in
node rtl/rtl.mjs list             # TVs by model, year and Tizen version, free now; your credits
node rtl/rtl.mjs book QN80F       # book a free TV for 30 minutes (2 credits) and open its view
node rtl/rtl.mjs shot tv.png      # a picture of the view
node rtl/rtl.mjs key "Home,ArrowDown*2,Enter"
node rtl/rtl.mjs sdb              # connect sdb to the TV
node rtl/rtl.mjs ns sdb shell 0 getduid
node rtl/rtl.mjs end              # end early; unused credits come back
```

- `book <model>` takes a part of the model name (`QN80F`) or a Tizen version (`9.0`).
  `--minutes 45` books more time, in steps of 15.
- `key` sends the view's remote keys: Home, Back, Enter, ArrowUp, ArrowDown, ArrowLeft,
  ArrowRight, the digits 0 to 9, VolumeUp, VolumeDown, Mute, ChannelUp, ChannelDown, ChannelList,
  More, PlayPause.
- `open` opens the view of the TV that is booked again, for example after a crash.
- Each command says what it did. When a step fails, it gives the one command that does the step
  again.
- The browser stays open in the background between commands. `rtl end` stops it.

### sdb without a conflict with the emulators

Samsung's `sdb` starts a server on ports 26099 and 26097 of all addresses. When it starts, this
server connects to every Tizen emulator on the computer (ports 26101, 26111, and so on). Then an
app on an emulator cannot reach its own `sdbd`.

So `rtl sdb` never starts that server on the computer itself:

1. It runs a copy of `sdbproxy` in `~/.local/share/tv-harness/rtl-sdb/`. In that folder, the
   `sdb` that `sdbproxy` calls is a stand-in.
2. `sdbproxy` opens a local port to the TV (a random port, given in its `sdb connect` call). The
   stand-in starts a network namespace (`unshare -rn`) and a relay from that port in the namespace
   to the same port outside it.
3. The real `sdb` server runs in the namespace. It sees the TV and nothing else.

`rtl ns <command>` runs a command in that namespace: `sdb` and the ports of `sdb forward` are
there. For example:

```sh
node rtl/rtl.mjs ns sdb forward tcp:18001 tcp:8001
node rtl/rtl.mjs ns curl -s http://127.0.0.1:18001/api/v2/
```

The namespace needs unprivileged user namespaces (`unshare -rn` must work for your user).

### Known problems

- `rtl sdb` sometimes stops at "failed to connect". On 21 December 2026 it worked on at least
  one TV of each version from 5.0 to 10.0, and it failed on some 8.0, 9.0 and 10.0 TVs. One 10.0
  TV failed in the morning and worked in the afternoon, so it is not one bad TV. Samsung's
  download of the RTL TV Tools is still version 1.0.16 from July 2022, the version that `rtl`
  uses. The cause is not known. Book another TV, or try again later.
- The site ends a booking only when the TV's view is closed. `rtl end` closes the view first and
  then ends the booking.
- The 9.0 TVs showed a limited Smart Hub: the left menu has Search, Home, Connected Devices and Settings,
  but no Apps. So the Developer Mode dialog (1 2 3 4 5 in Apps) is not available that way.
