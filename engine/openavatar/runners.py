"""The Studio's side of the network: pairing with Runners, sending them projects and models, and fetching what visitors asked."""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import logging
import re
import socket
import ssl
import tempfile
import time
from collections.abc import AsyncIterator, Iterable
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx

from . import project
from .api.security import addresses
from .runner.pairing import identity, proof, stretch, tidy, trusting
from .runtime import carry, catalog

if TYPE_CHECKING:
    from .core import Core
    from .jobs import Job

log = logging.getLogger("openavatar.runners")
PORT = 8776


class RunnerError(ValueError):
    """The message is shown to the curator."""


# ---------------------------------------------------------------- the list
def every(core: Core) -> list[dict]:
    return [_row(r) for r in core.db.all("SELECT * FROM runners ORDER BY created")]


def get(core: Core, rid: str) -> dict | None:
    r = core.db.one("SELECT * FROM runners WHERE id=?", (rid,))
    return _row(r) if r else None


def _row(r: dict) -> dict:
    return {"address": "", "key": "", "certificate": "", "fetched": 0.0, "last": None, "sent": None, **json.loads(r["data"]), "id": r["id"], "name": r["name"], "created": r["created"]}


def _keep(core: Core, r: dict) -> None:
    data = {k: r[k] for k in ("address", "key", "certificate", "fetched", "last", "sent")}
    core.db.run("INSERT INTO runners VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name, data=excluded.data", (r["id"], r["name"], json.dumps(data, ensure_ascii=False), time.time()))


def public(r: dict) -> dict:
    return {k: r[k] for k in ("id", "name", "address", "fetched", "last", "sent")}


# ---------------------------------------------------------------- the connection
def split_address(text: str) -> tuple[str, int]:
    t = re.sub(r"^\w+://", "", text.strip()).split("/")[0]
    m = re.fullmatch(r"(\[[0-9a-fA-F:]+\]|[\w.\-]+)(?::(\d{2,5}))?", t)
    if not m:
        raise RunnerError("Type the address that the Runner shows, for example 192.168.1.61.")
    return m[1].strip("[]"), int(m[2] or PORT)


