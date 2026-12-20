"""tvs check: starts an app again and again on a TV, looks at every picture, and names who failed: the app, the TV or this tool."""
import operator, os, re, statistics, struct, subprocess, sys, threading, time, uuid, zlib

import tv
from images import HERE, Problem

W, H, RATE = 320, 180, 20  # the pictures that are read: size, and how many a second
HOME_S = 6  # how long Home may take to come after its key
STILL_S = 1  # the TV's own picture stands still when it did not change for this long
LONGEST_S = 30  # a start that shows nothing for this long has failed
DUMPS = "ls /opt/usr/share/crash/dump /opt/share/crash/dump 2>/dev/null | grep _"
DARK, LIGHT = bytes(value >= 16 for value in range(256)), bytes(value <= 235 for value in range(256))
SIGNALS = {4: "SIGILL", 5: "SIGTRAP", 6: "SIGABRT", 7: "SIGBUS", 8: "SIGFPE", 11: "SIGSEGV"}


def same(a, b):
    """Two pictures show the same thing: a clock or a moving line does not make them different."""
    a, b = a[1::12], b[1::12]
    return sum(map(abs, map(operator.sub, a, b))) < 6 * len(a)


def dark(picture):
    """Black, but for a mark of the TV's own, such as the sign for no sound: under 1 % of it is not."""
    return picture.translate(DARK).count(1) * 100 < len(picture)


def kind(picture, before):
    """black, white, tv (what the TV showed before the launch) or app (anything else)."""
    if dark(picture):
        return "black"
    if picture.translate(LIGHT).count(1) * 100 < len(picture):
        return "white"
    return "tv" if same(picture, before) else "app"


def read(seen, before):
    """From [(seconds, kind)] of one start: when the app's first picture came, and the seconds of black and of white, each
    as [before that picture, after it]. Black on a TV that was black before the launch counts from the first other picture."""
    first = next((at for at, what in seen if what == "app"), None)
    result, counts = {"first": first, "black": [0, 0], "white": [0, 0]}, False
    for (at, what), (until, _) in zip(seen, seen[1:]):
        counts = counts or what not in ("tv", before)
        if counts and what in ("black", "white"):
            result[what][first is not None and at > first] += until - at
    for colour in ("black", "white"):
        result[colour] = [round(seconds, 2) for seconds in result[colour]]
    return result


# Run in the TV before the starts. The kernel then tells this script which process it ended for a fault, and the script
# writes it to the kernel's log; the name there is the thread's. A crash handler that the TV has goes on after it.
WATCH = """O=$(cat /proc/sys/kernel/core_pattern); case "$O" in *tvs-core*) exit 0;; "|"*) N=${O#|};; *) N=;; esac
echo "$O" > /run/tvs-core.was; echo 'echo "tvs-crash $1 $2 $3" > /dev/kmsg; shift 3; [ $# -eq 0 ] || exec "$@"' > /run/tvs-core
echo "|/bin/sh /run/tvs-core %p %s %e $N" > /proc/sys/kernel/core_pattern"""
UNWATCH = "[ ! -e /run/tvs-core.was ] || { cat /run/tvs-core.was > /proc/sys/kernel/core_pattern; rm /run/tvs-core.was; }"


def crashes(kernel_log):
    """[(signal, process id, thread)] of the programs that the kernel ended for a fault."""
    return [(SIGNALS.get(int(signal), "signal " + signal), int(pid), thread) for pid, signal, thread in re.findall(r"tvs-crash (\d+) (\d+) (\S+)", kernel_log)]


def blame(start):
    """None for a good start. Else (who, why): "app", "TV" or "tool"."""
    if start.get("tool"):
        return "tool", start["tool"]
    if start.get("home") is False:
        return "TV", "Home did not take the screen, so the return was not tested"
    crashed = ", ".join("%s got %s" % (program, signal) for signal, _, program in start["crashes"])
    crashed = ", ".join(filter(None, [crashed, start["dumps"] and "crash reports: " + " ".join(start["dumps"])]))
    if not start["pid"]:
        return "TV", "the TV did not start it: " + (crashed or start["answer"] or "no answer")
    own = next((signal for signal, pid, _ in start["crashes"] if pid == start["pid"]), None)
    if not start["alive"] or (start.get("was") or start["pid"]) != start["pid"]:
        ended = "its process ended" if not start["alive"] else "the TV started a new process (the old one was %d)" % start["was"]
        own = own or next((signal for signal, pid, _ in start["crashes"] if pid == start.get("was")), None)
        return ("TV", "%s: the TV's browser got %s" % (ended, own)) if own else ("app", ended + " without a fault in the TV" + (" (%s)" % crashed if crashed else ""))
    if start["first"] is None:
        return ("TV", "nothing of the app came to the screen; " + crashed) if crashed else ("app", "it ran and showed nothing in %d seconds" % LONGEST_S)
    return None


