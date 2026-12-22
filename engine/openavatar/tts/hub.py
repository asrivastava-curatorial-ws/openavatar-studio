"""Picks the voice, speaks the text, times the lips and remembers phrases that are said again and again."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .. import languages
from ..audio import dsp
from ..lipsync import visemes
from ..recipes import same
from .engines import Clone, Speech, TtsEngine, Voice
from .speakable import speakable

log = logging.getLogger("openavatar.tts")
OUT_RATE = 24000  # plenty for speech, and light on the network


@dataclass
class Utterance:
    """Ready to play: 24 kHz audio with its mouth movements."""

    text: str
    lang: str
    audio: np.ndarray
    lips: list[list[float]]
    voice: str
    made_in: float  # seconds of work; 0 when it came from memory
    spoken: str = ""  # the words as they are said ("nineteen oh seven"), for recognising an echo
    joined: bool = False  # goes on in the middle of a sentence, right after the part before it
    whole: int = 0  # length of the whole sentence in ms, when it comes in parts

    @property
    def ms(self) -> int:
        return round(self.audio.size / OUT_RATE * 1000)


class NoVoice(RuntimeError):
    pass


class TtsHub:
    MEMORY = 64 * 1024 * 1024
    DISK = 512 * 1024 * 1024

    def __init__(self, cache: Path):
        self._cache = cache / "speech"
        self._cache.mkdir(parents=True, exist_ok=True)
        self._engines: dict[str, TtsEngine] = {}
        self._makers: dict[str, Callable[[], TtsEngine]] = {}
        self._catalog: dict[str, Voice] = {}
        self._clones: dict[str, Clone] = {}
        self._clone_info: dict[str, dict] = {}
        self._lock = threading.RLock()
        self._recent: OrderedDict[str, Utterance] = OrderedDict()
        self._recent_bytes = 0
        self._writes = 0

    # set-up --------------------------------------------------------------------------------------
    def configure(self, makers: dict[str, Callable[[], TtsEngine]], voices: list[Voice]) -> None:
        with self._lock:
            for name in [n for n in self._engines if n not in makers or not same(makers[n], self._makers.get(n))]:
                del self._engines[name]
            self._makers = makers
            self._catalog = {v.id: v for v in voices}

    def add_clone(self, clone: Clone, info: dict) -> None:
        with self._lock:
            self._clones[clone.id] = clone
            self._clone_info[clone.id] = info

    def remove_clone(self, cid: str) -> None:
        with self._lock:
            self._clones.pop(cid, None)
            self._clone_info.pop(cid, None)

    def engine(self, name: str) -> TtsEngine:
        with self._lock:
            if name not in self._makers:
                raise NoVoice(f"The voice engine '{name}' is not installed.")
            if name not in self._engines:
                t = time.perf_counter()
                self._engines[name] = self._makers[name]()
                log.info("voice engine %s ready in %.1f s", name, time.perf_counter() - t)
            return self._engines[name]

    def voices(self) -> list[Voice]:
        return list(self._catalog.values())

    def clone_engine(self, lang: str) -> str | None:
        """Best installed engine that can copy a voice in this language."""
        for name in ("zonos", "pocket"):
            if name in self._makers and lang in {"zonos": ("en", "hi", "kn"), "pocket": ("en",)}[name]:
                return name
        return None

    def usable(self, voice_id: str, lang: str) -> bool:
        if voice_id.startswith("clone:"):
            return voice_id[6:] in self._clones and self.clone_engine(lang) is not None
        v = self._catalog.get(voice_id)
        return v is not None and lang in v.languages and v.engine in self._makers

    def pick(self, wanted: str | None, lang: str, gender: str = "F") -> str:
        """The wanted voice if it can speak this language, otherwise the closest match."""
        if wanted and self.usable(wanted, lang):
            return wanted
        order = {"supertonic": 0, f"indic-{lang}": 0, "kokoro": 1, "zonos": 2, "remote": 3}
        fits = [v for v in self._catalog.values() if lang in v.languages and v.engine in self._makers]
        if not fits:
            raise NoVoice(f"No voice for {languages.get(lang).name} is installed.")
        native = {v.id: v.languages[0] != lang for v in fits}
        return min(fits, key=lambda v: (v.gender != gender, order.get(v.engine, 9), native[v.id])).id

    def warm(self, voice: str | None, lang: str, gender: str = "F") -> None:
        """Load the voice and speak one word into the void: the first run of every model is slow."""
        vid = self.pick(voice, lang, gender)
        self._speak({"hi": "नमस्ते", "kn": "ನಮಸ್ಕಾರ", "as": "নমস্কাৰ"}.get(lang, "Hello"), lang, vid, 1.0)

    # speaking ------------------------------------------------------------------------------------
    def _key(self, spoken: str, lang: str, voice: str, speed: float) -> str:
        stamp = self._clone_info.get(voice[6:], {}).get("stamp", "") if voice.startswith("clone:") else ""
        engine = self.clone_engine(lang) if voice.startswith("clone:") else self._catalog[voice].engine
        return hashlib.sha256(json.dumps([2, spoken, lang, voice, round(speed, 2), stamp, engine], ensure_ascii=False).encode()).hexdigest()

    def kept(self, text: str, lang: str, voice: str | None = None, *, speed: float = 1.0, gender: str = "F",
             pronounce: list[tuple[str, str]] | None = None) -> Path | None:
        """The file with this sentence, if it has been spoken before."""
        f = self._path(self._key(speakable(text, lang, pronounce), lang, self.pick(voice, lang, gender), speed))
        return f if f.is_file() else None

    def say(self, text: str, lang: str, voice: str | None = None, *, speed: float = 1.0, gender: str = "F",
            pronounce: list[tuple[str, str]] | None = None, keep: bool = False) -> Utterance:
        """Speak one sentence. With `keep`, the result is also stored on disk (greetings, prepared answers)."""
        vid = self.pick(voice, lang, gender)
        spoken = speakable(text, lang, pronounce)
        if not spoken.strip(" .,!?।"):
            return Utterance(text, lang, np.zeros(OUT_RATE // 20, np.float32), [[0, visemes.SIL, 0.0]], vid, 0.0)
        key = self._key(spoken, lang, vid, speed)
        hit = self._recall(key)
        if hit:
            return Utterance(text, lang, hit.audio, hit.lips, vid, 0.0, spoken)
        t0 = time.perf_counter()
        s = self._speak(spoken, lang, vid, speed)
        u = self._finish(s, spoken, text, lang, vid)
        u.made_in, u.spoken = time.perf_counter() - t0, spoken
        self._remember(key, u, keep)
        return u

    def say_parts(self, text: str, lang: str, voice: str | None = None, *, speed: float = 1.0, gender: str = "F",
                  pronounce: list[tuple[str, str]] | None = None, keep: bool = False) -> Iterator[Utterance]:
        """Like `say`, but a voice that can do it hands out the first second while it works on the rest."""
        vid = self.pick(voice, lang, gender)
        spoken = speakable(text, lang, pronounce)
        key = self._key(spoken, lang, vid, speed)
        engine = None if vid.startswith("clone:") else self.engine(self._catalog[vid].engine)
        if not hasattr(engine, "parts") or len(spoken) < 30 or self._recall(key):
            yield self.say(text, lang, voice, speed=speed, gender=gender, pronounce=pronounce, keep=keep)
            return
        t0, gain, sounds, lips, at, given = time.perf_counter(), 0.0, [], [], 0, 0.0
        stream: dsp.StreamResampler | None = None
        for s in engine.parts(spoken, lang, self._catalog[vid].ref, speed):  # type: ignore[union-attr]
            stream = stream or dsp.StreamResampler(s.rate, OUT_RATE)
            gain = gain or dsp.loudness_gain(s.audio)
            a, b = s.span
            last = b >= len(spoken)
            y = stream.push(s.audio)
            y = np.concatenate([y, stream.finish()]) if last else y
            y = dsp.fade_edges(np.clip(y * gain, -0.98, 0.98).astype(np.float32), OUT_RATE, start=a == 0, end=last)
            late = max(0, round(given * 1000) - at)  # the resampler holds the last few ms back until the next part
            given += s.seconds
            mouth = [[t + late, *rest] for t, *rest in visemes.timeline(spoken[a:b], lang, s.audio, s.rate, s.marks)]
            u = Utterance(text if a == 0 else "", lang, y, mouth, vid, time.perf_counter() - t0, spoken[a:b], a > 0, round(s.whole * 1000))
            sounds.append(y)
            lips += [[t + at, *rest] for t, *rest in (mouth if last else mouth[:-1])]
            at += u.ms
            yield u
        self._remember(key, Utterance(text, lang, np.concatenate(sounds), lips, vid, time.perf_counter() - t0, spoken), keep)

    def _speak(self, spoken: str, lang: str, vid: str, speed: float) -> Speech:
        if vid.startswith("clone:"):
            name = self.clone_engine(lang)
            if name is None:
                raise NoVoice(f"No cloning engine for {languages.get(lang).name} is installed.")
            return self.engine(name).say(spoken, lang, self._clones[vid[6:]], speed)
        v = self._catalog[vid]
        try:
            return self.engine(v.engine).say(spoken, lang, v.ref, speed)
        except NoVoice:
            raise
        except Exception:
            # one voice failing must not silence the exhibit
            others = [o for o in self._catalog.values() if lang in o.languages and o.engine != v.engine and o.engine in self._makers]
            if not others:
                raise
            o = min(others, key=lambda x: x.gender != v.gender)
            log.exception("voice %s failed, using %s", vid, o.id)
            return self.engine(o.engine).say(spoken, lang, o.ref, speed)

    @staticmethod
    def _finish(s: Speech, spoken: str, text: str, lang: str, vid: str) -> Utterance:
        x = s.audio
        if s.marks is None:  # voices without timing often add dead air, which would delay the answer
            x = dsp.trim_silence(x, s.rate)
        if x.size < s.rate // 25:
            x = np.zeros(s.rate // 10, np.float32)
        lips = visemes.timeline(spoken, lang, x, s.rate, s.marks)
        y = dsp.fade_edges(dsp.match_loudness(dsp.resample(x, s.rate, OUT_RATE)), OUT_RATE)
        return Utterance(text, lang, y, lips, vid, 0.0)

    # memory --------------------------------------------------------------------------------------
    def _path(self, key: str) -> Path:
        return self._cache / key[:2] / f"{key}.oas"

    def _recall(self, key: str) -> Utterance | None:
        with self._lock:
            u = self._recent.get(key)
            if u:
                self._recent.move_to_end(key)
                return u
        try:
            raw = self._path(key).read_bytes()
            n = int.from_bytes(raw[:4], "little")
            head = json.loads(raw[4 : 4 + n])
            u = Utterance(head["text"], head["lang"], dsp.pcm16_to_float(raw[4 + n :]), head["lips"], head["voice"], 0.0)
            os.utime(self._path(key))
        except (OSError, ValueError, KeyError):
            return None
        self._remember(key, u, False)
        return u

    def _remember(self, key: str, u: Utterance, keep: bool) -> None:
        with self._lock:
            if key not in self._recent:
                self._recent[key] = u
                self._recent_bytes += u.audio.nbytes
            while self._recent_bytes > self.MEMORY and len(self._recent) > 1:
                self._recent_bytes -= self._recent.popitem(last=False)[1].audio.nbytes
        if keep:
            from ..paths import atomic_write

            head = json.dumps({"text": u.text, "lang": u.lang, "lips": u.lips, "voice": u.voice}, ensure_ascii=False).encode()
            atomic_write(self._path(key), len(head).to_bytes(4, "little") + head + dsp.float_to_pcm16(u.audio))
            self._writes += 1
            if self._writes % 50 == 1:
                self._prune()

    def _prune(self) -> None:
        files = sorted(((p.stat().st_mtime, p.stat().st_size, p) for p in self._cache.glob("*/*.oas")), reverse=True)
        total = 0
        for _, size, p in files:
            total += size
            if total > self.DISK:
                p.unlink(missing_ok=True)

    def forget(self) -> None:
        with self._lock:
            self._recent.clear()
            self._recent_bytes = 0
        for p in self._cache.glob("*/*.oas"):
            p.unlink(missing_ok=True)
