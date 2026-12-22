"""Chrome's DevTools of an app on a running TV: open it for them, forward them to this computer, run JavaScript in it.

They are reached through the TV's developer port (sdbd), which speaks the protocol of adb."""
import base64, json, os, queue, re, socket, struct, threading, time, urllib.parse

from images import Problem

MAX = 4096  # the data that one packet may carry


def packet(command, one, two, data=b""):
    number = int.from_bytes(command, "little")
    return struct.pack("<6I", number, one, two, len(data), sum(data) & 0xFFFFFFFF, number ^ 0xFFFFFFFF) + data


def exactly(read, size):
    data = b""
    while len(data) < size:
        more = read(size - len(data))
        if not more:
            raise OSError("the TV closed the connection")
        data += more
    return data


class Stream:
    """One service of the TV: a command's output, or a port."""

    def __init__(self, tv, number):
        self.tv, self.number, self.remote = tv, number, 0
        self.came, self.taken, self.rest = queue.Queue(), threading.Semaphore(0), b""

    def send(self, data):
        for at in range(0, len(data), MAX):
            self.tv.send(b"WRTE", self.number, self.remote, data[at:at + MAX])
            if not self.taken.acquire(timeout=30) or self.remote is None:
                raise OSError("the TV does not take the data")

    def read(self, size=65536, seconds=30):
        """Some bytes, or b"" at the end."""
        if not self.rest:
            try:
                self.rest = self.came.get(timeout=seconds)
            except queue.Empty:
                raise TimeoutError("the TV did not answer in %d seconds" % seconds)
            if self.rest is None:
                self.came.put(None)
                self.rest = b""
        data, self.rest = self.rest[:size], self.rest[size:]
        return data

    def close(self):
        if self.remote:
            try:
                self.tv.send(b"CLSE", self.number, self.remote)
            except OSError:
                pass  # the TV has gone, and the stream with it
            self.remote = None


class Developer:
    """A connection to the developer port of a TV. It carries any number of streams."""

    def __init__(self, port):
        for pause in (0.2, 0.5, 1, 2, None):  # the TV refuses a connection while it closes the one before
            self.socket = socket.create_connection(("127.0.0.1", port), 10)
            try:
                self.lock, self.streams, self.next = threading.Lock(), {}, 1
                self.send(b"CNXN", 0x01000000, MAX, b"host::\0")
                if self.take()[0] != b"CNXN":
                    raise OSError("the TV's developer port gave a strange answer")
                break
            except OSError:
                self.socket.close()
                if pause is None:
                    raise
                time.sleep(pause)
        self.socket.settimeout(None)
        self.listener = threading.Thread(target=self.listen, daemon=True)
        self.listener.start()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        try:
            self.socket.shutdown(socket.SHUT_RDWR)  # close() alone does nothing while listen() waits for data
        except OSError:
            pass  # the TV was first
        self.socket.close()

    def send(self, command, one, two, data=b""):
        with self.lock:
            self.socket.sendall(packet(command, one, two, data))

    def take(self):
        head = exactly(self.socket.recv, 24)
        command, one, two, size = head[:4], *struct.unpack("<3I", head[4:16])
        return command, one, two, exactly(self.socket.recv, size)

    def listen(self):
        try:
            while True:
                command, theirs, ours, data = self.take()
                stream = self.streams.get(ours)
                if not stream:
                    continue
                if command == b"OKAY":
                    stream.remote = theirs
                    stream.taken.release()
                elif command == b"WRTE":
                    stream.came.put(data)
                    self.send(b"OKAY", ours, theirs)
                elif command == b"CLSE":
                    self.end(stream)
        except OSError:
            for stream in list(self.streams.values()):
                self.end(stream)

    def end(self, stream):
        stream.remote = None
        stream.came.put(None)
        stream.taken.release()
        self.streams.pop(stream.number, None)

    def open(self, service):
        with self.lock:
            stream = self.streams[self.next] = Stream(self, self.next)
            self.next += 1
        self.send(b"OPEN", stream.number, 0, service.encode() + b"\0")
        if not stream.taken.acquire(timeout=10) or not stream.remote:
            raise OSError("the TV refused %s" % service)
        return stream


def launch(port, version, app):
    """What the TV says to the command that opens an app for a debugger."""
    said = b""
    with Developer(port) as tv:
        stream = tv.open("shell:0 debug %s%s" % (app, " 0" if version == "3.0" else ""))
        while not re.search(rb"port[^\n]*?\d+[^\n]*\n|invalid[^\n]*\n", said, re.I):
            more = stream.read()
            if not more:
                break
            said += more
    return said


def start(port, version, app):
    """Opens an app with its DevTools on. Returns their port inside the TV. The app must be closed: an open one gives no answer."""
    end = time.monotonic() + 15
    while True:
        said = launch(port, version, app)
        # Tizen 8 says this in the seconds after its start, and nothing opened: ask again
        if b"launch failed" not in said or time.monotonic() > end:
            break
        time.sleep(1)
    found = re.search(rb"port[^\n]*?(\d+)", said, re.I)
    if not found:
        raise Problem("Tizen %s did not open %s with DevTools: %s" % (version, app, said.decode(errors="replace").strip() or "no answer"))
    return int(found.group(1))


