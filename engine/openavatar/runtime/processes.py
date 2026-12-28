"""Helper programs (Ollama, the cloning voice server): started when needed, watched, and restarted if they fall over."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path

import httpx
import psutil

log = logging.getLogger("openavatar.programs")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _tied_to_us(cmd: list[str]) -> list[str]:
    """Linux: the kernel ends the helper when the app goes away, even after a crash."""
    setpriv = shutil.which("setpriv") if sys.platform.startswith("linux") else None
    return [setpriv, "--pdeathsig", "TERM", *cmd] if setpriv else cmd


_job: tuple | None = None


def _tie(p: subprocess.Popen) -> None:
    """Windows: the same through a "job" that ends all its programs when the last hold on it is gone, and that is us."""
    if sys.platform != "win32":
        return
    global _job
    import ctypes
    from ctypes import wintypes as w

    class Limits(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [("times", ctypes.c_int64 * 2), ("flags", w.DWORD), ("sizes", ctypes.c_size_t * 2), ("count", w.DWORD), ("affinity", ctypes.c_size_t), ("classes", w.DWORD * 2),
                    ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]

    try:
        if _job is None:
            k = ctypes.WinDLL("kernel32", use_last_error=True)
            k.CreateJobObjectW.restype, k.CreateJobObjectW.argtypes = w.HANDLE, (ctypes.c_void_p, w.LPCWSTR)
            k.SetInformationJobObject.argtypes = (w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD)
            k.AssignProcessToJobObject.argtypes = (w.HANDLE, w.HANDLE)
            job, limits = k.CreateJobObjectW(None, None), Limits()
            limits.flags = 0x2000  # end all of them when the job is closed
            if not job or not k.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                raise ctypes.WinError(ctypes.get_last_error())
            _job = k, job
        k, job = _job
        if not k.AssignProcessToJobObject(job, int(p._handle)):  # type: ignore[attr-defined]
            raise ctypes.WinError(ctypes.get_last_error())
    except OSError as e:
        log.warning("a helper program would outlive a crash of this app: %s", e)


class Program:
    def __init__(self, name: str, command: Callable[[int], tuple[list[str], dict[str, str]]], health: str, logs: Path, patience: float = 60):
        self.name, self._command, self._health, self._patience = name, command, health, patience
        self._log = logs / f"{name}.log"
        self.port = 0
        self._p: subprocess.Popen | None = None
        self._watch: asyncio.Task | None = None
        self._lock = asyncio.Lock()
        self._falls: deque[float] = deque(maxlen=5)
        self.state = "stopped"  # stopped | starting | running | failed
        self.detail = ""
        self.announce: Callable[[int], None] = lambda port: None  # told the port whenever the program has started

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def running(self) -> bool:
        return self.state == "running" and self._p is not None and self._p.poll() is None

    async def start(self) -> None:
        async with self._lock:
            if self.running:
                return
            await self._launch()
            if self._watch is None or self._watch.done():
                self._watch = asyncio.create_task(self._guard(), name=f"watch-{self.name}")

    async def _launch(self) -> None:
        self.state, self.detail, self.port = "starting", "", free_port()
        cmd, env = self._command(self.port)
        if self._log.exists() and self._log.stat().st_size > 5_000_000:
            self._log.replace(self._log.with_suffix(".old.log"))
        out = self._log.open("ab")
        out.write(f"\n--- {time.strftime('%F %T')} starting {cmd[0]}\n".encode())
        out.flush()
        kw: dict = {"start_new_session": True}
        if sys.platform == "win32":  # without a window; and Microsoft's libraries, which not every PC has, lie beside our Python
            kw, env = {"creationflags": 0x08000000}, {"PATH": os.pathsep.join([str(Path(sys.executable).parent), os.environ.get("PATH", "")]), **env}
        try:
            self._p = subprocess.Popen(_tied_to_us(cmd), env={**os.environ, **env}, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **kw)  # noqa: ASYNC220  (returns at once)
            _tie(self._p)
        except OSError as e:
            self.state, self.detail = "failed", f"{self.name} could not be started: {e.strerror}"
            raise RuntimeError(self.detail) from e
        finally:
            out.close()
        deadline = time.monotonic() + self._patience
        async with httpx.AsyncClient(timeout=2) as c:
            while time.monotonic() < deadline:
                if self._p.poll() is not None:
                    break
                with contextlib.suppress(httpx.HTTPError):
                    if (await c.get(self.url + self._health)).status_code < 500:
                        self.state = "running"
                        log.info("%s is running on port %d", self.name, self.port)
                        self.announce(self.port)
                        return
                await asyncio.sleep(0.15)
        self.state, self.detail = "failed", self._last_words()
        self._kill()
        raise RuntimeError(f"{self.name} did not start. {self.detail}")

    def _last_words(self) -> str:
        try:
            lines = self._log.read_bytes()[-4000:].decode(errors="replace").strip().splitlines()
            bad = [x for x in lines if "error" in x.lower() or "fail" in x.lower()]
            return (bad or lines)[-1][:300]
        except (OSError, IndexError):
            return ""

    async def _guard(self) -> None:
        while True:
            await asyncio.sleep(1.0)
            if self.state != "running" or self._p is None or self._p.poll() is None:
                continue
            self._falls.append(time.monotonic())
            log.warning("%s stopped unexpectedly (code %s)", self.name, self._p.returncode)
            if len(self._falls) == 5 and self._falls[-1] - self._falls[0] < 120:
                self.state, self.detail = "failed", f"{self.name} keeps stopping. {self._last_words()}"
                log.error(self.detail)
                return
            await asyncio.sleep(min(20, 2 ** len(self._falls) / 2))
            async with self._lock:
                with contextlib.suppress(RuntimeError):
                    await self._launch()

    def _kill(self) -> None:
        p = self._p
        if p is None or p.poll() is not None:
            return
        try:
            if os.name == "posix":
                os.killpg(p.pid, signal.SIGTERM)
            else:
                below = psutil.Process(p.pid).children(recursive=True)  # Windows ends only the program itself, not what it has started
                p.terminate()
                for c in below:
                    with contextlib.suppress(psutil.Error):
                        c.kill()
            p.wait(6)
        except subprocess.TimeoutExpired:
            if os.name == "posix":
                os.killpg(p.pid, signal.SIGKILL)
            else:
                p.kill()
            p.wait(3)
        except (ProcessLookupError, psutil.NoSuchProcess):
            pass

    async def stop(self) -> None:
        if self._watch:
            self._watch.cancel()
            await asyncio.gather(self._watch, return_exceptions=True)
            self._watch = None
        async with self._lock:
            self.state = "stopped"
            await asyncio.to_thread(self._kill)
            self._p = None
