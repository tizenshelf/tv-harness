#!/usr/bin/env python3
# keys.py <display>: presses keys on the TV on that display, for the view, which keeps one open per TV so that a
# key can be held. The keys are the buttons of the remote that the emulator draws beside the screen, which every
# Tizen version takes (a Tizen 9 TV gets nothing from the emulator's keyboard).
# It reads "down <key>", "click <x> <y>" (a point of the 1920x1080 screen) and "up" from stdin, one per line, and
# answers each with "ok", or with why the TV did not get it.
import ctypes, sys, time

SCREEN = (12, 12)  # where the TV's screen starts on the display; run.sh puts the window there
REMOTE = {"Up": (1992, 116), "Down": (1992, 192), "Left": (1954, 154), "Right": (2030, 154), "OK": (1992, 154),
          "Back": (1962, 213), "Home": (1992, 227), "Play": (2022, 213), "VolumeUp": (1970, 250), "VolumeDown": (1970, 266),
          "ChannelUp": (2014, 250), "ChannelDown": (2014, 266)}
PRESS_S = 0.08  # the TV misses a shorter one
NO_REMOTE = "the TV's remote does not answer. Stop the TV and start it again"
PRESSED = 1 << 8  # X's sign for the first button of the mouse


class Display:
    def __init__(self, name: str) -> None:
        # never the desktop: these clicks must not reach the person's own screen
        if int(name[1:]) < 77:
            sys.exit("display %s is not a TV's: the TVs have :77 and up" % name)
        self.x, self.t = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libXtst.so.6")
        self.x.XOpenDisplay.restype = ctypes.c_void_p
        self.x.XDefaultRootWindow.restype = ctypes.c_ulong
        self.d = ctypes.c_void_p(self.x.XOpenDisplay(name.encode()))
        if not self.d:
            sys.exit("no display " + name)
        self.root = ctypes.c_ulong(self.x.XDefaultRootWindow(self.d))
        self.since = 0.0

    def pointer(self) -> tuple[tuple[int, int], int, bool]:
        """Where the pointer is, the window under it (0: none), and if its button is down."""
        root, window, state = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_uint()
        x, y, inside_x, inside_y = (ctypes.c_int() for _ in range(4))
        self.x.XQueryPointer(self.d, self.root, *map(ctypes.byref, (root, window, x, y, inside_x, inside_y, state)))
        return (x.value, y.value), window.value, bool(state.value & PRESSED)

    def down(self, at: tuple[int, int]) -> str:
        """The button is pressed only where a key is: at another place it would be a touch on the TV's screen."""
        self.t.XTestFakeMotionEvent(self.d, -1, at[0], at[1], 0)
        there, window, held = self.pointer()
        if there != at:
            return NO_REMOTE
        if not window:
            return "the TV is still starting. Press it again in a few seconds"
        if held:  # somebody else's key, or one that was never let go
            self.t.XTestFakeButtonEvent(self.d, 1, 0, 0)
        self.t.XTestFakeButtonEvent(self.d, 1, 1, 0)
        self.since = time.time()
        return "ok" if self.pointer()[2] else NO_REMOTE

    def up(self) -> str:
        time.sleep(max(0, self.since + PRESS_S - time.time()))
        self.t.XTestFakeButtonEvent(self.d, 1, 0, 0)
        return NO_REMOTE if self.pointer()[2] else "ok"


def on_screen(x: str, y: str) -> tuple[int, int]:
    return SCREEN[0] + min(max(int(x), 0), 1919), SCREEN[1] + min(max(int(y), 0), 1079)


if __name__ == "__main__":
    display = Display(":" + sys.argv[1])
    for line in sys.stdin:
        what, *rest = line.split()
        print(display.up() if what == "up" else display.down(REMOTE[rest[0]] if what == "down" else on_screen(rest[0], rest[1])), flush=True)
    if display.pointer()[2]:
        display.up()  # the view was ended while a key was down: the TV would go on with it
