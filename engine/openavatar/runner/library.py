"""The projects on this kiosk: the one that is played, its previous version, and others that were opened before."""

from __future__ import annotations

import json
import logging
import re
import secrets
import shutil
import time
from pathlib import Path

from .. import project
from ..paths import Paths
from ..runtime import carry
from .site import FILE, Site

log = logging.getLogger("openavatar.library")


class RunnerPaths(Paths):
    """Settings, keys and logs of this kiosk are in one folder. Database, documents and voices belong to the project that is played."""

    APP = "runner"

    def _default_models(self) -> Path:
        """If the Studio is on the same PC, nothing has to be downloaded twice."""
        from ..paths import MODELS_MARK, config_dir, default_home

        found = [default_home("studio") / "models"]
        try:
            found.insert(0, Path(json.loads((config_dir("studio") / "storage.json").read_text())["models"]))
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return next((m for m in found if (m / MODELS_MARK).is_file()), super()._default_models())

    def _make(self) -> None:
        self.project = self._playing()
        super()._make()

    def _playing(self) -> Path:
        try:
            name = json.loads((self.projects / FILE).read_text("utf-8")).get("playing") or ""
        except (OSError, ValueError, AttributeError):
            name = ""
        p = self.library / name
        return p if re.fullmatch(r"\w+/[\w.\-]+", name) and (p / "openavatar.db").is_file() else self.projects / "empty"

    library = property(lambda s: s.projects / "library")
    db = property(lambda s: s.project / "openavatar.db")
    assets = property(lambda s: s.project / "assets")
    voices = property(lambda s: s.project / "voices")
    documents = property(lambda s: s.project / "documents")
    backups = property(lambda s: s.project / "backups")

    def packs(self) -> list[Path]:  # type: ignore[override]
        return [p for p in (self.project / "packs", *Paths.packs()) if p.is_dir()]


class Library:
    def __init__(self, paths: RunnerPaths, site: Site):
        self.paths, self.site = paths, site

    def versions(self, pid: str) -> list[Path]:
        """Newest first."""
        base = self.paths.library / pid
        return sorted((d for d in base.glob("*") if (d / "openavatar.db").is_file()), key=lambda d: d.name.rpartition("-")[2], reverse=True) if base.is_dir() else []

    def every(self) -> list[dict]:
        out = []
        for base in sorted(self.paths.library.glob("*")) if self.paths.library.is_dir() else []:
            for i, d in enumerate(self.versions(base.name)):
                try:
                    head = json.loads((d / "project.json").read_text("utf-8"))
                except (OSError, ValueError):
                    continue
                key = f"{base.name}/{d.name}"
                out.append({"key": key, "id": base.name, "name": head["name"], "version": head["version"], "made": head["made"], "opened": int(d.name.rpartition("-")[2] or 0), "newest": i == 0, "playing": key == self.site["playing"],
                            "avatars": [{"name": a["name"], "languages": a["languages"], "look": a["look"]} for a in head["avatars"]], "displays": [{"id": s["id"], "name": s["name"], "layout": s["layout"]} for s in head["displays"]]})
        return sorted(out, key=lambda p: (not p["playing"], -p["opened"]))

    def head(self) -> dict | None:
        """The description of the project that is played."""
        try:
            return json.loads((self.paths.project / "project.json").read_text("utf-8"))
        except (OSError, ValueError):
            return None

    def add(self, file: Path, tell: project.Tell = project._quiet) -> dict:
        """Open a project file. It is played after the next start of the engine; the version before stays, to go back to."""
        self.paths.library.mkdir(exist_ok=True)
        for left in self.paths.library.glob(".incoming-*"):
            shutil.rmtree(left, ignore_errors=True)
        work = self.paths.library / f".incoming-{secrets.token_hex(4)}"
        work.mkdir()
        try:
            d = project.unpack(file, work, tell)
            carry.adopt_voices(work / "models", self.paths)
            self._remember_speech(work / "speech")
            to = self.paths.library / d["id"] / f"v{int(d['version'])}-{time.time_ns() // 1_000_000}"
            to.parent.mkdir(exist_ok=True)
            work.rename(to)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        self.site.change(playing=f"{d['id']}/{to.name}")
        log.info("opened project “%s”, version %s", d["name"], d["version"])
        return d

    def _remember_speech(self, folder: Path) -> None:
        for f in folder.glob("*/*.oas"):
            to = self.paths.cache / "speech" / f.parent.name / f.name
            to.parent.mkdir(parents=True, exist_ok=True)
            f.replace(to)
        shutil.rmtree(folder, ignore_errors=True)

    def play(self, key: str) -> None:
        if not any(p["key"] == key for p in self.every()):
            raise KeyError(key)
        self.site.change(playing=key)

    def remove(self, pid: str) -> None:
        if self.site["playing"].startswith(f"{pid}/"):
            raise ValueError("This project is being played. Open another one first.")
        if re.fullmatch(r"\w+", pid):
            shutil.rmtree(self.paths.library / pid, ignore_errors=True)

    def settle(self) -> None:
        """Before the engine starts: bring visitors' questions along, and tidy up old versions."""
        now, before = self.site["playing"], self.site["played"]
        if now and now != before:
            a, b = self.paths.library / before / "openavatar.db", self.paths.library / now / "openavatar.db"
            if before and before.partition("/")[0] == now.partition("/")[0] and a.is_file() and b.is_file():
                try:
                    project.carry_history(a, b)
                except Exception:
                    log.exception("the questions of visitors could not be carried over")
            self.site.change(played=now)
        for base in self.paths.library.glob("*") if self.paths.library.is_dir() else []:
            keep = {now, before}
            for i, d in enumerate(self.versions(base.name)):
                if i > 1 and f"{base.name}/{d.name}" not in keep:
                    shutil.rmtree(d, ignore_errors=True)
