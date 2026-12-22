"""What this computer needs to run TVs, what is missing, and the command that repairs it (tvs setup, tvs start)."""
import errno, fcntl, grp, os, platform, pwd, re, shlex, shutil, socket, stat, subprocess, sys, tempfile

import client, tv
from images import HOME, Problem

PATH = os.environ.get("PATH", "") + ":/usr/sbin:/sbin"
# How each package manager in tv.INSTALL is told to go on without a question, and to install again what does not run.
YES = {"dnf": "-y", "apt": "-y", "pacman": "--noconfirm", "zypper": "-y"}
AGAIN = {"dnf": ["dnf", "reinstall"], "apt": ["apt", "install", "--reinstall"], "pacman": ["pacman", "-S"], "zypper": ["zypper", "install", "--force"]}
PROGRAMS = {  # and a word that makes each say its version
    "weston": "--version", "Xwayland": "-version", "Xvfb": "-help", "ffmpeg": "-version", "debugfs": "-V", "openssl": "version", "awk": "--version",
}
LIBRARIES = ["libSDL-1.2.so.0", "libv4l2.so.0", "libpixman-1.so.0", "libXtst.so.6", "libSM.so.6", "libxcb-icccm.so.4", "libxcb-image.so.0", "libxcb-render-util.so.0"]
CARD_ONLY = ("weston", "Xwayland")  # without them the processor draws
KVM_CREATE_VM = 0xAE01
BOX = "https://distrobox.it"


class Finding:
    """One thing that was looked at. commands repair it; stops: a TV cannot start as long as it is so."""

    def __init__(self, name, said, stops=False, commands=(), note=False):
        self.name, self.said, self.stops, self.commands, self.note = name, said, stops, list(commands), note or stops or bool(commands)


def read(path):
    try:
        with open(path, errors="replace") as file:
            return file.read()
    except OSError:
        return ""


def in_container():
    return any(map(os.path.exists, ("/run/.containerenv", "/.dockerenv")))


def in_wsl():
    return "microsoft" in read("/proc/version").lower()


def system():
    """The name of the system, and why nothing can be installed in it, or None."""
    words = dict(re.findall(r'^(\w+)="?([^"\n]*)', read("/etc/os-release"), re.M))
    fixed = not in_container() and (words.get("ID") == "nixos" or os.statvfs("/usr").f_flag & os.ST_RDONLY)
    return words.get("PRETTY_NAME", "Linux"), "its system folder cannot be changed" if fixed else None


def libraries():
    """The libraries that do not load. Asked in another program, with the folder that run.sh gives the emulator too."""
    ask = "import ctypes, sys\nfor name in sys.argv[1:]:\n try: ctypes.CDLL(name)\n except OSError: print(name)"
    done = subprocess.run([sys.executable, "-I", "-c", ask] + LIBRARIES, env=dict(os.environ, LD_LIBRARY_PATH=os.path.join(HOME, "programs/usr/lib")), capture_output=True, text=True)
    return done.stdout.split()


