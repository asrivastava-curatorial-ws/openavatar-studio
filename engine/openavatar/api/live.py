"""The connection between a display and the engine: microphone in, speech with mouth movements out."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import logging
import time

import numpy as np
from fastapi import APIRouter, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import Response

from .. import languages
from ..core import FRESH, STAGE, Core
from ..db import new_id
from ..dialogue import manners
from ..dialogue.session import Session
from ..tts.translit import name_in
from .figures import Hub
from .figures import routes as figure_routes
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
        self.tap = lambda message, pcm=None: None  # a physical figure listens in

    async def send(self, message: dict) -> None:
        self.tap(message)
        async with self._lock:
            await self._ws.send_text(json.dumps(message, ensure_ascii=False, separators=(",", ":")))

    async def send_speech(self, header: dict, pcm: bytes) -> None:
        self.tap(header, pcm)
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
    who = a["portrays"]["name"]  # a real person: the label says so and cannot be switched off
    return {"stage": {**s, "ai_label": bool(who) or s["ai_label"]}, "avatar": {"id": a["id"], "name": a["name"], "look": a["look"], "energy": a["energy"], "updated": a["updated"]},
            "languages": [{"code": c, "native": languages.get(c).native, "name": languages.get(c).name,
                           "quick": a["quick"].get(c, []),
                           "phrases": {**{k: manners.line(a, c, k) for k in ("listening", "thinking", "nudge", "resting")},
                                       "label": languages.phrase(c, "label_portrait", who if c == "en" else name_in({"name": who, "names": a["names"] if who == a["name"] else {}}, c)) if who
                                       else languages.phrase(c, "label")}} for c in a["languages"]],
            "language": a["default_language"], "version": core.version, "sound": core.sound(stage["id"]), "app": core.app}


async def show_changes(core: Core, before: dict, after: dict) -> None:
    """Displays pick up changes at once, and if possible without a break in the conversation."""
    changed = {k for k in STAGE if before.get(k) != after.get(k)}
    window = (before.get("layout") == "transparent") != (after.get("layout") == "transparent")  # that takes another kind of window
    for s in [s for s in core.sessions.values() if s.stage.get("id") == after["id"]]:
        shown = public_config(core, after)
        if window or shown is None or changed & set(FRESH):
            await s.client.send({"type": "reload"})
        else:
            s.stage.update({k: after[k] for k in (*changed, "name")})
            if changed:
                await s.client.send({"type": "adjust", "stage": shown["stage"]})


def stage_for(core: Core, sid: str, token: str | None) -> dict:
    s = core.stage(sid)
    if not s or not token or not hmac.compare_digest(token.encode(), s["token"].encode()):
        raise HTTPException(403, "This display link is no longer valid. Copy a new one from the Studio, Displays.")
    return s


def routes(core: Core, lan) -> APIRouter:
    r = APIRouter()
    hub = core.figures = Hub(core)
    r.include_router(figure_routes(core, hub, lan))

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
    async def page(sid: str, did: str, page: int, h: str = "", x_stage_token: str | None = Header(None)):
        """A picture of the page an answer came from; with a heading, of the part that begins there."""
        s = stage_for(core, sid, x_stage_token)
        a = core.avatar(s["avatar"]) or {}
        d = core.db.one("SELECT * FROM documents WHERE id=?", (did,))
        if not d or d["collection_id"] not in a.get("answers", {}).get("knowledge", []):
            raise HTTPException(404, "This page is not available.")
        img = await asyncio.to_thread(page_picture, core, d, page, h[:200])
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
            client.tap = lambda message, pcm=None: hub.event(session, message, pcm)
            await client.send({"type": "ready", **(public_config(core, stage) or {})})
            if stage["id"] in core.testing:
                await client.send({"type": "test", "on": True})
            await session.start()
            await hub.joined(session)
            await _serve(ws, session, hub)
        except (WebSocketDisconnect, TimeoutError, json.JSONDecodeError, KeyError, RuntimeError) as e:
            log.debug("display %s left: %r", sid, e)
        finally:
            core.sessions.pop(cid, None)
            if not any(s.stage.get("id") == sid for s in core.sessions.values()):
                core.problems.pop(f"mic {sid}", None)
            if session:
                hub.left(session)
                await session.close()
            with contextlib.suppress(Exception):
                await ws.close()

    return r


async def _serve(ws: WebSocket, s: Session, hub: Hub) -> None:
    second, count = time.monotonic(), 0
    while True:
        m = await ws.receive()
        if m["type"] == "websocket.disconnect":
            return
        if raw := m.get("bytes"):
            if len(raw) <= MAX_AUDIO:
                await s.audio(bytes(len(raw)) if hub.deaf(s) else raw)
            continue
        text = m.get("text") or ""
        if text.startswith('{"type":"motion"'):  # fifty a second, passed on unread
            if len(text) < 2000:
                hub.motion(s, text)
            continue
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
            hub.played(s, d)
        elif kind == "greet":
            await s.greet()
        elif kind == "reset":
            await s.reset()
        elif kind == "mic":
            _microphone(s, str(d.get("why", "")))
        elif kind == "ping":
            await s.client.send({"type": "pong", "t": d.get("t")})


MIC = {
    "other": "The chosen microphone is not connected. The standard one of this PC is used instead.",
    "missing": "No microphone was found. It is used as soon as you connect one.",
    "lost": "The microphone was disconnected. It is used again as soon as it is back.",
    "blocked": "The page may not use the microphone. Allow it, then tap the display.",
    "busy": "The microphone is used by another program. Close that program, then tap the display.",
    "failed": "The microphone could not be started. Check it in the sound settings, then tap the display.",
}


def _microphone(s: Session, why: str) -> None:
    """A display tells whether it can hear, so that the Studio shows it and not the avatar's face."""
    area = f"mic {s.stage['id']}"
    if why in MIC:
        s.core.report_problem(area, f"{s.stage.get('name') or 'A display'}: {MIC[why]}")
    else:
        s.core.problems.pop(area, None)


