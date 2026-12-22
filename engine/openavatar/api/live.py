"""The connection between a display and the engine: microphone in, speech with mouth movements out."""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import logging
import time

from fastapi import APIRouter, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import Response

from .. import languages
from ..core import Core
from ..db import new_id
from ..dialogue.session import Session
from ..tts.translit import name_in
from .security import good_host, same_origin

log = logging.getLogger("openavatar.live")
MAX_DISPLAYS = 12
MAX_AUDIO = 32000  # one second


def pack(header: dict, pcm: bytes) -> bytes:
    """One binary message: length of the header, the header as JSON, then the sound."""
    head = json.dumps(header, ensure_ascii=False, separators=(",", ":")).encode()
    head += b" " * (-(len(head) + 4) % 4)
    return len(head).to_bytes(4, "little") + head + pcm


class SocketClient:
    def __init__(self, ws: WebSocket):
        self._ws, self._lock = ws, asyncio.Lock()

    async def send(self, message: dict) -> None:
        async with self._lock:
            await self._ws.send_text(json.dumps(message, ensure_ascii=False, separators=(",", ":")))

    async def send_speech(self, header: dict, pcm: bytes) -> None:
        async with self._lock:
            await self._ws.send_bytes(pack(header, pcm))

    async def close(self, code: int) -> None:
        with contextlib.suppress(Exception):
            await self._ws.close(code)


def public_config(core: Core, stage: dict) -> dict | None:
    """What a display needs to know; nothing about prompts, documents or keys."""
    a = core.avatar(stage["avatar"]) or next(iter(core.avatars()), None)
    if a is None:
        return None
    s = {k: v for k, v in stage.items() if k not in ("token", "created", "updated")}
    g = a["look"].get("gender", "F")
    return {"stage": s, "avatar": {"id": a["id"], "name": a["name"], "look": a["look"], "energy": a["energy"], "updated": a["updated"]},
            "languages": [{"code": c, "native": languages.get(c).native, "name": languages.get(c).name,
                           "phrases": {k: languages.phrase(c, k, name_in(a, c), g) for k in ("listening", "thinking", "nudge")}} for c in a["languages"]],
            "language": a["default_language"], "version": core.version}


def stage_for(core: Core, sid: str, token: str | None) -> dict:
    s = core.stage(sid)
    if not s or not token or not hmac.compare_digest(token.encode(), s["token"].encode()):
        raise HTTPException(403, "This display link is no longer valid. Copy a new one from the Studio, Displays.")
    return s


