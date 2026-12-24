"""From movements to motor positions. No threads and no hardware here: what goes in decides what comes out, so that everything can be tested.

A motor is slow: it moves a few hundredths of a second after it was told to. The sound therefore starts a little later than the lips are
known (the "lead"), and each motor gets its orders as much earlier as it is slow. So lips and sound meet.
"""

from __future__ import annotations

import bisect
import math
from collections import deque
from collections.abc import Callable

from . import servos, signals
from .signals import INDEX, REST

MOUTH = ("jaw", "wide", "round", "upper", "lower", "press")  # must meet the sound; everything else may come a moment later
JITTER = 40  # ms by which one movement may be longer under way than another
CLOCKS = 45  # ms: display, Animator, board and servo each work in steps of 20 ms and wait for their next one; measured
LONGEST = 400  # ms: nobody should wait longer for an answer because of slow motors
SOFT = 0.22  # seconds of smoothing at ease 1


class Stream:
    """The last seconds of movement. Its sender has a clock of its own; here every moment is told in the time of this PC."""

    KEEP = 3.0

    def __init__(self) -> None:
        self._t: deque[float] = deque()
        self._v: deque[list[float]] = deque()
        self._shift: float | None = None
        self._seen = 0.0

    def clear(self) -> None:
        self._t.clear()
        self._v.clear()
        self._shift = None

    def put(self, stamp: float, values: list[float], now: float) -> None:
        """`stamp` in seconds of the sender's clock, `now` in ours. The fastest message tells how far apart the clocks are."""
        d = now - stamp
        if self._shift is None or abs(d - self._shift) > 1.0:
            self.clear()
            self._shift = d
        else:
            self._shift = min(d, self._shift + 0.002 * max(0.0, now - self._seen))  # clocks drift apart slowly
        self._seen = now
        t = stamp + self._shift
        if self._t and t <= self._t[-1]:
            return
        self._t.append(t)
        self._v.append(values)
        while self._t[0] < t - self.KEEP:
            self._t.popleft()
            self._v.popleft()

    def fresh(self, now: float, within: float = 0.6) -> bool:
        return bool(self._t) and now - self._seen < within

    def at(self, when: float) -> list[float] | None:
        """The movement at a moment, between two messages in proportion."""
        if not self._t:
            return None
        if when >= self._t[-1]:
            return self._v[-1]
        if when <= self._t[0]:
            return self._v[0]
        i = bisect.bisect_right(self._t, when)
        a, b = self._t[i - 1], self._t[i]
        k = (when - a) / (b - a)
        return [x + (y - x) * k for x, y in zip(self._v[i - 1], self._v[i], strict=True)]


def along(points: list[list[float]], x: float) -> float:
    """The position for a movement: in proportion between the points, and on in the same direction beyond them."""
    i = min(max(bisect.bisect_right([p[0] for p in points], x), 1), len(points) - 1)
    (a, pa), (b, pb) = points[i - 1], points[i]
    return pa + (pb - pa) * (x - a) / (b - a)


def back(points: list[list[float]], pos: float) -> float:
    """The movement that belongs to a position."""
    best, off = points[0][0], math.inf
    for (a, pa), (b, pb) in zip(points, points[1:], strict=False):
        if pa == pb:
            continue
        k = min(1.0, max(0.0, (pos - pa) / (pb - pa)))
        d = abs(pa + (pb - pa) * k - pos)
        if d < off:
            best, off = a + (b - a) * k, d
    return best


class Limiter:
    """Follows a goal like something with weight: it gathers speed, and slows down before it arrives."""

    __slots__ = ("pos", "vel")

    def __init__(self, pos: float):
        self.pos, self.vel = pos, 0.0

    def step(self, goal: float, dt: float, speed: float, gather: float) -> float:
        """`gather` is the time in seconds in which full speed is reached; 0: at once."""
        off = goal - self.pos
        if gather <= 0:
            self.vel = min(speed, max(-speed, off / dt))
        else:
            most = speed / gather * dt  # how much the speed may change now
            brake = most * (math.sqrt(0.25 + 2 * abs(off) / (most * dt)) - 0.5)  # so fast that it can still stop at the goal, in whole steps
            want = math.copysign(min(speed, brake, abs(off) / dt), off)
            self.vel += min(most, max(-most, want - self.vel))
        new = self.pos + self.vel * dt
        if off * (goal - new) <= 0 and (gather <= 0 or abs(self.vel) <= most * 1.01):
            new, self.vel = goal, 0.0
        self.pos = new
        return new


class _Motor:
    def __init__(self, m: dict, strength: float):
        s = servos.BY_ID[m["servo"]]
        self.id, self.ends, self.points = m["id"], m["ends"], m["points"]
        self.own_ends = m["ends"]
        self.follows = [(INDEX[f], k) for f, k in m["follows"]]
        self.mouth = any(f in MOUTH for f, _ in m["follows"])
        self.per = s.per_degree
        self.speed = (m["speed"] or s.speed) * self.per
        self.soft = m["ease"] * SOFT * (0.25 if self.mouth else 1)
        self.gather = 0.02 + 0.3 * m["ease"]
        self.lag = m["lag"] + self.soft * 1000 + self.gather * 250 + CLOCKS
        self.size = m["strength"] * (1.0 if self.mouth else strength)
        self.calm = sum(REST[i] * k for i, k in self.follows)
        self.rest = self.place(REST, 1.0)
        self.filter = self.rest
        self.move = Limiter(self.rest)
        self.sent: float | None = None

    def place(self, v: list[float], size: float) -> float:
        x = sum(v[i] * k for i, k in self.follows)
        return min(self.ends[1], max(self.ends[0], along(self.points, self.calm + (x - self.calm) * size)))


