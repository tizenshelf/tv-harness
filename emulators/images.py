"""Downloads Samsung's TV images and its emulator from Samsung, and makes the disk a TV starts from.

Tizen 7 to 10 come from Samsung's package server. Older versions are only in the big archives of
Samsung's "TV extension" page: a part of such a file can be asked for, so only what is needed is
downloaded. Each package is compared with the SHA-256 in Samsung's own list.
"""
import contextlib, errno, fcntl, glob, hashlib, io, os, re, shutil, signal, stat, subprocess, sys, threading, time, uuid

from typing import Any, Callable, Iterator, Optional

HERE = os.path.dirname(os.path.realpath(__file__))
YEARS = {"3.0": 2017, "4.0": 2018, "5.0": 2019, "5.5": 2020, "6.0": 2021, "6.5": 2022, "7": 2023, "8": 2024, "9": 2025, "10": 2026}
SERVER = "https://download.tizen.org/sdk/extensions/tv_extensions"
ARCHIVE = "https://developer.samsung.com/smarttv/file/"  # listed on developer.samsung.com/smarttv/develop/tools/tv-extension/archive.html
SOURCES = {
    "3.0": ARCHIVE + "b5642b6f-bccd-4429-8cd9-43781a5bd1fe",
    "4.0": ARCHIVE + "436bd122-fa78-4616-b50e-f27c45be3ec4",
    "5.0": ARCHIVE + "b20b6b72-3183-445c-ab24-e3901cdc00ba",
    "5.5": ARCHIVE + "49aa33bc-7671-4274-9d1f-09b3e7bff60d",
    "6.0": ARCHIVE + "e0f9771a-749d-4d13-99d1-8f07e7aab7a2",
    "6.5": ARCHIVE + "8574c902-7540-412a-b8f0-ac2636006ac7",
    "7": SERVER + "/snapshots/samsung_tizen_studio_tv_sdk_7_0_1_extension_20230620080843318",
    "8": SERVER + "/snapshots/samsung_tizen_studio_tv_sdk_8_0_1_extension_20240813123821795",
    "9": SERVER + "/snapshots/samsung_tizen_studio_tv_sdk_9_0_0_extension_20250118110429616",
    "10": SERVER + "/snapshots/samsung_tizen_studio_tv_sdk_10_0_0_extension_20260121070826490",
}
LIST = "pkg_list_ubuntu-64"
IMAGE = r"tv-([\d.]+-)?samsung-(public-emulator-image-x86(-64)?|emulator-kernel-x86|emulator-resources|emulator-qemu-skins)"
EMULATOR = r"tv-samsung-(emulator-qemu-x86|emulator-lib|libav)"  # the newest emulator runs every version
LICENCE = r"tv-samsung-emulator-qemu-common"  # a small package that holds Samsung's licence


# Why a TV is not on, by its code. The page (view.html) has words of its own for them.
WORDS = {
    "no-memory": "this start needs %(needs)d MB of free memory (%(each)d for each TV, %(keep)d for your other programs), and %(free)d MB are free\n"
                 "       Stop a TV, or close other programs",
    "no-disk": "the disk is nearly full: %(free)d MB are free, and %(needs)d are needed\n       Free some space, then start again",
    "stands-still": "it stands still: the disk of this computer is full\n       Free some space: the TV goes on where it was",
    "no-ports": "ten TVs run already, and the emulator has ports for ten\n       Stop one: tvs stop <version>",
    "no-kvm": "virtualisation: %(said)s%(repair)s",
    "missing-programs": "this computer does not have: %(names)s\n       Install: %(install)s",
    "display-taken": "another program uses the display :%(display)d, which this TV needs\n       End that program (its process is %(pid)s), then start the TV again",
    "no-licence": "Samsung's licence is not accepted yet. Run in a terminal: tvs get 9",
    "emulator-ended": "its emulator ended: %(said)s\n       Start it again. If it ends again, see when-it-fails.md",
    "stopped": "it was stopped while it started",
    "not-finished": "did not finish its start",
    "by-itself": "stopped by itself",
    "memory": "stopped by itself: the memory was full\n       Close other programs, then start it again",
}


class Problem(Exception):
    """What went wrong, and what the person can do about it: a code of WORDS with its numbers, or words."""

    def __init__(self, what: str, **facts: Any) -> None:
        self.reason = dict(facts, code=what) if what in WORDS else {"code": "other", "text": what}
        super().__init__(words(self.reason))


