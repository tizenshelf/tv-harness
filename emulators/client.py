"""The way to the service that owns the TVs (service.py), over a socket in the home that only its owner can open. It starts
the service when none runs, and replaces one that runs other code, when that one has nothing to do."""
import glob, hashlib, json, os, socket, subprocess, sys, time
from typing import IO, Any

from images import HERE, HOME, Problem

SOCKET = os.path.join(HOME, "service.sock")
START_S = 10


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
            os.makedirs(HOME, exist_ok=True)
            with open(os.path.join(HOME, "service.log"), "a") as log:
                started = subprocess.Popen([sys.executable, os.path.join(HERE, "service.py")], cwd="/", stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
                                           env=dict(os.environ, TVS_HOME=HOME))
        if time.monotonic() > late:
            raise Problem("the service that owns the TVs did not start\n       What it said is in service.log, in the folder of the TVs")
        time.sleep(0.02)


def ask(method: str, path: str) -> "tuple[int, IO[bytes]]":
    """The status of the answer, and the file to read the rest from."""
    said = ""
    while True:
        with connect() as link:
            answer = link.makefile("rb")  # stays open after the socket's own name for it is closed
            try:
                link.sendall(("%s /%s HTTP/1.0\r\nMark: %s\r\nContent-Length: 0\r\n\r\n" % (method, path, mark())).encode())
                status = answer.readline().split()
            except ConnectionError:
                status = []
        if not status:
            continue  # it was ending, and took nothing: the next one does it
        while answer.readline().strip():
            pass
        if int(status[1]) != 409:
            return int(status[1]), answer
        other = json.load(answer)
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
