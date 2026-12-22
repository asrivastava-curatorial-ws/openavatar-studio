"""Ready-made examples: an avatar with its character, notes, prepared answers and display, added with one click and then changed freely."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from .paths import PACKAGE

if TYPE_CHECKING:
    from .core import Core

FOLDER = PACKAGE / "data" / "examples"


def _read(eid: str) -> dict[str, Any]:
    f = FOLDER / eid / "example.json"
    if not eid.isalnum() or not f.is_file():
        raise KeyError(eid)
    return json.loads(f.read_text(encoding="utf-8"))


def all_examples(core: Core) -> list[dict[str, Any]]:
    out = []
    for f in sorted(FOLDER.glob("*/example.json"), reverse=True):
        d = _read(f.parent.name)
        mine = core.db.get(f"example:{f.parent.name}")
        out.append({"id": f.parent.name, "title": d["title"], "about": d["about"], "picture": f"/avatars/{d['picture']}.webp", "languages": d["avatar"]["languages"],
                    "next": d["next"], "avatar": mine if mine and core.avatar(mine) else None})
    return out


def add(core: Core, eid: str) -> dict[str, str]:
    """Everything it needs, as ordinary items the curator can edit or delete."""
    d = _read(eid)
    cid = core.knowledge.create_collection(d["collection"]["name"], d["collection"]["description"])
    for f in sorted((FOLDER / eid).glob("*.pdf")):
        core.knowledge.add_document(cid, f.name, f.read_bytes())
    for q in d["faqs"]:
        core.knowledge.save_faq(cid, q["lang"], q["question"], q["answer"], q.get("variants", []))
    look = d["avatar"]
    aid = core.save_avatar(None, {**look, "answers": {**look["answers"], "knowledge": [cid]}})
    sid = core.save_stage(None, {**d["stage"], "avatar": aid})
    core.db.set(f"example:{eid}", aid)
    return {"avatar": aid, "stage": sid, "collection": cid}
