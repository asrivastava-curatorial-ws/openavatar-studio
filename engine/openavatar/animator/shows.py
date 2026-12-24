"""Shows: movements with sound that can be played again at any time. One folder for each: show.json, motion.bin and, if there is sound, sound.wav.

motion.bin holds fifty lines a second, each with one 16-bit number for every movement (hundredths; the names stand in show.json).
"""

from __future__ import annotations

import io
import json
import logging
import re
import shutil
import time
import wave
import zipfile
from pathlib import Path
from typing import Any

import numpy as np

from ..db import new_id
from ..paths import atomic_write
from .rig import MOUTH
from .signals import INDEX, REST, SIGNALS

log = logging.getLogger("openavatar.shows")
RATE = 50
FORMAT = 1
ENDING = ".oas"
LONGEST = 30 * 60  # seconds
MAX_SOUND = 200_000_000
NAMES = [s.id for s in SIGNALS]
_ID = re.compile(r"[\w\-]{1,40}")
AHEAD = [INDEX[k] for k in (*MOUTH, "voice")]
TEST = "test"  # tones with an opening jaw, for adjusting lips and sound to each other


class BadShow(ValueError):
    """The message is shown to the user."""


def _text(v: Any, n: int) -> str:
    return re.sub(r"[\x00-\x1f]+", " ", str(v or ""))[:n].strip()


def check(d: Any) -> dict:
    d = d if isinstance(d, dict) else {}
    num = lambda k, lo, hi, other: min(hi, max(lo, float(d[k]))) if isinstance(d.get(k), int | float) and d[k] == d[k] else other  # noqa: E731
    return {"openavatar_show": FORMAT, "id": d["id"] if isinstance(d.get("id"), str) and _ID.fullmatch(d["id"]) else new_id(), "name": _text(d.get("name"), 80) or "Show", "made": d.get("made") if d.get("made") in ("live", "sound", "camera", "hand") else "hand",
            "text": _text(d.get("text"), 6000), "lang": d.get("lang") if d.get("lang") in ("en", "hi", "kn", "as") else "en", "seconds": round(num("seconds", 0, LONGEST, 0), 2), "sound": bool(d.get("sound")), "volume": round(num("volume", 0, 2, 1), 2), "updated": round(num("updated", 0, 1e11, 0), 3)}


class Playing:
    """A show that is being played, as a source of movement for the drive."""

    def __init__(self, show: dict, motion: np.ndarray, began: float, lead: float):
        self.show, self.motion, self.began, self.lead = show, motion, began, lead / 1000
        self.length = len(motion) / RATE

    def fresh(self, now: float) -> bool:
        return self.began - 1.0 <= now < self.began + self.length + 0.05

    def at(self, when: float) -> list[float]:
        """As with a display: a moment holds the mouth that is heard `lead` later."""
        x = min(len(self.motion) - 1.0, max(0.0, (when - self.began + self.lead) * RATE))
        i = int(x)
        a = self.motion[i]
        b = self.motion[min(i + 1, len(self.motion) - 1)]
        return ((a + (b - a) * (x - i)) / 100).tolist()

    @property
    def position(self) -> float:
        return max(0.0, time.monotonic() - self.began)