def _certificate(host: str, port: int) -> str:
    """The certificate the other side shows. Whether it is the right one is checked by the caller."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with socket.create_connection((host, port), timeout=6) as raw, ctx.wrap_socket(raw, server_hostname=host) as s:
        return ssl.DER_cert_to_PEM_cert(s.getpeercert(True) or b"")


def _far(host: str, port: int) -> str:
    return f"https://{f'[{host}]' if ':' in host else host}:{port}"


async def _meet(address: str) -> tuple[str, str]:
    host, port = split_address(address)
    try:
        return _far(host, port), await asyncio.to_thread(_certificate, host, port)
    except (OSError, ssl.SSLError) as e:
        raise RunnerError(f"No Runner answers at {host}, port {port}. Is it switched on, in the same network, and is this port open in its firewall?") from e


def _client(base: str, cert: str, token: str = "", timeout: float | None = 15) -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=base, verify=trusting(cert), trust_env=False, timeout=httpx.Timeout(timeout, connect=6), headers={"Authorization": f"Bearer {token}"} if token else {})


async def _open(core: Core, r: dict, timeout: float | None = 15) -> httpx.AsyncClient:
    """A connection to exactly this Runner. A renewed certificate is fine as long as its key is the same."""
    base, cert = await _meet(r["address"])
    if cert != r["certificate"]:
        if identity(cert.encode()) != r["key"]:
            raise RunnerError(f"The PC at {r['address']} is not the Runner “{r['name']}”. If its address has changed, pair it again.")
        r["certificate"] = cert
        _keep(core, r)
    return _client(base, cert, core.secret(f"runner_{r['id']}"), timeout)


async def _said(answer: httpx.Response) -> str:
    await answer.aread()
    try:
        return str(answer.json().get("detail") or "")
    except (ValueError, AttributeError):
        return ""


async def _check(answer: httpx.Response) -> httpx.Response:
    if answer.status_code >= 400:
        raise RunnerError(await _said(answer) or f"The Runner answered with error {answer.status_code}.")
    return answer


# ---------------------------------------------------------------- pairing
def _own_id(core: Core) -> str:
    from .db import new_id

    if not (me := core.db.get("studio_id")):
        core.db.set("studio_id", me := new_id())
    return me


async def pair(core: Core, address: str, code: str) -> dict:
    if len(tidy(code)) != 8:
        raise RunnerError("The code has eight letters and digits. The Runner shows it in its set-up, under Project.")
    base, cert = await _meet(address)
    try:
        async with _client(base, cert) as c:
            hello = (await _check(await c.get("/api/pair/hello"))).json()
            if hello.get("app") != "OpenAvatar Runner":
                raise RunnerError("There is something at this address, but it is not an OpenAvatar Runner.")
            if not hello.get("open"):
                raise RunnerError("The Runner does not expect a code now. Press “Show a code” there first.")
            key, nonce = await asyncio.to_thread(stretch, code, hello["nonce"]), hello["nonce"]
            d = (await _check(await c.post("/api/pair", json={"nonce": nonce, "proof": proof(key, "studio", identity(cert.encode()), nonce), "id": _own_id(core), "name": socket.gethostname().split(".")[0]}))).json()
    except httpx.HTTPError as e:
        raise RunnerError(f"The connection to the Runner broke off ({type(e).__name__}).") from e
    except (ValueError, KeyError) as e:
        if isinstance(e, RunnerError):
            raise
        raise RunnerError("There is something at this address, but it is not an OpenAvatar Runner.") from e
    if not hmac.compare_digest(str(d.get("proof")), proof(key, "runner", identity(cert.encode()), nonce)):
        raise RunnerError("The answer did not come from the Runner that shows this code. Nothing was paired.")
    host, port = split_address(address)
    r = {"id": d["id"], "name": d["name"], "address": host if port == PORT else f"{host}:{port}", "key": identity(cert.encode()), "certificate": cert, "fetched": (get(core, d["id"]) or {}).get("fetched", 0.0), "last": None, "sent": None}
    core.set_secret(f"runner_{r['id']}", d["token"])
    _keep(core, r)
    return r


async def forget(core: Core, r: dict) -> None:
    with contextlib.suppress(RunnerError, httpx.HTTPError):
        async with await _open(core, r, 5) as c:
            await c.delete("/api/remote/pair")
    core.db.run("DELETE FROM runners WHERE id=?", (r["id"],))
    core.set_secret(f"runner_{r['id']}", "")


async def status(core: Core, r: dict) -> dict:
    """What the Runner is doing now."""
    try:
        async with await _open(core, r, 8) as c:
            s = (await _check(await c.get("/api/remote/status"))).json()
    except httpx.HTTPError as e:
        raise RunnerError(f"The Runner does not answer ({type(e).__name__}).") from e
    r["name"], r["last"] = str(s.get("name") or r["name"])[:80], {"at": time.time(), "project": s.get("project"), "version": s.get("version")}
    _keep(core, r)
    return s


# ---------------------------------------------------------------- sending
async def _file(f: Path, tell) -> AsyncIterator[bytes]:
    size, done = max(1, f.stat().st_size), 0
    with f.open("rb") as x:
        while b := await asyncio.to_thread(x.read, 1 << 20):
            yield b
            done += len(b)
            tell(done / size, f"Sending, {done / 1e6:,.0f} of {size / 1e6:,.0f} MB")


def to_send(core: Core, s: dict, wanted: Iterable[str] = ()) -> list[str]:
    """Models the Runner lacks and this PC has."""
    lack = [i for i in dict.fromkeys([*(m["id"] for m in s.get("missing", [])), *wanted]) if i not in s.get("have", [])]
    return list(carry.files_of(core, lack))


async def send(core: Core, r: dict, p: dict, models: bool, job: Job) -> dict:
    """Project first, so that the Runner knows what it needs; then the models it lacks."""
    s = await status(core, r)
    await project.speak_answers(core, p, job.part(0.0, 0.1))
    f = Path(tempfile.mkstemp(suffix=project.SUFFIX, dir=core.paths.cache)[1])
    try:
        head = await asyncio.to_thread(project.write, core, p, f, job.part(0.1, 0.25), tuple(i for i in s["have"] if i.startswith("voice-")))
        ids = to_send(core, s, [*head["needs"]["items"], *_answering(core, head, s)]) if models else []
        if ids:  # before the project, because the Runner starts afresh with that
            await _send_models(core, r, ids, job.part(0.25, 0.8))
        async with await _open(core, r, None) as c:
            done = (await _check(await c.post("/api/remote/project", content=_file(f, job.part(0.8 if ids else 0.25, 0.97)), headers={"Content-Type": "application/octet-stream"}))).json()
    finally:
        f.unlink(missing_ok=True)
    project.noted(core, head)
    r = get(core, r["id"]) or r
    r["sent"] = {"project": head["id"], "name": head["name"], "version": head["version"], "at": time.time()}
    _keep(core, r)
    job.tell(0.98, "The Runner is starting with the new project")
    return {**done, "models": ids}


def _answering(core: Core, head: dict, s: dict) -> list[str]:
    """The local answering model travels along if the other PC can run it."""
    need, item = head["needs"], catalog.BY_ID.get(head["needs"]["answer"])
    if head["settings"]["answering"]["use"] == "cloud" or not item or s.get("gpu_gb", 0) < item.gpu_gb or s.get("answering", {}).get("ready"):
        return []
    return ["program-ollama", item.id, *(["meaning-bge-m3"] if need["documents"] else [])]


async def _send_models(core: Core, r: dict, ids: list[str], tell) -> None:
    files = carry.files_of(core, ids)
    pipe = carry.Pipe()

    async def stream() -> AsyncIterator[bytes]:
        while (b := await asyncio.to_thread(pipe.take)) is not None:
            yield b

    def work() -> None:
        try:
            carry.pack(files, pipe, tell)  # type: ignore[arg-type]
        finally:
            pipe.end()

    packing = asyncio.create_task(asyncio.to_thread(work))
    try:
        async with await _open(core, r, None) as c:
            await _check(await c.post("/api/remote/models", content=stream(), headers={"Content-Type": "application/octet-stream"}))
        await packing
    finally:
        pipe.broken = True
        with contextlib.suppress(Exception, asyncio.CancelledError):
            await packing


async def show_from_here(core: Core, r: dict, stage: dict, cert_file: Path, port: int, on: bool = True) -> bool:
    """The Runner shows a display that runs on this PC. For kiosks without a strong graphics card. False if all its monitors are taken."""
    async with await _open(core, r) as c:
        if not on:
            await _check(await c.delete(f"/api/remote/links/{stage['id']}"))
            return False
        mine = await asyncio.to_thread(_address_towards, split_address(r["address"])[0])
        a = await c.put(f"/api/remote/links/{stage['id']}", json={"name": stage["name"], "url": f"https://{mine}:{port}/stage/{stage['id']}#t={stage['token']}", "key": identity(cert_file.read_bytes())})
        await _check(a)
        log.info("%s shows “%s” from this PC", r["name"], stage["name"])
        return bool(a.json()["placed"])


def _address_towards(host: str) -> str:
    """Our own address as the other PC sees it."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        with contextlib.suppress(OSError):
            s.connect((host, 9))  # sends nothing, only asks for the way
            return s.getsockname()[0]
    return next(iter(addresses()), "127.0.0.1")