def png(path, picture):
    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
    rows = b"".join(b"\0" + picture[y * W * 3:(y + 1) * W * 3] for y in range(H))
    with open(path, "wb") as file:
        file.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


class Screen:
    """The pictures of a TV's screen, as they come."""

    def __init__(self, display):
        self.film = subprocess.Popen(["ffmpeg", "-loglevel", "quiet", "-probesize", "32", "-f", "x11grab", "-draw_mouse", "0", "-framerate", str(RATE),
                                      "-video_size", "1920x1080", "-i", ":%d+12,12" % display, "-vf", "scale=%d:%d:flags=area" % (W, H),
                                      "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], stdout=subprocess.PIPE)

    def picture(self):
        data = self.film.stdout.read(W * H * 3)
        if len(data) < W * H * 3:
            raise OSError("no picture of the TV's screen (ffmpeg ended)")
        return data

    def close(self):
        self.film.kill()
        self.film.wait()


def still(display):
    """Waits until the TV's picture stands still, 10 seconds at most, and returns it."""
    screen = Screen(display)
    try:
        first, since = screen.picture(), 0
        for n in range(10 * RATE):
            picture = screen.picture()
            if not same(picture, first):
                first, since = picture, n
            if n - since >= STILL_S * RATE:
                break
        return picture
    finally:
        screen.close()


def home(display):
    subprocess.run([sys.executable, os.path.join(HERE, "keys.py"), str(display), "Home"], check=True)
    return still(display)


def since(kernel_log, mark):
    """What the kernel said after the mark of this start. None when the mark is gone: its log is a ring, and a TV fills it."""
    found = kernel_log.find(mark)
    return None if found < 0 else kernel_log[found:]


def in_front(version, pid):
    """The app's window has the keys, by the TV's window manager."""
    said, _ = tv.shell(version, "enlightenment_info -topvwins 2>/dev/null | awk '$4 == %d { for (i = 5; i < NF; i++) if ($i == \"O\") print \"front\" }'" % pid)
    return "front" in said


def left(version, display, pid):
    """Presses Home until the app no longer has the keys and no longer fills the screen. Home comes seconds late on some
    TVs, and loses a key on others: each press gets HOME_S, and there are two. On Tizen 6.0 Home takes the keys and
    leaves the app's picture: a return to an app that was never out of sight shows nothing new, and is not one."""
    app = still(display)
    for _ in range(2):
        subprocess.run([sys.executable, os.path.join(HERE, "keys.py"), str(display), "Home"], check=True)
        late = time.time() + HOME_S
        while time.time() < late:
            if not in_front(version, pid):
                return not same(still(display), app)
            time.sleep(0.3)
    return False


def one(version, app, back, watch, folder):
    """One start. back: the app runs, Home is pressed, and the app is opened again. Else the app is closed first, and the
    start is from Home: a TV that shows black after an app has ended gets the Home key."""
    display, start, pictures = tv.running()[version]["display"], {"crashes": [], "dumps": [], "pid": None, "alive": False, "first": None}, []
    find = "P=$(grep -ls 'bin/[%s]%s' /proc/[0-9]*/cmdline | head -n 1); P=${P#/proc/}; echo ${P%%/*}" % (app[0], app[1:])
    mark, screen, log = "tvs-mark-" + uuid.uuid4().hex, None, ""
    try:
        if back:
            start["was"] = int(tv.shell(version, find)[0].strip() or 0)
            start["home"] = left(version, display, start["was"])
        else:
            tv.close(version, app)
            if dark(still(display)):
                start["dark"] = dark(home(display))
        if start.get("home", True):
            dumps = tv.shell(version, "dlogutil -c >/dev/null 2>&1; echo %s > /dev/kmsg; %s" % (mark, DUMPS))[0].split()
            screen = Screen(display)
            before = screen.picture()
            answer = []
            ask = threading.Thread(target=lambda: answer.append(tv.shell(version, "su owner -c 'app_launcher -s %s' 2>&1 | tail -n 1" % app)[0].strip()), daemon=True)
            begun, seen, last, shown = time.time(), [], None, None
            ask.start()
            while time.time() - begun < (LONGEST_S if shown is None else shown + watch):
                picture = screen.picture()
                at = time.time() - begun
                what = seen[-1][1] if picture == last else kind(picture, before)
                if not seen or seen[-1][1] != what:
                    seen.append((round(at, 2), what))
                    pictures.append(picture)
                if shown is None and what == "app":
                    shown = at
                last = picture
            seen.append((round(time.time() - begun, 2), "end"))
            screen.close()
            ask.join(60)
            start.update(read(seen, kind(before, before)), seen=seen, answer=answer[0] if answer else "")
            if "not avai" in start["answer"]:
                raise Problem("%s is not installed on Tizen %s\n       tvs apps %s lists what is" % (app, version, version))
            pid = re.search(r"pid = (\d+)", start["answer"])
            start["pid"] = int(pid.group(1)) if pid else None
            after, _ = tv.shell(version, "[ -d /proc/%d ] && echo alive; dmesg | sed -n '/%s/,$p'; echo ==; %s" % (start["pid"] or 0, mark, DUMPS))
            log, new = after.split("\n==\n") if "\n==\n" in after else (after, "")
            if since(log, mark) is None:
                raise OSError("the kernel's log lost the mark of this start: a crash would not be seen")
            start.update(alive=after.startswith("alive"), crashes=crashes(since(log, mark)), dumps=[name for name in new.split() if name not in dumps])
    except (OSError, TimeoutError, subprocess.CalledProcessError, ValueError) as error:
        start["tool"] = str(error) or type(error).__name__
    finally:
        if screen:
            screen.close()
    failed = blame(start)
    if failed:
        start["who"], start["why"] = failed
    os.makedirs(folder, exist_ok=True)
    for n, picture in enumerate(pictures):
        png(os.path.join(folder, "%02d-%05.2fs-%s.png" % (n, seen[n][0], seen[n][1])), picture)
    if failed:
        try:  # the TV's own log of this start, and what the kernel said
            log = tv.shell(version, "dlogutil -v time -d 2>/dev/null | cut -c1-300 | tail -n 8000", 120)[0] + "\n" + log
        except (OSError, TimeoutError) as error:
            log = "the TV gave no log: %s\n%s" % (error, log)
        with open(os.path.join(folder, "tv.log"), "w") as file:
            file.write(log)
    start["folder"] = folder
    return start


def check(version, app, count, watch, folder):
    """Cold starts, then returns from Home. {"version", "starts": [...], "returns": [...]}"""
    result = {"version": version, "starts": [], "returns": []}
    for back, name, seconds in ((False, "starts", watch), (True, "returns", 3)):
        if back and all(start.get("dark") for start in result["starts"]):
            result["no_home"] = True  # black also after the Home key, each time: nothing to return from
            break
        for n in range(count):
            try:
                tv.shell(version, WATCH)
                if back and not (result[name] or result["starts"])[-1].get("alive"):
                    tv.shell(version, "su owner -c 'app_launcher -s %s' >/dev/null 2>&1; sleep 5" % app)  # a return needs an app that runs
            except (OSError, TimeoutError):
                pass  # the start itself says that the TV does not answer
            result[name].append(one(version, app, back, seconds, os.path.join(folder, "tizen-%s-%s-%02d" % (version, name[:-1], n + 1))))
            if back and n == 2 and not any(run.get("home", True) for run in result[name]):
                result["returns"], result["no_home"] = [], True  # Home never took the screen: not 20 presses to say it again
                break
    try:
        tv.shell(version, UNWATCH)
        tv.close(version, app)
    except (Problem, OSError, TimeoutError):
        pass
    return result


def line(result):
    """What a person reads about one TV."""
    parts, bad = [], []
    for name in ("starts", "returns"):
        runs = result[name]
        if not runs:
            parts += ["returns not tested: Home does not take the screen on this TV"] if name == "returns" and result.get("no_home") else []
            continue
        times = [run["first"] for run in runs if run["first"] is not None and "who" not in run]
        text = "%d %s: %d good" % (len(runs), name, sum("who" not in run for run in runs))
        if times:
            text += ", first picture %.1f s (%.1f to %.1f)" % (statistics.median(times), min(times), max(times))
        for colour in ("black", "white"):
            longest = [sum(run[colour]) for run in runs if colour in run and sum(run[colour])]
            if longest:
                text += ", %s in %d (up to %.2f s)" % (colour, len(longest), max(longest))
        parts.append(text)
        bad += ["    %s %d: %s: %s  %s" % (name[:-1], n + 1, run["who"], run["why"], run.get("folder", "")) for n, run in enumerate(runs) if "who" in run]
    return "\n".join(["Tizen %-4s %s" % (result["version"], " | ".join(parts))] + bad)