def words(why: dict[str, Any]) -> str:
    """Another checkout can have written a reason that this code does not know."""
    return WORDS[why["code"]] % why if why["code"] in WORDS else why.get("text", why["code"])


def reason(error: BaseException) -> dict[str, Any]:
    """An error for a program: its code and numbers. "other" has words."""
    return error.reason if isinstance(error, Problem) else {"code": "other", "text": in_words(error)}


def plain(home: str) -> str:
    """The folder by a name that every program here can read. The emulator's settings end a path at a space and an option at a
    comma, a shell and a search for files read other signs, and the path of a socket has at most 107 letters.
    A folder with another name gets a link to it in /tmp."""
    if re.fullmatch(r"[\w./+@:~=-]{1,85}", home):
        return home
    link = "/tmp/tvs-%d-%s" % (os.getuid(), hashlib.sha1(home.encode()).hexdigest()[:10])
    if not os.path.lexists(link):
        try:
            os.symlink(home, link)
        except FileExistsError:
            pass  # another tvs made it now
    if os.lstat(link).st_uid != os.getuid() or os.readlink(link) != home:
        sys.exit("error: %s is not yours\n       Set TVS_HOME to a folder without a space in its name" % link)
    return link


HOME = plain(os.path.abspath(os.environ.get("TVS_HOME") or os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "tv-harness", "emulators")))
PROGRAM = os.path.join(HOME, "emulator/data/platforms/tizen-10.0/tv-samsung/emulator")


class Refused(Problem):
    """This computer cannot start a TV now. The TV and its save are good, and another way to start it would not help."""


class NoAnswer(Problem, TimeoutError):
    """A TV that runs and does not do what it was asked."""


LOW_DISK_MB = 500  # a TV writes what it changes to a file


def free_disk() -> int:
    """The MB that are free where the TVs are."""
    place = HOME
    while not os.path.isdir(place):
        place = os.path.dirname(place)
    return shutil.disk_usage(place).free >> 20


def size(folder: str) -> int:
    """The MB that the files in a folder take."""
    total = 0
    for path, _, names in os.walk(folder):
        for name in names:
            with contextlib.suppress(OSError):  # it was removed while we looked
                total += os.lstat(os.path.join(path, name)).st_blocks
    return total >> 11


def promises() -> str:
    """The folder with one file for each job of any home that uses these images: the MB that it needs, its folder, and what was in it
    when it began. The file is locked as long as the job goes on, however it ends."""
    return os.path.join(beside("images"), ".promises")


def unpromised() -> int:
    """The MB of the disk that are free, without what the jobs of this computer will still write there."""
    free = free_disk()
    for path in glob.glob(os.path.join(promises(), "*")):
        with contextlib.suppress(FileNotFoundError), open(path) as file:
            try:
                fcntl.flock(file, fcntl.LOCK_SH | fcntl.LOCK_NB)
                os.remove(path)  # its job was killed
            except BlockingIOError:
                mb, before, folder = file.read().split(" ", 2)
                free -= max(0, int(mb) - max(0, size(folder) - int(before)))
    return free


@contextlib.contextmanager
def space(mb: int, folder: str) -> Iterator[None]:
    """Keeps so much of the disk for a job that writes into this folder. Versions that are prepared together do not count the same free space."""
    os.makedirs(promises(), exist_ok=True)
    name = uuid.uuid4().hex
    path, new = os.path.join(promises(), name), os.path.join(promises(), "." + name)  # unpromised() does not see the dot
    with open(new, "w") as mine:
        fcntl.flock(mine, fcntl.LOCK_EX)
        mine.write("%d %d %s" % (mb, size(folder), folder))
        mine.flush()
        try:
            with Lock("space", beside("images")):
                free = unpromised()
                if free < mb:
                    raise Problem("no-disk", free=max(0, free), needs=mb)
                os.rename(new, path)
            yield
        finally:
            for one in (new, path):
                with contextlib.suppress(FileNotFoundError):
                    os.remove(one)


def in_words(error: BaseException) -> str:
    """An error for a person: without a path or the words of a program, and a full disk is the first thing to say."""
    if isinstance(error, Problem):
        return str(error)
    if free_disk() < (LOW_DISK_MB if isinstance(error, TimeoutError) else 3 << 10) or getattr(error, "errno", None) == errno.ENOSPC:
        return "the disk is nearly full: %d MB are free, and a version needs 4 to 6 GB\n       Free some space, then try again" % free_disk()
    if isinstance(error, subprocess.CalledProcessError):
        return "%s ended with code %d" % (os.path.basename(str(error.cmd[0] if isinstance(error.cmd, (list, tuple)) else error.cmd)), error.returncode)
    if isinstance(error, FileNotFoundError) and error.filename and "/" not in str(error.filename):
        return "this computer does not have %s\n       Install it with your package manager" % error.filename
    return getattr(error, "strerror", None) or str(error) or type(error).__name__


