# The page behind "tvs view" (view.html), served by service.py: every running TV, live, all side by side or one large,
# with the keyboard as its remote. It starts and stops TVs and installs a .wgt that is dropped on one. A test does not
# notice it, but a key you press reaches the TV that a test is using.
# All pictures go over one connection (feed), each TV in the size the page shows it: a browser opens
# only six connections to one address, and one per TV left none for the keys. A picture that did not
# change is not sent, and a page that falls behind gets the newest one, never a queue.
# It listens on 127.0.0.1 only (Here), and takes no request of another user, program or web page. "tvs share" opens it to
# the network as well, for who has the key (Phone).
import hashlib, hmac, http.server, ipaddress, json, os, re, secrets, shutil, socket, struct, subprocess, sys, tempfile, threading, time

from typing import Any

import fleet, keys, qr, tv
from images import in_words

E = os.path.dirname(os.path.realpath(__file__))
WIDTHS, RATES, GONE = (480, 960, 1920), (8, 25), 0xFFFFFFFF
LARGEST_APP = 1 << 30
fresh = threading.Condition()


def read(name):
    with open(os.path.join(E, name), "rb") as file:
        return file.read()


def seconds() -> float:
    """Seconds that no change of the clock moves, and that go on while this computer sleeps."""
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def dark(picture: bytes, width: int) -> bool:
    """Is this JPEG black? A block of 16x16 points without anything in it takes 3 bytes or so, and one of a TV's picture 10 and more."""
    return len(picture) - 700 < width * (width * 9 // 16) // 256 * 5


def screen(display: int) -> str:
    """Which X server a display has now: another one after the TV started again, "" when it is off."""
    try:
        with open("/tmp/.X%d-lock" % display) as file:
            return file.read()
    except OSError:
        return ""


class Camera:
    """The pictures of one TV at one size and rate, taken while somebody looks.

    A screen that nobody uses is read RATES[0] times a second, whatever the rate: reading it costs the same when
    nothing moves. A key or a change brings the full rate, until the screen was still for STILL seconds. The full rate
    needs 0.15 s to come, so STILL is long: a person who uses the TV never waits for it."""
    all, lock, STILL = {}, threading.Lock(), 30
    last: dict[str, bytes] = {}  # by version: the last picture that is not black. A TV that ended by itself is shown with it

    @classmethod
    def use(cls, display, width, rate):
        with cls.lock:
            camera = cls.all.get((display, width, rate))
            if not camera or not camera.works():
                camera = cls.all[(display, width, rate)] = cls(display, width, rate)
            camera.users += 1
            return camera

    @classmethod
    def stir(cls, display):
        """A key goes to this TV: its picture will change."""
        with cls.lock:
            for camera in cls.all.values():
                if camera.display == display:
                    camera.lively = time.monotonic() + cls.STILL
                    camera.pace()

    def leave(self):
        with self.lock:
            self.users -= 1
            if not self.users:
                for process in filter(None, (self.process, self.next)):
                    process.kill()
                if self.all.get(self.key) is self:
                    del self.all[self.key]

    def works(self):
        # ffmpeg does not end with the screen: it goes on and repeats the last picture
        return self.process.poll() is None and self.screen == screen(self.display)

    def __init__(self, display, width, rate):
        self.key, self.users, self.number, self.picture, self.display = (display, width, rate), 0, 0, b"", display
        self.screen, self.next, self.lively, self.rate, self.began = screen(display), None, time.monotonic() + self.STILL, rate, time.time()
        self.film("process", self.rate)

    def film(self, name, rate):
        scale = [] if self.key[1] == 1920 else ["-vf", "scale=%d:-2:flags=area" % self.key[1]]
        process = subprocess.Popen(["nice", "ffmpeg", "-loglevel", "quiet", "-fflags", "nobuffer", "-analyzeduration", "0", "-probesize", "32",
                                    "-f", "x11grab", "-draw_mouse", "0", "-framerate", str(rate), "-video_size", "1920x1080",
                                    "-i", ":%d+12,12" % self.display, *scale, "-fps_mode", "passthrough", "-c:v", "mjpeg", "-q:v", "3", "-threads", "1",
                                    "-flags", "+bitexact", "-f", "mpjpeg", "-flush_packets", "1", "-"], stdout=subprocess.PIPE)
        setattr(self, name, process)
        threading.Thread(target=self.read, args=(process,), daemon=True).start()

    def pace(self):
        """Starts the reader for the rate that the screen needs now. It takes over with its first picture."""
        rate = self.key[2] if time.monotonic() < self.lively else RATES[0]
        if rate != self.rate and not self.next and self.users:
            self.rate = rate
            self.film("next", rate)

    def read(self, process):
        out = process.stdout
        while line := out.readline():
            if line.lower().startswith(b"content-length:"):
                size = int(line.split(b":")[1])
                while out.readline().strip():
                    pass
                picture = out.read(size)
                with self.lock:
                    if process is self.next:
                        self.process.kill()
                        self.process, self.next = process, None
                    elif process is not self.process:
                        break
                    moved = picture != self.picture
                    if moved and self.picture:
                        self.lively = time.monotonic() + self.STILL
                    self.pace()
                if not dark(picture, self.key[1]):
                    for one in fleet.tvs.values():
                        if one.facts["display"] == self.display and (moved or not one.facts["picture"]):
                            self.last[one.version] = picture
                            one.came(self.began)
                if moved:
                    with fresh:
                        self.picture, self.number = picture, self.number + 1
                        fresh.notify_all()
        process.kill()
        process.wait()
        out.close()
        with self.lock:
            if process is self.next:  # it ended before its first picture: try again
                self.next, self.rate = None, 0


class Hand:
    """The pointer on one TV's remote, kept open (keys.py): a key is there in a few milliseconds.

    A key goes up by itself after LONGEST seconds: a phone that loses the network cannot let go of it."""
    all: dict[int, tuple[str, subprocess.Popen[str]]] = {}
    held: dict[int, threading.Timer] = {}
    lock, LONGEST = threading.Lock(), 10

    @classmethod
    def do(cls, display: int, line: str) -> str:
        """Returns "" when the TV's remote took it, else why not."""
        with cls.lock:  # one at a time: two people can press keys
            timer = cls.held.pop(display, None)
            if timer:
                timer.cancel()
            now = screen(display)
            on, hand = cls.all.get(display, ("", None))
            if not hand or hand.poll() is not None or on != now:
                if hand:
                    hand.kill()
                    hand.wait()
                hand = subprocess.Popen([sys.executable, "-I", os.path.join(E, "keys.py"), str(display)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
                cls.all[display] = now, hand
            if line != "up":
                timer = cls.held[display] = threading.Timer(cls.LONGEST, cls.do, (display, "up"))
                timer.daemon = True
                timer.start()
            try:
                hand.stdin.write(line + "\n")
                hand.stdin.flush()
                said = hand.stdout.readline().strip()
            except OSError:
                said = ""
            return "" if said == "ok" else said or "the TV has stopped"


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    phone = False  # True: for the other devices in the network


class Here:
    """The page for this computer. Each user and program here can reach 127.0.0.1, so the page needs a key: "tvs view" puts
    one that opens it once in the address, and the browser gets a cookie for it."""
    lock, server, port, cookie, keys = threading.Lock(), None, 8790, "", set()

    @classmethod
    def on(cls, port):
        """Returns why not, or None."""
        with cls.lock:
            if not shutil.which("ffmpeg"):
                return "the view needs ffmpeg for its pictures, and this computer does not have it\n       Install it with your package manager, then start the view again"
            if cls.server and cls.port != port:
                return "the view runs already, on port %d\n       Close it first: tvs view off" % cls.port
            if not cls.server:
                try:
                    cls.server = Server(("127.0.0.1", port), Handler)
                except OSError:
                    return "another program uses port %d\n       Take another one: tvs view --port <number>" % port
                cls.port = cls.server.server_address[1]
                threading.Thread(target=cls.server.serve_forever, daemon=True).start()
                remember()
            return None

    @classmethod
    def off(cls):
        with cls.lock:
            server, cls.server = cls.server, None
            if server:
                server.shutdown()
                server.server_close()
                remember()
        with fresh:
            fresh.notify_all()  # an open page gets no more pictures

    @classmethod
    def address(cls):
        """Opens the page once."""
        key = secrets.token_urlsafe(16)
        cls.keys.add(key)
        return "http://127.0.0.1:%d/?k=%s" % (cls.port, key)


def digest(cookie: str) -> str:
    return hashlib.sha256(cookie.encode()).hexdigest()


class Phone:
    """The same page for a phone or another computer in the same network, off until somebody turns it on.

    It gets a server of its own, on this computer's address in the network. Who comes in needs the key: it is in the
    address of the QR code, and a computer without a camera gets in with the six digits of the code. Both are new each
    time, and the code is new after each use. Each device gets a cookie of its own, so that one can be removed. After
    WRONG wrong codes, only the QR code opens it. It goes off by itself when nobody used it for IDLE."""
    IDLE, WRONG = 2 * 3600, 10
    lock, server, key, address, name, used, code, wrong, guests, changed = threading.Lock(), None, "", "", "", 0, "", 0, {}, 0

    @classmethod
    def tell(cls):
        """What state() says is new: this computer's page hears of it."""
        with fleet.changed:
            cls.changed = fleet.tell()
        remember()

    @classmethod
    def renew(cls):
        cls.key, cls.code, cls.wrong = secrets.token_urlsafe(16), "%06d" % secrets.randbelow(10 ** 6), 0

    @classmethod
    def admit(cls, browser):
        """A device came in with the key or the code. Returns its cookie."""
        words = lambda names: next((word for name, word in names if name in browser), "")
        program = words((("Firefox", "Firefox"), ("Edg", "Edge"), ("Chrome", "Chrome"), ("Safari", "Safari"))) or "A browser"
        system = words((("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"), ("Windows", "Windows"), ("Mac OS", "Mac"), ("Linux", "Linux")))
        token = secrets.token_urlsafe(16)
        cls.guests[digest(token)] = {"id": secrets.token_hex(4), "kind": "Phone" if system in ("Android", "iPhone") else "Tablet" if system == "iPad" else "Computer",
                             "what": program + (" on " + system if system else ""), "since": seconds(), "seen": seconds()}
        cls.tell()
        return token

    @classmethod
    def remove(cls, ident):
        """Takes one device out. The link and the code that it may still have end with it."""
        with cls.lock:
            cls.guests = {token: guest for token, guest in cls.guests.items() if guest["id"] != ident}
            if cls.key:
                cls.renew()
        cls.tell()
        with fresh:
            fresh.notify_all()  # its pictures end now

    @staticmethod
    def where():
        """This computer's address in the network it uses, or None. Nothing is sent."""
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            try:
                probe.connect(("192.0.2.1", 9))
            except OSError:
                return None
            found = ipaddress.ip_address(probe.getsockname()[0])
        return None if found.is_loopback else str(found)

    @staticmethod
    def named(address):
        """This computer's name in the network (NAME.local, which Avahi or systemd-resolved answers), when it leads to
        the address. It is easier to type than the numbers. "" when the network does not know it."""
        name = socket.gethostname().split(".")[0].lower() + ".local"
        try:
            found = {info[4][0] for info in socket.getaddrinfo(name, None, socket.AF_INET)}
        except OSError:
            return ""
        return name if address in found and re.fullmatch(r"[a-z0-9-]{1,63}\.local", name) else ""

    @classmethod
    def on(cls):
        """Turns it on. Returns why not, or None."""
        with cls.lock:
            if cls.server:
                return None
            address = cls.where()
            if not address:
                return "this computer is in no network"
            if ipaddress.ip_address(address).is_global:
                return "this computer is on the internet directly (%s), and not behind a router: everybody could reach the TVs" % address
            cls.used = seconds()
            cls.renew()
            why = cls.listen(address)
            if not why:
                threading.Thread(target=cls.watch, args=(cls.key,), daemon=True).start()
            return why

    @classmethod
    def listen(cls, address):
        for port in (Here.port, 0):  # the same port, or a free one when something else has it
            try:
                server = Server((address, port), Handler)
                break
            except OSError as error:
                why = str(error)
        else:
            return why
        server.phone = True
        cls.server, cls.address, cls.name = server, address, ""
        threading.Thread(target=server.serve_forever, daemon=True).start()
        naming = threading.Thread(target=cls.find_name, args=(address,), daemon=True)
        naming.start()
        naming.join(1)  # a known name is there in milliseconds; a slow answer comes later
        cls.tell()
        return None

    @classmethod
    def off(cls):
        with cls.lock:
            cls.key, cls.guests = "", {}  # an open page gets no more pictures
            cls.drop()
        with fresh:
            fresh.notify_all()  # also a page that waits for a still TV ends now

    @classmethod
    def drop(cls):
        server, cls.server = cls.server, None
        if server:
            server.shutdown()
            server.server_close()
        cls.tell()

    @classmethod
    def find_name(cls, address):
        name = cls.named(address)
        if cls.address == address:  # not moved to another network meanwhile
            cls.name = name
            cls.tell()

    @classmethod
    def watch(cls, key):
        """Follows this computer to another network, and turns off what nobody uses."""
        while True:
            with cls.lock:
                if cls.key != key:
                    return
                if seconds() - cls.used > cls.IDLE:
                    cls.key, cls.guests = "", {}
                    return cls.drop()
                address = cls.where()
                if address != cls.address or not cls.server:
                    cls.drop()
                    cls.address = ""
                    if address and not ipaddress.ip_address(address).is_global:
                        cls.listen(address)
            time.sleep(3)

    @classmethod
    def right(cls, code):
        with cls.lock:
            if not cls.key or cls.wrong >= cls.WRONG:
                return False
            good = hmac.compare_digest(re.sub(r"\D", "", code), cls.code)
            cls.wrong += 1
            if good:
                cls.code, cls.wrong = "%06d" % secrets.randbelow(10 ** 6), 0  # a code opens it once
            cls.tell()
            return good

    @classmethod
    def state(cls):
        server = cls.server
        if not server or not cls.key:
            return {"on": bool(cls.key), "url": "", "at": "", "code": "", "guests": []}
        numbers, now = "%s:%d" % (cls.address, server.server_address[1]), seconds()
        guests = [{**guest, "since": int(now - guest["since"]), "seen": int(now - guest["seen"])} for guest in cls.guests.values()]
        return {"on": True, "url": "http://%s/?k=%s" % (numbers, cls.key), "at": "%s:%d" % (cls.name, server.server_address[1]) if cls.name else numbers,
                "numbers": numbers, "code": cls.code if cls.wrong < cls.WRONG else "", "guests": guests}

    @classmethod
    def hosts(cls, server):
        """The Host headers that a page of ours sends: no other name, as a web page could point one here."""
        names = [server.server_address[0]] + ([cls.name] if cls.name else []) if getattr(server, "phone", False) else ["127.0.0.1", "localhost"]
        return ["%s:%d" % (name, server.server_address[1]) for name in names]


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: Any
    clients, counting = 0, threading.Lock()  # the connections of all clients

    def handle(self):
        with self.counting:
            Handler.clients += 1
        try:
            super().handle()
        except ConnectionError:
            pass  # the client has gone
        finally:
            with self.counting:
                Handler.clients -= 1

    def log_message(self, *args):
        pass

    def remote(self):
        return getattr(self.server, "phone", False)

    def ours(self):
        """Is this our own page that asks? On the network it also needs the key."""
        hosts = Phone.hosts(self.server)
        origin = self.headers.get("Origin")
        if self.headers.get("Host") not in hosts or (origin is not None and origin not in ["http://" + h for h in hosts]):
            return False
        given = re.search(r"(?:^|;\s*)%s=([\w-]+)" % self.cookie(), self.headers.get("Cookie") or "")
        if not self.remote():
            return bool(given) and hmac.compare_digest(given.group(1), Here.cookie)
        self.guest = digest(given.group(1)) if given else ""
        return self.here()

    def cookie(self):
        """Its name: a browser sends the cookies of an address to each of its ports, and another home has its view on another."""
        return "tvs%d" % self.server.server_address[1]

    def here(self):
        """Is the device of this request still let in? Notes that it is in use."""
        if not self.remote():
            return self.server is Here.server
        guest = Phone.guests.get(self.guest)
        if guest:
            guest["seen"] = Phone.used = seconds()
        return bool(guest)

    def come_in(self, query):
        """Who has no cookie yet: the key of the QR code or the code of the form moves into one, and out of the address bar."""
        given = re.fullmatch(r"k=([\w-]+)", query)
        if not self.remote():
            if given and given.group(1) in Here.keys:
                Here.keys.remove(given.group(1))
                return self.let_in(Here.cookie)
            if self.ours():
                return self.let_in(Here.cookie)  # the address was opened before in this browser
            return self.answer(403, "text/plain; charset=utf-8", b"Open it with: tvs view")
        if given and Phone.key and hmac.compare_digest(given.group(1), Phone.key):
            return self.let_in(Phone.admit(self.headers.get("User-Agent") or ""))
        page = read("enter.html").replace(b"{why}", b"That link is an old one." if given else b"")
        self.answer(403, "text/html; charset=utf-8", page)

    def let_in(self, cookie):
        self.send_response(303)
        self.send_header("Location", "/")
        self.send_header("Set-Cookie", "%s=%s; HttpOnly; SameSite=Lax; Max-Age=86400; Path=/" % (self.cookie(), cookie))
        self.send_header("Content-Length", "0")
        self.end_headers()

    def enter(self, size):
        """The code from the form. The form is ours: another page in the same browser cannot send it."""
        hosts = Phone.hosts(self.server)
        if self.headers.get("Host") not in hosts or self.headers.get("Origin") not in [None] + ["http://" + h for h in hosts] or size > 100:
            self.close_connection = True
            return self.answer(404)
        if Phone.right(self.rfile.read(size).decode(errors="replace")):
            Phone.used = seconds()
            return self.let_in(Phone.admit(self.headers.get("User-Agent") or ""))
        left = Phone.WRONG - Phone.wrong
        why = "That code is not right. %s left." % ("1 try is" if left == 1 else "%d tries are" % left) if left > 0 else "Too many wrong codes. On the other computer, turn the sharing off and on for a new one."
        self.answer(403, "text/html; charset=utf-8", read("enter.html").replace(b"{why}", why.encode()))

    def answer(self, code, kind="text/plain", body=b""):
        self.send_response(code)
        self.answer_body(kind, body)

    def answer_body(self, kind, body):
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        what, _, query = self.path.lstrip("/").partition("?")
        if what == "" and (query or not self.ours()):
            return self.come_in(query)
        if what == "font" and self.remote():
            return self.answer(200, "font/woff2", read("view-font.woff2"))  # the page that asks for the code has it too
        if not self.ours():
            return self.answer(403)
        if what in ("phone", "phone.svg") and not self.remote():
            state = Phone.state()
            if what == "phone":
                return self.answer(200, "application/json", json.dumps(state).encode())
            return self.answer(200, "image/svg+xml", qr.svg(state["url"]).encode()) if state["url"] else self.answer(404)
        if what == "":
            return self.answer(200, "text/html", read("view.html"))
        if what == "font":
            return self.answer(200, "font/woff2", read("view-font.woff2"))
        if what == "list":
            fleet.look()
            return self.answer(200, "application/json", json.dumps({"tvs": fleet.news(-1, 0)[1], "from": E, "pid": os.getpid()}).encode())
        if what == "events":
            return self.events()
        if what == "feed":
            return self.feed(query)
        if what.startswith("last/") and what[5:] in Camera.last:
            return self.answer(200, "image/jpeg", Camera.last[what[5:]])
        display = fleet.tvs[what[8:]].facts["display"] if what.startswith("picture/") and what[8:] in fleet.tvs else None
        width = re.fullmatch(r"width=(\d{2,4})", query)
        if display:
            try:
                picture = subprocess.run(["ffmpeg", "-loglevel", "quiet", "-f", "x11grab", "-draw_mouse", "0", "-video_size", "1920x1080", "-i", ":%d+12,12" % display, "-frames:v", "1",
                                          "-vf", "scale=%s:-2:flags=area" % (width.group(1) if width else 1920), "-c:v", "png", "-f", "image2pipe", "-"], capture_output=True).stdout
            except OSError as error:
                return self.answer(502, body=in_words(error).encode())
            if not picture:
                return self.answer(502, body=b"the TV gave no picture. Try again")
            self.send_response(200)
            self.send_header("Content-Disposition", 'attachment; filename="tizen-%s-%s.png"' % (what[8:], time.strftime("%H%M%S")))
            return self.answer_body("image/png", picture)
        self.answer(404)

    def events(self):
        """All TVs, and then each one that changed, as server-sent events. An event also comes when nothing changed, so that a
        page notices a computer that is gone. "share" is for this computer's page: who may come in, and who is there."""
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.connection.settimeout(15)
        seen = -1
        try:
            while self.here():
                now, tvs = fleet.news(seen, 1)
                told = {"tvs": tvs, "far": self.remote()}
                if not self.remote() and Phone.changed > seen:
                    told["share"] = Phone.state()
                self.wfile.write(b"data: %s\n\n" % json.dumps(told).encode())
                seen = now
        except OSError:
            pass  # the page was closed

    def feed(self, query):
        """?<display>.<width>.<rate>,...: each picture as display, length (two 32-bit numbers) and JPEG."""
        displays = {one.facts["display"] for one in fleet.tvs.values()}
        wanted = []
        for part in query.split(","):
            numbers = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", part)
            if numbers:
                display, width, rate = map(int, numbers.groups())
                if display in displays and width in WIDTHS and rate in RATES:
                    wanted.append((display, width, rate))
        if not wanted or len(wanted) > 20:
            return self.answer(404)
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        # a phone that went away takes nothing: after this time its pictures stop. And little may wait on the way
        self.connection.settimeout(15)
        self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 1 << 18)

        def shut():  # the sharing or the view was turned off, or this device was removed
            return self.guest not in Phone.guests if self.remote() else self.server is not Here.server
        cameras = [Camera.use(*one) for one in wanted]
        sent = [0] * len(cameras)
        try:
            while all(c.works() for c in cameras) and not shut():
                self.here()
                with fresh:
                    fresh.wait_for(lambda: shut() or any(c.number != n for c, n in zip(cameras, sent)), 2)
                    new = [(i, c.number, c.display, c.picture) for i, c in enumerate(cameras) if c.number != sent[i]]
                if not new and not shut():
                    self.wfile.write(struct.pack(">II", 0, 0))  # tells the page, and us, that the other end is there
                for i, number, display, picture in new:
                    self.wfile.write(struct.pack(">II", display, len(picture)) + picture)
                    sent[i] = number
            if shut() and self.remote():
                self.wfile.write(struct.pack(">II", GONE, 0))  # the page says so, and does not ask again
        except OSError:
            pass  # the page was closed, or asks for other pictures
        # (a TV that stopped or started again ends the loop too: the page then asks for the pictures again)
        finally:
            for camera in cameras:
                camera.leave()

    def do_POST(self):
        what, *rest = self.path.split("/")[1:]
        size = int(self.headers.get("Content-Length") or 0)
        if what == "enter" and self.remote():
            return self.enter(size)
        if what == "phone" and rest in (["on"], ["off"]) and not self.remote() and self.ours() and not size:
            why = Phone.on() if rest == ["on"] else Phone.off()
            return self.answer(200, "application/json", json.dumps({**Phone.state(), "why": why}).encode())
        if what == "phone" and rest[:1] == ["remove"] and len(rest) == 2 and not self.remote() and self.ours() and not size:
            Phone.remove(rest[1])
            return self.answer(200, "application/json", json.dumps(Phone.state()).encode())
        one = fleet.tvs.get(rest[0]) if self.ours() and rest else None
        if one is None or size > LARGEST_APP or (size and what != "install"):
            self.close_connection = True
            return self.answer(404)
        display = one.facts["display"]
        why = None  # "" is good, other words are why not
        if what == "press" and len(rest) == 2 and rest[1] in keys.REMOTE and display:
            Camera.stir(display)
            one.used = time.time()
            why = Hand.do(display, "down " + rest[1])
        elif what == "release" and display:
            why = Hand.do(display, "up")
        elif what == "click" and len(rest) == 3 and rest[1].isdigit() and rest[2].isdigit() and display:
            Camera.stir(display)
            one.used = time.time()
            why = Hand.do(display, "click %s %s" % (rest[1], rest[2])) or Hand.do(display, "up")
        elif what == "start":
            why = ""
            one.start()
        elif what == "instead" and len(rest) == 2 and rest[1] in fleet.tvs:  # the first starts, and the second stops for it
            why = ""
            one.start(instead=fleet.tvs[rest[1]])
        elif what == "stop":
            why = ""
            one.stop()
        elif what == "install" and one.facts["state"] == "on" and size:
            one.used = time.time()
            folder = tempfile.mkdtemp(dir=tv.WORK)
            app = os.path.join(folder, "That file")  # the page does not say its name
            try:
                with open(app, "wb") as file:
                    while size > 0 and (part := self.rfile.read(min(size, 1 << 20))):
                        file.write(part)
                        size -= len(part)
                why = "" if not size else "only a part of the file came"
            except OSError as error:  # the disk is full, or the page has gone
                why = in_words(error).split("\n")[0]
            if why:
                shutil.rmtree(folder)
            else:
                def install():
                    try:
                        fleet.install(app, [one.version])
                    except Exception:
                        pass  # the page is told of it, as of every install
                    finally:
                        shutil.rmtree(folder)
                threading.Thread(target=install, daemon=True).start()
        self.close_connection = self.close_connection or size > 0
        self.answer(404 if why is None else 502 if why else 204, body=(why or "").encode())


def resume() -> None:
    """Goes on as the service before this one: the page is there again, and a device that was let in still is."""
    was = fleet.kept("view")
    Here.cookie = was.get("cookie") or secrets.token_urlsafe(16)
    if was.get("port"):
        Here.on(was["port"])
    if was.get("share"):
        for name, value in was["share"].items():
            setattr(Phone, name, value)
        threading.Thread(target=Phone.watch, args=(Phone.key,), daemon=True).start()


def remember() -> None:
    share = {name: getattr(Phone, name) for name in ("key", "code", "wrong", "used", "guests")} if Phone.key else None
    fleet.keep("view", {"cookie": Here.cookie, "port": Here.server and Here.port, "share": share})


def used() -> bool:
    return bool(Handler.clients or Phone.key)
