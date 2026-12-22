"""Everything the Studio can do. All routes need the curator's sign-in."""

from __future__ import annotations

import asyncio
import copy
import csv
import io
import json
import re
import secrets
import shutil
import tempfile
import time
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from starlette.background import BackgroundTask

from .. import characters, examples, languages, paths
from ..audio import dsp
from ..core import AVATAR, DEFAULTS, SERVICES, Core, check_avatar
from ..dialogue import gestures, guard, manners
from ..knowledge.parse import ParseError
from ..llm.providers import ModelError
from ..runtime import catalog, hardware
from ..runtime.benchmark import benchmark
from ..runtime.installer import InstallError
from ..tts.hub import OUT_RATE, NoVoice
from ..tts.translit import name_in, spell_name
from .live import pack
from .security import Gate, addresses

MB = 1024 * 1024
ASSET_KINDS = {"photo": 30 * MB, "background": 60 * MB}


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


def routes(core: Core, gate: Gate, control) -> APIRouter:
    r = APIRouter(prefix="/api", dependencies=[Depends(gate.admin)])
    k = core.knowledge

    def need(x, what: str = "This item"):
        if not x:
            raise HTTPException(404, f"{what} no longer exists.")
        return x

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

    # ------------------------------------------------------------ avatars
    @r.get("/avatars")
    async def avatars():
        return core.avatars()

    @r.post("/avatars")
    async def new_avatar(request: Request):
        return core.avatar(core.save_avatar(None, await body(request)))

    @r.put("/avatars/{aid}")
    async def save_avatar(aid: str, request: Request):
        need(core.avatar(aid), "This avatar")
        core.save_avatar(aid, await body(request))
        await _refresh(lambda s: s.avatar["id"] == aid)
        core.spawn(core.warm(), "warm")
        return core.avatar(aid)

    @r.post("/avatars/{aid}/copy")
    async def copy_avatar(aid: str):
        a = need(core.avatar(aid), "This avatar")
        return core.avatar(core.save_avatar(None, {**a, "name": f"{a['name']} copy"}))

    @r.delete("/avatars/{aid}")
    async def delete_avatar(aid: str):
        used = [s["name"] for s in core.stages() if s["avatar"] == aid]
        if used:
            raise HTTPException(409, f"This avatar is still used by the display “{used[0]}”. Choose another avatar there first.")
        core.delete_avatar(aid)
        return {"ok": True}

    async def _refresh(which) -> None:
        """Displays pick up changes at once."""
        for s in list(core.sessions.values()):
            if which(s):
                await s.client.send({"type": "reload"})

    # ------------------------------------------------------------ ready-made examples
    @r.get("/examples")
    async def list_examples():
        return examples.all_examples(core)

    @r.post("/examples/{eid}")
    async def add_example(eid: str):
        try:
            done = await asyncio.to_thread(examples.add, core, eid)
        except KeyError as e:
            raise HTTPException(404, "There is no such example.") from e
        core.spawn(core.warm(), "warm")
        return done

    @r.get("/guard")
    async def guard_topics():
        return {"topics": {t: name for t, (name, _) in guard.TOPICS.items()}, "judge": core.can_judge(False)}

    @r.post("/guard/try")
    async def guard_try(request: Request):
        """Would this question be answered? With the settings as they are on the page, saved or not."""
        d = await body(request)
        text, lang = " ".join(str(d.get("text", "")).split())[:600], languages.get(str(d.get("lang", "en"))).code
        if not text:
            raise HTTPException(400, "Write a question first.")
        a = check_avatar({**copy.deepcopy(AVATAR), **{k: v for k, v in (d.get("avatar") or {}).items() if k in AVATAR}})
        g = guard.Guard(a)
        v, checked = g.quick(text), "words"
        if not v and core.can_judge(True):
            try:
                v, checked = g.read_judgement(await core.short_answer(g.question_for_judge(text))), "judge"
            except ModelError as e:
                return {"topic": "", "by": "", "says": "", "note": f"The words are fine. The answering model could not be asked: {e}"}
        return {"topic": v.topic if v else "", "by": v.by if v else checked, "says": manners.line(a, lang, guard.phrase_for(v.topic)) if v else ""}

    @r.get("/avatars/{aid}/export")
    async def export_avatar(aid: str):
        """One file with the avatar, its 3D model or photo and its own documents. Cloned voices stay here."""
        a = need(core.avatar(aid), "This avatar")
        tmp = Path(tempfile.mkstemp(suffix=".openavatar", dir=core.paths.cache)[1])
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            data = {x: a[x] for x in a if x not in ("id", "created", "updated")}
            data["voice"] = {c: v for c, v in data["voice"].items() if not str(v).startswith("clone:")}
            mine = next((c for c in characters.own(core) if c["model"] == a["look"].get("model")), None)
            who = {"name": mine["name"], "picture": "asset:" + mine["picture"].rsplit("/", 1)[-1] if mine["picture"] else ""} if mine else None
            z.writestr("avatar.json", json.dumps({"format": 1, "made_by": f"OpenAvatar Studio {core.version}", "avatar": data, "character": who}, ensure_ascii=False, indent=1))
            for name in [*_assets_of(a), *([who["picture"][6:]] if who and who["picture"] else [])]:
                f = core.paths.assets / name
                if f.is_file():
                    z.write(f, f"assets/{name}")
            for cid in a["answers"]["knowledge"]:
                c = core.db.one("SELECT * FROM collections WHERE id=?", (cid,))
                if not c:
                    continue
                z.writestr(f"knowledge/{cid}/collection.json", json.dumps({"name": c["name"], "description": c["description"], "faqs": k.faqs(cid)}, ensure_ascii=False))
                for d in k.documents(cid):
                    if k.file(d).is_file():
                        z.write(k.file(d), f"knowledge/{cid}/{d['id']}/{d['filename']}")
        name = re.sub(r"[^\w\- ]", "", a["name"]).strip() or "avatar"
        return FileResponse(tmp, filename=f"{name}.openavatar", media_type="application/zip", background=BackgroundTask(tmp.unlink, missing_ok=True))

    @r.post("/avatars/import")
    async def import_avatar(file: UploadFile = File(...)):
        with tempfile.NamedTemporaryFile(dir=core.paths.cache) as t:
            await asyncio.to_thread(shutil.copyfileobj, file.file, t)
            t.flush()
            try:
                z = zipfile.ZipFile(t.name)
                whole = json.loads(z.read("avatar.json"))
                meta = {**whole["avatar"], "_who": whole.get("character")}
            except (zipfile.BadZipFile, KeyError, ValueError) as e:
                raise HTTPException(400, "This is not an avatar file from OpenAvatar Studio.") from e
            with z:
                if sum(i.file_size for i in z.infolist()) > 3000 * MB:
                    raise HTTPException(413, "This avatar file is too large.")
                renamed: dict[str, str] = {}
                for i in z.infolist():
                    m = re.fullmatch(r"assets/([\w\-]{6,60})\.(glb|vrm|webp|png|jpg|json)", i.filename)
                    if m:
                        new = f"{secrets.token_urlsafe(12)}.{m[2]}"
                        raw = z.read(i)
                        characters.check_file(new, raw)
                        (core.paths.assets / new).write_bytes(raw)
                        renamed[f"{m[1]}.{m[2]}"] = new
                cols, own = [], {}
                for cid in dict.fromkeys(i.filename.split("/")[1] for i in z.infolist() if i.filename.startswith("knowledge/") and i.filename.count("/") >= 2):
                    c = json.loads(z.read(f"knowledge/{cid}/collection.json"))
                    nid = k.create_collection(str(c.get("name", "Imported")), str(c.get("description", "")))
                    cols.append(nid)
                    for q in c.get("faqs", []):
                        k.save_faq(nid, str(q["lang"]), str(q["question"]), str(q["answer"]), [str(v) for v in q.get("variants", [])])
                    for i in z.infolist():
                        if re.fullmatch(rf"knowledge/{re.escape(cid)}/\w+/[^/]+", i.filename):
                            try:
                                own[i.filename.split("/")[2]] = k.add_document(nid, i.filename.rsplit("/", 1)[1], z.read(i))
                            except ParseError:
                                continue
                text = json.dumps(meta)
                for a, b in renamed.items():
                    text = text.replace(a, b)
                meta = json.loads(text)
                who = meta.pop("_who", None)
                meta.setdefault("answers", {})["knowledge"] = cols
                if isinstance(who_is := meta.get("portrays"), dict):  # the books this person wrote have new numbers now
                    who_is["own"] = [own[x] for x in who_is.get("own") or [] if x in own]
                a = core.avatar(core.save_avatar(None, meta))
                model = a["look"].get("model", "")
                if re.fullmatch(r"asset:[\w\-]+\.(glb|vrm)", model):
                    characters.adopt(core, (who or {}).get("name") or a["name"], a["look"]["gender"], a["look"]["kind"], model, (who or {}).get("picture") or "")
                return a

    def _assets_of(a: dict) -> list[str]:
        return sorted({m for m in re.findall(r"asset:([\w\-]+\.\w+)", json.dumps(a["look"]))})

    # ------------------------------------------------------------ 3D characters
    @r.get("/characters")
    async def all_characters():
        """The built-in characters, then the curator's own."""
        return [*characters.shipped(), *characters.own(core)]

    @r.post("/characters")
    async def add_character(file: UploadFile = File(...), picture: UploadFile | None = File(None), name: str = Form(""), gender: str = Form("F"), about: str = Form("")):
        raw = await take(file, 400 * MB)
        pic = await asyncio.to_thread(_clean_picture, await take(picture, 20 * MB), 900) if picture else None
        try:
            return await asyncio.to_thread(characters.add, core, raw, Path(file.filename or "x.glb").suffix.lower(), name, gender, pic[0] if pic else None, about)
        except characters.BadModel as e:
            raise HTTPException(400, str(e)) from e

    @r.put("/characters/{cid}")
    async def change_character(cid: str, request: Request):
        d = await body(request)
        if not characters.change(core, cid, str(d["name"]) if d.get("name") else None, d.get("gender")):
            raise HTTPException(404, "This character no longer exists.")
        return {"ok": True}

    @r.delete("/characters/{cid}")
    async def remove_character(cid: str):
        try:
            used = characters.remove(core, cid)
        except KeyError as e:
            raise HTTPException(404, "This character no longer exists.") from e
        if used:
            raise HTTPException(409, f"{', '.join(used[:3])} still uses this character. Choose another one there first.")
        return {"ok": True}

    # ------------------------------------------------------------ photos, backgrounds
    @r.post("/assets")
    async def add_asset(kind: str = Form(...), file: UploadFile = File(...)):
        if kind not in ASSET_KINDS:
            raise HTTPException(400, "Unknown kind of file.")
        raw = await take(file, ASSET_KINDS[kind])
        raw, info = await asyncio.to_thread(_clean_picture, raw, 4096 if kind == "background" else 1600)
        name = secrets.token_urlsafe(12) + ".webp"
        await asyncio.to_thread((core.paths.assets / name).write_bytes, raw)
        return {"asset": f"asset:{name}", "url": f"/api/assets/{name}", "size": len(raw), **info}

    @r.post("/assets/landmarks")
    async def add_landmarks(request: Request):
        """Face points of a photo, found in the browser, kept beside the picture."""
        d = await body(request)
        name = secrets.token_urlsafe(12) + ".json"
        paths.atomic_write(core.paths.assets / name, json.dumps(d.get("data")))
        return {"asset": f"asset:{name}"}

    # ------------------------------------------------------------ voices
    @r.get("/voices")
    async def voices():
        return {"voices": [{"id": v.id, "name": v.name, "gender": v.gender, "languages": v.languages, "engine": v.engine} for v in core.tts.voices()], "clones": core.clones(),
                "cloning": {c: core.tts.clone_engine(c) for c in languages.LANGUAGES}}

    @r.post("/voices/recordings")
    async def add_recording(file: UploadFile = File(...)):
        """An existing recording, perhaps an old one: how good it is, and where its clearest part lies."""
        raw = await take(file, 60 * MB)
        try:
            return await asyncio.to_thread(core.keep_recording, raw)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    async def chosen(d: dict, rid: str) -> tuple:
        try:
            return await asyncio.to_thread(core.recording, rid, float(d.get("start") or 0), float(d.get("end") or 20), float(d.get("amount") or 0))
        except (TypeError, ValueError) as e:
            raise HTTPException(400, str(e)) from e

    @r.post("/voices/recordings/{rid}/sound")
    async def recording_sound(rid: str, request: Request):
        """Listen to the chosen part, cleaned or as it is."""
        audio, rate = await chosen(await body(request), rid)
        return Response(dsp.write_wav(dsp.match_loudness(audio, -20), rate), media_type="audio/wav")

    @r.post("/voices/recordings/{rid}/text")
    async def recording_text(rid: str, request: Request):
        """What is said in the chosen part, written down for the curator to correct."""
        d = await body(request)
        lang = languages.get(str(d.get("lang", "en"))).code
        audio, rate = await chosen(d, rid)

        def hear() -> str:
            e = core.stt.engine(lang)
            if not e:
                raise HTTPException(409, f"Listening in {languages.get(lang).name} is not installed. Type what is said.")
            st = e.stream(lang)
            y = dsp.resample(dsp.match_loudness(audio, -20), rate, 16000)
            for i in range(0, y.size, 1600):
                st.feed(y[i : i + 1600])
            return st.text(final=True)

        return {"text": await asyncio.get_running_loop().run_in_executor(core.hear_pool, hear)}

    @r.post("/voices/clone")
    async def clone(file: UploadFile | None = File(None), recording: str = Form(""), start: float = Form(0), end: float = Form(20), amount: float = Form(0),
                    name: str = Form(...), language: str = Form(...), transcript: str = Form(""), speaker: str = Form(...), agreed: str = Form(...),
                    purpose: str = Form(""), statement: str = Form(""), given_by: str = Form(""), reference: str = Form("")):
        """`given_by`: for a speaker who has died, the family, trust or archive that allowed the use of the voice."""
        if agreed != "yes" or not speaker.strip():
            raise HTTPException(400, "A voice can only be copied with permission. Fill in the speaker's name and tick the box.")
        consent = {"speaker": speaker.strip()[:120], "purpose": purpose.strip()[:300], "statement": statement.strip()[:600], "date": time.strftime("%Y-%m-%d"), "agreed": True,
                   **({"given_by": given_by.strip()[:200], "reference": reference.strip()[:200]} if given_by.strip() else {})}
        if recording:
            audio, rate = await chosen({"start": start, "end": end, "amount": amount}, recording)
        elif file:
            try:
                audio, rate = await asyncio.to_thread(dsp.read_wav, await take(file, 60 * MB))
            except ValueError as e:
                raise HTTPException(400, str(e)) from e
        else:
            raise HTTPException(400, "There is no recording.")
        try:
            done = await asyncio.to_thread(core.save_clone, name.strip()[:60] or speaker.strip()[:60], languages.get(language).code, transcript, audio, rate, consent)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        core.forget_recording(recording)
        return done

    @r.delete("/voices/{vid}")
    async def delete_voice(vid: str):
        core.delete_clone(vid.removeprefix("clone:"))
        return {"ok": True}

    @r.get("/spell")
    async def spell(name: str = ""):
        """How the avatar's name is written in each script, unless the curator decides otherwise."""
        return {c: spell_name(name[:60], c) for c in languages.LANGUAGES}

    @r.post("/speak")
    async def speak(request: Request):
        """Hear a voice, or see an avatar speak, inside the Studio."""
        d = await body(request)
        text, lang = str(d.get("text", ""))[:400], languages.get(str(d.get("lang", "en"))).code
        text = text or languages.phrase(lang, "greeting", name_in({"name": str(d.get("name") or "Asha")[:60], "names": d.get("names") if isinstance(d.get("names"), dict) else {}}, lang), str(d.get("gender", "F")))
        try:
            u = await asyncio.get_running_loop().run_in_executor(core.speak_pool, lambda: core.tts.say(
                text, lang, d.get("voice"), speed=float(d.get("speed") or 1.0), gender=str(d.get("gender", "F")), pronounce=[(str(a), str(b)) for a, b in d.get("pronounce") or []]))
        except NoVoice as e:
            raise HTTPException(409, str(e)) from e
        head = {"type": "speech", "turn": "", "id": 0, "text": text, "lang": lang, "ms": u.ms, "rate": OUT_RATE, "lips": u.lips, "voice": u.voice, "made_ms": round(u.made_in * 1000),
                "cues": gestures.plan(text, u.ms, True, True, float(d.get("energy", 0.7)))}
        return Response(pack(head, dsp.float_to_pcm16(u.audio)), media_type="application/octet-stream")

    # ------------------------------------------------------------ knowledge
    @r.get("/collections")
    async def collections():
        return k.collections()

    @r.post("/collections")
    async def new_collection(request: Request):
        d = await body(request)
        return {"id": k.create_collection(str(d.get("name", "")), str(d.get("description", "")))}

    @r.put("/collections/{cid}")
    async def rename_collection(cid: str, request: Request):
        d = await body(request)
        core.db.run("UPDATE collections SET name=?, description=? WHERE id=?", (str(d.get("name", "")).strip()[:120] or "Untitled", str(d.get("description", ""))[:500], cid))
        return {"ok": True}

    @r.delete("/collections/{cid}")
    async def delete_collection(cid: str):
        k.delete_collection(cid)
        for a in core.avatars():
            if cid in a["answers"]["knowledge"]:
                core.save_avatar(a["id"], {"answers": {"knowledge": [x for x in a["answers"]["knowledge"] if x != cid]}})
        return {"ok": True}

    @r.get("/collections/{cid}/documents")
    async def documents(cid: str):
        return k.documents(cid)

    @r.post("/collections/{cid}/documents")
    async def add_document(cid: str, file: UploadFile = File(...)):
        raw = await take(file, k.MAX_FILE)
        try:
            return {"id": await asyncio.to_thread(k.add_document, cid, file.filename or "document", raw)}
        except ParseError as e:
            raise HTTPException(400, str(e)) from e

    @r.delete("/documents/{did}")
    async def delete_document(did: str):
        k.delete_document(did)
        return {"ok": True}

    @r.post("/documents/{did}/retry")
    async def retry(did: str):
        k.retry(did)
        return {"ok": True}

    @r.get("/documents/{did}/passages")
    async def passages(did: str):
        return core.db.all("SELECT page, heading, text FROM chunks WHERE document_id=? ORDER BY ord LIMIT 2000", (did,))

    @r.get("/documents/{did}/file")
    async def original(did: str):
        d = need(core.db.one("SELECT * FROM documents WHERE id=?", (did,)), "This document")
        return FileResponse(k.file(d), filename=d["filename"])

    @r.post("/search")
    async def search(request: Request):
        d = await body(request)
        cols = [str(x) for x in d.get("collections") or []]
        q = str(d.get("question", ""))[:600]
        fixed = k.repair(cols, [], q)
        t = time.monotonic()
        found = await k.search(cols, fixed, limit=5)
        return {"question": fixed, "confidence": found.confidence, "ms": round((time.monotonic() - t) * 1000),
                "hits": [{"document": h.document, "title": h.title, "page": h.page, "heading": h.heading, "text": h.text} for h in found.hits]}

    @r.get("/collections/{cid}/faqs")
    async def faqs(cid: str):
        return k.faqs(cid)

    @r.put("/collections/{cid}/faqs")
    async def save_faq(cid: str, request: Request):
        need(core.db.one("SELECT 1 FROM collections WHERE id=?", (cid,)), "This collection")
        d = await body(request)
        if not str(d.get("question", "")).strip() or not str(d.get("answer", "")).strip():
            raise HTTPException(400, "Fill in both the question and the answer.")
        fid = k.save_faq(cid, languages.get(str(d.get("lang"))).code, str(d["question"]), str(d["answer"]), [str(v) for v in d.get("variants") or []], d.get("id"))
        if d.get("turn"):
            core.db.run("UPDATE turns SET reviewed=1 WHERE id=?", (int(d["turn"]),))
        return {"id": fid}

    @r.delete("/faqs/{fid}")
    async def delete_faq(fid: str):
        k.delete_faq(fid)
        return {"ok": True}

    # ------------------------------------------------------------ displays
    @r.get("/stages")
    async def stages():
        return core.stages()

    @r.post("/stages")
    async def new_stage(request: Request):
        d = await body(request)
        if not d.get("avatar"):
            d["avatar"] = next((a["id"] for a in core.avatars()), "")
        return core.stage(core.save_stage(None, d))

    @r.put("/stages/{sid}")
    async def save_stage(sid: str, request: Request):
        need(core.stage(sid), "This display")
        core.save_stage(sid, await body(request))
        await _refresh(lambda s: s.stage.get("id") == sid)
        return core.stage(sid)

    @r.post("/stages/{sid}/token")
    async def new_token(sid: str):
        """Make old links to this display useless."""
        core.new_stage_token(sid)
        for s in [s for s in core.sessions.values() if s.stage.get("id") == sid]:
            await s.client.send({"type": "error", "code": "token", "message": "This display link has been replaced."})
            await s.client.close(4401)
        return core.stage(sid)

    @r.delete("/stages/{sid}")
    async def delete_stage(sid: str):
        core.db.run("DELETE FROM stages WHERE id=?", (sid,))
        return {"ok": True}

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
        return {"items": [{**i.public(), **core.installer.status(i.id)} for i in catalog.ITEMS], "recommended": catalog.recommend(hw["gpu_gb"], hw["ram_gb"]),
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
    @r.get("/backup")
    async def backup():
        """Everything made here in one file: avatars, voices, documents, settings. Not the downloaded models or keys."""
        await asyncio.to_thread(core.db.backup, "export")
        tmp = Path(tempfile.mkstemp(suffix=".zip", dir=core.paths.cache)[1])

        def write() -> None:
            newest = sorted(core.paths.backups.glob("openavatar-*-export.db"))[-1]
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as z:
                z.write(newest, "openavatar.db")
                for folder in (core.paths.assets, core.paths.voices, core.paths.documents):
                    for f in sorted(folder.rglob("*")):
                        if f.is_file():
                            z.write(f, f"{folder.name}/{f.relative_to(folder)}")
            newest.unlink(missing_ok=True)

        await asyncio.to_thread(write)
        return FileResponse(tmp, filename=f"OpenAvatar-backup-{time.strftime('%Y%m%d-%H%M')}.zip", media_type="application/zip", background=BackgroundTask(tmp.unlink, missing_ok=True))

    @r.post("/restore")
    async def restore(request: Request):
        """Bring back a backup file. The present state is kept beside it, in case it was a mistake."""
        tmp = core.paths.backups / f".incoming-{secrets.token_hex(4)}.zip"
        try:
            with tmp.open("wb") as f:
                async for part in request.stream():
                    await asyncio.to_thread(f.write, part)
            await asyncio.to_thread(check_backup, tmp)
        except HTTPException:
            tmp.unlink(missing_ok=True)
            raise
        final = core.paths.backups / "restore-now.zip"
        tmp.replace(final)
        control.restart("Restoring the backup")
        return {"ok": True}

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

    return r


# ---------------------------------------------------------------- file checks
def _clean_picture(raw: bytes, longest: int) -> tuple[bytes, dict]:
    """Re-encode, so that hidden data such as the place a photo was taken is gone."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        Image.MAX_IMAGE_PIXELS = 120_000_000
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ("JPEG", "PNG", "WEBP", "TIFF", "BMP"):
                raise HTTPException(400, "Use a JPG, PNG or WebP picture.")
            im = ImageOps.exif_transpose(im)
            im.thumbnail((longest, longest), Image.Resampling.LANCZOS)
            im = im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") and ("transparency" in im.info or im.mode != "P") else "RGB")
            buf = io.BytesIO()
            im.save(buf, "WEBP", quality=90, method=4)
            return buf.getvalue(), {"width": im.width, "height": im.height}
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as e:
        raise HTTPException(400, "This picture cannot be opened.") from e


def check_backup(f: Path) -> None:
    try:
        with zipfile.ZipFile(f) as z:
            names = z.namelist()
            if "openavatar.db" not in names or any(not re.fullmatch(r"openavatar\.db|(assets|voices|documents)/[^/\\]+", n) or ".." in n for n in names):
                raise HTTPException(400, "This is not a backup from OpenAvatar Studio.")
            if z.testzip():
                raise HTTPException(400, "This backup file is damaged.")
    except zipfile.BadZipFile as e:
        raise HTTPException(400, "This backup file is damaged.") from e


def _safe(v: Any) -> Any:
    """Spreadsheet programs run cells that start like a formula; visitors must not be able to use that."""
    return "'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" else v