def get(url, first=None, last=None):
    import urllib.request  # slow to load, and only a download needs it
    headers = {"User-Agent": "Mozilla/5.0"}  # the archive page refuses Python's own name
    if first is not None:
        headers["Range"] = "bytes=%d-%s" % (first, "" if last is None else last)
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60)


class RemoteFile(io.RawIOBase):
    """A file on a server, read in parts: enough for zipfile to find what is in a big archive."""

    def __init__(self, url):
        with get(url, 0, 0) as answer:
            if answer.status != 206:
                raise Problem("Samsung's server sends no parts of " + url)
            self.url, self.size, self.at = answer.url, int(answer.headers["Content-Range"].split("/")[1]), 0

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.at

    def seek(self, offset, whence=0):
        self.at = (0, self.at, self.size)[whence] + offset
        return self.at

    def readinto(self, buffer):
        if self.at >= self.size:
            return 0
        with get(self.url, self.at, min(self.at + len(buffer), self.size) - 1) as answer:
            data = answer.read()
        buffer[:len(data)] = data
        self.at += len(data)
        return len(data)


def packages(text: str) -> list[dict[str, str]]:
    """The packages of Samsung's list: blocks of "Name : value" lines."""
    found = []
    for block in re.split(r"\n\s*\n", text):
        fields = {m[1]: m[2] for m in (re.match(r"([\w-]+)\s*:\s*(.*)", line) for line in block.splitlines()) if m}
        if {"Package", "Path", "Size", "SHA256"} <= fields.keys():
            found.append(fields)
    return found


def source(version):
    """Samsung's package list for a version, and a function that says where a package is: url, first byte."""
    url = SOURCES[version]
    if url.startswith(SERVER):
        with get(url + "/" + LIST) as answer:
            return packages(answer.read().decode()), lambda package: (SERVER + package["Path"], 0)
    import zipfile
    remote = RemoteFile(url)
    archive = zipfile.ZipFile(io.BufferedReader(remote, 1 << 16))

    def where(package):
        item = archive.getinfo(package["Path"].lstrip("/"))
        if item.compress_type != zipfile.ZIP_STORED:
            raise Problem("Samsung's archive for Tizen %s has a new form" % version)
        remote.seek(item.header_offset + 26)
        lengths = remote.read(4)
        return remote.url, item.header_offset + 30 + int.from_bytes(lengths[:2], "little") + int.from_bytes(lengths[2:], "little")
    return packages(archive.read(LIST).decode()), where


def whole(path: str, sha256: str) -> bool:
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        while data := file.read(1 << 20):
            digest.update(data)
    return digest.hexdigest() == sha256.lower()


def download(url, start, size, sha256, path, tell):
    """Gets size bytes from start on. A download that was cut off goes on where it stopped. tell(0) ends it when somebody stopped it."""
    import http.client
    part, tries = path + ".part", 0
    while (have := os.path.getsize(part) if os.path.exists(part) else 0) < size:
        try:
            with get(url, start + have, start + size - 1) as answer, open(part, "ab") as out:
                if answer.status != 206:
                    raise Problem("the server sends no parts of " + url)
                while data := answer.read(1 << 20):
                    out.write(data)
                    tell(len(data))
                    tries = 0
        except (OSError, http.client.HTTPException) as error:
            if getattr(error, "errno", None) == errno.ENOSPC:
                raise
            tries += 1
            if tries == 6:
                raise Problem("the download stopped: %s. Run the command again to go on" % error)
            for _ in range(2 ** tries * 2):
                tell(0)
                time.sleep(0.5)
    if not whole(part, sha256):
        os.remove(part)
        raise Problem("a download was damaged (%s). Run the command again" % os.path.basename(path))
    os.replace(part, path)


def unpack(path, folder):
    import zipfile
    with zipfile.ZipFile(path) as archive:
        for item in archive.infolist():
            kind = item.external_attr >> 16
            if os.path.islink(os.path.join(folder, item.filename)):  # from an unpacking that was broken off
                os.remove(os.path.join(folder, item.filename))
            target = archive.extract(item, folder)
            if stat.S_ISLNK(kind):
                with open(target) as file:
                    link = file.read()
                os.remove(target)
                os.symlink(link, target)
            elif not item.is_dir() and kind & 0o111:
                os.chmod(target, 0o755)


