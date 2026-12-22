"""Old recordings: take out hum, crackle and hiss, even out the tone, and find the clearest piece of speech.

For voices that exist only on shellac, tape or in radio archives. This is plain signal processing; nothing is added.
What a recording does not hold, such as high tones above its range, stays missing.
"""

from __future__ import annotations

import numpy as np

from . import dsp
from .vad import FRAME, RATE, SpeechDetector

Audio = np.ndarray
# Average spectrum of speech in third octaves (Byrne and others, 1994), in dB
_BANDS = np.array([100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250, 1600, 2000, 2500, 3150, 4000, 5000, 6300, 8000], np.float64)
_SPEECH = np.array([54.4, 57.7, 56.8, 60.2, 60.3, 59.0, 62.1, 62.1, 60.5, 56.8, 53.7, 53.0, 52.0, 48.7, 48.1, 46.8, 45.6, 44.5, 44.3, 43.7])


# ---------------------------------------------------------------- short-time spectra
def _spectra(x: Audio, n: int, hop: int) -> tuple[np.ndarray, np.ndarray]:
    w = np.sqrt(np.hanning(n + 1)[:n]).astype(np.float32)
    pad = np.concatenate([np.zeros(n, np.float32), x.astype(np.float32), np.zeros(n + hop, np.float32)])
    frames = np.lib.stride_tricks.sliding_window_view(pad, n)[::hop]
    return np.fft.rfft(frames * w, axis=1).astype(np.complex64), w


def _back(s: np.ndarray, w: np.ndarray, hop: int, size: int) -> Audio:
    n = w.size
    frames = np.fft.irfft(s, n, axis=1).astype(np.float32) * w
    out, norm = np.zeros(hop * (len(frames) - 1) + n, np.float32), np.zeros(hop * (len(frames) - 1) + n, np.float32)
    for i, f in enumerate(frames):
        out[i * hop : i * hop + n] += f
        norm[i * hop : i * hop + n] += w * w
    return (out / np.maximum(norm, 1e-3))[n : n + size]


# ---------------------------------------------------------------- 1. hum of the mains and of motors
def _hum(x: Audio, rate: int) -> float:
    """The mains frequency if its hum is in the recording, else 0."""
    n = min(x.size, rate * 20)
    if n < rate * 2:
        return 0.0
    seg = x[:n] * np.hanning(n)
    size = 1 << int(np.ceil(np.log2(n * 2)))
    p, step = np.abs(np.fft.rfft(seg, size)) ** 2, rate / size

    def height(f: float) -> float:  # dB above the surroundings
        near = p[int((f - 0.4) / step) : int((f + 0.4) / step) + 1].max()
        around = np.concatenate([p[int((f - 6) / step) : int((f - 2) / step)], p[int((f + 2) / step) : int((f + 6) / step)]])
        return 10 * float(np.log10((near + 1e-12) / (np.median(around) + 1e-12)))

    best = max(np.concatenate([np.arange(48.0, 52.01, 0.1), np.arange(58.0, 62.01, 0.1)]), key=lambda f: sum(min(40.0, height(f * k)) for k in (1, 2, 3, 4)))
    strong = sum(height(best * k) > 22 for k in (1, 2, 3, 4))
    return float(best) if strong >= 2 else 0.0


