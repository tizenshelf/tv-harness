"""The TVs of this home: the state of each, the one job that changes it, and what the clients are told.

A state is one of off, downloading, preparing, starting, on, halted, stopping, failed, ended. It comes with a reason or a step, as a
code with numbers: the words are the client's. What can be seen wins over what was written: a TV's process, and its file "ready".
The rest is written at each change, beside the TV's folder, for the program that comes after this one."""
import json, os, select, threading, time
from typing import Any, Optional

import images, tv
from client import UNDER_WAY

SEEN = ("pid", "display", "port", "graphics", "lost_card", "repair")
changed = threading.Condition()  # guards all that is below, and wakes who waits for news
number = 0  # of the last change
starts: list[str] = []  # the versions whose start is not over, in their order
BOOT = tv.read("/proc/sys/kernel/random/boot_id").strip()


def keep(name: str, data: dict[str, Any]) -> None:
    """Writes a small file for the next service. It is the owner's alone, and old when this computer has started again."""
    path = os.path.join(tv.TVS, name + ".json")
    try:
        os.makedirs(tv.TVS, exist_ok=True)
        with os.fdopen(os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
            json.dump(dict(data, boot=BOOT), file)
        os.replace(path + ".new", path)
    except OSError:
        pass  # a full disk: the TVs go on, and only a new service would not know this


def kept(name: str) -> dict[str, Any]:
    try:
        data = json.loads(tv.read(os.path.join(tv.TVS, name + ".json")))
        return data if data["boot"] == BOOT else {}
    except (ValueError, KeyError):
        return {}


def tell() -> int:
    """Wakes who waits for news. The caller holds `changed`. Returns the number of this change."""
    global number
    number += 1
    changed.notify_all()
    return number


class Tv:
    def __init__(self, version: str) -> None:
        was = kept(version)
        self.version, self.number, self.watched = version, 0, None
        self.job: Optional[threading.Thread] = None  # what changes the state now
        self.facts: dict[str, Any] = dict({"state": "off", "reason": None, "step": None, "since": time.time()}, **was, app=None, picture=False, downloaded=False, **dict.fromkeys(SEEN))
        self.facts.pop("boot", None)

    def set(self, **facts: Any) -> None:
        with changed:
            now = dict(self.facts, **facts)
            if now == self.facts:
                return
            if now["state"] != self.facts["state"]:
                now["since"] = time.time()
            told, self.facts, self.number = self.facts, now, tell()
            if (now["state"], now["reason"]) != (told["state"], told["reason"]):
                keep(self.version, {name: now[name] for name in ("state", "reason", "since")})

    def shown(self) -> dict[str, Any]:
        """As a client gets it: seconds in this state, and not a time of this computer's clock."""
        shown = dict(self.facts, version=self.version, year=images.YEARS[self.version], age=max(0, round(time.time() - self.facts["since"], 1)))
        del shown["since"]
        return shown

    # ---- what can be seen
    def see(self, t: Optional[dict[str, Any]], halted: bool, downloaded: bool) -> None:
        """t: what running() says of this TV. The caller holds `changed`."""
        state, why = self.facts["state"], self.facts["reason"]
        if self.job:
            pass  # the job says it
        elif t and t["ready"]:
            state, why = ("halted", {"code": "no-disk"}) if halted else ("on", None)
        elif t:
            state, why = ("starting", None) if tv.start_lock(self.version).held() else ("failed", {"code": "not-finished"})
        elif state in ("on", "halted"):  # a stop takes "ready" away, a crash does not
            state, why = ("ended", {"code": "by-itself"}) if os.path.exists(tv.folder(self.version) + "/ready") else ("off", None)
            if state == "ended":
                threading.Thread(target=self.look_why, daemon=True).start()
        elif state in UNDER_WAY:
            state, why = "failed", {"code": "not-finished"}
        elif state == "stopping":
            state, why = "off", None
        seen = dict(t, **dict(zip(("lost_card", "repair"), tv.lost_card(t["graphics"])))) if t else {}
        if not t:
            self.set(picture=False, app=None)
        self.set(state=state, reason=why, downloaded=downloaded, **{name: seen.get(name) for name in SEEN})
        if t and t["pid"] != self.watched:
            self.watched = t["pid"]
            threading.Thread(target=self.watch, args=(t["pid"],), daemon=True).start()

    def look_why(self) -> None:
        full = tv.memory_was_full(self.version)
        with changed:
            if full and self.facts["state"] == "ended":
                self.set(reason={"code": "memory"})

    def watch(self, pid: int) -> None:
        """Hears at once of the end of an emulator, whoever started it."""
        try:
            process, end = os.pidfd_open(pid), select.poll()
            end.register(process, select.POLLIN)
            end.poll()
            os.close(process)
        except OSError:
            pass  # it has ended already
        look()

    # ---- jobs
    def begin(self, state: str, work: Any, *more: Any) -> None:
        """The caller holds `changed`."""
        self.job = threading.Thread(target=work, args=(self.job, *more), daemon=True)
        self.set(state=state, reason=None, step=None)
        self.job.start()

    def end(self, state: str, why: Optional[dict[str, Any]] = None) -> None:
        with changed:
            if self.job is threading.current_thread():  # else a stop came, and says how it ends
                self.job = None
                self.set(state=state, reason=why, step=None)
        look()

    def start(self, graphics: str = "auto", live_tv: bool = False) -> bool:
        """False: it is on, or somebody starts it already."""
        with changed:
            if self.facts["state"] in (*UNDER_WAY, "on", "halted"):
                return False
            starts.append(self.version)
            self.begin("starting", self.starting, graphics, live_tv)
            return True

    def say(self, state: str, **step: Any) -> None:
        """The job tells its next step here, and ends here when a stop came."""
        with changed:
            if self.job is not threading.current_thread():
                raise images.Refused("stopped")
            self.set(state=state, step=step)

    def starting(self, before: Optional[threading.Thread], graphics: str, live_tv: bool) -> None:
        try:
            if before:
                before.join()
            with changed:  # who came first has the memory that it will take
                before_me = starts[:starts.index(self.version)]
            tv.check_computer(len(before_me) + 1, sum(map(tv.memory_of, before_me)))
            tv.start(self.version, self.say, graphics, live_tv)
        except Exception as error:  # a person must read about each of them
            return self.end("failed", images.reason(error))
        finally:
            with changed:
                starts.remove(self.version)
        self.end("on")

    def stop(self) -> None:
        """Also a TV that is off: its failed start, or that it ended by itself, is said until somebody closes it."""
        with changed:
            if self.facts["state"] != "stopping":
                self.begin("stopping", self.stopping)

    def stopping(self, before: Optional[threading.Thread]) -> None:
        try:
            tv.stop(self.version)
            while before and before.is_alive():  # a start that was on its way to the emulator
                before.join(0.2)
                tv.stop(self.version)
        except Exception as error:
            return self.end("failed", images.reason(error))
        self.end("off")

    def get(self) -> None:
        """Downloads and prepares a version, for a later start."""
        with changed:
            if self.facts["state"] not in (*UNDER_WAY, "on", "halted"):
                self.begin("downloading", self.getting)

    def getting(self, before: Optional[threading.Thread]) -> None:
        try:
            if before:
                before.join()
            images.prepare(self.version, self.say)
        except Exception as error:
            return self.end("failed", images.reason(error))
        self.end("off")

    def installed(self, problem: Optional[str]) -> None:
        """How an install ended is said for a while."""
        app = {"code": "failed", "text": problem} if problem else {"code": "installed"}
        self.set(app=app)
        gone = threading.Timer(30 if problem else 4, lambda: self.facts["app"] is app and self.set(app=None))
        gone.daemon = True
        gone.start()


def install(app: str, versions: list[str], replace: bool = False, launch: bool = True) -> tuple[str, dict[str, Optional[str]]]:
    """tv.install, which every client sees."""
    problems: dict[str, Optional[str]] = {}
    for version in versions:
        tvs[version].set(app={"code": "installing"})
    try:
        ident, problems = tv.install(app, versions, replace, launch)
        return ident, problems
    except Exception as error:
        problems = dict.fromkeys(versions, images.in_words(error))
        raise
    finally:
        for version, problem in problems.items():
            tvs[version].installed(problem)


def look() -> None:
    """Sets each TV to what can be seen of it now."""
    with looking:
        before = {one: one.number for one in tvs.values()}
        up, low = tv.running(), images.free_disk() < images.LOW_DISK_MB
        for one, was in before.items():
            t = up.get(one.version)
            # QEMU halts a TV that writes when the disk is full, and it goes on when it is asked and there is space
            halted = bool(t and t["ready"]) and (low or one.facts["state"] == "halted") and tv.halted(one.version) == "full"
            downloaded = images.have(one.version)
            with changed:
                if one.number == was:  # else what we saw is old: a job began or ended
                    one.see(t, halted, downloaded)


slept = 0.0  # how long this computer has slept since its start, when the clocks of the TVs were last set


def wake() -> None:
    """A TV's clock stands still while this computer sleeps, and a website refuses an old clock."""
    global slept
    now = time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()
    if now - slept > 1:
        slept = now
        for one in tvs.values():
            if one.facts["state"] == "on":
                threading.Thread(target=tv.set_clock, args=(one.version,), daemon=True).start()


def busy() -> str:
    """What the service does now, in words, or "". It is not replaced meanwhile."""
    for one in tvs.values():
        if one.job or (one.facts["app"] or {}).get("code") == "installing":
            return "Tizen %s (%s)" % (one.version, one.facts["state"] if one.job else "installing")
    return ""


def news(seen: int, seconds: float) -> tuple[int, list[dict[str, Any]]]:
    """The TVs that changed since the change `seen`, and the number of the last change. Waits so long for one."""
    with changed:
        changed.wait_for(lambda: number > seen, seconds)
        return number, [one.shown() for one in tvs.values() if one.number > seen]


looking = threading.Lock()
tvs: dict[str, Tv] = {version: Tv(version) for version in images.YEARS}
