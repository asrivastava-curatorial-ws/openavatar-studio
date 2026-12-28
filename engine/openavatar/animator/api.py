"""What the Animator's pages may ask: figures, motors, boards, shows and settings. The live connection carries positions and hand movements."""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import logging
import re
import time
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response

from .. import __version__, paths
from ..api.common import MB, body, raw_body
from ..api.security import COOKIE, Gate, addresses, good_host, same_origin
from ..db import new_id
from . import boards, figures, firmware, servos, shows, signals, templates
from .boards import BoardError, own
from .core import AnimatorCore
from .follow import FollowError
from .shows import BadShow

log = logging.getLogger("openavatar.animator")


def attachment(raw: bytes, name: str, kind: str = "application/octet-stream") -> Response:
    safe = re.sub(r"[^\w\-. ]+", " ", name).strip() or "file"
    return Response(raw, media_type=kind, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(safe)}"})


class Job:
    """One long piece of work at a time: putting the program on a board."""

    def __init__(self) -> None:
        self.state, self.fraction, self.text, self.error = "none", 0.0, "", ""

    def tell(self, f: float, t: str) -> None:
        self.fraction, self.text = round(f, 3), t

    def public(self) -> dict:
        return {"state": self.state, "fraction": self.fraction, "text": self.text, "error": self.error}


