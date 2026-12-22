"""The project file (.oav): one or more displays with everything they need, saved by the Studio and played by the Runner.

It is an ordinary zip file. `project.json` says what is in it and holds a checksum for every other file. Documents travel as the
passages that were read from them, so that a kiosk needs no Tesseract and reads nothing twice. Nothing in it is a program.
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import re
import secrets
import shutil
import sqlite3
import time
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from . import __version__, characters, languages
from .db import Database, new_id
from .knowledge.store import index_text
from .paths import atomic_write, free_gb
from .runtime import catalog
from .tts.hub import NoVoice

if TYPE_CHECKING:
    from .core import Core

log = logging.getLogger("openavatar.project")
FORMAT, KIND, SUFFIX = 1, "openavatar-project", ".oav"
Tell = Callable[[float, str], None]
DENSE = (".glb", ".vrm", ".webp", ".png", ".jpg", ".pdf", ".onnx", ".npy", ".mp3", ".ogg")  # squeezing these again gains nothing
VOICE_FILES = ("voice.json", "pack.json", "encoder.onnx", "decoder.onnx", "vocoder.onnx")
SETTINGS = ("answering", "hearing", "speaking", "meaning", "privacy")  # how the Studio had it; the Runner may decide otherwise


class BadProject(ValueError):
    """The file cannot be used; the message says why."""


def _quiet(_f: float, _t: str) -> None:
    return None


# ---------------------------------------------------------------- what is published
def every(core: Core) -> list[dict]:
    return [_row(r) for r in core.db.all("SELECT * FROM projects ORDER BY created")]


def get(core: Core, pid: str) -> dict | None:
    r = core.db.one("SELECT * FROM projects WHERE id=?", (pid,))
    return _row(r) if r else None


def _row(r: dict) -> dict:
    return {"displays": [], "voices": True, "documents": True, "version": 0, "saved": 0, "print": "", **json.loads(r["data"]), "id": r["id"], "name": r["name"], "created": r["created"], "updated": r["updated"]}


def save(core: Core, pid: str | None, change: dict) -> dict:
    old = get(core, pid) if pid else None
    d = {**(old or _row({"data": "{}", "id": "", "name": "", "created": 0, "updated": 0})), **{k: v for k, v in change.items() if k in ("displays", "voices", "documents", "version", "saved", "print")}}
    name = str(change.get("name") or (old or {}).get("name") or "").strip()[:80] or "My project"
    keep = {"displays": [str(x)[:40] for x in d["displays"] or []][:20], "voices": bool(d["voices"]), "documents": bool(d["documents"]), "version": int(d["version"]), "saved": float(d["saved"]), "print": str(d["print"])}
    now, pid = time.time(), pid or new_id()
    core.db.run("INSERT INTO projects VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name, data=excluded.data, updated=excluded.updated", (pid, name, json.dumps(keep), now, now))
    return get(core, pid)  # type: ignore[return-value]


def remove(core: Core, pid: str) -> None:
    core.db.run("DELETE FROM projects WHERE id=?", (pid,))


# ---------------------------------------------------------------- what goes in
def content(core: Core, p: dict) -> dict[str, Any]:
    """The displays, and all that hangs on them."""
    stages, avatars, first = [], {}, next(iter(core.avatars()), None)
    for sid in p["displays"]:
        s = core.stage(sid)
        a = (core.avatar(s["avatar"]) or first) if s else None
        if s and a:
            avatars[a["id"]] = a
            stages.append({**{k: v for k, v in s.items() if k not in ("token", "created", "updated")}, "avatar": a["id"]})
    cols = [c for x in dict.fromkeys(x for a in avatars.values() for x in a["answers"]["knowledge"]) if (c := core.db.one("SELECT * FROM collections WHERE id=?", (x,)))]
    spoken = dict.fromkeys(str(a["voice"].get(lang) or "")[6:] for a in avatars.values() for lang in a["languages"] if str(a["voice"].get(lang) or "").startswith("clone:"))
    clones = [r for v in spoken if (r := core.db.one("SELECT * FROM voices WHERE id=?", (v,))) and (core.paths.voices / f"{v}.wav").is_file()]
    return {"stages": stages, "avatars": list(avatars.values()), "collections": cols, "clones": clones}


def files_of(look: dict) -> list[str]:
    """Uploaded files that a look refers to: a model, a photo, a background."""
    return sorted({m for m in re.findall(r"asset:([\w\-]+\.\w+)", json.dumps(look))})


def needs(core: Core, avatars: list[dict]) -> dict[str, Any]:
    """What a PC must have to play these avatars as they are played here: items of the catalogue."""
    items: dict[str, None] = {}
    for a in avatars:
        for lang in a["languages"]:
            ear = core.stt.pick(lang) or core.settings["hearing"].get(lang)
            for want in {"nemotron": ("hear-nemotron",), "omnilingual": ("hear-omnilingual",)}.get(str(ear), ()):
                items[want] = None
            try:
                v = core.voice_of(a, lang)
                vid = core.tts.pick(v["voice"], lang, v["gender"])
            except NoVoice:
                vid = {"kn": "indic-kn:", "as": "indic-as:"}.get(lang, "supertonic:")
            engine = core.tts.clone_engine(lang) if vid.startswith("clone:") else vid.partition(":")[0]
            for want in {"supertonic": ("speak-supertonic",), "kokoro": ("speak-kokoro",), "indic-kn": ("voice-kn-indictts",), "indic-as": ("voice-as-indictts",),
                         "pocket": ("clone-pocket", "speak-supertonic"), "zonos": ("clone-zonos",)}.get(str(engine), ()):
                items[want] = None
    model = core.local_model()
    answer = next((i.id for i in catalog.ITEMS if i.kind == "answer" and i.ollama == model), "")
    return {"items": list(items), "answer": answer, "model": model, "languages": [c for c in languages.LANGUAGES if any(c in a["languages"] for a in avatars)],
            "documents": any(core.db.one("SELECT 1 FROM documents WHERE collection_id=?", (c,)) for a in avatars for c in a["answers"]["knowledge"])}


def carried(core: Core, wanted: list[str]) -> dict[str, Path]:
    """Folders of the voices that cannot be downloaded and therefore go into the file."""
    out = {}
    for iid in wanted:
        if catalog.BY_ID[iid] in catalog.CARRIED:
            d = next((b / iid for b in (*core.paths.packs(), core.paths.speech_models) if (b / iid / "vocoder.onnx").is_file()), None)
            if d:
                out[iid] = d
    return out


def stamp(core: Core, p: dict) -> str:
    """Changes when anything in the project has been edited."""
    c = content(core, p)
    marks = [[s["id"], core.stage(s["id"])["updated"]] for s in c["stages"]] + [[a["id"], a["updated"]] for a in c["avatars"]] + [p["name"], p["voices"], p["documents"]]
    for col in c["collections"]:
        marks += [[d["id"], d["sha256"], d["status"]] for d in core.knowledge.documents(col["id"])] + [[q["id"], q["updated"]] for q in core.knowledge.faqs(col["id"])]
    return hashlib.sha256(json.dumps(marks, sort_keys=True).encode()).hexdigest()[:24]


def overview(core: Core, p: dict) -> dict[str, Any]:
    """For the Publish page: what goes in, how big it gets, and what to look at first."""
    c = content(core, p)
    n = needs(core, c["avatars"])
    voices = carried(core, n["items"])
    size, docs, waiting, failed, passages, faqs = 0, [], [], [], 0, 0
    for a in c["avatars"]:
        size += sum(f.stat().st_size for f, _ in _look_files(core, a["look"]))
    for col in c["collections"]:
        faqs += len(core.knowledge.faqs(col["id"]))
        passages += core.db.one("SELECT count(*) n FROM chunks WHERE collection_id=?", (col["id"],))["n"]  # type: ignore[index]
        for d in core.knowledge.documents(col["id"]):
            (docs if d["status"] == "ready" else failed if d["status"] == "failed" else waiting).append(d)
            if d["status"] == "ready" and _shows_pages(p, c, d):
                size += d["size"]
    size += passages * 1500 + sum((core.paths.voices / f"{v['id']}.wav").stat().st_size for v in c["clones"])
    pack = {iid: sum(f.stat().st_size for f in d.iterdir() if f.is_file()) for iid, d in voices.items()}
    size += sum(pack.values()) if p["voices"] else 0
    look = []
    if not c["stages"]:
        look.append("Choose at least one display.")
    if waiting:
        look.append(f"{len(waiting)} document{'s are' if len(waiting) > 1 else ' is'} still being read. Wait a moment before you save.")
    look += [f"“{d['title']}” could not be read and stays out." for d in failed[:3]]
    clones = [{"name": v["name"], **{k: json.loads(v["consent"]).get(k, "") for k in ("speaker", "given_by", "purpose")}} for v in c["clones"]]
    now = stamp(core, p)
    return {**p, "bytes": size, "documents_count": len(docs), "pages": sum(d["pages"] for d in docs), "passages": passages, "faqs": faqs, "clones": clones,
            "carried": [{"id": i, "title": catalog.BY_ID[i].title, "bytes": b} for i, b in pack.items()], "needs": n, "look": look, "ready": bool(c["stages"]) and not waiting,
            "stages": [{"id": s["id"], "name": s["name"], "layout": s["layout"], "avatar": s["avatar"]} for s in c["stages"]],
            "avatars": [{"id": a["id"], "name": a["name"], "languages": a["languages"], "look": a["look"], "portrays": a["portrays"]["name"]} for a in c["avatars"]],
            "changed": bool(p["version"]) and now != p["print"]}


def _shows_pages(p: dict, c: dict, d: dict) -> bool:
    """The original PDF is needed only to show the page an answer came from."""
    if not p["documents"] or d["kind"] != "pdf":
        return False
    by = {a["id"]: a for a in c["avatars"]}
    return any(s["sources"] and s["layout"] in ("screen", "transparent") and by[s["avatar"]]["answers"]["show_sources"] and d["collection_id"] in by[s["avatar"]]["answers"]["knowledge"] for s in c["stages"])


def _look_files(core: Core, look: dict) -> list[tuple[Path, str]]:
    out = [(core.paths.assets / n, f"assets/{n}") for n in files_of(look) if (core.paths.assets / n).is_file()]
    m = re.fullmatch(r"builtin:([\w\-]+)", str(look.get("model") or ""))
    if m and look.get("kind") not in ("2d", "robot", "photo"):  # those draw themselves
        for d in characters.folders(core.paths):
            found = [f for ext in ("glb", "json", "webp") if (f := d / f"{m[1]}.{ext}").is_file()]
            if found:
                return out + [(f, f"packs/avatars/{f.name}") for f in found]
    return out


# ---------------------------------------------------------------- saving
class _Zip:
    def __init__(self, out: Path, total: int, tell: Tell):
        self.z, self.total, self.tell, self.done = zipfile.ZipFile(out, "w", allowZip64=True), max(1, total), tell, 0
        self.sums: dict[str, str] = {}

    def _info(self, name: str) -> zipfile.ZipInfo:
        i = zipfile.ZipInfo(name, time.localtime()[:6])
        i.compress_type = zipfile.ZIP_STORED if name.endswith(DENSE) else zipfile.ZIP_DEFLATED
        i.external_attr = 0o600 << 16
        return i

    def file(self, name: str, path: Path) -> None:
        h = hashlib.sha256()
        with path.open("rb") as f, self.z.open(self._info(name), "w", force_zip64=True) as w:
            while b := f.read(1 << 20):
                h.update(b)
                w.write(b)
                self.done += len(b)
                self.tell(min(0.99, self.done / self.total), "Saving")
        self.sums[name] = h.hexdigest()

    def data(self, name: str, raw: bytes, note: bool = True) -> None:
        self.z.writestr(self._info(name), raw)
        if note:
            self.sums[name] = hashlib.sha256(raw).hexdigest()


def _json(x: Any) -> bytes:
    return json.dumps(x, ensure_ascii=False, separators=(",", ":")).encode()


async def speak_answers(core: Core, p: dict, tell: Tell = _quiet) -> None:
    """Say every fixed line and prepared answer once, so that the kiosk has them ready even if its voices are slow."""
    todo = []
    for a in content(core, p)["avatars"]:
        for lang in a["languages"]:
            todo += [(a, lang, t) for t in (*core.fixed_lines(a, lang), *core.prepared_lines(a, lang))]
    for i, (a, lang, t) in enumerate(todo):
        tell(i / len(todo), f"Speaking the prepared answers, {i + 1} of {len(todo)}")
        try:
            await core.speak_ahead(a, lang, t)
        except NoVoice:
            continue


def write(core: Core, p: dict, out: Path, tell: Tell = _quiet, without: tuple[str, ...] = ()) -> dict:
    """Save the project. `without`: voices that the other PC already has. Returns the description that went into the file."""
    c = content(core, p)
    if not c["stages"]:
        raise BadProject("Choose at least one display.")
    k, n = core.knowledge, needs(core, c["avatars"])
    voices = carried(core, n["items"]) if p["voices"] else {}
    total = overview(core, p)["bytes"]
    if free_gb(out.parent) * 1024**3 < total * 1.05:
        raise BadProject(f"There is not enough room in {out.parent}: about {total / 1e6:,.0f} MB are needed.")
    changed = stamp(core, p)
    version = p["version"] if p["version"] and changed == p["print"] else p["version"] + 1
    part = out.with_name(f".{out.name}.{secrets.token_hex(3)}.part")
    try:
        w = _Zip(part, total, tell)
        with w.z:
            cols = []
            for col in c["collections"]:
                docs = [d for d in k.documents(col["id"]) if d["status"] == "ready"]
                rows = core.db.all("SELECT id, document_id, page, heading, text FROM chunks WHERE collection_id=? ORDER BY document_id, ord", (col["id"],))
                rows = [r for r in rows if any(d["id"] == r["document_id"] for d in docs)]
                w.data(f"knowledge/{col['id']}.jsonl", b"\n".join(_json([r["document_id"], r["page"], r["heading"], r["text"]]) for r in rows))
                terms: dict[str, dict[str, int]] = {}
                for t in core.db.all("SELECT document_id, term, count FROM terms WHERE collection_id=?", (col["id"],)):
                    terms.setdefault(t["document_id"], {})[t["term"]] = t["count"]
                w.data(f"knowledge/{col['id']}.terms.json", _json(terms))
                vectors = {}
                for i, m in enumerate(core.db.all("SELECT DISTINCT v.model, v.dim FROM vectors v JOIN chunks c ON c.id=v.chunk_id WHERE c.collection_id=?", (col["id"],))):
                    have = {v["chunk_id"]: v["vec"] for v in core.db.all("SELECT v.chunk_id, v.vec FROM vectors v JOIN chunks c ON c.id=v.chunk_id WHERE c.collection_id=? AND v.model=?", (col["id"], m["model"]))}
                    if rows and all(len(have.get(r["id"], b"")) == 2 * m["dim"] for r in rows):  # an incomplete index is made again on the kiosk
                        name = f"knowledge/{col['id']}.{i}.vec"
                        w.data(name, b"".join(have[r["id"]] for r in rows))
                        vectors[m["model"]] = {"file": name, "dim": m["dim"]}
                for d in docs:
                    if _shows_pages(p, c, d) and k.file(d).is_file():
                        w.file(f"documents/{k.file(d).name}", k.file(d))
                cols.append({"id": col["id"], "name": col["name"], "description": col["description"], "created": col["created"], "vectors": vectors, "passages": len(rows),
                             "documents": [{x: d[x] for x in ("id", "title", "filename", "kind", "size", "sha256", "pages", "detail", "created")} for d in docs],
                             "faqs": [{x: q[x] for x in ("id", "lang", "question", "variants", "answer", "updated")} for q in k.faqs(col["id"])]})
            for path, name in {n: f for a in c["avatars"] for f, n in _look_files(core, a["look"])}.items():
                w.file(path, name)
            for v in c["clones"]:
                w.file(f"voices/{v['id']}.wav", core.paths.voices / f"{v['id']}.wav")
            for iid, d in voices.items():
                if iid not in without:
                    for f in VOICE_FILES:
                        if (d / f).is_file():
                            w.file(f"models/{iid}/{f}", d / f)
            for path in _spoken(core, c["avatars"]):
                w.file(f"speech/{path.parent.name}/{path.name}", path)
            head = {"format": FORMAT, "kind": KIND, "id": p["id"], "name": p["name"], "version": version, "print": changed, "made": time.time(), "made_by": f"OpenAvatar Studio {__version__}",
                    "displays": c["stages"], "avatars": [{x: a[x] for x in a if x not in ("created",)} for a in c["avatars"]], "voices": c["clones"], "collections": cols,
                    "settings": {x: copy.deepcopy(core.settings[x]) for x in SETTINGS}, "needs": n, "files": w.sums}
            w.data("project.json", _json(head), note=False)
        part.replace(out)
    finally:
        part.unlink(missing_ok=True)
    tell(1.0, "Saved")
    return head


def _spoken(core: Core, avatars: list[dict]) -> list[Path]:
    """Sentences that were spoken already, as files of the voice memory."""
    out: dict[Path, None] = {}
    for a in avatars:
        for lang in a["languages"]:
            for t in (*core.fixed_lines(a, lang), *core.prepared_lines(a, lang)):
                try:
                    if f := core.tts.kept(t, lang, **core.voice_of(a, lang)):
                        out[f] = None
                except (NoVoice, KeyError):
                    break
    return list(out)


def noted(core: Core, head: dict) -> dict:
    """Remember which version was given away last."""
    return save(core, head["id"], {"version": head["version"], "print": head["print"], "saved": head["made"]})


# ---------------------------------------------------------------- opening
_ID = r"[0-9A-Za-z]{6,40}"
_NAMES = re.compile(rf"""assets/[\w\-]{{6,60}}\.(?:glb|vrm|webp|png|jpg|json) | packs/avatars/[\w\-]{{1,60}}\.(?:glb|json|webp) | documents/{_ID}\.\w{{1,6}} | voices/{_ID}\.wav
    | knowledge/{_ID}\.(?:jsonl|terms\.json|\d{{1,2}}\.vec) | speech/[0-9a-f]{{2}}/[0-9a-f]{{64}}\.oas | models/voice-[a-z]{{2}}-indictts/(?:{'|'.join(re.escape(f) for f in VOICE_FILES)})""", re.X)


def look(file: Path) -> dict:
    """The description of a project file, after a first check."""
    try:
        with zipfile.ZipFile(file) as z:
            i = z.getinfo("project.json")
            if i.file_size > 256 * 1024**2:
                raise BadProject("This project file is damaged.")
            d = json.loads(z.read(i))
            names = {x.filename for x in z.infolist() if not x.is_dir()}
    except (zipfile.BadZipFile, KeyError, ValueError, OSError, EOFError) as e:
        if isinstance(e, BadProject):
            raise
        raise BadProject("This is not a project file from OpenAvatar Studio, or it was damaged while copying.") from e
    if not isinstance(d, dict) or d.get("kind") != KIND:
        raise BadProject("This is not a project file from OpenAvatar Studio.")
    if not isinstance(d.get("format"), int) or d["format"] > FORMAT:
        raise BadProject("This project was made with a newer version of the Studio. Update the Runner first.")
    if not re.fullmatch(_ID, str(d.get("id"))) or not isinstance(d.get("files"), dict) or not d.get("displays") or not d.get("avatars"):
        raise BadProject("This project file is damaged.")
    if missing := sorted(set(d["files"]) - names):
        raise BadProject(f"This project file is incomplete: {missing[0]} is missing.")
    if strange := sorted(x for x in names - {"project.json"} if x not in d["files"] or not _NAMES.fullmatch(x)):
        raise BadProject(f"This project file holds something that does not belong there: {strange[0][:80]}")
    return d


def unpack(file: Path, folder: Path, tell: Tell = _quiet) -> dict:
    """Put a project into an empty folder. Every file is compared with its checksum; the database is built afresh from readable parts."""
    from .core import AVATAR, STAGE, check_avatar, check_stage, merged

    d = look(file)
    with zipfile.ZipFile(file) as z:
        total, done = sum(i.file_size for i in z.infolist()), 0
        if free_gb(folder) * 1024**3 < total * 1.1 + 50e6:
            raise BadProject(f"There is not enough room on this PC: about {total / 1e6:,.0f} MB are needed.")
        for name, want in d["files"].items():
            to, h = folder / name, hashlib.sha256()
            to.parent.mkdir(parents=True, exist_ok=True)
            try:
                with z.open(name) as r, to.open("wb") as w:
                    while b := r.read(1 << 20):
                        h.update(b)
                        w.write(b)
                        done += len(b)
                        tell(done / total * 0.9, "Copying")
            except (zipfile.BadZipFile, EOFError, OSError) as e:
                raise BadProject(f"{name} could not be read. The file was probably damaged while copying.") from e
            if h.hexdigest() != want:
                raise BadProject(f"{name} does not match its checksum. The file was damaged while copying; copy it again.")
            if name.startswith("assets/"):
                characters.check_file(name, to.read_bytes()[:64])
    tell(0.92, "Building the index")
    for x in ("assets", "documents", "voices"):
        (folder / x).mkdir(exist_ok=True)
    db = Database(folder / "openavatar.db")
    try:
        now, avatars = time.time(), {}
        with db.tx() as c:
            for a in d["avatars"]:
                clean = check_avatar({x: v for x, v in merged(AVATAR, {x: a[x] for x in a if x in AVATAR}).items()})
                avatars[_known(a["id"])] = clean
                c.execute("INSERT INTO avatars VALUES(?,?,?,?,?)", (a["id"], clean["name"], json.dumps(clean, ensure_ascii=False), now, float(a.get("updated") or now)))
            for s in d["displays"]:
                clean = check_stage(merged(STAGE, {x: s[x] for x in s if x in STAGE}))
                if clean["avatar"] not in avatars:
                    raise BadProject("This project file is damaged.")
                now += 0.001  # they are listed in this order
                c.execute("INSERT INTO stages VALUES(?,?,?,?,?,?)", (_known(s["id"]), str(s.get("name") or "Display")[:80], secrets.token_urlsafe(18), json.dumps(clean), now, now))
            for v in d["voices"]:
                c.execute("INSERT INTO voices(id,name,engine,data,consent,created) VALUES(?,?,?,?,?,?)", (_known(v["id"]), str(v["name"])[:60], "clone", str(v["data"]), str(v["consent"]), float(v["created"])))
            for col in d["collections"]:
                _collection(c, col, folder)
        db.set("created", now)
        db.set("settings", {x: v for x, v in d["settings"].items() if x in SETTINGS and isinstance(v, dict)})
        db.set("project", {x: d[x] for x in ("id", "name", "version", "print", "made", "made_by", "needs")})
    except (KeyError, TypeError, ValueError, sqlite3.DatabaseError) as e:
        if isinstance(e, BadProject):
            raise
        raise BadProject("This project file is damaged.") from e
    finally:
        db.close()
    shutil.rmtree(folder / "knowledge", ignore_errors=True)
    atomic_write(folder / "project.json", json.dumps({x: d[x] for x in d if x not in ("files", "collections", "settings")}, ensure_ascii=False, indent=1))
    tell(1.0, "Ready")
    return d


def _known(x: Any) -> str:
    if not isinstance(x, str) or not re.fullmatch(_ID, x):
        raise BadProject("This project file is damaged.")
    return x


def _collection(c: sqlite3.Connection, col: dict, folder: Path) -> None:
    cid = _known(col["id"])
    c.execute("INSERT INTO collections VALUES(?,?,?,?)", (cid, str(col["name"])[:120], str(col.get("description") or "")[:500], float(col["created"])))
    for d in col["documents"]:
        c.execute("INSERT INTO documents(id,collection_id,title,filename,kind,size,sha256,pages,status,detail,created) VALUES(?,?,?,?,?,?,?,?,'ready',?,?)",
                  (_known(d["id"]), cid, str(d["title"])[:200], Path(str(d["filename"])).name[:200], str(d["kind"])[:20], int(d["size"]), str(d["sha256"])[:64], int(d["pages"]), str(d["detail"])[:300], float(d["created"])))
    ids, order = [], {}
    for line in (folder / "knowledge" / f"{cid}.jsonl").read_text("utf-8").split("\n"):
        if not line:
            continue
        did, page, heading, text = json.loads(line)
        order[did] = order.get(did, -1) + 1
        ids.append(c.execute("INSERT INTO chunks(document_id,collection_id,page,heading,text,search,ord) VALUES(?,?,?,?,?,?,?)",
                             (_known(did), cid, int(page), str(heading), str(text), index_text(str(heading), str(text)), order[did])).lastrowid)
    for did, words in json.loads((folder / "knowledge" / f"{cid}.terms.json").read_text("utf-8")).items():
        c.executemany("INSERT INTO terms VALUES(?,?,?,?)", [(cid, _known(did), str(t)[:200], int(n)) for t, n in words.items()])
    for model, v in col["vectors"].items():
        dim = int(v["dim"])
        m = np.frombuffer((folder / "knowledge" / Path(str(v["file"])).name).read_bytes(), np.float16)
        if m.size != len(ids) * dim:
            raise BadProject("The index in this project file is damaged. Save the project again in the Studio.")
        m = m.reshape(len(ids), dim)
        c.executemany("INSERT INTO vectors VALUES(?,?,?,?)", [(i, str(model)[:80], dim, row.tobytes()) for i, row in zip(ids, m, strict=True)])
    for q in col["faqs"]:
        c.execute("INSERT INTO faqs VALUES(?,?,?,?,?,?,?)", (_known(q["id"]), cid, languages.get(str(q["lang"])).code, str(q["question"])[:500], json.dumps([str(x)[:500] for x in q["variants"]], ensure_ascii=False), str(q["answer"])[:2000], float(q["updated"])))


def carry_history(old: Path, new: Path) -> int:
    """What visitors asked stays on the kiosk when a new version of the project arrives."""
    Database(old).close()  # brings an older layout up to date first
    c = sqlite3.connect(new, isolation_level=None, timeout=15)
    try:
        c.execute("ATTACH DATABASE ? AS old", (str(old),))
        c.execute("BEGIN IMMEDIATE")
        c.execute("INSERT OR IGNORE INTO conversations SELECT id, avatar_id, stage_id, started, ended FROM old.conversations")
        cols = "id, conversation_id, at, lang, heard, question, answer, sources, metrics, outcome, reviewed, origin"
        n = c.execute(f"INSERT OR IGNORE INTO turns({cols}) SELECT {cols} FROM old.turns").rowcount
        c.execute("COMMIT")
        return n
    finally:
        c.close()
