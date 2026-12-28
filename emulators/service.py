#!/usr/bin/env python3
"""The service that owns the TVs of one home: it starts, stops and watches them, and serves the view. tvs starts it
(client.py). It ends by itself when nobody needs it, and can be killed at any time: the TVs go on, and the next one finds them."""
import contextlib, fcntl, json, os, shutil, socket, socketserver, sys, threading, time

import client, fleet, images, keys, tv, view

IDLE_S = 600


def press(version, names):
    """The keys of the drawn remote wait for nothing. The others (digits, colours) go the way of the commands."""
    display = fleet.tvs[version].facts["display"]
    if not display or not all(name in keys.REMOTE for name in names):
        return tv.press(version, names)
    for n, name in enumerate(names):
        time.sleep(tv.KEY_GAP_S if n else 0)
        view.Camera.stir(display)
        why = view.Hand.do(display, "down " + name) or view.Hand.do(display, "up")
        if why:
            raise images.Problem("the key %s did not reach Tizen %s: %s" % (name, version, why))


# What a client may run here, and how it is called when another one waits for it.
CALLS = {"install": (fleet.install, "an install"), "shell": (tv.shell, "a command of tvs"), "press": (press, "keys"), "open_app": (tv.open_app, "an app that opens"),
         "close": (tv.close, "an app that closes"), "open_with_devtools": (tv.open_with_devtools, "an app that opens"), "evaluate": (tv.evaluate, "an app"),
         "developer_mode": (tv.developer_mode, "Developer Mode"), "open_apps": (tv.open_apps, "Apps"), "apps_focused": (tv.apps_focused, "Apps"),
         "settled": (tv.settled, "the end of a start"), "forward": (tv.forward, "a port"),
         "keep_disk": (tv.keep_disk, "a copy of its disk")}
doing: list[str] = []  # the calls that run now


class Socket(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads, request_queue_size = True, 64


class Handler(view.Handler):
    """The socket: all that the page can ask, and what only a program of this person may."""
    MARK = client.mark()

    def ours(self):
        return True

    here = ours

    def parse_request(self):
        """A client with other code gets its own service. `list` is for everybody: it waits for nothing."""
        if not super().parse_request():
            return False
        in_place()
        if self.headers.get("Mark") in (self.MARK, None) or self.path == "/list":
            return True
        busy = fleet.busy() or ", ".join(doing)
        self.answer(409, "application/json", json.dumps({"from": images.HERE, "busy": busy}).encode())
        if not busy:
            self.wfile.flush()
            end()
        return False

    def do_POST(self):
        what, *rest = self.path.split("/")[1:]
        if what in ("view", "phone") and rest[:1] == ["on"] and len(rest) == 2 and rest[1].isdigit():
            why = view.Here.on(int(rest[1])) or (view.Phone.on() if what == "phone" else None)
            if what == "phone" and view.Phone.server:
                view.Phone.find_way(*view.Phone.server.server_address)  # tvs share says it at once
            return self.answer(200, "application/json", json.dumps({**view.Phone.state(), "address": view.Here.address(), "why": why}).encode())
        if what == "view" and rest == ["off"]:
            view.Here.off()
            return self.answer(204)
        if what == "get" and rest and rest[0] in fleet.tvs:
            fleet.tvs[rest[0]].get()
            return self.answer(204)
        if what == "start" and len(rest) == 4 and rest[0] in fleet.tvs:
            began = fleet.tvs[rest[0]].start(rest[1], rest[2] == "live-tv", source=rest[3])
            return self.answer(200, "application/json", json.dumps({"began": began}).encode())
        if what == "restart" and len(rest) == 1 and rest[0] in fleet.tvs:
            return self.answer(200, "application/json", json.dumps({"began": fleet.tvs[rest[0]].restart()}).encode())
        if what == "do" and rest and rest[0] in CALLS:
            return self.do(rest[0], json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        super().do_POST()

    def do(self, name, arguments):
        """Runs a function for a client, which hears what it waits for. Once begun, it goes on when the client has gone."""
        self.send_response(200)
        self.end_headers()
        self.wfile.flush()  # from here on the client knows that it was taken
        does, what = CALLS[name]
        doing.append(what)
        used = [fleet.tvs[version] for version in (arguments[1] if name == "install" else arguments[:1]) if version in fleet.tvs]
        for one in used:
            one.used = float("inf")  # nobody stops it for its memory now
        said = {}

        def tell(waits):
            line = json.dumps({"waits": waits} if said.get("waits") != waits else {})
            said["waits"] = waits
            self.wfile.write(line.encode() + b"\n")
        tv.asked.set((what, tell))
        try:
            answer = {"done": does(*arguments)}
        except Exception as error:
            answer = {"error": images.in_words(error), "silent": isinstance(error, OSError)}
        finally:
            doing.remove(what)
            for one in used:
                one.used = time.time()
        self.wfile.write(json.dumps(answer).encode())


def alone() -> bool:
    """Is this the one service of the home? The lock stays with the process."""
    global lock
    os.makedirs(images.HOME, exist_ok=True)
    lock = open(os.path.join(images.HOME, ".service.lock"), "a")
    late = time.monotonic() + client.START_S
    while time.monotonic() < late:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            lock.truncate(0)
            lock.write(str(os.getpid()))  # client.py names it when this service hangs
            lock.flush()
            return True
        except BlockingIOError:
            with socket.socket(socket.AF_UNIX) as other:
                if other.connect_ex(client.SOCKET) == 0:
                    return False
        time.sleep(0.02)  # it is on its way in, or out
    return False


def end() -> None:
    with contextlib.suppress(FileNotFoundError):
        os.remove(client.SOCKET)
    os._exit(0)


def in_place() -> None:
    """Ends here when the home was moved or removed: all paths of this service lead to the old place. The TVs run on."""
    try:
        if os.path.samestat(os.stat(lock.name), os.fstat(lock.fileno())):
            return
    except FileNotFoundError:
        pass
    os._exit(0)


def listen() -> None:
    before = os.umask(0o177)
    server = Socket(client.SOCKET, Handler)
    os.umask(before)
    threading.Thread(target=server.serve_forever, daemon=True).start()


def main() -> None:
    if not alone():
        return
    if os.path.lexists(client.SOCKET):
        os.remove(client.SOCKET)
    shutil.rmtree(tv.WORK, ignore_errors=True)
    os.makedirs(tv.WORK)
    fleet.look()
    view.resume()
    listen()
    used, said = time.monotonic(), ""
    while True:
        if fleet.busy() or doing or view.used() or any(one.facts["pid"] for one in fleet.tvs.values()):
            used = time.monotonic()
        elif time.monotonic() - used > IDLE_S:
            view.Here.off()  # nobody looks: the port is closed also for the next service
            end()
        time.sleep(0.5 if fleet.busy() else 2)
        in_place()
        if not os.path.lexists(client.SOCKET):  # somebody removed it, and no client finds this service
            listen()
        try:
            fleet.wake()
            fleet.look()
        except Exception as error:  # no more files or threads for a while: what is under way goes on, and the next look finds the rest
            if str(error) != said:
                said = str(error)
                print("could not look at the TVs:", said, file=sys.stderr, flush=True)


if __name__ == "__main__":
    sys.exit(main())
