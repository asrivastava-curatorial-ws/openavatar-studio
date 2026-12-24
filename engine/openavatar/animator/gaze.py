"""Eye contact: a camera beside the figure sees where visitors stand, and the figure looks at them. Only places in the picture arrive here, never pictures."""

from __future__ import annotations

import math
import random

from .signals import INDEX

TURN, NOD, X, Y, VISITOR, THINKS = (INDEX[k] for k in ("turn", "nod", "eyeX", "eyeY", "visitor", "thinking"))
FACE = 0.16  # width of a face in metres, from which its distance follows
LOST = 1.2  # seconds until somebody who has vanished is given up


class Gaze:
    def __init__(self, settings: dict):
        self.set = settings
        self.people: list[dict] = []
        self.seen = -9.0
        self.hold = 0.0  # 0 looks as the avatar does, 1 looks at the visitor
        self.head = [0.0, 0.0]
        self.want = [0.0, 0.0]
        self.who: tuple[float, float] | None = None
        self._change = 0.0
        self._rng = random.Random()

    def change(self, settings: dict) -> None:
        self.set = settings
        if not settings["on"]:
            self.people = []

    def faces(self, found: list[dict], now: float) -> None:
        """Each face: x, y of its middle and w, its width, all as shares of the picture."""
        half = math.tan(math.radians(self.set["wide"]) / 2)
        out = []
        for f in found[:6]:
            try:
                x, y, w, ratio = float(f["x"]), float(f["y"]), max(0.004, float(f["w"])), float(f.get("ratio", 1.78))
            except (KeyError, TypeError, ValueError):
                continue
            far = min(12.0, FACE / (2 * half * w))
            # the camera looks where the figure looks: right in the picture is the figure's own right
            left, up = -(x - 0.5) * 2 * half * far + self.set["side"], (0.5 - y) * 2 * half / ratio * far + self.set["height"]
            out.append({"yaw": math.degrees(math.atan2(left, far)), "pitch": math.degrees(math.atan2(up, math.hypot(left, far))), "far": round(far, 2), "x": x, "y": y, "w": w})
        self.people = out
        if out:
            self.seen = now
            self._choose(now)

    def _choose(self, now: float) -> None:
        """The nearest visitor; in a group its eyes wander from one to the other now and then."""
        near = sorted(self.people, key=lambda p: p["far"])
        now_at = min(near, key=lambda p: abs(p["yaw"] - self.who[0]) + abs(p["pitch"] - self.who[1])) if self.who else None
        if now_at is None or abs(now_at["yaw"] - self.who[0]) > 14:  # type: ignore[index]
            now_at = near[0]
        elif now > self._change and len(near) > 1:
            others = [p for p in near if p is not now_at and p["far"] < near[0]["far"] * 1.8 + 0.5]
            now_at = self._rng.choice(others) if others and self._rng.random() < 0.6 else near[0]
            self._change = now + self._rng.uniform(3, 7)
        self.who = (now_at["yaw"], now_at["pitch"])

    @property
    def present(self) -> bool:
        return bool(self.people)

    def __call__(self, now: float, dt: float, v: list[float]) -> list[float]:
        there = self.set["on"] and self.who is not None and now - self.seen < LOST
        if now - self.seen > LOST:
            self.people = []
        self.hold += ((1.0 if there else 0.0) - self.hold) * (1 - math.exp(-dt / (0.35 if there else 0.9)))
        if there and self.who:
            for i, limit in ((0, 60), (1, 25)):
                self.want[i] = min(limit, max(-limit, self.who[i]))
        for i, tau in ((0, 0.42), (1, 0.5)):  # the eyes go first, the head follows and does most of the way
            self.head[i] += (self.want[i] * (0.78 if i == 0 else 0.6) - self.head[i]) * (1 - math.exp(-dt / tau))
        return self.again(v)

    def again(self, v: list[float]) -> list[float]:
        k = self.hold * self.set["strength"] * (0.25 if v[THINKS] > 0.5 else 1.0)  # who thinks looks away
        if k < 0.01:
            return v
        out = list(v)
        out[TURN] = v[TURN] * (1 - 0.65 * k) + self.head[0] * k
        out[NOD] = v[NOD] * (1 - 0.45 * k) + self.head[1] * k
        out[X] = v[X] * (1 - k) + min(32.0, max(-32.0, self.want[0] - out[TURN])) * k
        out[Y] = v[Y] * (1 - k) + min(22.0, max(-22.0, self.want[1] - out[NOD])) * k
        if self.present:
            out[VISITOR] = 1.0
        return out
