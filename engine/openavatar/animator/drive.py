"""Keeps the motors going, fifty times a second, in threads of its own. Every way of stopping ends here.

  off       the motors are let go
  starting  switched on, one board after the other
  on        they follow: a recorded show, or the avatar that is followed, or nothing (then they stay at rest)
  dozing    nobody has been there for a while: at rest and let go; they wake up by themselves
  resting   somebody pressed Stop: they glide to their rest and are let go
  hand      setting up: single motors are moved by hand, all others are let go
  halted    emergency stop: let go at once. Only a person can start them again.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any

from . import boards, figures, signals
from .boards import BoardError, Reading
from .rig import Rig, Stream, along
from .signals import INDEX, REST

log = logging.getLogger("openavatar.drive")
TICK = 0.02
HAND = 4.0  # seconds after which a motor is let go when the page that moves it has gone silent
AWAKE = [INDEX[k] for k in ("listening", "thinking", "speaking", "visitor")]


class Link(threading.Thread):
    """One board. It connects, comes back after a pulled cable, and sends what the drive has worked out."""

    def __init__(self, board: dict, motors: list[dict], lamps: list[dict], notify: Callable[[], None], before: Link | None = None):
        super().__init__(name=f"board {board['name']}", daemon=True)
        self.board, self.motors, self.lamps, self._notify = board, motors, lamps, notify
        self.driver: boards.Driver | None = None
        self.error, self.info, self.reading = "", {}, Reading()
        self.tick = threading.Event()
        self.want = "off"  # off, on, halted
        self.on = False
        self.at: dict[str, float] = {}
        self.wide: dict[str, tuple[float, float]] = {}  # motors that may go beyond their ends just now
        self._told: list[dict] = []  # the motors as the board knows them
        self.out: tuple[dict[str, float | None], dict[str, float]] = ({}, {})
        self.ended, self._before = False, before

    @property
    def connected(self) -> bool:
        return self.driver is not None

    def ask(self, want: str) -> None:
        self.want = want
        self.tick.set()

    def end(self) -> None:
        self.ended = True
        self.tick.set()

    def run(self) -> None:
        if self._before:
            self._before.join(5)  # it still holds the port
            self._before = None
        wait = 0.0
        while not self.ended:
            if self.driver is None:
                if wait > 0 and self.tick.wait(min(wait, 0.25)) and not self.ended:
                    self.tick.clear()
                    time.sleep(0.05)
                wait -= 0.25
                if wait <= 0 and not self.ended:
                    self._connect()
                    wait = 0.0 if self.driver else 2.0
                continue
            self.tick.wait(0.1)
            self.tick.clear()
            try:
                self._work(self.driver)
            except BoardError as e:
                self._lost(str(e))
            except Exception:
                log.exception("board %s", self.board["name"])
                self._lost("Something went wrong with this board. The log has the details.")
        if self.driver:
            try:
                self.driver.off()
                end = time.monotonic() + 3
                while self.on and self.driver.read().state == "resting" and time.monotonic() < end:
                    time.sleep(0.03)
            except (BoardError, OSError):
                pass
            self.driver.close()

    def _connect(self) -> None:
        self._told = self.motors
        d = boards.make(self.board, self._told, self.lamps)
        d.give_up = lambda: self.ended
        try:
            d.open()
        except BoardError as e:
            if str(e) != self.error:
                log.info("%s: %s", self.board["name"], e)
            self.error = str(e)
            d.close()
            return
        except Exception as e:
            log.exception("board %s", self.board["name"])
            self.error = f"This board cannot be used: {e}"
            d.close()
            return
        log.info("%s is connected (%s)", self.board["name"], d.info.get("port", ""))
        self.driver, self.info, self.error, self.on, self.reading = d, d.info, "", False, Reading()
        self._notify()

    def _lost(self, why: str) -> None:
        log.warning("%s: %s", self.board["name"], why)
        d, self.driver, self.on, self.error, self.reading = self.driver, None, False, why, Reading()
        if d:
            d.close()
        self._notify()

    def _work(self, d: boards.Driver) -> None:
        wide = self.wide
        motors = [{**m, "ends": list(wide[m["id"]])} if m["id"] in wide else m for m in self.motors]
        if motors != self._told:
            d.change(motors)
            self._told = motors
        if self.want == "halted":
            if self.on or self.reading.state == "on":
                d.halt()
            self.on = False
        elif self.want == "on" and not self.on:
            try:
                self.at = d.go()
                self.on, self.error = True, ""
            except BoardError as e:
                self.error, self.want = str(e), "off"
                self._notify()
        elif self.want == "off" and self.on:
            d.off()
            self.on = False
        d.send(*self.out)
        self.reading = d.read()


class Drive:
    def __init__(self, tell: Callable[[str, object], None] = lambda what, more: None):
        self._tell = tell  # "change", "button": called from our threads
        self.lock = threading.RLock()
        self.figure: dict = figures.check({})
        self.rig = Rig(self.figure)
        self.links: dict[str, Link] = {}
        self.state, self.why = "off", ""
        self.live = Stream()
        self.trial: Stream | None = None  # movements from our own page
        self.show: Any = None  # a show that is being played, see shows.Playing
        self.glance: Any = None  # eye contact, see gaze.py
        self.positions: dict[str, float] = {}
        self.lights: dict[str, float] = {}
        self.wanted: list[float] = list(REST)
        self.moved: dict[str, float] = {}  # degrees since they were last written down
        self.seconds: dict[str, float] = {}
        self._hand: dict[str, float] = {}
        self._hand_until = 0.0
        self._source, self._from, self._fade = "", list(REST), 1.0
        self._active = 0.0
        self._since = 0.0
        self._pressed: dict[str, int] = {}
        self._ended = False
        self._thread = threading.Thread(target=self._run, name="drive", daemon=True)

    # ------------------------------------------------------------ for the rest of the program
    def begin(self) -> None:
        self._thread.start()

    def end(self) -> None:
        """At the end of the program: motors to rest if there is time, then let go."""
        with self.lock:
            moving = self.state in ("on", "starting")
        if moving:
            self.stop()
            until = time.monotonic() + 3.0
            while self.state == "resting" and time.monotonic() < until:
                time.sleep(0.05)
        self._ended = True
        self._thread.join(1)
        for x in self.links.values():
            x.end()
        for x in self.links.values():
            x.join(1.5)

    def load(self, figure: dict) -> None:
        """Another figure, or the same one with changes. Boards whose settings have stayed the same keep their connection."""
        with self.lock:
            f = figures.check(figure)
            was, self.figure, at = self.state, f, dict(self.positions)
            self.rig = Rig(f)
            new = {}
            for b in f["boards"]:
                ms = [{**m, "rest": self.rig.by[m["id"]].rest} for m in f["motors"] if m["on"] and m["board"] == b["id"] and m["port"] and m["follows"]]
                ls = [x for x in f["lamps"] if x["board"] == b["id"] and x["port"]]
                old = self.links.get(b["id"])
                if old and not old.ended and self._same(old, b, ms, ls):
                    old.motors, old.lamps, old.board = ms, ls, b
                    new[b["id"]] = old
                else:
                    if old:
                        old.end()
                    new[b["id"]] = Link(b, ms, ls, lambda: self._tell("change", None), old)
            for k, x in self.links.items():
                if k not in new:
                    x.end()
            replaced = [x for x in new.values() if not x.is_alive()]
            self.links = new
            if replaced:
                for x in replaced:
                    x.start()
                if was in ("on", "starting", "dozing", "hand"):
                    self._to("off", "The set-up of a board has changed. Start the motors again.")
                    for x in new.values():
                        x.ask("off")
            if self.state in ("off", "halted"):
                self._out(None)
            else:  # it goes on from where it is
                self.rig.begin(at)
                self.rig.widen({k: v for x in new.values() for k, v in x.wide.items()})
                self.positions = {k: v for k, v in at.items() if k in self.rig.by}
        self._tell("change", None)

    @staticmethod
    def _same(x: Link, board: dict, motors: list[dict], lamps: list[dict]) -> bool:
        fixed = lambda b: {k: v for k, v in b.items() if k != "name"}  # noqa: E731
        what = lambda l: [[m["id"], m["port"]] for m in l]  # noqa: E731, E741
        return fixed(x.board) == fixed(board) and what(x.motors) == what(motors) and what(x.lamps) == what(lamps)

    def start(self) -> None:
        with self.lock:
            if self.state in ("on", "starting"):
                return
            if self.state == "halted":
                raise BoardError("The emergency stop is active. Release it first.")
            if any(x.reading.pressed for x in self.links.values()):
                raise BoardError("The emergency stop button is pressed. Release it first.")
            if not any(x.motors for x in self.links.values()):
                raise BoardError("This figure has no motors yet.")
            ready = [x for x in self.links.values() if x.connected and x.motors]
            if not ready:
                raise BoardError(next((x.error for x in self.links.values() if x.motors and x.error), "") or "No board is connected yet.")
            self._hand = {}
            for x in self.links.values():
                x.ask("on")
            self._active = time.monotonic()
            self._to("starting")

    def stop(self, why: str = "") -> None:
        with self.lock:
            if self.state in ("on", "starting"):
                self._to("resting", why)
            elif self.state in ("dozing", "hand"):
                for x in self.links.values():
                    x.ask("off")
                self._hand = {}
                self._to("off", why)

    def halt(self, why: str = "Emergency stop") -> None:
        with self.lock:
            for x in self.links.values():
                x.out = ({}, x.out[1])
                x.ask("halted")
            self.positions, self._hand = {}, {}
            if self.state != "halted":
                self._to("halted", why)

    def release(self) -> None:
        """After an emergency stop: ready to be started again."""
        with self.lock:
            if self.state == "halted":
                if any(x.reading.pressed for x in self.links.values()):
                    raise BoardError("The emergency stop button is pressed. Release it first.")
                for x in self.links.values():
                    x.ask("off")
                self._to("off")

    def hand(self, goals: dict[str, float] | None, free: dict[str, tuple[float, float]] | None = None) -> None:
        """Set-up: hold these motors at these positions, let go of all others. To be repeated at least every few seconds.

        `free`: motors whose ends are being looked for, and how far they may go meanwhile."""
        with self.lock:
            if goals is None:
                if self.state == "hand":
                    self.stop()
                return
            if self.state not in ("off", "hand", "dozing"):
                raise BoardError("Stop the figure first." if self.state != "halted" else "The emergency stop is active. Release it first.")
            known = {k: float(v) for k, v in goals.items() if k in self.rig.by}
            if not known:
                raise BoardError("This motor is switched off, or it has no movement to follow yet.")
            mine = [x for x in self.links.values() if any(m["id"] in known for m in x.motors)]
            if not any(x.connected for x in mine):
                raise BoardError(next((x.error for x in mine if x.error), "") or "The board of this motor is not connected.")
            self._widen({k: v for k, v in (free or {}).items() if k in known})
            for k, v in known.items():
                if k not in self._hand:  # it begins where we believe it to be
                    m = self.rig.by[k]
                    m.move.pos = m.filter = next((x.at[k] for x in mine if k in x.at), min(m.ends[1], max(m.ends[0], v)))
                    m.move.vel, m.sent = 0.0, None
            self._hand, self._hand_until = known, time.monotonic() + HAND
            for x in self.links.values():
                x.ask("on" if x in mine else "off")
            if self.state != "hand":
                self._to("hand")

    def _widen(self, free: dict[str, tuple[float, float]]) -> None:
        self.rig.widen(free)
        for x in self.links.values():
            x.wide = {m["id"]: free[m["id"]] for m in x.motors if m["id"] in free}

    def play(self, show: Any) -> None:
        with self.lock:
            self.show = show

    def _to(self, state: str, why: str = "") -> None:
        if state != self.state:
            log.info("motors: %s%s", state, f" ({why})" if why else "")
        if state != "hand":
            self._widen({})
        self.state, self.why, self._since = state, why, time.monotonic()
        self._tell("change", None)

    # ------------------------------------------------------------ the clockwork
    def _run(self) -> None:
        due = time.monotonic()
        while not self._ended:
            now = time.monotonic()
            try:
                with self.lock:
                    self._tick(now)
            except Exception:
                log.exception("the drive stumbled")
                self.halt("Something went wrong in the Animator. The log has the details.")
            for x in list(self.links.values()):
                x.tick.set()
            due = max(due + TICK, now - 0.1)
            time.sleep(max(0.0, due - time.monotonic()))

    def _tick(self, now: float) -> None:
        self._buttons()
        v = self._movement(now)
        self.wanted = v
        self.lights = dict(self.rig.lights(TICK, v))
        s = self.state
        if s == "starting":
            mine = [x for x in self.links.values() if x.motors and x.connected]
            if not mine or all(not x.on and x.want == "off" for x in mine):  # none of them wanted to
                self._to("off", next((x.error for x in self.links.values() if x.error), "No board is connected."))
            elif all(x.on or x.want == "off" for x in mine) or now - self._since > 3:
                self.rig.begin({k: p for x in mine for k, p in x.at.items()})
                self._fade, self._from = 0.0, list(REST)
                self._to("on")
        if s == "on":
            gentle = 0.35 + 0.65 * min(1.0, (now - self._since) / 2.5)
            self._out(self.rig.step(now, TICK, self._look(now), gentle))
            if not any(x.connected for x in self.links.values() if x.motors):
                self._to("off", next((x.error for x in self.links.values() if x.error), "The board is not connected any more."))
                for x in self.links.values():
                    x.ask("off")
            elif self._quiet(now):
                self._to("dozing")
        elif s in ("resting", "dozing"):
            goals = self.rig.rest()
            if any(x.on for x in self.links.values()):
                self._out(self.rig.hold(goals, TICK, 0.5))
                if self.rig.arrived(goals) and now - self._since > 0.5 or now - self._since > 9:
                    for x in self.links.values():
                        x.ask("off")
                    self._out(None)
            elif s == "resting":
                self._to("off", self.why)
            if s == "dozing" and now - self._active < 1 and now - self._since > 0.5:
                for x in self.links.values():
                    x.ask("on")
                self._to("starting")
        elif s == "hand":
            if now > self._hand_until:
                self.stop("The page that moved the motor is not there any more.")
            else:
                self._out(self.rig.hold(self._hand, TICK, 0.35))
        else:
            self._out(None)
        if s in ("on", "hand") or s in ("resting", "dozing") and self.positions:
            for k in self.positions:
                self.seconds[k] = self.seconds.get(k, 0.0) + TICK

    def _out(self, at: dict[str, float] | None) -> None:
        old, self.positions = self.positions, at or {}
        for k, p in self.positions.items():
            if k in old and p != old[k]:
                self.moved[k] = self.moved.get(k, 0.0) + abs(p - old[k]) / self.rig.by[k].per
        for x in self.links.values():
            x.out = ({m["id"]: self.positions.get(m["id"]) for m in x.motors}, {y["id"]: self.lights.get(y["id"], 0.0) for y in x.lamps})

    def _buttons(self) -> None:
        for k, x in self.links.items():
            r = x.reading
            if r.pressed and self.state != "halted":
                self.halt(f"The emergency stop button of “{x.board['name']}” was pressed")
            down = r.buttons & ~self._pressed.get(k, 0)
            self._pressed[k] = r.buttons
            for i in range(8):
                if down & 1 << i:
                    self._tell("button", (k, i))

    # ------------------------------------------------------------ which movement
    def _stream(self, now: float) -> tuple[str, Any]:
        if self.show is not None and self.show.fresh(now):
            return "show", self.show
        if self.trial is not None:
            if self.trial.fresh(now, 0.8):
                return "trial", self.trial
            self.trial = None
        if self.live.fresh(now):
            return "live", self.live
        return "", None

    def _movement(self, now: float) -> list[float]:
        """What is wanted at this moment. Notices when the source changes, so that the figure glides from one to the other."""
        name, s = self._stream(now)
        if name != self._source:
            self._from, self._fade, self._source = list(self.wanted), 0.0, name
        self._fade = min(1.0, self._fade + TICK / 0.9)
        v = s.at(now) if s else None
        if v is None:
            v = REST
        if name in ("show", "trial") or any(v[i] > 0.5 for i in AWAKE):
            self._active = now
        if self.glance and name != "trial":
            v = self.glance(now, TICK, v)
            if v[INDEX["visitor"]] > 0.5:
                self._active = now
        return self._mixed(v)

    def _mixed(self, v: list[float]) -> list[float]:
        if self._fade >= 1:
            return list(v)
        k = self._fade * self._fade * (3 - 2 * self._fade)
        return [a + (b - a) * k for a, b in zip(self._from, v, strict=True)]

    def _look(self, now: float) -> Callable[[float], list[float]]:
        name, s = self._stream(now)

        def look(when: float) -> list[float]:
            v = s.at(when) if s else None
            if v is None:
                return self.wanted
            if self.glance and name != "trial":
                v = self.glance.again(v)
            return self._mixed(v)

        return look

    def _quiet(self, now: float) -> bool:
        if self.show is not None or now - self._since < 3:
            return False
        _, s = self._stream(now)
        if s and (v := s.at(now)) and v[INDEX["awake"]] < 0.5:
            return True  # outside the opening hours
        after = self.figure["rest_after"]
        return bool(after) and now - self._active > after

    # ------------------------------------------------------------ what the pages show
    def view(self) -> dict:
        with self.lock:
            return {
                "state": self.state, "why": self.why, "source": self._source, "lead": self.rig.lead, "motors": {k: round(v, 1) for k, v in self.positions.items()},
                "lamps": {k: round(v, 2) for k, v in self.lights.items()}, "wanted": [round(x, 3) for x in self.wanted], "shown": [round(x, 3) for x in self.rig.shown(self.positions)] if self.positions else None,
                "boards": {k: {"connected": x.connected, "on": x.on, "error": x.error, "info": x.info, "pressed": x.reading.pressed, "trouble": x.reading.trouble, "buttons": x.reading.buttons} for k, x in self.links.items()},
                "feel": {k: v for x in self.links.values() for k, v in x.reading.motors.items()},
            }

    def goal(self, motor: str, movement: float) -> float:
        """The position of a motor for a movement, without its ends."""
        return along(self.rig.by[motor].points, movement)


def describe(v: list[float]) -> dict[str, float]:
    return {s.id: round(x, 2) for s, x in zip(signals.SIGNALS, v, strict=True)}
