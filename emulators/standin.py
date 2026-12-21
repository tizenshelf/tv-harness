"""What an emulator lacks of a real TV: the TV's REST port and its remote-control socket (8001), for one running TV.

On Tizen 3.0 to 5.0 the image has Samsung's own server for them: the address is only forwarded to it. On later versions
the answers come from the TV itself: Developer Mode and its address as the TV had them when it last started (Samsung's
server reads them at its start, so a changed dialog shows only after a restart), which apps run and which one is in front. Keys
that come over the socket are pressed in the TV (tv.press). Port 8002 is not served: only Samsung has a certificate for
it, and an installer then uses 8001, as with a TV from before 2018. Every event is a line of JSON on stdout."""
import base64, hashlib, http.server, json, queue, re, secrets, sys, threading, time, urllib.parse

import tv
from images import Problem

PORT = 8001
# The keys of Samsung's remote protocol, by the name the TV gives them (tv.press).
KEYS = dict({"KEY_%d" % n: str(n) for n in range(10)}, KEY_ENTER="OK", KEY_UP="Up", KEY_DOWN="Down", KEY_LEFT="Left", KEY_RIGHT="Right",
            KEY_RETURN="Back", KEY_HOME="Home", KEY_EXIT="XF86Exit", KEY_PLAY="Play", KEY_VOLUP="VolumeUp", KEY_VOLDOWN="VolumeDown",
            KEY_CHUP="ChannelUp", KEY_CHDOWN="ChannelDown")
ALLOW_S = 30  # a real TV asks the person for about this long
WS_MAGIC = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def say(what, **more):
    print(json.dumps(dict(t=round(time.time(), 3), what=what, **more)), flush=True)


class Standin:
    def __init__(self, version, address, allow):
        self.version, self.address, self.allow = version, address, allow
        self.tokens, self.answers, self.keys = set(), queue.Queue(), queue.Queue()
        self.boot, self.state = None, None
        threading.Thread(target=self.press_keys, daemon=True).start()

    def up(self):
        return self.version in tv.running()

    def started_with(self):
        """Developer Mode as the TV had it at its last start: read again only when the TV has started again."""
        boot = tv.shell(self.version, "cat /proc/sys/kernel/random/boot_id")[0].strip()
        if boot != self.boot:
            self.boot, self.state = boot, tv.developer_mode(self.version)
        return self.state

    def device(self):
        state = self.started_with()
        name = "[TV] Tizen %s emulator" % self.version
        return {"device": {"name": name, "modelName": "EMULATOR-TIZEN-" + self.version, "developerMode": state["mode"], "developerIP": state["address"],
                           "ip": self.address, "type": "Samsung SmartTV", "OS": "Tizen", "PowerState": "on",
                           "TokenAuthSupport": "true" if float(self.version) >= 4 else "false"},
                "name": name, "type": "Samsung SmartTV", "uri": "http://%s:%d/api/v2/" % (self.address, PORT)}

    def app(self, ident):
        """The TV's answer about one app, or None when it is not installed."""
        text, code = tv.shell(self.version, "app_launcher -l 2>/dev/null | grep -qF \"'%s'\" || exit 3; app_launcher -r %s >/dev/null 2>&1 && echo running; "
                                         "aul_test get_status %s 2>&1 | grep -oE 'STATUS_[A-Z]+'; pkginfo --app %s 2>/dev/null | grep -i 'version'; exit 0"
                           % (ident, ident, ident, ident))
        if code == 3:
            return None
        version = re.search(r"(\d+(?:\.\d+)+)", next((line for line in text.splitlines() if "ersion" in line), ""))
        return {"id": ident, "name": ident, "running": "running" in text, "version": version.group(1) if version else "",
                "visible": bool(re.search(r"STATUS_(FOCUS|FG)\b", text))}

    def ask(self, name):
        """Whether the person allows the name: the answer comes from stdin ("yes" or "no") when allow is "ask"."""
        if self.allow != "ask":
            return self.allow == "yes"
        say("asks", name=name, answer="type yes or no")
        try:
            return self.answers.get(timeout=ALLOW_S)
        except queue.Empty:
            return None

    def press_keys(self):
        while True:
            name = self.keys.get()
            try:
                tv.press(self.version, [name])
                say("pressed", key=name)
            except (Problem, OSError, TimeoutError) as error:
                say("not pressed", key=name, why=str(error)[:200])


