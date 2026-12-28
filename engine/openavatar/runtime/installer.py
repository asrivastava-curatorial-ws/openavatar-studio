"""Downloads and installs models: resumes after a lost connection, checks every file, and never half-installs."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import shutil
import tarfile
import time
import zipfile
from collections.abc import Callable
from pathlib import Path, PurePosixPath

import httpx

from ..paths import Paths, atomic_write, free_gb
from .catalog import BY_ID, Item, Part

log = logging.getLogger("openavatar.install")
MARK = "installed.json"


class InstallError(RuntimeError):
    """The message is shown to the curator."""


class Installer:
    def __init__(self, paths: Paths, ollama_url: Callable[[], str | None], ensure_ollama: Callable[[], object], changed: Callable[[str], object]):
        self.paths = paths
        self._ollama_url, self._ensure_ollama, self._changed = ollama_url, ensure_ollama, changed
        self.jobs: dict[str, dict] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._turn = asyncio.Semaphore(1)  # one big download at a time is fastest and kindest to a museum's line
        self._unpacking = asyncio.Semaphore(1)
        self.ollama_names: set[str] = set()

    # what is there -------------------------------------------------------------------------------
    def folder(self, item: Item) -> Path:
        return (self.paths.runtimes if item.kind == "program" else self.paths.speech_models) / item.id

    def installed(self, iid: str) -> bool:
        item = BY_ID[iid]
        if item.ollama:
            return item.ollama in self.ollama_names or f"{item.ollama}:latest" in self.ollama_names
        return (self.folder(item) / MARK).is_file()

    def model_dir(self, iid: str) -> Path | None:
        d = self.folder(BY_ID[iid])
        if not (d / MARK).is_file():
            return None
        inner = [x for x in d.iterdir() if x.is_dir()]
        return inner[0] if len(inner) == 1 and BY_ID[iid].kind != "program" and not any(d.glob("*.gguf")) else d

    async def refresh_ollama(self) -> None:
        url = self._ollama_url()
        if not url:
            self.ollama_names = set()
            return
        try:
            async with httpx.AsyncClient(timeout=4) as c:
                self.ollama_names = {m["name"] for m in (await c.get(f"{url}/api/tags")).json().get("models", [])}
        except (httpx.HTTPError, ValueError):
            self.ollama_names = set()

    def summary(self) -> str:
        """One line for the Home page while something is being downloaded."""
        going = [i for i, j in self.jobs.items() if j["state"] in ("waiting", "working")]
        now = next((i for i in going if self.jobs[i]["state"] == "working"), None)
        if not now:
            return ""
        j, rest = self.jobs[now], len(going) - 1
        return f"{'Unpacking' if 'npack' in j['text'] else 'Downloading'} {BY_ID[now].title}, {round(j['fraction'] * 100)} %" + (f" ({rest} more to come)" if rest else "")

    def status(self, iid: str) -> dict:
        return {"installed": self.installed(iid), "job": self.jobs.get(iid)}

    # installing ----------------------------------------------------------------------------------
    def start(self, iid: str) -> None:
        if iid not in BY_ID:
            raise InstallError("Unknown item.")
        if not (BY_ID[iid].parts or BY_ID[iid].ollama):
            raise InstallError("This voice comes inside the project file. Save the project again in the Studio, with its voices.")
        if iid in self._tasks and not self._tasks[iid].done():
            return
        self.jobs[iid] = {"state": "waiting", "fraction": 0.0, "text": "Waiting", "error": ""}
        self._tasks[iid] = asyncio.create_task(self._run(iid), name=f"install-{iid}")

    def cancel(self, iid: str) -> None:
        t = self._tasks.get(iid)
        if t and not t.done():
            t.cancel()

    async def close(self) -> None:
        for t in self._tasks.values():
            t.cancel()
        await asyncio.gather(*self._tasks.values(), return_exceptions=True)

    async def _run(self, iid: str) -> None:
        item, job = BY_ID[iid], self.jobs[iid]
        try:
            if item.ollama:  # these need the program first; the wait must not hold up its own download
                program = self._tasks.get("program-ollama")
                if program and not program.done():
                    await asyncio.wait([program])
            async with self._turn:
                job.update(state="working", text="Starting")
                files = await self._pull(item, job) if item.ollama else await self._fetch(item, job)
            if files:  # the next download runs while this one is unpacked
                job.update(fraction=0.93, text="Waiting to be unpacked")
                async with self._unpacking:
                    job.update(text="Unpacking")
                    await self._put(item, files)
            job.update(state="done", fraction=1.0, text="Installed")
            log.info("installed %s", iid)
            r = self._changed(iid)
            if asyncio.iscoroutine(r):
                await r
        except asyncio.CancelledError:
            job.update(state="cancelled", text="Paused. Start again to continue where it stopped.")
        except InstallError as e:
            job.update(state="failed", error=str(e), text="")
        except Exception as e:
            log.exception("installing %s failed", iid)
            job.update(state="failed", error=f"{type(e).__name__}: {e}"[:300], text="")

    async def _fetch(self, item: Item, job: dict) -> list[tuple[Part, Path]]:
        final = self.folder(item)
        work = final.with_name(f".{item.id}.partial")
        work.mkdir(parents=True, exist_ok=True)
        need = item.bytes * 2.3 / 1024**3 + 0.5
        if free_gb(final) < need:
            raise InstallError(f"About {need:.1f} GB are needed in {self.paths.models}, but only {free_gb(final):.1f} GB are free. You can choose another models folder in Settings.")
        total, before = max(1, item.bytes), 0
        files: list[tuple[Part, Path]] = []
        async with httpx.AsyncClient(follow_redirects=True, timeout=httpx.Timeout(60, connect=20), headers={"User-Agent": "OpenAvatar-Studio"}) as c:
            for p in item.parts:
                dst = work / (p.to or PurePosixPath(httpx.URL(p.url).path).name)

                def tell(n: int, speed: float, base: int = before) -> None:
                    done = base + n
                    job.update(fraction=min(0.92, 0.92 * done / total), text=f"{done / 1e6:,.0f} of {total / 1e6:,.0f} MB" + (f", {speed / 1e6:.1f} MB/s" if speed else ""))

                size = await download(c, p, dst, tell)
                before += size
                files.append((p, dst))
        return files

    async def _put(self, item: Item, files: list[tuple[Part, Path]]) -> None:
        """Unpack beside the final place, then swap it in, so that a half-finished model is never used."""
        final = self.folder(item)
        ready = final.with_name(f".{item.id}.ready")
        await asyncio.to_thread(_assemble, files, ready)
        atomic_write(ready / MARK, json.dumps({"id": item.id, "license": item.license, "source": item.source, "at": time.time()}))
        old = final.with_name(f".{item.id}.old")
        shutil.rmtree(old, ignore_errors=True)
        if final.exists():
            final.rename(old)
        ready.rename(final)
        shutil.rmtree(old, ignore_errors=True)
        shutil.rmtree(final.with_name(f".{item.id}.partial"), ignore_errors=True)

    async def _pull(self, item: Item, job: dict) -> None:
        r = self._ensure_ollama()
        if asyncio.iscoroutine(r):
            await r
        url = self._ollama_url()
        if not url:
            raise InstallError("Install Ollama first (it is in this list), then try again.")
        seen: dict[str, tuple[int, int]] = {}
        started, last = time.monotonic(), 0
        async with httpx.AsyncClient(timeout=httpx.Timeout(None, connect=10)) as c, c.stream("POST", f"{url}/api/pull", json={"model": item.ollama, "stream": True}) as s:
            if s.status_code >= 400:
                raise InstallError(f"Ollama refused the download: {(await s.aread()).decode(errors='replace')[:200]}")
            async for line in s.aiter_lines():
                if not line.strip():
                    continue
                d = json.loads(line)
                if d.get("error"):
                    raise InstallError(f"Ollama: {d['error']}")
                if d.get("total") and d.get("digest"):
                    seen[d["digest"]] = (d.get("completed", 0), d["total"])
                    done, total = sum(a for a, _ in seen.values()), max(item.size, sum(b for _, b in seen.values()))
                    speed = (done - last) / max(0.5, time.monotonic() - started)
                    job.update(fraction=min(0.98, done / total), text=f"{done / 1e6:,.0f} of {total / 1e6:,.0f} MB, {speed / 1e6:.1f} MB/s")
                elif d.get("status"):
                    job["text"] = str(d["status"])[:80].capitalize()
        await self.refresh_ollama()

    # removing and adding by hand -----------------------------------------------------------------
    async def remove(self, iid: str) -> None:
        item = BY_ID[iid]
        if item.ollama:
            if url := self._ollama_url():
                async with httpx.AsyncClient(timeout=30) as c:
                    await c.request("DELETE", f"{url}/api/delete", json={"model": item.ollama})
                await self.refresh_ollama()
        else:
            await asyncio.to_thread(shutil.rmtree, self.folder(item), True)
        self.jobs.pop(iid, None)
        r = self._changed(iid)
        if asyncio.iscoroutine(r):
            await r

    async def add_from_file(self, iid: str, archive: Path) -> None:
        """Install from a file copied by hand, for PCs without internet."""
        item = BY_ID[iid]
        if item.ollama or not item.parts:
            raise InstallError("This item can only be downloaded.")
        if len(item.parts) == 1 and item.parts[0].sha256 and await asyncio.to_thread(_sha256, archive) != item.parts[0].sha256:
            raise InstallError("This is not the expected file, or it was damaged while copying.")
        final = self.folder(item)
        ready = final.with_name(f".{item.id}.ready")
        await asyncio.to_thread(_assemble, [(item.parts[0], archive)], ready)
        atomic_write(ready / MARK, json.dumps({"id": iid, "license": item.license, "source": item.source, "at": time.time()}))
        shutil.rmtree(final, ignore_errors=True)
        ready.rename(final)
        r = self._changed(iid)
        if asyncio.iscoroutine(r):
            await r


async def download(c: httpx.AsyncClient, p: Part, dst: Path, tell: Callable[[int, float], None], tries: int = 6) -> int:
    """Fetch one file, continuing a partial one, and compare its checksum."""
    part = dst.with_name(dst.name + ".part")
    if dst.exists() and (not p.sha256 or await asyncio.to_thread(_sha256, dst) == p.sha256):
        return dst.stat().st_size
    want = p.sha256
    wait = 1.0
    for attempt in range(tries):
        have = part.stat().st_size if part.exists() else 0
        try:
            async with c.stream("GET", p.url, headers={"Range": f"bytes={have}-"} if have else {}) as r:
                if r.status_code == 416:  # already complete
                    break
                if r.status_code in (401, 403, 404, 410):
                    raise InstallError(f"The file is no longer available at {httpx.URL(p.url).host} (error {r.status_code}).")
                r.raise_for_status()
                for h in (r, *r.history):
                    tag = (h.headers.get("x-linked-etag") or "").strip('W/"')
                    if not want and re.fullmatch(r"[0-9a-f]{64}", tag):
                        want = tag
                if have and r.status_code != 206:
                    have = 0
                t0, n0, last = time.monotonic(), have, 0.0
                with part.open("ab" if have else "wb") as f:
                    async for b in r.aiter_bytes(1 << 18):
                        f.write(b)
                        have += len(b)
                        now = time.monotonic()
                        if now - last > 0.3:
                            last = now
                            tell(have, (have - n0) / max(0.3, now - t0))
            break
        except httpx.HTTPError as e:
            if attempt == tries - 1:
                raise InstallError(f"The download from {httpx.URL(p.url).host} keeps breaking off ({type(e).__name__}). Check the internet connection and start again; it will continue where it stopped.") from e
            log.warning("download interrupted (%s), trying again in %.0f s", type(e).__name__, wait)
            await asyncio.sleep(wait)
            wait = min(30.0, wait * 2)
    if want and await asyncio.to_thread(_sha256, part) != want:
        part.unlink(missing_ok=True)
        raise InstallError("The downloaded file does not match its checksum, so it was thrown away. Please start again.")
    part.replace(dst)
    return dst.stat().st_size


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def _assemble(files: list[tuple[Part, Path]], ready: Path) -> None:
    shutil.rmtree(ready, ignore_errors=True)
    ready.mkdir(parents=True)
    for p, f in files:
        if p.to:
            shutil.copy2(f, ready / p.to) if not f.name.startswith(p.to) else f.replace(ready / p.to)
        else:
            unpack(f, ready)


def unpack(archive: Path, into: Path) -> None:
    """Unpack a tar (bz2, gz, xz or zst) or zip archive, refusing paths that would leave the folder."""

    def guard(m: tarfile.TarInfo, path: str) -> tarfile.TarInfo | None:
        return tarfile.data_filter(m, path)

    try:
        if archive.name.endswith(".zst"):
            import zstandard

            with archive.open("rb") as f, zstandard.ZstdDecompressor().stream_reader(f) as r, tarfile.open(fileobj=r, mode="r|") as t:
                t.extractall(into, filter=guard)  # noqa: S202  (guard refuses paths outside the folder)
        elif archive.name.endswith(".zip"):
            with zipfile.ZipFile(archive) as z:
                if bad := next((n for n in z.namelist() if n.startswith(("/", "\\")) or ":" in n or ".." in re.split(r"[/\\]", n)), None):
                    raise InstallError(f"The archive holds a file that would leave its folder: {bad[:80]}")
                z.extractall(into)  # noqa: S202  (looked at above)
        else:
            with tarfile.open(archive) as t:
                t.extractall(into, filter=guard)  # noqa: S202  (guard refuses paths outside the folder)
    except (tarfile.TarError, zipfile.BadZipFile, EOFError, OSError) as e:
        raise InstallError(f"The archive could not be unpacked: {e}") from e
