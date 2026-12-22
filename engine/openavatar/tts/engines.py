"""Voices. Every engine turns ready-to-say text into mono audio; some can copy a voice from a short sample."""

from __future__ import annotations

import base64
import json
import logging
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import httpx
import numpy as np

from ..audio import dsp

log = logging.getLogger("openavatar.tts")


@dataclass
class Speech:
    audio: np.ndarray
    rate: int
    # exact timing where the voice reports it: (character index in the text, seconds)
    marks: list[tuple[int, float]] | None = None
    # when a sentence comes in parts: which characters this one says, and how long the whole sentence is
    span: tuple[int, int] = (0, 0)
    whole: float = 0.0

    @property
    def seconds(self) -> float:
        return self.audio.size / self.rate


@dataclass(frozen=True)
class Voice:
    """A voice as shown to the curator. `ref` is what the engine needs to find it."""

    id: str
    engine: str
    name: str
    gender: str  # F, M or N
    languages: tuple[str, ...]
    ref: str
    note: str = ""


@dataclass
class Clone:
    """A copied voice: the sample, what was said in it, and the engine's own prepared data."""

    id: str
    audio: np.ndarray
    rate: int
    transcript: str
    lang: str
    prepared: dict = field(default_factory=dict)


class TtsEngine(Protocol):
    id: str
    clones: tuple[str, ...]  # languages in which this engine can copy a voice

    def say(self, text: str, lang: str, ref: str | Clone, speed: float) -> Speech: ...


# ------------------------------------------------------------------ Supertonic: fast default voices
class Supertonic:
    """Supertonic 3 through sherpa-onnx: small, quick on any processor, English and Hindi among 31 languages."""

    id = "supertonic"
    clones: tuple[str, ...] = ()
    # in the order of the model file
    NAMES = [("F1", "Ananya", "F"), ("F2", "Meera", "F"), ("F3", "Kavya", "F"), ("F4", "Diya", "F"), ("F5", "Isha", "F"),
             ("M1", "Kabir", "M"), ("M2", "Rohan", "M"), ("M3", "Dev", "M"), ("M4", "Vikram", "M"), ("M5", "Aarav", "M")]

    def __init__(self, folder: Path, threads: int = 4, steps: int = 5):
        import sherpa_onnx as so

        self._so, self._steps, self._lock = so, steps, threading.Lock()
        f = {k: str(folder / v) for k, v in {"duration_predictor": "duration_predictor.int8.onnx", "text_encoder": "text_encoder.int8.onnx",
             "vector_estimator": "vector_estimator.int8.onnx", "vocoder": "vocoder.int8.onnx", "tts_json": "tts.json",
             "unicode_indexer": "unicode_indexer.bin", "voice_style": "voice.bin"}.items()}
        self._tts = so.OfflineTts(so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(supertonic=so.OfflineTtsSupertonicModelConfig(**f), num_threads=threads)))
        self._order = [n[0] for n in self.NAMES][: self._tts.num_speakers]

    @classmethod
    def catalog(cls) -> list[Voice]:
        return [Voice(f"supertonic:{k}", cls.id, name, g, ("en", "hi"), k) for k, name, g in cls.NAMES]

    def say(self, text: str, lang: str, ref: str | Clone, speed: float) -> Speech:
        g = self._so.GenerationConfig()
        g.sid = self._order.index(ref) if ref in self._order else 0
        g.speed, g.num_steps, g.extra = float(speed), self._steps, {"lang": lang}
        with self._lock:
            a = self._tts.generate(text, g)
        return Speech(np.asarray(a.samples, np.float32), a.sample_rate)


