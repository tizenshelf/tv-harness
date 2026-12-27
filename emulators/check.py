"""tvs check: starts an app again and again on a TV, looks at every picture, and names who failed: the app, the TV or this tool."""
import json, operator, os, re, statistics, struct, subprocess, tempfile, threading, time, uuid, zipfile, zlib

import client
from images import HERE, Problem

W, H, RATE = 320, 180, 20  # the pictures that are read: size, and how many a second
HOME_S = 35  # Home's key is pressed again after this long: Tizen 7 loses a key now and then
HOME_LONGEST_S = 300  # Home does not take the screen when it has not come after this long
STILL_S = 1  # the TV's own picture stands still when it did not change for this long
LONGEST_S = 30  # a start that shows nothing for this long has failed
DUMPS = "ls /opt/usr/share/crash/dump /opt/share/crash/dump 2>/dev/null | grep _"
DARK, LIGHT = bytes(value >= 16 for value in range(256)), bytes(value <= 235 for value in range(256))
SIGNALS = {4: "SIGILL", 5: "SIGTRAP", 6: "SIGABRT", 7: "SIGBUS", 8: "SIGFPE", 11: "SIGSEGV"}


def same(a, b):
    """Two pictures show the same thing: a clock or a moving line does not make them different."""
    a, b = a[1::12], b[1::12]
    return sum(map(abs, map(operator.sub, a, b))) < 6 * len(a)


def dark(picture, percent=1):
    """Black, but for a mark of the TV's own, such as the sign for no sound: under 1 % of it is not."""
    return picture.translate(DARK).count(1) * 100 < percent * len(picture)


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
    if start.get("gone"):
        return "TV", start["gone"]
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
        picture = first = screen.picture()
        since = 0
        for n in range(10 * RATE):
            picture = screen.picture()
            if not same(picture, first):
                first, since = picture, n
            if n - since >= STILL_S * RATE:
                break
        return picture
    finally:
        screen.close()


def home(version, display):
    client.press(version, ["Home"])
    return still(display)


def since(kernel_log, mark):
    """What the kernel said after the mark of this start. None when the mark is gone: its log is a ring, and a TV fills it."""
    found = kernel_log.find(mark)
    return None if found < 0 else kernel_log[found:]


def in_front(version, pid):
    """The app's window has the keys, by the TV's window manager."""
    said, _ = client.shell(version, "enlightenment_info -topvwins 2>/dev/null | awk '$4 == %d { for (i = 5; i < NF; i++) if ($i == \"O\") print \"front\" }'" % pid)
    return "front" in said


def left(version, display, pid):
    """Presses Home until the app no longer has the keys and no longer fills the screen. On Tizen 6.5 Home answers nothing
    for 30 seconds after it came, when an app covers it, and for longer after many starts. On Tizen 6.0 Home takes the keys
    and leaves the app's picture: a return to an app that was never out of sight shows nothing new, and is not one."""
    app, end = still(display), time.monotonic() + HOME_LONGEST_S
    while time.monotonic() < end:
        client.press(version, ["Home"])
        late = time.monotonic() + HOME_S
        while time.monotonic() < late:
            if not in_front(version, pid):
                return not same(still(display), app)
            time.sleep(0.3)
    return False


def display_of(version):
    tv = client.running().get(version)
    if not tv or not tv["display"]:
        raise Problem("Tizen %s stopped" % version)
    return tv["display"]