def handler(standin):
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            pass

        def answer(self, code, body):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def gone(self):
            """A TV that is off does not answer: the connection is dropped."""
            if standin.up():
                return False
            self.close_connection = True
            self.connection.close()
            return True

        def app_id(self):
            found = re.fullmatch(r"/api/v2/applications/([A-Za-z0-9_.-]{1,80})", urllib.parse.urlsplit(self.path).path)
            return found and found.group(1)

        def do_GET(self):
            if self.gone():
                return
            path = urllib.parse.urlsplit(self.path).path
            if path == "/api/v2/channels/samsung.remote.control" and self.headers.get("Upgrade", "").lower() == "websocket":
                return self.remote()
            if path == "/api/v2/":
                say("rest", path=path)
                return self.answer(200, standin.device())
            ident = self.app_id()
            app = ident and standin.app(ident)
            say("rest", path=path, found=bool(app))
            self.answer(200, app) if app else self.answer(404, {"code": 404, "message": "Not found error.", "status": 404})

        def do_POST(self):
            self.run_app("app_launcher -s %s", "open")

        def do_DELETE(self):
            self.run_app("app_launcher -t %s", "close")

        def run_app(self, command, what):
            if self.gone():
                return
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            ident = self.app_id()
            if not ident or not standin.app(ident):
                return self.answer(404, {"code": 404, "message": "Not found error.", "status": 404})
            text, _ = tv.shell(standin.version, command % ident + " 2>&1")
            say(what, app=ident, said=text.strip()[-120:])
            self.answer(200, True)

        def remote(self):
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            try:
                name = base64.b64decode(query.get("name", [""])[0]).decode()[:80]
            except ValueError:
                name = ""
            token = query.get("token", [""])[0]
            accept = base64.b64encode(hashlib.sha1((self.headers["Sec-WebSocket-Key"] + WS_MAGIC).encode()).digest()).decode()
            self.wfile.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: %s\r\n\r\n" % accept).encode())
            self.close_connection = True
            say("remote", name=name, token=bool(token))
            if token not in standin.tokens:
                allowed = standin.ask(name)
                if not allowed:
                    say("remote refused", name=name, why="timeout" if allowed is None else "denied")
                    self.send_text({"event": "ms.channel.timeOut" if allowed is None else "ms.channel.unauthorized"})
                    return
                token = str(secrets.randbelow(90000000) + 10000000)
                standin.tokens.add(token)
            data = {"id": secrets.token_hex(8), "clients": []}
            if float(standin.version) >= 4:  # TVs from 2018 give a token
                data["token"] = token
            self.send_text({"event": "ms.channel.connect", "data": data})
            while True:
                message = self.read_text()
                if message is None:
                    say("remote closed", name=name)
                    return
                try:
                    params = json.loads(message).get("params", {})
                except (ValueError, AttributeError):
                    continue
                key = KEYS.get(params.get("DataOfCmd")) if params.get("Cmd") == "Click" else None
                say("key", sent=str(params.get("DataOfCmd"))[:40], pressed=key)
                if key:
                    standin.keys.put(key)

        def send_text(self, body):
            data = json.dumps(body).encode()
            size = bytes([len(data)]) if len(data) < 126 else b"\x7e" + len(data).to_bytes(2, "big")
            self.wfile.write(b"\x81" + size + data)
            self.wfile.flush()

        def read_text(self):
            """The next text message from the client, or None when it closed."""
            try:
                first, size = self.rfile.read(2)
                if size & 127 in (126, 127):
                    size = int.from_bytes(self.rfile.read(2 if size & 127 == 126 else 8), "big")
                else:
                    size &= 127
                mask = self.rfile.read(4)
                data = bytes(b ^ mask[n % 4] for n, b in enumerate(self.rfile.read(size)))
            except (OSError, ValueError):
                return None
            if first & 15 == 8:
                return None
            return data.decode(errors="replace") if first & 15 == 1 else ""

    return Handler


def forward(version, address):
    """Samsung's server in the TV answers on `address`, port 8001. Returns the QEMU monitor's answer."""
    link = tv.folder(version) + "/monitor.sock"
    tv.monitor(link, "hostfwd_remove tcp:%s:%d" % (address, PORT))
    return tv.monitor(link, "hostfwd_add tcp:%s:%d-10.0.2.15:%d" % (address, PORT, PORT))


def serve(version, address, allow):
    if tv.shell(version, "[ -x /usr/bin/msf-server ]")[1] == 0:
        said = forward(version, address)
        if "could not" in said.lower():
            raise Problem("the TV's port 8001 could not be forwarded to %s: %s" % (address, said.strip()[-120:]))
        say("ready", tv=version, address="%s:%d" % (address, PORT), server="Samsung's own")
        for _ in sys.stdin:
            pass
        threading.Event().wait()  # stdin ended: forwarded until Ctrl-C
        return
    standin = Standin(version, address, allow)
    server = http.server.ThreadingHTTPServer((address, PORT), handler(standin))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    say("ready", tv=version, address="%s:%d" % (address, PORT))
    for line in sys.stdin:
        if line.strip() in ("yes", "no"):
            standin.answers.put(line.strip() == "yes")
    threading.Event().wait()  # stdin ended: serve until Ctrl-C
