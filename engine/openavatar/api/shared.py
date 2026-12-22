"""What the pages of the Studio and the set-up page of the Runner both need: state, settings, downloads, folders, visitors' questions."""

from __future__ import annotations

import asyncio
import csv
import io
import json
import re
import secrets
import time
from collections import Counter
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response, UploadFile
from fastapi.responses import StreamingResponse

from .. import languages, paths
from ..core import DEFAULTS, SERVICES, Core
from ..llm.providers import ModelError
from ..runtime import catalog, hardware
from ..runtime.benchmark import benchmark
from ..runtime.installer import InstallError
from .security import Gate, addresses

MB = 1024 * 1024


async def body(request: Request) -> dict[str, Any]:
    raw = await request.body()
    if len(raw) > 2 * MB:
        raise HTTPException(413, "Too much data.")
    try:
        d = json.loads(raw or b"{}")
    except ValueError as e:
        raise HTTPException(400, "The request is not valid JSON.") from e
    if not isinstance(d, dict):
        raise HTTPException(400, "The request is not valid.")
    return d


async def take(f: UploadFile, limit: int) -> bytes:
    raw = await f.read(limit + 1)
    if len(raw) > limit:
        raise HTTPException(413, f"This file is larger than {limit // MB} MB.")
    return raw


def need(x, what: str = "This item"):
    if not x:
        raise HTTPException(404, f"{what} no longer exists.")
    return x