def _without_hum(x: Audio, rate: int, f0: float) -> Audio:
    """Fits the hum's sine waves in overlapping half-second windows and subtracts them."""
    n = int(rate * 0.5) // 2 * 2
    if x.size < n:
        return x
    t = np.arange(n) / rate
    tones = [f0 * k for k in range(1, 13) if f0 * k < rate / 2 - 50]
    b = np.concatenate([np.stack([np.sin(2 * np.pi * f * t), np.cos(2 * np.pi * f * t)]) for f in tones]).T
    w = np.hanning(n + 1)[:n]
    solve = np.linalg.pinv(b * w[:, None])
    y = np.concatenate([np.zeros(n // 2), x, np.zeros(n)])
    hum = np.zeros_like(y)
    for i in range(0, y.size - n, n // 2):
        hum[i : i + n] += w * (b @ (solve @ (y[i : i + n] * w)))
    return (y - hum)[n // 2 : n // 2 + x.size].astype(np.float32)


# ---------------------------------------------------------------- 2. clicks and crackle
def _prediction(x: np.ndarray, order: int) -> np.ndarray:
    """Coefficients a[0]=1 .. a[order] that predict each sample from the ones before it."""
    n = x.size
    s = np.fft.rfft(x * np.hanning(n), 2 * n)
    r = np.fft.irfft(np.abs(s) ** 2)[: order + 1].astype(np.float64)
    r[0] = r[0] * 1.0001 + 1e-9
    a, e = np.zeros(order + 1), r[0]
    a[0] = 1.0
    for i in range(1, order + 1):
        k = -(a[:i] @ r[i:0:-1]) / e
        a[: i + 1] += k * a[i::-1]
        e *= max(1e-6, 1 - k * k)
    return a


def _high(x: Audio, rate: int, above: float) -> Audio:
    s = np.fft.rfft(x)
    f = np.fft.rfftfreq(x.size, 1 / rate)
    return np.fft.irfft(s * np.clip((f - above * 0.9) / (above * 0.1), 0, 1), x.size).astype(np.float32)


def _clicks(x: Audio, rate: int, top: float) -> list[tuple[int, int]]:
    """Short bursts that stand out where the voice itself has nothing: above its highest tones."""
    cut = float(np.clip(top, 4000, 8000))
    found = _bursts(np.abs(np.concatenate([[0, 0], np.diff(x, 2)]).astype(np.float32)), rate, 11.0)
    if rate / 2 > cut + 1500:
        found += _bursts(np.abs(_high(x, rate, cut)), rate, 6.0)
    out: list[tuple[int, int]] = []
    for a, b in sorted(found):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out


def _bursts(e: np.ndarray, rate: int, k: float) -> list[tuple[int, int]]:
    m = max(8, rate // 100)
    count = -(-e.size // m)
    level = np.median(np.pad(e, (0, count * m - e.size)).reshape(count, m), axis=1)
    wide = np.pad(level, 3, mode="edge")
    level = np.median(np.lib.stride_tricks.sliding_window_view(wide, 7), axis=1)
    floor = np.repeat(np.maximum(level, 1e-5), m)[: e.size]
    hit = np.flatnonzero(e > k * floor)
    if hit.size == 0:
        return []
    gap, edge, longest = int(rate * 0.0006), max(2, int(rate * 0.0004)), int(rate * 0.004)
    starts = np.concatenate([[0], np.flatnonzero(np.diff(hit) > gap) + 1])
    ends = np.concatenate([starts[1:], [hit.size]])
    ms, out = int(rate * 0.001), []
    for i, j in zip(starts, ends, strict=True):
        a, b = int(hit[i]) - edge, int(hit[j - 1]) + edge + 1
        if b - a > longest or a <= 64 or b >= e.size - 64:
            continue
        # the voice's own pulses come one after another, at least four in 50 ms; clicks come alone or in twos and threes
        lo, hi = max(0, a - 25 * ms), min(e.size, b + 25 * ms)
        around = np.concatenate([e[lo : max(lo, a - ms)], e[min(hi, b + ms) : hi]])
        peaks = np.sort(around[: around.size // ms * ms].reshape(-1, ms).max(1)) if around.size >= 8 * ms else np.zeros(4)
        if e[a:b].max() > 2.2 * peaks[-4]:
            out.append((a, b))
    return out


def _bridge(x: Audio, runs: list[tuple[int, int]], order: int = 24) -> Audio:
    """Replaces each click by what its surroundings predict (Janssen's method)."""
    y = x.astype(np.float64).copy()
    for a, b in runs:
        lo, hi = max(0, a - 480), min(y.size, b + 480)
        seg = y[lo:hi].copy()
        i, j = a - lo, b - lo
        seg[i:j] = np.interp(np.arange(i, j), [i - 1, j], [seg[i - 1], seg[j]])
        for _ in range(2):
            c = _prediction(seg, order)
            rows = min(seg.size, j + order) - i
            m = np.zeros((rows, seg.size))
            for r in range(rows):
                q = i + r
                lead = min(order, q)
                m[r, q - lead : q + 1] = c[lead::-1]
            known = np.concatenate([np.arange(i), np.arange(j, seg.size)])
            seg[i:j] = np.linalg.lstsq(m[:, i:j], -m[:, known] @ seg[known], rcond=None)[0]
        y[a:b] = seg[i:j]
    return y.astype(np.float32)


# ---------------------------------------------------------------- 3. hiss
def _e1(v: np.ndarray) -> np.ndarray:
    """Exponential integral, Abramowitz and Stegun 5.1.53 and 5.1.54."""
    v = np.maximum(v, 1e-6)
    small = -np.log(v) - 0.57721566 + v * (0.99999193 + v * (-0.24991055 + v * (0.05519968 + v * (-0.00976004 + v * 0.00107857))))
    large = np.exp(-np.minimum(v, 60)) / v * (v * v + 2.334733 * v + 0.250621) / (v * v + 3.330657 * v + 1.681534)
    return np.where(v < 1, small, large)


def _noise(p: np.ndarray, per_second: float) -> np.ndarray:
    """The power of the noise in every tone, from the quietest moments of the surrounding three seconds."""
    smooth = np.empty_like(p)
    acc = p[: max(1, int(per_second * 0.1))].mean(0)
    for i, row in enumerate(p):
        acc = 0.75 * acc + 0.25 * row
        smooth[i] = acc
    half, step = max(4, int(per_second * 1.5)), max(1, int(per_second * 0.25))
    at = np.arange(0, len(p), step)
    low = np.stack([np.percentile(smooth[max(0, i - half) : i + half], 12, axis=0) for i in at]) * 1.5
    whole = np.percentile(smooth, 10, axis=0) * 1.5
    low = np.minimum(low, whole * 6)
    k = np.minimum(np.arange(len(p)) / step, len(at) - 1)
    i = np.floor(k).astype(int)
    j, f = np.minimum(i + 1, len(at) - 1), (k - i)[:, None]
    return low[i] * (1 - f) + low[j] * f


def _without_hiss(x: Audio, rate: int, amount: float) -> Audio:
    """Ephraim and Malah's log-spectral estimator with decision-directed smoothing."""
    n = int(rate * 0.032) // 4 * 4
    hop = n // 4
    s, w = _spectra(x, n, hop)
    p = (np.abs(s) ** 2).astype(np.float32) + 1e-12
    noise = _noise(p, rate / hop).astype(np.float32) + 1e-12
    floor = 10 ** (-(6 + 18 * amount) / 20)
    gains = np.empty_like(p)
    clean = noise[0] * 0.0
    for i in range(len(p)):
        post = np.minimum(p[i] / noise[i], 1e3)
        prior = np.maximum(0.97 * clean / noise[i] + 0.03 * np.maximum(post - 1, 0), 10 ** -2.5)
        share = prior / (1 + prior)
        g = share * np.exp(0.5 * _e1(share * post))
        g = np.clip(g, floor, 1.0)
        clean = g * g * p[i]
        gains[i] = g
    gains[:, 1:-1] = (gains[:, :-2] + 2 * gains[:, 1:-1] + gains[:, 2:]) / 4
    return _back(s * gains, w, hop, x.size)


# ---------------------------------------------------------------- 4. tone, and what is in the recording
def _third_octaves(x: Audio, rate: int, mask: np.ndarray | None = None) -> np.ndarray:
    n = int(rate * 0.064) // 4 * 4
    s, _ = _spectra(x, n, n // 2)
    p = (np.abs(s) ** 2)[2:-2]
    loud = p.sum(1)
    p = p[loud > np.percentile(loud, 60)] if mask is None else p
    p = p.mean(0) if len(p) else np.full(n // 2 + 1, 1e-9)
    f = np.fft.rfftfreq(n, 1 / rate)
    return np.array([10 * np.log10(p[(f >= b / 1.122) & (f < b * 1.122)].mean() + 1e-12) if b * 1.122 < rate / 2 else -120.0 for b in _BANDS])


def highest_tone(x: Audio, rate: int) -> float:
    """Up to which frequency the voice rises above the noise."""
    n = int(rate * 0.032) // 4 * 4
    if x.size < n * 16:
        return rate / 2
    p = np.abs(np.fft.rfft(np.lib.stride_tricks.sliding_window_view(x, n)[:: n // 2] * np.blackman(n), axis=1)) ** 2
    loud = p.sum(1)
    # not the mean: a click reaches up to the highest tones, but only for a moment
    voice, quiet = np.percentile(p[loud >= np.percentile(loud, 65)], 40, axis=0), np.percentile(p[loud <= np.percentile(loud, 25)], 40, axis=0) + 1e-12
    f = np.fft.rfftfreq(n, 1 / rate)
    width = max(1, int(250 / f[1]))
    box = np.ones(width) / width
    rise = 10 * np.log10(np.convolve(voice, box, "same") / np.convolve(quiet, box, "same"))
    level = 10 * np.log10(np.convolve(voice, box, "same") + 1e-12)
    good = np.flatnonzero((rise > 6) & (level > level.max() - 50) & (f > 300))
    return float(f[good[-1]]) if good.size else 4000.0


def _even_tone(x: Audio, rate: int, top: float, amount: float) -> Audio:
    """Old microphones and horns colour the voice; move its average spectrum part of the way to ordinary speech."""
    has = _third_octaves(x, rate)
    use = (_BANDS >= 125) & (_BANDS < min(top, rate / 2) * 0.9) & (has > has.max() - 50)
    if use.sum() < 6:
        return x
    middle = use & (_BANDS >= 315) & (_BANDS <= 3150)
    want = _SPEECH - has
    want -= want[middle].mean()
    gain = np.where(use, np.clip(want, -10, 10), 0.0) * 0.7 * amount
    gain = np.convolve(np.pad(gain, 1, mode="edge"), [0.25, 0.5, 0.25], "valid")
    f = np.fft.rfftfreq(x.size, 1 / rate)
    db = np.interp(np.log(np.maximum(f, 20)), np.log(_BANDS), gain, left=0.0, right=0.0)
    return np.fft.irfft(np.fft.rfft(x) * 10 ** (db / 20), x.size).astype(np.float32)


def restore(x: Audio, rate: int, amount: float = 0.7) -> Audio:
    """`amount` 0 leaves the recording as it is, 1 cleans as strongly as speech allows."""
    amount = float(np.clip(amount, 0, 1))
    if amount <= 0.01 or x.size < rate // 2:
        return x.astype(np.float32)
    if rate > 48000:
        x, rate_in, rate = dsp.resample(x, rate, 48000), rate, 48000
    else:
        rate_in = rate
    f = np.fft.rfftfreq(x.size, 1 / rate)
    x = np.fft.irfft(np.fft.rfft(x - x.mean()) * np.clip((f - 45) / 30, 0, 1), x.size).astype(np.float32)
    top = highest_tone(x, rate)
    if hum := _hum(x, rate):
        x = _without_hum(x, rate, hum)
    runs = _clicks(x, rate, top)
    if 0 < len(runs) < 60 * x.size / rate:
        x = _bridge(x, runs)
    x = _without_hiss(x, rate, amount)
    x = _even_tone(x, rate, top, amount)
    return (dsp.resample(x, rate, rate_in) if rate_in != rate else x).astype(np.float32)


# ---------------------------------------------------------------- 5. the best piece
def _speech(x: Audio, rate: int) -> np.ndarray:
    """Probability of speech for every 32 ms."""
    y = dsp.match_loudness(dsp.resample(x, rate, RATE), -20)
    return np.array([p for _, p in SpeechDetector().push(np.concatenate([y, np.zeros(FRAME, np.float32)]))])


def describe(x: Audio, rate: int, shortest: float = 8.0, longest: float = 20.0) -> dict:
    """What the recording is like, and the clearest stretch of speech in it, from pause to pause."""
    seconds = x.size / rate
    p = _speech(x, rate)
    hop = FRAME / RATE
    level = 20 * np.log10(dsp.frame_rms(x, int(rate * hop), int(rate * hop))[: len(p)] + 1e-6)
    p = p[: len(level)]
    talk = p > 0.5
    noise = float(np.percentile(level[~talk], 30)) if (~talk).sum() > 8 else float(np.percentile(level, 5))
    voice = float(np.percentile(level[talk], 60)) if talk.any() else float(level.max())
    out = {"seconds": round(seconds, 1), "speech_seconds": round(float(talk.sum() * hop), 1), "snr_db": round(voice - noise, 1), "top_hz": round(highest_tone(x, rate), -2),
           "start": 0.0, "end": round(min(seconds, longest), 2)}
    out["amount"] = round(float(np.clip((40 - out["snr_db"]) / 25, 0, 1)), 1)
    if not talk.any() or seconds <= shortest:
        return out
    quiet = np.convolve(~talk, np.ones(5), "same") >= 5  # pauses of 160 ms and more
    cuts = [0, *[(a + b) // 2 for a, b in _runs(quiet)], len(p)]
    cum = np.concatenate([[0], np.cumsum(talk)])
    lev = np.concatenate([[0.0], np.cumsum(np.where(talk, level, 0.0))])
    best, where = -1e9, (0, len(p))
    for i, a in enumerate(cuts):
        for b in cuts[i + 1 :]:
            s = (b - a) * hop
            if s < shortest:
                continue
            if s > longest:
                break
            n = cum[b] - cum[a]
            if n * hop < 4:
                continue
            score = float((lev[b] - lev[a]) / n - noise) + 14 * n / (b - a) + 0.25 * min(s, 15)
            if score > best:
                best, where = score, (a, b)
    if best > -1e9:
        out.update(start=round(where[0] * hop, 2), end=round(min(seconds, where[1] * hop), 2))
    return out


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    d = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    return list(zip(np.flatnonzero(d == 1).tolist(), np.flatnonzero(d == -1).tolist(), strict=True))


def piece(x: Audio, rate: int, start: float, end: float, amount: float) -> Audio:
    """The chosen stretch, cleaned with some of its surroundings so that the noise is known."""
    a, b = max(0, int(start * rate)), min(x.size, int(end * rate))
    if b - a < rate // 2:
        raise ValueError("Choose at least half a second.")
    lo, hi = max(0, a - 4 * rate), min(x.size, b + 4 * rate)
    return restore(x[lo:hi], rate, amount)[a - lo : b - lo]
