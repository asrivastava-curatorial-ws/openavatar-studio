"""Long work with a progress bar: saving a project, opening one, sending it to a Runner."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

import httpx

from .db import new_id
from .project import BadProject
from .runtime.installer import InstallError

if TYPE_CHECKING:
    from .core import Core

log = logging.getLogger("openavatar.jobs")


class Stopped(Exception):
    """The curator has pressed Stop."""


class Job:
    def __init__(self, kind: str):
        self.id, self.kind = new_id(), kind
        self.state, self.fraction, self.text, self.error = "working", 0.0, "Starting", ""
        self.result: dict[str, Any] = {}
        self.stop = False

    def tell(self, fraction: float, text: str) -> None:
        """Called again and again by the work itself, also from other threads."""
        if self.stop:
            raise Stopped
        self.fraction, self.text = round(min(1.0, max(0.0, fraction)), 4), text

    def part(self, a: float, b: float) -> Callable[[float, str], None]:
        """A step that fills the bar from a to b."""
        return lambda f, t: self.tell(a + (b - a) * f, t)

    def public(self) -> dict:
        return {"id": self.id, "kind": self.kind, "state": self.state, "fraction": self.fraction, "text": self.text, "error": self.error, "result": self.result}


class Jobs:
    def __init__(self, core: Core):
        self._core = core
        self._all: dict[str, Job] = {}

    def get(self, jid: str) -> Job | None:
        return self._all.get(jid)

    def running(self, kind: str) -> Job | None:
        return next((j for j in self._all.values() if j.kind == kind and j.state == "working"), None)

    def start(self, kind: str, work: Callable[[Job], Awaitable[dict | None]]) -> dict:
        j = Job(kind)
        self._all = {**{k: v for k, v in list(self._all.items())[-20:]}, j.id: j}

        async def run() -> None:
            try:
                j.result = (await work(j)) or {}
                j.state, j.fraction = "done", 1.0
            except Stopped:
                j.state, j.text = "stopped", "Stopped"
            except asyncio.CancelledError:
                j.state = "stopped"
                raise
            except (BadProject, InstallError, ValueError) as e:
                j.state, j.error = "failed", str(e)
            except httpx.HTTPError as e:
                j.state, j.error = "failed", f"The connection broke off ({type(e).__name__}). Check the network and try again."
            except OSError as e:
                log.exception("%s failed", kind)
                j.state, j.error = "failed", f"{e.strerror or type(e).__name__}{f': {e.filename}' if e.filename else ''}"
            except Exception as e:
                log.exception("%s failed", kind)
                j.state, j.error = "failed", f"Something went wrong ({type(e).__name__}). The log has the details."

        self._core.spawn(run(), kind)
        return j.public()