def page_picture(core: Core, doc: dict, page: int, heading: str = "") -> bytes:
    import io

    if doc["kind"] != "pdf":
        raise HTTPException(404, "Only PDF pages can be shown.")
    row = core.db.one("SELECT heading, text FROM chunks WHERE document_id=? AND page=? AND heading=? ORDER BY ord LIMIT 1", (doc["id"], page, heading)) if heading else None
    file = core.paths.cache / "pages" / f"{doc['id']}-{page}{'-' + hashlib.sha256(heading.encode()).hexdigest()[:10] if row else ''}.webp"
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
            top = _place_of(p, [row["heading"], " ".join(row["text"].split()[:5])]) if row else None
            img = p.render(scale=min(4.0, (1100 if top is None else 1700) / max(w, h))).to_pil().convert("RGB")
            p.close()
        finally:
            pdf.close()
    if top is not None:
        img = _part(img, top)
    buf = io.BytesIO()
    img.save(buf, "WEBP", quality=82)
    file.parent.mkdir(exist_ok=True)
    file.write_bytes(buf.getvalue())
    return buf.getvalue()


def _place_of(p, wanted: list[str]) -> float | None:
    """How far down the page these words are, 0..1."""
    if p.get_rotation():
        return None
    t = p.get_textpage()
    try:
        for words in wanted:
            if len(words) < 4 or not (hit := t.search(words[:80]).get_next()):
                continue
            return max(0.0, 1 - max(t.get_charbox(i)[3] for i in range(hit[0], hit[0] + min(8, hit[1]))) / p.get_height())
    finally:
        t.close()
    return None


def _part(img, top: float):
    """The printed width of the page, from just above `top`, about as high as it is wide: readable from where a visitor stands."""
    dark = np.asarray(img.convert("L")) < 246
    cols, rows = np.flatnonzero(dark.any(0)), np.flatnonzero(dark.any(1))
    if cols.size == 0:
        return img
    pad = img.width // 40
    x0, x1 = max(0, int(cols[0]) - pad), min(img.width, int(cols[-1]) + pad)
    width = x1 - x0
    y0 = max(0, int(top * img.height) - pad)
    last = rows[rows < y0 + width * 0.85]  # do not end in empty paper
    y1 = min(img.height, max(int(last[-1]) + pad if last.size else 0, y0 + width // 4))
    return img.crop((x0, y0, x1, y1))
