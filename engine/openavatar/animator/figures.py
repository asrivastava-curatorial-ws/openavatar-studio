"""A figure: its boards, its motors, and which movement of the avatar each motor follows. One JSON file per figure (.oaf).

A motor knows a few calibration points, [movement, position]: "straight ahead is 1500 µs, 45° to his left is 2000 µs".
Between the points it moves in proportion. Its ends are never passed, whatever the avatar does.
"""

from __future__ import annotations

import copy
import json
import logging
import re
import time
from pathlib import Path
from typing import Any

from ..db import new_id
from ..paths import atomic_write
from . import servos, signals

log = logging.getLogger("openavatar.figures")
FORMAT = 1
ENDING = ".oaf"
_ID = re.compile(r"[\w\-]{1,40}")

# kind of board -> what it is called, unit of its positions, and how it is reached
KINDS: dict[str, dict[str, str]] = {
    "arduino": {"name": "Arduino Uno or Nano", "unit": "µs", "via": "usb"},
    "mega": {"name": "Arduino Mega 2560", "unit": "µs", "via": "usb"},
    "pico": {"name": "Raspberry Pi Pico", "unit": "µs", "via": "usb"},
    "esp32": {"name": "ESP32", "unit": "µs", "via": "usb"},
    "maestro": {"name": "Pololu Maestro", "unit": "µs", "via": "usb"},
    "feetech": {"name": "Feetech STS/SMS motors on a data line", "unit": "°", "via": "usb"},
    "dynamixel": {"name": "Dynamixel X motors on a data line", "unit": "°", "via": "usb"},
    "dmxpro": {"name": "DMX, Enttec USB Pro", "unit": "%", "via": "usb"},
    "artnet": {"name": "DMX, Art-Net over the network", "unit": "%", "via": "net"},
    "osc": {"name": "Own controller, OSC over the network", "unit": "%", "via": "net"},
    "simulated": {"name": "Simulated board", "unit": "µs", "via": ""},
}
OWN = ("arduino", "mega", "pico", "esp32")  # boards that run our own program
BAUD = {"feetech": 1_000_000, "dynamixel": 57_600}


class BadFigure(ValueError):
    """The message is shown to the user."""


def _text(v: Any, n: int) -> str:
    return re.sub(r"[\x00-\x1f]+", " ", str(v or ""))[:n].strip()


def _num(v: Any, lo: float, hi: float, other: float) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return other
    return min(hi, max(lo, f)) if f == f else other


def _list(d: dict, k: str) -> list[dict]:
    return [x for x in d.get(k) or [] if isinstance(x, dict)] if isinstance(d.get(k), list) else []


def unit(kind: str) -> str:
    return KINDS.get(kind, KINDS["simulated"])["unit"]


def span(kind: str) -> tuple[float, float]:
    """No position outside this is ever sent."""
    return {"µs": (400.0, 2600.0), "°": (0.0, 360.0), "%": (0.0, 100.0)}[unit(kind)]


def _board(b: dict) -> dict:
    kind = b.get("kind") if b.get("kind") in KINDS else "simulated"
    return {
        "id": b["id"] if isinstance(b.get("id"), str) and _ID.fullmatch(b["id"]) else new_id(), "kind": kind, "name": _text(b.get("name"), 60) or KINDS[kind]["name"],
        "serial": _text(b.get("serial"), 80),  # by this number the same board is found again in another socket
        "port": _text(b.get("port"), 160), "host": _text(b.get("host"), 100), "net_port": int(_num(b.get("net_port"), 0, 65535, 0)), "universe": int(_num(b.get("universe"), 0, 32767, 0)),
        "baud": int(_num(b.get("baud"), 9600, 4_500_000, BAUD.get(kind, 115200))), "expanders": int(_num(b.get("expanders"), 0, 4, 0)),
        "hz": int(_num(b.get("hz"), 40, 330, 50)), "estop": b.get("estop") if b.get("estop") in ("none", "opens", "closes") else "none", "relay": bool(b.get("relay")),
    }


