"""3D characters: the ones that come with the app, and the curator's own. Own models are made ready for speaking in the
Studio (ui/src/avatars/own); here they are checked, named and kept with the other project files."""

from __future__ import annotations

import json
import secrets
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .db import new_id
from .paths import Paths

if TYPE_CHECKING:
    from .core import Core

KINDS = ("3d", "vrm", "bust")
_SIDE = ["Shoulder", "Arm", "ForeArm", "Hand", *(f"Hand{f}{i}" for f in ("Thumb", "Index", "Middle", "Ring", "Pinky") for i in (1, 2, 3)), "UpLeg", "Leg", "Foot", "ToeBase"]
BONES = {"Hips", "Spine", "Spine1", "Spine2", "Neck", "Head", *(s + b for s in ("Left", "Right") for b in _SIDE)}


class BadModel(ValueError):
    """The file cannot be used; the message says why."""


def folders(paths: Paths) -> list[Path]:
    """Ready-made characters: shipped with the app, dropped in as packs, or carried by a project."""
    return [d for p in paths.packs() for d in (p / "avatars",) if d.is_dir()]


def shipped(paths: Paths) -> list[dict]:
    out = []
    for d in folders(paths):
        for f in sorted(d.glob("*.json")):
            m = json.loads(f.read_text(encoding="utf-8"))
            out.append({**m, "id": f"builtin:{f.stem}", "model": f"builtin:{f.stem}", "kind": "3d", "picture": f"/avatars/{f.stem}.webp", "own": False})
    return out


def check_file(name: str, raw: bytes) -> None:
    ok = {"glb": raw[:4] == b"glTF", "vrm": raw[:4] == b"glTF", "webp": raw[:4] == b"RIFF" and raw[8:12] == b"WEBP", "png": raw[:8] == b"\x89PNG\r\n\x1a\n",
          "jpg": raw[:3] == b"\xff\xd8\xff", "json": raw.lstrip()[:1] in (b"{", b"[")}.get(name.rsplit(".", 1)[-1], False)
    if not ok:
        raise BadModel("This file is damaged or not of the expected type.")


def read(raw: bytes) -> dict[str, Any]:
    """What is in a GLB or VRM file, and can it speak as it is?"""
    check_file("x.glb", raw)
    try:
        n = int.from_bytes(raw[12:16], "little")
        g = json.loads(raw[20 : 20 + n])
    except (ValueError, IndexError) as e:
        raise BadModel("This 3D model is damaged.") from e
    names = {t for m in g.get("meshes", []) for t in (m.get("extras") or {}).get("targetNames", [])}
    names |= {t for m in g.get("meshes", []) for p in m.get("primitives", []) for t in (p.get("extras") or {}).get("targetNames", [])}
    nodes = g.get("nodes", [])
    bones = {str(x.get("name", "")).replace("mixamorig:", "").replace("mixamorig", "") for x in nodes}
    vrm = bool({"VRMC_vrm", "VRM"} & set(g.get("extensions", {})))
    bust = any("bust" in (x.get("extras") or {}) for x in nodes)
    kind = "vrm" if vrm else "bust" if bust else "3d"
    speaks = vrm or "viseme_aa" in names
    return {"kind": kind, "ready": vrm or bust or bones >= BONES, "speaks": speaks, "shapes": len(names),
            "triangles": sum(g["accessors"][p["indices"]]["count"] // 3 for m in g.get("meshes", []) for p in m.get("primitives", []) if "indices" in p)}


# ------------------------------------------------------------------ the curator's own
def own(core: Core) -> list[dict]:
    used: dict[str, list[str]] = {}
    for a in core.avatars():
        used.setdefault(a["look"].get("model", ""), []).append(a["name"])
    out = []
    for r in core.db.all("SELECT * FROM characters ORDER BY created"):
        d = json.loads(r["data"])
        pic = d.get("picture", "")
        out.append({**d, "id": f"own:{r['id']}", "name": r["name"], "own": True, "used": used.get(d["model"], []), "picture": f"/api/assets/{pic[6:]}" if pic else ""})
    return out


def keep(core: Core, raw: bytes, ext: str) -> str:
    """Stores a file among the project files under a name that nobody can guess."""
    name = secrets.token_urlsafe(12) + ext
    check_file(name, raw)
    (core.paths.assets / name).write_bytes(raw)
    return f"asset:{name}"


def add(core: Core, raw: bytes, ext: str, name: str, gender: str, picture: bytes | None = None, about: str = "") -> dict:
    info = read(raw)
    if not info["ready"]:
        raise BadModel("This model still needs a skeleton or a face that can speak. Add it in the Studio, under Avatars; the Studio prepares it.")
    d = {"gender": gender if gender in ("F", "M") else "F", "kind": info["kind"], "model": keep(core, raw, ".vrm" if info["kind"] == "vrm" else ".glb"),
         "picture": keep(core, picture, ".webp") if picture else "", "about": about[:200], "speaks": info["speaks"], "triangles": info["triangles"], "size": len(raw)}
    cid = new_id()
    core.db.run("INSERT INTO characters(id,name,data,created) VALUES(?,?,?,?)", (cid, name.strip()[:60] or "My character", json.dumps(d, ensure_ascii=False), time.time()))
    return next(c for c in own(core) if c["id"] == f"own:{cid}")


def adopt(core: Core, name: str, gender: str, kind: str, model: str, picture: str) -> None:
    """A model that came in with an imported avatar joins the list."""
    d = {"gender": gender, "kind": kind if kind in KINDS else "3d", "model": model, "picture": picture, "about": "", "speaks": True}
    core.db.run("INSERT INTO characters(id,name,data,created) VALUES(?,?,?,?)", (new_id(), name[:60], json.dumps(d, ensure_ascii=False), time.time()))


def change(core: Core, cid: str, name: str | None, gender: str | None) -> bool:
    r = core.db.one("SELECT * FROM characters WHERE id=?", (cid.removeprefix("own:"),))
    if not r:
        return False
    d = json.loads(r["data"])
    if gender in ("F", "M"):
        d["gender"] = gender
    core.db.run("UPDATE characters SET name=?, data=? WHERE id=?", ((name or r["name"]).strip()[:60] or r["name"], json.dumps(d, ensure_ascii=False), r["id"]))
    return True


def remove(core: Core, cid: str) -> list[str]:
    """Takes a model off the list and deletes its files. Returns the avatars that still need it; then nothing is deleted."""
    c = next((x for x in own(core) if x["id"] == "own:" + cid.removeprefix("own:")), None)
    if not c:
        raise KeyError(cid)
    if c["used"]:
        return c["used"]
    core.db.run("DELETE FROM characters WHERE id=?", (c["id"][4:],))
    for f in (c["model"][6:], c["picture"].rsplit("/", 1)[-1]):
        if f:
            (core.paths.assets / f).unlink(missing_ok=True)
    return []