# ---------------------------------------------------------------- visitors' questions
async def fetch_questions(core: Core, r: dict) -> int:
    new = 0
    async with await _open(core, r, 60) as c, c.stream("GET", "/api/remote/questions", params={"since": max(0.0, r["fetched"] - 1)}) as a:
        await _check(a)
        last = r["fetched"]
        async for line in a.aiter_lines():
            if line.strip():
                n, at = take_question(core, r["id"], r["name"], json.loads(line))
                new, last = new + n, max(last, at)
    r["fetched"] = last
    _keep(core, r)
    return new


def take_question(core: Core, rid: str, name: str, t: dict) -> tuple[int, float]:
    """Adds a question that was asked on a kiosk to our own list, once."""
    text = lambda k, n: str(t.get(k) or "").replace("\x00", "")[:n]  # noqa: E731
    at, cid = float(t["at"]), re.sub(r"\W", "", text("conversation_id", 40))
    metrics = {**(json.loads(t["metrics"]) if isinstance(t.get("metrics"), str) else {}), "runner": name, "display": text("display", 80)}
    core.db.run("INSERT OR IGNORE INTO conversations VALUES(?,?,?,?,?)", (cid, text("avatar_id", 40), text("stage_id", 40), float(t.get("started") or at), t.get("ended")))
    n = core.db.run("INSERT OR IGNORE INTO turns(conversation_id,at,lang,heard,question,answer,sources,metrics,outcome,origin) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (cid, at, text("lang", 5), text("heard", 2000), text("question", 2000), text("answer", 6000), _list(t.get("sources")), json.dumps(metrics, ensure_ascii=False), text("outcome", 20), f"{rid}:{at:.3f}:{int(t.get('number') or 0)}"))
    return max(0, n), at


def _list(v: Any) -> str:
    try:
        d = json.loads(v) if isinstance(v, str) else v
        return json.dumps([{"title": str(x.get("title", ""))[:200], "page": int(x.get("page") or 0), "document": str(x.get("document", ""))[:40], "heading": str(x.get("heading", ""))[:200]} for x in d][:10], ensure_ascii=False)
    except (ValueError, TypeError, AttributeError):
        return "[]"


def take_file(core: Core, raw: bytes) -> tuple[str, int]:
    """The same from a file, for kiosks without a network."""
    try:
        lines = raw.decode("utf-8").splitlines()
        head = json.loads(lines[0])
        if head.get("openavatar_questions") != 1:
            raise ValueError
        rid, name = re.sub(r"\W", "", str(head["id"]))[:40], str(head["name"])[:80]
        return name, sum(take_question(core, rid, name, json.loads(x))[0] for x in lines[1:] if x.strip())
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
        raise RunnerError("This is not a file with questions from a Runner.") from e

