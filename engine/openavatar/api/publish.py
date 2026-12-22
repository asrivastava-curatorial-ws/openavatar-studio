"""Publishing: projects for the Runner as files, or sent to Runners on the network."""

from __future__ import annotations

import asyncio
import re
import tempfile
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from starlette.background import BackgroundTask

from .. import project, runners
from ..core import Core
from ..jobs import Job
from ..runtime import carry, catalog
from .security import Gate, certificate
from .shared import body, need


def file_name(name: str, suffix: str) -> str:
    return (re.sub(r"\s+", " ", re.sub(r"[^\w\- .]", "", name)).strip(" .")[:80] or "project") + suffix


def routes(core: Core, gate: Gate, control) -> APIRouter:
    r = APIRouter(prefix="/api", dependencies=[Depends(gate.admin)])

    def the(pid: str) -> dict:
        return need(project.get(core, pid), "This project")

    def runner(rid: str) -> dict:
        return need(runners.get(core, rid), "This Runner")

    # ------------------------------------------------------------ projects
    @r.get("/projects")
    async def projects():
        return [project.overview(core, p) for p in project.every(core)]

    @r.post("/projects")
    async def new_project(request: Request):
        return project.overview(core, project.save(core, None, await body(request)))

    @r.put("/projects/{pid}")
    async def change(pid: str, request: Request):
        the(pid)
        d = await body(request)
        return project.overview(core, project.save(core, pid, {k: v for k, v in d.items() if k in ("name", "displays", "voices", "documents")}))

    @r.delete("/projects/{pid}")
    async def forget(pid: str):
        project.remove(core, pid)
        return {"ok": True}

    def target(d: dict, name: str, suffix: str) -> Path:
        """Where the curator wants the file: a folder or a full path on this PC."""
        t = Path(str(d.get("path") or "")).expanduser()
        if not t.is_absolute():
            raise HTTPException(400, "Choose where to save the file.")
        if t.is_dir():
            t = t / file_name(name, suffix)
        if t.suffix != suffix:
            t = t.with_name(t.name + suffix)
        if not t.parent.is_dir():
            raise HTTPException(400, f"The folder {t.parent} does not exist.")
        return t

    @r.post("/projects/{pid}/save")
    async def save_file(pid: str, request: Request):
        """Into a folder on this PC, such as a USB stick."""
        p = the(pid)
        out = target(await body(request), p["name"], project.SUFFIX)

        async def work(j: Job) -> dict:
            await project.speak_answers(core, p, j.part(0, 0.4))
            head = await asyncio.to_thread(project.write, core, p, out, j.part(0.4, 1))
            project.noted(core, head)
            return {"path": str(out), "bytes": out.stat().st_size, "version": head["version"]}

        return core.jobs.start("save", work)

    @r.get("/projects/{pid}/file")
    async def project_file(pid: str):
        """The same as a download, for browsers."""
        p = the(pid)
        tmp = Path(tempfile.mkstemp(suffix=project.SUFFIX, dir=core.paths.cache)[1])
        try:
            await project.speak_answers(core, p)
            project.noted(core, await asyncio.to_thread(project.write, core, p, tmp))
        except project.BadProject as e:
            tmp.unlink(missing_ok=True)
            raise HTTPException(400, str(e)) from e
        return FileResponse(tmp, filename=file_name(p["name"], project.SUFFIX), media_type="application/vnd.openavatar.project+zip", background=BackgroundTask(tmp.unlink, missing_ok=True))

    # ------------------------------------------------------------ models for kiosks without internet
    def choice(p: dict, answer: str) -> list[str]:
        n = project.needs(core, project.content(core, p)["avatars"])
        ids = [i for i in n["items"] if catalog.BY_ID[i] not in catalog.CARRIED]
        if answer:
            ids += ["program-ollama", answer, *(["meaning-bge-m3"] if n["documents"] else [])]
        return ids

    @r.get("/projects/{pid}/models")
    async def models(pid: str):
        """What a models file for this project would hold."""
        p = the(pid)
        n = project.needs(core, project.content(core, p)["avatars"])
        speech, answers = choice(p, ""), [i.id for i in catalog.ITEMS if i.kind == "answer"]
        have = await asyncio.to_thread(carry.files_of, core, [*speech, *answers, "program-ollama", "meaning-bge-m3"])
        item = lambda i: {"id": i, "title": catalog.BY_ID[i].title, "bytes": carry.size_of({i: have[i]}) if i in have else catalog.BY_ID[i].bytes, "here": i in have}  # noqa: E731
        return {"speech": [item(i) for i in speech], "answers": [item(i) for i in answers if i in have], "extra": [item(i) for i in ("program-ollama", *(["meaning-bge-m3"] if n["documents"] else []))], "used": n["answer"]}

    def checked(p: dict, answer: str) -> carry.Files:
        ids = choice(p, answer if answer in catalog.BY_ID else "")
        files = carry.files_of(core, ids)
        if lack := [catalog.BY_ID[i].title for i in ids if i not in files]:
            raise HTTPException(409, f"Not on this PC: {', '.join(lack)}. Download it under Engines first.")
        if not files:
            raise HTTPException(409, "This project needs no models.")
        return files

    @r.post("/projects/{pid}/models")
    async def save_models(pid: str, request: Request):
        p, d = the(pid), await body(request)
        out = target(d, f"Models for {p['name']}", carry.SUFFIX)
        files = await asyncio.to_thread(checked, p, str(d.get("answer") or ""))

        async def work(j: Job) -> dict:
            part = out.with_name(f".{out.name}.part")

            def write() -> None:
                try:
                    with part.open("wb") as f:
                        carry.pack(files, f, j.tell)
                    part.replace(out)
                finally:
                    part.unlink(missing_ok=True)

            await asyncio.to_thread(write)
            return {"path": str(out), "bytes": out.stat().st_size}

        return core.jobs.start("save-models", work)

    @r.get("/projects/{pid}/models-file")
    async def models_file(pid: str, answer: str = ""):
        p = the(pid)
        files = await asyncio.to_thread(checked, p, answer)
        pipe = carry.Pipe()

        def work() -> None:
            try:
                carry.pack(files, pipe)  # type: ignore[arg-type]
            except BrokenPipeError:
                return
            finally:
                pipe.end()

        def pieces() -> Iterator[bytes]:
            try:
                while (b := pipe.take()) is not None:
                    yield b
            finally:
                pipe.broken = True

        core.spawn(asyncio.to_thread(work), "models-file")
        return StreamingResponse(pieces(), media_type="application/zstd", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(file_name('Models for ' + p['name'], carry.SUFFIX))}"})

    # ------------------------------------------------------------ Runners on the network
    async def talk(work):
        import httpx

        try:
            return await work
        except httpx.HTTPError as e:
            raise HTTPException(502, f"The Runner does not answer ({type(e).__name__}).") from e
        except runners.RunnerError as e:
            raise HTTPException(400, str(e)) from e

    @r.get("/runners")
    async def all_runners():
        return [runners.public(x) for x in runners.every(core)]

    @r.post("/runners")
    async def pair(request: Request):
        d = await body(request)
        return runners.public(await talk(runners.pair(core, str(d.get("address", "")), str(d.get("code", "")))))

    @r.put("/runners/{rid}")
    async def move_runner(rid: str, request: Request):
        """The Runner has a new address."""
        x, d = runner(rid), await body(request)
        try:
            host, port = runners.split_address(str(d.get("address", "")))
        except runners.RunnerError as e:
            raise HTTPException(400, str(e)) from e
        x["address"] = host if port == runners.PORT else f"{host}:{port}"
        s = await talk(runners.status(core, x))  # is saved only if the Runner really is there
        return {**runners.public(runner(rid)), "status": s}

    @r.delete("/runners/{rid}")
    async def forget_runner(rid: str):
        await runners.forget(core, runner(rid))
        return {"ok": True}

    @r.get("/runners/{rid}/status")
    async def runner_status(rid: str):
        x = runner(rid)
        s = await talk(runners.status(core, x))
        send = await asyncio.to_thread(runners.to_send, core, s)
        return {**s, "from_here": [{"id": i, "title": catalog.BY_ID[i].title, "bytes": catalog.BY_ID[i].bytes} for i in send], "setup": f"https://{x['address'] if ':' in x['address'] else x['address'] + ':' + str(runners.PORT)}/setup"}

    @r.post("/runners/{rid}/send")
    async def send(rid: str, request: Request):
        x, d = runner(rid), await body(request)
        p = the(str(d.get("project", "")))
        if core.jobs.running("send"):
            raise HTTPException(409, "Another project is being sent already.")
        return core.jobs.start("send", lambda j: runners.send(core, x, p, bool(d.get("models")), j))

    @r.post("/runners/{rid}/show")
    async def show(rid: str, request: Request):
        """Let the Runner show a display that runs on this PC."""
        x, d = runner(rid), await body(request)
        s = need(core.stage(str(d.get("display", ""))), "This display")
        on = bool(d.get("on", True))
        if on and not core.settings["network"]["lan"]:
            core.save_settings({"network": {"lan": True}})
            await control.network(True)
        await talk(runners.show_from_here(core, x, s, certificate(core.paths.tls)[0], control.ports["https"], on))
        return {"ok": True}

    @r.post("/runners/{rid}/questions")
    async def fetch(rid: str):
        return {"new": await talk(runners.fetch_questions(core, runner(rid)))}

    @r.post("/questions/file")
    async def questions_file(request: Request):
        raw = await request.body()
        if len(raw) > 200 * 1024 * 1024:
            raise HTTPException(413, "This file is too large.")
        try:
            name, new = await asyncio.to_thread(runners.take_file, core, raw)
        except runners.RunnerError as e:
            raise HTTPException(400, str(e)) from e
        return {"name": name, "new": new}

    # ------------------------------------------------------------ progress
    @r.get("/jobs/{jid}")
    async def job(jid: str):
        return need(core.jobs.get(jid), "This work").public()

    @r.delete("/jobs/{jid}")
    async def stop_job(jid: str):
        need(core.jobs.get(jid), "This work").stop = True
        return {"ok": True}

    return r
