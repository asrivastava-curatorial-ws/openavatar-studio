"""The Animator's engine: brings together the figure, its motors, the avatar it copies, the shows and the camera."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import time
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

from .. import __version__
from ..paths import PACKAGE, PROJECTS_MARK, Paths, StorageError, atomic_write, private
from . import figures
from .boards import BoardError
from .drive import Drive
from .follow import Follow
from .gaze import Gaze
from .rig import Stream
from .shows import RATE, BadShow, Playing, Recorder, Shows
from .site import FILE, Site

log = logging.getLogger("openavatar.animator")


class AnimatorPaths(Paths):
    """Figures, shows and settings are in one folder; there are no models."""

    APP = "animator"

    def _default_models(self) -> Path:
        return self.projects

    def _make(self) -> None:
        for d in (self.projects, self.figures, self.shows, self.logs):
            try:
                d.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                raise StorageError(f"The folder {d} cannot be created: {e.strerror or e}.") from e
        m = self.projects / PROJECTS_MARK
        if os.name == "posix" or not m.exists():
            private(self.projects)
        if not m.exists():
            try:
                m.write_text("OpenAvatar Animator keeps its files in this folder.\n")
            except OSError as e:
                raise StorageError(f"The folder {self.projects} is read-only. Choose one that you can write to.") from e

    figures = property(lambda s: s.projects / "figures")
    shows = property(lambda s: s.projects / "shows")

    @staticmethod
    def ui() -> Path | None:
        for p in (os.environ.get("OPENAVATAR_UI"), PACKAGE / "ui", PACKAGE.parent.parent / "ui" / "dist-animator"):
            if p and (Path(p) / "animator.html").is_file():
                return Path(p)
        return None


class Care:
    """How much each motor has worked, so that it can be exchanged before it fails in front of visitors."""

    def __init__(self, file: Path):
        self.file = file
        try:
            self.d: dict[str, dict[str, dict[str, float]]] = json.loads(file.read_text("utf-8"))
        except (OSError, ValueError):
            self.d = {}

    def add(self, figure: str, moved: dict[str, float], seconds: dict[str, float]) -> None:
        f = self.d.setdefault(figure, {})
        for k, v in moved.items():
            f.setdefault(k, {"degrees": 0.0, "seconds": 0.0, "since": time.time()})["degrees"] += v
        for k, v in seconds.items():
            f.setdefault(k, {"degrees": 0.0, "seconds": 0.0, "since": time.time()})["seconds"] += v

    def of(self, figure: str) -> dict:
        return self.d.get(figure, {})

    def renew(self, figure: str, motor: str) -> None:
        self.d.get(figure, {}).pop(motor, None)
        self.save()

    def save(self) -> None:
        with contextlib.suppress(OSError):
            atomic_write(self.file, json.dumps(self.d, indent=1))


class AnimatorCore:
    app = "animator"
    figures = None  # nobody follows an Animator; see api/figures.py

    def __init__(self, paths: AnimatorPaths):
        self.paths, self.version, self.started = paths, __version__, time.time()
        self.site = Site(paths.projects / FILE)
        self.library, self.shows, self.care = figures.Figures(paths.figures), Shows(paths.shows), Care(paths.projects / "care.json")
        self.drive = Drive(self._told)
        self.gaze = Gaze(self.site["camera"])
        self.drive.glance = self.gaze
        self.follow = Follow(self)
        self.sessions: dict[str, Any] = {}  # displays: an Animator has none
        self.problems: dict[str, dict] = {}
        self.pages: set[Any] = set()  # open pages, see api.py
        self.players: list[Any] = []  # pages on this PC that can make sound and have a camera
        self.recorder: Recorder | None = None
        self.playing: Playing | None = None
        self.unattended = self.site["begin"]
        self.news = 0  # counts changes, so that pages know when to look again
        self._tasks: set[asyncio.Task] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._last: dict[tuple, float] = {}  # when a planned show was played
        self._person = False

    @property
    def settings(self) -> dict:
        return {"network": {"lan": self.site["network"]}}

    # ------------------------------------------------------------ life
    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        f = self.figure
        if f:
            self.drive.load(f)
        self.drive.begin()
        self.spawn(self.follow.run(), "follow")
        self.spawn(self._each_second(), "clock")

    async def stop(self) -> None:
        await self.end_show()
        for t in list(self._tasks):
            t.cancel()
        await asyncio.to_thread(self.drive.end)
        self._count()
        self.care.save()

    async def before_move(self) -> None:
        self.drive.stop()

    async def release_projects(self) -> None:
        self.care.save()

    def spawn(self, c: Coroutine, name: str) -> asyncio.Task:
        t = asyncio.get_running_loop().create_task(c, name=name)
        self._tasks.add(t)
        t.add_done_callback(self._ended)
        return t

    def _ended(self, t: asyncio.Task) -> None:
        self._tasks.discard(t)
        if not t.cancelled() and (e := t.exception()):
            log.error("%s failed", t.get_name(), exc_info=e)

    def report_problem(self, area: str, message: str) -> None:
        self.problems[area] = {"message": message, "at": time.time()}
        self.changed()

    def changed(self) -> None:
        self.news += 1

    def _told(self, what: str, more: Any) -> None:
        """Called from the threads of the motors."""
        if self._loop and not self._loop.is_closed():
            with contextlib.suppress(RuntimeError):
                self._loop.call_soon_threadsafe(self._hear, what, more)

    def _hear(self, what: str, more: Any) -> None:
        self.changed()
        if what == "button":
            board, n = more
            self.spawn(self._pushed(board, n), "button")

    # ------------------------------------------------------------ figures
    @property
    def figure(self) -> dict | None:
        fid = self.site["figure"]
        if not fid:
            return None
        try:
            return self.library.get(fid)
        except (figures.BadFigure, ValueError, OSError):
            return None

    def use(self, fid: str) -> dict:
        f = self.library.get(fid)
        self._count()
        if other := self.site["figure"] != fid:
            self.drive.stop()
        self.site.change(figure=fid)
        self._load(f)
        if other and self.site["follow"]["mode"] == "auto" and self.follow.state == "connected" and not self.follow.open:
            self.follow.restart()  # perhaps another display fits this figure better
        return f

    def save(self, f: dict) -> dict:
        out = self.library.save(f)
        if out["id"] == self.site["figure"]:
            self._load(out)
        self.changed()
        return out

    def _load(self, f: dict) -> None:
        lead = self.drive.rig.lead
        self.drive.load(f)
        if self.drive.rig.lead != lead:
            self.spawn(self.follow.tell(), "lead")
        self.changed()

    # ------------------------------------------------------------ the clock
    async def _each_second(self) -> None:
        minute, tried = "", 0.0
        n = 0
        while True:
            await asyncio.sleep(1)
            n += 1
            now = time.monotonic()
            d = self.drive
            if self.playing and not self.playing.fresh(now):
                await self.end_show()
            if d.state == "halted":
                self.unattended = False
            # running unattended: the motors start by themselves, and again after a pulled cable; never after an emergency stop, nor while somebody sets up a motor
            if self.unattended and d.state == "off" and now - tried > 5 and any(x.connected and x.motors for x in d.links.values()):
                tried = now
                with contextlib.suppress(BoardError):
                    d.start()
            here = self.gaze.present
            if here and not self._person and not self.playing:
                await self._plans("visitor")
            self._person = here or (self._person and now - self.gaze.seen < 20)
            if (m := time.strftime("%H:%M")) != minute:
                minute = m
                await self._plans("time", m)
            await self._plans("every")
            if n % 30 == 0:
                self._count()
            if n % 300 == 0:
                self.care.save()

    def _count(self) -> None:
        d = self.drive
        with d.lock:
            moved, seconds, d.moved, d.seconds = d.moved, d.seconds, {}, {}
        if self.site["figure"]:
            self.care.add(self.site["figure"], moved, seconds)

    @property
    def quiet(self) -> bool:
        """Nobody is talking with the avatar."""
        return self.playing is None and self.recorder is None and self.follow.talk["state"] not in ("hearing", "thinking", "speaking")

    async def _plans(self, when: str, at: str = "") -> None:
        now = time.monotonic()
        for p in self.site["schedule"]:
            if not p["on"] or p["when"] != when:
                continue
            i = (p["show"], when)
            if when == "time" and (p["at"] != at or time.localtime().tm_wday not in p["days"]):
                continue
            if when == "every":
                last = self._last.setdefault(i, now)
                if now - last < p["minutes"] * 60:
                    continue
            if when == "visitor" and now - self._last.get(i, -1e9) < p["minutes"] * 60:
                continue
            if not self.quiet:
                continue
            self._last[i] = now
            try:
                await self.play(p["show"])
            except BadShow as e:
                log.warning("a planned show was left out: %s", e)

    async def _pushed(self, board: str, n: int) -> None:
        """A push button on the figure."""
        from .boards.own import BUTTONS

        kind = next((b["kind"] for b in self.drive.figure["boards"] if b["id"] == board), "")
        name = BUTTONS.get(kind, ["A0", "A1", "A2", "A3"])[n % 4]
        do = next((b["do"] for b in self.drive.figure["buttons"] if b["board"] == board and b["port"] == name), "")
        log.info("button %s: %s", name, do or "nothing to do")
        if do == "greet":
            await self.follow.greet()
        elif do == "rest":
            self.unattended = False
            self.drive.stop()
        elif do == "stop":
            self.unattended = False
            self.drive.halt("A push button on the figure")
        elif do.startswith("show:"):
            with contextlib.suppress(BadShow):
                await self.play(do[5:])

    # ------------------------------------------------------------ shows
    async def play(self, sid: str, begin: float = 0.0) -> dict:
        show = self.shows.get(sid)
        motion = await asyncio.to_thread(self.shows.motion, sid)
        await self.end_show()
        lead = self.drive.rig.lead
        at = time.monotonic() + 0.35
        player = self.players[-1] if self.players else None
        if player and show["sound"]:
            at = await player.play(sid, begin, show["volume"] * self.site["sound"]["volume"]) or at
        self.playing = Playing(show, motion, at - begin, lead)
        with self.drive.lock:
            self.drive.play(self.playing)
        await self.follow_pause(True)
        log.info("show “%s”%s", show["name"], "" if player or not show["sound"] else " (without sound: no page of the Animator is open on this PC)")
        self.changed()
        return show

    async def end_show(self) -> None:
        if self.playing is None:
            return
        self.playing = None
        with self.drive.lock:
            self.drive.play(None)
        for p in list(self.players):
            await p.hush()
        await self.follow_pause(False)
        self.changed()

    async def follow_pause(self, on: bool) -> None:
        """While a show is played, the avatar should not answer what its microphone hears of it."""
        ws = self.follow._ws
        if ws is not None:
            with contextlib.suppress(Exception):
                await ws.send(json.dumps({"type": "pause", "on": on}))

    async def record(self) -> None:
        if self.recorder:
            return
        if self.follow.state != "connected" or not self.follow.open:
            raise BadShow("Open the display of the avatar first. Then everything it does can be recorded.")
        self.recorder = Recorder(self.drive.rig.lead)
        self.follow.taps.append(self.recorder)
        await self.follow.tell(sound=True)
        self.changed()

    async def end_record(self, name: str) -> dict:
        r = self.recorder
        if r is None:
            raise BadShow("Nothing is being recorded.")
        self.recorder = None
        self.follow.taps.remove(r)
        await self.follow.tell(sound=False)
        self.changed()
        motion, sound, text = await asyncio.to_thread(r.finish)
        s = self.shows.save({"name": name or f"Recording {time.strftime('%d %b, %H:%M')}", "made": "live", "text": text, "lang": r.lang, "seconds": len(motion) / RATE})
        if sound:
            self.shows.put_sound(s["id"], sound)
        self.shows.put_motion(s["id"], motion.tobytes())
        self.changed()
        return self.shows.get(s["id"])

    def practise(self, t: float, v: list[float]) -> None:
        """Movements from our own page, for trying the motors without any avatar."""
        with self.drive.lock:
            if self.drive.trial is None:
                self.drive.trial = Stream()
            self.drive.trial.put(t, v, time.monotonic())