def ends(points: list[list[float]], kind: str) -> list[float]:
    lo, hi = span(kind)
    at = [p[1] for p in points]
    return [max(lo, min(at)), min(hi, max(at))]


def _motor(m: dict, boards: dict[str, dict]) -> dict:
    servo = servos.BY_ID.get(str(m.get("servo")), servos.BY_ID["sg90"])
    kind = boards[m["board"]]["kind"] if m.get("board") in boards else "simulated"
    lo, hi = span(kind)
    follows = []
    for f in m.get("follows") or []:
        if isinstance(f, list | tuple) and len(f) == 2 and f[0] in signals.INDEX and f[0] not in [x[0] for x in follows]:
            follows.append([f[0], round(_num(f[1], -5, 5, 1), 3)])
    points = sorted({round(_num(p[0], -1000, 1000, 0), 3): round(_num(p[1], lo, hi, (lo + hi) / 2), 1) for p in m.get("points") or [] if isinstance(p, list | tuple) and len(p) == 2}.items())[:9]
    if len(points) < 2:
        points = [(0.0, servo.middle if kind != "simulated" or servo.kind == "pwm" else 1500.0), (1.0, servo.middle + 20 * servo.per_degree)]
    pts = [list(p) for p in points]
    e = m.get("ends")
    e = [round(_num(e[0], lo, hi, lo), 1), round(_num(e[1], lo, hi, hi), 1)] if isinstance(e, list | tuple) and len(e) == 2 else ends(pts, kind)
    return {
        "id": m["id"] if isinstance(m.get("id"), str) and _ID.fullmatch(m["id"]) else new_id(), "name": _text(m.get("name"), 60) or (signals.BY_ID[follows[0][0]].name if follows else "Motor"),
        "on": bool(m.get("on", True)), "board": m["board"] if m.get("board") in boards else "", "port": _text(m.get("port"), 12), "servo": servo.id,
        "follows": follows[:4], "points": pts, "ends": sorted(e),
        "speed": round(_num(m.get("speed"), 0, 2000, 0), 1),  # degrees per second, 0: as fast as this motor can
        "ease": round(_num(m.get("ease"), 0, 1, 0.3), 2),  # 0 starts and stops at once, 1 very softly
        "strength": round(_num(m.get("strength"), 0, 3, 1), 2), "lag": int(_num(m.get("lag"), 0, 400, servo.lag)),
        "tested": bool(m.get("tested")),  # somebody has looked at the real motor and approved its points
    }


def _lamp(x: dict, boards: dict[str, dict]) -> dict:
    return {"id": x["id"] if isinstance(x.get("id"), str) and _ID.fullmatch(x["id"]) else new_id(), "name": _text(x.get("name"), 60) or "Lamp", "board": x["board"] if x.get("board") in boards else "",
            "port": _text(x.get("port"), 12), "when": x["when"] if x.get("when") in signals.INDEX else "listening", "not": bool(x.get("not")), "dark": round(_num(x.get("dark"), 0, 100, 0)), "bright": round(_num(x.get("bright"), 0, 100, 100)),
            "fade": round(_num(x.get("fade"), 0, 10, 0.4), 2)}


def _button(x: dict, boards: dict[str, dict]) -> dict:
    do = _text(x.get("do"), 60)
    return {"board": x["board"] if x.get("board") in boards else "", "port": _text(x.get("port"), 12), "do": do if re.fullmatch(r"show:[\w\-]{1,40}|greet|rest|stop", do) else "greet"}