def get(tv, inside, path):
    stream = tv.open("tcp:%d" % inside)
    stream.send(b"GET %s HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nConnection: close\r\n\r\n" % (path.encode(), inside))
    said = b""
    while True:
        head, _, body = said.partition(b"\r\n\r\n")
        size = re.search(rb"content-length: *(\d+)", head, re.I)
        if size and len(body) >= int(size.group(1)):
            stream.close()
            return body
        more = stream.read()
        if not more:
            return body
        said += more


def page(tv, inside, seconds=20):
    """The address of the app's page. It comes some time after the app was opened."""
    end = time.monotonic() + seconds
    while True:
        try:
            pages = [p for p in json.loads(get(tv, inside, "/json")) if p.get("type", "page") == "page" and p.get("webSocketDebuggerUrl")]
            if pages:
                return urllib.parse.urlsplit(pages[0]["webSocketDebuggerUrl"]).path
        except (OSError, ValueError):
            pass
        if time.monotonic() > end:
            raise Problem("the app's DevTools do not answer. Is the app still open?")
        time.sleep(0.3)


class Page:
    """The page's DevTools protocol, over a web socket."""

    def __init__(self, tv, inside):
        self.stream, self.count = None, 0
        path = page(tv, inside)
        self.stream = tv.open("tcp:%d" % inside)
        self.stream.send(b"GET %s HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: %s\r\n\r\n"
                         % (path.encode(), inside, base64.b64encode(os.urandom(16))))
        head = b""
        while not head.endswith(b"\r\n\r\n"):
            head += exactly(self.stream.read, 1)
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise Problem("the app's DevTools refused: " + head.split(b"\r\n")[0].decode(errors="replace"))

    def write(self, kind, data):
        size = bytes([0x80 | len(data)]) if len(data) < 126 else b"\xfe" + struct.pack(">H", len(data)) if len(data) < 65536 else b"\xff" + struct.pack(">Q", len(data))
        mask = os.urandom(4)
        self.stream.send(bytes([0x80 | kind]) + size + mask + bytes(b ^ mask[n % 4] for n, b in enumerate(data)))

    def message(self):
        whole = b""
        while True:
            first, size = exactly(self.stream.read, 2)
            if size in (126, 127):
                size = int.from_bytes(exactly(self.stream.read, 2 if size == 126 else 8), "big")
            data = exactly(self.stream.read, size)
            if first & 15 == 8:
                raise OSError("the app closed its DevTools")
            if first & 15 == 9:
                self.write(10, data)
            elif first & 15 < 3:
                whole += data
                if first & 0x80:
                    return json.loads(whole)

    def ask(self, method, **params):
        self.count += 1
        self.write(1, json.dumps({"id": self.count, "method": method, "params": params}).encode())
        while True:
            answer = self.message()
            if answer.get("id") == self.count:
                if "error" in answer:
                    raise Problem("DevTools: " + answer["error"].get("message", "refused"))
                return answer["result"]

    def evaluate(self, expression):
        """The value of an expression, as JSON can carry it. A promise is waited for, also where DevTools cannot (before Chromium 63)."""
        name = "__tvs%d" % int(time.time() * 1000)
        code = ("(function(){var d=window[%s]={};function done(k){return function(v){d[k]=k=='bad'?String(v&&v.message||v):v===undefined?null:v;d.end=1}}"
                "try{var v=(0,eval)(%s);v&&typeof v.then=='function'?v.then(done('ok'),done('bad')):done('ok')(v)}catch(e){done('bad')(e)}})()") % (json.dumps(name), json.dumps(expression))
        self.ask("Runtime.evaluate", expression=code)
        end = time.monotonic() + 30
        while time.monotonic() < end:
            said = self.ask("Runtime.evaluate", expression="(function(d){if(!d)return 'null';if(d.end)delete window[%s];return d.end?JSON.stringify(d):''})(window[%s])" % (json.dumps(name), json.dumps(name)), returnByValue=True)["result"].get("value")
            if said == "null":
                raise Problem("the app went to another page")
            if said:
                answer = json.loads(said)
                if "bad" in answer:
                    raise Problem(answer["bad"])
                return answer.get("ok")
            time.sleep(0.05)
        raise Problem("the expression gave no answer in 30 seconds")


def forward(tv, inside, port=0):
    """Serves the DevTools on a port of this computer only. Returns the server's socket."""
    server = socket.create_server(("127.0.0.1", port))

    def carry(client):
        stream = None
        try:
            stream = tv.open("tcp:%d" % inside)

            def back():
                try:
                    while True:
                        data = stream.read(seconds=1 << 20)
                        if not data:
                            break
                        client.sendall(data)
                except OSError:
                    pass
                client.close()
            threading.Thread(target=back, daemon=True).start()
            while True:
                data = client.recv(65536)
                if not data:
                    break
                stream.send(data)
        except OSError:
            pass
        finally:
            if stream and stream.remote:
                stream.close()
            client.close()

    def accept():
        while True:
            threading.Thread(target=carry, args=(server.accept()[0],), daemon=True).start()
    threading.Thread(target=accept, daemon=True).start()
    return server
