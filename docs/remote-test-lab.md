# Real TVs: Samsung's REST server and Remote Test Lab

This page tells what a Samsung TV gives a program on its network, how the emulators give the same,
and what Samsung's Remote Test Lab can and cannot test.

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
internet: the screen in the browser, a remote, and `sdb` through Samsung's `sdbproxy`. We tried it
on 21 December 2026 to test an installer on each Tizen version. It does not fit that purpose:

- The TVs (in Suwon, Korea) have a network of their own. They cannot reach your computer or your
  phone, so an installer on your side cannot talk to them as it does at home.
- The TVs show a limited Smart Hub with no Apps, so the Developer Mode dialog (1 2 3 4 5 in Apps)
  does not open.
- `sdb` through `sdbproxy` (RTL TV Tools 1.0.16, July 2022, the current download) connected on at
  least one TV of each version from 5.0 to 10.0, but failed at random on others; one TV failed in
  the morning and worked in the afternoon.
- Where `sdb` worked, `GET /api/v2/` gave Developer Mode on, with the Host PC IP 127.0.0.1 or an
  address of the lab.
- 20 free credits a day, 1 credit is 15 minutes, a booking is 30 minutes or more; an early end
  gives the unused credits back. Each session starts with a restart of the TV.

Use it to look at an app on a real TV of a given year. For an installer, use the emulators and a
TV on your own network.
