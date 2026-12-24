"""Ready-made figures to begin with. The two examples of the Studio, Sir M. Visvesvaraya and Jonaki, come in two sizes each:

  table test   one Arduino and up to eight small servos lying on a table; the same wiring for both
  full figure  head, face, arms and hands on two servo boards; nearly the same wiring for both

Positions are where bare motors begin. On a real figure every motor gets its own points on the calibration page.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from . import figures, servos, signals

# movement -> how far a motor turns for it, in degrees from its middle, with rods and horns of equal length
USUAL: dict[str, list[tuple[float, float]]] = {
    "jaw": [(0, -15), (1, 20)], "wide": [(0, 0), (1, 35)], "round": [(0, 0), (1, 35)], "upper": [(0, 0), (1, 30)], "lower": [(0, 0), (1, 30)], "press": [(0, 0), (1, 20)], "smile": [(-1, -25), (0, 0), (1, 30)],
    "lidL": [(0, -30), (1, 30)], "lidR": [(0, -30), (1, 30)], "browL": [(-1, -20), (0, 0), (1, 25)], "browR": [(-1, -20), (0, 0), (1, 25)],
    "eyeX": [(-30, -30), (0, 0), (30, 30)], "eyeY": [(-20, -20), (0, 0), (20, 20)], "turn": [(-60, -60), (0, 0), (60, 60)], "nod": [(-30, -30), (0, 0), (30, 30)], "tilt": [(-25, -25), (0, 0), (25, 25)],
    "bodyTurn": [(-35, -35), (0, 0), (35, 35)], "bodyLean": [(-10, -10), (0, 0), (20, 20)], "bodyTilt": [(-15, -15), (0, 0), (15, 15)], "breath": [(0, -10), (1, 15)],
    "forward": [(-20, -60), (40, 0), (100, 60)], "out": [(0, -45), (45, 0), (90, 45)], "twist": [(-50, -70), (20, 0), (90, 70)], "elbow": [(0, -70), (70, 0), (140, 70)], "fore": [(-80, -80), (0, 0), (80, 80)],
    "wrist": [(-60, -60), (0, 0), (60, 60)], "side": [(-30, -30), (0, 0), (30, 30)], "thumb": [(0, -50), (1, 50)], "index": [(0, -60), (1, 60)], "middle": [(0, -60), (1, 60)], "ring": [(0, -60), (1, 60)], "little": [(0, -60), (1, 60)],
}
# degrees per second that look natural and are kind to the gears
CALM = {"jaw": 320, "wide": 300, "round": 300, "upper": 300, "lower": 300, "press": 300, "smile": 90, "lidL": 520, "lidR": 520, "browL": 140, "browR": 140, "eyeX": 420, "eyeY": 320, "turn": 110, "nod": 110, "tilt": 70,
        "bodyTurn": 40, "bodyLean": 30, "bodyTilt": 30, "breath": 30, "forward": 100, "out": 90, "twist": 140, "elbow": 150, "fore": 170, "wrist": 160, "side": 120, "thumb": 220, "index": 220, "middle": 220, "ring": 220, "little": 220}


def usual(signal: str) -> list[tuple[float, float]]:
    return USUAL.get(signal) or USUAL.get(signal[:-1]) or [(signals.BY_ID[signal].lo, -45), (signals.BY_ID[signal].hi, 45)]


def motor(name: str, follows: str | list, servo: str, board: str, port: str, way: int = 1, grow: float = 1, pace: float = 1, **more: Any) -> dict:
    """`way` -1 for a motor that is mounted the other way round, `grow` to make a small movement better visible."""
    f = [[follows, 1]] if isinstance(follows, str) else follows
    s, first = servos.BY_ID[servo], f[0][0]
    pts = more.pop("points", None) or usual(first)
    return {"id": more.pop("id", first), "name": name, "follows": f, "servo": servo, "board": board, "port": port, "points": [[x, s.middle + way * grow * a * s.per_degree] for x, a in pts],
            "speed": round(CALM.get(first, CALM.get(first[:-1], 200)) * pace), "ease": 0.15 if first in ("jaw", "lidL", "lidR", "eyeX", "eyeY", "wide", "round") else 0.45, "lag": s.lag, **more}


MOUTH = [["wide", 1], ["smile", 0.6], ["round", -1]]  # one motor pulls both corners apart and pushes them forward again
FINGERS = [["middle", 0.4], ["index", 0.2], ["ring", 0.2], ["little", 0.2]]
SIR, JONAKI = "Sir M. Visvesvaraya", "Jonaki"


def table(name: str, suits: str, about: str, pace: float, strength: float) -> dict:
    """Eight micro servos straight on the pins of an Arduino, for a first test without any figure."""
    b, s = "a", "sg90"
    return {
        "name": name, "suits": suits, "about": about, "strength": strength, "boards": [{"id": b, "kind": "arduino", "name": "Arduino"}],
        "motors": [
            motor("Jaw", "jaw", s, b, "D3", grow=1.3), motor("Head turns", "turn", s, b, "D4", pace=pace), motor("Head up and down", "nod", s, b, "D5", grow=1.5, pace=pace),
            motor("Eyes left and right", "eyeX", s, b, "D6", grow=1.4), motor("Eyelids", "lidL", s, b, "D7"),
            motor("Left elbow", "elbowL", s, b, "D8", pace=pace), motor("Right elbow", "elbowR", s, b, "D9", way=-1, pace=pace), motor("Right arm forward", "forwardR", s, b, "D10", way=-1, pace=pace),
        ],
        "lamps": [{"id": "ear", "name": "Lamp: listens", "board": b, "port": "D11", "when": "listening"}],
    }


def _arm(side: str, s: str, first: int, way: int, pace: float) -> list[dict]:
    b = "a"
    p = [f"2.{first + i}" for i in range(7)]
    return [
        motor(f"{side} shoulder forward", f"forward{s}", "ds5160", b, p[0], way, pace=pace), motor(f"{side} shoulder to the side", f"out{s}", "ds5160", b, p[1], way, pace=pace),
        motor(f"{side} upper arm turns", f"twist{s}", "ds3225", b, p[2], way, pace=pace), motor(f"{side} elbow", f"elbow{s}", "ds3225", b, p[3], way, pace=pace),
        motor(f"{side} forearm turns", f"fore{s}", "mg996r", b, p[4], way, pace=pace), motor(f"{side} wrist", f"wrist{s}", "mg996r", b, p[5], way, pace=pace),
        motor(f"{side} fingers", [[f"{n}{s}", k] for n, k in FINGERS], "mg996r", b, p[6], way, pace=pace, id=f"fingers{s}", points=[(0, -60), (1, 60)]),
    ]


def full(name: str, suits: str, about: str, pace: float, strength: float, upper_lip: bool, body: dict) -> dict:
    """Half a figure in life size: head and face on the first servo board, both arms on the second."""
    b = "a"
    head = [
        motor("Jaw", "jaw", "mg996r", b, "1.0"), motor("Mouth corners", MOUTH, "mg90s", b, "1.1", points=[(-1, -35), (0, 0), (1, 35)]),
        *([motor("Upper lip", "upper", "mg90s", b, "1.2")] if upper_lip else []),
        motor("Eyes left and right", "eyeX", "mg90s", b, "1.3"), motor("Eyes up and down", "eyeY", "mg90s", b, "1.4"), motor("Left eyelid", "lidL", "mg90s", b, "1.5"), motor("Right eyelid", "lidR", "mg90s", b, "1.6", way=-1),
        motor("Eyebrows", [["browL", 0.5], ["browR", 0.5]], "mg90s", b, "1.7", points=[(-1, -20), (0, 0), (1, 25)]),
        motor("Head turns", "turn", "ds3225", b, "1.8", pace=pace), motor("Head up and down", "nod", "ds3225", b, "1.9", pace=pace), motor("Head tilts", "tilt", "ds3225", b, "1.10", pace=pace), body,
    ]
    return {
        "name": name, "suits": suits, "about": about, "strength": strength,
        "boards": [{"id": b, "kind": "arduino", "name": "Arduino", "expanders": 2, "estop": "opens"}],
        "motors": [*head, *_arm("Left", "L", 0, 1, pace), *_arm("Right", "R", 8, -1, pace)],
        "lamps": [{"id": "ear", "name": "Lamp: listens", "board": b, "port": "D11", "when": "listening"}], "buttons": [{"board": b, "port": "A0", "do": "greet"}],
    }


READY: dict[str, tuple[str, str, Callable[[], dict]]] = {
    "sir-table": ("Sir M. Visvesvaraya, table test", "8 micro servos on an Arduino. Same wiring as Jonaki's table test.", lambda: table(
        "Sir M. Visvesvaraya, table test", SIR, "Eight micro servos on a table: jaw, head, eyes, eyelids and arms. He moves calmly and with dignity.", 0.8, 0.95)),
    "jonaki-table": ("Jonaki, table test", "8 micro servos on an Arduino. Same wiring as Sir M. Visvesvaraya's table test.", lambda: table(
        "Jonaki, table test", JONAKI, "Eight micro servos on a table: jaw, head, eyes, eyelids and arms. She moves in a lively, friendly way.", 1.15, 1.05)),
    "sir-full": ("Sir M. Visvesvaraya, full figure", "25 motors: face, head, breathing, arms and hands", lambda: full(
        "Sir M. Visvesvaraya, full figure", SIR, "Half a figure in life size: face, head, breathing, both arms and hands. He greets with folded hands.", 0.8, 0.95, False, motor("Breathing", "breath", "mg996r", "a", "1.11"))),
    "jonaki-full": ("Jonaki, full figure", "26 motors: face, head, body, arms and hands", lambda: full(
        "Jonaki, full figure", JONAKI, "Half a figure in life size behind a desk: face, head, body, both arms and hands. She greets with folded hands and points the way.", 1.1, 1.0, True, motor("Body turns", "bodyTurn", "ds5160", "a", "1.11"))),
    "head": ("Talking head", "10 motors: jaw, mouth, eyes, eyelids, brows and neck", lambda: {
        "name": "Talking head", "about": "A head with a neck. It suits every avatar, also photos and drawn characters.", "boards": [{"id": "a", "kind": "arduino", "name": "Arduino", "expanders": 1}],
        "motors": [m for m in full("", "", "", 1, 1, False, {})["motors"] if m.get("port", "").startswith("1.")]}),
    "jaw": ("Only the mouth", "1 motor: the simplest beginning", lambda: {
        "name": "Only the mouth", "about": "One motor opens and closes the mouth in time with the voice.", "boards": [{"id": "a", "kind": "arduino", "name": "Arduino"}], "motors": [motor("Jaw", "jaw", "mg996r", "a", "D3")]}),
}


def listing() -> list[dict]:
    return [{"id": k, "title": t, "about": a} for k, (t, a, _) in READY.items()]


def make(tid: str) -> dict:
    return figures.check(READY[tid][2]())
