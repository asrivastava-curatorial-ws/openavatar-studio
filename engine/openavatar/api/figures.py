"""Physical figures: an Animator, on this PC or another one, follows a display and copies what its avatar does.

Displays work out the movements themselves, because only they know what is seen and heard at this very moment. As long as a figure follows
a display, the display reports fifty times a second how the avatar is held; here that is passed on unchanged.
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import logging
import os
import secrets
import time
from collections import deque
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import APIRouter, Header, HTTPException, WebSocket, WebSocketDisconnect

from ..animator.signals import SIGNALS
from ..paths import atomic_write
from .security import good_host, same_origin

if TYPE_CHECKING:
    from ..core import Core
    from ..dialogue.session import Session

log = logging.getLogger("openavatar.figures")
MAX_FOLLOWERS = 8
LONGEST_LEAD = 400  # ms by which the sound may start later, so that slow motors are in time
PASSED_ON = {"state", "final", "done", "stop", "reset"}


class Follower:
    """One Animator. If its network is slow it misses old movements, never the newest."""

    def __init__(self, ws: WebSocket, sid: str):
        self.ws, self.sid = ws, sid
        self.lead, self.sound, self.pause = 0, False, False
        self._queue: deque[str | bytes] = deque()
        self._motion: str | None = None
        self._more = asyncio.Event()

    def motion(self, text: str) -> None:
        self._motion = text
        self._more.set()

    def tell(self, what: str | bytes | dict) -> None:
        if len(self._queue) < 400:
            self._queue.append(json.dumps(what, ensure_ascii=False, separators=(",", ":")) if isinstance(what, dict) else what)
            self._more.set()

    async def deliver(self) -> None:
        while True:
            await self._more.wait()
            self._more.clear()
            while self._queue or self._motion:
                if self._queue:
                    x = self._queue.popleft()
                else:
                    x, self._motion = self._motion, None
                await (self.ws.send_bytes(x) if isinstance(x, bytes) else self.ws.send_text(x or ""))


class Hub:
    def __init__(self, core: Core):
        self.core = core
        self.followers: dict[str, set[Follower]] = {}
        self._leader: dict[str, Session] = {}
        self.key = secrets.token_urlsafe(24)
        self._beacon: Path | None = None

    # ------------------------------------------------------------ displays
    def _open(self, sid: str) -> list[Session]:
        return [s for s in self.core.sessions.values() if s.stage.get("id") == sid]

    def wish(self, sid: str) -> dict:
        """What a display has to know: is there a figure, and how much of a head start does it need?"""
        f = self.followers.get(sid) or set()
        return {"type": "figure", "on": bool(f), "lead": max((x.lead for x in f), default=0)}

    def deaf(self, session: Session) -> bool:
        """The figure is playing a show; what the microphone hears now is not a visitor."""
        return any(f.pause for f in self.followers.get(session.stage["id"], ()))

    async def changed(self, sid: str) -> None:
        for s in self._open(sid):
            with contextlib.suppress(Exception):
                await s.client.send(self.wish(sid))

    async def joined(self, session: Session) -> None:
        """A display has been opened."""
        sid = session.stage["id"]
        for f in self.followers.get(sid, ()):
            f.tell({"type": "open", "open": True})
        if self.followers.get(sid):
            await session.client.send(self.wish(sid))

    def left(self, session: Session) -> None:
        sid = session.stage["id"]
        if self._leader.get(sid) is session:
            self._leader.pop(sid)
        if not self._open(sid):
            for f in self.followers.get(sid, ()):
                f.tell({"type": "open", "open": False})

    def _leads(self, session: Session) -> bool:
        """If a display is open twice, the figure follows the one where something happens."""
        sid = session.stage["id"]
        now = self._leader.get(sid)
        if now is None or now not in self.core.sessions.values() or (now.state in ("idle", "asleep", "resting") and session.state not in ("idle", "asleep", "resting")):
            self._leader[sid] = now = session
        return now is session

    def motion(self, session: Session, text: str) -> None:
        f = self.followers.get(session.stage["id"])
        if f and self._leads(session):
            for x in f:
                x.motion(text)

    def played(self, session: Session, d: dict) -> None:
        for f in self.followers.get(session.stage["id"], ()):
            if f.sound and self._leads(session):
                f.tell({"type": "played", "id": d.get("id"), "state": d.get("state"), "at": d.get("at")})

    def event(self, session: Session | None, message: dict, pcm: bytes | None = None) -> None:
        if session is None or not (fs := self.followers.get(session.stage["id"])) or not self._leads(session):
            return
        if pcm is not None:
            from .live import pack

            raw = pack(message, pcm) if any(f.sound for f in fs) else b""
            for f in fs:
                f.tell({"type": "say", "id": message["id"], "text": message["text"], "lang": message["lang"], "ms": message["ms"], "filler": bool(message.get("filler"))})
                if f.sound:
                    f.tell(raw)
        elif message.get("type") in PASSED_ON:
            for f in fs:
                f.tell(message)

    # ------------------------------------------------------------ being found by an Animator on this PC
    def announce(self, port: int) -> None:
        """A small file that only this user can read says where we are. An Animator of the same user finds us by it."""
        self._beacon = self.core.paths.config / "running.json"
        with contextlib.suppress(OSError):
            atomic_write(self._beacon, json.dumps({"app": self.core.app, "port": port, "key": self.key, "pid": os.getpid(), "since": time.time()}), 0o600)

    def withdraw(self) -> None:
        if self._beacon:
            with contextlib.suppress(OSError, ValueError):
                if json.loads(self._beacon.read_text()).get("key") == self.key:
                    self._beacon.unlink()

    def displays(self) -> list[dict]:
        out = []
        for s in self.core.stages():
            a = self.core.avatar(s["avatar"]) or next(iter(self.core.avatars()), None)
            here = self._open(s["id"])
            out.append({"id": s["id"], "name": s["name"], "token": s["token"], "avatar": a["name"] if a else "", "kind": a["look"]["kind"] if a else "", "model": a["look"]["model"] if a else "", "open": bool(here), "state": here[0].state if here else ""})
        return out


def routes(core: Core, hub: Hub, lan) -> APIRouter:
    r = APIRouter()

    @r.get("/api/figures/displays")
    async def displays(authorization: str = Header("")):
        if not hmac.compare_digest(authorization.removeprefix("Bearer ").strip().encode(), hub.key.encode()):
            raise HTTPException(401, "Only an Animator on this PC may ask that.")
        return {"app": core.app, "version": core.version, "displays": hub.displays()}

    @r.websocket("/ws/figure/{sid}")
    async def follow(ws: WebSocket, sid: str):
        from .live import stage_for

        host = ws.headers.get("host", "")
        if not good_host(host, lan()) or not same_origin(ws.headers.get("origin"), host):
            await ws.close(4403)
            return
        await ws.accept()
        f = Follower(ws, sid)
        sender = None
        try:
            hello = await asyncio.wait_for(ws.receive_json(), 10)
            try:
                stage = stage_for(core, sid, str(hello.get("token", "")))
            except HTTPException:
                await ws.close(4401)
                return
            if sum(map(len, hub.followers.values())) >= MAX_FOLLOWERS:
                await ws.close(4429)
                return
            a = core.avatar(stage["avatar"]) or next(iter(core.avatars()), None)
            f.lead = _lead(hello.get("lead"))
            here = hub._open(sid)
            f.tell({"type": "hello", "display": {"id": sid, "name": stage["name"]}, "avatar": {"name": a["name"], "kind": a["look"]["kind"], "model": a["look"]["model"]} if a else None, "app": core.app, "version": core.version,
                    "names": [s.id for s in SIGNALS], "open": bool(here), "state": here[0].state if here else ""})
            sender = asyncio.create_task(f.deliver())
            hub.followers.setdefault(sid, set()).add(f)
            log.info("a figure follows %s", stage["name"])
            await hub.changed(sid)
            while True:
                d = await ws.receive_json()
                kind = d.get("type") if isinstance(d, dict) else None
                if kind == "follow":
                    f.lead, f.sound = _lead(d.get("lead")), bool(d.get("sound"))
                    await hub.changed(sid)
                elif kind == "ping":
                    f.tell({"type": "pong"})
                elif kind == "pause":  # a show is played: its sound must not be taken for a question
                    f.pause = bool(d.get("on"))
                elif kind == "greet":  # a push button on the figure
                    for s in hub._open(sid):
                        await s.client.send({"type": "wake"})
                        if not s.awake:
                            await s.greet()
        except (WebSocketDisconnect, TimeoutError, json.JSONDecodeError, KeyError, RuntimeError, ValueError) as e:
            log.debug("a figure left: %r", e)
        finally:
            if sender:
                sender.cancel()
            if f in hub.followers.get(sid, ()):
                hub.followers[sid].discard(f)
                log.info("a figure does not follow %s any more", sid)
                await hub.changed(sid)
            with contextlib.suppress(Exception):
                await ws.close()

    return r


def _lead(v) -> int:
    try:
        return int(min(LONGEST_LEAD, max(0, float(v))))
    except (TypeError, ValueError):
        return 0
