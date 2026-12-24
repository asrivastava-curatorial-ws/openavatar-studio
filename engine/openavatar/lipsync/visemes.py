"""Works out which mouth shape belongs to which moment of the speech.

1. The words give the order of mouth shapes: letter-to-sound rules for English, the script itself for Hindi and Kannada.
2. The audio gives the timing. A small acoustic model scores every 10 ms against each shape, and dynamic programming
   finds the best fit (forced alignment), so lips stay in step with any voice, cloned ones included.

The English rules and the acoustic model come from TalkingHead and HeadAudio by Mika Suominen (MIT), see THIRD_PARTY.md.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from ..audio import dsp
from ..paths import PACKAGE

# Oculus mouth shapes, in the order used on the wire and by the acoustic model.
VISEMES = ("aa", "E", "I", "O", "U", "PP", "SS", "TH", "DD", "FF", "kk", "nn", "RR", "CH", "sil")
IX = {v: i for i, v in enumerate(VISEMES)}
SIL = IX["sil"]
VOWELS = {IX[v] for v in ("aa", "E", "I", "O", "U")}
HOP = 0.01  # seconds


@dataclass
class Unit:
    viseme: int
    length: float  # relative duration
    weight: float  # how far the mouth moves, 0..1
    char: int  # position in the spoken text


# ------------------------------------------------------------------ English
_EN_LEN = {"aa": 1.25, "E": 1.05, "I": 0.95, "O": 1.3, "U": 1.05, "PP": 0.75, "SS": 1.0, "TH": 0.75, "DD": 0.6, "FF": 0.85, "kk": 0.75, "nn": 0.7, "RR": 0.7, "CH": 1.0, "sil": 0.4}
_WEIGHT = {"aa": 0.85, "E": 0.75, "I": 0.7, "O": 0.85, "U": 0.85, "PP": 0.95, "SS": 0.65, "TH": 0.7, "DD": 0.6, "FF": 0.9, "kk": 0.55, "nn": 0.55, "RR": 0.65, "CH": 0.75, "sil": 0.0}


@lru_cache(maxsize=1)
def _rules() -> dict[str, list[tuple[re.Pattern, int, list[int]]]]:
    raw = json.loads((PACKAGE / "data" / "lipsync_en.json").read_text())
    names = {"EE": "I", "OO": "U"}
    return {k: [(re.compile(rx), move, [IX[names.get(v, v)] for v in vs.split()]) for rx, move, vs in rules] for k, rules in raw.items()}


@lru_cache(maxsize=8192)
def _english(word: str) -> tuple[tuple[int, int], ...]:
    """(viseme, letter position) for one word."""
    w, out, i, rules = word.upper(), [], 0, _rules()
    while i < len(w):
        rs = rules.get(w[i])
        step = 1
        if rs:
            probe = w[:i] + w[i].lower() + w[i + 1 :]
            for rx, move, vs in rs:
                if rx.search(probe):
                    out += [(v, i) for v in vs]
                    step = max(1, move)
                    break
        i += step
    return tuple(out)


# ------------------------------------------------------------------ Hindi and Kannada
# Kannada letters sit exactly 0x380 above their Devanagari cousins and Assamese ones 0x80, so one table serves all.
_DEVANAGARI = {"\u09f0": "र", "\u09f1": "व", "\u09ce": "त", "\u09dc": "ड", "\u09dd": "ढ", "\u09df": "य"}
_CONS: dict[str, tuple[str, float, float]] = {}
for _chars, _v, _l, _w in (("कखगघङ", "kk", 0.75, 0.5), ("क़ख़ग़", "kk", 0.75, 0.5), ("चछजझशष", "CH", 0.95, 0.75), ("टठडढड़ढ़", "DD", 0.65, 0.6), ("तथदध", "DD", 0.65, 0.65),
                          ("नणञळल", "nn", 0.7, 0.55), ("पफबभम", "PP", 0.8, 0.95), ("फ़व", "FF", 0.75, 0.75), ("सज़", "SS", 1.0, 0.65), ("रऱ", "RR", 0.55, 0.6), ("यह", "I", 0.6, 0.4)):
    for _c in _chars:
        _CONS[_c] = (_v, _l, _w)
_IND_V = {"अ": ("aa", 0.8, 0.5), "आ": ("aa", 1.35, 0.95), "इ": ("I", 0.8, 0.65), "ई": ("I", 1.2, 0.75), "उ": ("U", 0.8, 0.8), "ऊ": ("U", 1.2, 0.9), "ऋ": ("RR", 0.7, 0.6),
          "ऎ": ("E", 0.85, 0.7), "ए": ("E", 1.15, 0.8), "ऐ": ("E", 1.3, 0.8), "ऒ": ("O", 0.85, 0.8), "ओ": ("O", 1.15, 0.9), "औ": ("O", 1.3, 0.9), "ऑ": ("O", 1.1, 0.9), "ऍ": ("E", 1.0, 0.8)}
_SIGN = dict(zip("ािीुूृॆेैॊोौॉॅ", "आइईउऊऋऎएऐऒओऔऑऍ", strict=True))
_VIRAMA, _NUKTA, _ANUSVARA, _CHANDRA, _VISARGA = "्", "़", "ं", "ँ", "ः"


def _indic(word: str, drop_schwa: bool) -> list[tuple[str, float, float, int]]:
    w = "".join(_DEVANAGARI.get(c) or (chr(ord(c) - 0x380) if 0x0C80 <= ord(c) <= 0x0CFF else chr(ord(c) - 0x80) if 0x0980 <= ord(c) <= 0x09DF else c) for c in word)
    syll: list[dict] = []
    i = 0
    while i < len(w):
        c = w[i]
        if c in _CONS:
            s = {"c": _CONS[c], "at": i, "v": _IND_V["अ"], "bare": True}
            j = i + 1
            if j < len(w) and w[j] == _NUKTA:
                s["c"] = {"फ": ("FF", 0.9, 0.9), "ज": ("SS", 0.9, 0.6)}.get(c, s["c"])
                j += 1
            if j < len(w) and w[j] == _VIRAMA:
                s["v"], s["bare"] = None, False
                j += 1
            elif j < len(w) and w[j] in _SIGN:
                s["v"], s["bare"] = _IND_V[_SIGN[w[j]]], False
                j += 1
            syll.append(s)
            i = j
            continue
        if c in _IND_V:
            syll.append({"c": None, "at": i, "v": _IND_V[c], "bare": False})
        elif c in (_ANUSVARA, _CHANDRA):
            syll.append({"c": ("nn", 0.5, 0.45), "at": i, "v": None, "bare": False})
        elif c == _VISARGA:
            syll.append({"c": None, "at": i, "v": ("aa", 0.5, 0.3), "bare": False})
        i += 1
    if drop_schwa and len(syll) > 1:  # Hindi: the last "a" is silent, and often one in the middle
        for k in range(len(syll) - 1, 0, -1):
            s = syll[k]
            if not s["bare"]:
                continue
            last = k == len(syll) - 1
            inner = not last and syll[k - 1]["v"] is not None and syll[k + 1]["c"] is not None and syll[k + 1]["v"] is not None and not syll[k + 1]["bare"] and k > 0
            if last or inner:
                s["v"] = None
    out = []
    for s in syll:
        if s["c"]:
            out.append((*s["c"], s["at"]))
        if s["v"]:
            out.append((*s["v"], s["at"]))
    return out


# ------------------------------------------------------------------ text -> units
_TOKEN = re.compile(r"(?P<en>[A-Za-z]+(?:['’][A-Za-z]+)*)|(?P<ind>[\u0900-\u09FF\u0C80-\u0CFF\u200c\u200d]+)|(?P<pause>[,.;:?!।॥…\n]+)")


def units(text: str, lang: str) -> list[Unit]:
    out: list[Unit] = [Unit(SIL, 0.5, 0.0, 0)]
    for m in _TOKEN.finditer(text):
        at = m.start()
        if m["en"]:
            for v, i in _english(m[0]):
                n = VISEMES[v]
                out.append(Unit(v, _EN_LEN[n], _WEIGHT[n], at + i))
        elif m["ind"] and m[0] not in "।॥":
            for v, length, weight, i in _indic(m[0].replace("\u200c", "").replace("\u200d", ""), drop_schwa=0x0900 <= ord(m[0][0]) <= 0x097F):
                out.append(Unit(IX[v], length, weight, at + i))
        else:
            out.append(Unit(SIL, 1.2 if m[0][0] in ",;:" else 2.0, 0.0, at))
    out.append(Unit(SIL, 0.5, 0.0, len(text)))
    merged = [out[0]]
    for u in out[1:]:
        if u.viseme == merged[-1].viseme:
            merged[-1].length += u.length * 0.6
            merged[-1].weight = max(merged[-1].weight, u.weight)
        else:
            merged.append(u)
    return merged


# ------------------------------------------------------------------ audio -> scores
_N, _BANDS, _COEF, _LIFT = 512, 40, 12, 22


@lru_cache(maxsize=1)
def _model():
    a = np.frombuffer((PACKAGE / "data" / "visemes.bin").read_bytes(), "<f4").reshape(-1, 2 + _COEF + _COEF * (_COEF + 1) // 2)
    label = np.frombuffer(a[:, 1].tobytes(), "<u4") >> 24
    mu = a[:, 2 : 2 + _COEF].astype(np.float64)
    inv = np.zeros((a.shape[0], _COEF, _COEF))
    il = np.tril_indices(_COEF)
    inv[:, il[0], il[1]] = a[:, 2 + _COEF :]
    inv = inv + np.transpose(np.tril(inv, -1), (0, 2, 1))
    _, logdet = np.linalg.slogdet(inv)
    # mel filters, cosine transform and lifter
    mel = lambda f: 2595 * np.log10(1 + f / 700)  # noqa: E731
    pts = 700 * (10 ** (np.linspace(mel(30), mel(7800), _BANDS + 2) / 2595) - 1)
    b = np.floor(pts / 16000 * _N).astype(int)
    bank = np.zeros((_BANDS, _N // 2))
    for i in range(_BANDS):
        for k in range(b[i], b[i + 1]):
            bank[i, k] = (k - b[i]) / (b[i + 1] - b[i])
        for k in range(b[i + 1], b[i + 2]):
            bank[i, k] = (b[i + 2] - k) / (b[i + 2] - b[i + 1])
    dct = np.sqrt(2 / _BANDS) * np.cos(np.pi * np.arange(1, _COEF + 1)[:, None] * (np.arange(_BANDS) + 0.5) / _BANDS)
    lift = 1 + _LIFT / 2 * np.sin(np.pi * np.arange(1, _COEF + 1) / _LIFT)
    return label, mu, inv, logdet, bank.T, (dct * lift[:, None]).T


def scores(x16: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per 10 ms: log-probability of each mouth shape, and loudness in dB relative to the loudest speech."""
    label, mu, inv, logdet, bank, dct = _model()
    hop = int(16000 * HOP)
    y = np.append(x16[:1], x16[1:] - 0.97 * x16[:-1]).astype(np.float64)
    y = np.pad(y, (_N // 2, _N // 2 + hop))
    fr = np.lib.stride_tricks.sliding_window_view(y, _N)[::hop][: max(1, x16.size // hop)]
    power = np.abs(np.fft.rfft(fr * np.hamming(_N), axis=1)[:, : _N // 2]) ** 2 / _N
    v = np.tanh(np.log10(power @ bank + 1e-10) @ dct)
    d = v[:, None, :] - mu[None]
    ll = -0.5 * np.einsum("tpi,pij,tpj->tp", d, inv, d) + 0.5 * logdet[None]
    best = np.full((v.shape[0], len(VISEMES)), -1e3)
    for k in range(len(VISEMES)):
        sel = label == k
        if sel.any():
            best[:, k] = ll[:, sel].max(axis=1)
    m = best.max(axis=1, keepdims=True)
    post = best - (m + np.log(np.exp(best - m).sum(axis=1, keepdims=True)))
    rms = dsp.frame_rms(np.pad(x16, (hop, hop)), hop * 3, hop)[: v.shape[0]]
    rms = np.pad(rms, (0, v.shape[0] - rms.size), mode="edge") if rms.size < v.shape[0] else rms
    level = 20 * np.log10(rms + 1e-7)
    level -= np.percentile(level, 95)
    return post, level


def align(us: list[Unit], x: np.ndarray, rate: int, whole: bool = True) -> np.ndarray:
    """Start time of every unit in seconds, plus the end as a last value. If not `whole`, the sound may end before the units do; only those that fit are returned."""
    x16 = dsp.resample(x, rate, 16000)
    post, level = scores(x16)
    t_n, n = post.shape[0], len(us)
    if t_n < n * 2:  # very fast or very short speech: spread evenly by expected length
        c = np.concatenate([[0.0], np.cumsum([u.length for u in us])])
        return c / c[-1] * x.size / rate
    quiet = np.clip((-30.0 - level) / 12.0, 0.0, 1.0)  # 1 = silence
    emit = np.clip(post, -7.0, 0.0) * 0.55
    voiced = np.array([u.length for u in us if u.viseme != SIL])
    speech_frames = max(1.0, float((quiet < 0.5).sum()))
    unit = speech_frames / max(1e-6, voiced.sum())
    cum = np.zeros((n, t_n + 1))
    expect = np.empty(n)
    for i, u in enumerate(us):
        if u.viseme == SIL:
            s = np.where(quiet > 0.5, 0.35, -2.2)
        else:
            s = emit[:, u.viseme] - quiet * (1.0 if u.viseme in (IX["PP"], IX["kk"], IX["DD"]) else 3.0)
        cum[i, 1:] = np.cumsum(s)
        expect[i] = max(2.0, u.length * unit)
    inf = -1e9
    best = np.full(t_n + 1, inf)
    best[0] = 0.0
    back = np.zeros((n, t_n + 1), np.int32)
    ends = np.full(n, inf)
    for i, u in enumerate(us):
        sil = u.viseme == SIL
        lo = 0 if sil else 2
        hi = min(t_n, int(max(expect[i] * 4, 14)) if not sil else max(80, t_n // 2))
        new = np.full(t_n + 1, inf)
        ds = np.arange(lo, hi + 1) if hi < 120 else np.unique(np.concatenate([np.arange(lo, 60), np.arange(60, hi + 1, 2)]))
        for d in ds:
            prior = 0.0 if sil else -((np.log(max(d, 1) / expect[i])) ** 2) / (2 * 0.45**2)
            cand = best[: t_n + 1 - d] + cum[i, d:] - cum[i, : t_n + 1 - d] + prior
            cur = new[d:]
            better = cand > cur
            cur[better] = cand[better]
            back[i, d:][better] = d
        best = new
        ends[i] = best[t_n]
    if not whole:
        n = int(np.argmax(ends)) + 1
    starts = np.empty(n + 1)
    t = t_n
    starts[n] = t
    for i in range(n - 1, -1, -1):
        t -= back[i, t]
        starts[i] = t
    if ends[n - 1] <= inf / 2 or starts[0] != 0:
        c = np.concatenate([[0.0], np.cumsum([u.length for u in us[:n]])])
        return c / c[-1] * x.size / rate
    return starts * HOP


def timeline(text: str, lang: str, audio: np.ndarray, rate: int, marks: list[tuple[int, float]] | None = None) -> list[list[float]]:
    """Mouth movements as [start in ms, mouth shape number, strength]. The last entry closes the mouth."""
    total = audio.size / rate
    us = units(text, lang)
    if marks:
        pos = np.array([m[0] for m in marks])
        at = np.array([m[1] for m in marks])
        starts = np.interp([u.char for u in us], pos, at, right=total)
        starts = np.concatenate([starts, [total]])
        # shapes that share a letter split its time by their expected length
        i = 0
        while i < len(us):
            j = i
            while j < len(us) and us[j].char == us[i].char:
                j += 1
            if j - i > 1:
                end = starts[j]
                w = np.cumsum([0.0] + [u.length for u in us[i:j]])
                starts[i:j] = starts[i] + (end - starts[i]) * w[:-1] / w[-1]
            i = j
    else:
        starts = align(us, audio, rate)
    out = [[round(float(s) * 1000), u.viseme, round(u.weight, 2)] for u, s in zip(us, starts[:-1], strict=True)]
    out.append([round(total * 1000), SIL, 0.0])
    return out


# ------------------------------------------------------------------ recordings of any length
_PART = 24.0  # seconds that are fitted at a time


def _by_ear(x: np.ndarray, rate: int, change: float = 1.8) -> list[list[float]]:
    """Mouth shapes from the sound alone: at every moment the likeliest one, without flickering between them."""
    if x.size < rate * 0.05:
        return []
    post, level = scores(dsp.resample(x, rate, 16000))
    quiet = np.clip((-30.0 - level) / 12.0, 0.0, 1.0)
    e = np.clip(post, -7.0, 0.0) * 0.55
    e[:, :SIL] -= quiet[:, None] * 3.0
    e[:, SIL] = np.where(quiet > 0.5, 0.35, -2.2)
    n, k = e.shape
    best, back = e[0].copy(), np.zeros((n, k), np.int16)
    for t in range(1, n):
        top = int(np.argmax(best))
        move = best[top] - change > best
        back[t] = np.where(move, top, np.arange(k))
        best = np.where(move, best[top] - change, best) + e[t]
    at = int(np.argmax(best))
    path = np.empty(n, np.int16)
    for t in range(n - 1, -1, -1):
        path[t] = at
        at = back[t, at]
    out = []
    edges = np.flatnonzero(np.diff(path)) + 1
    for a, b in zip([0, *edges], [*edges, n], strict=True):
        v = int(path[a])
        loud = float(np.clip((level[a:b].max() + 34) / 30, 0.45, 1.0))
        out.append([round(a * HOP * 1000), v, 0.0 if v == SIL else round(_WEIGHT[VISEMES[v]] * loud, 2)])
    return out


def _spoken(x: np.ndarray, rate: int) -> float:
    """Seconds in which something is heard."""
    hop = max(1, int(rate * 0.02))
    level = 20 * np.log10(np.sqrt((x[: x.size // hop * hop].reshape(-1, hop).astype(np.float64) ** 2).mean(1)) + 1e-7) if x.size >= hop else np.zeros(1)
    return float((level > np.percentile(level, 95) - 32).sum()) * 0.02


def listen(audio: np.ndarray, rate: int, text: str = "", lang: str = "en") -> list[list[float]]:
    """The mouth movements of a recording. With the words that are spoken they are far better than from the sound alone."""
    total = audio.size / rate
    us = units(text, lang) if text.strip() else []
    said = sum(u.viseme != SIL for u in us)
    if not said or not 0.03 < _spoken(audio, rate) / said < 0.24:  # no words, or far too few or too many of them for this sound
        return [*_by_ear(audio, rate), [round(total * 1000), SIL, 0.0]]
    out: list[list[float]] = []
    at, i = 0, 0
    while at < audio.size and i < len(us):
        part = audio[at : at + int(_PART * rate)]
        last = at + part.size >= audio.size
        some = us[i:] if last else us[i : i + int(_PART * 22)]  # nobody speaks more shapes in that time
        starts = align(some, part, rate, whole=last)
        n = len(starts) - 1
        if not last:  # what stands near the cut is fitted once more, together with what follows; the best place to go on is a pause
            keep = [j for j in range(1, n) if starts[j] < _PART * 0.85]
            pauses = [j for j in keep if some[j].viseme == SIL and starts[j] > _PART * 0.3]
            n = pauses[-1] if pauses else keep[-1] if keep else n
        t0 = at / rate
        out += [[round((t0 + float(s)) * 1000), u.viseme, round(u.weight, 2)] for u, s in zip(some[:n], starts[:n], strict=True)]
        i += n
        if last:
            break
        at += int(float(starts[n]) * rate)
    out.append([round(total * 1000), SIL, 0.0])
    return out