def routes(core: AnimatorCore, gate: Gate, control) -> APIRouter:
    r = APIRouter(prefix="/api", dependencies=[Depends(gate.admin)])
    drive, site = core.drive, core.site
    job = Job()

    def plain(e: Exception, code: int = 400) -> HTTPException:
        return HTTPException(code, str(e))

    # ------------------------------------------------------------ overview
    def about() -> dict[str, Any]:
        f = core.figure
        return {
            "version": __version__, "news": core.news, "site": site.public(), "figure": f, "problems": figures.problems(f) if f else [], "figures": core.library.all(), "follow": {
                "state": core.follow.state, "error": core.follow.error, "open": core.follow.open, "near": [{k: d[k] for k in ("id", "name", "avatar", "app", "open")} for d in core.follow.near], "talk": core.follow.talk,
                "about": {k: v for k, v in core.follow.about.items() if k not in ("token", "url")} if core.follow.state == "connected" else None},
            "shows": core.shows.all(), "playing": {"id": core.playing.show["id"], "position": round(core.playing.position, 2)} if core.playing else None, "recording": round(core.recorder.seconds, 1) if core.recorder else None,
            "care": core.care.of(site["figure"]), "problems_here": {k: v["message"] for k, v in core.problems.items()}, "unattended": core.unattended, "player": bool(core.players),
            "network": {"addresses": addresses(), "ports": control.ports, "has_pin": gate.has_pin}, "folder": str(core.paths.projects), "job": job.public(),
        }

    @r.get("/animator")
    async def everything():
        return about()

    @r.get("/animator/words")
    async def words():
        """What never changes while the program runs."""
        return {"signals": signals.public(), "servos": servos.public(), "kinds": [{"id": k, **v, "sockets": own.pins(k, 0), "buttons": own.BUTTONS.get(k, []), "own": k in figures.OWN} for k, v in figures.KINDS.items()],
                "templates": templates.listing(), "usual": {s.id: templates.usual(s.id) for s in signals.SIGNALS if s.group != "What happens"}, "calm": {s.id: templates.CALM.get(s.id, templates.CALM.get(s.id[:-1], 200)) for s in signals.SIGNALS}}

    @r.put("/animator")
    async def change(request: Request):
        d = await body(request)
        site.change(**{k: d[k] for k in ("autostart", "begin", "camera", "sound", "schedule", "remind") if k in d})
        if "camera" in d:
            core.gaze.change(site["camera"])
        if "begin" in d:
            core.unattended = site["begin"]
        if "network" in d:
            if d["network"] and not gate.has_pin:
                raise HTTPException(400, "Set a PIN first. Without it, everybody in the network could move the motors.")
            site.change(network=bool(d["network"]))
            await control.network(site["network"])
        control.tell_shell("apply")
        core.changed()
        return about()

    async def again() -> None:
        """Every open page connects anew: a tablet that signed in with the old PIN is asked for the new one."""
        await asyncio.sleep(0.2)  # the page that changed it gets its new session first
        core.changed()
        for p in list(core.pages):
            with contextlib.suppress(Exception):
                await p.ws.close(1012)
        await control.network(site["network"])

    @r.put("/pin")
    async def pin(request: Request, response: Response):
        new = str((await body(request)).get("pin", ""))
        gate.change_pin(new, request, response)
        if not new:
            site.change(network=False)
        core.spawn(again(), "pin")
        return {"has_pin": gate.has_pin}

    @r.get("/animator/shell")
    async def shell():
        """For the desktop program."""
        return {"autostart": site["autostart"], "camera": site["camera"]["on"]}

    # ------------------------------------------------------------ which avatar
    @r.get("/displays")
    async def displays():
        await core.follow.look()
        return about()["follow"]

    @r.post("/follow")
    async def follow(request: Request):
        d = await body(request)
        try:
            if d.get("link"):
                await core.follow.link(str(d["link"]))
            elif d.get("mode") in ("auto", "here", "none"):
                core.follow.choose(d["mode"], str(d.get("app", "")), str(d.get("display", "")))
            else:
                raise HTTPException(400, "Choose a display.")
        except FollowError as e:
            raise plain(e) from e
        core.changed()
        return about()["follow"]

    @r.post("/greet")
    async def greet():
        if not await core.follow.greet():
            raise HTTPException(409, "The display of the avatar is not open.")
        return {"ok": True}

    @r.post("/display/open")
    async def open_display():
        """Opens the display of the avatar in a window of this PC, for figures that have no screen beside them."""
        a = core.follow.about
        if core.follow.state != "connected":
            raise HTTPException(409, "No display has been found yet.")
        url = f"{a['url']}/stage/{a['display']['id']}#t={a['token']}"
        control.tell_shell(f"open {url}")
        return {"url": url}

    # ------------------------------------------------------------ figures
    @r.post("/figures")
    async def new_figure(request: Request):
        d = await body(request)
        try:
            if d.get("copy"):
                f = core.library.get(str(d["copy"]))
                f = core.library.save({**f, "id": new_id(), "name": str(d.get("name") or f"{f['name']} (copy)")})
            else:
                t = str(d.get("template") or "")
                f = templates.make(t) if t in templates.READY else figures.check({"boards": [{"kind": "arduino"}]})
                f = core.library.save({**f, "id": new_id(), **({"name": str(d["name"])} if d.get("name") else {})})
        except figures.BadFigure as e:
            raise plain(e) from e
        return core.use(f["id"])

    @r.put("/figures/{fid}")
    async def save_figure(fid: str, request: Request):
        d = await body(request)
        try:
            core.library.get(fid)
            return core.save({**d, "id": fid})
        except figures.BadFigure as e:
            raise plain(e) from e

    @r.post("/figures/{fid}/use")
    async def use(fid: str):
        try:
            return core.use(fid)
        except figures.BadFigure as e:
            raise plain(e) from e

    @r.delete("/figures/{fid}")
    async def delete_figure(fid: str):
        if site["figure"] == fid:
            drive.stop()
            site.change(figure="")
            drive.load(figures.check({}))
        try:
            core.library.delete(fid)
        except figures.BadFigure as e:
            raise plain(e) from e
        core.changed()
        return {"ok": True}

    @r.get("/figures/{fid}/file")
    async def figure_file(fid: str):
        try:
            f = core.library.get(fid)
        except figures.BadFigure as e:
            raise plain(e, 404) from e
        return attachment(json.dumps(f, ensure_ascii=False, indent=1).encode(), f"{f['name']}{figures.ENDING}", "application/json")

    @r.post("/figures/file")
    async def take_figure(request: Request):
        try:
            f = core.library.take(await raw_body(request, 5 * MB))
        except figures.BadFigure as e:
            raise plain(e) from e
        return core.use(f["id"])

    # ------------------------------------------------------------ motors
    @r.post("/motors/{what}")
    async def motors(what: str):
        try:
            if what == "start":
                drive.start()
                core.unattended = site["begin"]
            elif what == "stop":
                core.unattended = False
                drive.stop()
            elif what == "halt":
                core.unattended = False
                drive.halt()
            elif what == "release":
                drive.release()
            else:
                raise HTTPException(404, "Not found.")
        except BoardError as e:
            raise plain(e, 409) from e
        core.changed()
        return drive.view()

    @r.post("/care/{motor}")
    async def renewed(motor: str):
        """This motor has been exchanged."""
        core._count()
        core.care.renew(site["figure"], motor)
        core.changed()
        return core.care.of(site["figure"])

    # ------------------------------------------------------------ boards
    @r.get("/ports")
    async def ports():
        found = await asyncio.to_thread(boards.ports)
        used = {x.info.get("port"): x.board["id"] for x in drive.links.values() if x.connected}
        return {"ports": [{**p, "board": used.get(p["port"])} for p in found], "pico": await asyncio.to_thread(firmware.pico_drives)}

    @r.post("/boards/install")
    async def install(request: Request):
        """Puts our program on a board. The port is ours for that time."""
        d = await body(request)
        port, kind = str(d.get("port", "")), str(d.get("kind", "arduino"))
        if job.state == "working":
            raise HTTPException(409, "A board is just being prepared.")
        if kind != "pico" and not any(p["port"] == port for p in await asyncio.to_thread(boards.ports)):
            raise HTTPException(400, "Connect the board and choose its USB port.")
        if drive.state not in ("off", "halted"):
            raise HTTPException(409, "Stop the motors first.")
        job.__init__()  # type: ignore[misc]
        job.state = "working"

        def work() -> str:
            if kind == "pico":
                firmware.install_pico(port, job.tell)
                time.sleep(3)
            else:
                firmware.install(port, kind, job.tell)
                _name_board(port)
            return "The board is ready"

        core.spawn(alone(work, lambda x: x.info.get("port") == port or (x.board["kind"] in figures.OWN and not x.connected)), "install")
        return job.public()

    async def alone(work, holds) -> None:
        """Long work with a port that must be ours alone; whoever holds it lets go of it for that time."""
        f = drive.figure
        holders = [x for x in drive.links.values() if holds(x)]
        try:
            for x in holders:
                x.end()
            await asyncio.to_thread(lambda: [x.join(6) for x in holders if x.is_alive()])
            job.text = await asyncio.to_thread(work)
            job.state, job.fraction = "done", 1.0
        except BoardError as e:
            job.state, job.error = "failed", str(e)
        except Exception as e:
            log.exception("a board could not be prepared")
            job.state, job.error = "failed", f"This did not work: {e}"
        finally:
            drive.load(f)
            core.changed()

    @r.get("/boards/job")
    async def board_job():
        return job.public()

    @r.get("/boards/sketch")
    async def sketch():
        """The source of the board program, for the Arduino IDE."""
        folder = next((p for p in (paths.PACKAGE.parent.parent / "board" / "OpenAvatarBoard", Path(__file__).parent / "firmware" / "OpenAvatarBoard") if p.is_dir()), None)
        if folder is None:
            raise HTTPException(404, "The source is not part of this installation.")
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(folder.iterdir()):
                z.write(f, f"OpenAvatarBoard/{f.name}")
        return attachment(out.getvalue(), "OpenAvatarBoard.zip", "application/zip")

    @r.post("/boards/number")
    async def number(request: Request):
        """Gives a motor on a data line another number. It must be the only one that is connected."""
        d = await body(request)
        b = next((b for b in drive.figure["boards"] if b["id"] == d.get("board") and b["kind"] in figures.BAUD), None)
        new = int(d["number"]) if isinstance(d.get("number"), int) and 0 < d["number"] < 253 else 0
        if not b or not new:
            raise HTTPException(400, "Type a number from 1 to 252.")
        if job.state == "working" or drive.state not in ("off", "halted"):
            raise HTTPException(409, "Stop the motors first.")
        port = boards.locate(b) or next((p["port"] for p in await asyncio.to_thread(boards.ports) if p["kind"] == b["kind"]), "")
        if not port:
            raise HTTPException(400, "Connect the adapter and choose its USB port.")
        job.__init__()  # type: ignore[misc]
        job.state = "working"

        def work() -> str:
            x = boards.make(b, [], [])
            try:
                old = x.renumber(port, new, job.tell)
            finally:
                x.close()
            return f"The motor has the number {new} now." if old != new else f"The motor had the number {new} already."

        core.spawn(alone(work, lambda x: x.board["id"] == b["id"]), "number")
        return job.public()

    # ------------------------------------------------------------ shows
    @r.post("/shows")
    async def new_show(request: Request):
        s = core.shows.save({**(await body(request)), "id": new_id()})
        core.changed()
        return s

    @r.put("/shows/{sid}")
    async def save_show(sid: str, request: Request):
        d = await body(request)
        try:
            s = core.shows.save({**core.shows.get(sid), **{k: d[k] for k in ("name", "text", "lang", "volume") if k in d}})
        except BadShow as e:
            raise plain(e) from e
        core.changed()
        return s

    @r.delete("/shows/{sid}")
    async def delete_show(sid: str):
        if core.playing and core.playing.show["id"] == sid:
            await core.end_show()
        try:
            core.shows.delete(sid)
        except BadShow as e:
            raise plain(e) from e
        site.change(schedule=[p for p in site["schedule"] if p["show"] != sid])
        core.changed()
        return {"ok": True}

    @r.get("/shows/{sid}/motion")
    async def motion(sid: str):
        try:
            m = await asyncio.to_thread(core.shows.motion, sid)
        except BadShow as e:
            raise plain(e, 404) from e
        return Response(m.astype("<i2").tobytes(), media_type="application/octet-stream")

    @r.put("/shows/{sid}/motion")
    async def put_motion(sid: str, request: Request):
        try:
            s = core.shows.put_motion(sid, await raw_body(request, shows.LONGEST * shows.RATE * 2 * len(signals.SIGNALS) + 1))
        except BadShow as e:
            raise plain(e) from e
        core.changed()
        return s

    @r.get("/shows/{sid}/sound")
    async def sound(sid: str):
        try:
            return FileResponse(core.shows.sound(sid), media_type="audio/wav")
        except BadShow as e:
            raise plain(e, 404) from e

    @r.put("/shows/{sid}/sound")
    async def put_sound(sid: str, request: Request):
        raw = await raw_body(request, shows.MAX_SOUND)
        try:
            await asyncio.to_thread(core.shows.put_sound, sid, raw)
        except BadShow as e:
            raise plain(e) from e
        core.changed()
        return core.shows.get(sid)

    @r.post("/shows/lips")
    async def lips(request: Request, text: str = "", lang: str = "en"):
        """Mouth shapes for a recording: from the sound alone, or better with the words that are spoken."""
        from ..lipsync import visemes

        raw = await raw_body(request, shows.MAX_SOUND)
        try:
            x, rate = shows.read_wav(raw)
        except BadShow as e:
            raise plain(e) from e
        return {"lips": await asyncio.to_thread(visemes.listen, x.astype("float32") / 32768, rate, text[:6000], lang if lang in ("en", "hi", "kn", "as") else "en")}

    @r.get("/shows/{sid}/file")
    async def show_file(sid: str):
        try:
            s = core.shows.get(sid)
            return attachment(await asyncio.to_thread(core.shows.pack, sid), f"{s['name']}{shows.ENDING}", "application/zip")
        except BadShow as e:
            raise plain(e, 404) from e

    @r.post("/shows/file")
    async def take_show(request: Request):
        raw = await raw_body(request, shows.MAX_SOUND + 40 * MB)
        try:
            s = await asyncio.to_thread(core.shows.take, raw)
        except BadShow as e:
            raise plain(e) from e
        core.changed()
        return s

    @r.post("/shows/{sid}/play")
    async def play(sid: str, request: Request):
        d = await body(request)
        try:
            return await core.play(sid, max(0.0, float(d.get("from") or 0)))
        except BadShow as e:
            raise plain(e) from e

    @r.post("/show/stop")
    async def stop_show():
        await core.end_show()
        return {"ok": True}

    @r.post("/show/record")
    async def record(request: Request):
        d = await body(request)
        try:
            if d.get("stop"):
                return await core.end_record(str(d.get("name", ""))[:80])
            await core.record()
        except BadShow as e:
            raise plain(e, 409) from e
        return {"ok": True}

    # ------------------------------------------------------------ folder and log
    @r.get("/storage")
    async def storage():
        p = core.paths
        return {"projects": str(p.projects), "projects_free_gb": paths.free_gb(p.projects), "projects_bytes": await asyncio.to_thread(paths.folder_size, p.projects), "job": control.moving}

    @r.post("/storage/check")
    async def check_storage(request: Request):
        return paths.inspect(str((await body(request)).get("folder", "")), 0.1, None)

    @r.get("/storage/browse")
    async def browse(folder: str = ""):
        return paths.browse(folder)

    @r.post("/storage/move")
    async def move(request: Request):
        d = await body(request)
        new = Path(str(d.get("projects", ""))).expanduser().resolve()
        if new == core.paths.projects:
            raise HTTPException(400, "This is already the current folder.")
        c = paths.inspect(str(new), 0.05, None)
        if not c["ok"]:
            raise HTTPException(400, c["message"])
        if control.moving and control.moving["state"] == "working":
            raise HTTPException(409, "Files are already being moved.")
        control.move({"projects": new}, bool(d.get("keep")))
        return control.moving

    @r.get("/logs")
    async def logs(lines: int = 300):
        f = core.paths.logs / "engine.log"
        raw = await asyncio.to_thread(lambda: f.read_bytes()[-200_000:]) if f.is_file() else b""
        return {"text": "\n".join(raw.decode(errors="replace").splitlines()[-min(2000, lines):])}

    @r.post("/restart")
    async def restart():
        control.restart("Restarting")
        return {"ok": True}

    @r.post("/quit")
    async def quit_():
        control.quit()
        return {"ok": True}

    return r