def add(r: APIRouter, core: Core, gate: Gate, control) -> None:
    # ------------------------------------------------------------ overview
    last: dict[str, Any] = {}

    @r.get("/status")
    async def status():
        if last and control.busy_moving:  # the database is closed for a moment
            return {**last, "storage": storage_info()}
        last.update(await overview())
        return last

    async def overview() -> dict[str, Any]:
        return {"version": core.version, "hardware": hardware.profile(), "threads": hardware.threads(), **core.readiness(), "uptime": round(time.time() - core.started),
                "displays": [{"stage": s.stage.get("id"), "state": s.state, "lang": s.lang, "awake": s.awake} for s in core.sessions.values()],
                "storage": storage_info(), "programs": {p.name: {"state": p.state, "detail": p.detail} for p in (core.ollama, core.zonos)},
                "existing_ollama": core._existing_ollama, "ollama_mode": core.settings["ollama"]["mode"], "ollama_installed": bool(core.ollama_binary()),
                "counts": {t: core.db.one(f"SELECT count(*) n FROM {t}")["n"] for t in ("avatars", "documents", "turns", "voices")},
                "services": {c: s["name"] for c, s in SERVICES.items()}, "languages_all": {c: x.native for c, x in languages.LANGUAGES.items()}}

    @r.post("/problems/clear")
    async def clear_problems():
        core.problems.clear()
        return {"ok": True}

    # ------------------------------------------------------------ settings
    @r.get("/settings")
    async def settings():
        return {**core.settings, "secrets": {n: bool(core.secret(n)) for n in ("cloud_key", "tts_key", "stt_key")}, "has_pin": gate.has_pin,
                "addresses": addresses(), "ports": control.ports}

    @r.put("/settings")
    async def save_settings(request: Request):
        d = await body(request)
        for name, value in (d.pop("secrets", None) or {}).items():
            if name in ("cloud_key", "tts_key", "stt_key") and isinstance(value, str):
                core.set_secret(name, value)
        change = {key: v for key, v in d.items() if key in DEFAULTS and isinstance(v, dict)}
        lan_before = core.settings["network"]["lan"]
        core.save_settings(change)
        if {"answering", "ollama", "hearing", "speaking", "meaning"} & set(change):
            await core.reconfigure()
        if core.settings["network"]["lan"] != lan_before:
            await control.network(core.settings["network"]["lan"])
        return await settings()

    @r.put("/pin")
    async def pin(request: Request):
        gate.set_pin(str((await body(request)).get("pin", "")))
        return {"has_pin": gate.has_pin}

    @r.post("/answering/test")
    async def test_answering(request: Request):
        """Try a cloud service or the local model before relying on it."""
        d = await body(request)
        if d.get("cloud"):
            p = core.make_cloud(d["cloud"], (d.get("key") or None))
            if p is None:
                raise HTTPException(400, "Choose a service first.")
        else:
            p = core.llm
        try:
            found = await p.check()
            out: dict[str, Any] = {"models": sorted(found.get("models", []))[:400]}
            if p.model:
                t0, first, text = time.monotonic(), None, ""
                async for t in p.stream([{"role": "user", "content": "Say hello in one short sentence."}], max_tokens=40, temperature=0.2):
                    first = first or time.monotonic() - t0
                    text += t
                out.update(answer=text.strip()[:300], first_word_ms=round((first or 0) * 1000), total_ms=round((time.monotonic() - t0) * 1000))
            return out
        except ModelError as e:
            raise HTTPException(400, str(e)) from e
        finally:
            if d.get("cloud"):
                await p.aclose()

    @r.get("/ollama/models")
    async def ollama_models():
        await core.look_for_ollama()
        await core.installer.refresh_ollama()
        return {"mode": core.settings["ollama"]["mode"], "models": sorted(core.installer.ollama_names), "existing": core._existing_ollama, "current": core.local_model()}

    @r.get("/qr")
    async def qr(text: str):
        import segno

        if len(text) > 500:
            raise HTTPException(400, "Too long.")
        buf = io.BytesIO()
        segno.make(text, error="m").save(buf, kind="svg", scale=6, border=2, dark="#0d1117", light="#ffffff")
        return Response(buf.getvalue(), media_type="image/svg+xml")

    # ------------------------------------------------------------ what visitors asked
    WHERE = {"all": "1=1", "open": "reviewed=0 AND outcome IN ('unsure','unanswered','failed')", "answered": "outcome IN ('answered','prepared')", "interrupted": "outcome='interrupted'",
             "blocked": "outcome IN ('blocked','care')"}

    @r.get("/turns")
    async def turns(show: str = "all", q: str = "", before: float = 0, limit: int = 60):
        args: list[Any] = [before or time.time() + 60]
        sql = f"SELECT * FROM turns WHERE at < ? AND {WHERE.get(show, '1=1')}"
        if q:
            sql += " AND (question LIKE ? ESCAPE '\\' OR answer LIKE ? ESCAPE '\\')"
            args += ["%" + re.sub(r"([%_\\])", r"\\\1", q) + "%"] * 2
        rows = core.db.all(sql + " ORDER BY at DESC LIMIT ?", (*args, min(200, max(1, limit))))
        return [{**t, "sources": json.loads(t["sources"]), "metrics": json.loads(t["metrics"])} for t in rows]

    @r.post("/turns/{tid}/reviewed")
    async def reviewed(tid: int):
        core.db.run("UPDATE turns SET reviewed=1 WHERE id=?", (tid,))
        return {"ok": True}

    @r.delete("/turns")
    async def delete_turns():
        core.db.run("DELETE FROM turns")
        core.db.run("DELETE FROM conversations")
        return {"ok": True}

    @r.get("/turns.csv")
    async def turns_csv():
        def rows():
            buf = io.StringIO()
            w = csv.writer(buf)
            buf.write("\ufeff")  # lets spreadsheet programs recognise Hindi and Kannada
            w.writerow(["time", "language", "heard", "question", "answer", "outcome", "sources", "delay_ms"])
            for t in core.db.all("SELECT * FROM turns ORDER BY at"):
                src = "; ".join(f"{s['title']} p. {s['page']}" for s in json.loads(t["sources"]))
                m = json.loads(t["metrics"])
                w.writerow([_safe(x) for x in (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t["at"])), t["lang"], t["heard"], t["question"], t["answer"], t["outcome"], src, m.get("sound_ms") or m.get("delay_ms") or "")])
                yield buf.getvalue()
                buf.seek(0)
                buf.truncate()

        return StreamingResponse(rows(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="visitor-questions.csv"'})

    @r.get("/insights")
    async def insights(days: int = 30):
        since = time.time() - min(365, max(1, days)) * 86400
        rows = core.db.all("SELECT at, lang, outcome, metrics FROM turns WHERE at > ?", (since,))
        per_day, langs, outcomes, delays = Counter(), Counter(), Counter(), []
        for t in rows:
            per_day[time.strftime("%Y-%m-%d", time.localtime(t["at"]))] += 1
            langs[t["lang"]] += 1
            outcomes[t["outcome"]] += 1
            m = json.loads(t["metrics"])
            if d := m.get("sound_ms") or m.get("delay_ms"):
                delays.append(d)
        delays.sort()
        return {"questions": len(rows), "visitors": core.db.one("SELECT count(*) n FROM conversations WHERE started > ?", (since,))["n"], "per_day": dict(sorted(per_day.items())),
                "languages": langs, "outcomes": outcomes, "delay_median": delays[len(delays) // 2] if delays else None, "delay_slow": delays[int(len(delays) * 0.9)] if delays else None}

    # ------------------------------------------------------------ downloads
    @r.get("/catalog")
    async def shelf():
        hw = hardware.profile()
        await core.installer.refresh_ollama()
        items, recommended = core.shelf()
        return {"items": [{**catalog.BY_ID[i].public(), **core.installer.status(i)} for i in items], "recommended": recommended,
                "hardware": hw, "free_gb": paths.free_gb(core.paths.models), "folder": str(core.paths.models), "ollama_ready": bool(core.ollama_binary()) or core.settings["ollama"]["mode"] == "existing"}

    @r.post("/catalog/{iid}/install")
    async def install(iid: str):
        try:
            core.installer.start(iid)
        except InstallError as e:
            raise HTTPException(400, str(e)) from e
        return core.installer.status(iid)

    @r.post("/catalog/{iid}/cancel")
    async def cancel(iid: str):
        core.installer.cancel(iid)
        return {"ok": True}

    @r.delete("/catalog/{iid}")
    async def remove(iid: str):
        need(iid in catalog.BY_ID, "This item")
        await core.installer.remove(iid)
        return {"ok": True}

    @r.post("/catalog/{iid}/file")
    async def add_file(iid: str, request: Request):
        """Install from a file that was carried over, for a PC without internet. Sent as the raw request body."""
        need(iid in catalog.BY_ID, "This item")
        name = Path(request.headers.get("x-file-name", "model.tar.bz2")).name
        tmp = core.paths.models / f".incoming-{secrets.token_hex(4)}-{re.sub(r'[^A-Za-z0-9._-]', '_', name)[-80:]}"
        try:
            with tmp.open("wb") as f:
                async for part in request.stream():
                    await asyncio.to_thread(f.write, part)
            await core.installer.add_from_file(iid, tmp)
        except InstallError as e:
            raise HTTPException(400, str(e)) from e
        finally:
            tmp.unlink(missing_ok=True)
        return core.installer.status(iid)

    # ------------------------------------------------------------ folders
    def storage_info() -> dict:
        p = core.paths
        return {"projects": str(p.projects), "models": str(p.models), "projects_free_gb": paths.free_gb(p.projects), "models_free_gb": paths.free_gb(p.models), "chosen": p.chosen, "job": control.moving}

    @r.get("/storage")
    async def storage():
        p = core.paths
        a, b = await asyncio.gather(asyncio.to_thread(paths.folder_size, p.projects), asyncio.to_thread(paths.folder_size, p.models))
        return {**storage_info(), "projects_bytes": a, "models_bytes": b, "suggestions": paths.suggest()}

    @r.post("/storage/check")
    async def check_storage(request: Request):
        d = await body(request)
        which = d.get("which")
        p = core.paths
        other = Path(str(d["other"])).expanduser() if d.get("other") else (p.models if which == "projects" else p.projects)
        return paths.inspect(str(d.get("folder", "")), 1.0 if which == "projects" else float(d.get("need_gb") or 0), other)

    @r.get("/storage/browse")
    async def browse(folder: str = ""):
        """Folder names for choosing a place in the browser; the desktop app uses its own dialog."""
        p = Path(folder).expanduser() if folder else Path.home()
        if not p.is_absolute() or not p.is_dir():
            raise HTTPException(400, "This folder does not exist.")
        try:
            names = sorted((x.name for x in p.iterdir() if x.is_dir() and not x.name.startswith(".")), key=str.lower)[:500]
        except OSError as e:
            raise HTTPException(403, "This folder cannot be opened.") from e
        return {"folder": str(p), "parent": str(p.parent) if p.parent != p else None, "folders": names, "free_gb": paths.free_gb(p)}

    @r.post("/storage/move")
    async def move(request: Request):
        """Change one or both folders. `keep` leaves the files where they are and starts with empty folders."""
        d = await body(request)
        p = core.paths
        new = {w: Path(str(d[w])).expanduser().resolve() for w in ("projects", "models") if d.get(w)}
        new = {w: f for w, f in new.items() if f != getattr(p, w)}
        if not new:
            raise HTTPException(400, "These are already the current folders.")
        for w, f in new.items():
            other = new.get("models" if w == "projects" else "projects") or (p.models if w == "projects" else p.projects)
            check = paths.inspect(str(f), 0.2, other)
            if not check["ok"]:
                raise HTTPException(400, check["message"])
        if control.moving and control.moving["state"] == "working":
            raise HTTPException(409, "Files are already being moved.")
        control.move(new, bool(d.get("keep")))
        return control.moving

    # ------------------------------------------------------------ upkeep
    @r.post("/benchmark")
    async def bench(request: Request):
        d = await body(request)
        return await benchmark(core, [x for x in d.get("languages") or ["en"] if x in languages.LANGUAGES])

    @r.get("/logs")
    async def logs(name: str = "engine", lines: int = 300):
        f = core.paths.logs / f"{re.sub(r'[^a-z0-9]', '', name.lower())}.log"
        if not f.is_file():
            return {"text": ""}
        raw = await asyncio.to_thread(lambda: f.read_bytes()[-200_000:])
        return {"text": "\n".join(raw.decode(errors="replace").splitlines()[-min(2000, lines):])}

    @r.post("/restart")
    async def restart():
        control.restart("Restarting")
        return {"ok": True}


def _safe(v: Any) -> Any:
    """Spreadsheet programs run cells that start like a formula; visitors must not be able to use that."""
    return "'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" else v
