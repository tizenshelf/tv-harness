# When it fails

For a person whose TV does not start, or whose app behaves in another way than on a real TV: the repairs,
and the known differences between an emulator and a TV.

## If something goes wrong

| You see                                                | Do this                                                                                        |
| ------------------------------------------------------ | ---------------------------------------------------------------------------------------------- |
| A TV does not start                                    | Read `logs/run.log` in `~/.local/share/tv-harness/emulators/tvs/<version>`                     |
| "stopped by itself"                                    | The emulator crashed or was killed. When the memory was full, this is said. Start the TV again |
| "did not finish its start"                             | The service was ended while it started the TV. Start the TV again                              |
| "stands still: the disk is full"                       | Free some space. The TV goes on by itself                                                      |
| "another tvs is in the way"                            | A halted program of `tvs` holds the ports. Run the command that is below it                    |
| "the service that owns the TVs hangs"                  | Run the command that is below it. The TVs go on                                                |
| "tvs cannot write to"                                  | Make that folder yours, or set `TVS_HOME` to a folder that is                                  |
| "screen does not answer"                               | The hidden display of that TV hangs. Stop and start the TV: the others go on                   |
| "the disk of Tizen ... could not be prepared"          | Start it again. When it fails again, delete the folder that is named: it is downloaded again   |
| "the quick start failed"                               | Nothing: the TV boots as a real one does. The next start tries it again, or makes a new save   |
| "The graphics card is not used"                        | Run the command that is below it, then stop and start the TV. An update can cause this         |
| "an app with this id from another author is installed" | Add `--replace`. This also removes the data of that app                                        |
| "Open it with: tvs view"                               | Run `tvs view`: it gives this browser the key of the view                                      |
| "waiting for Tizen ..., which finishes its start"      | Nothing: an app that is opened now would be covered by Home. It goes on when Home is there     |
| "the start of Tizen ... is not over"                   | Look at the TV with `tvs view`, then stop and start it                                         |
| "the window manager of Tizen ... hangs"                | Run `tvs restart` with that version. Nothing is drawn on a TV without it                       |
| "waiting: the service runs the code of ..."            | Nothing: another folder of `tvs` is at work. Your command goes on when that is done            |
| Something fails only on a kept TV (`--from`)           | A kept TV has the repairs of the day on which it was kept. Keep it again                       |
| "/dev/kvm" or "virtualisation"                         | Run `tvs setup`: it says which of the possible causes it is, and repairs it where it can       |

## A program is missing

`tvs setup` names what is missing, installs it after one yes, and installs a program again that is there but does not run.
It knows Fedora, Debian, Ubuntu, Arch and openSUSE. On a system where nothing can be installed (Silverblue, Bazzite, SteamOS,
NixOS) or that has another C library (Alpine), it gives the two commands for a box: a Fedora in a container that sees your files.

The graphics card draws the TVs when a test picture on it is correct. If not, the processor draws, which is
slower: `tvs start`, `tvs list` and the view say so, with the reason and the command that repairs it. `TVS_GRAPHICS=software tvs start 9` does not use the card.

## An emulator is not a TV

- It shows about 30 pictures a second. A TV shows 60. Measure speed with the harness or on a TV.
- Live TV goes off when the TV has started: here it only shows a test picture, and it uses the processor and the video
  scaler. If your app uses `tizen.tvwindow`, start the TV with `--live-tv`.
- H.264, VP8 and VP9 play from a file, H.264 over HTTP with AVPlay, and H.264 and VP9 through Media Source
  Extensions. These did not work: on Tizen 3.0 VP9 through Media Source Extensions, on 7 each film with sound through them,
  on 8 and 9 VP8 files, on 10 VP8 and VP9 files.
- On Tizen 3.0 the screen is black until you open an app or press the Home key. This is normal here.
- On Tizen 4.0 "Not For Sale" is beside Home. It is a part of Samsung's Live TV, and apps cover it.
- On Tizen 4.0 an app whose page is drawn only once can fail to come to the screen: 9 of 120 starts did, on a computer that
  was not busy. The browser of the TV loses the word that the page is drawn, and the TV waits for it. A page that is drawn again,
  for example by a short animation, came in all of 120 starts. We do not know whether a real TV does this too.
- The emulator of Tizen 5.0 can end by itself when a web app closes, for example a store that replaces itself: about 1 in 15 did.
  Its log then says "yagl_object_map_get: Assertion". Start the TV again. In the TV each thread of an app sends its drawing calls
  in groups of its own, and one can end a texture that another one still uses. The driver can send each call at once
  (`YAGL_MAX_CALL_SIZE=1`). Then the emulator stays, but on a busy computer a page showed a change 2 to 3 seconds later.
- `tvs devmode` works on Tizen 3.0, 4.0, 5.0, 8, 9 and 10. On 5.5, 6.0, 6.5 and 7, 1 2 3 4 5 in Apps opens no
  Developer Mode dialog here, and `tvs devmode` stops before it sends other keys.
- `tvs standin` does not serve port 8002: only Samsung has a certificate for it. An installer then uses port 8001, as with
  a TV from before 2018. The REST answer has the fields that the installer reads; other fields of a real TV are missing.
- Samsung's Home can show white text on a white button. An arrow key repairs it.