def programs(all_of_them=True):
    """The programs that are not there, and those that are there and do not run (a library was taken from them)."""
    missing, broken = [], []
    for name, word in PROGRAMS.items():
        path = shutil.which(name, path=PATH)
        if not path:
            missing.append(name)
        elif all_of_them:
            done = subprocess.run([path, word], stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace")
            if done.returncode in (126, 127) or done.returncode < 0 or "loading shared libraries" in done.stderr:
                broken.append(name)
    return missing, broken


def packages():
    """What to install, as one finding."""
    missing, broken = programs()
    missing += libraries()
    if not missing and not broken:
        return Finding("programs", "all there")
    said = "; ".join(text + ", ".join(names) for text, names in (("missing: ", missing), ("do not run: ", broken)) if names)
    stops = any(name not in CARD_ONLY for name in missing + broken)
    name, fixed = system()
    manager = next((m for m in tv.INSTALL if shutil.which(m, path=PATH)), None)
    if fixed or not manager:
        return Finding("programs", "%s\n%s" % (said, box(name, fixed or "tvs does not know its package manager")), stops, note=True)
    install = shlex.split((tv.INSTALL if stops else tv.WITH_CARD)[manager])[1:]
    names = [word for word in install[2:] if word[0] != "-"]
    install.insert(2, YES[manager])  # zypper takes it for a package behind the names
    commands = [["apt", "update"]] if manager == "apt" else []
    if manager == "apt" and broken:
        commands += [["apt", "install", "--fix-broken", "-y"]]  # what an installed package lacks: apt does nothing else before it
    commands += [install] if missing else []
    commands += [AGAIN[manager] + [YES[manager]] + names] if broken else []
    if manager == "apt":  # its packages ask questions of their own
        commands = [["env", "DEBIAN_FRONTEND=noninteractive"] + command for command in commands]
    return Finding("programs", said, stops, commands)


def box(name, why):
    """The way for a system in which tvs can install nothing: another Linux in a container that sees the home folder."""
    here = shlex.quote(os.path.join(os.path.dirname(os.path.realpath(__file__)), "tvs"))
    if shutil.which("toolbox") and not shutil.which("distrobox"):
        way = "toolbox create --distro fedora tvs\ntoolbox run --container tvs %s setup" % here
    else:
        way = "distrobox create --name tvs --image registry.fedoraproject.org/fedora-toolbox:latest\ndistrobox enter tvs -- %s setup" % here
        way += "" if shutil.which("distrobox") else "\n(distrobox: %s)" % BOX
    return "%s: %s. Use a box with Fedora in it, and run each tvs command there:\n%s" % (name, why, way)


def processor():
    model = (re.findall(r"^model name\s*:\s*(.*)", read("/proc/cpuinfo"), re.M) or [platform.machine()])[0]
    if platform.machine() not in ("x86_64", "AMD64"):
        return Finding("processor", "%s: Samsung's emulator is a program for Intel and AMD processors, 64 bit\n%s" % (model, ELSEWHERE), True)
    return Finding("processor", model)


ELSEWHERE = "Use the TVs of another computer in the view: README.md, \"The TVs of another computer\""


def join(device, why):
    """How this person gets the right to use a device, through the group that owns it."""
    number, me = os.stat(device).st_gid, pwd.getpwuid(os.getuid()).pw_name
    if in_container():
        return Finding(why, "%s: this container has no right to use it. Give it at its start: --device %s --group-add keep-groups" % (device, device), note=True)
    try:
        group = grp.getgrgid(number)
    except KeyError:
        return Finding(why, "%s belongs to a group without a name" % device, note=True)
    if number == 0 or not os.stat(device).st_mode & stat.S_IWGRP:  # never the group root: the device gets a group of its own, until the next restart
        name = "kvm" if device == "/dev/kvm" else "render"
        return Finding(why, "%s is for root only" % device, commands=[["groupadd", "--force", "--system", name], ["chgrp", name, device], ["chmod", "660", device], ["usermod", "-aG", name, me]])
    if me in group.gr_mem:
        return Finding(why, "you are in the group %s from your next login on: log out and in" % group.gr_name, note=True)
    return Finding(why, "%s is for the group %s, and you are not in it" % (device, group.gr_name), commands=[["usermod", "-aG", group.gr_name, me]])


def virtualisation():
    """Makes an empty virtual machine: a /dev/kvm that is there and allowed can still be of no use."""
    name, flags = "virtualisation", set(" ".join(re.findall(r"^flags\s*:(.*)", read("/proc/cpuinfo"), re.M)[:1]).split())
    if not os.path.exists("/dev/kvm"):
        if in_wsl():
            return Finding(name, "no /dev/kvm. Windows gives it to Linux on Windows 11 only, when nestedVirtualization is not false in .wslconfig\n"
                           "and no rule of your company forbids it. After a change: wsl --shutdown\n" + ELSEWHERE, True)
        if in_container():
            return Finding(name, "no /dev/kvm in this container. Give it at its start: --device /dev/kvm", True)
        kind = "kvm_intel" if "vmx" in flags else "kvm_amd" if "svm" in flags else None
        if kind:
            return Finding(name, "the processor has it, and Linux did not switch it on", True, [["modprobe", kind]])
        if "hypervisor" in flags:
            return Finding(name, "this Linux is a virtual machine, and its host does not pass virtualisation on.\nTurn on \"nested virtualisation\" for it on the host", True)
        return Finding(name, "off. Turn it on in the computer's firmware (Intel VT-x, or AMD SVM), then start again\n" + ELSEWHERE, True)
    try:
        with open("/dev/kvm", "rb+", buffering=0) as kvm:
            os.close(fcntl.ioctl(kvm, KVM_CREATE_VM, 0))
    except PermissionError:
        found = join("/dev/kvm", name)
        found.stops = True
        return found
    except OSError as error:
        if error.errno == errno.EBUSY:
            return Finding(name, "another program holds it (VirtualBox or VMware): close its virtual machines", True)
        return Finding(name, "/dev/kvm does not work: %s" % error.strerror, True)
    return Finding(name, "works")


def card():
    """Who can draw. What the card really can is seen at each start, with a test picture (display.sh)."""
    nodes = [os.path.join("/dev/dri", name) for name in sorted(os.listdir("/dev/dri")) if name.startswith("renderD")] if os.path.isdir("/dev/dri") else []
    if not nodes:
        return Finding("graphics", tv.lost_card("software: no graphics card that this user may use")[0] + ": the processor draws the TVs", note=not in_wsl())
    if not any(os.access(node, os.R_OK | os.W_OK) for node in nodes):
        return join(nodes[0], "graphics")
    drivers = [os.path.basename(os.path.realpath("/sys/class/drm/%s/device/driver" % os.path.basename(node))) for node in nodes]
    return Finding("graphics", "%s: a test picture decides at each start" % ", ".join(drivers))


def session():
    """Over SSH the TVs would end with the connection: systemd ends all that a person runs when the last login is over."""
    me = pwd.getpwuid(os.getuid()).pw_name
    if "SSH_CONNECTION" not in os.environ or not shutil.which("loginctl") or os.path.exists("/var/lib/systemd/linger/" + me):
        return []
    return [Finding("SSH", "the TVs would stop when you log out", commands=[["loginctl", "enable-linger", me]])]


def memory(least):
    size = int((re.findall(r"MemTotal:\s+(\d+)", read("/proc/meminfo")) or ["0"])[0]) // 1024
    if size < least:
        half = "\nWindows gives Linux half of its memory. Write memory=6GB below [wsl2] in .wslconfig, then: wsl --shutdown" if in_wsl() else ""
        return Finding("memory", "%d MB. One TV and your other programs need %d MB%s" % (size, least, half), True)
    return Finding("memory", "%d GB" % round(size / 1024))


def disk(least):
    """The folder of the TVs can be missing: then the nearest one above it."""
    folder = HOME
    while not os.path.isdir(folder):
        folder = os.path.dirname(folder)
    free = shutil.disk_usage(folder).free >> 30
    if free < least:
        return Finding("disk", "%d GB free in %s, and one version needs %d GB\nFree some, or name another folder: TVS_HOME=<folder> tvs setup" % (free, HOME, least), True)
    try:
        with tempfile.TemporaryDirectory(dir=folder) as work, socket.socket(socket.AF_UNIX) as probe:
            here = os.open(work, os.O_RDONLY)
            probe.bind("/proc/self/fd/%d/probe" % here)  # the name of a socket has at most 107 letters
            os.close(here)
    except OSError as error:
        return Finding("disk", "%s cannot hold the TVs (%s). A folder of Windows or of the network often cannot\nName another folder: TVS_HOME=<folder> tvs setup" % (HOME, error.strerror), True)
    return Finding("disk", "%d GB free" % free)


def look(least_memory, least_disk):
    """Everything, in the order in which a person would repair it."""
    name, _ = system()
    if platform.libc_ver()[0] != "glibc":
        return [Finding("system", box(name, "Samsung's emulator needs the C library of the large distributions (glibc)"), True)]
    try:
        os.close(os.pidfd_open(os.getpid()))
    except (AttributeError, OSError):
        return [Finding("system", "%s: tvs needs Linux 5.3 and Python 3.9, or newer. Here: Linux %s, Python %s" % (name, platform.release(), platform.python_version()), True)]
    first = processor()
    if first.stops:
        return [Finding("system", name), first]
    return [Finding("system", name), first, virtualisation(), memory(least_memory), disk(least_disk), packages(), card()] + session()


def check():
    """Before a start: what stops it, in words. The programs are only looked for here, not run."""
    missing = [name for name in programs(False)[0] if name not in CARD_ONLY] + libraries()
    if missing:
        raise Problem("missing-programs", names=", ".join(missing), install="tvs setup")
    kvm = virtualisation()
    if kvm.stops:
        raise Problem("no-kvm", said=kvm.said, repair="\n       Repair it: tvs setup" if kvm.commands else "")


def as_root(command):
    """The command with sudo before it, which asks for the password itself."""
    return command if os.getuid() == 0 else ["sudo"] + command


def repair(findings, yes):
    """Shows the commands, asks once, and runs them. Returns False when there was nothing to run."""
    commands = [as_root(command) for finding in findings for command in finding.commands]
    if not commands:
        return False
    print("\ntvs setup would run:\n" + "\n".join("  " + shlex.join(command) for command in commands))
    if any("-Syu" in command for command in commands):
        print("pacman -Syu upgrades every package of this system: Arch supports no install without that.")
    if os.getuid() and not shutil.which("sudo"):
        raise Problem("there is no sudo here. Run these commands as root, then tvs setup again")
    if not yes:
        if not sys.stdin.isatty():
            raise Problem("nothing was changed. Run it in a terminal, or say yes with: tvs setup --yes")
        if input("Do it? sudo asks for your password, and tvs does not see it. [y/N] ").strip().lower() not in ("y", "yes"):
            raise Problem("nothing was changed")
    for command in commands:
        print("\n" + shlex.join(command), flush=True)
        if subprocess.run(command).returncode:
            raise Problem("this did not work: %s\n       Its own words are above. Repair that, then run tvs setup again" % shlex.join(command))
    return True


def with_new_groups():
    """A new group counts from the next login on. sudo makes one for the rest of this setup, as the same person."""
    me, device = pwd.getpwuid(os.getuid()).pw_name, "/dev/kvm"
    if not os.path.exists(device) or os.access(device, os.W_OK):
        return
    try:
        waits = me in grp.getgrgid(os.stat(device).st_gid).gr_mem
    except KeyError:  # in a container the group can have no name
        return
    if not waits or "TVS_AGAIN" in os.environ or not shutil.which("sudo"):
        return
    kept = ["%s=%s" % (name, os.environ[name]) for name in ("HOME", "PATH", "TERM", "LANG", "XDG_RUNTIME_DIR", "XDG_DATA_HOME", "DBUS_SESSION_BUS_ADDRESS", "TVS_HOME", "TVS_GRAPHICS", "NO_COLOR") if name in os.environ]
    sys.stdout.flush()
    os.execvp("sudo", ["sudo", "-u", me, "env", "TVS_AGAIN=1"] + kept + [sys.executable] + sys.argv)


def end_service():
    """A service from before the repair has the old groups and may not use /dev/kvm. One that has nothing to do ends for a
    client with other code (service.py), and the next command starts a new one."""
    with socket.socket(socket.AF_UNIX) as link:
        try:
            link.connect(client.SOCKET)
            link.sendall(b"GET /setup HTTP/1.0\r\nMark: setup\r\n\r\n")
            while link.recv(4096):
                pass
        except OSError:
            pass  # none runs