# ------------------------------------------------------------------ Kokoro: richer English and Hindi
class Kokoro:
    """Kokoro 82M through sherpa-onnx. More expressive than Supertonic, and slower without a fast processor."""

    id = "kokoro"
    clones: tuple[str, ...] = ()
    PICKS = [("af_heart", "Asha", "F", "en"), ("bf_emma", "Emma", "F", "en"), ("bm_george", "George", "M", "en"), ("am_michael", "Michael", "M", "en"),
             ("hf_alpha", "Nisha", "F", "hi"), ("hf_beta", "Pooja", "F", "hi"), ("hm_omega", "Arjun", "M", "hi"), ("hm_psi", "Sameer", "M", "hi")]
    ALL = ("af_alloy af_aoede af_bella af_heart af_jessica af_kore af_nicole af_nova af_river af_sarah af_sky am_adam am_echo am_eric am_fenrir am_liam am_michael "
           "am_onyx am_puck am_santa bf_alice bf_emma bf_isabella bf_lily bm_daniel bm_fable bm_george bm_lewis ef_dora em_alex ff_siwis hf_alpha hf_beta hm_omega hm_psi").split()

    def __init__(self, folder: Path, threads: int = 4):
        import sherpa_onnx as so

        self._so, self._lock = so, threading.Lock()
        self._folder, self._threads = folder, threads
        self._by_lang: dict[str, object] = {}

    def _tts(self, lang: str):
        if lang not in self._by_lang:
            f, so = self._folder, self._so
            lex = ",".join(str(p) for p in sorted(f.glob("lexicon-*.txt"))) if lang == "en" else ""
            cfg = so.OfflineTtsKokoroModelConfig(model=str(next(f.glob("model*.onnx"))), voices=str(f / "voices.bin"), tokens=str(f / "tokens.txt"),
                                                 data_dir=str(f / "espeak-ng-data"), lexicon=lex, lang="hi" if lang == "hi" else "en-us")
            self._by_lang[lang] = so.OfflineTts(so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(kokoro=cfg, num_threads=self._threads)))
        return self._by_lang[lang]

    @classmethod
    def catalog(cls) -> list[Voice]:
        return [Voice(f"kokoro:{k}", cls.id, name, g, (lang,), k) for k, name, g, lang in cls.PICKS]

    def say(self, text: str, lang: str, ref: str | Clone, speed: float) -> Speech:
        with self._lock:
            g = self._so.GenerationConfig()
            g.sid, g.speed = self.ALL.index(ref) if ref in self.ALL else 3, float(speed)
            a = self._tts(lang).generate(text, g)
        return Speech(np.asarray(a.samples, np.float32), a.sample_rate)


# ------------------------------------------------------------------ Indic voices with exact timing
_WHOLE = (("\u09a1\u09bc", "\u09dc"), ("\u09a2\u09bc", "\u09dd"), ("\u09af\u09bc", "\u09df"))