def one(version, app, back, watch, folder):
    """One start. back: the app runs, Home is pressed, and the app is opened again. Else the app is closed first, and the
    start is from Home: a TV that shows black after an app has ended gets the Home key."""
    start, pictures = {"crashes": [], "dumps": [], "pid": None, "alive": False, "first": None}, []
    find = "P=$(grep -ls 'bin/[%s]%s' /proc/[0-9]*/cmdline | head -n 1); P=${P#/proc/}; echo ${P%%/*}" % (app[0], app[1:])
    mark, screen, log, seen = "tvs-mark-" + uuid.uuid4().hex, None, "", []
    try:
        display = display_of(version)
        if back:
            start["was"] = int(client.shell(version, find)[0].strip() or 0)
            start["home"] = left(version, display, start["was"])
        else:
            client.close(version, app)
            if dark(still(display)):
                start["dark"] = dark(home(version, display))
        if start.get("home", True):
            dumps = client.shell(version, "dlogutil -c >/dev/null 2>&1; echo %s > /dev/kmsg; %s" % (mark, DUMPS))[0].split()
            screen = Screen(display)
            before = screen.picture()
            answer = []
            ask = threading.Thread(target=lambda: answer.append(client.shell(version, "su owner -c 'app_launcher -s %s' 2>&1 | tail -n 1" % app)[0].strip()), daemon=True)
            begun, last, shown = time.monotonic(), None, None
            ask.start()
            while time.monotonic() - begun < (LONGEST_S if shown is None else shown + watch):
                picture = screen.picture()
                at = time.monotonic() - begun
                what = seen[-1][1] if picture == last else kind(picture, before)
                if not seen or seen[-1][1] != what:
                    seen.append((round(at, 2), what))
                    pictures.append(picture)
                if shown is None and what == "app":
                    shown = at
                last = picture
            seen.append((round(time.monotonic() - begun, 2), "end"))
            screen.close()
            ask.join(60)
            start.update(read(seen, kind(before, before)), seen=seen, answer=answer[0] if answer else "")
            if "not avai" in start["answer"]:
                raise Problem("%s is not installed on Tizen %s\n       tvs apps %s lists what is" % (app, version, version))
            pid = re.search(r"pid = (\d+)", start["answer"])
            start["pid"] = int(pid.group(1)) if pid else None
            after, _ = client.shell(version, "[ -d /proc/%d ] && echo alive; dmesg | sed -n '/%s/,$p'; echo ==; %s" % (start["pid"] or 0, mark, DUMPS))
            log, new = after.split("\n==\n") if "\n==\n" in after else (after, "")
            if since(log, mark) is None:
                raise OSError("the kernel's log lost the mark of this start: a crash would not be seen")
            start.update(alive=after.startswith("alive"), crashes=crashes(since(log, mark)), dumps=[name for name in new.split() if name not in dumps])
    except TimeoutError as error:
        start["tool"] = str(error)
    except Problem as error:  # every later start would say the same
        start["gone"] = str(error).splitlines()[0]
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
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
            log = client.shell(version, "dlogutil -v time -d 2>/dev/null | cut -c1-300 | tail -n 8000 | tail -c 1900000", 120)[0] + "\n" + log
        except (Problem, OSError) as error:
            log = "the TV gave no log: %s\n%s" % (error, log)
        with open(os.path.join(folder, "tv.log"), "w") as file:
            file.write(log)
    start["folder"] = folder
    return start


def check(version, app, count, watch, folder):
    """Cold starts, then returns from Home. {"version", "starts": [...], "returns": [...]} The first start that finds no TV or no app is the last."""
    result = {"version": version, "starts": [], "returns": []}
    for back, name, seconds in ((False, "starts", watch), (True, "returns", 3)):
        if back and all(start.get("dark") for start in result["starts"]):
            result["no_home"] = True  # black also after the Home key, each time: nothing to return from
            break
        for n in range(count):
            try:
                client.settled(version)
                client.shell(version, WATCH)
                if back and not (result[name] or result["starts"])[-1].get("alive"):
                    client.shell(version, "su owner -c 'app_launcher -s %s' >/dev/null 2>&1; sleep 5" % app)  # a return needs an app that runs
            except (Problem, OSError):
                pass  # the start itself says that the TV does not answer
            result[name].append(one(version, app, back, seconds, os.path.join(folder, "tizen-%s-%s-%02d" % (version, name[:-1], n + 1))))
            if "gone" in result[name][-1]:
                return result
            if back and n == 2 and not any(run.get("home", True) for run in result[name]):
                result["returns"], result["no_home"] = [], True  # Home never took the screen: not 20 presses to say it again
                break
    try:
        client.shell(version, UNWATCH)
        client.close(version, app)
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


FILMS = {  # the films of video.html, each 3 seconds of a moving test picture, and how ffmpeg makes it
    "h264.mp4": ["-c:v", "libx264", "-profile:v", "baseline", "-pix_fmt", "yuv420p", "-movflags", "faststart"],
    "vp9.webm": ["-c:v", "libvpx-vp9", "-pix_fmt", "yuv420p"],
    "h264-parts.mp4": ["-c:v", "libx264", "-profile:v", "baseline", "-pix_fmt", "yuv420p", "-g", "30", "-movflags", "frag_keyframe+empty_moov+default_base_moof"],
    "vp9-parts.webm": ["-c:v", "libvpx-vp9", "-pix_fmt", "yuv420p", "-g", "30", "-dash", "1"],
    "sound-parts.mp4": ["-f", "lavfi", "-i", "sine=duration=3", "-c:v", "libx264", "-profile:v", "baseline", "-pix_fmt", "yuv420p", "-g", "30", "-c:a", "aac", "-movflags", "frag_keyframe+empty_moov+default_base_moof"],
    "av1-parts.mp4": ["-c:v", "libsvtav1", "-pix_fmt", "yuv420p", "-g", "30", "-movflags", "frag_keyframe+empty_moov+default_base_moof"],
}
VIDEO_APP = "TvsVideo01.App"
VIDEO_CONFIG = """<?xml version="1.0" encoding="UTF-8"?>
<widget xmlns="http://www.w3.org/ns/widgets" xmlns:tizen="http://tizen.org/ns/widgets" id="http://example.org/tvs-video" version="1.0.0" viewmodes="maximized">
  <tizen:application id="%s" package="%s" required_version="2.3"/>
  <content src="index.html"/>
  <name>tvs video</name>
  <tizen:profile name="tv-samsung"/>
</widget>
""" % (VIDEO_APP, VIDEO_APP.split(".")[0])


