"""What has been set on this PC. Projects come and go; this stays.

Everything is in one small file, runner.json, so that it can be copied to other kiosks of the same kind.
"""

from __future__ import annotations

import copy
import json
import logging
import re
import socket
from pathlib import Path
from typing import Any

from ..core import DEFAULTS, STAGE
from ..db import new_id
from ..dialogue import desk
from ..paths import atomic_write

log = logging.getLogger("openavatar.site")
FILE = "runner.json"
EMPTY: dict[str, Any] = {
    "format": 1, "id": "", "name": "",
    "playing": "", "played": "",  # folder of the project in the library: now, and at the start before this one
    "kiosk": True, "autostart": False,
    "screens": [],  # which display fills which monitor
    "displays": {},  # changes made here to a display of the project
    "sound": {},  # microphone, speaker and loudness of a display
    "tokens": {},  # the links of the displays; they stay the same when the project is updated
    "desk": {},  # front desk facts changed here
    "hours": {"on": False, "days": {}},  # outside these hours the displays are dark and hear nothing
    "settings": {},  # engine settings that differ from the project's
    "links": {},  # displays that run on another PC and are shown here
    "pairs": [],  # Studios that may send projects
}
COPIED = ("kiosk", "autostart", "screens", "displays", "sound", "hours", "settings")  # what another kiosk may take over; no names, links or keys
_ID = re.compile(r"[\w:\-]{1,60}")


def _text(v: Any, n: int) -> str:
    return str(v or "").replace("\x00", "")[:n]


def _num(v: Any, lo: float, hi: float, other: float) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return other
    return min(hi, max(lo, f)) if f == f else other


def _monitor(m: Any) -> dict | None:
    """How a monitor is recognised again: by its number, else by its name and size, else by its place."""
    if not isinstance(m, dict):
        return None
    return {"id": int(_num(m.get("id"), -(2**53), 2**53, 0)), "label": _text(m.get("label"), 120), **{k: int(_num(m.get(k), -100000, 100000, 0)) for k in ("x", "y", "width", "height")}}


def _screen(s: Any) -> dict | None:
    if not isinstance(s, dict) or not _ID.fullmatch(_text(s.get("display"), 60)):
        return None
    a = s.get("area")
    area = None
    if a == "all":  # one picture across all monitors, for 3D projectors and video walls
        area = "all"
    elif isinstance(a, list) and len(a) == 4:
        x, y, w, h = (int(_num(v, -100000, 100000, 0)) for v in a)
        area = [x, y, max(64, w), max(64, h)]
    return {"display": s["display"], "monitor": _monitor(s.get("monitor")), "area": area}


def _device(d: Any) -> dict | None:
    return {"id": _text(d.get("id"), 200), "label": _text(d.get("label"), 200)} if isinstance(d, dict) and (d.get("id") or d.get("label")) else None


def check(d: dict) -> dict:
    out = copy.deepcopy(EMPTY)
    d = d if isinstance(d, dict) else {}
    dic = lambda k: d[k] if isinstance(d.get(k), dict) else {}  # noqa: E731
    out["id"] = d["id"] if isinstance(d.get("id"), str) and re.fullmatch(r"[0-9a-f]{12}", d["id"]) else ""
    out["name"] = _text(d.get("name"), 60).strip()
    for k in ("playing", "played"):
        out[k] = d[k] if isinstance(d.get(k), str) and re.fullmatch(r"\w{1,40}/[\w.\-]{1,60}", d[k]) else ""
    for k in ("kiosk", "autostart"):
        out[k] = bool(d.get(k, EMPTY[k]))
    out["screens"] = [x for s in (d.get("screens") if isinstance(d.get("screens"), list) else []) if (x := _screen(s))][:12]
    out["displays"] = {k: {x: v for x, v in c.items() if x in STAGE} for k, c in dic("displays").items() if _ID.fullmatch(k) and isinstance(c, dict)}
    out["sound"] = {k: {"mic": _device(s.get("mic")), "speaker": _device(s.get("speaker")), "volume": round(_num(s.get("volume"), 0, 1.5, 1.0), 2)} for k, s in dic("sound").items() if _ID.fullmatch(k) and isinstance(s, dict)}
    out["tokens"] = {k: v for k, v in dic("tokens").items() if _ID.fullmatch(k) and isinstance(v, str) and re.fullmatch(r"[\w\-]{16,64}", v)}
    out["desk"] = {k: {"facts": desk.check(v.get("facts")), "basis": _text(v.get("basis"), 64)} for k, v in dic("desk").items() if _ID.fullmatch(k) and isinstance(v, dict)}
    out["hours"] = {"on": bool(dic("hours").get("on")), "days": desk.check({"hours": dic("hours").get("days")})["hours"]}
    out["settings"] = {k: v for k, v in dic("settings").items() if k in DEFAULTS and isinstance(v, dict)}
    out["links"] = {k: {"name": _text(v.get("name"), 80), "url": _text(v.get("url"), 300), "key": _text(v.get("key"), 64), "from": _text(v.get("from"), 60)} for k, v in dic("links").items()
                    if _ID.fullmatch(k) and isinstance(v, dict) and re.match(r"https://[\w.\-\[\]:]+/stage/", _text(v.get("url"), 300))}
    out["pairs"] = [{"id": _text(p.get("id"), 40), "name": _text(p.get("name"), 80), "key": _text(p.get("key"), 64), "since": _num(p.get("since"), 0, 1e11, 0), "seen": _num(p.get("seen"), 0, 1e11, 0)}
                    for p in (d.get("pairs") if isinstance(d.get("pairs"), list) else []) if isinstance(p, dict) and p.get("id") and p.get("key")][:20]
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
        self._d = check(raw)
        if not self._d["id"]:  # by this a paired Studio knows the kiosk, whatever its name or address is
            self.change(id=new_id())

    def __getitem__(self, key: str) -> Any:
        return self._d[key]

    @property
    def name(self) -> str:
        return self._d["name"] or socket.gethostname().split(".")[0]

    def change(self, **new: Any) -> None:
        self._d = check({**self._d, **new})
        atomic_write(self._file, json.dumps(self._d, ensure_ascii=False, indent=1), 0o600)

    def copied(self) -> dict:
        """For other kiosks of the same kind."""
        return {"openavatar_runner": 1, **{k: copy.deepcopy(self._d[k]) for k in COPIED}}

    def take(self, d: dict) -> None:
        if d.get("openavatar_runner") != 1:
            raise ValueError("This is not a file with the settings of a Runner.")
        self.change(**{k: d[k] for k in COPIED if k in d})