def routes(core: Core, lan) -> APIRouter:
    r = APIRouter()

    @r.get("/api/stage/{sid}")
    async def config(sid: str, x_stage_token: str | None = Header(None)):
        c = public_config(core, stage_for(core, sid, x_stage_token))
        if c is None:
            raise HTTPException(409, "No avatar has been made yet. Open the Studio to create one.")
        return c

    @r.post("/api/stage/{sid}/wake")
    async def wake(sid: str, x_stage_token: str | None = Header(None)):
        """For a motion sensor or a push button on a small controller: greet whoever has just arrived."""
        stage_for(core, sid, x_stage_token)
        live = [s for s in core.sessions.values() if s.stage.get("id") == sid]
        for s in live:
            await s.client.send({"type": "wake"})
            if not s.awake:
                await s.greet()
        return {"displays": len(live)}

    @r.get("/api/stage/{sid}/page/{did}/{page}")
    async def page(sid: str, did: str, page: int, x_stage_token: str | None = Header(None)):
        """A picture of the page an answer came from."""
        s = stage_for(core, sid, x_stage_token)
        a = core.avatar(s["avatar"]) or {}
        d = core.db.one("SELECT * FROM documents WHERE id=?", (did,))
        if not d or d["collection_id"] not in a.get("answers", {}).get("knowledge", []):
            raise HTTPException(404, "This page is not available.")
        img = await asyncio.to_thread(page_picture, core, d, page)
        return Response(img, media_type="image/webp", headers={"Cache-Control": "private, max-age=86400"})

    @r.websocket("/ws/stage/{sid}")
    async def live(ws: WebSocket, sid: str):
        host = ws.headers.get("host", "")
        if not good_host(host, lan()) or not same_origin(ws.headers.get("origin"), host):
            await ws.close(4403)
            return
        await ws.accept()
        session: Session | None = None
        cid = new_id()
        client = SocketClient(ws)
        try:
            hello = await asyncio.wait_for(ws.receive_json(), 10)
            try:
                stage = stage_for(core, sid, str(hello.get("token", "")))
            except HTTPException as e:
                await client.send({"type": "error", "code": "token", "message": e.detail})
                await ws.close(4401)
                return
            if len(core.sessions) >= MAX_DISPLAYS:
                await client.send({"type": "error", "code": "full", "message": "Too many displays are connected."})
                await ws.close(4429)
                return
            avatar = core.avatar(stage["avatar"]) or next(iter(core.avatars()), None)
            if avatar is None:
                await client.send({"type": "error", "code": "no_avatar", "message": "No avatar has been made yet."})
                await ws.close(4409)
                return
            session = Session(core, stage, avatar, client, core.hear_pool, core.speak_pool)
            core.sessions[cid] = session
            await client.send({"type": "ready", **(public_config(core, stage) or {})})
            await session.start()
            await _serve(ws, session)
        except (WebSocketDisconnect, TimeoutError, json.JSONDecodeError, KeyError, RuntimeError) as e:
            log.debug("display %s left: %r", sid, e)
        finally:
            core.sessions.pop(cid, None)
            if session:
                await session.close()
            with contextlib.suppress(Exception):
                await ws.close()

    return r


async def _serve(ws: WebSocket, s: Session) -> None:
    second, count = time.monotonic(), 0
    while True:
        m = await ws.receive()
        if m["type"] == "websocket.disconnect":
            return
        if raw := m.get("bytes"):
            if len(raw) <= MAX_AUDIO:
                await s.audio(raw)
            continue
        text = m.get("text") or ""
        now = time.monotonic()
        if now - second > 1:
            second, count = now, 0
        count += 1
        if len(text) > 4000 or count > 60:
            continue
        d = json.loads(text)
        kind = d.get("type") if isinstance(d, dict) else None
        if kind == "listen":
            await s.listen(bool(d.get("on")))
        elif kind == "text":
            await s.ask(str(d.get("text", "")))
        elif kind == "lang":
            await s.set_language(str(d.get("lang", "")))
        elif kind == "interrupt":
            await s.interrupt("button")
        elif kind == "played":
            await s.played(int(d.get("id", 0)), str(d.get("state", "")))
        elif kind == "greet":
            await s.greet()
        elif kind == "reset":
            await s.reset()
        elif kind == "ping":
            await s.client.send({"type": "pong", "t": d.get("t")})


def page_picture(core: Core, doc: dict, page: int) -> bytes:
    import io

    if doc["kind"] != "pdf":
        raise HTTPException(404, "Only PDF pages can be shown.")
    file = core.paths.cache / "pages" / f"{doc['id']}-{page}.webp"
    if file.is_file():
        return file.read_bytes()
    import pypdfium2 as pdfium

    from ..knowledge.parse import PDF_LOCK

    with PDF_LOCK:
        pdf = pdfium.PdfDocument(core.knowledge.file(doc))
        try:
            if not 1 <= page <= len(pdf):
                raise HTTPException(404, "This page does not exist.")
            p = pdf[page - 1]
            w, h = p.get_size()
            img = p.render(scale=min(3.0, 1100 / max(w, h))).to_pil().convert("RGB")
            p.close()
        finally:
            pdf.close()
    buf = io.BytesIO()
    img.save(buf, "WEBP", quality=82)
    file.parent.mkdir(exist_ok=True)
    file.write_bytes(buf.getvalue())
    return buf.getvalue()
