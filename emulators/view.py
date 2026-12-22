# The page behind "tvs view" (view.html), served by service.py: every running TV, live, all side by side or one large,
# with the keyboard as its remote. It starts and stops TVs and installs a .wgt that is dropped on one. A test does not
# notice it, but a key you press reaches the TV that a test is using.
# All pictures go over one connection (feed), each TV in the size the page shows it: a browser opens
# only six connections to one address, and one per TV left none for the keys. A picture that did not
# change is not sent, and a page that falls behind gets the newest one, never a queue.
# It listens on 127.0.0.1 only (Here), and takes no request of another user, program or web page. "tvs share" opens it to
# the network as well, for who has the key (Phone).
import collections, hashlib, hmac, http.server, ipaddress, itertools, json, os, re, secrets, select, shutil, socket, struct, subprocess, sys, tempfile, threading, time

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
    locks: dict[int, threading.Lock] = {}  # one for each TV: a screen that hangs holds only its own keys
    LONGEST, ANSWER_S, HANGS = 10, 3, "the TV's screen does not answer. Stop the TV and start it again"

    @classmethod
    def do(cls, display: int, line: str) -> str:
        """Returns "" when the TV's remote took it, else why not."""
        lock = cls.locks.setdefault(display, threading.Lock())
        if not lock.acquire(timeout=cls.ANSWER_S):  # one at a time: two people can press keys
            return cls.HANGS
        try:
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
            assert hand.stdin and hand.stdout
            try:
                hand.stdin.write(line + "\n")
                hand.stdin.flush()
                answer = select.poll()
                answer.register(hand.stdout.fileno(), select.POLLIN)
                if not answer.poll(cls.ANSWER_S * 1000):
                    hand.kill()  # its answer would be taken for that of the next key
                    return cls.HANGS
                said = hand.stdout.readline().strip()
            except OSError:
                said = ""
            return "" if said == "ok" else said or "the TV has stopped"
        finally:
            lock.release()


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    phone = False  # True: for the other devices in the network

    def __init__(self, *arguments: Any) -> None:
        self.places = threading.Semaphore(64)  # the connections that the network can have at once. A page needs four
        super().__init__(*arguments)

    def process_request(self, request, client_address):
        if self.phone and not self.places.acquire(blocking=False):
            return self.shutdown_request(request)
        try:
            super().process_request(request, client_address)
        except RuntimeError:  # no thread for it
            if self.phone:
                self.places.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            if self.phone:
                self.places.release()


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


def computer() -> str:
    """This computer's name, as a phone shows it."""
    return re.sub(r"[^\w-]", "", socket.gethostname().split(".")[0])[:40] or "the computer"


def run(*command: str) -> str:
    """What a small program of the system says, or "" when it is not there or fails."""
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=5, env=dict(os.environ, LC_ALL="C")).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def firewall(address: str, port: int) -> dict[str, Any]:
    """Can a phone reach the port? closed: True, False, or None when this program cannot know. And the command that opens it."""
    if shutil.which("firewall-cmd"):
        card = next((line.split()[1] for line in run("ip", "-o", "-4", "addr").splitlines() if " %s/" % address in line), "")
        zone, usual = run("firewall-cmd", "--get-zone-of-interface=" + card), run("firewall-cmd", "--get-default-zone")
        words = ["--zone=" + zone] if zone and zone != usual else []
        said = run("firewall-cmd", *words, "--query-port=%d/tcp" % port)
        return {"closed": {"yes": False, "no": True}.get(said), "command": " ".join(["sudo firewall-cmd", *words, "--add-port=%d/tcp" % port])}
    if shutil.which("ufw", path=os.environ.get("PATH", "") + ":/usr/sbin:/sbin"):
        return {"closed": None, "command": "sudo ufw allow %d/tcp" % port}  # only root can ask it
    return {"closed": None, "command": ""}


def wifi() -> str:
    """The name of the Wi-Fi that this computer uses, or ""."""
    names = (line[4:].replace("\\:", ":") for line in run("nmcli", "-t", "-f", "ACTIVE,SSID", "device", "wifi", "list", "--rescan", "no").splitlines() if line.startswith("yes:"))
    return next(names, "") or run("iwgetid", "-r")


