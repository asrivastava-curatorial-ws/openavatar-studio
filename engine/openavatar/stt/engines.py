"""Speech recognition. Two kinds: streaming (text appears while the visitor speaks) and whole-phrase."""

from __future__ import annotations

import logging
import re
import threading
import unicodedata
from pathlib import Path
from typing import Protocol

import httpx
import numpy as np

from .. import languages
from ..audio import dsp
from ..recipes import same

log = logging.getLogger("openavatar.stt")
RATE = 16000


class SttStream(Protocol):
    """One visitor phrase. `text()` may be called at any time; it returns the best transcript so far."""

    def feed(self, x: np.ndarray) -> None: ...
    def text(self, final: bool = False) -> str: ...


class SttEngine(Protocol):
    id: str
    languages: tuple[str, ...]
    live: bool  # True when partial text is cheap enough to ask for all the time

    def stream(self, lang: str) -> SttStream: ...


# ------------------------------------------------------------------ streaming: English and Hindi
class Nemotron:
    """NVIDIA Nemotron 3.5 streaming recogniser through sherpa-onnx. Runs on the processor."""

    id = "nemotron"
    languages = ("en", "hi")
    live = True

    def __init__(self, folder: Path, threads: int = 4):
        import sherpa_onnx as so

        self._rec = so.OnlineRecognizer.from_transducer(
            tokens=str(folder / "tokens.txt"), encoder=str(folder / "encoder.int8.onnx"), decoder=str(folder / "decoder.int8.onnx"),
            joiner=str(folder / "joiner.int8.onnx"), num_threads=threads, sample_rate=RATE, feature_dim=80, decoding_method="greedy_search")

    def stream(self, lang: str) -> _NemotronStream:
        return _NemotronStream(self._rec, lang)


class _NemotronStream:
    LOOKAHEAD = 0.48  # seconds of silence the model needs before it gives up its last word

    def __init__(self, rec, lang: str):
        self._rec, self._lang = rec, lang
        self._s = rec.create_stream()
        self._s.set_option("language", lang)
        self.heard_silence = 0.0  # seconds of silence already fed at the end; set by the caller

    def _drain(self, s) -> str:
        while self._rec.is_ready(s):
            self._rec.decode_stream(s)
        r = self._rec.get_result(s)
        return tidy(r if isinstance(r, str) else r.text)

    def feed(self, x: np.ndarray) -> None:
        self._s.accept_waveform(RATE, x)

    def text(self, final: bool = False) -> str:
        if not final:
            return self._drain(self._s)
        # Push the last words out with a little silence. The stream is then used up.
        self._s.accept_waveform(RATE, np.zeros(int(RATE * max(0.1, self.LOOKAHEAD - self.heard_silence)), np.float32))
        self._s.input_finished()
        return self._drain(self._s)


# ------------------------------------------------------------------ whole phrase: Kannada, Assamese and others
_BLOCKS = tuple(range(0x0900, 0x0D80, 0x80))  # Devanagari to Malayalam: the same letter sits at the same place in each block
# places that a script leaves empty, or fills with a letter of its own
_ODD = {
    "as": {0x2F: "\u09af\u09bc", 0x30: "\u09f0", 0x31: "\u09f0", 0x35: "\u09f1", 0x33: "ল", 0x34: "ল", 0x29: "ন", 0x0E: "এ", 0x46: "ে", 0x0D: "এ", 0x45: "ে", 0x12: "ও", 0x4A: "ো", 0x11: "অ", 0x49: "ো"},
    "kn": {0x0D: "ಎ", 0x45: "ೆ", 0x11: "ಆ", 0x49: "ಾ", 0x29: "ನ", 0x34: "ಳ"},
    "hi": {0x0E: "ए", 0x46: "े", 0x12: "ओ", 0x4A: "ो", 0x29: "न", 0x31: "र", 0x33: "ल", 0x34: "ल"},
}


