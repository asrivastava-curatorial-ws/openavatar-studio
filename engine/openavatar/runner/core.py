"""The engine as the Runner uses it: the project says how things should be, and what was set on this PC comes on top."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import secrets
import time
from typing import Any

from .. import languages
from ..core import DEFAULTS, STAGE, Core, check_stage, merged_loose
from ..dialogue import desk
from ..llm.providers import ModelError
from ..runtime import catalog, hardware
from ..tts.hub import NoVoice
from .library import Library, RunnerPaths
from .site import FILE, Site

log = logging.getLogger("openavatar.runner")


def _print(x: Any) -> str:
    return hashlib.sha256(json.dumps(x, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]


class RunnerCore(Core):
    app = "runner"

    def __init__(self, paths: RunnerPaths):
        self.site = Site(paths.projects / FILE)
        self.library = Library(paths, self.site)
        self.library.settle()
        super().__init__(paths)
        self.head = self.library.head()
        self._defaults = self.settings  # as the project has them
        self.settings = merged_loose(self._defaults, self.site["settings"])
        self._awake_until = 0.0

    async def start(self) -> None:
        await super().start()
        self._seat()
        self.spawn(self._hours(), "hours")

    def _seat(self) -> None:
        """A project that is new here takes over the monitors of the one before; without any, its first display goes to the main monitor."""
        have, screens = [s["id"] for s in self.stages()], self.site["screens"]
        if not have or any(x["display"] in have for x in screens):
            return
        links = [x for x in screens if x["display"].startswith("link:")]
        old = [x for x in screens if x not in links]
        if links and not old:
            return
        self.site.change(screens=links + ([{**x, "display": sid} for x, sid in zip(old, have, strict=False)] or [{"display": have[0], "monitor": None, "area": None}]))

    def _first_time(self) -> None:
        """No samples here: without a project, the set-up page asks for one."""

    # ---------------------------------------------------------------- settings
    def save_settings(self, change: dict) -> None:
        mine = merged_loose(self.site["settings"], {k: v for k, v in change.items() if k in DEFAULTS})
        self.site.change(settings=mine)
        self.settings = merged_loose(self._defaults, mine)

    # ---------------------------------------------------------------- displays
    def stage(self, sid: str) -> dict | None:
        s = super().stage(sid)
        return self._here(s) if s else None

    def stages(self) -> list[dict]:
        return [self._here(s) for s in super().stages()]

    def _here(self, s: dict) -> dict:
        """A display of the project, as it was adjusted on this PC."""
        mine = self.site["displays"].get(s["id"], {})
        out = {**s, **check_stage({k: mine.get(k, s[k]) for k in STAGE})}
        if not self.avatar(out["avatar"]):
            out["avatar"] = s["avatar"]
        out["token"] = self._token(s["id"])
        return out

    def _token(self, sid: str, fresh: bool = False) -> str:
        t = self.site["tokens"]
        if fresh or sid not in t:
            self.site.change(tokens={**t, sid: secrets.token_urlsafe(18)})
        return self.site["tokens"][sid]

    def new_stage_token(self, sid: str) -> None:
        self._token(sid, fresh=True)

    def save_stage(self, sid: str | None, data: dict) -> str:
        """Keeps only what differs from the project, so that everything else follows its next version."""
        base = super().stage(sid) if sid else None
        now = self.stage(sid) if sid else None
        if not base or not now or sid is None:
            raise KeyError(sid)
        want = check_stage({k: data.get(k, now[k]) for k in STAGE})
        mine = {k: v for k, v in want.items() if v != base[k]}
        self.site.change(displays={**{k: v for k, v in self.site["displays"].items() if k != sid}, **({sid: mine} if mine else {})})
        return sid

    def reset_stage(self, sid: str) -> None:
        self.site.change(displays={k: v for k, v in self.site["displays"].items() if k != sid})

    def changed_here(self, sid: str) -> list[str]:
        return sorted(self.site["displays"].get(sid, {}))

    def sound(self, sid: str) -> dict | None:
        return self.site["sound"].get(sid)

    # ---------------------------------------------------------------- the front desk
    def avatars(self) -> list[dict]:
        return [self._with_desk(a) for a in super().avatars()]

    def avatar(self, aid: str) -> dict | None:
        a = super().avatar(aid)
        return self._with_desk(a) if a else None

    def _with_desk(self, a: dict) -> dict:
        """Facts changed on site count until the Studio sends new ones."""
        mine = self.site["desk"].get(a["id"])
        a["desk_changed"] = bool(mine) and mine["basis"] == _print(a["desk"])
        if a["desk_changed"]:
            a["desk"] = mine["facts"]
        return a

    def save_desk(self, aid: str, facts: dict | None) -> None:
        a = super().avatar(aid)
        if not a:
            raise KeyError(aid)
        rest = {k: v for k, v in self.site["desk"].items() if k != aid}
        new = desk.check(facts) if facts is not None else None
        self.site.change(desk=rest if new is None or new == a["desk"] else {**rest, aid: {"facts": new, "basis": _print(a["desk"])}})

    # ---------------------------------------------------------------- opening hours
    def awake_now(self, at: float | None = None) -> bool:
        h = self.site["hours"]
        now = time.time() if at is None else at
        if not h["on"] or now < self._awake_until:
            return True
        t = time.localtime(now)
        today = h["days"].get(desk.DAYS[t.tm_wday])
        if today is None:  # nothing was filled in for this day
            return True
        minute = f"{t.tm_hour:02d}:{t.tm_min:02d}"
        return bool(today) and today[0] <= minute < today[1]

    def wake_for(self, seconds: float) -> None:
        self._awake_until = time.time() + seconds

    async def look_at_the_clock(self) -> None:
        asleep = not self.awake_now()
        if asleep != self.asleep:
            self.asleep = asleep
            log.info("the displays go %s", "dark until the next opening" if asleep else "on")
        for s in list(self.sessions.values()):
            with contextlib.suppress(Exception):
                await s.sleep(asleep)

    async def _hours(self) -> None:
        while True:
            await self.look_at_the_clock()
            await asyncio.sleep(10)

    # ---------------------------------------------------------------- models
    def wanted(self) -> dict[str, Any]:
        """What this project needs on this PC, and whether it is here."""
        need = (self.head or {}).get("needs") or {"items": [], "answer": "", "documents": False}
        items = [i for i in need["items"] if i in catalog.BY_ID]
        if self.settings["answering"]["use"] in ("local", "local_first", "cloud_first"):
            hw = hardware.profile()
            fits = [i for i in catalog.recommend(hw["gpu_gb"], hw["ram_gb"]) if catalog.BY_ID[i].kind == "answer"]
            best = need["answer"] if need["answer"] in catalog.BY_ID and hw["gpu_gb"] >= catalog.BY_ID[need["answer"]].gpu_gb else next(iter(fits), "")
            here = next((i.id for i in catalog.ITEMS if i.kind == "answer" and self.installer.installed(i.id)), "")
            if self.settings["ollama"]["mode"] == "own" and not self.ollama_binary():
                items.append("program-ollama")
            if not (self.settings["ollama"]["mode"] == "existing" and self.local_model()):
                items.append(here or best)
                if need["documents"]:
                    items.append("meaning-bge-m3")
        items = [i for i in dict.fromkeys(items) if i]
        return {"items": items, "missing": [i for i in items if not self.installer.installed(i)]}

    def shelf(self) -> tuple[list[str], list[str]]:
        need = self.wanted()["items"]
        more = [i.id for i in catalog.ITEMS if i.kind in ("answer", "program", "meaning") or self.installer.installed(i.id)]
        return list(dict.fromkeys([*need, *more])), need

    async def warm(self) -> None:
        await super().warm()
        if not getattr(self, "_ahead", False):  # once is enough: the sentences stay on disk
            self._ahead = True
            self.spawn(self._answers_ahead(), "answers-ahead")

    async def _answers_ahead(self) -> None:
        """While nobody is here, say the prepared answers into the memory, so that they start at once."""
        for a in self.avatars():
            for lang in a["languages"]:
                for text in self.prepared_lines(a, lang):
                    try:
                        if self.tts.kept(text, lang, **self.voice_of(a, lang)):
                            continue
                        while self.busy or any(s.state not in ("idle", "listening", "asleep") for s in self.sessions.values()):  # noqa: ASYNC110
                            await asyncio.sleep(2)
                        await self.speak_ahead(a, lang, text)
                    except (NoVoice, KeyError):
                        break
                    except Exception as e:
                        log.warning("a prepared answer could not be spoken ahead in %s: %s", languages.get(lang).name, e)
                        break

    async def try_answer(self) -> str:
        """For the set-up page: does the answering model answer?"""
        t0 = time.monotonic()
        text = ""
        async for t in self.llm.stream([{"role": "user", "content": "Say hello in one short sentence."}], max_tokens=30, temperature=0.2):
            text += t
        if not text.strip():
            raise ModelError("The answering model returned nothing.")
        return f"{text.strip()[:200]} ({time.monotonic() - t0:.1f} s)"

