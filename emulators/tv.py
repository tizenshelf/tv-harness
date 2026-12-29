"""One emulated TV: start it, know what runs, run a command in it, install an app, stop it."""
import base64, collections, contextlib, contextvars, fcntl, functools, glob, hashlib, http.server, os, re, secrets, shutil, signal, socket, struct, subprocess, sys, tempfile, threading, time, zipfile, zlib
from typing import Any, Callable, Iterator, Optional

import computer, devtools, images, rootsh, sign
from images import HERE, HOME, LOW_DISK_MB, NoAnswer, Problem, Refused, free_disk, reason

TVS = os.path.join(HOME, "tvs")
WORK = os.path.join(HOME, "work")  # apps on their way to a TV: /tmp is often memory. The service empties it at its start
MOST = 10  # the emulator has ports for ten
TV_MB = 2048  # the memory that a TV has
MEMORY_MB = 1800  # what one TV takes: 1510 with nothing open and 1675 with video (Tizen 9 and 10); an older TV takes 800 to 1100
GROWS_S, GROWN_MB = 60, 1500  # a TV is ready with 1000, and has this much when Home is complete, 40 seconds later
KEEP_MB = 3000  # what stays free for the person's own programs
SPARE_MB = 600  # what a TV keeps free when it gives memory back: its next app does not have to wait for it
INSTALL = {
    "dnf": "sudo dnf install weston xorg-x11-server-Xwayland xorg-x11-server-Xvfb ffmpeg-free e2fsprogs openssl gawk sdl12-compat libv4l pixman libXtst libSM xcb-util-wm xcb-util-image xcb-util-renderutil",
    "apt": "sudo apt install weston xwayland xvfb ffmpeg e2fsprogs openssl gawk libsdl1.2debian libv4l-0 libpixman-1-0 libxtst6 libsm6 libxcb-icccm4 libxcb-image0 libxcb-render-util0",
    "pacman": "sudo pacman -Syu --needed weston xorg-xwayland xorg-server-xvfb ffmpeg e2fsprogs openssl gawk sdl12-compat v4l-utils pixman libxtst libsm xcb-util-wm xcb-util-image xcb-util-renderutil",
    "zypper": "sudo zypper install weston xwayland xorg-x11-server-Xvfb ffmpeg e2fsprogs openssl gawk libSDL-1_2-0 libv4l2-0 libpixman-1-0 libXtst6 libSM6 libxcb-icccm4 libxcb-image0 libxcb-render-util0",
}
WITH_CARD = {
    "dnf": "sudo dnf install weston xorg-x11-server-Xwayland",
    "apt": "sudo apt install weston xwayland",
    "pacman": "sudo pacman -Syu --needed weston xorg-xwayland",
    "zypper": "sudo zypper install weston xwayland",
}
CONFIG = """[[VARIABLES]]
skin_path={skin}
vms_path={tvs}
vm_name={version}
[[QEMU_OPTIONS]]
-M maru-x86-machine
-enable-kvm
-smp 4
-m {memory}
-rtc base=utc
-usb
-vga none
-drive file={disk},format=raw,if=none,index=0,id=drive{kept}
-device virtio-blk-pci,drive=drive
-drive file={swap},format=raw,if=none,index=1,id=swap{kept}
-device virtio-blk-pci,drive=swap
-netdev user,id=net0
-device virtio-net-pci,netdev=net0
-chardev file,path={folder}/logs/serial.log,id=con0
-device isa-serial,chardev=con0
-chardev socket,path={folder}/root.sock,server,nowait,id=con1
-device isa-serial,chardev=con1
-monitor unix:{folder}/monitor.sock,server,nowait
-device virtio-serial
-device virtio-balloon-pci,deflate-on-oom=on,addr=0x1e
{devices}-display maru_qt,rendering=onscreen,resolution=1920x1080,dpi=254
-L {program}/data/bios
-kernel {kernel}
"""
# Samsung's own devices: the screen, OpenGL, the remote. QEMU cannot save what they hold.
DEVICES = """-device vigs,backend=gl,wsi=vigs_wsi,vram_size=268435456
-device yagl,wsi=vigs_wsi
-device virtio-maru-evdi-pci
-device virtio-maru-esm-pci
-device virtio-maru-hwkey-pci
-device virtio-maru-keyboard-pci
-device virtio-maru-touchscreen-pci
-device virtio-maru-power-pci
-device virtio-maru-sensor-pci
-device virtio-maru-jack-pci
-device codec-pci
"""
# Run in a TV that is held before its window manager: ends when the same jobs wait and the processor is idle, 4 times in a row.
QUIET = """same=0; last=; for n in $(seq 200); do
jobs=$(systemctl list-jobs --no-legend --no-pager | grep running | sort); a=$(head -n 1 /proc/stat); sleep 0.25; b=$(head -n 1 /proc/stat)
set -- $a; idle=$5; all=$(($2+$3+$4+$5+$6+$7+$8)); set -- $b; idle=$(($5-idle)); all=$(($2+$3+$4+$5+$6+$7+$8-all))
if [ "$jobs" = "$last" ] && [ $((idle*100)) -ge $((all*88)) ]; then same=$((same+1)); else same=0; fi; last=$jobs
[ $same -lt 4 ] || exit 0; done; exit 1"""
# Run in a TV that came back from disk: its clock, other random numbers than the last time, Samsung's devices, which it
# now sees for the first time, and the window manager. Tizen 3.0 draws only on the card that the firmware switched on
# (boot_vga), and no firmware has seen this one. The loaders, from which each app starts, and the media server looked for
# the screen when there was none: when the window manager is up they are ended, and the TV starts new ones. Only when they are
# gone does the viewer of Live TV start (patch-image.sh): it was started in one of them, and ended with it. settle.sh, in
# the TV, does the rest: it waits for /run/tvs.go too.
GO = """date -s @%d >/dev/null; echo %s > /dev/urandom; %s; echo 1 > /sys/bus/pci/rescan
echo 1 > /run/tvs.vga; mount --bind /run/tvs.vga /sys/bus/pci/devices/0000:00:06.0/boot_vga
touch /run/tvs.go; for n in $(seq 600); do [ ! -e /run/.wm_ready ] || break; sleep 0.05; done; [ -e /run/.wm_ready ] || exit 1
old=$(pidof wrt-loader launchpad-loader volt-loader dotnet-loader dotnet-launcher muse-server); kill -9 $old 2>/dev/null
for one in $old; do while [ -e /proc/$one ]; do sleep 0.02; done; done; touch /run/tvs.awake"""


