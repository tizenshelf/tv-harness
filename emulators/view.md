# The view

For a person who uses `tvs view`: the keys, and how to open the view on your phone or another computer.

## Keys and the mouse

- The bar has the ten versions. A dot shows that a version runs. Click a version to start it or to choose it.
- **All** shows the TVs side by side. **One** shows one TV, large. `G` changes between them.
- Click a TV to choose it. Your keyboard is then its remote: arrows, `Enter` is OK, `Esc` is Back, `H` is
  Home, `Space` is Play, `+` and `-` are the volume.
- `A`, or **Keys to all TVs**, sends your keys to every TV.
- `R`, or the button with the remote, shows a remote beside the TVs.
- Below the chosen TV: **Install app**, **Picture** (saves the screen as a file) and **Stop**.
- On a touch screen, swipe for an arrow key and tap for OK.
- Drop a `.wgt` file on a TV to install it.

A TV that downloads or starts says so in its place. A TV that did not start, or that stopped by itself,
says so, with **Start again** and **Close**.

Only you can open the view, until you say otherwise: `tvs view` opens it once with a key in the address, and your
browser keeps it. A page that says "Open it with: tvs view" does not have it. `tvs view off` closes the view, and not the TVs.

## On your phone or another computer

`tvs share`, or **Share** in the view, opens the TVs to the other devices in your network:

- **Phone or tablet**: scan the QR code. **All** is a page of TVs: pinch for more or fewer of them, tap one to
  open it. There, swipe on the picture for an arrow key and tap it for OK. The button with the remote hides it.
- **Another computer**: open the address that `tvs share` shows, and type the six digits. The address is the
  computer's name in the network (such as `fedora.local:8790`) when the network knows it, and its numbers below
  it. A code opens the view once. The next device gets a new code.

**Share** in the view opens a panel under it (a click beside it or `Esc` closes it). It shows who is connected. **Remove** takes one device out: its picture stops at once, and
the QR code and the digits change. **Copy link** gives the link of the QR code, to send to your other device.

Who has the code or the link can control the TVs and install apps on them. Use it only in a network that you
trust: the connection is not encrypted. After ten wrong codes, only the QR code opens it.

`tvs share off` closes it at once, also for a device that is connected: that device then shows "The sharing
is off". It closes by itself when nobody used it for two hours. The next time there are new codes. It does not
open on a computer that is on the internet without a router.

The device does not reach it: allow TCP port 8790 in your computer's firewall, and check that the Wi-Fi is not a
guest network.
