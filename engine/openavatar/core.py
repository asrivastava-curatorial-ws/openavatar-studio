"""Everything the app is made of, wired together: storage, hearing, voices, knowledge, answering and displays."""

from __future__ import annotations

import asyncio
import contextlib
import copy
import json
import logging
import os
import secrets
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import Any

import httpx
import numpy as np

from . import __version__, languages
from .audio import dsp, restore
from .db import Database, new_id
from .dialogue import desk, guard, manners
from .dialogue.segment import split
from .jobs import Jobs
from .knowledge.embed import LetterGroups, OllamaEmbedder, OpenAIEmbedder
from .knowledge.store import KnowledgeStore
from .llm.providers import Anthropic, ModelError, Ollama, OpenAIStyle, Provider, WithFallback
from .paths import PACKAGE, Paths, atomic_write
from .runtime import catalog, hardware
from .runtime.installer import Installer
from .runtime.processes import Program
from .stt.engines import Nemotron, Omnilingual, RemoteStt, SttHub
from .tts import engines as voices
from .tts.hub import NoVoice, TtsHub

log = logging.getLogger("openavatar")

DEFAULTS: dict[str, Any] = {
    "answering": {"use": "local", "model": "", "context": 8192, "cloud": {"service": "", "base": "", "model": ""}},
    "ollama": {"mode": "own", "url": "http://127.0.0.1:11434"},
    "hearing": {"en": "nemotron", "hi": "nemotron", "kn": "omnilingual", "as": "omnilingual", "remote": {"url": "", "model": "whisper-1", "languages": []}},
    "speaking": {"steps": 5, "zonos_on": "auto", "remote": {"url": "", "model": "", "voices": [], "languages": []}},
    "meaning": {"use": "auto"},
    "privacy": {"keep_text": True, "keep_days": 90},
    "network": {"lan": False},
}
# Addresses of cloud services that speak the common protocol
SERVICES = {
    "openai": {"name": "OpenAI", "base": "https://api.openai.com/v1"},
    "gemini": {"name": "Google Gemini", "base": "https://generativelanguage.googleapis.com/v1beta/openai"},
    "groq": {"name": "Groq", "base": "https://api.groq.com/openai/v1"},
    "sarvam": {"name": "Sarvam AI", "base": "https://api.sarvam.ai/v1"},
    "openrouter": {"name": "OpenRouter", "base": "https://openrouter.ai/api/v1"},
    "anthropic": {"name": "Anthropic Claude", "base": "https://api.anthropic.com/v1"},
    "custom": {"name": "Another server", "base": ""},
}
AVATAR: dict[str, Any] = {
    "name": "Asha", "names": {},  # names: how it is written in other scripts, if the automatic spelling is wrong
    "look": {"kind": "3d", "model": "builtin:asha", "gender": "F", "framing": "upper", "background": "studio", "tint": "#0d1117"},
    "voice": {"speed": 1.0, "pronounce": []},
    "persona": {"role": "a friendly museum guide", "place": "", "audience": "all", "style": "", "instructions": ""},
    "answers": {"mode": "guided", "max_sentences": 3, "temperature": 0.3, "knowledge": [], "show_sources": True},
    "languages": ["en", "hi", "kn"], "default_language": "en", "greetings": {}, "energy": 0.7, "vocabulary": [], "blocked": [],
    "guard": dict(guard.DEFAULT),  # what it does not talk about
    "portrays": {"name": "", "speaks": "as", "until": "", "permission": "", "own": []},  # a real person; own: documents that person wrote
    "desk": dict(desk.DEFAULT),  # opening hours, tickets, shows, places
    "quick": {},  # questions to tap on the display, for each language
}
LINES = ("greeting", "not_heard", "no_answer", "thinking", "trouble", "blocked", "declined", "care", "pause")
WHOLE = ("voice", "greetings", "names", "guard", "portrays", "desk", "quick")  # their entries are replaced one by one, not mixed with the old ones
STAGE: dict[str, Any] = {
    "avatar": "", "layout": "screen", "flip": False, "rotate": 0, "listen": "open", "interrupt": "voice", "pace": 1.0, "captions": "both", "sources": True,
    "language_buttons": True, "type_box": False, "ai_label": True, "filler": True, "reset_after": 45, "scale": 1.0, "offset": [0.0, 0.0], "gap": 0.0, "accent": "#58a6ff", "sleep_after": 0,
    "stereo": "sbs", "depth": 1.0, "swap_eyes": False,  # for 3D screens and projectors
    "corners": [0.0] * 8,  # how far each corner is moved, for projectors that stand at an angle: x and y of top left, top right, bottom right, bottom left
}
FRESH = ("avatar", "listen")  # when one of these changes, a display begins again; it takes over everything else while it runs


