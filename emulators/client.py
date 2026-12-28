"""The way to the service that owns the TVs (service.py), over a socket in the home that only its owner can open. It starts
the service when none runs, and replaces one that runs other code, when that one has nothing to do."""
import functools, glob, hashlib, json, os, socket, subprocess, sys, time
from typing import IO, Any, Iterator

from images import HERE, HOME, NoAnswer, Problem

SOCKET = os.path.join(HOME, "service.sock")
START_S, ANSWER_S = 10, 30
UNDER_WAY = ("downloading", "preparing", "starting")


def mark() -> str:
    """The name of the code in this folder."""
    digest = hashlib.sha1()
    for path in sorted(glob.glob(HERE + "/*.py") + glob.glob(HERE + "/*.sh") + glob.glob(HERE + "/*.html")):
        if not path.endswith("test_emulators.py"):
            with open(path, "rb") as file:
                digest.update(file.read())
    return digest.hexdigest()


def connect() -> socket.socket:
    started, late = None, time.monotonic() + START_S
    while True:
        link = socket.socket(socket.AF_UNIX)
        try:
            link.connect(SOCKET)
            return link
        except (FileNotFoundError, ConnectionRefusedError):
            link.close()
        if started is None or started.poll() is not None:
            if started and started.returncode:
                raise Problem("the service that owns the TVs ended at its start\n       What it said is in service.log, in the folder of the TVs")
            path = os.path.join(HOME, "service.log")
            try:
                os.makedirs(HOME, exist_ok=True)
                log = open(path, "w" if os.path.exists(path) and os.path.getsize(path) > 1 << 20 else "a")
            except OSError as error:
                raise Problem("tvs cannot write to %s: %s\n       Repair that, or set TVS_HOME to a folder of yours" % (HOME, error.strerror))
            with log:
                started = subprocess.Popen([sys.executable, os.path.join(HERE, "service.py")], cwd="/", stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
                                           env=dict(os.environ, TVS_HOME=HOME))
        if time.monotonic() > late:
            raise Problem("the service that owns the TVs did not start\n       What it said is in service.log, in the folder of the TVs")
        time.sleep(0.02)


def ask(method: str, path: str, body: bytes = b"") -> "tuple[int, IO[bytes]]":
    """The status of the answer, and the file to read the rest from."""
    said, late = "", time.monotonic() + START_S
    while True:
        with connect() as link:
            link.settimeout(ANSWER_S)
            answer = link.makefile("rb")  # stays open after the socket's own name for it is closed
            try:
                link.sendall(("%s /%s HTTP/1.0\r\nMark: %s\r\nContent-Length: %d\r\n\r\n" % (method, path, mark(), len(body))).encode() + body)
                status = answer.readline().split()
            except ConnectionError:
                status = []
            except TimeoutError:
                with open(os.path.join(HOME, ".service.lock")) as lock:
                    raise Problem("the service that owns the TVs hangs\n       End it: kill -9 %s. The TVs run on, and the next command starts a new one" % lock.read())
            if path.startswith("do/"):
                link.settimeout(None)  # a command in a TV can take as long as it was given
        if not status:
            if time.monotonic() > late:
                raise Problem("the service that owns the TVs gives no answer\n       What it said is in service.log, in the folder of the TVs")
            time.sleep(0.02)
            continue  # it was ending, and took nothing: the next one does it
        while answer.readline().strip():
            pass
        if int(status[1]) != 409:
            return int(status[1]), answer
        other, late = json.load(answer), time.monotonic() + START_S
        if other["busy"] and other["busy"] != said:
            said = other["busy"]
            print("waiting: the service runs the code of %s, and is busy with %s" % (other["from"], said), file=sys.stderr, flush=True)
        time.sleep(0.3 if other["busy"] else 0.02)


def get(path: str) -> Any:
    return json.load(ask("GET", path)[1])


def post(path: str) -> Any:
    status, answer = ask("POST", path)
    text = answer.read()
    if status >= 400:
        raise Problem(text.decode() or "the service knows no %s" % path)
    return json.loads(text) if text else None


def events() -> Iterator[dict[str, Any]]:
    """All TVs, and then what changes, at least one event each second. It goes on when another service takes over."""
    while True:
        try:
            for line in ask("GET", "events")[1]:
                if line.startswith(b"data: "):
                    yield json.loads(line[6:])
        except ConnectionError:
            pass


def running() -> dict[str, dict[str, Any]]:
    """The TVs with an emulator or a job, by version."""
    return {t["version"]: t for t in get("list")["tvs"] if t["pid"] or t["state"] in (*UNDER_WAY, "stopping")}


def call(name: str, *arguments: Any) -> Any:
    """Runs a function in the service (service.CALLS) and returns what it returns."""
    said: dict[str, Any] = {}
    for line in ask("POST", "do/" + name, json.dumps(arguments).encode())[1]:
        said = json.loads(line)
        if "waits" in said:
            print("waiting for " + said["waits"], file=sys.stderr, flush=True)
    if "error" in said:
        raise (NoAnswer if said["silent"] else Problem)(said["error"])
    if "done" not in said:
        raise Problem("the service of the TVs was ended while it did this\n       The TVs go on. Try it again")
    return said["done"]


# tv.py says what each does
install, shell, press, open_app, close, open_with_devtools, evaluate, developer_mode, open_apps, apps_focused, settled, forward, keep_disk = (
    functools.partial(call, name) for name in ("install", "shell", "press", "open_app", "close", "open_with_devtools", "evaluate", "developer_mode",
                                               "open_apps", "apps_focused", "settled", "forward", "keep_disk"))