class Rig:
    """All motors and lamps of one figure."""

    def __init__(self, figure: dict):
        self.figure = figure
        self.motors = [_Motor(m, figure["strength"]) for m in figure["motors"] if m["on"] and m["follows"]]
        self.lamps = [(x["id"], INDEX[x["when"]], x["not"], x["dark"] / 100, x["bright"] / 100, x["fade"]) for x in figure["lamps"]]
        self.light = {x[0]: x[3] for x in self.lamps}
        self.by = {m.id: m for m in self.motors}
        slow = max((m.lag for m in self.motors if m.mouth), default=0.0)
        self.lead = math.ceil(min(LONGEST, max(0.0, slow + JITTER + max(0, figure["early"])))) if slow else 0

    def rest(self) -> dict[str, float]:
        return {m.id: m.rest for m in self.motors}

    def widen(self, free: dict[str, tuple[float, float]]) -> None:
        """While the ends of a motor are looked for, it may go beyond those that it had so far."""
        for m in self.motors:
            m.ends = list(free[m.id]) if m.id in free else m.own_ends

    def begin(self, at: dict[str, float]) -> None:
        """The motors are here now (as far as anybody knows)."""
        for m in self.motors:
            p = at.get(m.id, m.rest)
            m.filter, m.move, m.sent = p, Limiter(p), None

    def delay(self, m: _Motor) -> float:
        """How old the movement is that this motor gets now, in seconds."""
        wait = self.lead - m.lag - self.figure["early"] if m.mouth else min(self.lead, JITTER)
        return max(0.0, wait) / 1000

    def step(self, now: float, dt: float, look: Callable[[float], list[float]], gentle: float = 1.0) -> dict[str, float]:
        """The next positions. `look` tells the movement at a moment; `gentle` below 1 makes everything slower."""
        seen: dict[int, list[float]] = {}
        out = {}
        for m in self.motors:
            d = self.delay(m)
            key = round(d * 200)
            if key not in seen:
                seen[key] = look(now - key / 200)
            out[m.id] = self._go(m, m.place(seen[key], m.size), dt, gentle)
        return out

    def hold(self, goals: dict[str, float], dt: float, gentle: float = 1.0) -> dict[str, float]:
        """Every named motor glides to a position of its own."""
        return {k: self._go(m, min(m.ends[1], max(m.ends[0], v)), dt, gentle) for k, v in goals.items() if (m := self.by.get(k))}

    @staticmethod
    def _go(m: _Motor, goal: float, dt: float, gentle: float) -> float:
        m.filter += (goal - m.filter) * (1 - math.exp(-dt / m.soft)) if m.soft > 0.001 else goal - m.filter
        p = m.move.step(m.filter, dt, m.speed * gentle, m.gather)
        if not m.ends[0] <= p <= m.ends[1]:
            p = m.move.pos = min(m.ends[1], max(m.ends[0], p))
            m.move.vel = 0.0
        if m.sent is None or abs(p - m.sent) > 0.2 * m.per or (abs(goal - p) < 0.05 * m.per and abs(p - m.sent) > 0.05 * m.per):  # a quiver that nobody sees only wears the gears
            m.sent = p
        return m.sent

    def arrived(self, goals: dict[str, float], within: float = 0.6) -> bool:
        return all(abs(self.by[k].move.pos - v) <= within * self.by[k].per for k, v in goals.items() if k in self.by)

    def lights(self, dt: float, v: list[float]) -> dict[str, float]:
        for k, i, inverse, dark, bright, fade in self.lamps:
            x = min(1.0, max(0.0, v[i]))
            goal = dark + (bright - dark) * (1 - x if inverse else x)
            now = self.light[k]
            self.light[k] = goal if fade <= 0.02 else now + min(dt / fade, max(-dt / fade, goal - now))
        return self.light

    def shown(self, at: dict[str, float]) -> list[float]:
        """What the figure looks like with its motors in these positions: the way back, for the picture on the screen."""
        v = list(REST)
        got = set()
        for m in self.motors:
            if m.id not in at:
                continue
            x = back(m.points, at[m.id])
            for_, against = [(i, k) for i, k in m.follows if k > 0], [(i, k) for i, k in m.follows if k < 0]
            use, other = (against, for_) if x < 0 and against else (for_ or against, against if for_ else [])
            total = sum(abs(k) for _, k in use) if use is not for_ or len(use) > 1 else use[0][1]
            if use is for_ and any(signals.SIGNALS[i].id == "smile" for i, _ in use) and len(use) > 1:
                use, total = use[:1], use[0][1]
            for i, _ in use:
                s = signals.SIGNALS[i]
                v[i] = min(s.hi, max(s.lo, abs(x) / total if use is against else x / total))
                got.add(s.id)
            for i, _ in other:
                v[i] = REST[i]
                got.add(signals.SIGNALS[i].id)
        for a, b in (("lidL", "lidR"), ("lidR", "lidL"), ("browL", "browR"), ("browR", "browL")):  # one motor often moves both
            if a in got and b not in got:
                v[INDEX[b]] = v[INDEX[a]]
        return v