class Phone:
    """The same page for a phone or another computer in the same network, off until somebody turns it on.

    It gets a server of its own, on this computer's address in the network. Who comes in needs the key: it is in the
    address of the QR code, and a computer without a camera gets in with the six digits of the code. Both are new each
    time, and the code is new after each use. After WRONG wrong codes, only the QR code opens it, until somebody here asks
    for new digits. Each device gets a cookie of its own, so that one can be removed. A device that was here in the last
    KEEP seconds comes back by itself while this is on: a file of the owner has a hash of its cookie. It goes off by itself
    when nobody used it for IDLE."""
    IDLE, WRONG, KEEP, COUNTS = 2 * 3600, 10, 30 * 86400, 10
    lock, server, key, address, name, used, code, wrong, changed = threading.Lock(), None, "", "", "", 0, "", 0, 0
    guests: dict[str, dict[str, Any]] = {}  # by the hash of their cookie
    open: dict[str, int] = {}  # how many pages of a device hear the events now
    removed: set[str] = set()  # such a device is told so
    ended = ""  # why it went off: off, or idle
    typed, counts = 0, collections.deque([-1.0] * COUNTS, COUNTS)  # how many digits somebody has typed, and when that was said
    way: dict[str, Any] = {"closed": None, "command": "", "wifi": ""}  # what can be between this computer and a phone

    @classmethod
    def tell(cls, save=True):
        """What state() says is new: this computer's page hears of it."""
        with fleet.changed:
            cls.changed = fleet.tell()
        if save:
            remember()

    @classmethod
    def new_digits(cls):
        """The devices that are in stay in."""
        cls.code, cls.wrong, cls.typed = "%06d" % secrets.randbelow(10 ** 6), 0, 0

    @classmethod
    def renew(cls):
        cls.key = secrets.token_urlsafe(16)
        cls.new_digits()

    @classmethod
    def admit(cls, browser):
        """A device came in with the key or the code. Returns its cookie."""
        words = lambda names: next((word for name, word in names if name in browser), "")
        program = words((("Firefox", "Firefox"), ("Edg", "Edge"), ("Chrome", "Chrome"), ("Safari", "Safari")))
        name = words((("Android", "Android phone"), ("iPhone", "iPhone"), ("iPad", "iPad"), ("Windows", "Windows computer"), ("Mac OS", "Mac"), ("Linux", "Linux computer")))
        token = secrets.token_urlsafe(16)
        cls.guests[digest(token)] = {"id": secrets.token_hex(4), "name": name or "A device", "program": program, "seen": time.time(), "tv": ""}
        cls.tell()
        return token

    @classmethod
    def remove(cls, ident):
        """Takes one device out. The link and the code that it may still have end with it."""
        with cls.lock:
            for token in [token for token, guest in list(cls.guests.items()) if guest["id"] == ident]:
                del cls.guests[token]
                cls.removed.add(token)
            if cls.key:
                cls.renew()
        cls.tell()
        with fresh:
            fresh.notify_all()  # its pictures end now

    @classmethod
    def call(cls, ident, name):
        """Gives a device a name."""
        name = "".join(letter for letter in name if letter.isprintable()).strip()[:40]
        for guest in cls.guests.values():
            if guest["id"] == ident and name:
                guest["name"] = name
        cls.tell()

    @classmethod
    def hears(cls, token, by):
        """A page of this device begins (1) or ends (-1) to hear the events: the device is here, or away."""
        with fleet.changed:
            cls.open[token] = cls.open.get(token, 0) + by
        cls.tell()

    @classmethod
    def looks(cls, token, version):
        """The TV that a device has open."""
        cls.guests[token]["tv"] = version
        cls.tell(save=False)

    @classmethod
    def types(cls, count):
        """How many digits stand in the form of somebody who is not in. Not which, and no answer if they are right."""
        with cls.lock:
            if not cls.key or cls.wrong >= cls.WRONG or seconds() - cls.counts[0] < 1:
                return False
            cls.counts.append(seconds())
            cls.typed = count
        cls.tell(save=False)
        return True

    @classmethod
    def forget(cls):
        for token, guest in list(cls.guests.items()):
            if not cls.open.get(token) and time.time() - guest["seen"] > cls.KEEP:
                del cls.guests[token]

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
            cls.forget()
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
        threading.Thread(target=cls.find_way, args=(address, server.server_address[1]), daemon=True).start()
        cls.tell()
        return None

    @classmethod
    def off(cls):
        with cls.lock:
            cls.key, cls.ended = "", "off"  # an open page gets no more pictures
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
    def find_way(cls, address, port):
        way = {**firewall(address, port), "wifi": wifi()}
        if cls.address == address and way != cls.way:
            cls.way = way
            cls.tell(save=False)

    @classmethod
    def watch(cls, key):
        """Follows this computer to another network, and turns off what nobody uses."""
        for turn in itertools.count():
            with cls.lock:
                if cls.key != key:
                    return
                if seconds() - cls.used > cls.IDLE:
                    cls.key, cls.ended = "", "idle"
                    return cls.drop()
                if cls.typed and seconds() - cls.counts[-1] > 20:  # who typed has gone
                    cls.typed = 0
                    cls.tell(save=False)
                address = cls.where()
                if address != cls.address or not cls.server:
                    cls.drop()
                    cls.address = ""
                    if address and not ipaddress.ip_address(address).is_global:
                        cls.listen(address)
                elif cls.way["closed"] and turn % 5 == 4:  # somebody may have opened it
                    threading.Thread(target=cls.find_way, args=(address, cls.server.server_address[1]), daemon=True).start()
            time.sleep(3)

    @classmethod
    def right(cls, code):
        with cls.lock:
            if not cls.key or cls.wrong >= cls.WRONG:
                return False
            good = hmac.compare_digest(re.sub(r"\D", "", code), cls.code)
            cls.wrong, cls.typed = cls.wrong + 1, 0
            if good:
                cls.new_digits()  # a code opens it once
            cls.tell()
            return good

    @classmethod
    def state(cls):
        server = cls.server
        if not server or not cls.key:
            return {"on": bool(cls.key), "url": "", "at": "", "code": "", "guests": []}
        numbers, now = "%s:%d" % (cls.address, server.server_address[1]), time.time()
        guests = [{**guest, "seen": int(now - guest["seen"]), "here": cls.open.get(token, 0) > 0} for token, guest in cls.guests.items()]
        return {"on": True, "url": "http://%s/?k=%s" % (numbers, cls.key), "at": "%s:%d" % (cls.name, server.server_address[1]) if cls.name else numbers,
                "numbers": numbers, "code": cls.code if cls.wrong < cls.WRONG else "", "guests": guests,
                "wrong": cls.wrong, "left": cls.WRONG - cls.wrong, "typed": cls.typed, **cls.way}

    @classmethod
    def hosts(cls, server):
        """The Host headers that a page of ours sends: no other name, as a web page could point one here."""
        names = [server.server_address[0]] + ([cls.name] if cls.name else []) if getattr(server, "phone", False) else ["127.0.0.1", "localhost"]
        return ["%s:%d" % (name, server.server_address[1]) for name in names]


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version, timeout = "HTTP/1.1", 30  # seconds that a client may say nothing before its connection ends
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
        self.token = given.group(1) if given else ""
        self.guest = digest(self.token)
        return self.here()

    def cookie(self):
        """Its name: a browser sends the cookies of an address to each of its ports, and another home has its view on another."""
        return "tvs%d" % self.server.server_address[1]

    def here(self):
        """Is the device of this request still let in? Notes that it is in use."""
        if not self.remote():
            return self.server is Here.server
        guest = Phone.guests.get(self.guest) if Phone.key else None
        if guest:
            guest["seen"], Phone.used = time.time(), seconds()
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
        there = self.ours()  # a device that comes back keeps its cookie, also with a new code or an old link
        if given and Phone.key and hmac.compare_digest(given.group(1), Phone.key):
            return self.let_in(self.token if there else Phone.admit(self.headers.get("User-Agent") or ""))
        if there:
            return self.let_in(self.token)
        self.door("old" if given else "removed" if getattr(self, "guest", "") in Phone.removed else "enter")

    def door(self, state):
        """The page for who is not in: enter.html has the words of each state."""
        if Phone.wrong >= Phone.WRONG:
            state = "locked"
        page = read("enter.html").replace(b"{computer}", computer().encode()).replace(b"{state}", state.encode())
        self.answer(403, "text/html; charset=utf-8", page)

    def keep_cookie(self, cookie):
        self.send_header("Set-Cookie", "%s=%s; HttpOnly; SameSite=Lax; Max-Age=%d; Path=/" % (self.cookie(), cookie, Phone.KEEP))

    def let_in(self, cookie):
        self.send_response(303)
        self.send_header("Location", "/#in" if self.remote() else "/")  # the page of a device begins with "Connected"
        self.keep_cookie(cookie)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def from_the_door(self):
        """Does our own page for who is not in ask this? Another page in the same browser cannot."""
        hosts = Phone.hosts(self.server)
        return self.headers.get("Host") in hosts and self.headers.get("Origin") in [None] + ["http://" + h for h in hosts]

    def enter(self, size):
        """The code from the form."""
        if not self.from_the_door() or size > 100:
            self.close_connection = True
            return self.answer(404)
        if Phone.right(self.rfile.read(size).decode(errors="replace")):
            Phone.used = seconds()
            return self.let_in(Phone.admit(self.headers.get("User-Agent") or ""))
        self.answer(403, "application/json", json.dumps({"left": Phone.WRONG - Phone.wrong}).encode())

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
            self.send_response(200)
            self.keep_cookie(self.token if self.remote() else Here.cookie)  # its days begin again
            return self.answer_body("text/html", read("view.html"))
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
                                          "-vf", "scale=%s:-2:flags=area" % (width.group(1) if width else 1920), "-c:v", "png", "-f", "image2pipe", "-"], capture_output=True, timeout=10).stdout
            except subprocess.TimeoutExpired:
                return self.answer(502, body=Hand.HANGS.encode())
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
        page notices a computer that is gone. "share" is for this computer's page: who may come in, and who is there. The
        last event for a device says why it is the last: "gone" is removed, off or idle."""
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.connection.settimeout(15)
        seen = -1
        if self.remote():
            if hasattr(socket, "TCP_USER_TIMEOUT"):  # a phone without its network takes nothing: it is away after this time
                self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_USER_TIMEOUT, 2500)
            Phone.hears(self.guest, 1)
        try:
            while self.here():
                now, tvs = fleet.news(seen, 1)
                told = {"tvs": tvs, "far": self.remote(), "computer": computer()}
                if not self.remote() and Phone.changed > seen:
                    told["share"] = Phone.state()
                self.wfile.write(b"data: %s\n\n" % json.dumps(told).encode())
                seen = now
            if self.remote():
                self.wfile.write(b"data: %s\n\n" % json.dumps({"gone": Phone.ended if self.guest in Phone.guests else "removed"}).encode())
        except OSError:
            pass  # the page was closed
        finally:
            if self.remote():
                Phone.hears(self.guest, -1)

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
            return self.guest not in Phone.guests or not Phone.key if self.remote() else self.server is not Here.server
        cameras: list[Camera] = []
        sent = [0] * len(wanted)
        try:
            for one in wanted:
                cameras.append(Camera.use(*one))  # one that cannot start ends those before it too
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
        length = self.headers.get("Content-Length") or "0"
        if not re.fullmatch("[0-9]{1,12}", length):  # -1 would read until the memory is full
            self.close_connection = True
            return self.answer(400)
        size = int(length)
        if what == "enter" and self.remote():
            return self.enter(size)
        if what == "typed" and self.remote() and not size and re.fullmatch("[0-6]", "/".join(rest)) and self.from_the_door():
            return self.answer(204 if Phone.types(int(rest[0])) else 429)
        if what == "phone" and rest in (["on"], ["off"]) and not self.remote() and self.ours() and not size:
            why = Phone.on() if rest == ["on"] else Phone.off()
            return self.answer(200, "application/json", json.dumps({**Phone.state(), "why": why}).encode())
        if what == "phone" and rest[:1] == ["remove"] and len(rest) == 2 and not self.remote() and self.ours() and not size:
            Phone.remove(rest[1])
            return self.answer(200, "application/json", json.dumps(Phone.state()).encode())
        if what == "phone" and rest == ["digits"] and not self.remote() and self.ours() and not size:
            with Phone.lock:
                Phone.new_digits()
            Phone.tell()
            return self.answer(204)
        if what == "phone" and rest[:1] == ["name"] and len(rest) == 2 and not self.remote() and self.ours() and size <= 200:
            Phone.call(rest[1], self.rfile.read(size).decode(errors="replace"))
            return self.answer(204)
        if what == "open" and self.remote() and self.ours() and not size and (rest == ["none"] or len(rest) == 1 and rest[0] in fleet.tvs):
            Phone.looks(self.guest, "" if rest == ["none"] else rest[0])
            return self.answer(204)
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
    Phone.guests = fleet.kept("devices", True).get("guests", {})
    Here.cookie = was.get("cookie") or secrets.token_urlsafe(16)
    if was.get("port"):
        Here.on(was["port"])
    if was.get("share"):
        for name, value in was["share"].items():
            setattr(Phone, name, value)
        threading.Thread(target=Phone.watch, args=(Phone.key,), daemon=True).start()


def remember() -> None:
    share = {name: getattr(Phone, name) for name in ("key", "code", "wrong", "used")} if Phone.key else None
    fleet.keep("view", {"cookie": Here.cookie, "port": Here.server and Here.port, "share": share})
    fleet.keep("devices", {"guests": Phone.guests})


def used() -> bool:
    return bool(Handler.clients or Phone.key)
