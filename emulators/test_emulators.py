#!/usr/bin/env python3
"""Tests that need no TV: python3 emulators/test_emulators.py"""
import argparse, atexit, base64, concurrent.futures, contextlib, contextvars, ctypes, glob, hashlib, http.client, importlib.machinery, importlib.util, http.server, io, itertools, json, os, re, shutil, signal, socket, socketserver, struct, subprocess, sys, tempfile, threading, time, unittest, urllib.request, zipfile
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
os.environ["TVS_HOME"] = tempfile.mkdtemp(prefix="tvs-test-")  # the TVs of the person who runs this are not looked at
atexit.register(shutil.rmtree, os.environ["TVS_HOME"], True)
import check, client, computer, devtools, fleet, images, keys, qr, rootsh, service, sign, standin, tv, view

HERE = images.HERE
CONFIG = '<widget xmlns:tizen="http://tizen.org/ns/widgets"><tizen:application id="AbCdEfGhIj.App" package="AbCdEfGhIj"/></widget>'


def archive(files, method=zipfile.ZIP_DEFLATED):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", method) as out:
        for name, text in files.items():
            out.writestr(name, text)
    return data.getvalue()


class Server:
    """A server like Samsung's. With cut, it breaks off the first answer in the middle."""

    def __init__(self, files, cut=False):
        owner = self
        self.cut, self.asked = cut, []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path not in files:
                    return self.send_error(404)
                data, part = files[self.path], self.headers.get("Range")
                owner.asked.append(part)
                first, last = 0, len(data) - 1
                if part:
                    first, last = (int(n) for n in re.fullmatch(r"bytes=(\d+)-(\d+)", part).groups())
                self.send_response(206 if part else 200)
                self.send_header("Content-Length", str(last - first + 1))
                if part:
                    self.send_header("Content-Range", "bytes %d-%d/%d" % (first, last, len(data)))
                self.end_headers()
                body = data[first:last + 1]
                if owner.cut and len(body) > 1000:
                    owner.cut, body = False, body[:len(body) // 2]
                self.wfile.write(body)

            def log_message(self, *_):
                pass
        self.http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d" % self.http.server_address[1]

    def __enter__(self):
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_):
        self.http.shutdown()
        self.http.server_close()


