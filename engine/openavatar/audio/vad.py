"""Hears when someone is speaking (Silero VAD) and whether they have finished their thought (Smart Turn)."""

from __future__ import annotations

import threading
from functools import lru_cache

import numpy as np
import onnxruntime as ort

from ..paths import PACKAGE

ort.disable_telemetry_events()
RATE = 16000
FRAME = 512  # 32 ms, the window Silero was trained on


def _session(name: str, threads: int = 1) -> ort.InferenceSession:
    o = ort.SessionOptions()
    o.intra_op_num_threads = threads
    o.inter_op_num_threads = 1
    o.log_severity_level = 3
    o.add_session_config_entry("session.intra_op.allow_spinning", "0")  # leave the processor to the voices
    return ort.InferenceSession(str(PACKAGE / "data" / name), o, providers=["CPUExecutionProvider"])


@lru_cache(maxsize=1)
def _vad_session() -> ort.InferenceSession:
    return _session("silero_vad.onnx")


@lru_cache(maxsize=1)
def _turn_session() -> ort.InferenceSession:
    return _session("smart_turn.onnx", threads=2)


class SpeechDetector:
    """Feeds on 16 kHz audio of any block size and returns one speech probability per 32 ms."""

    def __init__(self) -> None:
        self._s = _vad_session()
        self.reset()

    def reset(self) -> None:
        self._state = np.zeros((2, 1, 128), np.float32)
        self._context = np.zeros(64, np.float32)
        self._rest = np.zeros(0, np.float32)

    def push(self, x: np.ndarray) -> list[tuple[np.ndarray, float]]:
        x = np.concatenate([self._rest, x])
        out = []
        n = x.size // FRAME
        for i in range(n):
            f = x[i * FRAME : (i + 1) * FRAME]
            p, self._state = self._s.run(None, {"input": np.concatenate([self._context, f])[None].astype(np.float32), "state": self._state, "sr": np.array(RATE, np.int64)})
            self._context = f[-64:]
            out.append((f, float(p[0, 0])))
        self._rest = x[n * FRAME :]
        return out


# Whisper-style log-mel features for Smart Turn. Derived from Pipecat (BSD-2-Clause, Daily) and
# Hugging Face Transformers (Apache-2.0); see THIRD_PARTY.md.
_N_FFT, _HOP, _MELS, _SAMPLES = 400, 160, 80, RATE * 8


@lru_cache(maxsize=1)
def _mel_bank() -> np.ndarray:
    def to_mel(f):
        f = np.atleast_1d(np.asarray(f, np.float64))
        m = 3.0 * f / 200.0
        hi = f >= 1000.0
        m[hi] = 15.0 + np.log(f[hi] / 1000.0) * 27.0 / np.log(6.4)
        return m

    def to_hz(m):
        m = np.asarray(m, np.float64)
        f = 200.0 * m / 3.0
        hi = m >= 15.0
        f[hi] = 1000.0 * np.exp(np.log(6.4) / 27.0 * (m[hi] - 15.0))
        return f

    edges = to_hz(np.linspace(to_mel(0.0)[0], to_mel(RATE / 2)[0], _MELS + 2))
    bins = np.linspace(0, RATE // 2, _N_FFT // 2 + 1)
    d = np.diff(edges)
    s = edges[None] - bins[:, None]
    bank = np.maximum(0.0, np.minimum(-s[:, :-2] / d[:-1], s[:, 2:] / d[1:]))
    return bank * (2.0 / (edges[2:] - edges[:-2]))[None]


_WINDOW = np.hanning(_N_FFT + 1)[:-1]
_turn_lock = threading.Lock()


def turn_features(x: np.ndarray) -> np.ndarray:
    x = x[-_SAMPLES:].astype(np.float64)
    x = np.pad(x, (_SAMPLES - x.size, 0))
    x = (x - x.mean()) / np.sqrt(x.var() + 1e-7)
    p = np.pad(x, _N_FFT // 2, mode="reflect")
    frames = np.lib.stride_tricks.sliding_window_view(p, _N_FFT)[::_HOP]
    power = np.abs(np.fft.rfft(frames * _WINDOW, axis=-1)) ** 2
    mel = np.log10(np.maximum(1e-10, power @ _mel_bank()))[:-1]
    mel = np.maximum(mel, mel.max() - 8.0)
    return ((mel + 4.0) / 4.0).T.astype(np.float32)


def turn_complete(x: np.ndarray) -> float:
    """Probability (0–1) that the speaker has finished, judged from intonation. About 50 ms on one core."""
    with _turn_lock:
        return float(np.ravel(_turn_session().run(None, {"input_features": turn_features(x)[None]})[0])[0])
