"""What has been set on this PC, in one small file: animator.json."""

from __future__ import annotations

import copy
import json
import logging
import re
from pathlib import Path
from typing import Any

from ..paths import atomic_write

log = logging.getLogger("openavatar.site")
FILE = "animator.json"
EMPTY: dict[str, Any] = {
    "format": 1, "figure": "",
    # which avatar the figure copies. auto: whichever display is open on this PC · here: always this one · link: a display of another PC · none
    "follow": {"mode": "auto", "app": "", "display": "", "name": "", "url": "", "token": "", "key": "", "certificate": ""},
    "autostart": False,  # the program starts with the PC
    "begin": False,  # and the motors start by themselves
    "network": False,  # tablets in the building may open these pages, with the PIN
    "camera": {"on": False, "device": None, "wide": 70, "height": -0.3, "side": 0.0, "strength": 0.8},
    "sound": {"device": None, "volume": 1.0},
    "schedule": [],  # when shows are played
    "remind": 0,  # hours of movement after which a motor should be looked at; 0: never
}
_ID = re.compile(r"[\w:\-]{1,60}")


def _text(v: Any, n: int) -> str:
    return str(v or "").replace("\x00", "")[:n]


def _num(v: Any, lo: float, hi: float, other: float) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return other
    return min(hi, max(lo, f)) if f == f else other


def _device(d: Any) -> dict | None:
    return {"id": _text(d.get("id"), 200), "label": _text(d.get("label"), 200)} if isinstance(d, dict) and (d.get("id") or d.get("label")) else None


def _plan(x: Any) -> dict | None:
    if not isinstance(x, dict) or not re.fullmatch(r"[\w\-]{1,40}", _text(x.get("show"), 40)):
        return None
    when = x["when"] if x.get("when") in ("time", "every", "visitor") else "time"
    at = _text(x.get("at"), 5)
    days = sorted({int(d) for d in x.get("days") or [] if isinstance(d, int | float) and 0 <= d <= 6}) if isinstance(x.get("days"), list) else list(range(7))
    return {"show": x["show"], "on": bool(x.get("on", True)), "when": when, "at": at if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at) else "10:00", "days": days or list(range(7)), "minutes": int(_num(x.get("minutes"), 1, 600, 15))}


def check(d: Any) -> dict:
    out = copy.deepcopy(EMPTY)
    d = d if isinstance(d, dict) else {}
    dic = lambda k: d[k] if isinstance(d.get(k), dict) else {}  # noqa: E731
    out["figure"] = d["figure"] if isinstance(d.get("figure"), str) and re.fullmatch(r"[\w\-]{1,40}", d["figure"]) else ""
    f = dic("follow")
    out["follow"] = {"mode": f.get("mode") if f.get("mode") in ("auto", "here", "link", "none") else "auto", "app": f.get("app") if f.get("app") in ("studio", "runner") else "", "display": _text(f.get("display"), 60) if _ID.fullmatch(_text(f.get("display"), 60)) else "",
                     "name": _text(f.get("name"), 120), "url": _text(f.get("url"), 300), "token": _text(f.get("token"), 100), "key": _text(f.get("key"), 64), "certificate": _text(f.get("certificate"), 8000)}
    for k in ("autostart", "begin", "network"):
        out[k] = bool(d.get(k))
    c = dic("camera")
    out["camera"] = {"on": bool(c.get("on")), "device": _device(c.get("device")), "wide": round(_num(c.get("wide"), 30, 170, 70)), "height": round(_num(c.get("height"), -2.5, 2.5, -0.3), 2), "side": round(_num(c.get("side"), -3, 3, 0), 2), "strength": round(_num(c.get("strength"), 0, 1, 0.8), 2)}
    s = dic("sound")
    out["sound"] = {"device": _device(s.get("device")), "volume": round(_num(s.get("volume"), 0, 1.5, 1), 2)}
    out["schedule"] = [p for x in (d.get("schedule") if isinstance(d.get("schedule"), list) else []) if (p := _plan(x))][:40]
    out["remind"] = int(_num(d.get("remind"), 0, 100000, 0))
    return out


class Site:
    def __init__(self, file: Path):
        self._file = file
        try:
            raw = json.loads(file.read_text("utf-8"))
        except FileNotFoundError:
            raw = {}
        except (OSError, ValueError):
            keep = file.with_name(f"{file.stem}.damaged.json")
            log.error("the settings of this PC were damaged; they are kept as %s", keep.name)
            file.replace(keep)
            raw = {}
        self.d = check(raw)

    def __getitem__(self, key: str) -> Any:
        return self.d[key]

    def change(self, **new: Any) -> None:
        self.d = check({**self.d, **new})
        atomic_write(self._file, json.dumps(self.d, ensure_ascii=False, indent=1), 0o600)

    def public(self) -> dict:
        f = {k: v for k, v in self.d["follow"].items() if k not in ("token", "certificate", "key")}
        return {**self.d, "follow": f}
