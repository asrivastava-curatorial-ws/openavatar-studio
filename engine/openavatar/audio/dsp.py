"""Small audio toolbox in plain NumPy: resampling, WAV files, loudness, trimming and joining."""

from __future__ import annotations

import io
import math
import wave
from functools import lru_cache

import numpy as np

Audio = np.ndarray  # float32, mono, -1..1


def pcm16_to_float(raw: bytes) -> Audio:
    return np.frombuffer(raw[: len(raw) // 2 * 2], dtype="<i2").astype(np.float32) / 32768.0


def float_to_pcm16(x: Audio) -> bytes:
    return (np.clip(x, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()


@lru_cache(maxsize=32)
def _kernel(up: int, down: int, zeros: int = 16) -> np.ndarray:
    """Windowed-sinc low-pass filter split into `up` phases."""
    cutoff = min(1.0, up / down) * 0.95
    half = int(math.ceil(zeros / cutoff))
    offs = np.arange(-half + 1, half + 1)
    phases = np.arange(up)[:, None] / up
    t = offs[None, :] - phases
    win = np.kaiser(1025, 8.0)
    w = np.interp(t / half, np.linspace(-1, 1, 1025), win, left=0.0, right=0.0)
    k = np.sinc(t * cutoff) * cutoff * w
    return (k / k.sum(axis=1, keepdims=True)).astype(np.float32)


def resample(x: Audio, src: int, dst: int) -> Audio:
    if src == dst or x.size == 0:
        return x.astype(np.float32, copy=False)
    g = math.gcd(src, dst)
    up, down = dst // g, src // g
    k = _kernel(up, down)
    half = k.shape[1] // 2
    n_out = int(math.ceil(x.size * up / down))
    pos = np.arange(n_out, dtype=np.int64) * down
    base, phase = pos // up, pos % up
    padded = np.concatenate([np.zeros(half - 1, np.float32), x.astype(np.float32, copy=False), np.zeros(half + 1, np.float32)])
    out = np.empty(n_out, np.float32)
    span = np.arange(k.shape[1])
    for i in range(0, n_out, 65536):  # blocks keep the memory use flat for long clips
        s = slice(i, i + 65536)
        out[s] = np.einsum("ij,ij->i", padded[base[s, None] + span], k[phase[s]])
    return out


class StreamResampler:
    """Resamples a live stream block by block without clicks at the joins. Adds about 10 ms of delay."""

    def __init__(self, src: int, dst: int):
        self.src, self.dst = src, dst
        g = math.gcd(src, dst)
        self._unit = src // g  # input samples per whole step, so that blocks line up exactly
        self._pad = max(1, math.ceil(src / 100 / self._unit)) * self._unit
        self._buf = np.zeros(self._pad, np.float32)

    def push(self, x: Audio) -> Audio:
        if self.src == self.dst:
            return x
        self._buf = np.concatenate([self._buf, x])
        ready = (self._buf.size - 2 * self._pad) // self._unit * self._unit
        if ready <= 0:
            return np.zeros(0, np.float32)
        take = self._buf[: ready + 2 * self._pad]
        self._buf = self._buf[ready:]
        lead = self._pad * self.dst // self.src
        return resample(take, self.src, self.dst)[lead : lead + ready * self.dst // self.src]

    def finish(self) -> Audio:
        """What is still in the filter at the end."""
        return self.push(np.zeros(2 * self._pad + self._unit, np.float32)) if self.src != self.dst else np.zeros(0, np.float32)


def read_wav(raw: bytes) -> tuple[Audio, int]:
    """Decode an uncompressed WAV (8/16/24/32-bit integer or 32-bit float), mixed down to mono."""
    if raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
        raise ValueError("This is not a WAV file.")
    pos, fmt, data = 12, None, None
    while pos + 8 <= len(raw):
        cid, size = raw[pos : pos + 4], int.from_bytes(raw[pos + 4 : pos + 8], "little")
        body = raw[pos + 8 : pos + 8 + size]
        if cid == b"fmt ":
            fmt = body
        elif cid == b"data":
            data = body
        pos += 8 + size + (size & 1)
    if fmt is None or data is None or len(fmt) < 16:
        raise ValueError("The WAV file is damaged.")
    kind, ch = int.from_bytes(fmt[0:2], "little"), int.from_bytes(fmt[2:4], "little")
    rate, bits = int.from_bytes(fmt[4:8], "little"), int.from_bytes(fmt[14:16], "little")
    if kind == 0xFFFE and len(fmt) >= 26:
        kind = int.from_bytes(fmt[24:26], "little")
    if not (1 <= ch <= 8 and 4000 <= rate <= 384000):
        raise ValueError("The WAV file has an unusual format.")
    if kind == 3 and bits == 32:
        x = np.frombuffer(data[: len(data) // 4 * 4], "<f4").astype(np.float32)
    elif kind == 1 and bits == 16:
        x = pcm16_to_float(data)
    elif kind == 1 and bits == 32:
        x = np.frombuffer(data[: len(data) // 4 * 4], "<i4").astype(np.float32) / 2147483648.0
    elif kind == 1 and bits == 24:
        b = np.frombuffer(data[: len(data) // 3 * 3], np.uint8).reshape(-1, 3).astype(np.int32)
        v = (b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)) << 8 >> 8
        x = v.astype(np.float32) / 8388608.0
    elif kind == 1 and bits == 8:
        x = (np.frombuffer(data, np.uint8).astype(np.float32) - 128.0) / 128.0
    else:
        raise ValueError("Please save the recording as an uncompressed WAV file.")
    if ch > 1:
        x = x[: x.size // ch * ch].reshape(-1, ch).mean(axis=1)
    return np.nan_to_num(x).astype(np.float32), rate


def write_wav(x: Audio, rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(float_to_pcm16(x))
    return buf.getvalue()


def frame_rms(x: Audio, frame: int, hop: int) -> np.ndarray:
    n = max(1, 1 + max(0, x.size - frame) // hop)
    c = np.concatenate([[0.0], np.cumsum(x.astype(np.float64) ** 2)])
    a = np.arange(n) * hop
    b = np.minimum(a + frame, x.size)
    return np.sqrt(np.maximum(0.0, (c[b] - c[a]) / np.maximum(1, b - a)))


def trim_silence(x: Audio, rate: int, floor_db: float = -45.0, keep_s: float = 0.04) -> Audio:
    """Cut dead air at both ends, keeping a sliver so that soft consonants survive."""
    if x.size < rate // 50:
        return x
    hop = rate // 100
    level = 20 * np.log10(frame_rms(x, hop * 2, hop) + 1e-9)
    loud = np.flatnonzero(level > max(floor_db, level.max() - 42.0))
    if loud.size == 0:
        return x[:0]
    pad = int(keep_s * rate)
    return x[max(0, loud[0] * hop - pad) : min(x.size, loud[-1] * hop + 2 * hop + pad)]


def loudness_gain(x: Audio, target_db: float = -20.0, peak: float = 0.95) -> float:
    if x.size == 0:
        return 1.0
    frames = frame_rms(x, 1024, 512)
    active = frames[frames > frames.max() * 0.1]
    if active.size == 0 or frames.max() < 1e-4:
        return 1.0
    return min(10 ** (target_db / 20) / float(np.sqrt((active**2).mean())), 12.0, peak / float(np.abs(x).max()))


def match_loudness(x: Audio, target_db: float = -20.0, peak: float = 0.95) -> Audio:
    """Bring speech from different voices to one level without clipping."""
    return (x * loudness_gain(x, target_db, peak)).astype(np.float32)


def fade_edges(x: Audio, rate: int, ms: float = 4.0, start: bool = True, end: bool = True) -> Audio:
    n = min(int(rate * ms / 1000), x.size // 2)
    if n:
        x = x.copy()
        ramp = np.linspace(0, 1, n, dtype=np.float32)
        if start:
            x[:n] *= ramp
        if end:
            x[-n:] *= ramp[::-1]
    return x


def describe_recording(x: Audio, rate: int) -> dict:
    """Quality check for a voice sample: length, level, clipping and background noise."""
    if x.size == 0:
        return {"seconds": 0.0, "level_db": -99.0, "noise_db": -99.0, "clipped": 0.0, "problems": ["The recording is empty."]}
    f = frame_rms(x, rate // 50, rate // 100)
    db = 20 * np.log10(f + 1e-9)
    loud, quiet = float(np.percentile(db, 90)), float(np.percentile(db, 5))
    clipped = float((np.abs(x) > 0.985).mean())
    speech_s = float((db > loud - 25).mean() * x.size / rate)
    out = {"seconds": round(x.size / rate, 1), "speech_seconds": round(speech_s, 1), "level_db": round(loud, 1), "noise_db": round(quiet, 1),
           "clipped": round(clipped, 5), "problems": []}
    if speech_s < 4:
        out["problems"].append("Too short: record at least 5 seconds of speech (10–20 seconds works best).")
    if clipped > 0.001:
        out["problems"].append("The recording is distorted. Move back a little or lower the microphone level.")
    if loud < -38:
        out["problems"].append("The recording is very quiet. Move closer to the microphone.")
    if loud - quiet < 22:
        out["problems"].append("There is a lot of background noise. Record in a quieter room.")
    return out
