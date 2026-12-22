"""One visitor phrase, from the first sound to the finished sentence."""

from __future__ import annotations

import asyncio
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import Executor

import numpy as np

from .. import languages
from ..audio.vad import turn_complete
from ..stt.engines import SttEngine

FRAME_MS = 32
# Languages for which Smart Turn has proved reliable; for the others the wording decides.
INTONATION = ("en", "hi")


class Ear:
    """Feeds audio to the recogniser in the background, so that listening never waits for decoding."""

    def __init__(self, engine: SttEngine, lang: str, pool: Executor, on_partial: Callable[[str], None] = lambda _t: None):
        self.lang, self._engine, self._pool, self._on_partial = lang, engine, pool, on_partial
        self._stream = engine.stream(lang)
        self._closed_text = ""  # finished parts, when the visitor paused and went on
        self._waiting: list[np.ndarray] = []
        self._pause: deque[np.ndarray] = deque(maxlen=10)
        self._all: list[np.ndarray] = []
        self._size = 0
        self._wake = asyncio.Event()
        self._lock = asyncio.Lock()
        self._used_up = False
        self.partial = ""
        self.voiced = 0  # frames with speech
        self.quiet = 0  # frames of silence at the end
        self.begun = self.last_voice = time.monotonic()
        self._task = asyncio.create_task(self._run(), name="ear")

    def feed(self, frame: np.ndarray, probability: float) -> None:
        self._all.append(frame)
        if self._used_up and probability < 0.5:  # silence after a closed part: keep a little, decode nothing
            self._pause.append(frame)
        else:
            self._waiting += [*self._pause, frame]
            self._pause.clear()
        self._size += frame.size
        if probability >= 0.5:
            self.voiced += 1
            self.quiet = 0
            self.last_voice = time.monotonic()
        elif probability < 0.35:
            self.quiet += 1
        self._wake.set()

    @property
    def seconds(self) -> float:
        return self._size / 16000

    def recording(self, seconds: float = 8.0) -> np.ndarray:
        return np.concatenate(self._all)[-int(seconds * 16000) :] if self._all else np.zeros(0, np.float32)

    def _decode(self, frames: list[np.ndarray], final: bool) -> str:
        """Runs in the pool."""
        if self._used_up and frames:
            self._stream, self._used_up = self._engine.stream(self.lang), False
        for f in frames:
            self._stream.feed(f)
        if final and not self._used_up:
            if self._engine.live:
                self._stream.heard_silence = self.quiet * FRAME_MS / 1000  # type: ignore[attr-defined]
            text = self._stream.text(final=True)
            if self._engine.live:  # a streaming recogniser is used up once it has been closed
                self._closed_text, self._used_up = join(self._closed_text, text), True
                return self._closed_text
            return text
        if self._used_up:
            return self._closed_text
        return join(self._closed_text, self._stream.text()) if self._engine.live else self.partial

    async def _step(self, final: bool = False) -> str:
        async with self._lock:
            frames, self._waiting = self._waiting, []
            text = await asyncio.get_running_loop().run_in_executor(self._pool, self._decode, frames, final)
        if text != self.partial:
            self.partial = text
            self._on_partial(text)
        return text

    async def _run(self) -> None:
        while True:
            await self._wake.wait()
            self._wake.clear()
            if self._engine.live and len(self._waiting) >= 3:
                await self._step()
            await asyncio.sleep(0.06)

    async def settle(self) -> str:
        """Everything said so far, including the last word."""
        return await self._step(final=True)

    async def close(self) -> None:
        self._task.cancel()
        await asyncio.gather(self._task, return_exceptions=True)


def join(a: str, b: str) -> str:
    if not a or not b:
        return a or b
    # The recogniser closes every part with a full stop and a capital letter; undo that inside one sentence.
    if a[-1] in ".।":
        a = a[:-1]
        if len(b) > 1 and b[0].isupper() and b[1].islower() and b.split()[0] not in ("I", "I'm"):
            b = b[0].lower() + b[1:]
    return f"{a} {b}"


def finished(text: str, lang: str, audio: np.ndarray | None) -> float:
    """0..1: has the visitor finished the question? Wording first, intonation where it can be trusted."""
    wording = languages.sounds_finished(text, languages.get(lang))
    if audio is None or lang not in INTONATION or audio.size < 8000:
        return wording
    tone = turn_complete(audio)
    if wording <= 0.2:  # "how heavy is the ..." is unfinished whatever the melody says
        return min(0.3, wording + tone * 0.15)
    if wording >= 0.9 and tone >= 0.3:
        return max(0.85, tone)
    return 0.55 * tone + 0.45 * wording


def patience(p: float, pace: float = 1.0) -> float:
    """Seconds of silence to wait before answering, given how finished the question sounds."""
    points = ((0.0, 1.15), (0.25, 0.95), (0.5, 0.62), (0.8, 0.36), (1.0, 0.3))
    for (a, x), (b, y) in zip(points, points[1:], strict=False):
        if p <= b:
            return (x + (y - x) * (p - a) / (b - a)) * pace
    return points[-1][1] * pace