class IndicVoice:
    """AI4Bharat Indic-TTS (FastPitch + HiFi-GAN, MIT), converted to ONNX. Knows when each letter is spoken."""

    clones: tuple[str, ...] = ()
    _AROUND = 16  # frames

    def __init__(self, folder: Path, threads: int = 4):
        import onnxruntime as ort

        self._pace: float | None = None  # seconds of work for one second of sound
        meta = json.loads((folder / "voice.json").read_text(encoding="utf-8"))
        self.lang: str = meta["language"]
        self.id = f"indic-{self.lang}"
        self._names: dict[str, dict] = meta["voices"]
        self._rate, self._hop = meta["sample_rate"], meta["hop"]
        c = meta["characters"]
        self._ids = {ch: i for i, ch in enumerate([c["pad"], *c["punctuations"], *c["characters"], c["blank"]])}
        o = ort.SessionOptions()
        o.intra_op_num_threads = threads
        o.log_severity_level = 3
        self._enc, self._dec, self._voc = (ort.InferenceSession(str(folder / f"{n}.onnx"), o, providers=["CPUExecutionProvider"]) for n in ("encoder", "decoder", "vocoder"))

    @staticmethod
    def catalog(folder: Path) -> list[Voice]:
        meta = json.loads((folder / "voice.json").read_text(encoding="utf-8"))
        eid = f"indic-{meta['language']}"
        return [Voice(f"{eid}:{k}", eid, v["name"], v["gender"], (meta["language"],), k) for k, v in meta["voices"].items()]

    def _mel(self, text: str, ref: str | Clone, speed: float) -> tuple[str, np.ndarray, list[int], np.ndarray, int]:
        """The melody of the sentence: text as spoken, spectrum, character and first frame of each sound, and the last frame."""
        text = text.replace("|", ".").replace("।", ".")
        for pair, one in _WHOLE:  # this voice learnt the dotted letters as one sign
            if pair in text and one in self._ids:
                text = text.replace(pair, one)
        if text and text[-1] not in ".?!,":
            text += "."
        where = [i for i, ch in enumerate(text) if ch in self._ids]
        if not where:
            return text, np.zeros((1, 80, 0), np.float32), [], np.zeros(0, np.int64), 0
        ids = [self._ids[text[i]] for i in where]
        pad = 5 + max(0, 13 - len(ids))
        sid = self._names.get(str(ref), next(iter(self._names.values())))["speaker"]
        dur, feats, _ = self._enc.run(None, {"ids": np.array([ids + [0] * pad], np.int64), "sid": np.array([sid], np.int64)})
        frames = np.maximum(1, np.round(dur[0] / max(0.5, min(2.0, speed)))).astype(np.int64)
        frames[-pad:] = 1
        mel = self._dec.run(None, {"features": np.repeat(feats, frames, axis=2)})[0]
        starts = (np.cumsum(frames) - frames)[: len(ids) + 1]
        return text, mel, where, starts, int(starts[len(ids)])

    def _sound(self, mel: np.ndarray, a: int, b: int) -> np.ndarray:
        """Frames a..b as sound. A few frames around them make the joins exact."""
        t0, lo, hi = time.perf_counter(), max(0, a - self._AROUND), min(mel.shape[2], b + self._AROUND)
        x = self._voc.run(None, {"mel": mel[..., lo:hi]})[0].ravel()[(a - lo) * self._hop : (b - lo) * self._hop]
        pace = (time.perf_counter() - t0) / ((hi - lo) * self._hop / self._rate)
        self._pace = pace if self._pace is None else 0.6 * self._pace + 0.4 * pace
        return x

    def say(self, text: str, lang: str, ref: str | Clone, speed: float) -> Speech:
        text, mel, where, starts, end = self._mel(text, ref, speed)
        if not where:
            return Speech(np.zeros(self._rate // 10, np.float32), self._rate, [])
        s = self._hop / self._rate
        return Speech(self._sound(mel, 0, end), self._rate, [(w, float(f) * s) for w, f in zip(where, starts, strict=False)], (0, len(text)), end * s)

    def parts(self, text: str, lang: str, ref: str | Clone, speed: float) -> Iterator[Speech]:
        """The same sentence, cut between words, so that the first second is ready long before the rest."""
        if self._pace is None or self._pace > 0.75:  # too slow: the rest would not be ready in time
            yield self.say(text, lang, ref, speed)
            return
        text, mel, where, starts, end = self._mel(text, ref, speed)
        if not where:
            yield Speech(np.zeros(self._rate // 10, np.float32), self._rate, [])
            return
        s, loud = self._hop / self._rate, mel[0].mean(0)
        gaps = [(int(starts[k] + starts[k + 1]) // 2, w + 1) for k, w in enumerate(where[:-1]) if text[w] == " "]
        at, char, begun = 0, 0, 0.0
        want = int((1.0 if self._pace < 0.35 else 1.5 if self._pace < 0.5 else 2.2) / s)
        while at < end:
            lo, hi = (0.75, 1.5) if at == 0 else (0.5, 1.05)
            fits = [(float(loud[max(0, f - 2) : f + 3].mean()), f, c) for f, c in gaps if at + want * lo < f < at + want * hi and end - f > 0.4 / s]
            stop, upto = min(fits)[1:] if fits and end - at > want * (hi + 0.1) else (end, len(text))  # the quietest gap
            x = self._sound(mel, at, stop)
            yield Speech(x, self._rate, [(w - char, float(f - at) * s) for w, f in zip(where, starts, strict=False) if char <= w < upto], (char, upto), end * s)
            at, char, begun = stop, upto, begun or time.perf_counter()
            left = at * s - (time.perf_counter() - begun)  # sound that is still to be played: the next part must be ready before it ends
            want = max(want, int(left * 0.75 / self._pace / s) - 2 * self._AROUND)


# ------------------------------------------------------------------ Pocket TTS: copies English voices on a processor
class Pocket:
    """Kyutai Pocket TTS through sherpa-onnx: copies a voice in English without a graphics card."""

    id = "pocket"
    clones = ("en",)

    def __init__(self, folder: Path, threads: int = 4):
        import sherpa_onnx as so

        self._so, self._lock = so, threading.Lock()
        f = {k: str(folder / v) for k, v in {"lm_flow": "lm_flow.int8.onnx", "lm_main": "lm_main.int8.onnx", "encoder": "encoder.onnx", "decoder": "decoder.int8.onnx",
             "text_conditioner": "text_conditioner.onnx", "vocab_json": "vocab.json", "token_scores_json": "token_scores.json"}.items()}
        self._tts = so.OfflineTts(so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(pocket=so.OfflineTtsPocketModelConfig(**f), num_threads=threads)))

    def say(self, text: str, lang: str, ref: str | Clone, speed: float) -> Speech:
        if not isinstance(ref, Clone):
            raise ValueError("Pocket TTS needs a voice sample.")
        g = self._so.GenerationConfig()
        g.reference_audio, g.reference_sample_rate, g.num_steps, g.speed = ref.audio, ref.rate, 2, float(speed)
        with self._lock:
            a = self._tts.generate(text, g)
        return Speech(np.asarray(a.samples, np.float32), a.sample_rate)


# ------------------------------------------------------------------ ZONOS3: copies voices in every language
class Zonos:
    """ZONOS3-Mini through its own small server (graphics card or processor). Copies a voice from a few seconds
    of speech and speaks it in 43 languages, Hindi and Kannada included."""

    id = "zonos"
    clones = ("en", "hi", "kn")
    CODES = {"en": "en_us", "hi": "hi", "kn": "kn"}
    WANT = {"Wyatt": ("Wyatt", "M", ("en",)), "Savannah": ("Savannah", "F", ("en",)), "Imogen": ("Imogen", "F", ("en",)), "Rupert": ("Rupert", "M", ("en",)),
            "Ananya": ("Ananya", "F", ("hi", "en", "kn")), "Arjun": ("Arjun", "M", ("hi", "en", "kn")),
            "Sravya": ("Sravya", "F", ("kn", "hi", "en")), "Chaitanya": ("Chaitanya", "M", ("kn", "hi", "en"))}

    def __init__(self, base: Callable[[], str]):
        self._base = base
        self._http = httpx.Client(timeout=httpx.Timeout(60, connect=5))
        self._ids: dict[str, str] = {}

    def _speakers(self) -> dict[str, str]:
        if not self._ids:
            r = self._http.get(self._base() + "/v2/speakers")
            r.raise_for_status()
            for s in r.json().get("speakers", []):
                label = str(s.get("name") or s.get("label") or s.get("id"))
                for k in self.WANT:
                    if k.lower() in label.lower():
                        self._ids[k] = s["id"]
        return self._ids

    @classmethod
    def catalog(cls) -> list[Voice]:
        return [Voice(f"zonos:{k}", cls.id, name, g, langs, k) for k, (name, g, langs) in cls.WANT.items()]

    def say(self, text: str, lang: str, ref: str | Clone, speed: float) -> Speech:
        body: dict = {"text": text, "language": self.CODES.get(lang, "en_us"), "stream": False, "format": "pcm", "seed": 7}
        if isinstance(ref, Clone):
            if "embedding" in ref.prepared:
                body["speaker_embedding_base64"] = ref.prepared["embedding"]
            else:
                body["speaker_audio_base64"] = base64.b64encode(dsp.write_wav(ref.audio, ref.rate)).decode()
        else:
            sid = self._speakers().get(ref)
            if sid:
                body["speaker_embedding_id"] = sid
        r = self._http.post(self._base() + "/v2/generate", json=body)
        if r.status_code >= 400:
            raise RuntimeError(f"The cloning voice server refused the text ({r.status_code}): {r.text[:200]}")
        rate = int(r.headers.get("x-audio-sample-rate", 44100))
        audio = np.frombuffer(r.content[: len(r.content) // 4 * 4], "<f4").astype(np.float32)
        return Speech(np.nan_to_num(audio), rate)


# ------------------------------------------------------------------ any other server
class RemoteTts:
    """Any server with an OpenAI-style /audio/speech address, for example Maya 2 on another machine, or a cloud service."""

    id = "remote"
    clones: tuple[str, ...] = ()

    def __init__(self, url: str, model: str, key: str = ""):
        self._url, self._model = url.rstrip("/") + "/audio/speech", model
        self._http = httpx.Client(timeout=30, headers={"Authorization": f"Bearer {key}"} if key else {})

    @classmethod
    def catalog(cls, names: list[str], langs: tuple[str, ...]) -> list[Voice]:
        return [Voice(f"remote:{n}", cls.id, n, "N", langs, n) for n in names or ["default"]]

    def say(self, text: str, lang: str, ref: str | Clone, speed: float) -> Speech:
        r = self._http.post(self._url, json={"model": self._model, "input": text, "voice": str(ref), "response_format": "wav", "speed": speed})
        r.raise_for_status()
        return Speech(*dsp.read_wav(r.content))
