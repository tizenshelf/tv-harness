# The view

For a person who uses `tvs view`: the keys, and how to open the view on your phone or another computer.

## Keys and the mouse

- The page shows the TVs that run. Below them, **Start a TV** has the other versions.
- Click a TV to choose it. Your keyboard is then its remote: arrows, `Enter` is OK, `Esc` is Back, `H` is
  Home, `Space` is Play, `+` and `-` are the volume.
- Click the chosen TV again, or press `G`, to open it: it is then large, with a remote beside it and the other
  versions in a line below it. **All TVs**, or `G`, goes back.
- `A`, or **All TVs** at **Keys go to**, sends your keys to every TV.
- Below the chosen TV: **Install**, **Picture** (saves the screen as a file) and **Stop**, which asks once more.
- `1` to `9` and `0` choose the first to the tenth TV that runs.
- Drop a `.wgt` file on a TV to install it.

A TV that downloads or starts says so in its place, with the time that a start usually takes on this computer. A TV
that did not start, or that stopped by itself, says why, with one button that helps.

Only you can open the view, until you say otherwise: `tvs view` opens it once with a key in the address, and your
browser keeps it. A page that says "Open it with: tvs view" does not have it. `tvs view off` closes the view, and not the TVs.

## On your phone or another computer

`tvs share`, or **Use on your phone** in the view, opens the TVs to the other devices in your network:

- **Phone or tablet**: scan the QR code. Tap a TV to open it. There, use the remote, or swipe on the picture for an
  arrow key and tap it for OK. Push the line of the other TVs sideways, and tap one to go to it.
- **Another computer**: open the address that `tvs share` shows, and type the six digits. The address is the
  computer's name in the network (such as `fedora.local:8790`) when the network knows it, and its numbers beside
  it. A code opens the view once. The next device gets a new code.

A device that came in can come back for 30 days without a code. Press **Use on your phone** again to see the
devices: click a name to change it. **Remove** takes one device out: its picture stops at once, and the QR code and the
digits change. **Copy link** gives the link of the QR code, to send to your other device.

Who has the code or the link can control the TVs and install apps on them. Use it only in a network that you
trust: the connection is not encrypted. After ten wrong codes, only the QR code opens it, until you press **New digits**.

`tvs share off` closes it at once, also for a device that is connected: that device then shows "The sharing
is off", and comes back when you share again. It closes by itself when nobody used it for two hours. It does not
open on a computer that is on the internet without a router.

The device does not reach it: the view says after 20 seconds what to do. Allow TCP port 8790 in your computer's
firewall, and check that the Wi-Fi is not a guest network.