class Downloads(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.package = archive({"data/emulimg-5.5.x86": os.urandom(200000), "data/kernel/bzImage.x86": b"kernel"})
        self.name = "tv-samsung-public-emulator-image-x86"
        self.listed = ("Package : %s\nPath : /binary/i.zip\nSize : %d\nSHA256 : %s\n\nPackage : other\nPath : /binary/o.zip\nSize : 1\nSHA256 : 0\n"
                       % (self.name, len(self.package), hashlib.sha256(self.package).hexdigest()))

    def fetch(self, url):
        with mock.patch.dict(images.SOURCES, {"5.5": url}), mock.patch.object(images.time, "sleep"):
            images.fetch("5.5", images.IMAGE, self.folder, lambda *_, **__: None)

    def check(self):
        self.assertEqual(os.path.getsize(self.folder + "/data/emulimg-5.5.x86"), 200000)
        self.assertEqual([f for f in os.listdir(self.folder) if f.endswith((".zip", ".part"))], [])

    def test_a_package_inside_a_big_archive_is_fetched_alone_and_goes_on_after_a_break(self):
        big = archive({images.LIST: self.listed, "filler": os.urandom(3000000), "binary/i.zip": self.package}, zipfile.ZIP_STORED)
        with Server({"/big": big}, cut=True) as server:
            server.cut = False
            with mock.patch.object(images, "download", side_effect=images.download) as download:
                real = images.download.side_effect

                def broken(*arguments):
                    server.cut = True
                    real(*arguments)
                download.side_effect = broken
                self.fetch(server.url + "/big")
            sizes = [int(b) - int(a) + 1 for a, b in (re.findall(r"\d+", part) for part in server.asked)]
        self.assertLess(sum(sizes), 1000000, "the filler stays at the server")
        self.check()

    def test_a_package_of_the_server_is_fetched(self):
        with Server({"/snap/" + images.LIST: self.listed.encode(), "/binary/i.zip": self.package}) as server, mock.patch.object(images, "SERVER", server.url):
            self.fetch(server.url + "/snap")
        self.check()

    def test_what_was_downloaded_is_not_asked_for_again_after_a_fault(self):
        kernel = archive({"data/skin": "x"})
        listed = self.listed + "\nPackage : tv-samsung-emulator-resources\nPath : /binary/r.zip\nSize : %d\nSHA256 : %s\n" % (len(kernel), hashlib.sha256(kernel).hexdigest())
        files = {"/snap/" + images.LIST: listed.encode(), "/binary/i.zip": self.package}
        with Server(files) as server, mock.patch.object(images, "SERVER", server.url):
            with self.assertRaisesRegex(images.Problem, "the download stopped"):
                self.fetch(server.url + "/snap")  # the second package is not there
            files["/binary/r.zip"] = kernel
            with mock.patch.object(images, "unpack", side_effect=OSError(28, "No space left on device")), self.assertRaises(OSError):
                self.fetch(server.url + "/snap")
            asked = len(server.asked)
            self.fetch(server.url + "/snap")
            self.assertEqual(server.asked[asked:], [None], "only the list")
        self.check()

    def test_a_full_disk_is_said_at_once_and_not_tried_again(self):
        full = lambda count: count and (_ for _ in ()).throw(OSError(28, "No space left on device"))
        with Server({"/i.zip": self.package}) as server, mock.patch.object(images.time, "sleep", side_effect=AssertionError("it waited")), self.assertRaisesRegex(OSError, "No space"):
            images.download(server.url + "/i.zip", 0, len(self.package), "", self.folder + "/i.zip", full)

    def test_a_damaged_package_is_refused_and_removed(self):
        wrong = self.package[:-1] + bytes([self.package[-1] ^ 1])
        with Server({"/snap/" + images.LIST: self.listed.encode(), "/binary/i.zip": wrong}) as server, mock.patch.object(images, "SERVER", server.url):
            with self.assertRaisesRegex(images.Problem, "damaged"):
                self.fetch(server.url + "/snap")
        self.assertEqual(os.listdir(self.folder), [])


class Signing(unittest.TestCase):
    def test_every_file_is_signed_and_the_signatures_hold(self):
        with tempfile.TemporaryDirectory() as folder:
            app, signed, keys = folder + "/a.wgt", folder + "/b.wgt", folder + "/keys"
            with open(app, "wb") as file:
                file.write(archive({"config.xml": CONFIG, "dir/ü 100%.js": "x", "signature1.xml": "old", "author-signature.xml": "old"}))
            sign.sign(app, signed, keys)
            with zipfile.ZipFile(signed) as out:
                files = {name: out.read(name) for name in out.namelist()}
                self.assertEqual({item.compress_type for item in out.infolist()}, {zipfile.ZIP_STORED})
            self.assertEqual(sorted(files), ["author-signature.xml", "config.xml", "dir/ü 100%.js", "signature1.xml"])
            for role, name, signs in (("author", "author-signature.xml", ["config.xml", "dir/ü 100%.js"]),
                                      ("distributor", "signature1.xml", ["author-signature.xml", "config.xml", "dir/ü 100%.js"])):
                text = files[name].decode()
                found = dict(re.findall(r'<Reference URI="([^"#]+)">.*?<DigestValue>([^<]+)', text))
                self.assertEqual(found, {sign.urllib.parse.quote(n, safe=""): sign.digest(files[n]) for n in signs})
                info = re.search(r"<SignedInfo>.*</SignedInfo>", text).group(0).replace("<SignedInfo>", '<SignedInfo xmlns="%s">' % sign.DSIG)
                with open(folder + "/value", "wb") as file:
                    file.write(base64.b64decode(re.search(r"<SignatureValue>([^<]+)", text).group(1)))
                public = sign.openssl("x509", "-in", "%s/%s.pem" % (keys, role), "-noout", "-pubkey")
                with open(folder + "/public", "wb") as file:
                    file.write(public)
                self.assertIn(b"OK", sign.openssl("dgst", "-sha512", "-verify", folder + "/public", "-signature", folder + "/value", data=info.encode()))

    def test_two_versions_that_are_prepared_at_once_get_the_same_certificates(self):
        with tempfile.TemporaryDirectory() as folder, concurrent.futures.ThreadPoolExecutor(8) as pool, mock.patch.object(sign, "openssl", side_effect=sign.openssl) as made:
            self.assertEqual(len(set(map(tuple, pool.map(sign.roots, [folder] * 8)))), 1)
            self.assertEqual(made.call_count, 6)

    def test_the_properties_have_the_digests_that_a_tv_expects(self):
        # the two values that Samsung's own tools write: the same for every app
        known = {"author": "aXbSAVgmAz0GsBUeZ1UmNDRrxkWhDUVGb45dZcNRq429wX3X+x6kaXT3NdNDTSNVTU+ypkysPMGvQY10fG1EWQ==",
                 "distributor": "/r5npk2VVA46QFJnejgONBEh4BWtjrtu9x/IFeLksjWyGmB/cMWKSJWQl7aU3YRQRZ3AesG8gF7qGyvKX9Snig=="}
        with tempfile.TemporaryDirectory() as folder:
            sign.roots(folder)
            for role, value in known.items():
                self.assertIn(value, sign.signature(role, {}, folder).decode())


def lossy(mark):
    """A socket that loses the rest of the first answer from the mark on."""
    class Lossy(socket.socket):
        lost = False

        def recv(self, size):
            data = super().recv(size)
            if not self.lost and mark in data:
                self.lost, data = True, data[:data.index(mark) + 1]
            return data
    return Lossy


class Agent(unittest.TestCase):
    """guest-agent.sh itself, on a socket in place of the TV's serial port."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = folder.name + "/s"
        listener = socket.socket(socket.AF_UNIX)
        listener.bind(self.path)
        listener.listen()
        self.addCleanup(listener.close)
        self.damage = 0

        self.links: list[socket.socket] = []  # as in a TV: one agent for all, and what it says goes to who is there now
        links = self.links
        self.boot()

        def serve():
            while True:
                try:
                    links.append(listener.accept()[0])
                except OSError:
                    return
                while data := links[-1].recv(65536):
                    if self.damage:
                        self.damage, data = 0, data.replace(b"Q ", b"Q x", 1)
                    self.agent.stdin.write(data)
                links[-1].close()
        threading.Thread(target=serve, daemon=True).start()

    def boot(self):
        """The agent of a TV that starts."""
        with open(HERE + "/guest-agent.sh") as file:
            script = file.read().replace("stty raw -echo", "").replace("/tmp/.tsroot", os.path.dirname(self.path) + "/command")
        self.agent = agent = subprocess.Popen(["bash", "-c", script], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True, bufsize=0)
        self.addCleanup(agent.communicate)
        self.addCleanup(os.killpg, agent.pid, 9)

        def answer():
            while data := agent.stdout.read(65536):
                try:
                    self.links[-1].sendall(data)
                except OSError:
                    pass  # it did not wait
        threading.Thread(target=answer, daemon=True).start()

    def test_a_command_gives_its_output_and_its_exit_code(self):
        self.assertEqual(rootsh.run(self.path, "echo 'an open \" quote'; echo ü; exit 3", 10), ("an open \" quote\nü\n", 3))

    def test_a_line_that_comes_damaged_is_sent_again(self):
        self.damage = 1
        self.assertEqual(rootsh.run(self.path, "echo here", 10), ("here\n", 0))

    def test_an_answer_that_loses_bytes_comes_again_and_the_command_runs_once(self):
        count = self.path + ".count"
        with mock.patch.object(rootsh.socket, "socket", lossy(b"\nE")):
            self.assertEqual(rootsh.run(self.path, "echo one >> %s; wc -l < %s" % (count, count), 20), ("1\n", 0))

    def test_a_command_that_a_power_cut_ends_does_not_run_in_the_next_start(self):
        ran, starts = self.path + ".ran", [1]

        def cut():
            while not tv.read(ran):
                time.sleep(0.01)
            os.killpg(self.agent.pid, 9)
            starts.append(2)
            self.boot()
            cuts.append(time.monotonic())
        cuts: list[float] = []
        threading.Thread(target=cut, daemon=True).start()
        with self.assertRaisesRegex(ConnectionResetError, "started again"):
            rootsh.run(self.path, "echo begun >> %s; sleep 3" % ran, 20, lambda: len(starts) == 1)
        self.assertLess(time.monotonic() - cuts[0], 2)
        self.assertEqual(rootsh.run(self.path, "cat " + ran, 10), ("begun\n", 0))

    def test_a_long_output_comes_whole(self):
        self.assertEqual(rootsh.run(self.path, "seq 100000", 20)[0], "".join("%d\n" % n for n in range(1, 100001)))

    def test_an_answer_that_takes_long_to_come_is_asked_for_once(self):
        asked = []

        class Slow(socket.socket):
            def recv(self, size):
                time.sleep(0.1)
                return super().recv(500)

            def sendall(self, data):
                asked.extend([data] if data.startswith(b"\nQ ") else [])  # the TV's end of the line is a socket of this kind too
                super().sendall(data)
        with mock.patch.object(rootsh.socket, "socket", Slow):
            self.assertEqual(rootsh.run(self.path, "seq 3000", 20)[0].count("\n"), 3000)
        self.assertEqual(len(asked), 1)

    def test_no_answer_in_time_is_an_error(self):
        with self.assertRaises(TimeoutError):
            rootsh.run(self.path, "sleep 30", 1)

    def test_an_output_that_would_block_the_port_for_minutes_is_not_sent(self):
        said, code = rootsh.run(self.path, "head -c 2000001 /dev/zero", 20)
        self.assertEqual(code, 1)
        self.assertRegex(said, "^the command printed 2000001 bytes, and a TV can send 2000000: print less")

    def test_a_program_that_never_ends_is_ended_with_its_command_and_spoils_no_later_answer(self):
        for endless in ("yes", "(while :; do echo here; sleep 0.01; done) & sleep 60"):
            with self.subTest(endless):
                self.assertRaises(TimeoutError, rootsh.run, self.path, "echo $$ > %s.pid; %s" % (self.path, endless), 1)
                self.assertEqual([rootsh.run(self.path, "echo %d; sleep 0.05; echo end" % n, 10) for n in range(10)], [("%d\nend\n" % n, 0) for n in range(10)])
                group = tv.read(self.path + ".pid").strip()
                self.assertEqual([p for p in filter(str.isdigit, os.listdir("/proc")) if tv.read("/proc/%s/stat" % p).rpartition(")")[2].split()[2:3] == [group]], [])

    def test_a_command_that_ends_in_time_leaves_no_process(self):
        mark = "%d" % (3600 + os.getpid())  # the seconds of its guard, which nothing else sleeps
        self.assertEqual([rootsh.run(self.path, "true", int(mark))[1] for _ in range(3)], [0, 0, 0])
        time.sleep(0.3)
        self.assertEqual([p for p in filter(str.isdigit, os.listdir("/proc")) if tv.read("/proc/%s/cmdline" % p) == "sleep\0%s\0" % mark], [])

    def test_a_program_that_is_left_behind_on_purpose_goes_on(self):
        rootsh.run(self.path, "(sleep 1; echo there > %s.late) & echo begun" % self.path, 10)
        self.assertEqual(rootsh.run(self.path, "sleep 1.5; cat %s.late" % self.path, 10), ("there\n", 0))


class Images(unittest.TestCase):
    def test_a_version_with_a_missing_file_is_said_and_not_started(self):
        with tempfile.TemporaryDirectory() as home, mock.patch.multiple(images, HOME=home, PROGRAM=home):
            for name in ("bin/emulator-x86_64", "emulator/complete", "images/9/data/emulimg-9.x86_64"):
                os.makedirs(os.path.dirname(os.path.join(home, name)))
                open(os.path.join(home, name), "w").close()
            with self.assertRaisesRegex(images.Problem, "the files of Tizen 9 are not complete"):
                images.prepare("9", lambda *_, **__: None)


    def test_a_version_whose_image_was_deleted_is_downloaded_into_its_folder(self):
        def fetch(version, pattern, folder, say):
            for name in ("data/emulimg-9.x86_64", "data/kernel/bzImage.x86_64", "changelog"):
                os.makedirs(os.path.dirname(os.path.join(folder, name)), exist_ok=True)
                open(os.path.join(folder, name), "w").close()
        with tempfile.TemporaryDirectory() as home, mock.patch.multiple(images, HOME=home, PROGRAM=home, fetch=fetch, accept_licence=lambda given: None):
            for name in ("emulator/complete", "images/9/saved-1-gpu/state", "images/9/data/left", "images/9/changelog"):
                os.makedirs(os.path.dirname(os.path.join(home, name)), exist_ok=True)
                open(os.path.join(home, name), "w").close()
            with self.assertRaisesRegex(images.Problem, "not complete"):  # there is no skin in this image
                images.prepare("9", lambda *_, **__: None)
            self.assertEqual(sorted(os.listdir(home + "/images")), ["9"])
            self.assertEqual((images.have("9"), sorted(os.listdir(home + "/images/9")), os.listdir(home + "/images/9/data/kernel")),
                             (True, ["changelog", "data", "saved-1-gpu"], ["bzImage.x86_64"]))

    def test_versions_that_are_prepared_together_do_not_count_the_same_free_disk(self):
        with tempfile.TemporaryDirectory() as home, mock.patch.multiple(images, HOME=home, free_disk=lambda: 6000 - images.size(home)):
            ends, together, told = threading.Event(), threading.Barrier(3), []

            def job(name):
                together.wait()
                try:
                    with images.space(4000, home + "/" + name):
                        told.append("room")
                        ends.wait(5)
                except images.Problem as error:
                    told.append(error.reason)
                    if len(told) == 3:
                        ends.set()
            jobs = [threading.Thread(target=job, args=(name,)) for name in "abc"]
            for one in jobs:
                one.start()
            for one in jobs:
                one.join()
            self.assertEqual((told.count("room"), told.count({"code": "no-disk", "free": 2000, "needs": 4000})), (1, 2))
            os.mkdir(home + "/a")
            with images.space(4000, home + "/a"):
                with open(home + "/a/x", "wb") as file:
                    file.write(bytes(3 << 20))
                    os.fsync(file.fileno())
                self.assertEqual(images.unpromised(), 2000, "what a job has written is not counted twice")
            self.assertEqual(images.unpromised(), 5997, "a job that has ended needs nothing")

    def linked(self, folder, name):
        """A home that has the images and the emulator of the home "plain" through links."""
        for one in ("images", "emulator"):
            os.makedirs("%s/plain/%s" % (folder, one), exist_ok=True)
        os.mkdir(folder + "/" + name)
        for one in ("images", "emulator"):
            os.symlink("%s/plain/%s" % (folder, one), "%s/%s/%s" % (folder, name, one))
        return folder + "/" + name

    def test_homes_that_share_their_images_do_not_count_the_same_free_disk(self):
        """A job of another home counts as long as its process lives."""
        holds = "import images\nwith images.space(4000, images.HOME + '/x'):\n    print('has it', flush=True)\n    input()"
        with tempfile.TemporaryDirectory() as folder:
            other = subprocess.Popen([sys.executable, "-c", "import images; images.free_disk = lambda: 6000\n" + holds], cwd=HERE, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     env=dict(os.environ, TVS_HOME=self.linked(folder, "one")))
            with other, mock.patch.multiple(images, HOME=self.linked(folder, "two"), free_disk=lambda: 6000):
                self.assertEqual(other.stdout.readline(), b"has it\n")
                with self.assertRaises(images.Problem) as refused, images.space(4000, folder + "/two/y"):
                    pass
                self.assertEqual(refused.exception.reason, {"code": "no-disk", "free": 2000, "needs": 4000})
                other.kill()
                other.wait()
                self.assertEqual(images.unpromised(), 6000, "it was killed, and says nothing any more")

    PREPARES = """import os, sys, time, images
def patch(command, env, tell):
    print("made", flush=True)
    time.sleep(0.3)
    os.makedirs(command[-1])
    open(command[-1] + "/disk.raw", "w").close()
    return "", 0
images.run, images.patched, images.PROGRAM, images.free_disk = patch, lambda version: images.HOME + "/images/9/disk-1.raw", images.HOME + "/emulator", lambda: 50000
print(images.prepare("9", lambda *_, **__: None, *sys.argv[1:])[0])"""

    def prepared(self, homes, *own_disk):
        """What the homes said when each prepared Tizen 9 at the same time, in a process of its own."""
        plain = os.path.dirname(homes[0]) + "/plain/"
        for name in ("emulator/bin/emulator-x86_64", "emulator/complete", "images/9/emulimg-9.x86_64", "images/9/bzImage.x86_64", "images/9/tv-samsung/emulator-resources/skins/tv-1920x1080/x"):
            os.makedirs(os.path.dirname(plain + name), exist_ok=True)
            open(plain + name, "w").close()
        jobs = [subprocess.Popen([sys.executable, "-c", self.PREPARES, *own_disk], cwd=HERE, env=dict(os.environ, TVS_HOME=home), stdout=subprocess.PIPE, text=True) for home in homes]
        return sorted("".join(job.communicate()[0] for job in jobs).split())

    def test_a_disk_is_prepared_once_however_many_homes_want_it(self):
        with tempfile.TemporaryDirectory() as folder:
            homes = [self.linked(folder, name) for name in "abcd"]
            self.assertEqual(self.prepared(homes), sorted(["made"] + [home + "/images/9/disk-1.raw" for home in homes]))

    def test_a_kept_tv_needs_no_other_disk(self):
        with tempfile.TemporaryDirectory() as folder:
            open(folder + "/kept.raw", "w").close()
            self.assertEqual(self.prepared([self.linked(folder, "a")], folder + "/kept.raw"), [folder + "/kept.raw"])

    def test_every_wait_of_a_start_ends_when_somebody_stops_it(self):
        calls = [0]

        def stopped(*_, **__):
            calls[0] += 1
            if calls[0] > 1:  # the first is the step itself
                raise images.Refused("stopped")
        with tempfile.TemporaryDirectory() as home, mock.patch.object(tv, "HOME", home), mock.patch.object(os, "cpu_count", lambda: 4), images.Lock("x", home):
            waits = {"another boot": lambda: next(iter([tv.boot_turn(stopped), tv.boot_turn(stopped)])), "a lock": lambda: images.Lock("x", home, waits=stopped).__enter__(),
                     "the disk": lambda: images.run(["bash", "-c", "echo $$ > %s/pid; sleep 60 & wait" % home], dict(os.environ), stopped),
                     "a server": lambda: images.download("http://127.0.0.1:1/x", 0, 9, "", home + "/x", stopped)}
            for name, wait in waits.items():
                calls[0], began = 0, time.monotonic()
                with self.subTest(name), self.assertRaisesRegex(images.Refused, "stopped"):
                    wait()
                self.assertLess(time.monotonic() - began, 2, name)
            self.assertTrue(tv.gone(int(tv.read(home + "/pid")), 1))


class Home(unittest.TestCase):
    def test_a_folder_that_the_emulator_cannot_read_gets_a_plain_name(self):
        for name in ("a b,c", "a[1]", "a&b", "it's", "$x", "(y)"):
            with self.subTest(name), tempfile.TemporaryDirectory(prefix=name) as home:
                link = images.plain(home)
                self.addCleanup(os.remove, link)
                self.assertRegex(link, r"^/tmp/[\w-]+$")
                self.assertEqual((os.path.realpath(link), images.plain(home), images.plain("/x/y")), (os.path.realpath(home), link, "/x/y"))

    def emulator(self, conf):
        """A program that looks like the emulator of the TV with this file."""
        emulator = subprocess.Popen(["emulator-x86_64", "-ISc", "import time; print(flush=True); time.sleep(60)", "--conf", conf],
                                    executable=sys.executable, stdout=subprocess.PIPE, env=dict(os.environ, DISPLAY=":177"))
        self.addCleanup(emulator.communicate)
        self.addCleanup(emulator.kill)
        emulator.stdout.readline()
        return emulator.pid

    def test_a_tv_whose_home_was_moved_is_still_its_tv(self):
        with tempfile.TemporaryDirectory() as home, mock.patch.object(tv, "TVS", home):
            os.mkdir(home + "/9")
            pid = self.emulator("/gone/9/vm.conf")
            self.assertEqual(tv.running(), {})
            with open(home + "/9/ready", "w") as file:
                file.write(str(pid))
            self.assertEqual({v: t["pid"] for v, t in tv.running().items()}, {"9": pid})

    def test_a_tv_is_found_by_every_name_of_its_home(self):
        with tempfile.TemporaryDirectory() as here:
            os.makedirs(here + "/home/9")
            os.makedirs(here + "/other/9")
            os.symlink(here + "/home", here + "/link")
            for home in ("home", "other"):
                open(here + "/%s/9/vm.conf" % home, "w").close()
            pid = self.emulator(here + "/home/9/vm.conf")
            for home, found in (("home", [pid]), ("link", [pid]), ("other", [])):
                with mock.patch.object(tv, "TVS", here + "/" + home):
                    self.assertEqual([t["pid"] for t in tv.running().values()], found, home)


class Apps(unittest.TestCase):
    def test_the_ids_of_an_app(self):
        with tempfile.NamedTemporaryFile(suffix=".wgt") as file:
            file.write(archive({"config.xml": CONFIG}))
            file.flush()
            self.assertEqual(tv.identity(file.name), ("AbCdEfGhIj", "AbCdEfGhIj.App"))

    def test_an_id_that_could_be_a_command_is_refused(self):
        for config in (CONFIG.replace("AbCdEfGhIj.App", "AbCdEfGhIj.App;reboot"), "<widget/>"):
            with tempfile.NamedTemporaryFile(suffix=".wgt") as file:
                file.write(archive({"config.xml": config}))
                file.flush()
                with self.assertRaises(images.Problem):
                    tv.identity(file.name)


    def test_a_bad_file_is_refused_in_words_and_without_its_path(self):
        good = archive({"config.xml": CONFIG, "index.html": "<p>hello</p>" * 50})
        at = good.index(b"index.html") + 12
        cases = {"is not a Tizen app": (b"hello", b"", good[:len(good) // 2]), "has no config.xml": (archive({"a": "b"}),),
                 "is damaged": (good[:at] + bytes(b ^ 0xFF for b in good[at:at + 9]) + good[at + 9:],)}
        with tempfile.TemporaryDirectory() as here:
            for words, files in cases.items():
                for data in files:
                    with open(here + "/a.wgt", "wb") as file:
                        file.write(data)
                    with self.subTest(words), self.assertRaisesRegex(images.Problem, "^a.wgt .*" + words[3:]):
                        tv.identity(here + "/a.wgt")
            with mock.patch.object(tv, "LARGEST_APP", 100), open(here + "/a.wgt", "wb") as file:
                file.write(good)
                file.flush()
                self.assertRaisesRegex(images.Problem, "too large", tv.identity, here + "/a.wgt")


    def test_a_tv_that_stops_in_an_install_is_named_and_the_others_have_the_app(self):
        def run(path, command, seconds, same):
            if "/9/" in path:
                raise ConnectionResetError()
            return "install completed\nlaunched", 0
        with tempfile.TemporaryDirectory() as here, mock.patch.multiple(tv, WORK=here, HOME=here, running=lambda: {"10": {}}), mock.patch.object(tv.rootsh, "run", run):
            with open(here + "/a.wgt", "wb") as file:
                file.write(archive({"config.xml": CONFIG}))
            _, results = tv.install(here + "/a.wgt", ["9", "10"])
        self.assertEqual(results["10"], None)
        self.assertIn("Tizen 9 stopped", results["9"])


class Opened(unittest.TestCase):
    def test_an_app_that_ran_already_is_there(self):
        answers = {"launched": True, "resumed": True, "launch failed[400]\nlaunch app failed": False}
        for said, there in answers.items():
            with self.subTest(said), mock.patch.object(tv.rootsh, "run", lambda path, command, seconds, same: ("" if "/run/" in command else "launch app A.App\napp_id[A.App] launch start\napp_id[A.App] " + said, 0)):
                self.assertEqual(tv.open_app("9", "Abcdefghij.App"), there)


class Settled(unittest.TestCase):
    """An app waits for the end of a TV's start: windows of the start would come over it."""

    def opened(self, states):
        ran, told = [], []

        def run(path, command, seconds, same):
            ran.append(command)
            return ("", next(states)) if "tvs.settled" in command else ("launched", 0)

        def opens():
            tv.asked.set(("an app that opens", told.append))
            return tv.open_app("9", "Abcdefghij.App")
        with mock.patch.object(tv.rootsh, "run", run), mock.patch.object(tv.time, "sleep"):
            return contextvars.copy_context().run(opens), ran, told

    def test_an_app_opens_when_the_start_is_over_and_the_person_hears_of_the_wait(self):
        opens, ran, told = self.opened(iter([1, 1, 0]))
        self.assertTrue(opens)
        self.assertEqual([command.split()[0] for command in ran], ["[", "[", "[", "wascmd"])
        self.assertEqual(told, ["Tizen 9, which finishes its start"] * 2)

    def settle(self, version, kept=False):
        """settle.sh itself, with stand-ins for the programs of a TV that it calls. Returns its folder, itself and the viewer."""
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        for folder in ("bin", "run", "etc", "dev/snd", "proc/net"):
            os.makedirs(root + "/" + folder)
        for name in ("proc/cmdline", "proc/net/route", "dev/urandom", "etc/resolv.conf", "run/was_ready", "windows", "done") + ("run/tvs.live-tv",) * kept:
            open(root + "/" + name, "w").close()
        with open(root + "/etc/os-release", "w") as file:
            file.write("NAME=Tizen\nVERSION_ID=%s.0\n" % version)
        home, live = [subprocess.Popen(["bash", "-c", "exec -a %s sleep 60" % name]) for name in ("csfs.dll", "tv-viewer")]
        for name, does in {"enlightenment_info": "cat %s/windows" % root, "systemctl": 'echo "$*" >> %s/done' % root, "mount": 'echo "mount $*" >> %s/done' % root,
                           "pidof": "[ $1 = webappservice ] && echo 7 || echo %d" % live.pid, "dbus-send": "[ ! -e %s/hangs ]" % root}.items():
            with open(root + "/bin/" + name, "w") as file:
                file.write("#!/bin/bash\n" + does + "\n")
            os.chmod(root + "/bin/" + name, 0o755)
        for name in ("vconftool", "dlogutil", "iptables", "chsmack"):
            os.symlink("/bin/true", root + "/bin/" + name)
        script = re.sub(r"/(run|etc|opt|dev/u?random|dev/snd|dev/dvb|proc/cmdline|proc/net/route)\b", lambda found: root + found.group(), tv.read(HERE + "/settle.sh")).replace("sleep 2", "sleep 0.1").replace("-ge 10", "-ge 1")
        settle = subprocess.Popen(["bash", "-c", script], env=dict(os.environ, PATH=root + "/bin:" + os.environ["PATH"]))
        for one in (settle, home, live):
            self.addCleanup(one.wait)
            self.addCleanup(one.kill)
        self.shows(root, home)
        return root, settle, live

    def shows(self, root, program):
        with open(root + "/windows", "a") as file:
            file.write("1 0x01 5 %d 1920 1080 0 0 0 R 32 -1 0 0 1 V 0 NO x\n" % program.pid)

    def test_live_tv_goes_when_its_viewer_has_come_and_with_a_network_the_start_is_over(self):
        """The viewer goes too where Home fills the screen: there Home opens it over an app."""
        ends_it, sleeps = "try-restart tvs_deamon aaa_tvs_deamon\n", "mount --bind %s/run/tvs.viewer /usr/apps/org.tizen.tv-viewer/bin/tv-viewer\n"
        for version, kept, done, ends in (("9.0", False, sleeps + ends_it, True), ("6.0", False, ends_it, False), ("4.0", False, ends_it, False), ("9.0", True, "", False)):
            with self.subTest(version=version, live_tv=kept):
                root, settle, live = self.settle(version, kept)
                time.sleep(0.8)
                self.assertEqual((tv.read(root + "/done"), os.path.exists(root + "/run/tvs.settled")), ("", False), "the viewer has not come")
                self.assertEqual(os.path.lexists(root + "/dev/dvb/adapter0/frontend0"), version != "4.0", "4.0 tunes for ever, the others wait for a tuner")
                self.shows(root, live)
                with self.assertRaises(subprocess.TimeoutExpired, msg="the TV has no network"):
                    settle.wait(1.5)
                with open(root + "/proc/net/route", "w") as file:
                    file.write("Iface Destination Gateway\neth0 00000000 0202000A 0003\n")
                self.assertEqual(settle.wait(10), 0)
                self.assertTrue(os.path.exists(root + "/run/tvs.settled"))
                self.assertEqual(tv.read(root + "/done"), done.replace("%s", root))
                self.assertTrue(live.wait(5) if ends else live.poll() is None)

    def test_a_window_manager_that_hangs_is_said_soon(self):
        """The two windows never come then, and settle.sh waited two minutes for them and said that the start was over."""
        root, settle, _ = self.settle("5.0")
        time.sleep(1.5)
        self.assertFalse(os.path.exists(root + "/run/tvs.no-window-manager"), "it answers: its windows can still come")
        open(root + "/hangs", "w").close()
        with contextlib.suppress(subprocess.TimeoutExpired):
            settle.wait(3)
        self.assertTrue(os.path.exists(root + "/run/tvs.no-window-manager"))
        with mock.patch.object(tv.rootsh, "run", lambda path, command, seconds, same: ("hangs\n", 0)), self.assertRaisesRegex(images.Problem, "the window manager of Tizen 5.0 hangs"):
            tv.settled("5.0")

    def test_a_start_that_never_ends_is_said(self):
        with mock.patch.object(tv, "SETTLE_S", -1), self.assertRaisesRegex(images.Problem, "the start of Tizen 9 is not over"):
            self.opened(itertools.repeat(1))


class Starts(unittest.TestCase):
    """The quick start from a save, with the emulator replaced."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.save, self.boots = os.path.join(self.folder.name, "saved-1"), []
        self.draws = "gpu"
        self.enterContext(mock.patch.object(images, "HOME", self.folder.name))
        self.enterContext(mock.patch.object(tv, "TVS", self.folder.name))
        os.mkdir(self.folder.name + "/9")
        self.stopped = False
        self.enterContext(mock.patch.object(tv, "running", dict))

    def test_a_save_is_made_once_for_tvs_that_start_together(self):
        made = []

        def keep(version, files, save, say, graphics):
            made.append(save)
            time.sleep(0.1)
            os.mkdir(save + "-gpu")
        with mock.patch.object(tv, "keep", keep), concurrent.futures.ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda _: tv.keep_once("9", ("disk",), self.save, lambda *_, **__: None, "auto"), range(4)))
        self.assertEqual(made, [self.save])

    def start(self, keep, boot):
        def noted(version, files, say, graphics, live_tv, save=None):
            say("starting")
            self.boots.append("save" if save else "cold")
            with open(self.folder.name + "/9/graphics", "w") as file:
                file.write(self.draws + ": why")
            return boot(save)

        def say(state, **step):
            if self.stopped:
                raise images.Refused("stopped")
        with mock.patch.multiple(tv, saved=lambda *_: self.save, keep=keep, boot=noted), \
                mock.patch.object(images, "prepare", lambda *_: ("disk", "kernel", "skin")):
            tv.start("9", say)

    def test_a_save_is_made_once_and_used_by_each_start(self):
        made = []

        def keep(version, files, save, say, graphics):
            made.append(self.draws)
            os.mkdir(save + "-" + self.draws)

        def boot(save):  # as run.sh, which ends without a save for who draws
            return os.path.exists(save + "-" + self.draws)
        for self.draws in ("gpu", "gpu", "software", "gpu", "software"):
            self.start(keep, boot)
        self.assertEqual((made, self.boots), (["gpu", "software"], ["save"] * 6), "the card and the processor have a save each")

    def test_a_save_that_does_not_load_is_removed_and_the_tv_boots(self):
        for error in (None, BlockingIOError(), images.Problem("no window manager")):
            with self.subTest(error=error):
                self.boots = []
                os.mkdir(self.save + "-gpu")
                os.makedirs(self.save + "-software", exist_ok=True)

                def boot(save):
                    if save and error:
                        raise error
                    return not save
                self.start(lambda *_: self.fail("the save was made again"), boot)
                self.assertEqual(self.boots, ["save", "cold"])
                self.assertEqual([os.path.exists(self.save + who) for who in ("-gpu", "-software")], [False, True])

    def test_a_save_that_was_late_once_is_kept_and_goes_when_it_is_late_again(self):
        os.mkdir(self.save + "-gpu")
        late = []

        def boot(save):
            if save and late.pop(0):
                raise TimeoutError("the save did not load")
            return True
        kept = []
        for late in ([True], [False], [True], [True]):
            self.start(lambda *_: self.fail("the save was made again"), boot)
            kept.append(os.path.exists(self.save + "-gpu"))
        self.assertEqual((kept, self.boots), ([True, True, True, False], ["save", "cold", "save", "save", "cold", "save", "cold"]))

    def test_a_computer_that_cannot_start_a_tv_now_keeps_the_save(self):
        def boot(save):
            raise images.Refused("ten TVs run already")
        os.mkdir(self.save + "-gpu")
        with self.assertRaisesRegex(images.Problem, "ten TVs"):
            self.start(lambda *_: self.fail("the save was made again"), boot)
        self.assertEqual((self.boots, os.path.exists(self.save + "-gpu")), (["save"], True))

    def test_a_tv_that_is_stopped_while_it_starts_stays_off_and_keeps_its_save(self):
        os.makedirs(self.save + "-gpu")

        def say(state, **step):
            if self.stopped:
                raise images.Refused("stopped")

        def launch(*_, **__):
            self.stopped = True
            return mock.Mock(poll=lambda: left)
        for left in (None, 0):  # its emulator still runs, or is gone already
            self.stopped = False
            with self.subTest(left=left), mock.patch.multiple(tv, launch=launch, end=lambda run: None, HOME=self.folder.name, saved=lambda *_: self.save), \
                    mock.patch.object(tv, "wake", side_effect=None if left == 0 else TimeoutError("the TV did not answer")), \
                    mock.patch.object(images, "prepare", lambda *_: ("disk", "kernel", "skin")), self.assertRaisesRegex(images.Refused, "stopped while it started"):
                tv.start("9", say)
            self.assertTrue(os.path.exists(self.save + "-gpu"))

    def test_a_tv_whose_start_was_broken_off_is_started_anew(self):
        os.mkdir(self.save + "-gpu")
        stopped = []
        with mock.patch.object(tv, "stop", stopped.append):
            self.start(None, lambda save: True)
        self.assertEqual((stopped, self.boots), (["9"], ["save"]))

    def test_a_start_copies_no_disk(self):
        ran, here = [], self.folder.name
        os.mkdir(here + "/skin")
        with mock.patch.multiple(tv, folder=lambda version: here + "/tv", own_group=lambda: [], running=lambda: {}), mock.patch.object(tv, "SHARED", here), \
                mock.patch.object(tv.subprocess, "run", lambda command, **_: ran.append(command[0])), mock.patch.object(tv.subprocess, "Popen"):
            tv.launch("9", ("disk", "kernel", here + "/skin"), "auto", save=self.save)
        self.assertEqual(ran, [])
        self.assertIn("file=%s/tv/save/disk.raw,format=raw,if=none,index=0,id=drive,snapshot=on\n" % here, tv.read(here + "/tv/vm.conf"))

    def test_an_emulator_whose_monitor_says_nothing_does_not_run_on_without_an_owner(self):
        here, ended = self.folder.name, []
        os.mkdir(here + "/skin")
        run = mock.Mock(poll=lambda: None, pid=1 << 22)
        with mock.patch.multiple(tv, own_group=lambda: [], running=lambda: {"9": {}}, SHARED=here, taken=lambda port: True, free_slot=lambda: contextlib.nullcontext(0), end_group=ended.append), \
                mock.patch.object(tv.subprocess, "Popen", lambda *_, **__: run), mock.patch.object(tv, "monitor", side_effect=TimeoutError("timed out")), self.assertRaises(TimeoutError):
            tv.launch("9", ("disk", "kernel", here + "/skin"), "auto", save=self.save)
        self.assertEqual(ended, [run.pid])

    def test_a_tv_from_a_save_is_asked_once_and_only_when_it_runs(self):
        states, asked = iter(["VM status: paused (inmigrate)", "VM status: paused (inmigrate)", "VM status: running"]), []
        with mock.patch.object(tv, "monitor", lambda link, command: next(states)), mock.patch.object(tv.time, "sleep"), \
                mock.patch.object(tv.rootsh, "run", lambda path, command, seconds: asked.append(command) or ("", 0)):
            tv.wake("root.sock", mock.Mock(poll=lambda: None), False)
        self.assertEqual(len(asked), 1)
        self.assertNotIn("tvs.live-tv", asked[0])
        for part in ("date -s @", "touch /run/tvs.go"):
            self.assertIn(part, asked[0])

    def test_the_viewer_of_live_tv_starts_with_a_screen_and_when_the_old_loaders_are_gone(self):
        """It was started in a loader that a start ends, and ended with it: the TV then waited two minutes for its window."""
        root, loader = self.folder.name, subprocess.Popen(["sleep", "60"])
        self.addCleanup(loader.kill)
        for folder in ("bin", "run", "proc", "dev", "sys/bus/pci"):
            os.makedirs(root + "/" + folder)
        with open(root + "/proc/cmdline", "w") as file:
            file.write("tvs_hold")
        for name, does in {"pidof": "echo %d" % loader.pid, "mount": "", "date": ""}.items():
            with open(root + "/bin/" + name, "w") as file:
                file.write("#!/bin/bash\n" + does + "\n")
            os.chmod(root + "/bin/" + name, 0o755)

        def runs(script):
            script = re.sub(r"/(run|sys|dev/urandom|proc/cmdline)\b", lambda found: root + found.group(), script)
            program = subprocess.Popen(["bash", "-c", script], env=dict(os.environ, PATH=root + "/bin:" + os.environ["PATH"]))
            self.addCleanup(program.wait)
            self.addCleanup(program.kill)
            return program
        gate = re.search(r"sed '1a (.*)' > \"\$W/viewer\.sh\"", tv.read(HERE + "/patch-image.sh")).group(1)
        viewer = runs(gate)
        wakes = runs(tv.GO % (0, "", ":"))
        open(root + "/run/.wm_ready", "w").close()
        os.waitid(os.P_PID, loader.pid, os.WEXITED | os.WNOWAIT)  # it was ended, and the TV has not noticed
        with self.assertRaises(subprocess.TimeoutExpired):
            viewer.wait(0.5)
        loader.wait()
        self.assertEqual((wakes.wait(10), viewer.wait(10)), (0, 0))

        with open(root + "/proc/cmdline", "w") as file:
            file.write("a restart inside the TV")
        os.remove(root + "/run/.wm_ready")
        viewer = runs(gate)
        with self.assertRaises(subprocess.TimeoutExpired, msg="it ends when it has no screen yet"):
            viewer.wait(0.5)
        open(root + "/run/.wm_ready", "w").close()
        self.assertEqual(viewer.wait(10), 0)

    def test_a_restart_cuts_the_power_first_and_is_ready_with_the_same_emulator(self):
        ready, asked = self.folder.name + "/9/ready", []

        def monitor(link, command, seconds):
            asked.append((command, os.path.exists(ready)))

        def wait_ready(path, ended, seconds):
            asked.append(("wait", os.path.exists(ready)))
        for alive in (True, False):
            asked.clear()
            with open(ready, "w") as file:
                file.write("77")
            with self.subTest(alive=alive), mock.patch.multiple(tv, running=lambda: {"9": {"pid": 77}}, monitor=monitor, wait_ready=wait_ready, gone=lambda pid, seconds: not alive), \
                    mock.patch.object(tv.rootsh, "run", lambda path, command, seconds: asked.append((command.split()[0], os.path.exists(ready)))):
                if alive:
                    tv.restart("9", lambda *_, **__: None)
                else:
                    with self.assertRaises(images.Problem) as ended:
                        tv.restart("9", lambda *_, **__: None)
                    self.assertEqual(ended.exception.reason["code"], "emulator-ended")
            self.assertEqual(asked, [("system_reset", True), ("wait", False), ("date", False)][:3 if alive else 2])
            self.assertEqual(tv.read(ready), "77" if alive else "")

    def test_a_kept_tv_has_its_disk_and_its_save_beside_it_and_leaves_the_plain_one_alone(self):
        images_of_9, used = self.folder.name + "/images/9", []
        plain, kept = images_of_9 + "/disk-1.raw", images_of_9 + "/kept/signed-in/disk-2.raw"
        os.makedirs(os.path.dirname(kept))
        for path in (plain, kept):
            open(path, "w").close()

        def keep(version, files, save, say, graphics):
            os.mkdir(save + "-gpu")

        def boot(version, files, say, graphics, live_tv, save=None):
            used.append((files[0], os.path.dirname(save)))
            return True
        with mock.patch.multiple(tv, HOME=self.folder.name, keep=keep, boot=boot, drawn_by=lambda version: "gpu"), mock.patch.object(images, "prepare", lambda version, say, own_disk="": (own_disk or plain, "kernel", "skin")):
            tv.start("9", lambda *_, **__: None)
            before = sorted(os.listdir(images_of_9))
            self.assertEqual(tv.kept_tvs("9"), {"signed-in": kept})
            tv.start("9", lambda *_, **__: None, source="signed-in")
        self.assertEqual(used, [(plain, images_of_9), (kept, os.path.dirname(kept))])
        self.assertEqual(sorted(os.listdir(images_of_9)), before)

    def test_a_home_that_was_moved_keeps_its_saves(self):
        self.assertEqual(os.path.basename(tv.saved("9", "/one/images/9/disk-1.raw")), os.path.basename(tv.saved("9", "/two/images/9/disk-1.raw")))
        self.assertNotEqual(tv.saved("9", "/one/images/9/disk-1.raw"), tv.saved("9", "/one/images/9/disk-2.raw"))

    def test_a_save_that_is_stopped_leaves_nothing_on_the_disk(self):
        here = self.folder.name

        def launch(*_, **__):
            for name in ("disk.raw", "swap.img"):
                open(here + "/9/" + name, "w").close()
        with mock.patch.multiple(tv, HOME=here, launch=launch, end=lambda run: None), mock.patch.object(tv, "wait_ready", side_effect=images.Refused("stopped")), \
                mock.patch.object(images, "free_disk", lambda: 50000), self.assertRaises(images.Refused):
            tv.keep("9", (), self.save, lambda *_, **__: None, "auto")
        self.assertEqual((os.listdir(here + "/9"), glob.glob(here + "/saved*")), ([], []))

    def test_a_tv_that_cannot_be_saved_boots(self):
        def keep(*_):
            raise images.Problem("the TV could not be saved")
        self.start(keep, lambda save: True)
        self.assertEqual(self.boots, ["cold"])


class Kept(unittest.TestCase):
    """tvs keep, with a monitor that does what QEMU does: it writes what the TV changed, and removes the name that it was given."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.kept, self.said, self.content, self.free = folder.name + "/images/9/kept", "", b"changed", 50000
        disk = folder.name + "/disk-0.raw"
        with open(disk, "wb") as file:
            file.write(b"plain and what follows")
        self.enterContext(mock.patch.multiple(tv, HOME=folder.name, TVS=folder.name, running=lambda: {"9": {"pid": 1}}, started_from=lambda pid: disk, free_disk=lambda: self.free,
                                              shell=lambda *_: ("", 0), monitor=self.monitor))
        self.enterContext(mock.patch.multiple(images, HOME=folder.name, free_disk=lambda: 50000))

    def monitor(self, link, command):
        if command.startswith("drive_backup"):
            path = re.search('"(.*)"', command).group(1)
            if not self.said:
                with open(path, "r+b") as file:
                    file.write(self.content)
                os.remove(path)
            return command + "\r\n" + self.said + "(qemu) "
        return command + "\r\nNo active jobs\r\n(qemu) "

    def disk(self, name):
        with open(tv.kept_tvs("9")[name], "rb") as file:
            return file.read()

    def test_the_disk_is_there_whole_after_qemu_removed_its_name(self):
        tv.keep_disk("9", "one")
        self.assertEqual(self.disk("one"), b"changed" + b"plain and what follows"[7:])
        self.assertEqual((os.listdir(self.kept), len(os.listdir(self.kept + "/one"))), (["one"], 1))

    def test_a_name_that_exists_is_replaced_only_when_asked_and_then_with_its_quick_start(self):
        tv.keep_disk("9", "one")
        os.mkdir(self.kept + "/one/saved-1-gpu")
        before, self.content = self.disk("one"), b"another"
        with self.assertRaisesRegex(images.Problem, "kept TV one already\n.*tvs keep 9 one --replace"):
            tv.keep_disk("9", "one")
        self.assertEqual(self.disk("one"), before)
        tv.keep_disk("9", "one", True)
        self.assertTrue(self.disk("one").startswith(b"another"))
        self.assertEqual(len(os.listdir(self.kept + "/one")), 1)

    def test_a_copy_that_fails_leaves_nothing_and_the_old_one_stays(self):
        tv.keep_disk("9", "one")
        before = self.disk("one")
        for self.said, self.free, words in (("Could not open '/x/disk.raw': No space\r\n", 50000, "could not be copied: Could not open ..."), ("", 100, "the disk is nearly full")):
            with self.subTest(words), self.assertRaisesRegex(images.Problem, words):
                tv.keep_disk("9", "one", True)
            self.assertEqual((os.listdir(self.kept), self.disk("one")), (["one"], before))


class Ends(unittest.TestCase):
    """A TV whose processes were killed from outside."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.enterContext(mock.patch.object(tv, "TVS", folder.name))
        self.enterContext(mock.patch.object(tv, "SHARED", folder.name))
        os.mkdir(folder.name + "/9")
        self.here = folder.name + "/9"

    def program(self, **more):
        """A program in a group of its own whose leader has gone: its process id."""
        with subprocess.Popen(["bash", "-c", "sleep 60 >/dev/null & echo $!"], stdout=subprocess.PIPE, text=True, start_new_session=True, env=dict(os.environ, **more)) as leader:
            pid = int(leader.stdout.read())
        while not tv.read("/proc/%d/cmdline" % pid).startswith("sleep") or not tv.read("/proc/%d/environ" % pid):
            time.sleep(0.01)  # bash has not become sleep yet
        self.addCleanup(lambda: tv.gone(pid, 0) or os.kill(pid, 9))
        return pid, leader.pid

    def test_a_tv_that_lost_its_script_is_stopped_and_nothing_else_is(self):
        pid, group = self.program()
        with mock.patch.object(tv, "running", lambda: {"9": {"pid": pid, "group": group}}), mock.patch.object(tv.os, "kill", side_effect=AssertionError("another program was ended")):
            tv.stop("9")
        self.assertTrue(tv.gone(pid, 0))

    def test_a_script_that_does_not_end_is_ended_and_holds_no_ports(self):
        with open(self.here + "/run.sh", "w") as file:
            file.write("trap '' TERM\nsleep 60 &\necho $!\nwait; wait; sleep 60\n")
        run = subprocess.Popen(["bash", self.here + "/run.sh"], stdout=subprocess.PIPE, text=True, start_new_session=True)
        emulator = int(run.stdout.readline())
        with mock.patch.object(tv, "END_S", 0.3):
            tv.end(run)
        self.assertTrue(tv.gone(emulator, 1))
        with run, images.Lock("tvs-ports-%d" % os.getuid(), tv.SHARED, 0.5):
            pass

    def test_a_program_that_nobody_collects_has_ended(self):
        with subprocess.Popen(["true"]) as ended:
            self.assertTrue(tv.gone(ended.pid, 2))

    def test_what_a_killed_tv_left_on_its_display_goes_and_another_program_stays(self):
        number = next(n for n in range(177, 277) if not os.path.exists("/tmp/.X%d-lock" % n))
        lock = "/tmp/.X%d-lock" % number
        ours, _ = self.program(TVS_PROGRAM="x")
        for owner in (ours, 1 << 22):  # one that runs, one that has ended
            with open(lock, "w") as file:
                file.write("%10d\n" % owner)
            self.addCleanup(lambda: os.path.exists(lock) and os.remove(lock))
            tv.free_display(number)
            self.assertFalse(os.path.exists(lock))
        self.assertTrue(tv.gone(ours, 0))
        other, _ = self.program()
        with open(lock, "w") as file:
            file.write("%10d\n" % other)
        with self.assertRaisesRegex(images.Refused, "another program uses the display :%d" % number):
            tv.free_display(number)
        self.assertFalse(tv.gone(other, 0))


class Clock(unittest.TestCase):
    def test_the_clocks_are_set_after_each_sleep_of_this_computer(self):
        nine, ten = fleet.Tv("9"), fleet.Tv("10")
        set_, slept = [], [0.0]
        clock = lambda _: time.monotonic() + slept[0]
        with mock.patch.object(fleet, "tvs", {"9": nine, "10": ten}), mock.patch.object(tv, "set_clock", set_.append), \
                mock.patch.object(fleet.time, "clock_gettime", clock):
            for seconds, state, times in ((0, "on", 0), (3600, "on", 1), (3600, "on", 1), (3700, "halted", 1), (3700, "on", 2)):
                slept[0], nine.facts["state"] = seconds, state
                fleet.wake()
                time.sleep(0.05)
                self.assertEqual(set_, ["9"] * times)

    def test_a_clock_that_jumps_ends_no_wait_and_lengthens_none(self):
        clock = iter(range(0, 10 ** 9, 10 ** 6))
        with tempfile.TemporaryDirectory() as here, mock.patch.object(time, "time", lambda: next(clock)), socket.socket(socket.AF_UNIX) as silent:
            silent.bind(here + "/s")
            silent.listen()
            began = time.monotonic()
            self.assertRaises(TimeoutError, rootsh.run, here + "/s", "true", 0.5)
            self.assertFalse(tv.gone(os.getpid(), 0.5))
        self.assertTrue(0.9 < time.monotonic() - began < 5)


class Halted(unittest.TestCase):
    """QEMU halts a TV when the disk of this computer is full."""

    def test_a_tv_on_a_full_disk_is_named_and_goes_on_when_there_is_space(self):
        sent, free = [], [100]
        monitor = lambda link, command, seconds: sent.append(command) or "VM status: paused (io-error)"
        with mock.patch.multiple(tv, monitor=monitor, free_disk=lambda: free[0], running=lambda: {"9": {"ready": True}}), \
                mock.patch.object(tv.rootsh, "run", side_effect=TimeoutError("no answer")):
            with self.assertRaisesRegex(images.NoAnswer, "stands still: the disk of this computer is full"):
                tv.shell("9", "true")
            free[0] = 5000
            with self.assertRaisesRegex(images.NoAnswer, "It goes on now"):
                tv.shell("9", "true")
        self.assertEqual(sent, ["info status", "info status", "cont"])

    def test_no_tv_starts_on_a_full_disk(self):
        with mock.patch.object(images, "free_disk", lambda: 700), mock.patch.object(tv.computer, "check"), self.assertRaisesRegex(images.Refused, "700 MB are free, and 1000 are needed"):
            tv.check_computer(2)


class Ports(unittest.TestCase):
    def test_two_homes_start_one_tv_at_a_time(self):
        with tempfile.TemporaryDirectory() as here, mock.patch.object(tv, "SHARED", here):
            with tv.ports():
                other = subprocess.Popen([sys.executable, "-c", "import tv\ntv.SHARED = %r\nwith tv.ports(): pass" % here], cwd=HERE, env=dict(os.environ, TMPDIR=here + "/x", TVS_HOME=here + "/other"))
                with self.assertRaises(subprocess.TimeoutExpired):
                    other.wait(1)
            self.assertEqual(other.wait(10), 0)

    def test_a_tvs_that_was_halted_is_named_after_a_while(self):
        with tempfile.TemporaryDirectory() as here, images.Lock("x", here), self.assertRaisesRegex(images.Refused, "End it: kill -9 %d$" % os.getpid()):
            with images.Lock("x", here, 0.1):
                pass

    def test_a_queue_that_goes_on_is_waited_for_longer(self):
        with tempfile.TemporaryDirectory() as here:
            first = images.Lock("x", here)
            first.__enter__()
            turns = [threading.Timer(0.2 * n, os.utime, (first.path, (n, n))) for n in (1, 2, 3, 4)] + [threading.Timer(1, first.__exit__)]
            for turn in turns:
                turn.start()
            with images.Lock("x", here, 0.5):
                pass

    def test_ports_with_one_listener_are_left_out_as_the_emulator_does(self):
        def display(number):
            if number in wrong:
                raise wrong[number]
        denied, used = PermissionError(1, "Operation not permitted"), images.Refused("display-taken", display=77, pid="1")
        for busy, wrong, first in (((), {}, 0), ((26102,), {}, 1), ((26101, 26113), {}, 2), ((), {77: denied, 78: used}, 2)):
            with mock.patch.multiple(tv, taken=lambda port, kind: port in busy, free_display=display), tv.free_slot() as slot:
                self.assertEqual(slot, first)
        wrong = dict.fromkeys(range(77, 87), used)
        with mock.patch.multiple(tv, taken=lambda *_: False, free_display=display), self.assertRaisesRegex(images.Refused, "another program uses the display :77"), tv.free_slot():
            pass
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as other:
            with socket.create_server(("", 0)) as free:  # a number that no TCP connection of this computer has
                other.bind(("127.0.0.1", free.getsockname()[1]))
            self.assertEqual([tv.taken(other.getsockname()[1], kind) for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM)], [False, True])
        other = socket.create_server(("127.0.0.3", 0))
        self.assertTrue(tv.taken(other.getsockname()[1]), "a listener on another address counts")
        port = other.getsockname()[1]
        other.close()
        self.assertFalse(tv.taken(port))


class Network(unittest.TestCase):
    def test_the_developer_ports_are_for_this_computer_only(self):
        sent = []
        with mock.patch.object(tv, "monitor", lambda link, command, seconds: sent.append(command) or "host forwarding rule removed" * command.startswith("hostfwd_remove")):
            tv.only_here("monitor.sock", 26110)
        self.assertEqual(sent, ["hostfwd_remove tcp::26111", "hostfwd_add tcp:127.0.0.1:26111-10.0.2.15:26101",
                                "hostfwd_remove tcp::26112", "hostfwd_add tcp:127.0.0.1:26112-10.0.2.15:26102"])
        with mock.patch.object(tv, "monitor", lambda link, command, seconds: "could not set up host forwarding rule"), self.assertRaises(images.Problem):
            tv.only_here("monitor.sock", 26110)


class States(unittest.TestCase):
    """What the clients are told of a TV, from what can be seen of it and what was written."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.up = {}
        self.enterContext(mock.patch.multiple(tv, TVS=folder.name, running=lambda: dict(self.up), check_computer=lambda *_: None))
        self.enterContext(mock.patch.object(images, "HOME", folder.name))
        self.enterContext(mock.patch.object(fleet, "times", {}))
        self.enterContext(mock.patch.object(fleet, "tvs", {"9": fleet.Tv("9")}))
        os.mkdir(folder.name + "/9")
        self.addCleanup(self.wait_for_jobs, threading.enumerate())

    def wait_for_jobs(self, before):
        """A job writes the state of its TV after a test has seen it, into the folder that goes now."""
        for one in set(threading.enumerate()) - set(before):
            one.join(5)

    def on(self, **more):
        self.up["9"] = dict(pid=1 << 22, display=77, port=26101, graphics="gpu: a card", ready=True, **more)
        open(tv.folder("9") + "/ready", "w").close()

    def state(self):
        shown = fleet.tvs["9"].shown()
        return shown["state"], shown["reason"] and shown["reason"]["code"]

    def again(self):
        """The service was killed, and another one looks."""
        fleet.tvs["9"] = fleet.Tv("9")
        fleet.look()
        return self.state()

    def until(self, state):
        seen, late = -1, time.monotonic() + 5
        while self.state()[0] != state and time.monotonic() < late:
            seen, _ = fleet.news(seen, 1)
        return self.state()

    def test_a_tv_that_another_program_started_and_that_ended_is_said_also_after_a_kill(self):
        self.on()
        fleet.look()
        self.assertEqual(self.state(), ("on", None))
        self.assertEqual(self.again(), ("on", None))
        self.up.clear()
        self.assertEqual(self.again(), ("ended", "by-itself"))
        self.assertEqual(self.again(), ("ended", "by-itself"))
        fleet.tvs["9"].stop()
        self.assertEqual(self.until("off"), ("off", None))
        self.assertEqual(self.again(), ("off", None))

    def test_a_kill_in_a_start_or_a_stop_is_seen_by_the_next_one(self):
        for state, after in (("downloading", ("failed", "not-finished")), ("starting", ("failed", "not-finished")), ("stopping", ("off", None))):
            with self.subTest(state):
                fleet.tvs["9"].set(state=state, reason=None)
                self.assertEqual(self.again(), after)

    def test_a_tv_that_stands_still_and_a_reason_of_another_checkout_have_words(self):
        self.on()
        with mock.patch.object(images, "free_disk", lambda: 0), mock.patch.object(tv, "halted", lambda version: "full"):
            fleet.look()
        self.assertEqual(self.state(), ("halted", "stands-still"))
        self.assertIn("the disk of this computer is full", images.words(fleet.tvs["9"].facts["reason"]))
        self.assertEqual(images.words({"code": "from-tomorrow", "free": 3}), "from-tomorrow")

    def test_a_restart_of_the_computer_is_no_news(self):
        self.on()
        fleet.look()
        self.up.clear()
        with mock.patch.object(fleet, "BOOT", "another"):
            self.assertEqual(self.again(), ("off", None))

    def test_a_start_that_is_stopped_ends_off_and_one_that_fails_has_its_code_and_numbers(self):
        going = threading.Event()

        def start(version, say, graphics, live_tv, source):
            say("downloading", percent=10, mb=900)
            going.wait(5)
            say("starting", step="save")
        with mock.patch.object(tv, "start", start):
            self.assertTrue(fleet.tvs["9"].start())
            self.assertFalse(fleet.tvs["9"].start(), "it starts already")
            self.until("downloading")
            self.assertEqual(fleet.tvs["9"].shown()["step"], {"percent": 10, "mb": 900})
            fleet.tvs["9"].stop()
            going.set()
            self.assertEqual(self.until("off"), ("off", None))
        with mock.patch.object(tv, "start", side_effect=images.Refused("no-disk", free=3, needs=500)):
            fleet.tvs["9"].start()
            self.until("failed")
        self.assertEqual(fleet.tvs["9"].shown()["reason"], {"code": "no-disk", "free": 3, "needs": 500})

    def test_a_restart_needs_a_tv_that_runs_and_can_be_stopped_and_is_no_usual_start(self):
        nine, going = fleet.tvs["9"], threading.Event()
        for state in ("off", "starting", "halted"):
            nine.set(state=state)
            self.assertFalse(nine.restart(), state)
        self.on()
        fleet.look()
        with mock.patch.object(tv, "restart", lambda version, say: going.wait(5) and say("starting", step="boot")):
            self.assertTrue(nine.restart())
            self.assertFalse(nine.restart(), "it does it already")
            self.assertEqual(self.state()[0], "starting")
            going.set()
            self.assertEqual(self.until("on"), ("on", None))
            nine.came(time.time())
            self.assertEqual((nine.facts["picture"], fleet.times), (True, {}))
            going.clear()
            nine.restart()
            with mock.patch.object(tv, "stop", lambda version: self.up.clear()):
                nine.stop()
                going.set()
                self.assertEqual(self.until("off"), ("off", None))

    def test_the_kept_tv_that_a_start_came_from_is_known_to_the_next_service_and_used_again(self):
        nine, sources = fleet.tvs["9"], []

        def start(version, say, graphics, live_tv, source):
            sources.append(source)
            self.on()
        with mock.patch.multiple(tv, start=start, stop=lambda version: self.up.clear()):
            nine.start(source="signed-in")
            self.assertEqual(self.until("on"), ("on", None))
            self.again()
            nine = fleet.tvs["9"]
            self.assertEqual(nine.shown()["source"], "signed-in")
            nine.start(instead=nine)
            while nine.job:
                time.sleep(0.01)
            nine.stop()
            self.until("off")
            nine.start()
            self.until("on")
        self.assertEqual((sources, nine.shown()["source"]), (["signed-in", "signed-in", ""], None))

    def test_a_download_makes_the_save_too_one_at_a_time_and_only_where_a_tv_can_run(self):
        saves, together, most = [], [], []

        def ready(version, say):
            together.append(version)
            most.append(len(together))
            time.sleep(0.1)
            saves.append(version)
            together.remove(version)
        with mock.patch.object(images, "prepare"), mock.patch.object(tv, "ready_to_start", ready), mock.patch.dict(fleet.tvs, {"10": fleet.Tv("10")}):
            def get():
                for one in fleet.tvs.values():
                    one.get()
                for one in fleet.tvs.values():
                    while one.job:
                        time.sleep(0.01)
                return [one.facts["state"] for one in fleet.tvs.values()]
            self.assertEqual((get(), sorted(saves), max(most), fleet.starts), (["off", "off"], ["10", "9"], 1, []))
            with mock.patch.object(tv, "check_computer", side_effect=images.Problem("no-memory", needs=1, each=1, keep=1, free=0)):
                self.assertEqual((get(), len(saves), fleet.starts), (["off", "off"], 2, []))

    def test_two_starts_at_once_count_each_others_memory(self):
        needs, loaded = [], threading.Event()

        def check(count, taken):
            needs.append((count, taken))

        def start(version, *_):
            loaded.wait(5)
        with mock.patch.multiple(tv, check_computer=check, start=start, memory_of=lambda version: 700), mock.patch.dict(fleet.tvs, {"10": fleet.Tv("10")}):
            for one in ("9", "10"):
                fleet.tvs[one].start()
            seen = -1
            while len(needs) < 2:
                time.sleep(0.01)
            loaded.set()
            self.until("on")
            while fleet.starts:
                seen, _ = fleet.news(seen, 0.1)
        self.assertEqual(sorted(needs), [(1, 0), (2, 700)])

    def test_a_full_memory_names_the_tv_that_nobody_used_and_one_press_stops_it_for_the_other(self):
        self.on()
        fleet.look()
        stopped, free = [], [False]

        def check(count, taken):
            if not free[0]:
                raise images.Problem("no-memory", needs=4800, each=1800, keep=3000, free=1100)

        def stop(version):
            stopped.append(version)
            self.up.clear()
            free[0] = True
        ten = fleet.Tv("10")
        with mock.patch.multiple(tv, check_computer=check, start=lambda *_: None, stop=stop), mock.patch.dict(fleet.tvs, {"10": ten}):
            def ends(state):
                late = time.monotonic() + 5
                while ten.facts["state"] != state and time.monotonic() < late:
                    fleet.news(fleet.number, 0.1)
                return ten.facts["reason"] or {}
            ten.start()
            self.assertNotIn("unused", ends("failed"), "somebody used it a moment ago")
            fleet.tvs["9"].used -= 41 * 60
            ten.start()
            ends("starting")
            why = ends("failed")
            self.assertEqual((why["unused"], why["seconds"] // 60), ("9", 41))
            ten.start(instead=fleet.tvs["9"])
            while ten.job:
                time.sleep(0.01)
            self.assertEqual((stopped, fleet.starts), (["9"], []))

    def test_the_usual_time_is_that_of_the_starts_that_somebody_watched(self):
        nine = fleet.tvs["9"]
        for watched, seconds in ((True, 12), (True, 15), (True, 40), (False, 300)):
            nine.set(state="starting", picture=False)
            nine.began -= seconds
            nine.set(state="on")
            nine.came(0 if watched else time.time() + 1)
            self.assertTrue(nine.facts["picture"])
        self.assertEqual(nine.shown()["usual"], 15)
        self.assertEqual(fleet.kept("times", True)["starts"]["9"], [12.0, 15.0, 40.0])

    def test_a_client_gets_all_and_then_only_what_changed(self):
        seen, all_of_them = fleet.news(-1, 0)
        self.assertEqual([one["version"] for one in all_of_them], ["9"])
        self.assertEqual(fleet.news(seen, 0.01), (seen, []))
        self.on()
        fleet.look()
        self.assertEqual([one["state"] for one in fleet.news(seen, 1)[1]], ["on"])

    def test_the_page_has_words_for_every_code(self):
        with open(HERE + "/view.html") as file:
            page = file.read()
        known = set(re.findall(r"^  '?([\w-]+)'?: (?:r|\(\)) =>", page[page.index("const WHY"):page.index("const STEP")], re.M))
        self.assertEqual(known, set(images.WORDS) | {"other"})


class Service(unittest.TestCase):
    """The service as a program, in a home of its own and without a TV."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home, self.other = folder.name + "/home", folder.name + "/code"
        self.addCleanup(self.kill)
        shutil.copytree(HERE, self.other, ignore=shutil.ignore_patterns("__pycache__"))
        with open(self.other + "/tv.py", "a") as file:  # another checkout: its starts take 2 seconds and fail
            file.write("\ndef check_computer(*_):\n    time.sleep(2)\n    raise Refused('no-ports')\n")
        with open(self.other + "/images.py", "a") as file:
            file.write("\ndef have(version):\n    return True\n")

    def ask(self, code, *words):
        return subprocess.Popen([sys.executable, "-c", "import client, json, sys; print(json.dumps(client.%s(sys.argv[1])))" % words[0], words[1]], cwd=code, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=dict(os.environ, TVS_HOME=self.home))

    def said(self, *words):
        with self.ask(*words) as asked:
            said, wrong = asked.communicate(timeout=20)
        return json.loads(said), wrong

    def kill(self):
        pid = self.said(HERE, "get", "list")[0]["pid"]
        os.kill(pid, 9)
        self.assertTrue(tv.gone(pid, 5))

    def test_many_clients_get_one_service_and_a_kill_gives_the_next_client_a_new_one(self):
        for _ in range(2):
            told = []
            for one in [self.ask(HERE, "get", "list") for _ in range(4)]:
                with one:
                    said, wrong = one.communicate(timeout=20)
                self.assertEqual(wrong, "")
                told.append(json.loads(said))
            self.assertEqual((len(told[0]["tvs"]), len({one["pid"] for one in told})), (10, 1))
            self.kill()

    def test_a_service_with_other_code_is_replaced_when_it_has_nothing_to_do(self):
        self.said(self.other, "post", "start/9")
        busy, _ = self.said(HERE, "get", "list")
        self.assertEqual((busy["from"], busy["tvs"][8]["state"]), (self.other, "starting"), "a list waits for nothing")
        _, wrong = self.said(HERE, "post", "view/off")
        self.assertEqual(wrong, "waiting: the service runs the code of %s, and is busy with Tizen 9 (starting)\n" % self.other)
        told, _ = self.said(HERE, "get", "list")
        self.assertEqual((told["from"], told["tvs"][8]["reason"]), (HERE, {"code": "no-ports"}))
        self.assertNotEqual(told["pid"], busy["pid"])

    def test_a_start_is_told_in_words_ends_with_ctrl_c_and_outlives_a_closed_terminal(self):
        def start():
            one = subprocess.Popen([self.other + "/tvs", "start", "9"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=dict(os.environ, TVS_HOME=self.home))
            self.assertEqual(one.stdout.readline(), "Tizen 9    starting\n")
            return one

        def state():
            told = self.said(self.other, "get", "list")[0]["tvs"][8]
            return told["state"], told["reason"] and told["reason"]["code"]
        with start() as one:
            self.assertRegex(one.stdout.read(), r"^Tizen 9    failed: ten TVs run already, .*\n +Stop one")
        self.assertEqual((one.returncode, state()), (1, ("failed", "no-ports")))
        with start() as one:
            one.send_signal(2)
            self.assertIn("Ended the start of Tizen 9.", one.stdout.read())
        self.assertEqual(state()[0], "stopping")
        with subprocess.Popen([self.other + "/tvs", "stop", "9"], stdout=subprocess.PIPE, text=True, env=dict(os.environ, TVS_HOME=self.home)) as stop:
            self.assertEqual(stop.stdout.read(), "Tizen 9 stopped\n")
        self.assertEqual(state(), ("off", None))
        with start() as one:
            one.send_signal(1)
        self.assertEqual(state()[0], "starting")

    def test_a_look_that_fails_does_not_end_the_service(self):
        with open(self.other + "/fleet.py", "a") as file:
            file.write("\nreal, looks = look, []\ndef look():\n    looks.append(threading.current_thread() is threading.main_thread())\n"
                       "    if sum(looks) > 1 and looks[-1]:\n        raise OSError(24, 'Too many open files')\n    real()\n")
        pid = self.said(self.other, "get", "list")[0]["pid"]
        log, late = self.home + "/service.log", time.monotonic() + 10
        while "Too many open files" not in tv.read(log) and time.monotonic() < late:
            time.sleep(0.05)
        self.assertEqual(self.said(self.other, "get", "list")[0]["pid"], pid)
        self.assertRegex(tv.read(log), "^could not look at the TVs: .*Too many open files\n$")

    def test_a_service_whose_socket_was_removed_is_found_again(self):
        pid = self.said(HERE, "get", "list")[0]["pid"]
        os.remove(self.home + "/service.sock")
        self.assertEqual(self.said(HERE, "get", "list")[0]["pid"], pid)

    def test_a_home_that_is_moved_gets_a_service_of_its_own(self):
        pid = self.said(HERE, "get", "list")[0]["pid"]
        os.rename(self.home, self.home + "2")
        self.home += "2"
        self.assertNotEqual(self.said(HERE, "get", "list")[0]["pid"], pid)
        self.assertTrue(tv.gone(pid, 5))

    def test_a_service_that_hangs_or_cannot_start_is_said(self):
        pid = self.said(HERE, "get", "list")[0]["pid"]
        os.kill(pid, signal.SIGSTOP)
        self.addCleanup(os.kill, pid, signal.SIGCONT)
        with mock.patch.multiple(client, SOCKET=self.home + "/service.sock", HOME=self.home, ANSWER_S=0.3), self.assertRaisesRegex(images.Problem, "hangs\n.*kill -9 %d" % pid):
            client.get("list")
        with tempfile.TemporaryDirectory() as home:
            with mock.patch.multiple(client, SOCKET=home + "/s", HOME=home, HERE=home), self.assertRaisesRegex(images.Problem, "ended at its start"):
                client.get("list")  # there is no service.py
            with mock.patch.multiple(client, SOCKET=home + "/x/s", HOME="/proc/x"), self.assertRaisesRegex(images.Problem, "cannot write to /proc/x.*\n.*TVS_HOME"):
                client.get("list")

    def test_the_socket_is_for_its_owner_only(self):
        self.said(HERE, "get", "list")
        self.assertEqual(os.stat(self.home + "/service.sock").st_mode & 0o777, 0o600)


class Client(unittest.TestCase):
    def test_a_service_that_closes_without_an_answer_is_not_asked_for_ever(self):
        with tempfile.TemporaryDirectory() as home, mock.patch.multiple(client, SOCKET=home + "/s", START_S=0.2):
            with socketserver.UnixStreamServer(client.SOCKET, socketserver.BaseRequestHandler) as server:
                threading.Thread(target=server.serve_forever, args=(0.01,)).start()
                try:
                    with self.assertRaisesRegex(images.Problem, "gives no answer"):
                        next(client.events())
                finally:
                    server.shutdown()


class Queue(unittest.TestCase):
    """The root channel of a TV takes one command at a time."""

    def test_who_came_first_is_first_who_waits_hears_for_what_and_who_has_gone_is_left_out(self):
        first, ran, heard = threading.Event(), [], []

        def run(path, command, seconds, same):
            ran.append(command)
            return first.wait(5) and "", 0

        def ask(what, command, tell):
            tv.asked.set((what, tell))
            try:
                tv.shell("9", command)
            except BrokenPipeError:
                heard.append(what + " has gone")
        gone = mock.Mock(side_effect=[None, BrokenPipeError()])
        clients = [threading.Thread(target=ask, args=args) for args in (("an install", "1", heard.append), ("an app", "2", gone), ("keys", "3", heard.append))]
        with mock.patch.object(tv.rootsh, "run", run), mock.patch.object(tv, "lines", {"9": tv.Line()}):
            for client_ in clients:
                client_.start()
                time.sleep(0.05)
            clients[1].join(5)
            self.assertEqual(ran, ["1"])
            first.set()
            for client_ in clients:
                client_.join(5)
        self.assertEqual(ran, ["1", "3"])
        self.assertEqual((set(heard), gone.mock_calls[0]), ({"an install", "an app has gone"}, mock.call("an install")))

    def test_a_key_of_the_drawn_remote_waits_for_no_command(self):
        nine, held, sent = fleet.Tv("9"), [], []
        nine.facts["display"] = 77
        with mock.patch.object(fleet, "tvs", {"9": nine}), mock.patch.object(tv, "press", lambda *keys: sent.append(keys)), mock.patch.object(tv, "KEY_GAP_S", 0), \
                mock.patch.object(view.Hand, "do", lambda display, line: held.append(line) or ""):
            service.press("9", ["Right", "OK"])
            service.press("9", ["OK", "1"])
            self.assertEqual((held, sent), (["down Right", "up", "down OK", "up"], [("9", ["OK", "1"])]))
            with mock.patch.object(view.Hand, "do", lambda display, line: "the TV has stopped"), self.assertRaisesRegex(images.Problem, "OK did not reach Tizen 9: the TV has stopped"):
                service.press("9", ["OK"])


class Memory(unittest.TestCase):
    def test_a_memory_group_that_failed_once_is_tried_again(self):
        codes = iter([1, 0])
        with mock.patch.object(tv, "grouped", []), mock.patch.object(tv.subprocess, "run", lambda *_, **__: mock.Mock(returncode=next(codes))):
            self.assertEqual([bool(tv.own_group()) for _ in range(3)], [False, True, True])

    def test_a_tv_that_the_system_ended_for_its_memory_is_told_apart(self):
        for states, full in ((["active", "active", "failed\nResult=oom-kill"], True), (["active", "inactive\nResult=success"], False)):
            said = iter(states)
            ran = lambda words, **_: mock.Mock(stdout="ActiveState=" + next(said) if "show" in words else "")
            with self.subTest(states), mock.patch.object(tv, "read", lambda path: "tvs-1.scope"), mock.patch.object(tv.subprocess, "run", ran), mock.patch.object(tv.time, "sleep"):
                self.assertEqual(tv.memory_was_full("9"), full)

    def give_back(self, free, sizes):
        sent, sizes = [], iter(sizes)

        def monitor(path, command):
            sent.append(command)
            return "balloon: actual=%d" % next(sizes) if command == "info balloon" else ""
        with mock.patch.multiple(tv, monitor=monitor, shell=lambda *_: ("%d\n" % free, 0)), mock.patch.object(tv.time, "sleep"):
            try:
                return tv.give_back("9"), sent
            except StopIteration:
                return None, sent

    def test_a_tv_gives_back_what_it_does_not_use_and_has_all_its_memory_after(self):
        given, sent = self.give_back(1600, [1500, 1060, 1060])
        self.assertEqual((given, sent[0], sent[-1]), (988, "balloon 1048", "balloon 2048"))

    def test_a_tv_has_its_memory_also_when_the_emulator_does_not_answer(self):
        self.assertEqual(self.give_back(1600, [])[1][-1], "balloon 2048")

    def test_a_tv_that_has_just_started_is_counted_with_what_it_will_take(self):
        up = {"9": {"ready": True, "age": 5}, "8": {"ready": True, "age": 300}, "7": {"ready": False, "age": 3}}
        for age, needs in ((5, 1800 + 3000 + 500), (61, 1800 + 3000)):
            up["9"]["age"] = age
            with mock.patch.multiple(tv, running=lambda: up, memory_of=lambda version: 1000, free_memory=lambda: 100, all_give_back=lambda need: None), \
                    mock.patch.object(tv.computer, "check"), mock.patch.object(images, "free_disk", lambda: 50000), self.assertRaises(images.Problem) as said:
                tv.check_computer(1)
            self.assertEqual(said.exception.reason["needs"], needs)

    def test_the_tvs_are_asked_side_by_side_and_one_that_fails_stops_no_start(self):
        free, together = [1000], threading.Barrier(3)

        def give_back(version):
            together.wait(5)
            if version == "6.0":
                raise images.NoAnswer("Tizen 6.0 did not answer")
            if version == "7":
                raise ValueError("a damaged answer")
            free[0] = 9000
        with mock.patch.multiple(tv, give_back=give_back, free_memory=lambda: free[0], running=lambda: dict.fromkeys(("6.0", "7", "9"), {"ready": True, "age": 99})), \
                mock.patch.object(tv.computer, "check"), mock.patch.object(images, "free_disk", lambda: 50000), mock.patch.object(threading, "excepthook") as fault:
            tv.check_computer(1)
        fault.assert_not_called()

    def test_a_tv_that_needs_its_memory_keeps_it(self):
        self.assertEqual(self.give_back(500, []), (0, []))


class Remote(unittest.TestCase):
    LAYOUT = "32\nXF86Back 1\n9 10 keyboard\nReturn 28 keyboard\nDown 108 keyboard repeat\n"

    def test_each_key_goes_into_the_remote_device_in_one_write(self):
        sent = []
        shell = lambda version, command, seconds=60: (sent.append(command), (self.LAYOUT, 0) if "LONG_BIT" in command else ("", 0))[1]
        with mock.patch.object(tv, "shell", shell):
            tv.press("9", ["9", "OK"])
            with self.assertRaisesRegex(images.Problem, "no key Red"):
                tv.press("9", ["Red"])
            with mock.patch.object(tv, "shell", lambda version, command, seconds: sent.append(seconds) or shell(version, command)):
                tv.press("9", ["sleep=30", "OK"])
        self.assertGreater(sent[-2], 50, "a wait between keys takes its time too")
        writes = re.findall(r"echo (\S+) \| base64 -d >&3", sent[1])
        events = [struct.unpack("<iiHHi", base64.b64decode(w)[n:n + 16]) for w in writes for n in range(0, 64, 16)]
        self.assertEqual([e[2:] for e in events[:4]], [(1, 10, 1), (0, 0, 0), (1, 10, 0), (0, 0, 0)])  # the digit 9: code 10
        self.assertEqual(events[4][2:4], (1, 28))
        self.assertIn("wt61p807 rc device", sent[1])

    def test_the_address_is_typed_from_its_last_box_and_saved_from_the_first(self):
        steps = dict(tv.developer_mode_steps("on", "192.0.2.18"))
        self.assertEqual(steps["dialog"], list("12345"))
        self.assertEqual(steps["on"], ["Up", "Up", "OK"])
        self.assertEqual(steps["address"], ["Up", "Up", "Down", "Right", "Right", "Right", "1", "8", "Left", "2", "Left", "0", "Left", "1", "9", "2"])
        self.assertEqual(steps["save"], ["Down", "OK"])
        self.assertNotIn("on", dict(tv.developer_mode_steps("address", "127.0.0.1")))
        for bad in ("1.2.3", "256.0.0.1", "a.b.c.d"):
            self.assertRaises(images.Problem, tv.developer_mode_steps, "on", bad)

    def test_keys_wait_until_apps_has_drawn_its_page(self):
        command = importlib.machinery.SourceFileLoader("tvs", HERE + "/tvs").load_module()
        empty = b"".join(bytes([40 - row // 2]) * 96 for row in range(54))
        half, page = bytes([20, 20, 20, 90]) * 1296, bytes([20, 200]) * 2592
        with mock.patch.object(time, "sleep"):
            screens = iter([empty, empty, empty, half, page, page, page])
            command.wait_for_page("9", lambda: next(screens))
            self.assertEqual(len(list(screens)), 1)
        with mock.patch.object(time, "sleep"), mock.patch.object(time, "monotonic", itertools.count(step=10).__next__):
            self.assertRaisesRegex(images.Problem, "Apps is still empty", command.wait_for_page, "9", lambda: empty)


class Standin(unittest.TestCase):
    """The REST port and the remote socket of a TV, answered from the emulator."""

    def setUp(self):
        self.pressed = []
        patches = [mock.patch.object(client, "running", lambda: {"9": {}}), mock.patch.object(client, "developer_mode", lambda v: {"mode": "1", "address": "192.0.2.18"}),
                   mock.patch.object(client, "shell", lambda v, c: ("boot", 0)),
                   mock.patch.object(client, "press", lambda v, keys: self.pressed.extend(keys)), mock.patch.object(standin, "say", lambda *a, **k: None)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.tv = standin.Standin("9", "127.0.0.1", "yes")
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), standin.handler(self.tv))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.port = self.server.server_address[1]

    def test_the_rest_port_says_what_the_tv_keeps(self):
        with urllib.request.urlopen("http://127.0.0.1:%d/api/v2/" % self.port) as answer:
            device = json.load(answer)["device"]
        self.assertEqual((device["developerMode"], device["developerIP"], device["ip"]), ("1", "192.0.2.18", "127.0.0.1"))

    def test_the_rest_port_gives_developer_mode_as_the_tv_started(self):
        boots = iter(["a", "a", "b"])
        kept = iter([{"mode": "0", "address": "0.0.0.0"}, {"mode": "1", "address": "192.0.2.18"}])
        with mock.patch.object(client, "shell", lambda v, c: (next(boots), 0)), mock.patch.object(client, "developer_mode", lambda v: next(kept)):
            seen = [self.tv.device()["device"]["developerIP"] for _ in range(3)]
        self.assertEqual(seen, ["0.0.0.0", "0.0.0.0", "192.0.2.18"])

    def test_samsungs_own_server_is_forwarded_where_the_image_has_it(self):
        asked = []
        with mock.patch.object(client, "shell", lambda v, c: ("", 0)), \
                mock.patch.object(client, "forward", lambda *a: tv.forward(*a)), mock.patch.object(tv, "monitor", lambda link, c: asked.append(c) or ""), mock.patch.object(standin.sys, "stdin", []), \
                mock.patch.object(standin.threading.Event, "wait", lambda self: None):
            standin.serve("5.0", "127.0.0.3", "yes")
        self.assertEqual(asked[1:], ["hostfwd_add tcp:127.0.0.3:8001-10.0.2.15:8001", "hostfwd_remove tcp:127.0.0.3:8001"])

    def connect(self, token=""):
        link = socket.create_connection(("127.0.0.1", self.port), 5)
        name = base64.b64encode(b"Test").decode()
        link.sendall(("GET /api/v2/channels/samsung.remote.control?name=%s&token=%s HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                      "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n" % (name, token, base64.b64encode(os.urandom(16)).decode())).encode())
        reader = link.makefile("rb")
        while reader.readline() not in (b"\r\n", b""):
            pass
        first, size = reader.read(2)
        return link, reader, json.loads(reader.read(size))

    def test_an_allowed_name_gets_a_token_and_its_keys_are_pressed(self):
        link, _, said = self.connect()
        self.assertEqual(said["event"], "ms.channel.connect")
        data = json.dumps({"method": "ms.remote.control", "params": {"Cmd": "Click", "DataOfCmd": "KEY_ENTER", "TypeOfRemote": "SendRemoteKey"}}).encode()
        mask = b"\x01\x02\x03\x04"
        link.sendall(bytes([0x81, 0x80 | len(data)]) + mask + bytes(b ^ mask[n % 4] for n, b in enumerate(data)) + b"\x88\x80" + mask)
        link.close()
        time.sleep(0.3)
        self.assertEqual(self.pressed, ["OK"])
        self.assertIn(said["data"]["token"], self.tv.tokens)

    def test_a_denied_name_is_told_so(self):
        self.tv.allow = "no"
        link, _, said = self.connect()
        link.close()
        self.assertEqual(said["event"], "ms.channel.unauthorized")


class Script(unittest.TestCase):
    def test_run_sh_ends_its_emulator_at_once_and_ends_after_it(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        here = folder.name
        shutil.copy(os.path.join(HERE, "run.sh"), here)
        os.makedirs(here + "/bin")
        for name, text in (("display.sh", "show_display() { sleep 60 & PART=$!; }; hide_display() { kill $PART; }"),
                           ("bin/emulator-x86_64", "#!/bin/bash\ntrap 'sleep 5; exit' TERM\necho $$ > \"$TVS_HOME/up.new\"; mv \"$TVS_HOME/up.new\" \"$TVS_HOME/up\"\nwhile :; do sleep 0.05; done")):
            with open(os.path.join(here, name), "w") as file:
                file.write(text + "\n")
        os.chmod(here + "/bin/emulator-x86_64", 0o755)
        run = subprocess.Popen([here + "/run.sh", here, "0"], env=dict(os.environ, TVS_HOME=here, TVS_PROGRAM=here))
        end = time.time() + 20
        while not os.path.exists(here + "/up") and time.time() < end:
            time.sleep(0.02)
        run.terminate()
        run.wait(2)
        self.assertFalse(os.path.exists("/proc/" + tv.read(here + "/up").strip()))

    def test_run_sh_gives_a_tv_only_a_save_that_was_made_for_who_draws(self):
        for draws, saves, says in (("gpu", ["gpu", "software"], "card"), ("software", ["gpu", "software"], "plain"), ("software", ["gpu"], None), ("gpu", ["software"], None)):
            with self.subTest(draws=draws, saves=saves), tempfile.TemporaryDirectory() as here:
                shutil.copy(os.path.join(HERE, "run.sh"), here)
                os.mkdir(here + "/bin")
                for who in saves:
                    os.mkdir(here + "/saved-1-" + who)
                for name, text in (("display.sh", "show_display() { GRAPHICS=%s; }; hide_display() { :; }" % draws),
                                   ("bin/emulator-x86_64", '#!/bin/bash\ncase "$*" in *tvs_plain*) echo plain;; *) echo card;; esac > "$TVS_HOME/up"; readlink "$TVS_HOME/save" >> "$TVS_HOME/up"')):
                    with open(os.path.join(here, name), "w") as file:
                        file.write(text + "\n")
                os.chmod(here + "/bin/emulator-x86_64", 0o755)
                subprocess.run([here + "/run.sh", here, "0"], env=dict(os.environ, TVS_HOME=here, TVS_PROGRAM=here, TVS_SAVE=here + "/saved-1"), stdout=subprocess.DEVNULL)
                self.assertEqual(tv.read(here + "/up").split(), [says, here + "/saved-1-" + draws] if says else [])

    def test_only_a_tv_that_the_processor_draws_loses_its_smooth_edges(self):
        with tempfile.TemporaryDirectory() as here:
            for plain, level in (("", "4"), ("tvs_plain", "none")):
                with open(here + "/edges.sh", "w") as file:
                    file.write("export DALI_MULTI_SAMPLING_LEVEL=4\nexport DALI_DPI_VERTICAL=72\n")
                line = next(line for line in tv.read(HERE + "/patch-image.sh").splitlines() if "sed" in line and "DALI_MULTI" in line)
                said = subprocess.run(["bash", "-c", 'W=$1; eval "$2"; grep() { [ -n "$PLAIN" ]; }; . "$W/edges.sh"; echo "${DALI_MULTI_SAMPLING_LEVEL-none}"', "-", here, line],
                                      env=dict(os.environ, PLAIN=plain), capture_output=True, text=True)
                self.assertEqual(said.stdout.strip(), level, said.stderr)


class Card(unittest.TestCase):
    """The graphics card that is not used is said, with the command that repairs it."""

    def test_the_library_that_a_program_does_not_find_is_named(self):
        loader = "/x/programs/usr/bin/weston: error while loading shared libraries: libdisplay-info.so.3: cannot open shared object file: No such file"
        def lacks(said):
            return subprocess.run(["bash", "-c", '. "$0/display.sh"; lacks weston "$1" "weston did not start"; echo "$WHY"', HERE, said], capture_output=True, text=True,
                                  env=dict(os.environ, TVS_HOME="/nonexistent")).stdout.strip()
        self.assertIn("needs libdisplay-info.so.3, which this computer does not have", lacks(loader))
        self.assertEqual(lacks("caught signal 11"), "weston did not start")

    def test_the_test_picture_is_drawn_again_only_when_something_changed(self):
        with tempfile.TemporaryDirectory() as here:
            shutil.copy(HERE + "/display.sh", here)
            with open(here + "/gpu-probe.py", "w") as file:
                file.write("import os, sys\nopen(%r, 'a').write('x')\nprint('A card | 3 ms')\nsys.exit(os.environ.get('BROKEN'))\n" % (here + "/drawn"))
            weston = here + "/weston"
            open(weston, "w").close()

            def draws(**more):
                said = subprocess.run(["bash", "-c", '. "$0/display.sh"; card_draws 177 "$1" || echo failed; echo "$WHY"', here, weston], capture_output=True, text=True, env=dict(os.environ, TVS_HOME=here, **more))
                return said.stdout.split("\n")[0], len(tv.read(here + "/drawn"))
            self.assertEqual([draws(), draws()], [("A card", 1)] * 2)
            os.utime(weston, (1, 1))
            self.assertEqual([draws(BROKEN="no display"), draws(BROKEN="no display")], [("failed", 2), ("failed", 3)], "a bad answer is not kept")
            self.assertEqual([draws(), draws(), draws(MESA_LOADER_DRIVER_OVERRIDE="x")], [("A card", 4)] * 2 + [("A card", 5)])
            subprocess.run(["bash", "-c", '. "$0/display.sh"; run_part() { :; }; appears() { :; }; TVS_GRAPHICS=failed show_display 177 "$0/9"', here], capture_output=True, env=dict(os.environ, TVS_HOME=here))
            self.assertEqual(draws(), ("A card", 6), "the emulator ended on the card")

    def test_the_command_fits_the_reason(self):
        with mock.patch.object(tv.shutil, "which", lambda name, **_: name == "apt"), mock.patch.object(tv.glob, "glob", lambda pattern: ["/dev/dri/renderD128"]):
            self.assertEqual(tv.lost_card("software: weston needs libdisplay-info.so.3")[1], "sudo apt install weston xwayland")
            self.assertEqual(tv.lost_card("software: no graphics card that this user may use")[1], "sudo usermod -aG render,video $USER")
            self.assertEqual(tv.lost_card("software: the graphics card failed a test picture: no display"), ("the graphics card failed a test picture: no display", ""))
        for fine in ("gpu: AMD", "software: asked for with TVS_GRAPHICS", ""):
            self.assertEqual(tv.lost_card(fine), ("", ""))


@unittest.skipUnless(shutil.which("Xvfb"), "Xvfb is not installed")
class Display(unittest.TestCase):
    """The hidden display that the processor draws, and the remote on it."""

    def test_the_pointer_reaches_the_remote_and_a_key_without_a_remote_is_not_good(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        number = next(n for n in range(177, 277) if not os.path.exists("/tmp/.X%d-lock" % n))
        shown = subprocess.Popen(["bash", "-c", "trap hide_display EXIT; . %s/display.sh; show_display %d %s; read" % (HERE, number, folder.name)],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=dict(os.environ, TVS_HOME=folder.name, TVS_GRAPHICS="software"))
        self.addCleanup(shown.communicate)
        self.assertIn("software", shown.stdout.readline())
        display = keys.Display(":%d" % number)
        self.assertIn("still starting", display.down(keys.REMOTE["Right"]))
        window = ctypes.c_ulong(display.x.XCreateSimpleWindow(display.d, display.root, 0, 0, 2200, 1300, 0, 0, 0))
        display.x.XMapWindow(display.d, window)
        self.assertEqual([(display.down(at), display.up()) for at in keys.REMOTE.values()], [("ok", "ok")] * len(keys.REMOTE))
        subprocess.run([sys.executable, "-I", HERE + "/keys.py", str(number)], input="down OK\n", capture_output=True, text=True, check=True)
        self.assertFalse(display.pointer()[2], "a key stays down when the view was ended")

    def test_a_display_that_hangs_ends_and_a_good_one_ends_at_once(self):
        for program, least, most in (("trap '' TERM; echo; while :; do sleep 0.1; done", 1.5, 4), ("echo; exec sleep 20", 0, 1)):
            with subprocess.Popen(["bash", "-c", '. %s/display.sh; run_part /dev/stderr bash -c "$1"; read; hide_display; echo gone' % HERE, "-", program],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=dict(os.environ, TVS_HOME="/x")) as shown:
                shown.stderr.readline()  # it runs
                began = time.monotonic()
                shown.stdin.write(b"\n")
                shown.stdin.close()
                self.assertEqual(shown.stdout.readline(), b"gone\n")
                self.assertTrue(least <= time.monotonic() - began < most, time.monotonic() - began)


@unittest.skipUnless(shutil.which("Xvfb"), "Xvfb is not installed")
class Hang(unittest.TestCase):
    def test_a_screen_that_hangs_holds_only_its_own_keys(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        halted, good = [n for n in range(177, 277) if not os.path.exists("/tmp/.X%d-lock" % n)][:2]
        for number in (halted, good):
            shown = subprocess.Popen(["Xvfb", ":%d" % number], stderr=subprocess.DEVNULL)
            self.addCleanup(shown.wait)
            self.addCleanup(shown.kill)
            late = time.monotonic() + 10
            while not os.path.exists("/tmp/.X11-unix/X%d" % number) and time.monotonic() < late:
                time.sleep(0.01)
            if number == halted:
                shown.send_signal(signal.SIGSTOP)
        self.addCleanup(view.Hand.all.clear)
        self.addCleanup(lambda: [(hand.kill(), hand.communicate()) for _, hand in view.Hand.all.values()])
        self.addCleanup(lambda: [timer.cancel() for timer in view.Hand.held.values()])
        with mock.patch.object(view.Hand, "ANSWER_S", 1.5):
            said = []
            hung = threading.Thread(target=lambda: said.append(view.Hand.do(halted, "down Left")))
            hung.start()
            time.sleep(0.2)
            began = time.monotonic()
            self.assertEqual(view.Hand.do(good, "up"), "")
            self.assertTrue(hung.is_alive() and time.monotonic() - began < 1.2)
            hung.join(5)
            self.assertEqual(said, [view.Hand.HANGS])


class View(unittest.TestCase):
    """The page's server, with a "network" on 127.0.0.2."""

    def setUp(self):
        nine = fleet.Tv("9")
        nine.facts.update(state="on", display=77)
        self.enterContext(mock.patch.object(fleet, "tvs", {"9": nine}))
        self.enterContext(mock.patch.object(view.Phone, "where", staticmethod(lambda: "127.0.0.2")))
        self.pressed, self.refused = [], ""
        self.enterContext(mock.patch.object(view.Hand, "do", classmethod(lambda cls, *line: self.pressed.append(line) or self.refused)))
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.enterContext(mock.patch.object(tv, "TVS", folder.name))
        self.enterContext(mock.patch.object(tv, "WORK", folder.name))
        self.enterContext(mock.patch.multiple(view.Here, cookie="ours", port=0))
        which = shutil.which  # a computer without ffmpeg runs these tests too
        self.enterContext(mock.patch.object(view.shutil, "which", lambda name, **more: name if name == "ffmpeg" else which(name, **more)))
        self.assertIsNone(view.Here.on(0))
        self.addCleanup(view.Here.off)
        self.addCleanup(view.Phone.off)
        self.enterContext(mock.patch.multiple(view.Phone, guests={}, open={}, removed=set()))
        self.here = view.Here.server.server_address
        self.cookie = "tvs%d=ours" % self.here[1]

    def test_a_key_that_did_not_arrive_is_answered_with_the_reason(self):
        self.assertEqual(self.ask(self.here, "/press/9/OK", "POST")[0], 204)
        self.refused = "the TV has stopped"
        self.assertEqual(self.ask(self.here, "/press/9/OK", "POST")[::2], (502, b"the TV has stopped"))

    def test_a_file_that_came_in_part_is_not_installed(self):
        with mock.patch.object(fleet, "install", side_effect=AssertionError("it was installed")), socket.create_connection(self.here, 5) as link:
            link.sendall(b"POST /install/9 HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nCookie: %s\r\nContent-Length: 1000\r\n\r\nPK" % (self.here[1], self.cookie.encode()))
            link.shutdown(socket.SHUT_WR)
            self.assertIn(b"only a part of the file came", link.makefile("rb").read())

    def test_a_picture_that_ffmpeg_does_not_make_is_not_an_empty_file(self):
        with mock.patch.object(view.subprocess, "run", lambda *a, **k: mock.Mock(stdout=b"")):
            self.assertEqual(self.ask(self.here, "/picture/9")[0], 502)
        with mock.patch.object(view.subprocess, "run", side_effect=subprocess.TimeoutExpired("ffmpeg", 10)):
            self.assertIn(b"does not answer", self.ask(self.here, "/picture/9")[2])

    def test_a_reader_that_ends_before_its_first_picture_is_replaced(self):
        films = [["bash", "-c", "while printf 'content-length: 3\\r\\n\\r\\nabc'; do sleep 0.05; done"], ["true"]]
        start, rates = subprocess.Popen, []
        with mock.patch.object(view, "screen", lambda display: "one"), mock.patch.object(view.Camera, "STILL", 0.1), \
                mock.patch.object(view.subprocess, "Popen", lambda command, **more: rates.append(command[command.index("-framerate") + 1]) or start(films[len(rates) == 2], **more)):
            camera = view.Camera.use(77, 480, 25)
            for _ in range(100):
                if len(rates) >= 3:
                    break
                time.sleep(0.05)
            camera.leave()
        self.assertEqual(rates[:3], ["25", "8", "8"])

    def test_a_camera_that_cannot_start_ends_the_ones_before_it(self):
        ended, first = [], mock.Mock(leave=lambda: ended.append("first"))
        with mock.patch.object(view.Camera, "use", side_effect=[first, FileNotFoundError(2, "No such file", "ffmpeg")]):
            self.assertEqual(self.ask(self.here, "/feed?77.480.8,77.960.8")[0], 200)
        self.assertEqual(ended, ["first"])

    def test_pictures_end_with_the_screen_that_they_show(self):
        film = ["bash", "-c", "printf 'content-length: 3\\r\\n\\r\\nabc'; exec sleep 60"]
        start, screens = subprocess.Popen, ["first"]
        with mock.patch.object(view, "screen", lambda display: screens[-1]), mock.patch.object(view.subprocess, "Popen", lambda command, **more: start(film, **more)):
            link = http.client.HTTPConnection(*self.here, timeout=10)
            link.request("GET", "/feed?77.480.8", headers={"Cookie": self.cookie})
            answer = link.getresponse()
            self.assertEqual(answer.read(11), struct.pack(">II", 77, 3) + b"abc")
            screens.append("the TV started again")
            self.assertLess(len(answer.read(24)), 24, "the feed goes on, with a sign of life every 2 seconds, and no new picture")
            link.close()

    def ask(self, at, path, method="GET", **headers):
        link = http.client.HTTPConnection(*at, timeout=5)
        if at == self.here:
            headers.setdefault("Cookie", self.cookie)
        link.request(method, path, headers={name.replace("_", "-"): value for name, value in headers.items()})
        answer = link.getresponse()
        body = answer.read()
        link.close()
        return answer.status, answer.headers, body

    def phone(self):
        state = json.loads(self.ask(self.here, "/phone/on", "POST")[2])
        address, key = re.fullmatch(r"http://([\d.:]+)/\?k=([\w-]+)", state["url"]).groups()
        host, port = address.split(":")
        return (host, int(port)), key

    def guest(self, there, key):
        """A device that came in with the key: its cookie."""
        return self.ask(there, "/?k=" + key)[1]["Set-Cookie"].split(";")[0]

    def test_the_pictures_of_a_still_tv_end_at_once_when_it_is_turned_off(self):
        film = ["bash", "-c", "printf 'content-length: 3\\r\\n\\r\\nabc'; exec sleep 60"]
        start = subprocess.Popen
        with mock.patch.object(view, "screen", lambda display: "one"), mock.patch.object(view.subprocess, "Popen", lambda command, **more: start(film, **more)):
            there, key = self.phone()
            link = http.client.HTTPConnection(*there, timeout=10)
            link.request("GET", "/feed?77.480.8", headers={"Cookie": self.guest(there, key)})
            answer = link.getresponse()
            self.assertEqual(answer.read(11), struct.pack(">II", 77, 3) + b"abc")
            began = time.time()
            self.ask(self.here, "/phone/off", "POST")
            self.assertEqual(answer.read(), struct.pack(">II", view.GONE, 0), "the page hears that it is over")
            self.assertLess(time.time() - began, 1)
            link.close()

    def test_who_is_connected_is_an_event_for_this_computer_only(self):
        there, key = self.phone()

        def events(at, **headers):
            link = http.client.HTTPConnection(*at, timeout=5)
            self.addCleanup(link.close)
            link.request("GET", "/events", headers=headers)
            answer = link.getresponse()
            while line := answer.readline():
                if line.startswith(b"data: "):
                    yield json.loads(line[6:])
        ours = events(self.here, Cookie=self.cookie)

        def guests(wanted):
            """The first list of devices like this. The state of the firewall can be told before it; an event comes each second."""
            lists = (told["share"]["guests"] for told in itertools.islice(ours, 20) if "share" in told)
            return next((known for known in lists if wanted(known)), [])
        first = next(ours)
        self.assertEqual(([one["version"] for one in first["tvs"]], first["share"]["guests"], first["far"]), (["9"], [], False))
        cookie = self.guest(there, key)
        self.assertEqual([(guest["name"], guest["here"]) for guest in guests(len)], [("A device", False)])
        theirs = events(there, Cookie=cookie)
        self.assertEqual(sorted(next(theirs)), ["computer", "far", "tvs"])
        self.assertTrue(guests(lambda known: known and known[0]["here"]), "its page is open")
        view.Phone.remove(next(iter(view.Phone.guests.values()))["id"])
        self.assertEqual([told for told in theirs if told.get("tvs") or "gone" in told], [{"gone": "removed"}], "a device that was removed hears that, and no more")

    def test_the_page_of_this_computer_needs_its_key_which_opens_it_once(self):
        address, key = re.fullmatch(r"http://([\d.:]+)(/\?k=[\w-]+)", view.Here.address()).groups()
        self.assertEqual(address, "%s:%d" % self.here)
        for path, method in (("/", "GET"), ("/list", "GET"), ("/events", "GET"), ("/phone", "GET"), ("/press/9/OK", "POST"), ("/install/9", "POST"), ("/phone/on", "POST")):
            self.assertIn(self.ask(self.here, path, method, Cookie="tvs%d=wrong" % self.here[1])[0], (403, 404), path)
        self.assertIn(b"Open it with: tvs view", self.ask(self.here, "/", Cookie="")[2])
        status, headers, _ = self.ask(self.here, key, Cookie="")
        self.assertEqual((status, headers["Location"], headers["Set-Cookie"].split(";")[0]), (303, "/", self.cookie))
        status, headers, _ = self.ask(self.here, "/")
        self.assertEqual((status, headers["Set-Cookie"]), (200, self.cookie + "; HttpOnly; SameSite=Lax; Max-Age=2592000; Path=/"), "a page that stays open for days keeps its keys")
        self.assertEqual(self.ask(self.here, key, Cookie="")[0], 403, "somebody saw the address")
        self.assertEqual(self.ask(self.here, key)[0], 303, "the browser that has the cookie")

    def test_a_service_that_was_killed_lets_the_next_one_go_on(self):
        there, key = self.phone()
        cookie = self.guest(there, key)
        for page in (view.Here, view.Phone):  # what the end of the process does
            page.server.shutdown()
            page.server.server_close()
            page.server = None
        view.Phone.key, view.Phone.guests, view.Here.cookie = "", {}, ""
        with open(tv.TVS + "/view.json") as file:
            text = file.read()
        self.assertNotIn(cookie.split("=")[1], text, "the cookie of a device can be read")
        self.assertEqual(os.stat(tv.TVS + "/view.json").st_mode & 0o777, 0o600)
        view.resume()
        self.assertEqual(self.ask(self.here, "/")[0], 200)
        for _ in range(100):
            if view.Phone.server:
                break
            time.sleep(0.05)
        self.assertEqual(self.ask(view.Phone.server.server_address, "/list", Cookie=cookie.replace(str(there[1]), str(view.Phone.server.server_address[1])))[0], 200)

    def test_another_computer_opens_it_by_this_computers_name(self):
        look_up = socket.getaddrinfo
        names = lambda name, *more: [(0, 0, 0, "", ("127.0.0.2", 0))] if name == "box.local" else look_up(name, *more)
        with mock.patch.object(view.socket, "gethostname", lambda: "Box.home"), mock.patch.object(view.socket, "getaddrinfo", names):
            there, key = self.phone()
        state = json.loads(self.ask(self.here, "/phone")[2])
        self.assertEqual((state["at"], state["numbers"]), ("box.local:%d" % there[1], "127.0.0.2:%d" % there[1]))
        cookie = self.guest(there, key)
        self.assertEqual(self.ask(there, "/list", Cookie=cookie, Host=state["at"])[0], 200)
        self.assertEqual(self.ask(there, "/list", Cookie=cookie, Host="other.local:%d" % there[1])[0], 403)

    def test_it_is_closed_until_somebody_turns_it_on_and_after_it_is_turned_off(self):
        self.assertEqual(json.loads(self.ask(self.here, "/phone")[2])["on"], False)
        there, key = self.phone()
        cookie = self.guest(there, key)
        self.assertEqual(self.ask(there, "/list", Cookie=cookie)[0], 200)
        self.ask(self.here, "/phone/off", "POST")
        with self.assertRaises(OSError):
            self.ask(there, "/list", Cookie=cookie)
        self.assertNotEqual(self.phone()[1], key, "a new key each time")

    def test_connections_that_say_nothing_end_and_leave_places_for_this_computer(self):
        clients = view.Handler.clients
        with mock.patch.object(view.Handler, "timeout", view.Handler.timeout / 10):  # 3 seconds
            there, _ = self.phone()
            silent, began = [socket.create_connection(there, 5) for _ in range(70)], time.monotonic()
            for link in silent:
                self.addCleanup(link.close)
            self.assertEqual(silent[-1].recv(1), b"", "one too many")
            self.assertLess(time.monotonic() - began, 2, "it waited for the time limit")
            self.assertEqual(self.ask(self.here, "/list")[0], 200)
            for link in silent:
                self.assertEqual(link.recv(1), b"")
            self.assertEqual(self.ask(there, "/")[0], 403)
        late = time.monotonic() + 5
        while view.Handler.clients > clients and time.monotonic() < late:
            time.sleep(0.01)
        self.assertEqual(view.Handler.clients, clients)

    def test_the_key_becomes_a_cookie_and_leaves_the_address(self):
        there, key = self.phone()
        status, headers, _ = self.ask(there, "/?k=" + key)
        self.assertEqual((status, headers["Location"]), (303, "/#in"))
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        self.assertEqual(self.ask(there, "/", Cookie=headers["Set-Cookie"].split(";")[0])[0], 200)

    def type_code(self, there, code, **headers):
        link = http.client.HTTPConnection(*there, timeout=5)
        link.request("POST", "/enter", "code=%s\r\n" % code, headers)
        answer = link.getresponse()
        answer.read()
        link.close()
        return answer.status, answer.headers["Set-Cookie"] or ""

    def test_a_computer_comes_in_with_the_six_digits(self):
        there, key = self.phone()
        code = json.loads(self.ask(self.here, "/phone")[2])["code"]
        self.assertRegex(code, r"^\d{6}$")
        status, cookie = self.type_code(there, code)
        self.assertEqual((status, self.ask(there, "/list", Cookie=cookie.split(";")[0])[0]), (303, 200))
        self.assertEqual(self.type_code(there, code)[0], 403, "a code opens it once")
        code = json.loads(self.ask(self.here, "/phone")[2])["code"]
        self.assertEqual(self.type_code(there, code[:3] + " " + code[3:])[0], 303)
        code = json.loads(self.ask(self.here, "/phone")[2])["code"]
        self.assertEqual(self.type_code(there, code, Origin="http://evil.example"), (404, ""))
        self.assertEqual(self.ask(self.here, "/enter", "POST")[0], 404)

    def test_a_length_that_is_no_number_is_refused_before_anything_is_read(self):
        there, _ = self.phone()
        for length in (b"-1", b"abc", b"1e9", b"\xb2"):
            with self.subTest(length), socket.create_connection(there, 5) as link:
                link.sendall(b"POST /enter HTTP/1.1\r\nHost: %s:%d\r\nContent-Length: %s\r\n\r\n1234" % (there[0].encode(), there[1], length))
                self.assertIn(b" 400 ", link.makefile("rb").readline())

    def test_nobody_can_try_every_code(self):
        there, key = self.phone()
        code = json.loads(self.ask(self.here, "/phone")[2])["code"]
        for _ in range(view.Phone.WRONG):
            self.assertEqual(self.type_code(there, "x" if code == "000000" else "000000"), (403, ""))
        self.assertEqual(self.type_code(there, code), (403, ""), "the right code is dead too")
        self.assertIn(b'data-state="locked"', self.ask(there, "/")[2])
        self.assertEqual(self.ask(there, "/typed/3", "POST")[0], 429)
        cookie = self.guest(there, key)
        self.assertEqual(self.ask(there, "/list", Cookie=cookie)[0], 200, "the QR code still opens it")
        self.assertEqual(self.ask(self.here, "/phone/digits", "POST")[0], 204)
        after = json.loads(self.ask(self.here, "/phone")[2])
        self.assertEqual((after["left"], self.type_code(there, after["code"])[0]), (view.Phone.WRONG, 303))
        self.assertEqual(self.ask(there, "/list", Cookie=cookie)[0], 200, "new digits throw nobody out")

    def test_nobody_comes_in_without_the_key(self):
        there, key = self.phone()
        name = "tvs%d=" % there[1]
        for cookie in ("", name, name + "wrong", name + key, "x=" + self.guest(there, key)[len(name):]):
            for method, path in (("GET", "/"), ("GET", "/list"), ("GET", "/events"), ("GET", "/feed?77.480.8"), ("GET", "/phone"), ("GET", "/phone.svg"),
                                 ("POST", "/press/9/OK"), ("POST", "/install/9"), ("POST", "/stop/9"), ("POST", "/instead/9/9"), ("POST", "/open/9"), ("GET", "/last/9")):
                self.assertIn(self.ask(there, path, method, Cookie=cookie)[0], (403, 404), (cookie, path))
        self.assertEqual(self.ask(there, "/?k=wrong")[0], 403)
        self.assertEqual(self.pressed, [])

    def test_a_phone_cannot_read_the_key_or_turn_the_view_on_or_off(self):
        there, key = self.phone()
        cookie = self.guest(there, key)
        for method, path in (("GET", "/phone"), ("GET", "/phone.svg"), ("POST", "/phone/off"), ("POST", "/phone/on"), ("POST", "/phone/remove/x"), ("POST", "/phone/digits"), ("POST", "/phone/name/x")):
            self.assertEqual(self.ask(there, path, method, Cookie=cookie)[0], 404, path)

    def test_one_device_is_removed_and_the_other_stays(self):
        there, key = self.phone()
        phone, computer = self.guest(there, key), self.guest(there, key)
        guests = json.loads(self.ask(self.here, "/phone")[2])["guests"]
        self.assertEqual([guest["name"] for guest in guests], ["A device", "A device"])
        after = json.loads(self.ask(self.here, "/phone/remove/" + guests[0]["id"], "POST")[2])
        self.assertEqual((self.ask(there, "/list", Cookie=phone)[0], self.ask(there, "/list", Cookie=computer)[0]), (403, 200))
        self.assertEqual(self.ask(there, "/?k=" + key)[0], 403, "the link that it had is an old one")
        self.assertEqual(len(after["guests"]), 1)

    def test_a_stranger_can_say_only_how_many_digits_stand_there(self):
        there, _ = self.phone()
        typed = lambda: json.loads(self.ask(self.here, "/phone")[2])["typed"]
        self.assertEqual((self.ask(there, "/typed/4", "POST")[0], typed()), (204, 4))
        for path in ("/typed/7", "/typed/-1", "/typed/12", "/typed/x", "/typed/", "/typed/1/2"):
            self.assertEqual(self.ask(there, path, "POST")[0], 404, path)
        self.assertEqual(self.ask(there, "/typed/5", "POST", Origin="http://evil.example")[0], 404)
        self.assertEqual(self.ask(there, "/typed/5", "POST", Host="evil.example")[0], 404)
        self.assertEqual(self.ask(self.here, "/typed/5", "POST")[0], 404)
        self.assertEqual(typed(), 4)
        answers = [self.ask(there, "/typed/%d" % (n % 7), "POST") for n in range(view.Phone.COUNTS + 5)]
        self.assertEqual({(status, body) for status, _, body in answers}, {(204, b""), (429, b"")})
        self.type_code(there, "x")
        self.assertEqual(typed(), 0)

    def test_a_device_comes_back_for_30_days_while_sharing_is_on(self):
        there, key = self.phone()
        cookie = self.guest(there, key)
        self.ask(self.here, "/phone/off", "POST")
        with open(tv.TVS + "/devices.json") as file:
            self.assertNotIn(cookie.split("=")[1], file.read(), "the cookie of a device can be read")
        self.assertEqual(os.stat(tv.TVS + "/devices.json").st_mode & 0o777, 0o600)
        with mock.patch.object(fleet, "BOOT", "this computer has started again"):
            view.Phone.guests = {}
            view.resume()
        view.Here.cookie = "ours"
        self.assertFalse(view.Phone.key, "it is not on by itself")

        def comes_back():
            there, _ = self.phone()
            self.addCleanup(view.Phone.off)
            status, headers, _ = self.ask(there, "/", Cookie="tvs%d=%s" % (there[1], cookie.split("=")[1]))
            self.ask(self.here, "/phone/off", "POST")
            return status, "Max-Age=2592000" in (headers["Set-Cookie"] or "")
        self.assertEqual(comes_back(), (200, True))
        for guest in view.Phone.guests.values():
            guest["seen"] -= view.Phone.KEEP + 1
        self.assertEqual(comes_back(), (403, False))

    def test_a_device_has_a_name_and_says_which_tv_it_has_open(self):
        there, key = self.phone()
        cookie = self.guest(there, key)
        device = lambda: json.loads(self.ask(self.here, "/phone")[2])["guests"][0]
        for path, status in (("/open/9", 204), ("/open/10", 404), ("/open/../9", 404)):
            self.assertEqual(self.ask(there, path, "POST", Cookie=cookie)[0], status, path)
        self.assertEqual(device()["tv"], "9")
        self.ask(there, "/open/none", "POST", Cookie=cookie)
        view.Phone.call(device()["id"], " <b>Kitchen</b>\n" + "x" * 99)
        self.assertEqual((device()["tv"], device()["name"]), ("", ("<b>Kitchen</b>" + "x" * 99)[:40]))
        view.Phone.call(device()["id"], " \n")
        self.assertEqual(device()["name"][:3], "<b>")

    def test_the_firewall_and_the_wifi_are_named(self):
        said = {"ip": "3: wlan0    inet 192.0.2.18/24 brd x", "--get-zone-of-interface=wlan0": "home", "--get-default-zone": "public", "--query-port=8790/tcp": "no", "nmcli": "no:Other\nyes:Home\\:5G"}
        with mock.patch.object(view, "run", lambda *words: next((said[word] for word in (words[0], words[-1]) if word in said), "")), mock.patch.object(view.shutil, "which", lambda name, **_: name):
            self.assertEqual(view.firewall("192.0.2.18", 8790), {"closed": True, "command": "sudo firewall-cmd --zone=home --add-port=8790/tcp"})
            self.assertEqual(view.wifi(), "Home:5G")

    def test_a_screen_that_nobody_uses_is_read_slowly_until_a_key_comes(self):
        film = ["bash", "-c", "while printf 'content-length: 3\r\n\r\nabc'; do sleep 0.05; done"]
        start, rates = subprocess.Popen, []
        with mock.patch.object(view, "screen", lambda display: "one"), mock.patch.object(view.Camera, "STILL", 0.2), \
                mock.patch.object(view.subprocess, "Popen", lambda command, **more: rates.append(command[command.index("-framerate") + 1]) or start(film, **more)):
            link = http.client.HTTPConnection(*self.here, timeout=10)
            link.request("GET", "/feed?77.480.25", headers={"Cookie": self.cookie})
            answer = link.getresponse()
            self.assertEqual(answer.read(11), struct.pack(">II", 77, 3) + b"abc")
            for wanted in (["25", "8"], ["25", "8", "25"], ["25", "8", "25", "8"]):
                for _ in range(60):
                    if rates == wanted:
                        break
                    time.sleep(0.05)
                self.assertEqual(rates, wanted)
                self.ask(self.here, "/press/9/OK", "POST")
            link.close()

    def test_another_web_page_cannot_use_it(self):
        there, key = self.phone()
        name = "%s:%d" % there
        cookie = self.guest(there, key)
        self.assertEqual(self.ask(there, "/press/9/OK", "POST", Cookie=cookie, Origin="http://" + name)[0], 204)
        for headers in (dict(Origin="http://evil.example"), dict(Host="evil.example:%d" % there[1])):
            self.assertEqual(self.ask(there, "/press/9/OK", "POST", Cookie=cookie, **headers)[0], 404)
            self.assertEqual(self.ask(self.here, "/press/9/OK", "POST", **headers)[0], 404)
            self.assertEqual(self.ask(self.here, "/phone/on", "POST", **headers)[0], 404)
        self.assertEqual(len(self.pressed), 1)

    def test_a_computer_without_a_router_or_a_network_does_not_open_it(self):
        for address, why in (("8.8.8.8", "internet directly"), (None, "no network")):
            with mock.patch.object(view.Phone, "where", staticmethod(lambda a=address: a)):
                state = json.loads(self.ask(self.here, "/phone/on", "POST")[2])
            self.assertFalse(state["on"])
            self.assertIn(why, state["why"])

    def test_the_qr_code_is_the_one_a_reader_read(self):
        code = str(qr.matrix("http://192.0.2.10:8790/?k=example"))  # checked with jsQR on 19 December 2026
        self.assertEqual(hashlib.sha256(code.encode()).hexdigest()[:16], "5762fb06f7c23c81")


class FakeTv(threading.Thread):
    """The developer port of a TV with one open app, as far as devtools.py needs it: the adb protocol, /json and a page."""

    def __init__(self):
        super().__init__(daemon=True)
        self.server, self.asked = socket.create_server(("127.0.0.1", 0)), []
        self.port = self.server.getsockname()[1]
        self.start()

    def run(self):
        while True:
            try:
                client = self.server.accept()[0]
            except OSError:
                return
            threading.Thread(target=self.serve, args=(client,), daemon=True).start()

    def serve(self, client):
        came, kinds = {}, {}

        def say(kind, stream, data=b""):
            for at in range(0, max(len(data), 1), 4096):
                client.sendall(devtools.packet(kind, stream, stream, data[at:at + 4096]))
        try:
            while True:
                head = devtools.exactly(client.recv, 24)
                kind, (stream, _, size) = head[:4], struct.unpack("<3I", head[4:16])
                data = devtools.exactly(client.recv, size)
                if kind == b"CNXN":
                    say(b"CNXN", 0, b"device::\0")
                elif kind == b"OPEN":
                    came[stream], kinds[stream] = b"", data.rstrip(b"\0").decode()
                    say(b"OKAY", stream)
                    if kinds[stream].startswith("shell:"):
                        self.asked.append(kinds[stream])
                        say(b"WRTE", stream, b"Failed open device: No such file or directory\r\n")
                        say(b"WRTE", stream, b"... successfully launched pid = 7 with debug 1 port: 4711\r\n")
                        say(b"CLSE", stream)
                elif kind == b"WRTE":
                    say(b"OKAY", stream)
                    came[stream] = self.answer(came[stream] + data, lambda out, stream=stream: say(b"WRTE", stream, out))
        except OSError:
            client.close()

    def answer(self, data, send):
        if data.startswith(b"GET ") and data.endswith(b"\r\n\r\n"):
            if b"Upgrade: websocket" in data:
                send(b"HTTP/1.1 101 Switching\r\n\r\n")
            else:
                pages = json.dumps([{"type": "page", "webSocketDebuggerUrl": "ws://127.0.0.1:4711/devtools/page/1"}]).encode()
                send(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(pages) + pages)
            return b""
        if len(data) < 2 or data.startswith(b"GET "):
            return data
        size, at = data[1] & 127, 2
        if size == 126:
            size, at = struct.unpack(">H", data[2:4])[0], 4
        if len(data) < at + 4 + size:
            return data
        ask = json.loads(bytes(b ^ data[at + n % 4] for n, b in enumerate(data[at + 4:at + 4 + size])))
        self.asked.append(ask["params"]["expression"])
        said = json.dumps({"ok": "x" * 70000}) if "returnByValue" in ask["params"] else None
        out = json.dumps({"id": ask["id"], "result": {"result": {"value": said}}}).encode()
        note = json.dumps({"method": "Runtime.somethingElse"}).encode()
        send(bytes([0x81, len(note)]) + note)  # an event in between is not the answer
        send((bytes([0x81, 126]) + struct.pack(">H", len(out)) if len(out) < 65536 else bytes([0x81, 127]) + struct.pack(">Q", len(out))) + out if len(out) > 125 else bytes([0x81, len(out)]) + out)
        return data[at + 4 + size:]


class DevTools(unittest.TestCase):
    def setUp(self):
        self.tv = FakeTv()
        self.addCleanup(self.tv.server.close)

    def test_an_app_opens_with_devtools(self):
        self.assertEqual(devtools.start(self.tv.port, "9", "Abcdefghij.App"), 4711)
        self.assertEqual(devtools.start(self.tv.port, "3.0", "Abcdefghij.App"), 4711)
        self.assertEqual(self.tv.asked, ["shell:0 debug Abcdefghij.App", "shell:0 debug Abcdefghij.App 0"], "Tizen 3.0 wants a time")

    def test_a_tv_that_has_just_started_is_asked_again(self):
        said = [b"... launch failed", b"... port: 4711\n"]
        with mock.patch.object(devtools, "launch", lambda *_: said.pop(0)), mock.patch.object(devtools.time, "sleep"):
            self.assertEqual(devtools.start(0, "8", "Abcdefghij.App"), 4711)

    def test_an_expression_gives_its_value_also_a_long_one(self):
        with devtools.Developer(self.tv.port) as tv:
            self.assertEqual(devtools.Page(tv, 4711).evaluate("long('\\'\"')"), "x" * 70000)
        self.assertIn(json.dumps("long('\\'\"')"), self.tv.asked[0])

    def test_a_closed_connection_leaves_the_tv_free_for_the_next(self):
        with devtools.Developer(self.tv.port) as tv:
            listener = tv.listener
        listener.join(5)
        self.assertFalse(listener.is_alive(), "the TV takes one client at a time, and still has this one")

    def test_chrome_reaches_the_app_through_a_port_of_this_computer(self):
        with devtools.Developer(self.tv.port) as tv:
            server = devtools.forward(tv, 4711)
            with urllib.request.urlopen("http://127.0.0.1:%d/json" % server.getsockname()[1], timeout=5) as answer:
                self.assertEqual(json.load(answer)[0]["type"], "page")
            server.close()


class Check(unittest.TestCase):
    def test_black_counts_from_the_first_other_picture_before_and_after_the_app(self):
        seen = [(0.05, "black"), (1, "white"), (1.25, "app"), (3, "black"), (3.5, "app"), (9, "end")]
        self.assertEqual(check.read(seen, "black"), {"first": 1.25, "black": [0, 0.5], "white": [0.25, 0]})
        self.assertEqual(check.read([(0.05, "tv"), (1, "black"), (1.5, "tv"), (30, "end")], "tv"), {"first": None, "black": [0.5, 0], "white": [0, 0]})

    def test_a_black_screen_with_the_tvs_sign_for_no_sound_is_black(self):
        black, sign = bytes(check.W * check.H * 3), b"\xff" * 600
        self.assertEqual(check.kind(sign + black[600:], black), "black")
        self.assertEqual(check.kind(b"\x40" * len(black), black), "app")
        self.assertEqual(check.kind(b"\xff" * len(black), black), "white")

    def test_a_failed_start_is_named_from_what_the_tv_says(self):
        log = "[ 1.0] yagl: 10 closed\n[ 1.1] tvs-crash 4260 4 Chrome_InProcRe\n"
        self.assertEqual(check.crashes(log), [("SIGILL", 4260, "Chrome_InProcRe")])
        good = {"pid": 4260, "alive": True, "first": 1.2, "crashes": [], "dumps": [], "answer": ""}
        self.assertIsNone(check.blame(good))
        self.assertIsNone(check.blame(dict(good, crashes=[("SIGABRT", 9, "other")])), "another program's crash is not this start's")
        self.assertEqual(check.blame(dict(good, alive=False))[0], "app")
        self.assertEqual(check.blame(dict(good, alive=False, crashes=check.crashes(log)))[0], "TV")
        self.assertEqual(check.blame(dict(good, was=77, crashes=[("SIGTRAP", 77, "Abc.App")]))[0], "TV")
        self.assertEqual(check.blame(dict(good, first=None))[0], "app")
        self.assertEqual(check.blame(dict(good, first=None, dumps=["home_1_2"]))[0], "TV")
        self.assertEqual(check.blame(dict(good, pid=None))[0], "TV")
        self.assertEqual(check.blame(dict(good, tool="the TV did not answer in 60 seconds"))[0], "tool")

    def test_a_crash_is_read_after_the_mark_of_its_start_and_a_lost_mark_is_not_no_crash(self):
        log = "[ 1.0] tvs-crash 1 11 old\n[ 2.0] tvs-mark-ab\n[ 3.0] tvs-crash 2 5 new\n"
        self.assertEqual(check.crashes(check.since(log, "tvs-mark-ab")), [("SIGTRAP", 2, "new")])
        self.assertIsNone(check.since("[ 9.0] the ring has gone on\n", "tvs-mark-ab"))

    def test_a_return_without_home_is_never_good(self):
        good = {"pid": 7, "was": 7, "alive": True, "first": None, "crashes": [], "dumps": [], "answer": "", "home": False}
        self.assertEqual(check.blame(good)[0], "TV")
        line = check.line({"version": "4.0", "starts": [dict(good, home=True, first=1.0, dark=True)], "returns": [], "no_home": True})
        self.assertIn("1 starts: 1 good", line)
        self.assertIn("returns not tested: Home does not take the screen on this TV", line)

    def test_three_returns_without_home_end_the_returns(self):
        kept, asked = (check.one, check.client.shell, check.client.close), []
        def one(version, app, back, watch, folder):
            asked.append(back)
            return {"alive": True, "first": 1.0, "home": False, "who": "TV", "why": "Home did not take the screen"} if back else {"alive": True, "first": 1.0}
        check.one, check.client.shell, check.client.close = one, lambda *a, **k: ("", 0), lambda *a: None
        try:
            result = check.check("6.0", "Abc.App", 5, 8, "/nonexistent")
        finally:
            check.one, check.client.shell, check.client.close = kept
        self.assertEqual(asked.count(True), 3)
        self.assertEqual((len(result["starts"]), result["returns"], result["no_home"]), (5, [], True))

    def test_home_that_takes_the_keys_and_leaves_the_apps_picture_is_no_return(self):
        kept = (check.still, check.in_front, check.client.press)
        pictures = iter([b"\x40" * 600, b"\x40" * 600, b"\x40" * 600, b"\xc0" * 600])
        check.still, check.in_front, check.client.press = lambda display: next(pictures), lambda version, pid: False, lambda *a, **k: None
        try:
            self.assertFalse(check.left("6.0", 77, 7))  # the picture after Home is the app's
            self.assertTrue(check.left("9", 77, 7))  # Home covers it
        finally:
            check.still, check.in_front, check.client.press = kept

    def test_home_that_comes_minutes_late_is_waited_for(self):
        clock, pictures = [0], iter([b"\x40" * 600, b"\xc0" * 600])
        with mock.patch.object(check, "still", lambda display: next(pictures)), mock.patch.object(check.client, "press"), \
                mock.patch.object(check, "in_front", lambda version, pid: clock[0] < 120), \
                mock.patch.object(check.time, "monotonic", lambda: clock[0]), mock.patch.object(check.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s)):
            self.assertTrue(check.left("6.5", 77, 7))
        self.assertLess(clock[0], 121)  # and not longer than it takes

    def test_a_film_that_the_tv_claims_and_does_not_play_is_told_apart(self):
        films = [{"film": "MP4 H.264", "says": True, "plays": True, "why": ""}, {"film": "adaptive AV1", "says": True, "plays": False, "why": "error 4"},
                 {"film": "adaptive VP9", "says": False, "plays": False, "why": "unsupported"}]
        line = check.video_line({"version": "9", "films": films})
        self.assertIn("MP4 H.264: plays", line)
        self.assertIn("adaptive AV1: says yes, does not play (error 4)", line)
        self.assertIn("adaptive VP9: refused (unsupported)", line)
        self.assertIn("tool: no answer", check.video_line({"version": "9", "tool": "no answer"}))
        self.assertIn("a video plays", check.video_line({"version": "9", "site": "a video plays (1920x1080) 30 s after the app opened"}))
        page = tv.read(HERE + "/video.html")
        self.assertEqual(sorted(check.FILMS), sorted(re.findall(r'"([a-z0-9-]+\.(?:mp4|webm))"', page)))

    def test_a_tv_that_stops_ends_its_own_starts_only_and_all_that_was_seen_is_said(self):
        runs, left = [], {"9": 2, "10": 99}

        def press(version, *_):
            left[version] -= 1
            if left[version] < 0:
                raise images.Problem("Tizen %s stopped\n       Start it: tvs start %s" % (version, version))

        def shell(version, command, seconds=60):
            return ("result : launched pid = 7" if "app_launcher -s" in command else "", 0)
        command = importlib.machinery.SourceFileLoader("tvs", HERE + "/tvs").load_module()
        up = {version: {"display": 77, "state": "on"} for version in left}
        with tempfile.TemporaryDirectory() as here, mock.patch.multiple(client, press=press, shell=shell, close=lambda version, app: press(version), running=lambda: up), \
                mock.patch.object(check, "still", lambda display: b""), mock.patch.object(check, "dark", lambda *_: False), \
                mock.patch.object(check, "Screen", side_effect=OSError("no picture")), mock.patch.object(command, "targets", lambda given: up), mock.patch("builtins.print", runs.append), \
                self.assertRaises(SystemExit) as ended:
            command.check_app(mock.Mock(app="A.App", video=False, version=[], starts=3, watch=0, folder=here, json=True))
        nine, ten = json.loads(runs[0])
        self.assertEqual((len(nine["starts"]), nine["starts"][-1]["why"], len(ten["starts"]), ended.exception.code), (3, "Tizen 9 stopped", 3, 1))

    def test_a_website_in_a_frame_of_the_app_is_told_no_to_av1_and_its_video_is_found(self):
        page = """const site = (videos) => ({ document: { body: {}, querySelectorAll: () => videos }, frames: [], navigator: {},
          MediaSource: { isTypeSupported: () => true }, HTMLMediaElement: class { canPlayType() { return "probably" } } });
        const frame = site([{ currentTime: 3, videoWidth: 1920, videoHeight: 1080, paused: false }]);
        const other = { get document() { throw new Error("another origin") } };
        globalThis.window = Object.assign(site([]), { frames: [other, frame] });
        eval(process.argv[1]); eval(process.argv[1]);
        const says = (type) => [frame.MediaSource.isTypeSupported(type), new frame.HTMLMediaElement().canPlayType(type)];
        console.log(JSON.stringify([says("video/mp4; codecs=av01.0.08M.08"), says("video/webm; codecs=vp9"), JSON.parse(eval(process.argv[2]))]))"""
        said = subprocess.run(["node", "-e", page, check.NO_AV1, check.PLAYING], capture_output=True, text=True)
        self.assertEqual(json.loads(said.stdout or "null"), [[False, ""], [True, "probably"], {"plays": "1920x1080"}], said.stderr)


class Computer(unittest.TestCase):
    """tvs setup: a wrong command here runs as root on somebody's computer."""

    def packages(self, manager, missing=(), broken=(), lost=(), fixed=None):
        with mock.patch.object(computer.shutil, "which", lambda name, path=None: name == manager and "/usr/bin/" + name or None), \
                mock.patch.object(computer, "programs", lambda: (list(missing), list(broken))), mock.patch.object(computer, "libraries", lambda: list(lost)), \
                mock.patch.object(computer, "system", lambda: ("A Linux", fixed)):
            return computer.packages()

    def test_what_is_installed(self):
        found = self.packages("apt", ["ffmpeg"], lost=["libSDL-1.2.so.0"])
        self.assertEqual([command[2:4] for command in found.commands], [["apt", "update"], ["apt", "install"]])
        self.assertIn("libsdl1.2debian", found.commands[1])
        self.assertTrue(found.stops)
        self.assertEqual(self.packages("zypper", ["weston"]).commands, [["zypper", "install", "-y", "weston", "xwayland"]])
        found = self.packages("dnf")
        self.assertEqual((found.commands, found.stops), ([], False))

    def test_a_program_that_does_not_run_is_installed_again_and_weston_stops_no_start(self):
        found = self.packages("dnf", broken=["weston"])
        self.assertEqual((found.commands, found.stops), ([["dnf", "reinstall", "-y", "weston", "xorg-x11-server-Xwayland"]], False))

    def test_a_system_that_cannot_be_changed_gets_a_box_and_no_command(self):
        found = self.packages("dnf", ["Xvfb"], fixed="its system folder cannot be changed")
        self.assertEqual((found.commands, found.stops), ([], True))
        self.assertIn("create", found.said)

    def test_the_right_to_use_kvm(self):
        me = computer.pwd.getpwuid(os.getuid()).pw_name

        def join(number, members, mode=0o660):
            with mock.patch.object(computer.os, "stat", lambda path: mock.Mock(st_gid=number, st_mode=mode)), mock.patch.object(computer, "in_container", lambda: False), \
                    mock.patch.object(computer.grp, "getgrgid", lambda _: mock.Mock(gr_name="kvm", gr_mem=members)):
                return computer.join("/dev/kvm", "virtualisation")
        self.assertEqual(join(36, []).commands, [["usermod", "-aG", "kvm", me]])
        self.assertIn("log out", join(36, [me]).said)
        self.assertNotIn("root", sum(join(0, []).commands, []))  # nobody joins the group root

    def test_a_device_whose_group_has_no_name_stops_no_setup(self):
        with mock.patch.object(computer.os.path, "exists", lambda path: True), mock.patch.object(computer.os, "access", lambda *_: False), \
                mock.patch.object(computer.os, "stat"), mock.patch.object(computer.grp, "getgrgid", side_effect=KeyError()), mock.patch.object(computer.os, "execvp") as again:
            computer.with_new_groups()
        again.assert_not_called()

    def test_nothing_runs_without_a_yes(self):
        found = computer.Finding("programs", "missing: weston", commands=[["false"]])
        with mock.patch.object(computer.subprocess, "run") as run, mock.patch.object(computer.sys, "stdin", io.StringIO()), mock.patch("builtins.print"), \
                mock.patch.object(computer.shutil, "which", lambda name, path=None: name):
            self.assertRaises(images.Problem, computer.repair, [found], False)
        run.assert_not_called()


class Commands(unittest.TestCase):
    def test_every_command_explains_itself(self):
        def run(*words):
            return subprocess.run([HERE + "/tvs", *words], capture_output=True, text=True, env=dict(os.environ, TVS_HOME="/nonexistent"))
        for command in re.findall(r"^    (\w+) ", run("--help").stdout, re.M):
            self.assertEqual(run(command, "--help").returncode, 0, command)
        wrong = run("start", "11")
        self.assertEqual((wrong.returncode, "there is no Tizen 11" in wrong.stderr), (1, True))
        wrong = run("strat", "9")
        self.assertEqual((wrong.returncode, "Did you mean: tvs start" in wrong.stderr), (1, True))
        self.assertEqual(run("help").returncode, 0)

    def test_a_restart_without_a_tv_or_with_two_says_what_to_type(self):
        command = importlib.machinery.SourceFileLoader("tvs", HERE + "/tvs").load_module()
        for on, words in (((), "no TV is running\n.*tvs start 9"), (("9", "10"), "which TV\\? Running: 9, 10\n.*Add the version, or: all")):
            told = {"tvs": [{"version": v, "state": "on" if v in on else "off"} for v in images.YEARS]}
            with self.subTest(on=on), mock.patch.object(client, "get", lambda path: told), self.assertRaisesRegex(images.Problem, words):
                command.restart(argparse.Namespace(version=[]))

    def test_a_kept_tv_that_is_not_there_or_not_the_one_that_runs_is_said_before_anything_starts(self):
        command = importlib.machinery.SourceFileLoader("tvs", HERE + "/tvs").load_module()
        for kept, state, words in ((["a", "b"], "off", "has no kept TV one\n.*Kept: a, b"), ([], "off", "has no kept TV one\n.*tvs keep 9 one"), (["one"], "on", "runs already, and not from one\n.*tvs stop 9")):
            told = {"tvs": [{"version": "9", "state": state, "kept": kept, "source": None}]}
            with self.subTest(words), mock.patch.multiple(client, get=lambda path: told, post=lambda path: self.fail(path)), self.assertRaisesRegex(images.Problem, words):
                command.start(argparse.Namespace(version=["9"], source="one", live_tv=False, accept_licence=False))
        with mock.patch.object(client, "get", lambda path: {"tvs": [{"version": "9", "state": "on"}]}), self.assertRaisesRegex(images.Problem, "A b is no name for a TV"):
            command.keep(argparse.Namespace(version="9", name="A b", replace=False))

    def test_two_pictures_of_one_second_are_two_files(self):
        command = importlib.machinery.SourceFileLoader("tvs", HERE + "/tvs").load_module()
        with tempfile.TemporaryDirectory() as here, mock.patch.object(client, "ask", lambda *_: (200, io.BytesIO(b"png"))):
            self.assertEqual([os.path.basename(command.picture("9", here, 960, "now")) for _ in range(3)], ["tizen-9-now.png", "tizen-9-now-2.png", "tizen-9-now-3.png"])

    def test_a_failed_program_and_a_missing_file_are_said_without_a_path(self):
        failed = subprocess.CalledProcessError(1, ["/usr/bin/cp", "--reflink=auto", "a", "b"])
        with mock.patch.object(images, "free_disk", lambda: 50000):
            self.assertEqual(images.in_words(failed), "cp ended with code 1")
            self.assertIn("this computer does not have ffmpeg", images.in_words(FileNotFoundError(2, "No such file or directory", "ffmpeg")))
            self.assertEqual(images.in_words(FileNotFoundError(2, "No such file or directory", "/x/root.sock")), "No such file or directory")
        with mock.patch.object(images, "free_disk", lambda: 200):
            self.assertIn("the disk is nearly full: 200 MB are free", images.in_words(failed))

    def test_the_scripts_have_no_syntax_error(self):
        for name in ("run.sh", "display.sh", "patch-image.sh", "guest-agent.sh", "settle.sh"):
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(HERE, name)]).returncode, 0, name)


if __name__ == "__main__":
    # A run that is ended from outside finishes its test, which stops its service and removes its folder
    for ended in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(ended, lambda *_: signal.raise_signal(signal.SIGINT))
    unittest.main(catchbreak=True)
