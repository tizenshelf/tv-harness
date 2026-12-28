"""The TVs of this home: the state of each, the one job that changes it, and what the clients are told.

A state is one of off, downloading, preparing, starting, on, halted, stopping, failed, ended. It comes with a reason or a step, as a
code with numbers: the words are the client's. What can be seen wins over what was written: a TV's process, and its file "ready".
The rest is written at each change, beside the TV's folder, for the program that comes after this one."""
import json, os, select, statistics, threading, time
from typing import Any, Optional

import images, tv
from client import UNDER_WAY

SEEN = ("pid", "display", "port", "graphics", "lost_card", "repair")
UNUSED_S = 300
changed = threading.Condition()  # guards all that is below, and wakes who waits for news
number = 0  # of the last change
starts: list[str] = []  # the versions whose start is not over, in their order
BOOT = tv.read("/proc/sys/kernel/random/boot_id").strip()


def keep(name: str, data: dict[str, Any]) -> None:
    """Writes a small file for the next service. It is the owner's alone."""
    path = os.path.join(tv.TVS, name + ".json")
    try:
        os.makedirs(tv.TVS, exist_ok=True)
        with os.fdopen(os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
            json.dump(dict(data, boot=BOOT), file)
        os.replace(path + ".new", path)
    except OSError:
        pass  # a full disk: the TVs go on, and only a new service would not know this


def kept(name: str, always: bool = False) -> dict[str, Any]:
    """What keep() wrote: nothing when this computer has started again since, unless it holds always."""
    try:
        data = json.loads(tv.read(os.path.join(tv.TVS, name + ".json")))
        return data if data.pop("boot") == BOOT or always else {}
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
        self.clock = 0.0  # how long this computer had slept when the TV's clock was last set
        self.used, self.began = time.time(), 0.0  # the last key, app or command, and when the start began (0: another service began it)
        self.facts: dict[str, Any] = dict({"state": "off", "reason": None, "step": None, "since": time.time(), "source": None}, **was, app=None, picture=False, downloaded=False, **dict.fromkeys(SEEN))

    def set(self, **facts: Any) -> None:
        with changed:
            now = dict(self.facts, **facts)
            if now == self.facts:
                return
            if now["state"] != self.facts["state"]:
                now["since"] = time.time()
                if now["state"] == "starting":
                    self.began = self.used = now["since"]
            told, self.facts, self.number = self.facts, now, tell()
            if (now["state"], now["reason"]) != (told["state"], told["reason"]):
                keep(self.version, {name: now[name] for name in ("state", "reason", "since", "source")})

    def shown(self) -> dict[str, Any]:
        """As a client gets it: seconds in this state and since its start began, and not a time of this computer's clock."""
        seconds = lambda since: max(0, round(time.time() - since, 1))
        shown = dict(self.facts, version=self.version, year=images.YEARS[self.version], age=seconds(self.facts["since"]),
                     taking=seconds(self.began) if self.began else None, usual=usual(self.version), kept=list(tv.kept_tvs(self.version)))
        del shown["since"]
        return shown

    # ---- what can be seen
    def see(self, t: Optional[dict[str, Any]], halted: bool, downloaded: bool) -> None:
        """t: what running() says of this TV. The caller holds `changed`."""
        state, why = self.facts["state"], self.facts["reason"]
        if self.job:
            pass  # the job says it
        elif t and t["ready"]:
            state, why = ("halted", {"code": "stands-still"}) if halted else ("on", None)
        elif t:
            state, why = "failed", {"code": "not-finished"}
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

    def came(self, watched: float) -> None:
        """Its first picture that is not black is there. Somebody has looked at it since the time `watched`."""
        with changed:
            if self.facts["state"] != "on" or self.facts["picture"]:
                return
            if self.began and watched < self.facts["since"]:  # else it was there before, and nobody saw it
                times[self.version] = [*times.get(self.version, []), round(time.time() - self.began, 1)][-5:]
                keep("times", {"starts": times})
            self.set(picture=True)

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

    def start(self, graphics: str = "auto", live_tv: bool = False, instead: "Optional[Tv]" = None, source: str = "") -> bool:
        """instead: a TV that is stopped first, for its memory, or this one, to start again from where it was started.
        source: the name of a kept TV. False: it is on, or somebody starts it already."""
        with changed:
            if self.facts["state"] in (*UNDER_WAY, "on", "halted") and instead is not self:
                return False
            if instead is self:
                source = self.facts["source"] or ""
            if instead:
                instead.stop()
            starts.append(self.version)
            self.clock = slept()
            self.set(source=source or None)
            self.begin("starting", self.starting, graphics, live_tv, source, instead.job if instead and instead is not self else None)
            return True

    def say(self, state: str, **step: Any) -> None:
        """The job tells its next step here, and ends here when a stop came."""
        with changed:
            if self.job is not threading.current_thread():
                raise images.Refused("stopped")
            self.set(state=state, step=step)

    def starting(self, before: Optional[threading.Thread], graphics: str, live_tv: bool, source: str, other: Optional[threading.Thread]) -> None:
        try:
            for job in filter(None, (before, other)):
                job.join()
            with changed:  # who came first has the memory that it will take
                before_me = starts[:starts.index(self.version)]
            tv.check_computer(len(before_me) + 1, sum(map(tv.memory_of, before_me)))
            tv.start(self.version, self.say, graphics, live_tv, source)
        except Exception as error:  # a person must read about each of them
            why = images.reason(error)
            return self.end("failed", dict(why, **unused()) if why["code"] == "no-memory" else why)
        finally:
            with changed:
                starts.remove(self.version)
        self.end("on")

    def restart(self) -> bool:
        """False: it does not run, or a job changes it now."""
        with changed:
            if self.facts["state"] != "on" or self.job:
                return False
            self.clock = slept()
            self.set(picture=False, app=None)
            self.begin("starting", self.restarting)
            self.began = 0.0  # not a start as the others: its time says nothing about theirs
            return True

    def restarting(self, before: Optional[threading.Thread]) -> None:
        try:
            tv.restart(self.version, self.say)
        except Exception as error:
            return self.end("failed", images.reason(error))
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
        """Downloads and prepares a version with its save, for a later start."""
        with changed:
            if self.facts["state"] not in (*UNDER_WAY, "on", "halted"):
                self.begin("downloading", self.getting)

    def getting(self, before: Optional[threading.Thread]) -> None:
        try:
            if before:
                before.join()
            images.prepare(self.version, self.say)
            while not saving.acquire(timeout=0.3):  # one at a time: each takes the memory of a TV and 4 GB of disk
                self.say("preparing", step="save")
            try:
                with changed:
                    before_me = list(starts)
                    starts.append(self.version)
                try:
                    tv.check_computer(len(before_me) + 1, sum(map(tv.memory_of, before_me)))
                except images.Problem:
                    return self.end("off")  # it is downloaded, and no TV can run here now: its first start makes the save
                tv.ready_to_start(self.version, self.say)
            finally:
                saving.release()
                with changed:
                    if self.version in starts:
                        starts.remove(self.version)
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


def usual(version: str) -> Optional[int]:
    """The seconds that a start of this version takes on this computer, until its first picture."""
    return round(statistics.median(times[version])) if times.get(version) else None


def unused() -> dict[str, Any]:
    """The TV that nobody used for the longest time, when that is a while: it can be stopped for its memory."""
    free = [one for one in tvs.values() if one.facts["state"] == "on" and not one.job and not one.facts["app"] and time.time() - one.used > UNUSED_S]
    one = min(free, key=lambda one: one.used, default=None)
    return {"unused": one.version, "seconds": round(time.time() - one.used)} if one else {}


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


def slept() -> float:
    """How long this computer has slept since its start."""
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()


def wake() -> None:
    """A TV's clock stands still while this computer sleeps, and a website refuses an old clock. A TV that starts or stands
    still when the computer wakes gets its clock when it is on."""
    now = slept()
    for one in tvs.values():
        if one.facts["state"] == "on" and now - one.clock > 1:
            one.clock = now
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


looking, saving = threading.Lock(), threading.Lock()
times: dict[str, list[float]] = kept("times", True).get("starts", {})  # of the last starts of each version
tvs: dict[str, Tv] = {version: Tv(version) for version in images.YEARS}