def fetch(version, pattern, folder, say):
    """Downloads and unpacks the packages of a version whose names match. What was downloaded stays until all of them are
    unpacked: a start that is broken off or fails asks the server for nothing twice."""
    say("downloading")
    listed, where = source(version)
    wanted = [p for p in listed if re.fullmatch(pattern, p["Package"])]
    if not wanted:
        raise Problem("Samsung's list for Tizen %s names no %s" % (version, pattern))
    os.makedirs(folder, exist_ok=True)
    total, done = sum(int(p["Size"]) for p in wanted), [0]

    def tell(count):
        done[0] += count
        say("downloading", percent=min(100, done[0] * 100 // total), mb=total >> 20)

    paths = []
    with space(max(0, (total * 2 >> 20) - size(folder)) + (4 << 10), folder):
        for package in wanted:
            path = os.path.join(folder, os.path.basename(package["Path"]))
            paths.append(path)
            if os.path.exists(path) and whole(path, package["SHA256"]):
                tell(int(package["Size"]))
                continue
            if os.path.exists(path + ".part"):
                tell(os.path.getsize(path + ".part"))
            url, first = where(package)
            download(url, first, int(package["Size"]), package["SHA256"], path, tell)
        say("preparing", step="unpack")
        for path in paths:
            unpack(path, folder)
        for path in paths:
            os.remove(path)


def accept_licence(given):
    """Samsung's files are under Samsung's licence: the person reads it and says yes, once."""
    folder, yes = os.path.join(HOME, "licence"), os.path.join(HOME, "licence", "accepted")
    if os.path.exists(yes):
        return
    fetch("10", LICENCE, folder, lambda *_, **__: None)
    with open(os.path.join(folder, "pkginfo.manifest"), errors="replace") as file:
        text = file.read()
    text = text[text.find("C-license-text:") + 15:] if "C-license-text:" in text else text
    path = os.path.join(folder, "SAMSUNG-LICENCE.txt")
    with open(path, "w") as file:
        file.write(re.sub(r"^ \.$", "", text, flags=re.M))
    print("The TV images and the emulator are Samsung's. They come from Samsung's servers, under Samsung's licence:\n"
          "  %s\nYou may not give these files to other people. tvs adds test certificates and a root shell to the\n"
          "copy on this computer, so that you can install your own apps." % path)
    if not given:
        if not sys.stdin.isatty():
            raise Problem("no-licence")
        if input("Do you accept Samsung's licence? [y/N] ").strip().lower() not in ("y", "yes"):
            raise Problem("not accepted, so nothing was downloaded")
    open(yes, "w").close()


class Lock:
    """One process at a time, on this name. A process that was ended has no lock, whatever it left on the disk."""

    def __init__(self, name: str, folder: Optional[str] = None, longest: float = float("inf"), waits: Callable[[], object] = lambda: None) -> None:
        self.longest, self.waits = longest, waits  # seconds that one other process may have it, and what is called while it has
        os.makedirs(folder or HOME, exist_ok=True)
        self.path = os.path.join(folder or HOME, "." + name + ".lock")

    def __enter__(self):
        self.file = open(self.path, "a+")
        late, last = time.monotonic() + self.longest, 0
        while True:
            try:
                fcntl.flock(self.file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                taken = os.fstat(self.file.fileno()).st_mtime_ns  # each owner writes to the file: the queue goes on
                if taken != last:
                    late, last = time.monotonic() + self.longest, taken
                if time.monotonic() > late:
                    self.file.seek(0)
                    owner = self.file.read()
                    self.file.close()
                    raise Refused("another tvs is in the way and does not go on\n       End it: kill -9 %s" % owner)
                try:
                    self.waits()
                except BaseException:
                    self.file.close()
                    raise
                time.sleep(0.05)
        self.file.truncate(0)
        self.file.write(str(os.getpid()))
        self.file.flush()

    def __exit__(self, *_):
        self.file.close()


def beside(name: str) -> str:
    """Where a folder of this home really is. Homes can share their images and the emulator through a link, and what guards such a
    folder lies beside it: with a lock in each home, eight homes prepared the same disk at the same time."""
    return os.path.dirname(os.path.realpath(os.path.join(HOME, name)))


def guard(version: str, waits: Callable[[], object] = lambda: None) -> Lock:
    """One process at a time changes the images of a version."""
    return Lock("image-" + version, beside("images"), waits=waits)


def one(pattern: str, folder: str) -> Optional[str]:
    found = sorted(glob.glob(os.path.join(folder, "**", pattern), recursive=True))
    return found[0] if found else None


def patched(version: str) -> str:
    """Where the prepared disk of a version is. The name changes when the preparation does."""
    mark = hashlib.sha1()
    for name in ("patch-image.sh", "guest-agent.sh", "settle.sh", "disk.py"):
        with open(os.path.join(HERE, name), "rb") as file:
            mark.update(file.read())
    import sign
    for root in sign.roots(os.path.join(HOME, "certificates")):
        with open(root, "rb") as file:
            mark.update(file.read())
    return os.path.join(HOME, "images", version, "disk-%s.raw" % mark.hexdigest()[:10])


def have(version: str) -> bool:
    return one("emulimg-*", os.path.join(HOME, "images", version)) is not None


def run(command: list[str], env: dict[str, str], tell: Callable[[], object]) -> tuple[str, int]:
    """Runs a program: all that it says, and its exit code. It is ended with all that it started when tell() raises."""
    with subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True) as program:
        try:
            while True:
                try:
                    return program.communicate(timeout=0.3)[0], program.returncode
                except subprocess.TimeoutExpired:
                    tell()
        except BaseException:
            os.killpg(program.pid, signal.SIGKILL)
            raise


def prepare(version: str, say: Callable[..., object], own_disk: str = "") -> tuple[str, str, str]:
    """Everything a TV of this version needs: the disk, the kernel and the skin folder. own_disk: that of a kept TV, which needs no other."""
    if not os.path.exists(os.path.join(PROGRAM, "bin/emulator-x86_64")) or not have(version):
        accept_licence(False)
    waits = lambda: say("preparing")
    with Lock("emulator", beside("emulator"), waits=waits):
        if not os.path.exists(os.path.join(HOME, "emulator", "complete")):
            fetch("10", EMULATOR, os.path.join(HOME, "emulator"), say)
            # The emulator calls this every 2 seconds. Samsung's sdb would start a server that takes hold of
            # every TV on this computer, and then an app on a TV cannot reach that TV's own sdbd.
            tool = os.path.join(HOME, "emulator/data/tools/sdb")
            os.makedirs(os.path.dirname(tool), exist_ok=True)
            with open(tool, "w") as file:
                file.write("#!/bin/sh\n# a stand-in for sdb: see images.py of tv-harness\nexit 0\n")
            os.chmod(tool, 0o755)
            open(os.path.join(HOME, "emulator", "complete"), "w").close()
    folder = os.path.join(HOME, "images", version)
    with guard(version, waits):
        if not have(version):
            new = folder + ".new"
            fetch(version, IMAGE, new, say)
            for name in os.listdir(new):  # the folder can be there, with its saves and without its image
                shutil.rmtree(os.path.join(folder, name), ignore_errors=True)
                os.renames(os.path.join(new, name), os.path.join(folder, name))
        image, disk = one("emulimg-*", folder), own_disk or patched(version)
        kernel = one("bzImage.x86_64" if (image or "").endswith("x86_64") else "bzImage.x86", folder)
        skin = one("tv-samsung/emulator-resources/skins/tv-1920x1080", folder)
        if not (image and kernel and skin):
            raise Problem("the files of Tizen %s are not complete\n       Delete %s and start it again: they are downloaded again" % (version, folder))
        if not os.path.exists(disk):
            say("preparing", step="disk")
            for old in glob.glob(os.path.join(folder, "disk-*.raw")):
                os.remove(old)
            work = os.path.join(folder, "work")
            env = dict(os.environ, CERTIFICATES=os.path.join(HOME, "certificates"), EMU_DNS="1" if version in ("3.0", "4.0") else "")
            try:
                with space(5 << 10, work):
                    said, code = run([os.path.join(HERE, "patch-image.sh"), image, work], env, lambda: say("preparing", step="disk"))
                if code:
                    raise Problem("the disk of Tizen %s could not be prepared: %s\n       When it fails again, delete %s: its files are damaged, and are downloaded again"
                                  % (version, (said.strip() or "it said nothing").splitlines()[-1][-300:], folder))
                os.replace(os.path.join(work, "disk.raw"), disk)
            finally:
                shutil.rmtree(work, ignore_errors=True)
    return disk, kernel, skin
