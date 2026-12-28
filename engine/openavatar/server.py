"""Runs the engine: starts the web servers, moves folders safely, restores backups and restarts itself."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import logging.handlers
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

import psutil
import uvicorn

from . import __version__, paths
from .api.app import PAGES, create_app
from .api.security import Gate, addresses, certificate

if TYPE_CHECKING:
    from .core import Core

log = logging.getLogger("openavatar")
RESTART = 75  # exit code that asks the desktop app to start the engine again


def set_up_logging(folder: Path, verbose: bool = False) -> None:
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    root = logging.getLogger()
    root.handlers.clear()
    f = logging.handlers.RotatingFileHandler(folder / "engine.log", maxBytes=3_000_000, backupCount=3, encoding="utf-8")
    s = logging.StreamHandler(sys.stderr)
    for h in (f, s):
        h.setFormatter(fmt)
        root.addHandler(h)
    root.setLevel(logging.INFO)
    logging.getLogger("openavatar").setLevel(logging.DEBUG if verbose else logging.INFO)
    for noisy in ("httpx", "httpcore", "uvicorn.access", "PIL", "multipart"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


class Control:
    """What the Studio may ask of the running program itself."""

    def __init__(self, core: Core, host: str, port: int):
        self.core, self.host, self.port = core, host, port
        self.desk = None  # only in the Runner
        self.moving: dict | None = None
        self.exit = asyncio.Event()
        self.again = False
        self._lan: tuple[uvicorn.Server, asyncio.Task] | None = None
        self.app = None
        self.ports = {"http": port, "https": port + 1}

    @property
    def busy_moving(self) -> bool:
        return self.moving is not None and self.moving["state"] != "failed"

    def tell_shell(self, what: str) -> None:
        """A word to the kiosk program that has started us: it reads what we print."""
        if os.environ.get("OPENAVATAR_SUPERVISED"):
            print(f"SHELL {what}", flush=True)

    def quit(self) -> None:
        """Windows knows no friendly signal to end a program, so the desktop program asks for it."""
        log.info("Closing")
        asyncio.get_running_loop().call_later(0.1, self.exit.set)

    def restart(self, why: str) -> None:
        log.info("%s", why)
        self.again = True
        asyncio.get_running_loop().call_later(0.4, self.exit.set)

    async def network(self, on: bool) -> None:
        """Open or close the encrypted door for tablets, headsets and other PCs."""
        if on and self._lan is None:
            cert, key = certificate(self.core.paths.tls)
            s = uvicorn.Server(uvicorn.Config(self.app, host="0.0.0.0", port=self.ports["https"], ssl_certfile=str(cert), ssl_keyfile=str(key), log_config=None, ws_max_size=1 << 20,
                                              ws="websockets-sansio", server_header=False, timeout_graceful_shutdown=3))
            self._lan = (s, asyncio.create_task(_run(s)))
            log.info("open to the local network: %s", ", ".join(f"https://{a}:{self.ports['https']}" for a in addresses()) or "no address")
        elif not on and self._lan:
            s, t = self._lan
            self._lan = None
            s.should_exit = True
            await asyncio.wait([t], timeout=5)

    def move(self, new: dict[str, Path], keep: bool) -> None:
        self.moving = {"state": "working", "fraction": 0.0, "text": "Stopping the motors" if self.core.app == "animator" else "Closing the displays", "error": ""}
        self.core.spawn(self._move(new, keep), "move")

    async def _move(self, new: dict[str, Path], keep: bool) -> None:
        """Files are copied, compared, and only then removed from the old place. The choice is saved last."""
        core, job = self.core, self.moving
        assert job is not None
        loop = asyncio.get_running_loop()
        try:
            for s in list(core.sessions.values()):
                await s.client.send({"type": "error", "code": "maintenance", "message": "The files are being moved. This display comes back by itself."})
                await s.client.close(4503)
            if not keep:
                await core.before_move()
                for i, (w, to) in enumerate(new.items()):
                    src = getattr(core.paths, w)

                    def tell(f: float, t: str, i: int = i, w: str = w) -> None:
                        loop.call_soon_threadsafe(job.update, {"fraction": (i + f) / len(new), "text": f"{w.capitalize()}: {t}"})

                    if w == "projects":
                        await core.release_projects()
                        logging.getLogger().handlers[:] = [h for h in logging.getLogger().handlers if not isinstance(h, logging.FileHandler) or h.close()]
                    await asyncio.to_thread(paths.move_folder, src, to, tell)
                    core.paths.remember(**{w: to})
                    setattr(core.paths, w, to)
            else:
                core.paths.remember(**new)
            job.update(state="done", fraction=1.0, text="Done. Starting again with the new folders.")
        except paths.StorageError as e:
            log.error("moving the folders failed: %s", e)
            job.update(state="failed", error=str(e), text="")
        except Exception as e:
            log.exception("moving the folders failed")
            job.update(state="failed", error=f"{type(e).__name__}: {e}", text="")
        await asyncio.sleep(1.2)  # let the Studio read the result
        if job["state"] == "failed":
            (core.paths.config / "last-move-error.txt").write_text(job["error"])
        self.restart("starting again after moving the folders")


async def _not_alone(end: asyncio.Event) -> None:
    """The desktop program that has started us is gone, even if it had no time to say goodbye: then we end as well."""
    try:
        parent = psutil.Process(int(os.environ.get("OPENAVATAR_PARENT", "")))
        while parent.is_running() and parent.status() != psutil.STATUS_ZOMBIE:  # noqa: ASYNC110  (no system tells us)
            await asyncio.sleep(2)
        log.warning("the program that started this engine is gone")
        end.set()
    except psutil.NoSuchProcess:
        end.set()
    except (ValueError, psutil.Error):
        pass  # started by hand


async def _run(s: uvicorn.Server) -> None:
    with contextlib.suppress(asyncio.CancelledError):
        await s._serve()


def start_again(args: list[str]) -> None:
    """For an engine that was started by hand."""
    if os.name != "posix":  # there, a program cannot turn into another one: the prompt would come back while we go on behind it
        sys.exit(subprocess.call([sys.executable, "-X", "utf8", "-m", "openavatar", *args]))
    os.execv(sys.executable, [sys.executable, "-m", "openavatar", *args])  # noqa: S606


def port_free(host: str, port: int) -> bool:
    with socket.socket() as s:  # Windows and macOS let two programs take one port, one of them at all addresses and one at a single address; so ask whether somebody answers
        s.settimeout(0.3)
        if s.connect_ex(("127.0.0.1" if host == "0.0.0.0" else host, port)) == 0:
            return False
    with socket.socket() as s:
        if sys.platform != "win32":  # on Windows "reuse" would take the port away from its owner, and without it a port is free at once after a restart
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, port))
            return True
        except OSError:
            return False


def restore_if_asked(p: paths.Paths) -> None:
    """A backup is put in place before anything is opened. What was there is kept in backups/before-restore-…"""
    f = p.backups / "restore-now.zip"
    if not f.is_file():
        return
    keep = p.backups / f"before-restore-{time.strftime('%Y%m%d-%H%M%S')}"
    keep.mkdir()
    old = [p.db, p.db.with_name(p.db.name + "-wal"), p.db.with_name(p.db.name + "-shm"), p.assets, p.voices, p.documents]
    try:
        for x in old:
            if x.exists():
                shutil.move(x, keep / x.name)
        for d in (p.assets, p.voices, p.documents):
            d.mkdir()
        with zipfile.ZipFile(f) as z:
            for n in z.namelist():
                (p.projects / n).write_bytes(z.read(n))
        f.unlink()
        log.warning("restored a backup; the former state is in %s", keep)
    except Exception:
        log.exception("restoring the backup failed; the former state is put back")
        for x in old:
            if (keep / x.name).exists():
                if x.is_dir():
                    shutil.rmtree(x)
                x.unlink(missing_ok=True) if x.is_file() else None
                shutil.move(keep / x.name, x)
        f.rename(f.with_name("restore-failed.zip"))


async def serve(p: paths.Paths, host: str, port: int, open_browser: bool = False, ready: Callable[[Control], object] | None = None) -> int:
    """`ready` is called once the pages can be opened."""
    if p.APP == "runner":
        from .runner.core import RunnerCore

        core: Core = RunnerCore(p)  # type: ignore[arg-type]
    elif p.APP == "animator":
        from .animator.core import AnimatorCore

        core = AnimatorCore(p)  # type: ignore[arg-type,assignment]
    else:
        from .core import Core

        restore_if_asked(p)
        core = Core(p)
    gate = Gate(p)
    control = Control(core, host, port)
    err = p.config / "last-move-error.txt"
    if err.exists():
        core.report_problem("storage", err.read_text())
        err.unlink()
    control.app = app = create_app(core, gate, control)
    await core.start()
    server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, log_config=None, ws_max_size=1 << 20, ws="websockets-sansio", server_header=False, timeout_graceful_shutdown=3))
    task = asyncio.create_task(_run(server))
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, control.exit.set)
    while not server.started and not task.done():  # noqa: ASYNC110  (uvicorn has no event for this)
        await asyncio.sleep(0.02)
    if core.settings["network"]["lan"]:
        await control.network(True)
    title, page = paths.TITLES[p.APP], PAGES[p.APP]
    url = f"http://127.0.0.1:{port}{page}#key={gate.token}"
    log.info("%s %s is ready", title, __version__)
    if not os.environ.get("OPENAVATAR_SUPERVISED"):
        where = f"  Folder:   {p.projects}\n" if p.APP == "animator" else f"  Projects: {p.projects}\n  Models:   {p.models}\n"
        print(f"\n  {title} {__version__}\n  {'Studio: ' if p.APP == 'studio' else 'Page:   ' if p.APP == 'animator' else 'Set-up: '}  {url}\n{where}  Press Ctrl+C to stop.\n", flush=True)
    else:
        print(f"READY {port}", flush=True)
    if open_browser:
        import webbrowser

        webbrowser.open(url)
    if ready:
        ready(control)
    if core.figures:
        core.figures.announce(port)
    watch, with_us = asyncio.create_task(control.exit.wait()), asyncio.create_task(_not_alone(control.exit))
    await asyncio.wait([watch, task], return_when=asyncio.FIRST_COMPLETED)
    failed = task.done() and not control.exit.is_set()
    with_us.cancel()
    server.should_exit = True
    if core.figures:
        core.figures.withdraw()
    await control.network(False)
    await asyncio.wait([task], timeout=6)
    with contextlib.suppress(Exception):
        await asyncio.wait_for(core.stop(), 15)
    return RESTART if control.again else 1 if failed else 0