def _name_board(port: str) -> None:
    """Every board gets a number of its own, so that it is known again in another socket."""
    import secrets

    d = own.Own({"serial": "", "port": port, "estop": "none", "relay": False, "hz": 50, "expanders": 0, "kind": "arduino", "name": ""}, [], [])
    try:
        d._meet(port)
        if set(d.info["id"]) <= {"0", "f"}:
            d.name_it(secrets.token_bytes(8))
    finally:
        d.close()


# ---------------------------------------------------------------- the live connection
class Page:
    """One open page of the Animator."""

    def __init__(self, core: AnimatorCore, ws: WebSocket):
        self.core, self.ws = core, ws
        self.lock = asyncio.Lock()
        self.can_play = False
        self._answer: asyncio.Future | None = None

    async def send(self, d: dict) -> None:
        async with self.lock:
            await self.ws.send_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")))

    # a page on this PC makes the sound of the shows
    async def play(self, sid: str, begin: float, volume: float) -> float | None:
        """Returns the moment, by our clock, at which the beginning of the sound is heard."""
        self._answer = asyncio.get_running_loop().create_future()
        try:
            await self.send({"type": "play", "show": sid, "from": begin, "volume": volume})
            wait = await asyncio.wait_for(self._answer, 4)
            return time.monotonic() + float(wait)
        except (TimeoutError, RuntimeError, WebSocketDisconnect, TypeError, ValueError):
            log.warning("the page did not play the sound")
            return None
        finally:
            self._answer = None

    async def hush(self) -> None:
        with contextlib.suppress(Exception):
            await self.send({"type": "hush"})

    async def views(self) -> None:
        """Positions, twenty times a second while something moves."""
        last, seen = "", -1
        while True:
            c = self.core
            v = c.drive.view()
            text = json.dumps({"type": "view", **v, "people": c.gaze.people, "news": c.news, "playing": {"id": c.playing.show["id"], "at": round(c.playing.position, 2)} if c.playing else None, "recording": round(c.recorder.seconds, 1) if c.recorder else None}, separators=(",", ":"))
            if text != last or c.news != seen:
                last, seen = text, c.news
                async with self.lock:
                    await self.ws.send_text(text)
            await asyncio.sleep(0.045)

    async def hear(self, d: dict) -> None:
        c, kind = self.core, d.get("type")
        if kind == "hand":
            try:
                goals, free = d.get("goals"), {}
                kinds = {b["id"]: b["kind"] for b in c.drive.figure["boards"]}
                for m in c.drive.figure["motors"]:
                    if (e := (d.get("free") or {}).get(m["id"])) and m["board"] in kinds:
                        lo, hi = figures.span(kinds[m["board"]])
                        free[m["id"]] = (max(lo, float(e[0])), min(hi, float(e[1])))
                c.unattended = False  # whoever is at work on the figure must not be surprised by it
                c.drive.hand({str(k): float(v) for k, v in goals.items()} if isinstance(goals, dict) else None, free)
            except BoardError as e:
                await self.send({"type": "no", "why": str(e)})
        elif kind == "motion" and isinstance(d.get("v"), list) and len(d["v"]) == len(signals.SIGNALS):
            c.practise(float(d["t"]), [float(x) for x in d["v"]])
        elif kind == "halt":
            c.unattended = False
            c.drive.halt()
        elif kind == "faces" and self in c.players and isinstance(d.get("list"), list):
            with c.drive.lock:
                c.gaze.faces([x for x in d["list"] if isinstance(x, dict)], time.monotonic())
        elif kind == "playing" and self._answer and not self._answer.done():
            self._answer.set_result(d.get("in"))
        elif kind == "ended" and self in c.players and c.playing and c.playing.show["id"] == d.get("show"):
            await c.end_show()
        elif kind == "player":
            await self.offer(bool(d.get("desktop")))
        elif kind == "ping":
            await self.send({"type": "pong"})

    async def offer(self, desktop: bool) -> None:
        """This page is on the PC of the figure: it may make sound and use the camera. The program's own window goes before a browser."""
        if self.ws.client is None or self.ws.client.host not in ("127.0.0.1", "::1", "testclient"):
            return
        c = self.core
        before = c.players[-1] if c.players else None
        self.can_play = desktop
        c.players = [*(p for p in c.players if p is not self and not p.can_play), *([] if desktop else [self]), *(p for p in c.players if p is not self and p.can_play), *([self] if desktop else [])]
        await self.told(before)

    async def told(self, before: Page | None) -> None:
        now = self.core.players[-1] if self.core.players else None
        if now is not before:
            for p, on in ((before, False), (now, True)):
                if p is not None:
                    with contextlib.suppress(Exception):
                        await p.send({"type": "player", "on": on})
            self.core.changed()


def live(core: AnimatorCore, gate: Gate, lan) -> APIRouter:
    r = APIRouter()

    @r.websocket("/ws/animator")
    async def page(ws: WebSocket):
        host = ws.headers.get("host", "")
        if not good_host(host, lan()) or not same_origin(ws.headers.get("origin"), host):
            await ws.close(4403)
            return
        await ws.accept()
        if not gate.valid_session(ws.cookies.get(COOKIE)):
            await ws.close(4403)  # after accepting, because a page is not told why it was refused
            return
        p = Page(core, ws)
        core.pages.add(p)
        views = asyncio.create_task(p.views())
        try:
            while True:
                d = await ws.receive_json()
                if isinstance(d, dict):
                    with contextlib.suppress(KeyError, TypeError, ValueError):
                        await p.hear(d)
        except (WebSocketDisconnect, RuntimeError, json.JSONDecodeError):
            pass
        finally:
            views.cancel()
            core.pages.discard(p)
            before = core.players[-1] if core.players else None
            if p in core.players:
                core.players.remove(p)
                if before is p:
                    with core.drive.lock:
                        core.gaze.people = []
                await p.told(before)

    return r