def merged(base: dict, over: dict | None) -> dict:
    """`over` on top of `base`, keeping only known keys at the first level of `base`."""
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = {**out[k], **v} if not out[k] or k in WHOLE else merged_loose(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def merged_loose(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        out[k] = merged_loose(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else copy.deepcopy(v)
    return out


class Core:
    app = "studio"
    asleep = False  # outside the opening hours of a kiosk

    def __init__(self, paths: Paths):
        self.paths = paths
        self.started = time.time()
        self.db = Database(paths.db)
        self.settings: dict[str, Any] = merged(DEFAULTS, self.db.get("settings", {}))
        self.hear_pool = ThreadPoolExecutor(2, "hear")
        self.speak_pool = ThreadPoolExecutor(2, "speak")
        self.stt, self.tts = SttHub(), TtsHub(paths.cache)
        self.knowledge = KnowledgeStore(self.db, paths.documents)
        self.llm: Provider = Ollama("http://127.0.0.1:1", "none")
        self.problems: dict[str, dict] = {}
        self.busy: str = ""
        self.sessions: dict[str, Any] = {}  # connection id -> live session
        self.figures: Any = None  # physical figures that follow a display, see api/figures.py
        self.jobs = Jobs(self)
        self.testing: set[str] = set()  # displays that show the test picture instead of the avatar
        self.ollama = Program("ollama", self._ollama_command, "/api/version", paths.logs, patience=40)
        self.zonos = Program("zonos3", self._zonos_command, "/v2/capabilities", paths.logs, patience=180)
        self.installer = Installer(paths, self.ollama_url, self.ensure_ollama, self._installed)
        self._existing_ollama: dict = {"running": False, "models": []}
        self._shared_ollama: str | None = None  # the one that the Studio or the Runner has started on the same PC
        self.ollama.announce = self._announce_ollama
        self._tasks: set[asyncio.Task] = set()
        self._secrets = self._load_secrets()
        self.version = __version__

    # ---------------------------------------------------------------- start and stop
    async def before_move(self) -> None:
        """The folders are about to be moved: nothing may write into them any more."""
        await self.installer.close()
        await self.ollama.stop()
        await self.zonos.stop()

    async def release_projects(self) -> None:
        await self.knowledge.stop()
        self.db.close()

    async def start(self) -> None:
        self.db.backup("start", keep=10)
        self._first_time()
        self._purge()
        await self.look_for_ollama()
        with contextlib.suppress(RuntimeError):
            await self.ensure_ollama()
        await self.installer.refresh_ollama()
        self.configure()
        await self.knowledge.start()
        self.spawn(self.warm(), "warm")
        self.spawn(self._daily(), "daily")
        self.spawn(self._watch_other(), "watch-ollama")

    async def stop(self) -> None:
        for s in list(self.sessions.values()):
            await s.close()
        for t in list(self._tasks):
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        await self.installer.close()
        await self.knowledge.stop()
        await asyncio.gather(self.ollama.stop(), self.zonos.stop(), return_exceptions=True)
        await self.llm.aclose()
        self.hear_pool.shutdown(wait=False, cancel_futures=True)
        self.speak_pool.shutdown(wait=False, cancel_futures=True)
        self.db.close()

    def spawn(self, coro, name: str) -> asyncio.Task:
        t = asyncio.create_task(coro, name=name)
        self._tasks.add(t)

        def done(x: asyncio.Task) -> None:
            self._tasks.discard(x)
            if not x.cancelled() and (e := x.exception()):
                log.error("background task %s failed", name, exc_info=e)

        t.add_done_callback(done)
        return t

    async def _daily(self) -> None:
        while True:
            await asyncio.sleep(24 * 3600)
            await asyncio.to_thread(self.db.backup, "daily", 10)
            self._purge()

    def _purge(self) -> None:
        days = int(self.settings["privacy"].get("keep_days") or 0)
        if days > 0:
            old = time.time() - days * 86400
            self.db.run("DELETE FROM turns WHERE at < ?", (old,))
            self.db.run("DELETE FROM conversations WHERE started < ? AND NOT EXISTS (SELECT 1 FROM turns t WHERE t.conversation_id=conversations.id)", (old,))

    def _first_time(self) -> None:
        """A new projects folder starts with something to try: a guide, a sample document and a display."""
        if self.db.get("created"):
            return
        self.db.set("created", time.time())
        cid = self.knowledge.create_collection("Sample: Nandi Hall of Machines", "An invented museum, to try things out. Delete it whenever you like.")
        for f in (PACKAGE / "data" / "samples").glob("*.pdf"):
            self.knowledge.add_document(cid, f.name, f.read_bytes())
        aid = self.save_avatar(None, {"name": "Asha", "persona": {"role": "a friendly guide", "place": "the Nandi Hall of Machines"}, "answers": {"knowledge": [cid]}})
        self.save_stage(None, {"name": "Main display", "avatar": aid})

    # ---------------------------------------------------------------- settings and keys
    def save_settings(self, change: dict) -> None:
        self.settings = merged_loose(self.settings, {k: v for k, v in change.items() if k in DEFAULTS})
        self.db.set("settings", self.settings)

    def _load_secrets(self) -> dict[str, str]:
        try:
            return json.loads(self.paths.secrets.read_text())
        except (OSError, ValueError):
            return {}

    def secret(self, name: str) -> str:
        return os.environ.get(f"OPENAVATAR_{name.upper()}", "") or self._secrets.get(name, "")

    def set_secret(self, name: str, value: str) -> None:
        if value:
            self._secrets[name] = value.strip()
        else:
            self._secrets.pop(name, None)
        atomic_write(self.paths.secrets, json.dumps(self._secrets), 0o600)

    def report_problem(self, area: str, message: str) -> None:
        self.problems[area] = {"message": message[:400], "at": time.time()}

    # ---------------------------------------------------------------- helper programs
    def ollama_binary(self) -> str | None:
        root, name = self.installer.folder(catalog.BY_ID["program-ollama"]), "ollama.exe" if sys.platform == "win32" else "ollama"
        if own := next((p for p in (root / "bin" / name, root / name) if p.is_file()), None):
            return str(own)
        usual = {"win32": (Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / name,), "darwin": ("/usr/local/bin/ollama", "/opt/homebrew/bin/ollama", "/Applications/Ollama.app/Contents/Resources/ollama")}
        return shutil.which("ollama") or next((str(p) for p in usual.get(sys.platform, ("/usr/local/bin/ollama", "/usr/bin/ollama")) if Path(p).is_file()), None)

    def _ollama_command(self, port: int) -> tuple[list[str], dict[str, str]]:
        exe = self.ollama_binary()
        if not exe:
            raise RuntimeError("Ollama is not installed.")
        big = hardware.profile()["gpu_gb"] >= 12
        return [exe, "serve"], {"OLLAMA_HOST": f"127.0.0.1:{port}", "OLLAMA_MODELS": str(self.paths.ollama_models), "OLLAMA_KEEP_ALIVE": "-1", "OLLAMA_FLASH_ATTENTION": "1",
                                "OLLAMA_KV_CACHE_TYPE": "q8_0", "OLLAMA_MAX_LOADED_MODELS": "2", "OLLAMA_NUM_PARALLEL": "2" if big else "1", "OLLAMA_NOHISTORY": "1", "OLLAMA_NO_CLOUD": "1"}

    def ollama_url(self) -> str | None:
        if self.settings["ollama"]["mode"] == "existing":
            return self.settings["ollama"]["url"].rstrip("/") or None
        return self.ollama.url if self.ollama.running else self._shared_ollama

    async def ensure_ollama(self) -> None:
        """Studio and Runner on one PC use the same Ollama: two copies of a large model would not fit on the graphics card."""
        if self.settings["ollama"]["mode"] != "own" or self.ollama.running:
            return
        self._shared_ollama = await self._ollama_of_the_other()
        if not self._shared_ollama and self.ollama_binary():
            await self.ollama.start()

    def _announce_ollama(self, port: int) -> None:
        atomic_write(self.paths.ollama_models / "serving.json", json.dumps({"port": port, "pid": os.getpid()}))

    async def _ollama_of_the_other(self) -> str | None:
        try:
            d = json.loads((self.paths.ollama_models / "serving.json").read_text())
            url = f"http://127.0.0.1:{int(d['port'])}"
            if d["pid"] == os.getpid():
                return None
            async with httpx.AsyncClient(timeout=1.5) as c:
                return url if (await c.get(url + "/api/version")).status_code == 200 else None
        except (OSError, ValueError, KeyError, TypeError, httpx.HTTPError):
            return None

    async def _watch_other(self) -> None:
        """When the other program is closed, its Ollama goes with it: start our own at once."""
        while True:
            await asyncio.sleep(2)
            if self._shared_ollama and self.settings["ollama"]["mode"] == "own" and await self._ollama_of_the_other() != self._shared_ollama:
                log.info("the shared Ollama is gone, starting our own")
                await self.reconfigure()

    async def look_for_ollama(self) -> dict:
        """Is the person's own Ollama running already, and what has it got?"""
        try:
            async with httpx.AsyncClient(timeout=1.5) as c:
                r = await c.get(self.settings["ollama"]["url"].rstrip("/") + "/api/tags")
                self._existing_ollama = {"running": True, "models": sorted(m["name"] for m in r.json().get("models", []))}
        except (httpx.HTTPError, ValueError, KeyError):
            self._existing_ollama = {"running": False, "models": []}
        return self._existing_ollama

    def _zonos_command(self, port: int) -> tuple[list[str], dict[str, str]]:
        exe, folder = self.paths.bundled_bin("zonos3-server"), self.installer.model_dir("clone-zonos")
        if not exe or not folder:
            raise RuntimeError("The cloning voice is not installed.")
        cmd = [str(exe), str(folder / "backbone-ptq.gguf"), "--port", str(port)]
        for p in self.paths.packs():
            if (p / "voices-zonos3").is_dir():
                cmd += ["--tts-default-voices-dir", str(p / "voices-zonos3")]
                break
        where = self.settings["speaking"].get("zonos_on", "auto")
        if where == "cpu" or (where == "auto" and not hardware.profile()["gpus"]):
            cmd.append("--cpu")
        return cmd, {}

    def _zonos_base(self) -> str:
        """Called from a voice thread: starts the server on first use."""
        if not self.zonos.running:
            asyncio.run_coroutine_threadsafe(self.zonos.start(), self._loop).result(200)
        return self.zonos.url

    # ---------------------------------------------------------------- putting the engines together
    def configure(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._configure_hearing()
        self._configure_voices()
        self._configure_answers()
        self._configure_meaning()

    def _configure_hearing(self) -> None:
        n, makers = hardware.threads(), {}
        if d := self.installer.model_dir("hear-nemotron"):
            makers["nemotron"] = (("en", "hi"), partial(Nemotron, d, n))
        if o := self.installer.model_dir("hear-omnilingual"):
            makers["omnilingual"] = (Omnilingual.languages, partial(Omnilingual, o, n))
        r = self.settings["hearing"]["remote"]
        if r["url"]:
            langs = tuple(r["languages"]) or tuple(languages.LANGUAGES)
            makers["remote"] = (langs, partial(RemoteStt, r["url"], r["model"], self.secret("stt_key"), langs))
        self.stt.configure(makers, {k: self.settings["hearing"].get(k, "") for k in languages.LANGUAGES})

    def _configure_voices(self) -> None:
        n = hardware.threads()
        makers: dict[str, Any] = {}
        known: list[voices.Voice] = []
        if d := self.installer.model_dir("speak-supertonic"):
            steps = int(self.settings["speaking"].get("steps", 5))
            makers["supertonic"] = partial(voices.Supertonic, d, n, steps)
            known += voices.Supertonic.catalog()
        if k := self.installer.model_dir("speak-kokoro"):
            makers["kokoro"] = partial(voices.Kokoro, k, n)
            known += voices.Kokoro.catalog()
        for f in self._indic_folders():
            cat = voices.IndicVoice.catalog(f)
            makers[cat[0].engine] = partial(voices.IndicVoice, f, n)
            known += cat
        if p := self.installer.model_dir("clone-pocket"):
            makers["pocket"] = partial(voices.Pocket, p, n)
        if self.installer.model_dir("clone-zonos") and self.paths.bundled_bin("zonos3-server"):
            makers["zonos"] = partial(voices.Zonos, self._zonos_base)
            known += voices.Zonos.catalog()
        r = self.settings["speaking"]["remote"]
        if r["url"]:
            makers["remote"] = partial(voices.RemoteTts, r["url"], r["model"], self.secret("tts_key"))
            known += voices.RemoteTts.catalog(r["voices"], tuple(r["languages"]) or tuple(languages.LANGUAGES))
        self.tts.configure(makers, known)
        for v in self.db.all("SELECT * FROM voices"):
            with contextlib.suppress(OSError, ValueError):
                self._load_clone(v)

    def _indic_folders(self) -> list[Path]:
        out = []
        for base in (*self.paths.packs(), self.paths.speech_models):
            out += [f.parent for f in base.glob("*/voice.json") if (f.parent / "vocoder.onnx").is_file()]
        return out

    def _load_clone(self, row: dict) -> None:
        d = json.loads(row["data"])
        audio, rate = dsp.read_wav((self.paths.voices / f"{row['id']}.wav").read_bytes())
        self.tts.add_clone(voices.Clone(row["id"], audio, rate, d.get("transcript", ""), d.get("language", "en")), {"stamp": str(row["created"])})

    def make_cloud(self, cfg: dict | None = None, key: str | None = None) -> Provider | None:
        c = cfg or self.settings["answering"]["cloud"]
        if not c.get("service"):
            return None
        base = c.get("base") or SERVICES.get(c["service"], {}).get("base", "")
        k = key if key is not None else self.secret("cloud_key")
        if c["service"] == "anthropic":
            return Anthropic(c.get("model") or "claude-haiku-5-5", k, base)
        return OpenAIStyle(base, c.get("model", ""), k) if base else None

    def local_model(self) -> str:
        """The chosen answering model, or the best one that is already here."""
        want = self.settings["answering"]["model"]
        have = self.installer.ollama_names
        if want:
            return want
        for i in ("answer-gemma4-12b", "answer-gemma4-e4b", "answer-qwen35-4b"):
            if catalog.BY_ID[i].ollama in have:
                return catalog.BY_ID[i].ollama
        others = [n for n in sorted(have) if not any(x in n for x in ("embed", "bge", "minilm"))]
        return others[0] if others else ""

    def _configure_answers(self) -> None:
        a = self.settings["answering"]
        model, url, cloud = self.local_model(), self.ollama_url(), self.make_cloud()
        local = Ollama(url, model, int(a["context"])) if url and model else None
        order = {"local": (local, None), "cloud": (cloud, None), "local_first": (local, cloud), "cloud_first": (cloud, local)}.get(a["use"], (local, None))
        ready = [p for p in order if p]
        old = self.llm
        self.llm = WithFallback(ready[0], ready[1] if len(ready) > 1 else None) if ready else Unavailable(self.app)
        self.spawn(_close_later(old), "close-model")

    def _configure_meaning(self) -> None:
        use, url, have = self.settings["meaning"]["use"], self.ollama_url(), self.installer.ollama_names
        if use in ("auto", "bge-m3") and url and any(n.startswith("bge-m3") for n in have):
            self.knowledge.use(OllamaEmbedder(url))
        elif use == "cloud" and (c := self.settings["answering"]["cloud"]).get("service") in ("openai", "gemini", "custom"):
            base = c.get("base") or SERVICES[c["service"]]["base"]
            self.knowledge.use(OpenAIEmbedder(base, "gemini-embedding-001" if c["service"] == "gemini" else "text-embedding-3-small", self.secret("cloud_key")))
        else:
            self.knowledge.use(LetterGroups())
        self.spawn(self.knowledge.reindex(), "reindex")

    async def _installed(self, iid: str) -> None:
        """Something was installed or removed: use it at once, without a restart."""
        if iid == "program-ollama":
            with contextlib.suppress(RuntimeError):
                await self.ensure_ollama()
        if iid == "clone-zonos":
            await self.zonos.stop()
        await self.installer.refresh_ollama()
        self.configure()
        self.spawn(self.warm(), "warm")

    async def reconfigure(self) -> None:
        if self.settings["ollama"]["mode"] == "own":
            with contextlib.suppress(RuntimeError):
                await self.ensure_ollama()
        else:
            self._shared_ollama = None
            await self.ollama.stop()
        await self.installer.refresh_ollama()
        self.configure()
        self.spawn(self.warm(), "warm")

    # ---------------------------------------------------------------- being quick
    @property
    def can_prime(self) -> bool:
        first = getattr(self.llm, "first", self.llm)
        return isinstance(first, Ollama)

    def can_judge(self, strict: bool) -> bool:
        """Is there room for a second, very short question to the model while it writes its answer?"""
        first = getattr(self.llm, "first", self.llm)
        if isinstance(first, Unavailable):
            return False
        return strict or not isinstance(first, Ollama) or hardware.profile()["gpu_gb"] >= 12

    async def short_answer(self, messages: list[dict]) -> str:
        """A word or two, without streaming."""
        reply = ""
        async for t in self.llm.stream(messages, max_tokens=5, temperature=0.0):
            reply += t
        return reply

    async def prime(self, messages: list[dict]) -> None:
        try:
            await self.llm.prime(messages)  # type: ignore[attr-defined]
        except httpx.HTTPError as e:
            raise ModelError(str(e)) from e

    async def warm(self) -> None:
        """Load what the displays need before the first visitor arrives."""
        if self.busy:
            return
        self.busy = "Getting ready"
        try:
            loop = asyncio.get_running_loop()
            wanted: dict[str, list[dict]] = {}
            for s in self.stages():
                a = self.avatar(s["avatar"])
                for lang in (a or {}).get("languages", []):
                    wanted.setdefault(lang, []).append(a)
            for lang, avatars in wanted.items():
                self.busy = f"Loading {languages.get(lang).name}"
                try:
                    e = await loop.run_in_executor(self.hear_pool, self.stt.engine, lang)
                    if e:
                        await loop.run_in_executor(self.hear_pool, lambda e=e, lang=lang: _exercise(e, lang))
                    for a in {x["id"]: x for x in avatars}.values():
                        for part in self.fixed_lines(a, lang):
                            await self.speak_ahead(a, lang, part)
                        await loop.run_in_executor(self.speak_pool, self.tts.warm, a["voice"].get(lang), lang, a["look"].get("gender", "F"))
                except NoVoice:
                    continue
                except Exception as e:
                    log.exception("could not prepare %s", lang)
                    self.report_problem("speech", f"{languages.get(lang).name}: {e}")
            first = getattr(self.llm, "first", self.llm)
            if isinstance(first, Ollama):
                self.busy = "Loading the answering model"
                with contextlib.suppress(httpx.HTTPError, ModelError):
                    await first.warm()
        finally:
            self.busy = ""

    @staticmethod
    def fixed_lines(a: dict, lang: str) -> list[str]:
        """What this avatar says word for word: its greeting, "I did not hear you", and so on."""
        return [part for key in LINES for part in split(manners.line(a, lang, key))]

    def prepared_lines(self, a: dict, lang: str) -> list[str]:
        """The sentences of the answers that a person has written for it."""
        return [part for cid in a["answers"]["knowledge"] for q in self.knowledge.faqs(cid) if q["lang"] == lang for part in split(q["answer"])]

    @staticmethod
    def voice_of(a: dict, lang: str) -> dict[str, Any]:
        v = a["voice"]
        return {"voice": v.get(lang), "speed": float(v.get("speed", 1.0)), "gender": a["look"].get("gender", "F"), "pronounce": [tuple(x) for x in v.get("pronounce", [])]}

    async def speak_ahead(self, a: dict, lang: str, text: str) -> None:
        """Say a sentence into the memory on disk, so that it starts at once when it is needed."""
        await asyncio.get_running_loop().run_in_executor(self.speak_pool, lambda: self.tts.say(text, lang, **self.voice_of(a, lang), keep=True))

    # ---------------------------------------------------------------- avatars and displays
    def avatars(self) -> list[dict]:
        return [self._row(r, AVATAR) for r in self.db.all("SELECT * FROM avatars ORDER BY created")]

    def avatar(self, aid: str) -> dict | None:
        r = self.db.one("SELECT * FROM avatars WHERE id=?", (aid,))
        return self._row(r, AVATAR) if r else None

    @staticmethod
    def _row(r: dict, base: dict) -> dict:
        d = merged(base, json.loads(r["data"]))
        return {**d, "id": r["id"], "name": r["name"], "created": r["created"], "updated": r["updated"]}

    def save_avatar(self, aid: str | None, data: dict) -> str:
        old = self.avatar(aid) if aid else None
        d = merged(old or AVATAR, {k: v for k, v in data.items() if k in AVATAR})
        d = check_avatar({k: d[k] for k in AVATAR})
        now = time.time()
        aid = aid or new_id()
        self.db.run("INSERT INTO avatars VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name, data=excluded.data, updated=excluded.updated",
                    (aid, d["name"], json.dumps(d, ensure_ascii=False), now, now))
        return aid

    def delete_avatar(self, aid: str) -> None:
        self.db.run("DELETE FROM avatars WHERE id=?", (aid,))

    def stages(self) -> list[dict]:
        return [{**self._row(r, STAGE), "token": r["token"]} for r in self.db.all("SELECT * FROM stages ORDER BY created")]

    def stage(self, sid: str) -> dict | None:
        r = self.db.one("SELECT * FROM stages WHERE id=?", (sid,))
        return {**self._row(r, STAGE), "token": r["token"]} if r else None

    def save_stage(self, sid: str | None, data: dict) -> str:
        old = self.stage(sid) if sid else None
        d = merged(old or STAGE, {k: v for k, v in data.items() if k in STAGE})
        d = check_stage({k: d[k] for k in STAGE})
        name = str(data.get("name") or (old or {}).get("name") or "Display").strip()[:80]
        now = time.time()
        sid = sid or new_id()
        self.db.run("INSERT INTO stages VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name, data=excluded.data, updated=excluded.updated",
                    (sid, name, secrets.token_urlsafe(18), json.dumps(d), now, now))
        return sid

    def sound(self, sid: str) -> dict | None:
        """Which microphone and speaker a display uses; the Studio leaves that to the system."""
        return None

    def new_stage_token(self, sid: str) -> None:
        self.db.run("UPDATE stages SET token=? WHERE id=?", (secrets.token_urlsafe(18), sid))

    # ---------------------------------------------------------------- cloned voices
    def keep_recording(self, raw: bytes) -> dict:
        """An existing recording, kept for a day while the curator picks a piece of it and tries the cleaning."""
        audio, rate = dsp.read_wav(raw)
        if audio.size < rate:
            raise ValueError("This recording is shorter than a second.")
        folder = self.paths.cache / "recordings"
        folder.mkdir(parents=True, exist_ok=True)
        for f in folder.glob("*.wav"):
            if f.stat().st_mtime < time.time() - 86400:
                f.unlink(missing_ok=True)
        rid = new_id()
        atomic_write(folder / f"{rid}.wav", dsp.write_wav(audio, rate), 0o600)
        n = max(1, audio.size // 400)
        return {"id": rid, **restore.describe(audio, rate), "wave": [round(float(v), 3) for v in np.abs(audio[: audio.size // n * n]).reshape(-1, n).max(1)]}

    def recording(self, rid: str, start: float, end: float, amount: float) -> tuple[np.ndarray, int]:
        f = self.paths.cache / "recordings" / f"{rid}.wav"
        if not rid.isalnum() or not f.is_file():
            raise ValueError("This recording is no longer here. Choose the file again.")
        audio, rate = dsp.read_wav(f.read_bytes())
        return restore.piece(audio, rate, start, min(end, start + 30), amount), rate

    def forget_recording(self, rid: str) -> None:
        if rid.isalnum():
            (self.paths.cache / "recordings" / f"{rid}.wav").unlink(missing_ok=True)

    def save_clone(self, name: str, language: str, transcript: str, audio: np.ndarray, rate: int, consent: dict) -> dict:
        audio = dsp.trim_silence(audio, rate)[: rate * 30]
        report = dsp.describe_recording(audio, rate)
        if report["seconds"] < 3:
            raise ValueError("The recording is too short. Please record at least 5 seconds of speech.")
        audio = dsp.match_loudness(audio, -20)
        vid = new_id()
        atomic_write(self.paths.voices / f"{vid}.wav", dsp.write_wav(audio, rate), 0o600)
        row = {"id": vid, "name": name, "engine": "clone", "created": time.time(),
               "data": json.dumps({"language": language, "transcript": transcript[:1000], "quality": report}, ensure_ascii=False), "consent": json.dumps(consent, ensure_ascii=False)}
        self.db.run("INSERT INTO voices(id,name,engine,data,consent,created) VALUES(?,?,?,?,?,?)", tuple(row[k] for k in ("id", "name", "engine", "data", "consent", "created")))
        self._load_clone(row)
        return {"id": f"clone:{vid}", **report}

    def delete_clone(self, vid: str) -> None:
        self.db.run("DELETE FROM voices WHERE id=?", (vid,))
        self.tts.remove_clone(vid)
        (self.paths.voices / f"{vid}.wav").unlink(missing_ok=True)
        self.tts.forget()  # spoken phrases in this voice go as well

    def clones(self) -> list[dict]:
        out = []
        for v in self.db.all("SELECT * FROM voices ORDER BY created"):
            d = json.loads(v["data"])
            out.append({"id": f"clone:{v['id']}", "name": v["name"], "language": d.get("language"), "quality": d.get("quality"), "consent": json.loads(v["consent"]), "created": v["created"],
                        "speaks": [c for c in languages.LANGUAGES if self.tts.clone_engine(c)]})
        return out

    def shelf(self) -> tuple[list[str], list[str]]:
        """What can be downloaded here, and what of it is recommended."""
        hw = hardware.profile()
        return [i.id for i in catalog.ITEMS], catalog.recommend(hw["gpu_gb"], hw["ram_gb"], self.paths.bundled_bin("zonos3-server") is not None)

    # ---------------------------------------------------------------- what is ready
    def readiness(self) -> dict:
        """For the Home page: can each language be heard, spoken and answered?"""
        langs = {}
        for c, L in languages.LANGUAGES.items():
            hear = self.stt.pick(c)
            speak = sorted({v.engine for v in self.tts.voices() if c in v.languages})
            langs[c] = {"name": L.name, "native": L.native, "hear": hear, "speak": speak, "clone": self.tts.clone_engine(c)}
        first = getattr(self.llm, "first", self.llm)
        return {"languages": langs, "answering": {"ready": not isinstance(first, Unavailable), "model": first.model, "local": first.local, "kind": first.kind},
                "meaning": self.knowledge.embedder.id, "semantic": self.knowledge.embedder.semantic, "busy": self.busy or self.installer.summary(), "problems": self.problems}


class Unavailable:
    """Stands in while no answering model is set up."""

    kind, model, local = "none", "", True

    def __init__(self, app: str = "studio"):
        self._where = "Open the Studio, then Engines." if app == "studio" else "Open the set-up, then Answers."

    async def stream(self, messages, *, max_tokens, temperature, usage=None):
        raise ModelError(f"No answering model is set up yet. {self._where}")
        yield ""  # pragma: no cover

    async def check(self) -> dict:
        raise ModelError("No answering model is set up yet.")

    async def aclose(self) -> None:
        return None


async def _close_later(p: Provider) -> None:
    await asyncio.sleep(30)  # an answer may still be running
    with contextlib.suppress(Exception):
        await p.aclose()


def _exercise(engine, lang: str) -> None:
    """The first decode is slow; get it over with."""
    s = engine.stream(lang)
    s.feed(np.random.default_rng(0).normal(0, 0.003, 16000).astype(np.float32))
    s.text(final=True)


def _text(v: Any, limit: int) -> str:
    return str(v or "").replace("\x00", "")[:limit]


def _number(v: Any, lo: float, hi: float, fallback: float) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return fallback
    return min(hi, max(lo, f)) if f == f else fallback


def check_avatar(d: dict) -> dict:
    d["name"] = _text(d["name"], 60).strip() or "Avatar"
    d["languages"] = [c for c in dict.fromkeys(d["languages"]) if c in languages.LANGUAGES] or ["en"]
    if d["default_language"] not in d["languages"]:
        d["default_language"] = d["languages"][0]
    look = d["look"]
    look["kind"] = look.get("kind") if look.get("kind") in ("3d", "vrm", "bust", "2d", "photo", "robot") else "3d"
    look["gender"] = look.get("gender") if look.get("gender") in ("F", "M") else "F"
    look["framing"] = look.get("framing") if look.get("framing") in ("head", "upper", "mid", "full") else "upper"
    p = d["persona"]
    for k, n in (("role", 200), ("place", 200), ("style", 600), ("instructions", 4000)):
        p[k] = _text(p.get(k), n)
    p["audience"] = p.get("audience") if p.get("audience") in ("all", "children", "experts") else "all"
    a = d["answers"]
    a["mode"] = a.get("mode") if a.get("mode") in ("strict", "guided", "open") else "guided"
    a["max_sentences"] = int(_number(a.get("max_sentences"), 1, 6, 3))
    a["temperature"] = _number(a.get("temperature"), 0, 1.2, 0.3)
    a["knowledge"] = [str(x)[:40] for x in a.get("knowledge") or []][:50]
    v = d["voice"]
    v["speed"] = _number(v.get("speed"), 0.6, 1.6, 1.0)
    v["pronounce"] = [[_text(x[0], 80), _text(x[1], 160)] for x in v.get("pronounce") or [] if isinstance(x, list | tuple) and len(x) == 2 and str(x[0]).strip()][:300]
    d["energy"] = _number(d["energy"], 0, 1, 0.7)
    d["names"] = {k: _text(t, 60).strip() for k, t in (d["names"] or {}).items() if k in languages.LANGUAGES and str(t or "").strip()}
    d["greetings"] = {k: _text(t, 600) for k, t in (d["greetings"] or {}).items() if k in languages.LANGUAGES}
    d["vocabulary"] = [_text(x, 80).strip() for x in d["vocabulary"] or [] if str(x).strip()][:500]
    d["blocked"] = [_text(x, 60).strip() for x in d["blocked"] or [] if str(x).strip()][:500]
    g = {**guard.DEFAULT, **(d["guard"] or {})}
    d["guard"] = {**{t: bool(g.get(t, True)) for t in guard.TOPICS}, "also": _text(g.get("also"), 600).strip(), "pause_after": int(_number(g.get("pause_after"), 0, 10, 3)), "strict": bool(g.get("strict"))}
    w = d["portrays"] or {}
    d["portrays"] = {"name": _text(w.get("name"), 80).strip(), "speaks": "about" if w.get("speaks") == "about" else "as", "until": _text(w.get("until"), 20).strip(),
                     "permission": _text(w.get("permission"), 600).strip(), "own": [str(x)[:40] for x in w.get("own") or []][:200]}
    d["desk"] = desk.check(d["desk"])
    d["quick"] = {k: [_text(x, 80).strip() for x in v if str(x).strip()][:6] for k, v in (d["quick"] or {}).items() if k in languages.LANGUAGES and isinstance(v, list)}
    return d


def check_stage(d: dict) -> dict:
    def one(k: str, allowed: tuple[str, ...]) -> None:
        if d[k] not in allowed:
            d[k] = STAGE[k]

    one("layout", ("screen", "hologram", "pyramid", "sides", "fan", "stereo", "transparent"))
    one("stereo", ("sbs", "sbs-full", "tab", "red-cyan"))
    one("listen", ("open", "tap", "hold"))
    one("interrupt", ("voice", "button", "off"))
    one("captions", ("both", "answer", "question", "off"))
    d["pace"] = _number(d["pace"], 0.6, 2.0, 1.0)
    d["reset_after"] = _number(d["reset_after"], 10, 600, 45)
    d["scale"] = _number(d["scale"], 0.3, 3.0, 1.0)
    d["gap"] = _number(d["gap"], 0, 0.4, 0.0)
    d["rotate"] = int(_number(d["rotate"], 0, 270, 0)) // 90 * 90
    d["sleep_after"] = _number(d["sleep_after"], 0, 1440, 0)
    o = d["offset"] if isinstance(d["offset"], list) and len(d["offset"]) == 2 else [0, 0]
    d["offset"] = [_number(o[0], -1, 1, 0.0), _number(o[1], -1, 1, 0.0)]
    d["depth"] = _number(d["depth"], 0, 3, 1.0)
    c = d["corners"] if isinstance(d["corners"], list) and len(d["corners"]) == 8 else [0.0] * 8
    d["corners"] = [round(_number(x, -0.45, 0.45, 0.0), 4) for x in c]  # less than half, so that the picture never turns inside out
    d["accent"] = d["accent"] if isinstance(d["accent"], str) and len(d["accent"]) == 7 and d["accent"][0] == "#" and all(c in "0123456789abcdefABCDEF" for c in d["accent"][1:]) else STAGE["accent"]
    for k in ("flip", "sources", "language_buttons", "type_box", "ai_label", "filler", "swap_eyes"):
        d[k] = bool(d[k])
    d["avatar"] = _text(d["avatar"], 40)
    return d