class Omnilingual:
    """Meta Omnilingual ASR (CTC). It knows 1600 languages but is never told which one it hears, so it may write
    Assamese in Devanagari. The Indian scripts are therefore folded into one: whatever script a letter came in, it is
    written in the script of the visitor's language."""

    id = "omnilingual"
    languages = ("kn", "as", "hi", "en")
    live = False

    def __init__(self, folder: Path, threads: int = 4):
        import onnxruntime as ort

        o = ort.SessionOptions()
        o.intra_op_num_threads = threads
        o.log_severity_level = 3
        model = next(folder.glob("model*.onnx"))
        self._s = ort.InferenceSession(str(model), o, providers=["CPUExecutionProvider"])
        self._in = self._s.get_inputs()[0].name
        self._tok: dict[int, str] = {}
        for line in (folder / "tokens.txt").read_text(encoding="utf-8").splitlines():
            sym, _, i = line.rpartition(" ")
            self._tok[int(i)] = sym or " "
        self._folds: dict[str, list[tuple[str, np.ndarray]]] = {}

    def _fold(self, lang: str) -> list[tuple[str, np.ndarray]]:
        """For every letter of the language: the outputs that mean it, in its own and in the related scripts."""
        if lang not in self._folds:
            script, odd, to = languages.get(lang).script, _ODD.get(lang, {}), {}
            for i, s in self._tok.items():
                if s in (" ", "▁"):
                    to.setdefault(" ", []).append(i)
                elif s.startswith("<") or len(s) != 1:
                    continue
                elif script is None:
                    if s.isascii():
                        to.setdefault(s, []).append(i)
                elif s in "'?.,!-\u200c\u200d":
                    to.setdefault(s, []).append(i)
                else:
                    c = ord(s)
                    base = next((b for b in _BLOCKS if b <= c < b + 0x80), None)
                    if base is None:
                        continue
                    own = base == script[0]
                    if own:
                        t = {"\u09b0": "\u09f0"}.get(s, s) if lang == "as" else s
                    elif lang == "as" and c - base == 0x38:
                        t = "ছ"  # in the other scripts "s" is the sound that Assamese writes চ or ছ; its own স is heard as "h"
                    else:
                        t = odd.get(c - base) or chr(script[0] + c - base)
                    if t and unicodedata.category(t[0]) != "Cn":
                        to.setdefault(t, []).append(i)
            self._folds[lang] = [(t, np.array(ids)) for t, ids in to.items()]
        return self._folds[lang]

    def decode(self, x: np.ndarray, lang: str) -> str:
        if x.size < RATE // 5:
            return ""
        x = (x - x.mean()) / (x.std() + 1e-7)
        y = self._s.run(None, {self._in: x[None].astype(np.float32)})[0][0]
        fold = self._fold(lang)
        z = np.stack([y[:, ids].max(1) for _, ids in fold], 1)
        ids = np.where((z.max(1) > y[:, 0]) | ((y.argmax(-1) != 0) & (languages.get(lang).script is not None)), z.argmax(1), -1)
        out, prev = [], -1
        for i in ids:
            if i != prev and i >= 0:
                out.append(fold[int(i)][0])
            prev = i
        text = tidy("".join(out))
        if lang == "as":
            from .assamese import speller

            text = speller()(text)
        return text

    def stream(self, lang: str) -> _WholePhrase:
        return _WholePhrase(lambda x: self.decode(x, lang))


class _WholePhrase:
    """Collects audio and recognises it in one go; asks again only when there is new audio."""

    MAX = RATE * 30

    def __init__(self, decode):
        self._decode = decode
        self._parts: list[np.ndarray] = []
        self._n = self._done = 0
        self._last = ""

    def feed(self, x: np.ndarray) -> None:
        self._parts.append(x)
        self._n += x.size

    def text(self, final: bool = False) -> str:
        if self._n != self._done:
            x = np.concatenate(self._parts)[-self.MAX :]
            self._parts, self._done = [x], self._n
            self._last = self._decode(x)
        return self._last


# ------------------------------------------------------------------ any other server
class RemoteStt:
    """Any server with an OpenAI-style /audio/transcriptions address, on this network or in the cloud."""

    id = "remote"
    live = False

    def __init__(self, url: str, model: str = "whisper-1", key: str = "", langs: tuple[str, ...] = tuple(languages.LANGUAGES)):
        self.languages = langs
        self._url, self._model = url.rstrip("/") + "/audio/transcriptions", model
        self._http = httpx.Client(timeout=20, headers={"Authorization": f"Bearer {key}"} if key else {})

    def _decode(self, x: np.ndarray, lang: str) -> str:
        r = self._http.post(self._url, files={"file": ("speech.wav", dsp.write_wav(x, RATE), "audio/wav")},
                            data={"model": self._model, "language": lang, "response_format": "json"})
        r.raise_for_status()
        return tidy(r.json().get("text", ""))

    def stream(self, lang: str) -> _WholePhrase:
        return _WholePhrase(lambda x: self._decode(x, lang))


_SPACES = re.compile(r"\s+")
_TAGS = re.compile(r"<[^>]{1,12}>")


def tidy(text: str) -> str:
    text = _SPACES.sub(" ", _TAGS.sub(" ", text)).strip()
    return re.sub(r"\s+([,.?!।])", r"\1", text)


class SttHub:
    """Loads recognisers on first use and picks the right one for each language."""

    def __init__(self) -> None:
        self._engines: dict[str, SttEngine] = {}
        self._makers: dict[str, tuple[tuple[str, ...], object]] = {}
        self._route: dict[str, str] = {}
        self._lock = threading.Lock()

    def configure(self, makers: dict[str, tuple[tuple[str, ...], object]], route: dict[str, str]) -> None:
        with self._lock:
            for name in [n for n in self._engines if n not in makers or not same(makers[n][1], self._makers.get(n, (None, None))[1])]:
                del self._engines[name]
            self._makers, self._route = makers, route

    def available(self, lang: str) -> list[str]:
        return [n for n, (langs, _) in self._makers.items() if lang in langs]

    def pick(self, lang: str) -> str | None:
        names = self.available(lang)
        want = self._route.get(lang)
        return want if want in names else (names[0] if names else None)

    def engine(self, lang: str) -> SttEngine | None:
        name = self.pick(lang)
        if name is None:
            return None
        with self._lock:
            if name not in self._engines:
                log.info("loading speech recogniser %s", name)
                self._engines[name] = self._makers[name][1]()
            return self._engines[name]