def video_app(path):
    """The app that plays the films: video.html, and the films made here with ffmpeg."""
    with tempfile.TemporaryDirectory() as work, zipfile.ZipFile(path, "w") as app:
        app.writestr("config.xml", VIDEO_CONFIG)
        app.write(os.path.join(HERE, "video.html"), "index.html")
        for name, how in FILMS.items():
            made = subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=30:duration=3", *how, os.path.join(work, name)], capture_output=True, text=True)
            if made.returncode:
                raise Problem("ffmpeg could not make %s: %s" % (name, made.stderr.strip()[-300:]))
            app.write(os.path.join(work, name), name)


def video(version):
    """What the video app says on a TV where it is installed: per film, what the TV says it plays and what played."""
    try:
        client.settled(version)
        client.open_with_devtools(version, VIDEO_APP)
        end = time.monotonic() + 90
        while time.monotonic() < end:
            rows = client.evaluate(version, "JSON.stringify(window.result||null)")
            if rows and rows != "null":
                return {"version": version, "films": json.loads(rows)}
            time.sleep(1)
        return {"version": version, "tool": "the video app gave no result in 90 seconds"}
    except (OSError, TimeoutError, Problem) as error:
        return {"version": version, "tool": str(error)}
    finally:
        try:
            client.close(version, VIDEO_APP)
        except (OSError, TimeoutError, Problem):
            pass


# The emulator of Tizen 5.5 says yes to AV1 and has no decoder for it, although its table of decoders names none: the
# cause is not known. A website that asks first then sends AV1 and stays black. On 5.5, for a test of a website's
# video, the page answers "no", as a TV without AV1 does. The later versions say no themselves (patch-image.sh).
# An app may show the website in a frame of its own page: each window that the page may look into is told, and asked.
WINDOWS = "var windows=[];(function add(w){try{w.document.body}catch(e){return}windows.push(w);for(var i=0;i<w.frames.length;i++)add(w.frames[i])})(window);"
NO_AV1 = "(function(){" + WINDOWS + """windows.forEach(function(w){if(w.__tvsNoAv1)return;w.__tvsNoAv1=1;var av1=/av01/;
if(w.MediaSource){var s=w.MediaSource.isTypeSupported.bind(w.MediaSource);w.MediaSource.isTypeSupported=function(t){return !av1.test(t)&&s(t)}}
var p=w.HTMLMediaElement.prototype,c=p.canPlayType;p.canPlayType=function(t){return av1.test(t)?'':c.call(this,t)};
var m=w.navigator.mediaCapabilities;if(m&&m.decodingInfo){var d=m.decodingInfo.bind(m);m.decodingInfo=function(q){
return av1.test(JSON.stringify(q))?Promise.resolve({supported:false,smooth:false,powerEfficient:false}):d(q)}}})})()"""
PLAYING = "(function(){" + WINDOWS + """var all=[],said='no video element';
windows.forEach(function(w){all=all.concat([].slice.call(w.document.querySelectorAll('video')))});for(var i=0;i<all.length;i++){var v=all[i];
if(v.currentTime>0.5&&v.videoWidth>0&&!v.paused)return JSON.stringify({plays:v.videoWidth+'x'+v.videoHeight});
said='a video element with '+(v.error?'error '+v.error.code:v.currentSrc?'a source, not playing':'no source')}return JSON.stringify({why:said})})()"""


def video_site(version, app, seconds):
    """Opens a website's app and waits until one of its videos plays: a person, or tvs key, chooses it."""
    try:
        client.settled(version)
        client.open_with_devtools(version, app)
        begun, said = time.monotonic(), {}
        while time.monotonic() - begun < seconds:
            # Asked again each second, so a page that loads anew can ask about AV1 before it is told no.
            # DevTools can add a script to every new document, but only while one connection stays open.
            if version == "5.5":
                client.evaluate(version, NO_AV1)
            said = json.loads(client.evaluate(version, PLAYING))
            if "plays" in said:
                return {"version": version, "site": "a video plays (%s) %d s after the app opened" % (said["plays"], time.monotonic() - begun)}
            time.sleep(1)
        return {"version": version, "site": "no video played in %d s (%s)" % (seconds, said.get("why", ""))}
    except (OSError, TimeoutError, Problem, ValueError) as error:
        return {"version": version, "tool": str(error)}


def video_line(result):
    if "site" in result:
        return "Tizen %-4s %s" % (result["version"], result["site"])
    if "tool" in result:
        return "Tizen %-4s tool: %s" % (result["version"], result["tool"])
    words = ["%s: %s" % (row["film"], "plays" if row["plays"] else ("says yes, does not play (%s)" if row["says"] else "refused (%s)") % row["why"]) for row in result["films"]]
    return "Tizen %-4s %s" % (result["version"], " | ".join(words))
