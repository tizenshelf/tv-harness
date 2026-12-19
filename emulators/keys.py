#!/usr/bin/env python3
# keys.py <display> <key> ...: presses keys on the TV on that display, one after the other. The keys are
# the buttons of the remote that the emulator draws beside the screen, which every Tizen version
# takes (a Tizen 9 TV gets nothing from the emulator's keyboard). Other words: sleep=<seconds> and
# click=<x>,<y> (a point of the 1920x1080 screen).
# keys.py --hold <display>: reads "down <key>", "click <x> <y>" and "up" from stdin, one per line, and
# answers each with "ok"; the view keeps one open per TV, so that a key can be held.
import ctypes, sys, time

SCREEN = (12, 12)  # where the TV's screen starts on the display; run.sh puts the window there
REMOTE = {"Up": (1992, 116), "Down": (1992, 192), "Left": (1954, 154), "Right": (2030, 154), "OK": (1992, 154),
          "Back": (1962, 213), "Home": (1992, 227), "Play": (2022, 213), "VolumeUp": (1970, 250), "VolumeDown": (1970, 266),
          "ChannelUp": (2014, 250), "ChannelDown": (2014, 266)}
PRESS_S = 0.08  # the TV misses a shorter one


class Display:
    def __init__(self, name):
        # never the desktop: these clicks must not reach the person's own screen
        if int(name[1:]) < 77:
            sys.exit("display %s is not a TV's: the TVs have :77 and up" % name)
        self.x, self.t = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libXtst.so.6")
        self.x.XOpenDisplay.restype = ctypes.c_void_p
        self.d = ctypes.c_void_p(self.x.XOpenDisplay(name.encode()))
        if not self.d:
            sys.exit("no display " + name)
        self.since = 0

    def down(self, at):
        self.t.XTestFakeMotionEvent(self.d, -1, at[0], at[1], 0)
        self.t.XTestFakeButtonEvent(self.d, 1, 1, 0)
        self.x.XFlush(self.d)
        self.since = time.time()

    def up(self):
        time.sleep(max(0, self.since + PRESS_S - time.time()))
        self.t.XTestFakeButtonEvent(self.d, 1, 0, 0)
        self.x.XFlush(self.d)


def on_screen(x, y):
    return SCREEN[0] + min(max(int(x), 0), 1919), SCREEN[1] + min(max(int(y), 0), 1079)


if __name__ == "__main__" and sys.argv[1:2] == ["--hold"]:
    display = Display(":" + sys.argv[2])
    for line in sys.stdin:
        what, *rest = line.split()
        if what == "up":
            display.up()
        else:
            display.down(REMOTE[rest[0]] if what == "down" else on_screen(*rest))
        print("ok", flush=True)
elif __name__ == "__main__":
    display = Display(":" + sys.argv[1])
    for n, word in enumerate(sys.argv[2:]):
        if word.startswith("sleep="):
            time.sleep(float(word[6:]))
            continue
        if n:
            time.sleep(0.3)  # the page moves its focus before the next key
        display.down(on_screen(*word[6:].split(",")) if word.startswith("click=") else REMOTE[word])
        display.up()
