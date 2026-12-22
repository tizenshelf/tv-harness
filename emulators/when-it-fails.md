# When it fails

For a person whose TV does not start, or whose app behaves in another way than on a real TV: the repairs,
and the known differences between an emulator and a TV.

## If something goes wrong

| You see                                                | Do this                                                                                          |
| ------------------------------------------------------ | ------------------------------------------------------------------------------------------------ |
| A TV does not start                                    | Read `logs/run.log` in `~/.local/share/tv-harness/emulators/tvs/<version>`                       |
| "stopped by itself"                                    | The emulator crashed or was killed. When the memory was full, this is said. Start the TV again   |
| "did not finish its start"                             | The service was ended while it started the TV. Start the TV again                                |
| "stands still: the disk is full"                       | Free some space. The TV goes on at the next command, or by itself while the view is open         |
| "another tvs is in the way"                            | A halted `tvs` holds the ports. Run the command that is below it                                 |
| "the quick start failed"                               | Nothing: the TV boots as a real one does, and the next start makes a new save                    |
| "The graphics card is not used"                        | Run the command that is below it, then stop and start the TV. An update can cause this           |
| "an app with this id from another author is installed" | Add `--replace`. This also removes the data of that app                                          |
| "Open it with: tvs view"                               | Run `tvs view`: it gives this browser the key of the view                                        |
| "waiting: the service runs the code of ..."            | Nothing: another folder of `tvs` is at work. Your command goes on when that is done              |
| You cannot install programs (an immutable system)      | Put `weston`, `Xwayland` and the libraries in `~/.local/share/tv-harness/emulators/programs/usr` |

## A program is missing

`tvs start` names the programs that are missing. Install them:

| System         | Command                                                                                                                          |
| -------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| Fedora         | `sudo dnf install weston xorg-x11-server-Xwayland xorg-x11-server-Xvfb ffmpeg-free e2fsprogs openssl sdl12-compat libv4l pixman` |
| Debian, Ubuntu | `sudo apt install weston xwayland xvfb ffmpeg e2fsprogs openssl libsdl1.2debian libv4l-0 libpixman-1-0 libxtst6`                 |
| Arch           | `sudo pacman -S weston xorg-xwayland xorg-server-xvfb ffmpeg e2fsprogs openssl sdl12-compat v4l-utils pixman libxtst`            |

The graphics card draws the TVs when a test picture on it is correct. If not, the processor draws, which is
slower: `tvs start`, `tvs list` and the view say so, with the reason and the command that repairs it. `TVS_GRAPHICS=software tvs start 9` does not use the card.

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
- `tvs devmode` works on Tizen 3.0, 4.0, 5.0, 8, 9 and 10. On 5.5, 6.0, 6.5 and 7, 1 2 3 4 5 in Apps opens no
  Developer Mode dialog here, and `tvs devmode` stops before it sends other keys. On 3.0, start the TV with `--live-tv`:
  without it, Apps goes to the background at once.
- `tvs standin` does not serve port 8002: only Samsung has a certificate for it. An installer then uses port 8001, as with
  a TV from before 2018. The REST answer has the fields that the installer reads; other fields of a real TV are missing.
- On Tizen 10, Home comes over an app that you open before Home is complete. The app still runs: open it again.
- Samsung's Home can show white text on a white button. An arrow key repairs it.