class Shows:
    def __init__(self, folder: Path):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)

    def _dir(self, sid: str) -> Path:
        if not _ID.fullmatch(sid):
            raise BadShow("This show does not exist.")
        if sid == TEST:
            d = self.folder / ".test"
            if not (d / "sound.wav").is_file():
                d.mkdir(exist_ok=True)
                motion, sound = _test()
                (d / "motion.bin").write_bytes(motion)
                (d / "show.json").write_text(json.dumps({**check({"id": TEST, "name": "Lips and sound", "seconds": len(motion) / 2 / len(NAMES) / RATE}), "names": NAMES}))
                atomic_write(d / "sound.wav", sound)
            return d
        return self.folder / sid

    def all(self) -> list[dict]:
        out = []
        for f in self.folder.glob("*/show.json"):
            if f.parent.name.startswith("."):
                continue
            try:
                out.append(self.get(f.parent.name))
            except (BadShow, ValueError, OSError) as e:
                log.warning("the show %s cannot be read: %s", f.parent.name, e)
        return sorted(out, key=lambda x: x["name"].lower())

    def get(self, sid: str) -> dict:
        try:
            d = json.loads((self._dir(sid) / "show.json").read_text("utf-8"))
        except FileNotFoundError:
            raise BadShow("This show does not exist.") from None
        return {**check(d), "id": sid, "sound": (self._dir(sid) / "sound.wav").is_file()}

    def save(self, d: dict) -> dict:
        out = check({**d, "updated": time.time()})
        self._dir(out["id"]).mkdir(exist_ok=True)
        atomic_write(self._dir(out["id"]) / "show.json", json.dumps({**out, "names": NAMES}, ensure_ascii=False, indent=1))
        return self.get(out["id"])

    def motion(self, sid: str) -> np.ndarray:
        """The movements in our own order, whatever version has written them."""
        folder = self._dir(sid)
        try:
            names = json.loads((folder / "show.json").read_text("utf-8")).get("names") or NAMES
            raw = np.frombuffer((folder / "motion.bin").read_bytes(), "<i2")
        except (OSError, ValueError):
            raise BadShow("The movements of this show cannot be read.") from None
        m = raw[: len(raw) // len(names) * len(names)].reshape(-1, len(names)).astype(np.float32)
        if names == NAMES:
            return m
        out = np.tile(np.array(REST, np.float32) * 100, (len(m), 1))
        for i, n in enumerate(names):
            if n in INDEX:
                out[:, INDEX[n]] = m[:, i]
        return out

    def put_motion(self, sid: str, raw: bytes) -> dict:
        show = self.get(sid)
        n = len(NAMES) * 2
        if not raw or len(raw) % n or len(raw) // n > LONGEST * RATE:
            raise BadShow("These movements do not have the right form.")
        atomic_write(self._dir(sid) / "motion.bin", raw)
        return self.save({**show, "seconds": len(raw) / n / RATE})

    def sound(self, sid: str) -> Path:
        f = self._dir(sid) / "sound.wav"
        if not f.is_file():
            raise BadShow("This show has no sound.")
        return f

    def put_sound(self, sid: str, raw: bytes) -> None:
        show = self.get(sid)
        if raw:
            read_wav(raw)
            atomic_write(self._dir(sid) / "sound.wav", raw)
        else:
            (self._dir(sid) / "sound.wav").unlink(missing_ok=True)
        self.save(show)

    def delete(self, sid: str) -> None:
        shutil.rmtree(self._dir(sid), ignore_errors=True)

    # ------------------------------------------------------------ files
    def pack(self, sid: str) -> bytes:
        self.get(sid)
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for f in ("show.json", "motion.bin", "sound.wav"):
                if (self._dir(sid) / f).is_file():
                    z.write(self._dir(sid) / f, f)
        return out.getvalue()

    def take(self, raw: bytes) -> dict:
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                sizes = {i.filename: i.file_size for i in z.infolist()}
                if not {"show.json", "motion.bin"} <= set(sizes) or sizes["show.json"] > 200_000 or sizes["motion.bin"] > LONGEST * RATE * 400 or sizes.get("sound.wav", 0) > MAX_SOUND:
                    raise BadShow("This is not a show file.")
                d, motion, sound = json.loads(z.read("show.json")), z.read("motion.bin"), z.read("sound.wav") if "sound.wav" in sizes else b""
        except (zipfile.BadZipFile, ValueError, KeyError, UnicodeDecodeError):
            raise BadShow("This is not a show file.") from None
        if not isinstance(d, dict) or d.get("openavatar_show") != FORMAT:
            raise BadShow("This show was made with a newer version of the Animator. Please update this one." if isinstance(d, dict) and d.get("openavatar_show") else "This is not a show file.")
        names = d.get("names") if isinstance(d.get("names"), list) and all(isinstance(n, str) for n in d["names"]) and d["names"] else NAMES
        if not motion or len(motion) % (2 * len(names)):
            raise BadShow("This show file is damaged.")
        if sound:
            read_wav(sound)
        new = check({**d, "id": new_id()})
        folder = self._dir(new["id"])
        folder.mkdir()
        (folder / "motion.bin").write_bytes(motion)
        if sound:
            (folder / "sound.wav").write_bytes(sound)
        atomic_write(folder / "show.json", json.dumps({**new, "names": names}, ensure_ascii=False, indent=1))
        m = self.motion(new["id"])  # from now on in our own order
        return self.put_motion(self.save(new)["id"], m.astype("<i2").tobytes())


def _test() -> tuple[bytes, bytes]:
    """Eight tones, one each second; the jaw is open for exactly as long as each of them is heard."""
    n, rate = 8, 24000
    t = np.arange((n + 1) * RATE) / RATE
    k = np.clip((0.4 - np.abs((t % 1) - 0.7)) / 0.06 - 4.0, 0, 1) * (t < n)  # half open at 0.57 and 0.83 of each second
    m = np.tile(np.array(REST, np.float32), (len(t), 1))
    m[:, INDEX["jaw"]] = k
    m[:, INDEX["speaking"]] = m[:, INDEX["voice"]] = k
    s = np.arange((n + 1) * rate) / rate
    x = np.clip((0.4 - np.abs((s % 1) - 0.7)) / 0.02 - 13.0, 0, 1) * (s < n)
    x *= 0.35 * np.sin(2 * np.pi * 392 * s) + 0.12 * np.sin(2 * np.pi * 784 * s)
    return np.round(m * 100).astype("<i2").tobytes(), write_wav(x * 32767, rate)


def read_wav(raw: bytes) -> tuple[np.ndarray, int]:
    """One channel, 16 bit."""
    if len(raw) > MAX_SOUND:
        raise BadShow("This recording is too long.")
    try:
        with wave.open(io.BytesIO(raw)) as w:
            if w.getsampwidth() != 2 or w.getnchannels() != 1 or not 8000 <= w.getframerate() <= 96000:
                raise BadShow("The sound must have one channel with 16 bits.")
            return np.frombuffer(w.readframes(w.getnframes()), "<i2"), w.getframerate()
    except (wave.Error, EOFError) as e:
        raise BadShow("This sound cannot be read.") from e


def write_wav(x: np.ndarray, rate: int) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(x.astype("<i2").tobytes())
    return out.getvalue()


class Recorder:
    """Keeps what the avatar does and says, as it arrives from its display."""

    def __init__(self, lead: float):
        self.lead, self.began = lead / 1000, time.monotonic()
        self.t: list[float] = []
        self.v: list[list[float]] = []
        self.speech: dict[int, tuple[np.ndarray, int, str]] = {}
        self.heard: dict[int, float] = {}
        self.lang = "en"

    def __call__(self, what: str, x: Any) -> None:
        if what == "motion":
            if len(self.t) < LONGEST * RATE and (not self.t or x[0] > self.t[-1]):
                self.t.append(x[0])
                self.v.append(x[1])
        elif what == "speech":
            n = int.from_bytes(x[:4], "little")
            head = json.loads(x[4 : 4 + n])
            self.speech[int(head["id"])] = (np.frombuffer(x[4 + n :], "<i2"), int(head["rate"]), head.get("text", ""))
            self.lang = head.get("lang", self.lang)
        elif what == "played" and x.get("state") == "start" and isinstance(x.get("at"), int | float):
            self.heard[int(x["id"])] = float(x["at"])

    @property
    def seconds(self) -> float:
        return self.t[-1] - self.t[0] if len(self.t) > 1 else 0.0

    def finish(self) -> tuple[np.ndarray, bytes, str]:
        """Movements in even steps, the sound that belongs to them, and the words."""
        if self.seconds < 0.5:
            raise BadShow("Nothing has arrived from the avatar. Is its display open?")
        t0, n = self.t[0], int(self.seconds * RATE) + 1
        t, v = np.array(self.t) - t0, np.array(self.v, np.float32)
        even = np.arange(n) / RATE
        out = np.stack([np.interp(even - (self.lead if i in AHEAD else 0.0), t, v[:, i]) for i in range(v.shape[1])], 1)  # the mouth came ahead of the sound: back to its place
        rate, sound, words = 24000, b"", []
        said = sorted((at - t0, k) for k, at in self.heard.items() if k in self.speech and at - t0 < even[-1])
        if said:
            x = np.zeros(int((n / RATE) * rate), np.int32)
            for at, k in said:
                pcm, r, text = self.speech[k]
                if r != rate and len(pcm):
                    pcm = np.interp(np.arange(int(len(pcm) * rate / r)) * r / rate, np.arange(len(pcm)), pcm)
                a = int(at * rate)
                part = pcm[max(0, -a) : max(0, len(x) - a)]
                x[max(0, a) : max(0, a) + len(part)] += part.astype(np.int32)
                words.append(text)
            sound = write_wav(np.clip(x, -32768, 32767), rate)
        return np.clip(np.round(out * 100), -32768, 32767).astype("<i2"), sound, " ".join(w for w in words if w)
