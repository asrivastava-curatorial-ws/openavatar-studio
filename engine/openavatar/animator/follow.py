"""The connection to the display whose avatar the figure copies. It is found by itself on this PC, or by its link on another one, and it comes back by itself."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import ssl
import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx

from ..paths import config_dir
from .signals import REST, SIGNALS

if TYPE_CHECKING:
    from .core import AnimatorCore

log = logging.getLogger("openavatar.follow")


class FollowError(ValueError):
    """The message is shown to the user."""


# ---------------------------------------------------------------- finding the Studio and the Runner on this PC
def beacons() -> list[dict]:
    """Programs of this user that are running now. The Runner first: visitors stand in front of it."""
    extra = [Path(p) for p in os.environ.get("OPENAVATAR_PEERS", "").split(os.pathsep) if p]
    out = []
    for d in extra or [config_dir("runner"), config_dir("studio")]:
        try:
            b = json.loads((d / "running.json").read_text())
            out.append({"app": str(b["app"]), "port": int(b["port"]), "key": str(b["key"])})
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


async def displays() -> list[dict]:
    """All displays of the programs that run on this PC."""
    out: list[dict] = []
    async with httpx.AsyncClient(trust_env=False, timeout=3) as c:
        for b in beacons():
            try:
                r = await c.get(f"http://127.0.0.1:{b['port']}/api/figures/displays", headers={"Authorization": f"Bearer {b['key']}"})
                if r.status_code != 200:
                    continue
                d = r.json()
                out += [{**x, "app": d["app"], "version": d["version"], "port": b["port"]} for x in d["displays"]]
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                continue
    return out


USUAL = (8775, 8765)  # where a Runner and a Studio answer


async def outdated() -> str:
    """Versions before 1.2 know nothing of figures and do not say where they are. That is told, instead of searching for ever."""
    async with httpx.AsyncClient(trust_env=False, timeout=0.6) as c:
        for port in USUAL:
            try:
                d = (await c.get(f"http://127.0.0.1:{port}/api/health")).json()
                app, version = str(d["app"]), str(d["version"])
                old = [int(x) for x in version.split(".")[:2]] < [1, 2]
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                continue
            if app.startswith("OpenAvatar") and old:
                return f"{app} {version} is running. Figures need version 1.2.0 or newer: please update it."
    return ""


def read_link(text: str) -> dict:
    """The link of a display on another PC, as the Studio and the Runner show it for tablets."""
    m = re.fullmatch(r"\s*(https?)://([\w.\-]+|\[[0-9a-fA-F:]+\])(?::(\d{2,5}))?/stage/([\w:\-]{1,60})#t=([\w\-]{8,100})\s*", text)
    if not m:
        raise FollowError("This is not the link of a display. In the Studio, open Displays and copy the link of the display; it ends with #t= and a long code.")
    scheme, host, port, sid, token = m.groups()
    return {"url": f"{scheme}://{host}:{port or (443 if scheme == 'https' else 80)}", "display": sid, "token": token}


class Follow:
    def __init__(self, core: AnimatorCore):
        self.core = core
        self.state, self.error = "searching", ""  # searching, connected, off
        self.about: dict[str, Any] = {}
        self.open = False
        self.talk: dict[str, str] = {"question": "", "answer": "", "state": ""}
        self.taps: list[Callable[[str, Any], None]] = []  # the recorder listens in
        self.near: list[dict] = []
        self._ws: Any = None
        self._again = asyncio.Event()
        self._take: list[int] = []
        self._plain = True  # the movements arrive in our own order
        self._sound = False
        self._turn = 0

    # ------------------------------------------------------------ choosing
    async def look(self) -> list[dict]:
        self.near = await displays()
        return self.near

    async def link(self, text: str) -> None:
        """Another PC: from now on only the one with this encryption key is accepted."""
        from ..runner.pairing import identity, trusting

        d = read_link(text)
        key = pem = ""
        if d["url"].startswith("https"):
            host, port = d["url"][8:].rsplit(":", 1)
            pem = await asyncio.to_thread(_certificate, host.strip("[]"), int(port))
            key = identity(pem.encode())
        try:
            async with httpx.AsyncClient(verify=trusting(pem) if pem else True, trust_env=False, timeout=6) as c:
                r = await c.get(f"{d['url']}/api/stage/{d['display']}", headers={"x-stage-token": d["token"]})
        except httpx.HTTPError as e:
            raise FollowError("That PC does not answer. Is it switched on and in the same network?") from e
        if r.status_code != 200:
            raise FollowError("This link is no longer valid. Copy a new one from the Studio, Displays.")
        j = r.json()
        self.core.site.change(follow={"mode": "link", **d, "key": key, "certificate": pem, "name": f"{j['stage']['name']} ({j['avatar']['name']})"})
        self.restart()

    def choose(self, mode: str, app: str = "", display: str = "") -> None:
        x = next((d for d in self.near if d["app"] == app and d["id"] == display), None)
        old = self.core.site["follow"]
        self.core.site.change(follow={**old, "mode": mode, "app": app, "display": display, "name": f"{x['name']} ({x['avatar']})" if x else old["name"]} if mode == "here" else {**old, "mode": mode})
        self.restart()

    def restart(self) -> None:
        self._turn += 1
        self._again.set()
        if self._ws is not None:
            asyncio.get_running_loop().create_task(self._ws.close())

    # ------------------------------------------------------------ the connection
    async def run(self) -> None:
        wait = 0.5
        while True:
            self._again.clear()
            turn = self._turn
            try:
                target = await self._target()
                if target:
                    await self._connection(target)
                    wait = 0.5
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.error = str(e) if isinstance(e, FollowError) else "The display does not answer. The connection is tried again."
                log.debug("following: %r", e)
            was = self.state
            self.state = "off" if self.core.site["follow"]["mode"] == "none" else "searching"
            self.open, self._ws = False, None
            if was == "connected":
                log.info("the display is not reachable any more")
                self.core.changed()
            if turn == self._turn:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._again.wait(), wait)
                wait = min(3.0, wait * 1.5)

    async def _target(self) -> dict | None:
        f = self.core.site["follow"]
        if f["mode"] == "none":
            return None
        if f["mode"] == "link":
            if not f["url"]:
                return None
            return {"url": f["url"], "display": f["display"], "token": f["token"], "certificate": f["certificate"]}
        all_ = await self.look()
        mine = [d for d in all_ if d["id"] == f["display"]] if f["mode"] == "here" else all_
        suits = self.core.drive.figure["suits"].casefold()  # Jonaki's motors go with Jonaki's display
        mine.sort(key=lambda d: (not d["open"], d["app"] != f["app"] if f["mode"] == "here" else not suits or suits not in d["avatar"].casefold()))  # the one that is open, else the one that fits, else the first
        if not mine:
            self.error = ("" if all_ else await outdated()) or ("" if f["mode"] == "auto" else "The chosen display is not there. Is the Studio or the Runner running?")
            return None
        x = mine[0]
        return {"url": f"http://127.0.0.1:{x['port']}", "display": x["id"], "token": x["token"], "certificate": "", "app": x["app"], "was_open": x["open"]}

    async def _connection(self, t: dict) -> None:
        import websockets

        from ..runner.pairing import trusting

        url = t["url"].replace("http", "ws", 1) + f"/ws/figure/{t['display']}"
        async with websockets.connect(url, ssl=trusting(t["certificate"]) if t["certificate"] else None, open_timeout=6, ping_interval=8, ping_timeout=8, max_size=1 << 23, proxy=None) as ws:
            self._ws = ws
            await ws.send(json.dumps({"type": "hello", "token": t["token"], "lead": self.core.drive.rig.lead}))
            hello = json.loads(await asyncio.wait_for(ws.recv(), 6))
            if hello.get("type") != "hello":
                raise FollowError("This program is too old for a figure. Please update it.")
            self.about = {"display": hello["display"], "avatar": hello["avatar"], "app": hello["app"], "url": t["url"], "token": t["token"], "version": hello["version"]}
            names = {n: i for i, n in enumerate(hello["names"])}
            self._take = [names.get(s.id, -1) for s in SIGNALS]
            self._plain = self._take == list(range(len(hello["names"])))
            self.open, self.state, self.error = bool(hello["open"]), "connected", ""
            self.talk = {"question": "", "answer": "", "state": hello.get("state", "")}
            log.info("following %s (%s)", hello["display"]["name"], t["url"])
            self.core.changed()
            await self.tell()
            watch = asyncio.create_task(self._watch(ws, t))
            try:
                async for m in ws:
                    self._heard(m)
            finally:
                watch.cancel()

    async def _watch(self, ws, t: dict) -> None:
        """In automatic mode: if another display has been opened and this one is closed, go there."""
        while True:
            await asyncio.sleep(3)
            if self.core.site["follow"]["mode"] == "auto" and not self.open and any(d["open"] and d["id"] != t["display"] for d in await self.look()):
                await ws.close()
                return

    async def tell(self, sound: bool | None = None) -> None:
        """The head start that our motors need, and whether we also want to have the sound."""
        if sound is not None:
            self._sound = sound
        if self._ws is not None:
            with contextlib.suppress(Exception):
                await self._ws.send(json.dumps({"type": "follow", "lead": self.core.drive.rig.lead, "sound": self._sound}))

    async def greet(self) -> bool:
        if self._ws is None or not self.open:
            return False
        with contextlib.suppress(Exception):
            await self._ws.send(json.dumps({"type": "greet"}))
            return True
        return False

    def _heard(self, m: str | bytes) -> None:
        now = time.monotonic()
        if isinstance(m, bytes):
            for tap in self.taps:
                tap("speech", m)
            return
        d = json.loads(m)
        kind = d.get("type")
        if kind == "motion":
            v = d["v"]
            if not self._plain:
                v = [v[i] if 0 <= i < len(v) else REST[k] for k, i in enumerate(self._take)]
            if len(v) != len(REST):
                return
            drive = self.core.drive
            with drive.lock:
                drive.live.put(float(d["t"]), v, now)
            for tap in self.taps:
                tap("motion", (float(d["t"]), v))
            return
        if kind == "open":
            self.open = bool(d["open"])
            self.talk["state"] = "" if not self.open else self.talk["state"]
        elif kind == "state":
            self.talk["state"] = d["state"]
        elif kind == "final":
            self.talk.update(question=d["text"], answer="")
        elif kind == "say":
            if not d.get("filler"):  # "Let me think" is not part of the answer
                self.talk["answer"] = (self.talk["answer"] + " " + d["text"]).strip()[-600:]
        elif kind == "reset":
            self.talk.update(question="", answer="")
        for tap in self.taps:
            tap(kind, d)
        self.core.changed()


def _certificate(host: str, port: int) -> str:
    import socket

    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    try:
        with socket.create_connection((host, port), timeout=6) as raw, ctx.wrap_socket(raw, server_hostname=host) as s:
            return ssl.DER_cert_to_PEM_cert(s.getpeercert(True) or b"")
    except (OSError, ssl.SSLError) as e:
        raise FollowError("That PC does not answer. Is it switched on and in the same network?") from e
