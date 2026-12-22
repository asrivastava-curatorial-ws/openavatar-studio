"""What the set-up page, the kiosk program and a paired Studio may ask of the Runner."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import secrets
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

from .. import __version__, project
from ..api import shared
from ..api.live import show_changes
from ..api.security import COOKIE, Gate, addresses, certificate
from ..api.shared import body, need
from ..db import new_id
from ..jobs import Job
from ..llm.providers import ModelError
from ..runtime import carry, catalog, hardware
from ..runtime.installer import InstallError
from .core import RunnerCore
from .pairing import Door, digest
from .site import monitor

log = logging.getLogger("openavatar.runner")


async def receive(request: Request, to: Path) -> Path:
    """Keep what is being sent in a file, piece by piece."""
    with to.open("wb") as f:
        async for part in request.stream():
            await asyncio.to_thread(f.write, part)
    return to


class Desk:
    """The work behind the routes."""

    def __init__(self, core: RunnerCore, control, gate: Gate):
        self.core, self.control, self.gate = core, control, gate
        cert, _ = certificate(core.paths.tls)
        self.door = Door(cert)
        self.monitors: list[dict] = []  # told by the kiosk program
        self.autostart = None  # the kiosk program sees to that itself; in browser mode we do

    def free(self) -> dict | None:
        """A monitor on which nothing is shown yet."""
        screens, used = self.core.site["screens"], set()
        if not screens:
            return {"monitor": None, "area": None}  # the main one
        for s in screens:
            if s["area"] == "all":
                return None
            m = s["monitor"]
            fits = [x for x in self.monitors if x["id"] not in used and (x["primary"] if m is None else x["id"] == m["id"] or all(x[k] == m[k] for k in ("label", "width", "height")))]
            used.update(x["id"] for x in fits[:1])
        left = [x for x in self.monitors if x["id"] not in used]
        return {"monitor": monitor(left[0]), "area": None} if left else None

    def incoming(self, suffix: str) -> Path:
        self.core.paths.cache.mkdir(parents=True, exist_ok=True)
        return self.core.paths.cache / f"incoming-{secrets.token_hex(4)}{suffix}"

    async def open_project(self, file: Path, tell: project.Tell, when_quiet: bool = False) -> dict:
        d = await asyncio.to_thread(self.core.library.add, file, tell)
        core = self.core
        if when_quiet:  # do not cut off a visitor
            end = time.monotonic() + 90
            while time.monotonic() < end and any(s.state in ("hearing", "thinking", "speaking") for s in core.sessions.values()):  # noqa: ASYNC110
                await asyncio.sleep(0.5)
        self.control.restart(f"playing “{d['name']}”, version {d['version']}")
        return {"id": d["id"], "name": d["name"], "version": d["version"]}

    async def add_models(self, source, tell: carry.Tell) -> list[str]:
        core = self.core
        placed = await asyncio.to_thread(carry.unpack, source, core.paths, core.installer.folder, tell)
        for iid in placed:
            if not catalog.BY_ID[iid].ollama:
                await core._installed(iid)
        if any(catalog.BY_ID[i].ollama for i in placed):
            await core.reconfigure()
        return placed

    def about(self) -> dict[str, Any]:
        core, site = self.core, self.core.site
        w = core.wanted() if core.head else {"items": [], "missing": []}
        return {"id": site["id"], "name": site.name, "own_name": site["name"], "version": __version__,
                "project": {k: core.head[k] for k in ("id", "name", "version", "made", "print")} if core.head else None,
                "missing": [{"id": i, "title": catalog.BY_ID[i].title, "bytes": catalog.BY_ID[i].bytes, "kind": catalog.BY_ID[i].kind, "carried": catalog.BY_ID[i] in catalog.CARRIED} for i in w["missing"]],
                "wanted": w["items"], "kiosk": site["kiosk"], "autostart": site["autostart"], "screens": site["screens"], "sound": site["sound"], "hours": site["hours"], "asleep": core.asleep,
                "links": [{"id": k, "name": v["name"], "from": v["from"]} for k, v in site["links"].items()],
                "pairs": [{"id": p["id"], "name": p["name"], "since": p["since"], "seen": p["seen"]} for p in site["pairs"]],
                "pairing": {"code": self.door.code, "left": self.door.left} if self.door.is_open else None, "addresses": addresses(), "ports": self.control.ports, "lan": core.settings["network"]["lan"],
                "monitors": self.monitors, "window": bool(self.monitors), "has_pin": self.gate.has_pin}


def routes(core: RunnerCore, gate: Gate, control) -> APIRouter:
    r = APIRouter(prefix="/api", dependencies=[Depends(gate.admin)])
    shared.add(r, core, gate, control)
    desk: Desk = control.desk
    site = core.site

    # ------------------------------------------------------------ this kiosk
    @r.get("/runner")
    async def about():
        return desk.about()

    @r.put("/runner")
    async def change(request: Request):
        d = await body(request)
        new = {k: d[k] for k in ("name", "kiosk", "autostart", "screens", "sound", "hours") if k in d}
        before = json.dumps(site["sound"], sort_keys=True)
        site.change(**new)
        if "sound" in new and json.dumps(site["sound"], sort_keys=True) != before:
            for s in list(core.sessions.values()):
                await s.client.send({"type": "sound", "sound": core.sound(s.stage.get("id"))})
        if "hours" in new:
            await core.look_at_the_clock()
        if "autostart" in new and desk.autostart:
            desk.autostart(site["autostart"])
        control.tell_shell("apply")
        return desk.about()

    @r.post("/runner/wake")
    async def wake():
        """Somebody works on the kiosk outside the opening hours."""
        core.wake_for(3600)
        await core.look_at_the_clock()
        return {"asleep": core.asleep}

    @r.put("/runner/monitors")
    async def monitors(request: Request):
        """The kiosk program tells which monitors are connected, now and whenever that changes."""
        desk.monitors = [{**m, "primary": bool(x.get("primary")), "number": i + 1} for i, x in enumerate((await body(request)).get("monitors") or []) if (m := monitor(x))][:16]
        return {"ok": True}

    @r.post("/runner/do/{what}")
    async def tell(what: str, request: Request):
        """Buttons that move windows: open the displays, number the monitors, close the program."""
        if what not in ("start", "identify", "quit"):
            raise HTTPException(404, "Unknown.")
        if what == "start":
            for sid in list(core.testing):
                await show_test(sid, False)
        control.tell_shell(what)
        out = JSONResponse({"window": bool(desk.monitors)})
        if what == "start" and gate.has_pin and (await body(request)).get("bye"):  # whoever leaves the kiosk to visitors has to enter the PIN again
            out.delete_cookie(COOKIE)
        return out

    @r.get("/runner/shell")
    async def shell():
        """For the kiosk program: which windows to open, and how."""
        windows = []
        for x in site["screens"]:
            if x["display"].startswith("link:"):
                link = site["links"].get(x["display"][5:])
                if link:
                    windows.append({**x, "url": link["url"], "key": link["key"]})
            elif s := core.stage(x["display"]):
                windows.append({**x, "url": f"/stage/{s['id']}#t={s['token']}", "key": "", "transparent": s["layout"] == "transparent"})
        return {"ready": bool(windows), "project": bool(core.head) or bool(site["links"]), "kiosk": site["kiosk"], "autostart": site["autostart"], "has_pin": gate.has_pin, "windows": windows, "name": site.name}

    @r.get("/runner/settings-file")
    async def settings_file():
        name = re.sub(r"[^\w\- ]", "", site.name) or "runner"
        return JSONResponse(site.copied(), headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(f'{name} settings.json')}"})

    @r.post("/runner/settings-file")
    async def take_settings(request: Request):
        try:
            site.take(await body(request))
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        control.restart("taking over the settings of another Runner")
        return {"ok": True}

    # ------------------------------------------------------------ projects
    @r.get("/runner/projects")
    async def projects():
        return core.library.every()

    @r.post("/runner/projects")
    async def open_project(request: Request):
        """A project file: its content, or the path of a file on this PC (sent as JSON by the kiosk program)."""
        if desk_busy := core.jobs.running("open"):
            raise HTTPException(409, f"Another project is being opened ({round(desk_busy.fraction * 100)} %).")
        mine = None
        if request.headers.get("content-type", "").startswith("application/json"):
            f = Path(str((await body(request)).get("path", ""))).expanduser()
            if not f.is_absolute() or not f.is_file():
                raise HTTPException(400, "This file does not exist any more.")
        else:
            f = mine = await receive(request, desk.incoming(project.SUFFIX))

        async def work(j: Job) -> dict:
            try:
                return await desk.open_project(f, j.tell)
            finally:
                if mine:
                    mine.unlink(missing_ok=True)

        return core.jobs.start("open", work)

    @r.post("/runner/play")
    async def play(request: Request):
        """Go back to the version before, or switch to another project."""
        try:
            core.library.play(str((await body(request)).get("key", "")))
        except KeyError as e:
            raise HTTPException(404, "This project is no longer here.") from e
        control.restart("playing another project")
        return {"ok": True}

    @r.delete("/runner/projects/{pid}")
    async def forget(pid: str):
        try:
            await asyncio.to_thread(core.library.remove, pid)
        except ValueError as e:
            raise HTTPException(409, str(e)) from e
        return {"ok": True}

    @r.get("/jobs/{jid}")
    async def job(jid: str):
        return need(core.jobs.get(jid), "This work").public()

    @r.delete("/jobs/{jid}")
    async def stop_job(jid: str):
        need(core.jobs.get(jid), "This work").stop = True
        return {"ok": True}

    @r.post("/runner/models")
    async def open_models(request: Request):
        """A models file from the Studio, for a kiosk without internet."""
        if core.jobs.running("models"):
            raise HTTPException(409, "Models are being installed already.")
        if request.headers.get("content-type", "").startswith("application/json"):
            f = Path(str((await body(request)).get("path", ""))).expanduser()
            if not f.is_absolute() or not f.is_file():
                raise HTTPException(400, "This file does not exist any more.")

            async def work(j: Job) -> dict:
                with f.open("rb") as x:
                    return {"items": await desk.add_models(x, j.tell)}

            return core.jobs.start("models", work)
        try:
            return {"state": "done", "result": {"items": await through_pipe(request, desk)}}
        except InstallError as e:
            raise HTTPException(400, str(e)) from e

    @r.get("/runner/questions")
    async def questions():
        """For the Studio, when there is no network: its Questions page takes this file."""
        name = re.sub(r"[^\w\- ]", "", site.name) or "runner"
        head = json.dumps({"openavatar_questions": 1, "id": site["id"], "name": site.name}, ensure_ascii=False) + "\n"
        return StreamingResponse(iter([head, *asked(core, 0)]), media_type="application/x-ndjson", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(f'Questions from {name}.jsonl')}"})

    # ------------------------------------------------------------ displays
    @r.get("/stages")
    async def stages():
        return [{**s, "changed": core.changed_here(s["id"]), "testing": s["id"] in core.testing, "open": any(x.stage.get("id") == s["id"] for x in core.sessions.values())} for s in core.stages()]

    @r.put("/stages/{sid}")
    async def adjust(sid: str, request: Request):
        before = need(core.stage(sid), "This display")
        core.save_stage(sid, await body(request))
        after = core.stage(sid) or before
        await show_changes(core, before, after)
        return {**after, "changed": core.changed_here(sid)}

    @r.post("/stages/{sid}/reset")
    async def as_in_project(sid: str):
        before = need(core.stage(sid), "This display")
        core.reset_stage(sid)
        after = core.stage(sid) or before
        await show_changes(core, before, after)
        return {**after, "changed": []}

    @r.post("/stages/{sid}/test")
    async def test_picture(sid: str, request: Request):
        """Lines and letters instead of the avatar, to set up a hologram or a projector."""
        on = bool((await body(request)).get("on"))
        await show_test(sid, on)
        return {"on": on, "displays": sum(s.stage.get("id") == sid for s in core.sessions.values())}

    async def show_test(sid: str, on: bool) -> None:
        (core.testing.add if on else core.testing.discard)(sid)
        for s in [s for s in core.sessions.values() if s.stage.get("id") == sid]:
            await s.client.send({"type": "test", "on": on})

    @r.post("/stages/{sid}/greet")
    async def greet(sid: str):
        """To hear the speaker and see the lips move."""
        here = [s for s in core.sessions.values() if s.stage.get("id") == sid]
        if not here:
            raise HTTPException(409, "This display is not open. Press Start first.")
        for s in here:
            await s.reset()
            await s.greet()
        return {"ok": True}

    @r.post("/stages/{sid}/token")
    async def new_token(sid: str):
        need(core.stage(sid), "This display")
        core.new_stage_token(sid)
        for s in [s for s in core.sessions.values() if s.stage.get("id") == sid]:
            await s.client.send({"type": "error", "code": "token", "message": "This display link has been replaced."})
            await s.client.close(4401)
        control.tell_shell("apply")
        return core.stage(sid)

    # ------------------------------------------------------------ front desk
    @r.get("/avatars")
    async def avatars():
        return [{k: a[k] for k in ("id", "name", "languages", "look", "desk", "desk_changed", "quick")} | {"portrays": a["portrays"]["name"]} for a in core.avatars()]

    @r.put("/avatars/{aid}/desk")
    async def save_desk(aid: str, request: Request):
        """Facts for today. `null` goes back to what the project says."""
        need(core.avatar(aid), "This avatar")
        core.save_desk(aid, (await body(request)).get("facts"))
        for s in [s for s in core.sessions.values() if s.avatar["id"] == aid]:
            await s.client.send({"type": "reload"})
        a = core.avatar(aid) or {}
        return {"desk": a.get("desk"), "desk_changed": a.get("desk_changed")}

    @r.post("/answering/try")
    async def try_answer():
        try:
            return {"answer": await core.try_answer()}
        except ModelError as e:
            raise HTTPException(400, str(e)) from e

    # ------------------------------------------------------------ the Studio on the network
    @r.post("/runner/pairing")
    async def pairing():
        """Show a code for ten minutes. The door to the network is opened as well."""
        if not core.settings["network"]["lan"]:
            core.save_settings({"network": {"lan": True}})
            await control.network(True)
        desk.door.open()
        return desk.about()

    @r.delete("/runner/pairing")
    async def stop_pairing():
        desk.door.shut()
        return desk.about()

    @r.delete("/runner/pairs/{pid}")
    async def unpair(pid: str):
        site.change(pairs=[p for p in site["pairs"] if p["id"] != pid])
        return desk.about()

    @r.delete("/runner/links/{lid}")
    async def forget_link(lid: str):
        site.change(links={k: v for k, v in site["links"].items() if k != lid}, screens=[s for s in site["screens"] if s["display"] != f"link:{lid}"])
        control.tell_shell("apply")
        return desk.about()

    return r


async def through_pipe(request: Request, desk: Desk) -> list[str]:
    """Unpack while it is still arriving, so that twelve gigabytes do not have to be kept twice."""
    pipe = carry.Pipe()
    job = asyncio.create_task(desk.add_models(pipe, carry._quiet))
    try:
        async for part in request.stream():
            if part:
                await asyncio.to_thread(pipe.write, part)
            if job.done():
                break
        await asyncio.to_thread(pipe.end)
        return await job
    except BrokenPipeError:
        return await job
    except BaseException:
        pipe.broken = True
        with contextlib.suppress(Exception):
            await job
        raise
    finally:
        pipe.broken = True


# ---------------------------------------------------------------- from other PCs
def remote(core: RunnerCore, control) -> APIRouter:
    """For a paired Studio. Its key opens these routes and nothing else."""
    r = APIRouter(prefix="/api")
    desk: Desk = control.desk
    site = core.site

    @r.get("/pair/hello")
    async def hello():
        return {"app": "OpenAvatar Runner", "version": __version__, "id": site["id"], "name": site.name, "nonce": desk.door.nonce if desk.door.is_open else "", "open": desk.door.is_open}

    @r.post("/pair")
    async def pair(request: Request):
        d = await body(request)
        if request.url.scheme != "https":
            raise HTTPException(400, "Pairing needs the encrypted address.")
        answer = await asyncio.to_thread(desk.door.enter, str(d.get("nonce", "")), str(d.get("proof", "")))
        if answer is None:
            raise HTTPException(403, "The code is not right, or it has expired. Ask the Runner for a new one.")
        token, who = secrets.token_urlsafe(32), str(d.get("id", ""))[:40] or new_id()
        site.change(pairs=[*(p for p in site["pairs"] if p["id"] != who), {"id": who, "name": str(d.get("name") or "Studio")[:80], "key": digest(token), "since": time.time(), "seen": time.time()}])
        log.info("paired with the Studio “%s”", d.get("name"))
        return {"token": token, "proof": answer, "id": site["id"], "name": site.name}

    def friend(request: Request) -> dict:
        token = digest(request.headers.get("authorization", "").removeprefix("Bearer ").strip())
        p = next((p for p in site["pairs"] if secrets.compare_digest(p["key"], token)), None)
        if not p:
            raise HTTPException(401, "This Runner does not know this Studio any more. Pair them again.")
        if time.time() - p["seen"] > 600:
            site.change(pairs=[{**x, "seen": time.time()} if x["id"] == p["id"] else x for x in site["pairs"]])
        return p

    @r.get("/remote/status")
    async def status(_: dict = Depends(friend)):
        hw = hardware.profile()
        rd = core.readiness()
        return {**{k: v for k, v in desk.about().items() if k in ("id", "name", "version", "project", "missing", "wanted", "asleep")}, "have": [i for i in catalog.BY_ID if core.installer.installed(i)],
                "answering": rd["answering"], "busy": rd["busy"], "problems": [p["message"] for p in core.problems.values()], "free_gb": project.free_gb(core.paths.models),
                "gpu": hw["gpus"][0]["name"] if hw["gpus"] else "", "gpu_gb": hw["gpu_gb"], "ram_gb": hw["ram_gb"], "links": [{"id": k, "name": v["name"]} for k, v in site["links"].items()],
                "displays": [{"name": s.stage.get("name"), "state": s.state} for s in core.sessions.values()], "questions": core.db.one("SELECT count(*) n FROM turns")["n"]}  # type: ignore[index]

    @r.post("/remote/project")
    async def take_project(request: Request, _: dict = Depends(friend)):
        if core.jobs.running("open"):
            raise HTTPException(409, "Another project is being opened on this Runner.")
        f = desk.incoming(project.SUFFIX)
        try:
            await receive(request, f)
            return await desk.open_project(f, project._quiet, when_quiet=True)
        except project.BadProject as e:
            raise HTTPException(400, str(e)) from e
        finally:
            f.unlink(missing_ok=True)

    @r.post("/remote/models")
    async def take_models(request: Request, _: dict = Depends(friend)):
        try:
            return {"items": await through_pipe(request, desk)}
        except InstallError as e:
            raise HTTPException(400, str(e)) from e

    @r.get("/remote/questions")
    async def questions(since: float = 0, _: dict = Depends(friend)):
        return StreamingResponse(asked(core, since), media_type="application/x-ndjson")

    @r.put("/remote/links/{lid}")
    async def link(lid: str, request: Request, who: dict = Depends(friend)):
        """Show a display that runs on the Studio's PC."""
        d = await body(request)
        links = {**site["links"], lid: {"name": d.get("name"), "url": d.get("url"), "key": d.get("key"), "from": who["name"]}}
        site.change(links=links)
        if lid not in site["links"]:
            raise HTTPException(400, "This is not the link of a display.")
        name = f"link:{lid}"
        if not any(s["display"] == name for s in site["screens"]) and (place := desk.free()):
            site.change(screens=[*site["screens"], {"display": name, **place}])
        control.tell_shell("apply")
        return {"placed": any(s["display"] == name for s in site["screens"])}

    @r.delete("/remote/links/{lid}")
    async def unlink(lid: str, _: dict = Depends(friend)):
        site.change(links={k: v for k, v in site["links"].items() if k != lid}, screens=[s for s in site["screens"] if s["display"] != f"link:{lid}"])
        control.tell_shell("apply")
        return {"ok": True}

    @r.delete("/remote/pair")
    async def leave(p: dict = Depends(friend)):
        site.change(pairs=[x for x in site["pairs"] if x["id"] != p["id"]])
        return {"ok": True}

    return r


def asked(core, since: float):
    """What visitors asked after this moment, one line for each question."""
    names = {s["id"]: s["name"] for s in core.stages()}
    for t in core.db.all("SELECT t.*, c.avatar_id, c.stage_id, c.started, c.ended FROM turns t JOIN conversations c ON c.id=t.conversation_id WHERE t.at > ? ORDER BY t.at", (since,)):
        yield json.dumps({**{k: t[k] for k in ("conversation_id", "at", "lang", "heard", "question", "answer", "sources", "metrics", "outcome", "avatar_id", "stage_id", "started", "ended")}, "number": t["id"], "display": names.get(t["stage_id"], "")}, ensure_ascii=False) + "\n"