def read(path):
    try:
        with open(path, errors="replace") as file:
            return file.read()
    except OSError:
        return ""


def folder(version):
    return os.path.join(TVS, version)


def running() -> dict[str, dict[str, Any]]:
    """The TVs that run, by version: process, display, port of its sdbd, who draws, age, and if it has booted."""
    found = {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open("/proc/%s/cmdline" % pid, "rb") as file:
                words = file.read().decode(errors="replace").split("\0")
            if not words[0].endswith("emulator-x86_64") or "--conf" not in words:
                continue
            conf = words[words.index("--conf") + 1]
            version = os.path.basename(os.path.dirname(conf))
            path = folder(version)
            # (a home that was moved while the TV ran has its files, and the emulator still names the old place)
            if os.path.realpath(conf) != os.path.realpath(path + "/vm.conf") and (os.path.exists(conf) or read(path + "/ready").strip() != pid):
                continue
            with open("/proc/%s/environ" % pid, "rb") as file:
                display = int(re.search(rb"(?:^|\0)DISPLAY=:(\d+)", file.read()).group(1))
            group, born = (read("/proc/%s/stat" % pid).rsplit(")", 1)[1].split()[n] for n in (2, 19))
            found[version] = {
                "pid": int(pid), "group": int(group), "display": display, "port": 26101 + 10 * (display - 77),
                "ready": read(path + "/ready").strip() == pid, "graphics": read(path + "/graphics").strip(),
                "age": int(float(read("/proc/uptime").split()[0]) - int(born) / os.sysconf("SC_CLK_TCK"))}
        except (OSError, IndexError, AttributeError):
            pass  # it ended while we looked
    return found


def lost_card(graphics: str) -> tuple[str, str]:
    """Why the processor draws a TV that the graphics card should draw, and the command that repairs it: ("", "") when all is well."""
    who, _, why = graphics.partition(": ")
    if who != "software" or why.startswith("asked for"):
        return "", ""
    if re.search("weston|xwayland", why, re.I):
        return why, next((WITH_CARD[m] for m in WITH_CARD if shutil.which(m)), "")
    return why, "sudo usermod -aG render,video $USER" if "may use" in why and glob.glob("/dev/dri/renderD*") else ""


def check_computer(count, taken=0):
    """Says what is missing before anything is downloaded. count: this TV and those whose start is not over, which have
    taken some of their memory already."""
    computer.check()
    free = images.unpromised()
    if free < count * LOW_DISK_MB:
        raise Refused("no-disk", free=max(0, free), needs=count * LOW_DISK_MB)
    young = [version for version, tv in running().items() if tv["ready"] and tv["age"] < GROWS_S]
    need = count * MEMORY_MB + KEEP_MB - taken + sum(max(0, GROWN_MB - memory_of(version)) for version in young)
    if free_memory() < need:
        all_give_back(need)
    if free_memory() < need:
        raise Problem("no-memory", needs=need, each=MEMORY_MB, keep=KEEP_MB, free=free_memory())


def memory_of(version: str) -> int:
    """The MB that the emulator of a TV has now."""
    tv = running().get(version)
    return int((read("/proc/%d/statm" % tv["pid"]).split() or [0, 0])[1]) * os.sysconf("SC_PAGE_SIZE") >> 20 if tv else 0


def free_memory():
    return int(re.search(r"MemAvailable:\s+(\d+)", read("/proc/meminfo")).group(1)) // 1024


grouped: list[str] = []  # what own_group() found: only a good answer is kept, as systemd can be busy at the first one


def own_group() -> list[str]:
    """The words before a command that put it in a memory group of its own, where the computer has systemd. The name of the
    group follows them.

    When memory ends, the system stops one group. Without this it can be the terminal that started the TVs, with all that
    runs in it."""
    if grouped:
        return grouped
    words = ["systemd-run", "--user", "--scope", "--quiet", "-p", "MemoryMax=%dM" % (TV_MB * 3 // 2), "--unit"]
    try:
        if subprocess.run(words + ["tvs-%s" % secrets.token_hex(4), "true"], capture_output=True, timeout=10).returncode == 0:
            grouped.extend(words)
    except (OSError, subprocess.TimeoutExpired):
        pass
    return grouped


def memory_was_full(version: str) -> bool:
    """Is that why the system ended this TV? systemd keeps a group that ended so until it is told to forget it."""
    unit, late = read(folder(version) + "/group").strip(), time.monotonic() + 10
    while unit and time.monotonic() < late:
        said = subprocess.run(["systemctl", "--user", "show", unit, "-p", "ActiveState", "-p", "Result"], capture_output=True, text=True).stdout
        if "=oom-kill" in said:
            subprocess.run(["systemctl", "--user", "reset-failed", unit], capture_output=True)
            return True
        if "=active" not in said and "=deactivating" not in said:
            break
        time.sleep(0.1)
    return False


def taken(port: int, kind: int = socket.SOCK_STREAM) -> bool:
    """Does a program listen on this port, on any address of this computer? The emulator asks in the same way."""
    with socket.socket(socket.AF_INET, kind) as probe:
        if kind == socket.SOCK_STREAM:  # for UDP it would hide a listener that has it too
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("", port))
            return False
        except OSError:
            return True


@contextlib.contextmanager
def free_slot() -> Iterator[int]:
    """The first ten ports, and the display that goes with them, that a TV can have. The emulator chooses for itself, and
    leaves ten out when one of their three has a listener: so those that are passed over here have one while it starts.
    The caller holds ports()."""
    passed, why = [], Refused("no-ports")
    try:
        for n in range(MOST):
            first = 26100 + 10 * n
            try:
                if not any(taken(first + port, kind) for port in (1, 2, 3) for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM)):
                    free_display(77 + n)
                    break
            except Refused as error:
                why = error
            except PermissionError:
                pass  # another user's program left its lock there
            for port in (1, 2, 3):
                with contextlib.suppress(OSError):
                    passed.append(socket.create_server(("", first + port)))
        else:
            raise why
        yield n
    finally:
        for one in passed:
            one.close()


SHARED = "/tmp"  # not TMPDIR, which two programs of one person can have different


def ports() -> images.Lock:
    """One start or stop at a time on this computer: the ports and the displays are the computer's, whatever TVS_HOME is."""
    return images.Lock("tvs-ports-%d" % os.getuid(), SHARED, 120)  # two users of one computer can still meet


def boot_turn(say):
    """A booting TV takes 3 to 5 cores, a booted one less than 1: a quarter of the cores boot at once."""
    turns = max(1, (os.cpu_count() or 4) // 4)
    while True:
        say("starting", step="wait")  # ends here when somebody stopped the TV
        for number in range(turns):
            file = open(os.path.join(HOME, ".boot%d.lock" % number), "w")
            try:
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return file
            except OSError:
                file.close()
        time.sleep(0.3)


def start(version, say, graphics="auto", live_tv=False, source=""):
    """Returns when an app can be installed on the TV. say() is told each step, and raises Refused when somebody stops the TV.

    Once per version, the TV is booted without Samsung's devices, held before its window manager, and saved to disk.
    A start loads that save into a whole TV. When that does not work, the TV boots as a real one does.
    The card and the processor have a save each. Who draws is known when the display is up (run.sh): a start that finds no
    save for it ends, and the save is made.
    source: the name of a kept TV, whose disk takes the place of the plain one."""
    stop(version)  # what a start left that did not finish
    files = images.prepare(version, say, kept_tvs(version)[source] if source else "")
    save = saved(version, files[0])
    try:
        keep_once(version, files, save, say, graphics)
        if boot(version, files, say, graphics, live_tv, save):
            return loaded(save + "-" + drawn_by(version))
        if not os.path.exists(save + "-" + drawn_by(version)):
            keep_once(version, files, save, say, graphics, drawn_by(version))
            if boot(version, files, say, graphics, live_tv, save):
                return loaded(save + "-" + drawn_by(version))
        shutil.rmtree(save + "-" + drawn_by(version), ignore_errors=True)
    except Refused:
        raise
    except (Problem, OSError, subprocess.CalledProcessError) as error:
        too_late(save + "-" + drawn_by(version), isinstance(error, TimeoutError))
        tell, failed = say, reason(error)
        say = lambda state, **facts: tell(state, save_failed=failed, **facts)
    if boot(version, files, say, graphics, live_tv):
        return
    # a driver can pass the test picture and still fail under a whole TV: one more start, without the card
    if not read(folder(version) + "/graphics").startswith("gpu") or graphics != "auto" or not boot(version, files, say, "failed", live_tv):
        why = re.findall(r"^emulator-x86_64: (.*)", read(folder(version) + "/logs/run.log"), re.M)
        raise Problem("emulator-ended", said=re.sub(r"\S*/\S*", "...", why[-1])[:200] if why else "it said nothing")


def too_late(save: str, late: bool) -> None:
    """Removes a save that did not load. One that was only late can be good, on a busy computer: it goes when the next start is late too."""
    if late and os.path.isdir(save) and not os.path.exists(save + "/late"):
        with contextlib.suppress(OSError):
            open(save + "/late", "w").close()
            return
    shutil.rmtree(save, ignore_errors=True)


def loaded(save: str) -> None:
    with contextlib.suppress(FileNotFoundError):
        os.remove(save + "/late")


def ready_to_start(version: str, say: Callable[..., object]) -> None:
    """Makes the first save of a version, so that its first start is as fast as every other."""
    stop(version)
    files = images.prepare(version, say)
    save = saved(version, files[0])
    keep_once(version, files, save, say, "auto")


def drawn_by(version: str) -> str:
    """Who draws the TV that was started last: gpu or software."""
    return read(folder(version) + "/graphics").partition(":")[0]


def kept_tvs(version: str) -> dict[str, str]:
    """The TVs of this version that were kept (tvs keep): the disk of each, by its name."""
    disks = glob.glob(os.path.join(HOME, "images", version, "kept", "*", "disk-*.raw"))
    return {os.path.basename(os.path.dirname(disk)): disk for disk in sorted(disks)}


def started_from(pid: int) -> str:
    """The disk that a TV was started from, as its emulator has it open: it may have no name any more (tvs keep --replace)."""
    for path in glob.glob("/proc/%d/fd/*" % pid):
        with contextlib.suppress(FileNotFoundError):  # it was closed while we looked
            if re.search(r"/disk(-\w+)?\.raw( \(deleted\))?$", os.readlink(path)):
                return path
    raise Problem("the emulator has no disk open")


def keep_disk(version: str, name: str, replace: bool = False) -> None:
    """Keeps the disk of a TV that runs, as it is at this moment, for tvs start --from. The TV goes on."""
    if name in kept_tvs(version) and not replace:
        raise Problem("Tizen %s has a kept TV %s already\n       Replace it: tvs keep %s %s --replace" % (version, name, version, name))
    shell(version, "sync")
    folder_of_all, link = os.path.join(HOME, "images", version, "kept"), folder(version) + "/monitor.sock"
    place, new = os.path.join(folder_of_all, name), os.path.join(folder_of_all, "." + name + ".new")  # kept_tvs does not see the dot
    with images.guard(version):
        shutil.rmtree(new, ignore_errors=True)
        os.makedirs(new)
        try:
            with images.space(4 << 10, new):
                disk = new + "/disk-%s.raw" % secrets.token_hex(5)
                subprocess.run(["cp", "--reflink=auto", "--sparse=always", started_from(running()[version]["pid"]), disk], check=True)
                os.link(disk, disk + ".qemu")  # QEMU removes the name that it is given, as the TV's own file is a temporary one
                # only what the TV changed since its start: the rest is in the copy
                said = monitor(link, 'drive_backup -n drive "%s.qemu" raw' % disk).partition("\n")[2].replace("(qemu) ", "").strip()
                if said:
                    raise Problem("the disk of Tizen %s could not be copied: %s" % (version, re.sub(r"\S*/\S*", "...", said)[:200]))
                while "Type backup" in monitor(link, "info block-jobs"):
                    time.sleep(0.1)
                if free_disk() < LOW_DISK_MB:  # QEMU does not say that a copy met a full disk
                    raise Problem("no-disk", free=free_disk(), needs=LOW_DISK_MB)
                with contextlib.suppress(FileNotFoundError):
                    os.remove(disk + ".qemu")
            shutil.rmtree(place, ignore_errors=True)
            os.rename(new, place)
        finally:
            shutil.rmtree(new, ignore_errors=True)


def saved(version, disk):
    """Where the saves of a version are, without "-gpu" or "-software". The name changes with all that a save depends on: the disk, the machine, the processor."""
    # the name of the disk holds the mark of its contents; its folder is not in it, so a home that was moved keeps its saves
    mark = hashlib.sha1((os.path.basename(disk) + CONFIG + QUIET + read(os.path.join(HERE, "run.sh"))).encode())
    mark.update("".join(sorted(set(re.findall(r"^(?:model name|flags)\s*:.*$", read("/proc/cpuinfo"), re.M)))).encode())
    mark.update(read("/sys/devices/system/clocksource/clocksource0/current_clocksource").encode())
    return os.path.join(os.path.dirname(disk), "saved-" + mark.hexdigest()[:10])


def keep_once(version, files, save, say, graphics, who="*"):
    """TVs of homes that share their images start from the same save: one makes it, and the others wait. who: gpu or software, when that is known."""
    if glob.glob(save + "-" + who):
        return
    with images.guard(version, lambda: say("preparing", step="save")):
        if not glob.glob(save + "-" + who):
            keep(version, files, save, say, graphics)


def keep(version, files, save, say, graphics):
    """Boots a TV up to its window manager and saves it: the memory, the disk and the swap disk."""
    here, new = folder(version), save + ".new"
    with boot_turn(say):
        say("preparing", step="save")
        for old in glob.glob(os.path.join(os.path.dirname(save), "saved-*")):
            if not old.startswith(save + "-") or images.unpromised() < 4 << 10:
                shutil.rmtree(old)
        with images.space(4 << 10, here):
            os.makedirs(new)
            run = launch(version, files, graphics, held=True)
            try:
                wait_ready(here + "/root.sock", lambda: run.poll() is not None, 240)
                if rootsh.run(here + "/root.sock", QUIET, 90)[1]:
                    raise Problem("the held TV did not become quiet")
                # not stopped first: a TV that is saved while it is stopped comes back stopped. QEMU stops it at the end
                for command in ("migrate_set_speed 8G", 'migrate "exec:cat > %s/state"' % new):
                    monitor(here + "/monitor.sock", command)
                if "completed" not in monitor(here + "/monitor.sock", "info migrate"):
                    raise Problem("the TV could not be saved")
                for name in ("disk.raw", "swap.img"):
                    os.replace(os.path.join(here, name), os.path.join(new, name))
                os.replace(new, save + "-" + drawn_by(version))
            finally:
                end(run)
                for name in ("disk.raw", "swap.img"):  # 2 GB, when the save did not come to its end
                    with contextlib.suppress(FileNotFoundError):
                        os.remove(os.path.join(here, name))
                shutil.rmtree(new, ignore_errors=True)


def end(run):
    with ports():  # a port that becomes free while another TV starts would be taken by that one
        end_group(run.pid)


END_S = 10  # for run.sh, which ends the emulator and its display in half a second


def end_group(leader: int) -> bool:
    """Ends run.sh, which leads the group of the emulator and its display and ends them. When it hangs or is gone, all of
    the group: the emulator then has another parent, which can be the person's whole session, so nothing else is ended.
    The caller holds ports(). False: something hangs in the system."""
    if "run.sh" in read("/proc/%d/cmdline" % leader):
        with contextlib.suppress(ProcessLookupError):
            os.kill(leader, signal.SIGTERM)
        gone(leader, END_S)
    with contextlib.suppress(ProcessLookupError):
        os.killpg(leader, signal.SIGKILL)
    return gone(leader, 20)


def monitor(path: str, command: str, seconds: float = 120) -> str:
    """Sends one command to QEMU's monitor and returns its answer."""
    with socket.socket(socket.AF_UNIX) as link:
        link.settimeout(seconds)
        link.connect(path)
        for line in (b"", command.encode() + b"\n"):
            link.sendall(line)
            heard = b""
            while not heard.endswith(b"(qemu) "):
                part = link.recv(65536)
                if not part:
                    raise Problem("the emulator ended")
                heard += part
    return heard.decode(errors="replace")


def give_back(version):
    """Gives the memory that a TV does not use back to this computer. Returns how many MB.

    The emulator keeps each page that the TV ever touched. A balloon in the TV takes the free pages, the emulator drops
    them, and the balloon goes: the TV has all its memory again, and this computer pays for a page when it is used."""
    link = folder(version) + "/monitor.sock"
    free = int(shell(version, "awk '/^MemAvailable/ {print int($2 / 1024)}' /proc/meminfo", 20)[0])
    if free <= SPARE_MB:
        return 0
    size, last = TV_MB, None
    try:
        monitor(link, "balloon %d" % (TV_MB - free + SPARE_MB))
        while size != last:  # until it grows no more
            time.sleep(0.5)
            last, size = size, int(re.search(r"actual=(\d+)", monitor(link, "info balloon")).group(1))
    finally:
        monitor(link, "balloon %d" % TV_MB)
    return TV_MB - size


def all_give_back(need: int) -> None:
    """Asks every TV at once, until enough is free. One that hangs or is busy with an install is not waited for longer than 10 seconds."""
    def ask(version):
        with contextlib.suppress(Problem, OSError, ValueError, AttributeError):  # it stopped, or its answer is no number: it gives nothing
            give_back(version)
    asked = [threading.Thread(target=ask, args=(version,), daemon=True) for version, tv in running().items() if tv["ready"]]
    for one in asked:
        one.start()
    late = time.monotonic() + 10
    while any(one.is_alive() for one in asked) and free_memory() < need and time.monotonic() < late:
        time.sleep(0.1)


def launch(version, files, graphics, held=False, save=None, live_tv=False):
    """Runs the emulator, and returns when its ports are open or when it has ended."""
    disk, kernel, skin = files
    here = folder(version)
    shutil.rmtree(here, ignore_errors=True)
    os.makedirs(here + "/logs")
    # The emulator draws the first remote that it finds, in the order of the disk: give it one only (keys.py).
    shutil.copytree(skin, here + "/skin", ignore=lambda path, names: [n for n in names if os.path.basename(path) == "controller" and n != "Smart(2016)"])
    # A TV writes what it changes to a file that QEMU removes at the end, so a start copies nothing. Only the TV
    # that becomes the save has a disk of its own (a copy that shares its data where the file system can: btrfs, xfs).
    swap = here + "/swap.img"
    if save:
        disk, swap = here + "/save/disk.raw", here + "/save/swap.img"  # run.sh links the save for who draws
    elif held:
        subprocess.run(["cp", "--reflink=auto", "--sparse=always", disk, here + "/disk.raw"], check=True)
        disk = here + "/disk.raw"
    if not save:
        # The images wait 90 seconds for a swap disk with this name.
        with open(here + "/swap.img", "wb") as file:
            file.truncate(1 << 30)
        subprocess.run([shutil.which("mkswap", path=os.environ["PATH"] + ":/usr/sbin:/sbin") or "mkswap", "-q", "-L", "emulator-swap", here + "/swap.img"], check=True)
    with open(here + "/vm.conf", "w") as file:
        file.write(CONFIG.format(skin=here + "/skin", tvs=TVS, version=version, memory=TV_MB, folder=here, disk=disk, swap=swap, kept="" if held else ",snapshot=on", program=images.PROGRAM, kernel=kernel, devices="" if held else DEVICES))
        if save:
            file.write("-incoming exec:cat<%s/save/state\n" % here)
    with ports(), free_slot() as slot:  # the emulator takes the first free port by itself, so one starts at a time
        with open(here + "/logs/run.log", "w") as log:
            group = own_group()
            if group:
                group = group + ["tvs-%s.scope" % secrets.token_hex(4)]
                with open(here + "/group", "w") as file:
                    file.write(group[-1])
            run = subprocess.Popen(group + [os.path.join(HERE, "run.sh"), here, str(slot)], stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
                                   env=dict(os.environ, TVS_HOME=HOME, TVS_PROGRAM=images.PROGRAM, TVS_GRAPHICS=graphics, TVS_KERNEL="tvs_hold" if held else "tvs_live_tv" if live_tv else "", TVS_SAVE=save or ""))
            threading.Thread(target=run.wait, daemon=True).start()  # a program that ended stays in the list of processes until then
        late = time.monotonic() + 60
        while run.poll() is None and not (version in running() and taken(26101 + 10 * slot)):
            if time.monotonic() > late:
                end_group(run.pid)
                raise TimeoutError("the emulator did not open its port")
            time.sleep(0.05)
        if run.poll() is None:
            try:
                only_here(here + "/monitor.sock", 26100 + 10 * slot)
            except (Problem, OSError):  # also a monitor that says nothing: the emulator would run on without an owner
                end_group(run.pid)
                raise
    return run


def free_display(number: int) -> None:
    """Ends what a killed TV left on its display. The caller holds ports() and saw no TV there. An X server that somebody
    else runs is not touched: the TV would be drawn into it."""
    owner = read("/tmp/.X%d-lock" % number).strip()
    if not owner.isdigit() or not os.path.exists("/proc/" + owner):
        for path in ("/tmp/.X%d-lock" % number, "/tmp/.X11-unix/X%d" % number):
            if os.path.exists(path):
                os.remove(path)  # display.sh takes a socket for a display that is ready
        return
    if "TVS_PROGRAM=" not in read("/proc/%s/environ" % owner):
        raise Refused("display-taken", display=number, pid=owner)
    os.killpg(os.getpgid(int(owner)), signal.SIGKILL)
    gone(int(owner), 10)
    free_display(number)


def only_here(link, first):
    """Samsung's emulator opens the TV's developer port, and the one after it, to the whole network. QEMU opens them again for this computer only."""
    for n in (1, 2):
        said = monitor(link, "hostfwd_remove tcp::%d" % (first + n), 20) + monitor(link, "hostfwd_add tcp:127.0.0.1:%d-10.0.2.15:%d" % (first + n, 26100 + n), 20)
        if "removed" not in said or "could not" in said:
            raise Problem("the TV's developer port did not close to the network")


def boot(version, files, say, graphics, live_tv, save=None):
    """One start, from a save or from nothing. False when the emulator ended by itself."""
    root = folder(version) + "/root.sock"
    with boot_turn(say):
        going = functools.partial(say, "starting", step="save" if save else "boot")
        going()
        run = launch(version, files, graphics, save=save, live_tv=live_tv)
        try:
            if save:
                wake(root, run, live_tv)
            elif run.poll() is None:
                wait_ready(root, lambda: run.poll() is not None, 240)
                rootsh.run(root, "date -s @%d >/dev/null" % time.time(), 60)  # some images start in the past, and then no certificate is valid
        except BaseException:
            end(run)
            going()  # a TV that somebody stopped fails too, and its save is good
            raise
        if run.poll() is not None:
            going()
            return False
        with open(folder(version) + "/ready", "w") as file:
            file.write(str(running()[version]["pid"]))
        return True


def restart(version: str, say: Callable[..., object]) -> None:
    """Cuts the power of a TV and starts it again from its own disk. What it had not written yet is lost, as at home.

    The emulator goes on, because it holds what the TV changed (launch). So the TV keeps its display and its port."""
    here, pid = folder(version), running()[version]["pid"]
    ended = lambda: gone(pid, 0)
    cuts[version] += 1
    monitor(here + "/monitor.sock", "system_reset", 20)
    cuts[version] += 1  # a command that began between the two was for the old start too
    os.remove(here + "/ready")
    say("starting", step="boot")
    wait_ready(here + "/root.sock", ended, 240)
    if ended():
        raise Problem("emulator-ended", said="it said nothing")
    rootsh.run(here + "/root.sock", "date -s @%d >/dev/null" % time.time(), 60)  # as in boot()
    with open(here + "/ready", "w") as file:
        file.write(str(pid))


def wake(path, run, live_tv):
    """Waits until a TV is back from disk, gives it its devices and lets it go on."""
    end = time.monotonic() + 30
    while run.poll() is None:
        try:
            # what is sent before the save is loaded is lost: QEMU says when the TV runs
            if "running" in monitor(os.path.dirname(path) + "/monitor.sock", "info status"):
                if rootsh.run(path, GO % (time.time(), secrets.token_hex(64), "touch /run/tvs.live-tv" if live_tv else ":"), 40)[1]:
                    raise TimeoutError("the window manager did not start")
                return
        except OSError:
            pass
        if time.monotonic() > end:
            raise TimeoutError("the save did not load")
        time.sleep(0.02)


def wait_ready(path: str, ended: Callable[[], bool], seconds: float) -> None:
    """Ready: packages are listed and the installer runs, the same process as two seconds before.

    The TV starts its installer late, when Home is up: it is asked for as soon as the root shell answers."""
    end, seen, since, answered = time.monotonic() + seconds, None, 0, False
    while time.monotonic() < end and not ended():
        try:
            text, _ = rootsh.run(path, 'pkgcmd -l 2>/dev/null | grep -c pkgid; [ -e /run/was_ready ] && pidof webappservice '
                                       '|| systemctl start --no-block org.tizen.webappservice', 25 if answered else 3)
            answered = True
        except (OSError, TimeoutError):
            time.sleep(0.3)
            continue
        found = re.fullmatch(r"\s*[1-9]\d*\s+(\d[\d ]*)\s*", text)
        if found and found.group(1) == seen:
            if time.monotonic() - since >= 2:
                return
        else:
            seen, since = found and found.group(1), time.monotonic()
        time.sleep(0.3)
    if not ended():
        raise Problem("the TV did not finish its start in %d seconds" % seconds)


def gone(pid: int, seconds: float) -> bool:
    """Has this process ended? One that waits for its parent to notice has, and in a container nobody may ever notice."""
    late = time.monotonic() + seconds
    while read("/proc/%d/stat" % pid).rpartition(")")[2].split()[:1] not in ([], ["Z"]):
        if time.monotonic() > late:
            return False
        time.sleep(0.05)
    return True


def stop(version: str) -> None:
    tv = running().get(version)
    if tv:
        with ports():  # as end()
            if not (end_group(tv["group"]) and gone(tv["pid"], 20)):
                raise Problem("Tizen %s did not stop\n       Restart this computer: its emulator hangs in the system" % version)
    for name in ("swap.img", "ready", "monitor.sock", "root.sock", "vm.lock"):
        if os.path.exists(os.path.join(folder(version), name)):
            os.remove(os.path.join(folder(version), name))


# The remote's keys by the names of the drawn remote, and the names that the TV gives them. Every other key is named as in
# the TV's own list, /usr/share/X11/xkb/tizen_key_layout.txt (digits are 0 to 9, Red is XF86Red).
KEY_NAMES = {"OK": "Return", "Back": "XF86Back", "Home": "XF86Home", "Play": "XF86AudioPlay", "VolumeUp": "XF86AudioRaiseVolume",
             "VolumeDown": "XF86AudioLowerVolume", "ChannelUp": "XF86RaiseChannel", "ChannelDown": "XF86LowerChannel"}
KEY_GAP_S = 0.3  # the page moves its focus before the next key
LAYOUT = "/usr/share/X11/xkb/tizen_key_layout.txt"


def press(version, names):
    """Presses keys of the remote, one after the other, from inside the TV: on every version, digits too.

    The key goes into the input device of the remote ("wt61p807 rc device"), which the drawn remote uses too: the TV
    cannot tell them apart. "sleep=<seconds>" waits."""
    text, _ = shell(version, "getconf LONG_BIT; cat " + LAYOUT, 20)
    bits, *lines = text.split("\n")
    codes = {line.split()[0]: int(line.split()[1]) for line in lines if len(line.split()) > 1 and line.split()[1].isdigit()}
    # struct input_event: the time (left 0), type, code, value; a key down, a report, a key up, a report. One write for all
    # four: the device refuses a part of an event, and printf wrote a byte 10 (the digit 9) as the end of a line, apart.
    event = "<%sHHi" % ("qq" if bits.strip() == "64" else "ii")
    steps = []
    for name in names:
        if name.startswith("sleep="):
            steps.append("sleep %g" % float(name[6:]))
            continue
        code = codes.get(KEY_NAMES.get(name) or name)
        if code is None:
            raise Problem("Tizen %s has no key %s\n       Keys: %s, and those in %s" % (version, name, " ".join(KEY_NAMES), LAYOUT))
        data = b"".join(struct.pack(event, 0, 0, 1, code, value) + struct.pack(event, 0, 0, 0, 0, 0) for value in (1, 0))
        steps += ["sleep %g" % KEY_GAP_S] * bool(steps) + ["echo %s | base64 -d >&3" % base64.b64encode(data).decode()]
    device = "/dev/input/$(grep -A5 '\"wt61p807 rc device\"' /proc/bus/input/devices | grep -o 'event[0-9]*')"
    said, code = shell(version, "exec 3>%s || exit 1\n%s" % (device, "\n".join(steps)), 20 + len(names) + sum(float(name[6:]) for name in names if name.startswith("sleep=")))
    if code:
        raise Problem("the keys did not reach Tizen %s: %s" % (version, said.strip()[-200:]))


APPS = ("com.samsung.tv.store", "org.volt.apps")  # Samsung's Apps, where 1 2 3 4 5 opens the Developer Mode dialog; the first installed
STEP_WAIT_S = {"apps": 0, "dialog": 1.5, "on": 1, "address": 1, "save": 1.5}  # until the TV has drawn what the step did
APPS_FOCUSED = "aul_test get_status $A 2>&1 | grep -q STATUS_FOCUS"
FIND_APPS = "A=; for a in %s; do app_launcher -l 2>/dev/null | grep -qF \"'$a'\" && A=$a && break; done; [ -n \"$A\" ] || exit 4\n" % " ".join(APPS)


def developer_mode_steps(what, address):
    """The keys of the Developer Mode dialog, in groups: on (turn it on and type the address) or address (only the address).

    The dialog opens with the focus on On (Tizen 3.0, 9) or on OK (4.0, 5.0): two Ups reach On from both. Down goes to the
    first box of the address. The address is typed from its last box to its first, so that the focus ends on the first
    box: from there, Down goes to OK on every version.
    From the last box, Down goes to OK on Tizen 3.0 and to Cancel on 9; a Left back into a box empties it on 3.0."""
    parts = address.split(".")
    if len(parts) != 4 or not all(p.isdigit() and int(p) < 256 for p in parts):
        raise Problem("%s is not an IPv4 address" % address)
    typed = ["Up", "Up", "Down", "Right", "Right", "Right"]
    for n, part in enumerate(reversed(parts)):
        typed += ["Left"] * bool(n) + list(part)
    return [("apps", None), ("dialog", ["1", "2", "3", "4", "5"])] + [("on", ["Up", "Up", "OK"])] * (what == "on") + [("address", typed), ("save", ["Down", "OK"])]


def open_apps(version):
    """Opens Apps anew, without a dialog of an earlier run, and returns when it has had the focus for 3 seconds."""
    settled(version)
    _, code = shell(version, FIND_APPS + """app_launcher -k $A >/dev/null 2>&1; for i in $(seq 150); do
  if %s; then n=$((n+1)); [ $n -lt 15 ] || exit 0; else n=0; [ $((i % 25)) -ne 1 ] || app_launcher -s $A >/dev/null 2>&1; fi; sleep 0.2
done; exit 1""".replace("%s", APPS_FOCUSED), 40)
    if code == 4:
        raise Problem("Tizen %s has no Apps (%s)" % (version, ", ".join(APPS)))
    if code:
        raise Problem("Apps did not keep the focus on Tizen %s in 30 seconds" % version)


def apps_focused(version):
    return shell(version, FIND_APPS + APPS_FOCUSED, 20)[1] == 0


def developer_mode(version):
    """What the TV keeps of Developer Mode: mode ("1" on) and the address."""
    text, _ = shell(version, "vconftool get db/sdk/develop/mode; vconftool get db/sdk/develop/ip")
    found = dict(re.findall(r"db/sdk/develop/(mode|ip), value = (\S+)", text))
    return {"mode": found.get("mode"), "address": found.get("ip")}


def forward(version: str, address: str, port: int, on: bool = True) -> str:
    """Lets a port of the TV answer at an address of this computer, or ends that. Returns what QEMU's monitor says."""
    link = folder(version) + "/monitor.sock"
    said = monitor(link, "hostfwd_remove tcp:%s:%d" % (address, port))
    return said if not on else monitor(link, "hostfwd_add tcp:%s:%d-10.0.2.15:%d" % (address, port, port))


SETTLE_S = 180


def settled(version):
    """Returns when the start of the TV is over (settle.sh). A start does not wait for that, and who does something in the TV does."""
    late = time.monotonic() + SETTLE_S
    while True:
        said, goes_on = shell(version, "[ ! -e /run/tvs.no-window-manager ] || echo hangs; [ -e /run/tvs.settled ]")
        if "hangs" in said:
            raise Problem("the window manager of Tizen %s hangs since its start: the screen stays black\n       Start the TV again: tvs restart %s" % (version, version))
        if not goes_on:
            return
        if time.monotonic() > late:
            raise Problem("the start of Tizen %s is not over after %d seconds\n       See it: tvs view. What it does: tvs shell %s systemctl list-jobs" % (version, SETTLE_S, version))
        asked.get()[1]("Tizen %s, which finishes its start" % version)
        time.sleep(0.2)


class Line:
    """The root channel of a TV takes one command at a time. Who came first is first, and who waits hears for what."""

    def __init__(self) -> None:
        self.waiting: list[list[str]] = []
        self.moved = threading.Condition()

    @contextlib.contextmanager
    def turn(self) -> Iterator[None]:
        what, tell = asked.get()
        me = [what]
        with self.moved:
            self.waiting.append(me)
            try:
                while self.waiting[0] is not me:
                    tell(self.waiting[0][0])  # raises when the client has gone: its command never runs
                    self.moved.wait(1)
            except BaseException:
                self.leave(me)
                raise
        try:
            yield
        finally:
            with self.moved:
                self.leave(me)

    def leave(self, me: list[str]) -> None:
        self.waiting = [one for one in self.waiting if one is not me]
        self.moved.notify_all()


lines: "collections.defaultdict[str, Line]" = collections.defaultdict(Line)
cuts: "collections.Counter[str]" = collections.Counter()  # how often the power of a TV was cut (restart)
# What a client asked for, in words, and how it hears what it waits for (service.py).
asked: "contextvars.ContextVar[tuple[str, Callable[[str], object]]]" = contextvars.ContextVar("asked", default=("the service", lambda what: None))


def shell(version: str, command: str, seconds: float = 60) -> tuple[str, int]:
    with lines[version].turn():
        before = cuts[version]
        try:
            return rootsh.run(folder(version) + "/root.sock", command, seconds, lambda: cuts[version] == before)
        except OSError:
            if cuts[version] != before:
                raise NoAnswer("Tizen %s was started again while it did this\n       Try again when tvs list says that it is running" % version)
            now = running().get(version)
            if not now:
                raise Problem("Tizen %s stopped\n       Start it: tvs start %s" % (version, version))
            halt = halted(version)
            if halt == "full":
                raise NoAnswer("Tizen %s stands still: the disk of this computer is full\n       Free some space, then try again: the TV goes on where it was" % version)
            if halt == "goes on":
                raise NoAnswer("Tizen %s stood still, because the disk of this computer was full\n       It goes on now: try again" % version)
            raise NoAnswer("Tizen %s did not answer in %g seconds\n       Try again, or stop it and start it again: tvs stop %s" % (version, seconds, version))


full: set[str] = set()  # the TVs that stood still when this process last looked


def halted(version: str) -> str:
    """QEMU halts a TV that writes when the disk of this computer is full: "full". When there is space again it goes on
    from here: "goes on". A TV that runs: ""."""
    link = folder(version) + "/monitor.sock"
    try:
        if "io-error" not in monitor(link, "info status", 3):
            full.discard(version)
            return ""
        if free_disk() < LOW_DISK_MB:
            full.add(version)
            return "full"
        monitor(link, "cont", 3)
        full.discard(version)
        return "goes on"
    except (OSError, Problem):
        return ""


LARGEST_APP = 2 << 30  # unpacked: a TV has 5 GB for all its apps


def identity(app: str) -> tuple[str, str]:
    """The package id and the app id in a .wgt. A file that is cut or damaged is refused before a TV gets it."""
    name, config = os.path.basename(app), ""
    try:
        with zipfile.ZipFile(app) as file:
            if sum(item.file_size for item in file.infolist()) > LARGEST_APP:
                raise Problem("%s is too large: a TV has no space for an app of more than 2 GB" % name)
            damaged = file.testzip()
            config = file.read("config.xml").decode("utf-8", "replace")
    except OSError as error:
        raise Problem("%s cannot be read: %s" % (name, error.strerror))
    except KeyError:
        raise Problem("%s is not a Tizen app: it has no config.xml" % name)
    except zipfile.BadZipFile:
        raise Problem("%s is not a Tizen app (.wgt), or only a part of one\n       Copy or build it again" % name)
    except (zlib.error, RuntimeError, NotImplementedError, EOFError):  # damaged data, a password, a way to pack that nobody uses
        damaged = "it"
    if damaged:
        raise Problem("%s is damaged: %s cannot be unpacked\n       Copy or build it again" % (name, damaged))
    tag = re.search(r"<tizen:application\b[^>]*>", config)
    ident = tag and re.search(r'\bid="([A-Za-z0-9]{10}\.[A-Za-z0-9_.]+)"', tag.group(0))
    if not ident:
        raise Problem(name + ' has no <tizen:application id="..."> with an app id in its config.xml')
    return ident.group(1).split(".")[0], ident.group(1)


class Served:
    """A file that the TVs can fetch while the block runs. Only this computer sees it, at an address nobody can guess."""

    def __init__(self, path):
        name, size = "/" + secrets.token_hex(16), os.path.getsize(path)

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                found = self.path == name
                self.send_response(200 if found else 404)
                self.send_header("Content-Length", str(size if found else 0))
                self.end_headers()
                if found:
                    with open(path, "rb") as file:
                        shutil.copyfileobj(file, self.wfile, 1 << 20)

            def log_message(self, *_):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://10.0.2.2:%d%s" % (self.server.server_address[1], name)  # this computer, as a TV sees it

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self.url

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()


def install(app, names, replace=False, launch=True):
    """Signs an app and installs it on running TVs, side by side. Returns {version: None or what went wrong}."""
    package, ident = identity(app)
    results = {}
    with tempfile.TemporaryDirectory(dir=WORK) as work:
        signed = os.path.join(work, "app.wgt")
        sign.sign(app, signed, os.path.join(HOME, "certificates"))
        with Served(signed) as url:
            def one(version):
                file = "/home/owner/share/tmp/sdk_tools/tmp/%s.wgt" % package
                # some images come without this folder, and Samsung's own sdb writes into it as another user
                put = "mkdir -p ${F%%/*}; chmod 777 ${F%%/*} ${F%%/*/*} ${F%%/*/*/*}; curl -sSfo $F %s 2>&1 && wascmd -i %s -p $F 2>&1; rm -f $F" % (url, package)
                try:
                    settled(version)
                    text, _ = shell(version, "F=%s; %s" % (file, put), 180)
                    if replace and re.search(r"author certificate not match|118\s*,\s*-11", text, re.I):
                        text, _ = shell(version, "F=%s; wascmd -u %s >/dev/null 2>&1; %s" % (file, package, put), 180)
                    if "install completed" in text:
                        if launch:
                            open_app(version, ident)
                        results[version] = None
                    elif re.search(r"author certificate not match|118\s*,\s*-11", text, re.I):
                        results[version] = "an app with this id from another author is installed. Add --replace to remove it and its data"
                    else:
                        results[version] = next((line for line in text.splitlines() if re.search("fail|error", line, re.I)),
                                                "the TV's installer ended without a result. Its last line: " + text.strip().splitlines()[-1][:200]
                                                if text.strip() else "the TV gave no result")
                except (Problem, OSError) as error:
                    results[version] = images.in_words(error)
            threads = [threading.Thread(target=contextvars.copy_context().run, args=(one, version)) for version in names]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
    return ident, results


def open_app(version: str, app: str) -> bool:
    settled(version)
    # "resumed": it ran already, and is in front again
    return re.search(r"\b(launched|resumed)\b", shell(version, "wascmd -r " + app)[0]) is not None


def set_clock(version: str) -> None:
    try:
        shell(version, "date -s @%d >/dev/null" % time.time())
    except (OSError, Problem):
        pass  # it does not answer, and then its clock is the smaller problem


def close(version, app):
    # The TV takes an app off its list before the process has ended, and an app opened in between does not start. So wait for
    # the process, and end it when it does not listen (Tizen 3.0). [A]bc finds Abc, and not the command that looks for it.
    find = "grep -ls 'bin/[%s]%s' /proc/[0-9]*/cmdline" % (app[0], app[1:])
    said, code = shell(version, """wascmd -t {0} 2>&1 | grep -q 'terminate app failed' && exit 2; app_launcher -k {0} >/dev/null 2>&1
for i in $(seq 50); do P=$({1}) || exit 0; [ $i -lt 15 ] || for p in $P; do p=${{p#/proc/}}; kill -9 ${{p%/*}}; done; sleep 0.2; done; exit 1""".format(app, find))
    if code:
        raise Problem("there is no app %s on Tizen %s\n       tvs apps lists what is installed" % (app, version) if code == 2 else "%s did not close on Tizen %s" % (app, version))


def open_with_devtools(version, app):
    """Opens an app, new, with DevTools, and keeps for evaluate() where they are. Returns their port inside the TV."""
    settled(version)
    close(version, app)
    inside = devtools.start(running()[version]["port"], version, app)
    with open(folder(version) + "/devtools", "w") as file:
        file.write(str(inside))
    # the TV shows an empty page first: wait for the app's own
    end = time.monotonic() + 30
    while time.monotonic() < end:
        try:
            if evaluate(version, "document.readyState=='complete'&&location.protocol!='about:'"):
                return inside
        except (OSError, Problem):
            pass  # it went from the empty page to the app's
        time.sleep(0.2)
    raise Problem("%s did not load in 30 seconds on Tizen %s" % (app, version))


def evaluate(version, expression):
    inside = read(folder(version) + "/devtools")
    if not inside:
        raise Problem("no app was opened with DevTools on Tizen %s\n       Open one: tvs open --devtools <app id> %s" % (version, version))
    # The developer port serves one client at a time. An app that uses it too, such as a store, ends our
    # connection: try again until the page has the expression, never after that.
    end = time.monotonic() + 20
    while True:
        tv = page = None
        try:
            tv = devtools.Developer(running()[version]["port"])
            page = devtools.Page(tv, int(inside))
            page.ask("Runtime.evaluate", expression="1")
            break
        except OSError:
            if tv:
                tv.close()
            if time.monotonic() > end:
                raise
            time.sleep(0.3)
    with tv:
        return page.evaluate(expression)


if __name__ == "__main__":  # run.sh: tv.py <version>
    give_back(sys.argv[1])