def check(d: Any) -> dict:
    """Any input becomes a complete, safe figure. Unknown things are left out."""
    d = d if isinstance(d, dict) else {}
    boards = {}
    for b in _list(d, "boards")[:16]:
        x = _board(b)
        boards.setdefault(x["id"], x)
    motors: dict[str, dict] = {}
    for m in _list(d, "motors")[:128]:
        x = _motor(m, boards)
        motors.setdefault(x["id"], x)
    return {
        "openavatar_figure": FORMAT, "id": d["id"] if isinstance(d.get("id"), str) and _ID.fullmatch(d["id"]) else new_id(), "name": _text(d.get("name"), 80) or "Figure", "about": _text(d.get("about"), 600),
        "suits": _text(d.get("suits"), 80), "boards": list(boards.values()), "motors": list(motors.values()), "lamps": [_lamp(x, boards) for x in _list(d, "lamps")[:64]], "buttons": [_button(x, boards) for x in _list(d, "buttons")[:16]],
        "strength": round(_num(d.get("strength"), 0.1, 1.5, 1), 2),  # size of all movements except the jaw
        "early": int(_num(d.get("early"), -200, 400, 0)),  # fine adjustment of the lips: how much earlier (ms) than calculated
        "rest_after": int(_num(d.get("rest_after"), 0, 3600, 180)),  # seconds without anything to do until the motors rest; 0 never
        "updated": round(_num(d.get("updated"), 0, 1e11, 0), 3),
    }


def problems(f: dict) -> list[str]:
    """What still has to be done before the motors can move."""
    out, used = [], {}
    names = {b["id"]: b["name"] for b in f["boards"]}
    for m in f["motors"]:
        if not m["on"]:
            continue
        if not m["board"] or not m["port"]:
            out.append(f"{m['name']}: choose a board and a socket.")
            continue
        at = (m["board"], m["port"])
        if at in used:
            out.append(f"{m['name']} and {used[at]} use the same socket: {names[m['board']]}, {m['port']}.")
        used.setdefault(at, m["name"])
        if not m["follows"]:
            out.append(f"{m['name']}: choose the movement it follows.")
    return out


# ---------------------------------------------------------------- the collection on this PC
class Figures:
    def __init__(self, folder: Path):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)

    def _file(self, fid: str) -> Path:
        if not _ID.fullmatch(fid):
            raise BadFigure("This figure does not exist.")
        return self.folder / f"{fid}{ENDING}"

    def all(self) -> list[dict]:
        out = []
        for f in sorted(self.folder.glob(f"*{ENDING}")):
            try:
                d = self.get(f.stem)
                out.append({"id": d["id"], "name": d["name"], "about": d["about"], "suits": d["suits"], "motors": len(d["motors"]), "boards": len(d["boards"]), "updated": d["updated"]})
            except (BadFigure, OSError, ValueError) as e:
                log.warning("the figure %s cannot be read: %s", f.name, e)
        return sorted(out, key=lambda x: x["name"].lower())

    def get(self, fid: str) -> dict:
        try:
            d = json.loads(self._file(fid).read_text("utf-8"))
        except FileNotFoundError:
            raise BadFigure("This figure does not exist.") from None
        return {**check(d), "id": fid}

    def save(self, d: dict) -> dict:
        out = check({**d, "updated": time.time()})
        atomic_write(self._file(out["id"]), json.dumps(out, ensure_ascii=False, indent=1))
        return out

    def delete(self, fid: str) -> None:
        self._file(fid).unlink(missing_ok=True)

    def take(self, raw: bytes) -> dict:
        """A file from another PC. It becomes a figure of its own; nothing here is replaced."""
        try:
            d = json.loads(raw.decode("utf-8-sig"))
        except (UnicodeDecodeError, ValueError):
            raise BadFigure("This is not a figure file.") from None
        if not isinstance(d, dict) or "openavatar_figure" not in d:
            raise BadFigure("This is not a figure file.")
        if _num(d["openavatar_figure"], 0, 1e6, 0) > FORMAT:
            raise BadFigure("This figure was made with a newer version of the Animator. Please update this one.")
        return self.save({**copy.deepcopy(d), "id": new_id()})
