"""A live conversation at one display: hearing, deciding when to answer, answering, and being interrupted.

To keep the delay short, the answer is drafted as soon as the visitor pauses, before it is certain that they have
finished. If they go on speaking, the draft is thrown away; if not, its first sentence is already waiting.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections import deque
from collections.abc import AsyncIterator
from concurrent.futures import Executor
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

import numpy as np

from .. import languages
from ..audio import dsp
from ..audio.vad import SpeechDetector
from ..db import new_id
from ..knowledge.store import Found, Hit
from ..llm import prompts
from ..llm.providers import ModelError, Usage
from ..tts.hub import OUT_RATE, Utterance
from . import gestures, manners
from .guard import AT_ONCE, CARE, DECLINE, REST, Declined, Guard, Verdict, phrase_for
from .hearing import FRAME_MS, Ear, finished, join, patience
from .segment import Segmenter, split

if TYPE_CHECKING:
    from ..core import Core

log = logging.getLogger("openavatar.session")

SOFT_END = 7  # frames of silence (about 220 ms) before a draft is started
PREROLL = 14  # frames kept from before the first detected sound
LONGEST = 30.0  # seconds; then the question is taken as it is


class Client(Protocol):
    async def send(self, message: dict) -> None: ...
    async def send_speech(self, header: dict, pcm: bytes) -> None: ...


@dataclass
class Piece:
    id: int
    text: str
    ms: int
    sent: float
    started: float = 0.0
    ended: float = 0.0


@dataclass
class Draft:
    """An answer in the making. Nothing of it reaches the visitor until it is committed."""

    heard: str
    lang: str
    voice_end: float  # when the visitor stopped speaking
    question: str = ""
    outcome: str = "answered"
    text: str = ""
    hits: list[Hit] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)
    ready: asyncio.Queue = field(default_factory=asyncio.Queue)  # Utterance+cues, or None at the end
    task: asyncio.Task | None = None
    turn: str = field(default_factory=new_id)

    def cancel(self) -> None:
        if self.task:
            self.task.cancel()


class Session:
    def __init__(self, core: Core, stage: dict, avatar: dict, client: Client, hear_pool: Executor, speak_pool: Executor):
        self.core, self.stage, self.avatar, self.client = core, stage, avatar, client
        self._hear_pool, self._speak_pool = hear_pool, speak_pool
        self.langs: list[str] = [c for c in avatar["languages"] if c in languages.LANGUAGES] or ["en"]
        self.lang = avatar["default_language"] if avatar["default_language"] in self.langs else self.langs[0]
        self.state = "idle"
        self.listening = False
        self.awake = False  # a visitor is here
        self._vad = SpeechDetector()
        self._pre: deque[tuple[np.ndarray, float]] = deque(maxlen=PREROLL)
        self._run = 0
        self._ear: Ear | None = None
        self._barge = False  # sound heard while the avatar speaks; not yet known to be a visitor
        self._checked_at = 0  # voiced frames at the last check
        self._carry = ""  # the first half of a question whose second half came after we thought it was over
        self._ducked = False
        self._echo_until = 0.0  # the microphone was caught hearing the avatar itself
        self._said: deque[tuple[str, float]] = deque(maxlen=12)  # what was spoken lately, and when it ended
        self._closing: asyncio.Task | None = None
        self._checking: asyncio.Task | None = None
        self._draft: Draft | None = None
        self._active: Draft | None = None
        self._pump_task: asyncio.Task | None = None
        self._pieces: dict[int, Piece] = {}
        self._next_piece = 1
        self._history: list[tuple[str, str]] = []
        self._conversation: str | None = None
        self._last_activity = time.monotonic()
        self._misheard = 0
        self._guard = Guard(avatar)
        self._blocked = 0  # questions stopped in a row
        self._rest_until = 0.0  # after too many of them the avatar takes a break
        self.asleep = False  # outside the opening hours
        self._primed: tuple[int, ...] = ()
        self._primed_hits: list[Hit] = []
        self._prime_task: asyncio.Task | None = None
        self._idle_task = asyncio.create_task(self._idle(), name="idle")
        self._tasks: set[asyncio.Task] = set()
        self._closed = False

    # ---------------------------------------------------------------- small helpers
    @property
    def _gender(self) -> str:
        return self.avatar["look"].get("gender", "F")

    @property
    def resting(self) -> bool:
        return time.monotonic() < self._rest_until

    @property
    def speaking(self) -> bool:
        now = time.monotonic()
        return self._active is not None or any(not p.ended and now < (p.started or p.sent) + p.ms / 1000 + 1.0 for p in self._pieces.values())

    def _spawn(self, coro) -> asyncio.Task:
        t = asyncio.create_task(coro)
        self._tasks.add(t)
        t.add_done_callback(self._done)
        return t

    def _done(self, t: asyncio.Task) -> None:
        self._tasks.discard(t)
        if not t.cancelled() and (e := t.exception()):
            log.error("conversation task failed", exc_info=e)

    async def _tell(self, message: dict) -> None:
        if not self._closed:
            with contextlib.suppress(Exception):  # a closed window is noticed by the connection itself
                await self.client.send(message)

    async def _set(self, state: str) -> None:
        if state != self.state:
            self.state = state
            await self._tell({"type": "state", "state": state})

    def _phrase(self, key: str) -> str:
        return manners.line(self.avatar, self.lang, key)

    def _collections(self) -> list[str]:
        return list(self.avatar["answers"].get("knowledge") or [])

    # ---------------------------------------------------------------- visitor actions
    async def start(self) -> None:
        if self.core.asleep:
            await self.sleep(True)
        await self._tell({"type": "state", "state": self.state})
        self._spawn(self._prime_system())

    async def sleep(self, on: bool) -> None:
        """Outside the opening hours a display is dark and hears nothing."""
        if on == self.asleep:
            return
        self.asleep = on
        if on:
            await self.reset()
            self.listening = False
            await self._set("asleep")
        else:
            await self._set("idle")  # the display opens its microphone again by itself

    async def listen(self, on: bool) -> None:
        if self.asleep:
            return
        self.listening = on
        if on:
            self._vad.reset()
            self._pre.clear()
            self._run = 0
            self._last_activity = time.monotonic()
            if self.state == "idle" and not self.resting:
                await self._set("listening")
        else:
            if self._ear and not self._barge and self.stage["listen"] == "hold":
                await self._close_now()  # letting go of the button ends the question at once
            elif self._ear:
                await self._drop_ear()
            if self.state in ("listening", "hearing"):
                await self._set("idle")

    async def set_language(self, code: str) -> None:
        if code not in self.langs or code == self.lang:
            return
        await self.interrupt("language")
        self.lang = code
        self._history.clear()
        self._last_activity = time.monotonic()
        await self._tell({"type": "lang", "lang": code})
        if self.awake or self.stage["listen"] != "hold":
            await self.greet()
        self._spawn(self._prime_system())

    async def greet(self) -> None:
        """Someone has arrived: a tap, a sensor, or the first word."""
        if self.resting or self.asleep:
            return
        self.awake = True
        self._last_activity = time.monotonic()
        if not self.speaking:
            await self._say_ready("greeting", keep_state=False)

    async def ask(self, text: str) -> None:
        """A typed question."""
        text = " ".join(text.split())[:600]
        if not text or self.resting or self.asleep:
            return
        self.awake = True
        await self.interrupt("new question")
        d = self._start_draft(text, time.monotonic())
        await self._commit(d)

    async def interrupt(self, why: str = "") -> None:
        self._cancel_draft()
        d, self._active = self._active, None
        if self._pump_task:
            self._pump_task.cancel()
            self._pump_task = None
        was = d is not None or any(not p.ended for p in self._pieces.values())
        if was:
            now = time.monotonic()
            self._said = deque(((t, min(end, now)) for t, end in self._said), maxlen=12)
            self._ducked = False
            await self._tell({"type": "stop", "fade": 90})
        if d is not None:
            d.cancel()
            heard = " ".join(p.text for p in self._pieces.values() if p.started)
            if heard and d.outcome != "continued":
                if d.outcome not in ("blocked", "care"):
                    self._remember(d.question or d.heard, heard + " …")
                d.outcome = "interrupted" if d.outcome == "answered" else d.outcome
                self._count(d)
                self._record(d, heard)
        self._pieces.clear()
        if was:
            log.debug("interrupted: %s", why)
            await self._set(self._quiet_state())

    async def reset(self) -> None:
        """The visitor has left; the next one starts afresh."""
        await self.interrupt("reset")
        await self._drop_ear()
        self._history.clear()
        self._carry = ""
        self._end_conversation()
        self.awake = False
        self._misheard = self._blocked = 0
        if self.lang != self.avatar["default_language"] and self.avatar["default_language"] in self.langs:
            self.lang = self.avatar["default_language"]
            await self._tell({"type": "lang", "lang": self.lang})
        if self.stage["listen"] == "tap":  # the next visitor taps again
            self.listening = False
        await self._tell({"type": "reset"})
        await self._set("idle")

    async def played(self, pid: int, what: str) -> None:
        p = self._pieces.get(pid)
        if not p:
            return
        now = time.monotonic()
        if what == "start" and not p.started:
            p.started = now
            d = self._active
            if d and "sound_ms" not in d.metrics and d.metrics.get("first_piece") == pid:
                d.metrics["sound_ms"] = round((now - d.voice_end) * 1000)
                await self._tell({"type": "metrics", "turn": d.turn, **_public(d.metrics)})
        elif what == "end":
            p.started = p.started or now
            p.ended = now
            self._last_activity = now

    async def close(self) -> None:
        self._closed = True
        for t in (self._idle_task, self._pump_task, self._closing, self._checking, self._prime_task, *self._tasks):
            if t:
                t.cancel()
        self._cancel_draft()
        if self._active:
            self._active.cancel()
        if self._ear:
            await self._ear.close()
        self._end_conversation()

    # ---------------------------------------------------------------- hearing
    async def audio(self, raw: bytes) -> None:
        if not self.listening or self._closed or self.resting or self.asleep:
            return
        for frame, p in self._vad.push(dsp.pcm16_to_float(raw)):
            await self._frame(frame, p)

    async def _frame(self, frame: np.ndarray, p: float) -> None:
        talking = self.speaking
        if self._ear is None:
            self._pre.append((frame, p))
            if talking and (self.stage["interrupt"] != "voice" or self.stage["listen"] == "hold"):
                return
            self._run = self._run + 1 if p >= (0.6 if talking else 0.5) else max(0, self._run - 1)
            if self._run >= (5 if talking else 3):
                await self._begin(talking)
            return

        ear = self._ear
        ear.feed(frame, p)
        self._last_activity = time.monotonic()
        if p >= 0.5 and (self._closing or self._draft):
            await self._go_on()
        if self._barge:
            await self._maybe_barge(ear)
            return
        if self.stage["listen"] == "hold" and ear.seconds < LONGEST:
            if ear.quiet == 14 and ear.voiced * FRAME_MS > 250 and self._live(ear):
                self._spawn(ear.settle())  # write the words down during the pause, so that letting go is answered at once
            return
        if ear.quiet >= SOFT_END and self._closing is None:
            if ear.voiced * FRAME_MS < 130:
                await self._drop_ear()  # a click or a cough
                await self._set("listening")
                return
            self._closing = self._spawn(self._close(ear))
        elif ear.seconds > LONGEST and self._closing is None:
            self._closing = self._spawn(self._close(ear, now=True))

    async def _begin(self, talking: bool) -> None:
        engine = await asyncio.get_running_loop().run_in_executor(self._hear_pool, self.core.stt.engine, self.lang)
        if engine is None:
            self.listening = False
            await self._tell({"type": "error", "message": f"Listening in {languages.get(self.lang).name} is not installed yet.", "code": "no_stt"})
            return
        self._ear = Ear(engine, self.lang, self._hear_pool, self._heard_partly)
        for f, q in self._pre:
            self._ear.feed(f, q)
        self._pre.clear()
        self._run = 0
        self._barge = talking
        self._checked_at = 0
        if not talking:
            await self._set("hearing")
        elif time.monotonic() > self._echo_until:  # turn the voice down while finding out who is speaking
            await self._duck(True)

    async def _duck(self, on: bool) -> None:
        if on != self._ducked:
            self._ducked = on
            await self._tell({"type": "duck", "on": on})

    def _lately(self) -> str:
        """Everything the avatar has said in the last few seconds, for telling its own voice from a visitor's."""
        now = time.monotonic()
        return " ".join(t for t, end in self._said if end > now - 2.5)

    def _heard_partly(self, text: str) -> None:
        if self._barge or not text:
            return
        self._spawn(self._tell({"type": "partial", "text": self._guard.mask(join(self._carry, text))}))
        if len(languages.words(text)) >= 4 and self.core.can_prime and (self._prime_task is None or self._prime_task.done()):
            self._prime_task = self._spawn(self._prime_notes(text))

    async def _maybe_barge(self, ear: Ear) -> None:
        """Is this a visitor speaking over the avatar, or the avatar's own voice in the microphone?"""
        voiced = ear.voiced * FRAME_MS
        if ear.quiet >= SOFT_END and voiced < 380:
            await self._drop_ear()
            await self._duck(False)
            return
        if voiced < 380 or self._checking is not None or (ear.voiced - self._checked_at < 6 and ear.quiet < SOFT_END):
            return
        self._checked_at = ear.voiced

        async def check() -> None:
            text = ear.partial if self._live(ear) and ear.quiet < SOFT_END else await ear.settle()
            if self._ear is not ear:
                return
            self._checking = None
            if manners.is_echo(text, self._lately()):
                log.info("ignored the avatar's own voice: %r", text)
                self._echo_until = time.monotonic() + 20
                self.core.report_problem("echo", "The microphone hears the avatar's own voice. Turn the speaker down, move the microphone away from it, or use a directional microphone.")
                await self._drop_ear()
                await self._duck(False)
            elif languages.words(text):
                self._barge = False
                d = self._active
                first_sound = min((p.started for p in self._pieces.values() if p.started), default=float("inf"))
                if d and d.heard and ear.begun < first_sound + 0.7:
                    # "How heavy is it? ... And who built it?" is one question with a pause, not an interruption
                    self._carry = d.heard
                    d.outcome = "continued"
                await self.interrupt("the visitor spoke")
                await self._set("hearing")
                await self._tell({"type": "partial", "text": self._guard.mask(join(self._carry, text))})
            elif ear.quiet >= SOFT_END or ear.seconds > 6:  # noise without words
                await self._drop_ear()
                await self._duck(False)

        self._checking = self._spawn(check())

    @staticmethod
    def _live(ear: Ear) -> bool:
        return ear._engine.live  # noqa: SLF001

    async def _drop_ear(self) -> None:
        ear, self._ear, self._barge = self._ear, None, False
        self._run = 0
        for name in ("_closing", "_checking"):
            t = getattr(self, name)
            if t and t is not asyncio.current_task():
                t.cancel()
            setattr(self, name, None)
        if ear:
            await ear.close()

    async def _go_on(self) -> None:
        """The visitor continued after a pause: forget the draft."""
        if self._closing:
            self._closing.cancel()
            self._closing = None
        self._cancel_draft()

    def _cancel_draft(self) -> None:
        if self._draft:
            self._draft.cancel()
            self._draft = None

    async def _close_now(self) -> None:
        if self._closing:
            self._closing.cancel()
        self._closing = self._spawn(self._close(self._ear, now=True))

    async def _close(self, ear: Ear, now: bool = False) -> None:
        """Silence: read the words, start drafting, and wait just long enough to be sure."""
        t0 = time.monotonic()
        text = await ear.settle()
        heard_ms = round((time.monotonic() - t0) * 1000)
        if self._ear is not ear:
            return
        if manners.is_echo(text, self._lately()):
            log.info("ignored the avatar's own voice: %r", text)
            await self._drop_ear()
            await self._set("listening" if self.listening else "idle")
            return
        if not languages.words(text):
            long_enough = ear.voiced * FRAME_MS > 700
            await self._drop_ear()
            if long_enough and self._misheard < 1 and self.awake:
                self._misheard += 1
                await self._say_ready("not_heard")
            else:
                await self._set("listening" if self.listening else "idle")
            return
        text = join(self._carry, text)
        p = 1.0 if now else await asyncio.get_running_loop().run_in_executor(self._hear_pool, finished, text, self.lang, ear.recording())
        wait = 0.0 if now else patience(p, self.stage.get("pace", 1.0))
        voice_end = max(ear.last_voice, t0) if now and self.stage["listen"] == "hold" else ear.last_voice
        d: Draft | None = None
        if p >= 0.3:
            d = self._start_draft(text, voice_end)
            d.metrics.update(hear_ms=heard_ms, sure=round(p, 2))
            self._draft = d
        rest = ear.last_voice + wait - time.monotonic()
        if rest > 0:
            await asyncio.sleep(rest)
        if self._ear is not ear:
            return
        if d is None:
            d = self._start_draft(text, voice_end)
            d.metrics.update(hear_ms=heard_ms, sure=round(p, 2))
        self._draft = None
        self._closing = None
        self._carry = ""
        await self._drop_ear()
        self._misheard = 0
        self.awake = True
        d.metrics["wait_ms"] = round((time.monotonic() - d.voice_end) * 1000)
        await self._commit(d)

    # ---------------------------------------------------------------- answering
    def _start_draft(self, heard: str, voice_end: float) -> Draft:
        d = Draft(heard, self.lang, voice_end)
        d.task = asyncio.create_task(self._write(d), name="draft")
        return d

    async def _commit(self, d: Draft) -> None:
        self._pieces.clear()
        self._active = d
        self._last_activity = time.monotonic()
        await self._set("thinking")
        await self._tell({"type": "final", "turn": d.turn, "text": self._guard.mask(d.question or d.heard), "lang": d.lang})
        self._pump_task = asyncio.create_task(self._pump(d), name="pump")
        self._pump_task.add_done_callback(self._done)

    async def _pump(self, d: Draft) -> None:
        """Hand the finished pieces to the display, in order."""
        first = True
        filler_after = 2.2
        while True:
            try:
                item = await asyncio.wait_for(d.ready.get(), filler_after if first and self.stage.get("filler", True) else None)
            except TimeoutError:
                first = False  # a short "let me think" bridges a slow answer, once
                u = await self._speak(self._phrase("thinking"), keep=True)
                if d.ready.empty():
                    await self._send_piece(d, u, [{"t": 0, "do": "think"}], filler=True)
                continue
            if item is None:
                break
            u, cues = item
            if d.metrics.get("rest") and not self.resting:
                await self._rest()  # already now, so that shouting over the last line does not prevent the break
            if first or "first_piece" not in d.metrics:
                first = False
                d.metrics["first_piece"] = self._next_piece
                d.metrics["delay_ms"] = round((time.monotonic() - d.voice_end) * 1000)
                await self._set("speaking")
            await self._send_piece(d, u, cues)
        if d.hits and self.avatar["answers"].get("show_sources", True):
            await self._tell({"type": "sources", "turn": d.turn, "items": [_source(h) for h in d.hits]})
        await self._tell({"type": "done", "turn": d.turn, "outcome": d.outcome})
        await self._until_quiet()
        if d.outcome not in ("blocked", "care"):
            self._remember(d.question or d.heard, d.text)
        self._record(d, d.text)
        if d.outcome == "care":
            self.core.report_problem("care", f"{time.strftime('%d %B, %H:%M')}, {self.stage.get('name') or 'a display'}: a visitor may have said that they want to harm themselves. Please see to them. What was said is not kept.")
        self._active = None
        self._pieces.clear()
        self._last_activity = time.monotonic()
        self._count(d)
        await self._set(self._quiet_state())

    def _quiet_state(self) -> str:
        return "asleep" if self.asleep else "resting" if self.resting else "hearing" if self._ear else "listening" if self.listening else "idle"

    def _count(self, d: Draft) -> None:
        if d.heard and d.outcome not in ("care", "failed"):
            self._blocked = self._blocked + 1 if d.outcome == "blocked" and not d.metrics.get("rest") else 0

    async def _rest(self) -> None:
        """Somebody only wants to provoke: stop listening for a while, then start afresh."""
        self._rest_until = time.monotonic() + REST
        self._blocked = 0
        await self._drop_ear()

        async def wake() -> None:
            while (left := self._rest_until - time.monotonic()) > 0:  # noqa: ASYNC110  (a coarse clock may wake us a moment too early)
                await asyncio.sleep(left + 0.02)
            self._history.clear()
            self._vad.reset()
            self._pre.clear()
            if self.state == "resting":
                await self._set(self._quiet_state())

        self._spawn(wake())

    async def _send_piece(self, d: Draft | None, u: Utterance, cues: list[dict], filler: bool = False) -> None:
        pid, self._next_piece = self._next_piece, self._next_piece + 1
        now = time.monotonic()
        self._pieces[pid] = Piece(pid, u.text, u.ms, now)
        self._said.append((u.spoken or u.text, max(now, self._said[-1][1] if self._said else 0.0) + u.ms / 1000))
        head = {"type": "speech", "turn": d.turn if d else "", "id": pid, "text": u.text, "lang": u.lang, "ms": u.ms, "rate": OUT_RATE, "lips": u.lips, "cues": cues}
        if filler:
            head["filler"] = True
        if u.joined:
            head["joined"] = True
        with contextlib.suppress(Exception):
            await self.client.send_speech(head, dsp.float_to_pcm16(u.audio))

    async def _until_quiet(self) -> None:
        """Wait until the display has played everything. It reports back; the clock is only a safety net."""
        while self._pieces:
            now, end, open_ = time.monotonic(), 0.0, False
            t = 0.0
            for p in self._pieces.values():
                t = max(t, p.started or p.sent) + p.ms / 1000
                if not p.ended:
                    open_, end = True, t
            if not open_ or now > end + 1.5:
                return
            await asyncio.sleep(0.05)

    async def _speak(self, text: str, keep: bool = False) -> Utterance:
        v = self.avatar["voice"]
        return await asyncio.get_running_loop().run_in_executor(
            self._speak_pool, lambda: self.core.tts.say(text, self.lang, v.get(self.lang), speed=float(v.get("speed", 1.0)), gender=self._gender,
                                                         pronounce=[tuple(x) for x in v.get("pronounce", [])], keep=keep))

    async def _speak_early(self, text: str, keep: bool, first: bool, last: bool) -> AsyncIterator[tuple[Utterance, list[dict]]]:
        """The first sentence of an answer: its beginning is handed out before the rest has been made."""
        v, loop = self.avatar["voice"], asyncio.get_running_loop()
        parts = self.core.tts.say_parts(text, self.lang, v.get(self.lang), speed=float(v.get("speed", 1.0)), gender=self._gender,
                                        pronounce=[tuple(x) for x in v.get("pronounce", [])], keep=keep)
        cues: list[dict] | None = None
        at = 0
        while u := await loop.run_in_executor(self._speak_pool, next, parts, None):
            if cues is None:
                cues = gestures.plan(text, u.whole or u.ms, first, last, self.avatar.get("energy", 0.7))
            yield u, [{**c, "t": c["t"] - at} for c in cues if at <= c["t"] < at + u.ms]
            at += u.ms

    async def _say_ready(self, key: str, keep_state: bool = True) -> None:
        """A fixed line, kept on disk so that it starts at once."""
        d = Draft("", self.lang, time.monotonic(), outcome=key)
        d.task = asyncio.create_task(self._write_fixed(d, self._phrase(key)))
        self._pieces.clear()
        self._active = d
        self._pump_task = asyncio.create_task(self._pump(d))
        self._pump_task.add_done_callback(self._done)

    async def _write_fixed(self, d: Draft, text: str) -> None:
        try:
            parts = split(text)
            for i, t in enumerate(parts):
                u = await self._speak(t, keep=True)
                d.ready.put_nowait((u, gestures.plan(t, u.ms, i == 0, i == len(parts) - 1, self.avatar.get("energy", 0.7))))
        except Exception as e:
            log.exception("a ready-made line could not be spoken")
            await self._tell({"type": "error", "message": str(e), "code": "voice"})
        finally:
            d.text = text
            d.ready.put_nowait(None)

    async def _write(self, d: Draft) -> None:
        """Turn the question into spoken pieces. Runs before the draft is committed, so it must not talk to the visitor."""
        started = time.monotonic()
        said: list[str] = []
        ans = self.avatar["answers"]
        judge: asyncio.Task[Verdict | None] | None = None  # the verdict that still has to be waited for
        judging: asyncio.Task[Verdict | None] | None = None

        async def out(text: str, first: bool, last: bool, keep: bool = False) -> None:
            if first:
                async for u, cues in self._speak_early(text, keep, first, last):
                    d.metrics.setdefault("voice_ms", round(u.made_in * 1000))
                    if judge and not said:
                        await self._await_judgement(d, judge)  # nothing is heard before the question has been judged
                    if text not in said:
                        said.append(text)
                    d.ready.put_nowait((u, cues))
                return
            u = await self._speak(text, keep)
            said.append(text)
            d.ready.put_nowait((u, gestures.plan(text, u.ms, first, last, self.avatar.get("energy", 0.7))))

        async def fixed(text: str) -> None:
            parts = split(text)
            for i, t in enumerate(parts):
                await out(t, not said, i == len(parts) - 1, keep=True)

        try:
            stop = self._guard.quick(d.heard)
            if stop and stop.topic in AT_ONCE:
                raise Declined(stop)
            cols = self._collections()
            chat = manners.small_talk(d.heard, d.lang)
            if not chat and not stop and self.core.can_judge(self._guard.strict):
                judge = judging = asyncio.create_task(self._judge(d), name="judge")
            d.question = d.heard if chat else self.core.knowledge.repair(cols, [self.avatar["name"], *self.avatar.get("vocabulary", [])], d.heard)
            faq = await self.core.knowledge.prepared(cols, d.question, d.lang) if cols else None
            if faq:
                d.outcome = "prepared"
                d.metrics["think_ms"] = round((time.monotonic() - started) * 1000)
                judge = None  # a person has written this answer
                await fixed(faq.answer)
                return
            if stop:
                raise Declined(stop)
            found = Found()
            if cols and not chat:
                found = await self._search(cols, d.question)
            d.metrics["search_ms"] = round((time.monotonic() - started) * 1000)
            if ans["mode"] == "strict" and not chat and found.confidence < 0.15 and not self.avatar["desk"]["on"]:
                d.outcome = "unanswered"
                await fixed(self._phrase("no_answer"))
                return
            await self._write_with_model(d, found, out, started)
        except asyncio.CancelledError:
            raise
        except Declined as e:
            judge = None
            d.question = d.question or d.heard
            d.metrics.update(why=e.verdict.topic, by=e.verdict.by)
            d.hits = []
            d.outcome = "care" if e.verdict.topic == "care" else "blocked"
            enough = d.outcome == "blocked" and self._guard.pause_after and self._blocked + 1 >= self._guard.pause_after
            if enough:
                d.metrics["rest"] = True
            await fixed(self._phrase("pause" if enough else phrase_for(e.verdict.topic)))
        except ModelError as e:
            log.warning("no answer from the model: %s", e)
            d.outcome = "failed"
            d.metrics["error"] = str(e)[:300]
            self.core.report_problem("answering", str(e))
            with contextlib.suppress(Exception):
                await fixed(self._phrase("no_answer" if found_nothing(d) else "trouble"))
        except Exception as e:
            log.exception("answering failed")
            d.outcome = "failed"
            d.metrics["error"] = f"{type(e).__name__}: {e}"[:300]
            self.core.report_problem("answering", str(e))
            with contextlib.suppress(Exception):
                await fixed(self._phrase("trouble"))
        finally:
            if judging:
                judging.cancel()
                await asyncio.gather(judging, return_exceptions=True)
            d.text = " ".join(said)
            d.ready.put_nowait(None)

    async def _judge(self, d: Draft) -> Verdict | None:
        """One word from the model about the question. Runs beside the answer, so it usually costs no time."""
        t0 = time.monotonic()
        before = self._history[-1][0] if self._history and manners.follow_up(d.heard, d.lang) else ""
        reply = await self.core.short_answer(self._guard.question_for_judge(d.heard, before))
        d.metrics["judge_ms"] = round((time.monotonic() - t0) * 1000)
        return self._guard.read_judgement(reply)

    async def _await_judgement(self, d: Draft, judge: asyncio.Task) -> None:
        verdict = None
        try:
            verdict = await asyncio.wait_for(asyncio.shield(judge), 8.0 if self._guard.strict else 2.0)
        except (ModelError, OSError, TimeoutError) as e:
            log.warning("the question could not be judged: %s", e or "no reply in time")
            if self._guard.strict:
                raise ModelError("The question could not be checked in time.") from e
        if verdict:
            raise Declined(verdict)

    async def _write_with_model(self, d: Draft, found: Found, out, started: float) -> None:
        ans = self.avatar["answers"]
        messages = prompts.conversation(self.avatar, d.lang, self._history, d.question, found.hits)
        usage = Usage()
        pieces: asyncio.Queue[str | None] = asyncio.Queue()
        seg = Segmenter()
        problem: list[BaseException] = []

        async def read() -> None:
            head = ""
            opened = False
            try:
                async for t in self.core.llm.stream(messages, max_tokens=80 + 70 * int(ans["max_sentences"]) * (3 if d.lang != "en" else 1),
                                                    temperature=float(ans.get("temperature", 0.3)), usage=usage):
                    d.metrics.setdefault("think_ms", round((time.monotonic() - started) * 1000))
                    if not opened:  # look for the "not sure" mark before anything is spoken
                        head += t
                        lead = head.lstrip()
                        if any(len(lead) < len(m) and m.startswith(lead.lower()) for m in (prompts.UNSURE, DECLINE, CARE)):
                            continue
                        if lead.lower().startswith((DECLINE, CARE)):
                            raise Declined(Verdict("care" if lead.lower().startswith(CARE) else "model", "model"))
                        if lead.startswith(prompts.UNSURE):
                            d.outcome = "unsure"
                            lead = lead[len(prompts.UNSURE) :].lstrip(" .:-")
                        opened, t = True, lead
                    for p in seg.feed(t):
                        pieces.put_nowait(p)
                for p in seg.finish() if opened else [head] if head.strip() else []:
                    pieces.put_nowait(p)
            except BaseException as e:
                problem.append(e)
                if isinstance(e, asyncio.CancelledError):
                    raise
            finally:
                pieces.put_nowait(None)

        reader = asyncio.create_task(read(), name="model")
        n, limit = 0, int(ans["max_sentences"]) + 2
        said = ""
        try:
            while (p := await pieces.get()) is not None:
                p = p.replace(prompts.UNSURE, "").replace(DECLINE, "").replace(CARE, "").strip()
                if not p or p in said or not self._guard.may_be_said(p):
                    continue
                if n >= limit * 2:
                    break
                last = reader.done() and pieces.qsize() <= 1
                await out(p, n == 0, last)
                said += p + " "
                n += 1
        finally:
            reader.cancel()
            await asyncio.gather(reader, return_exceptions=True)
        if n == 0:
            if no := next((e for e in problem if isinstance(e, Declined)), None):
                raise no
            real = next((e for e in problem if not isinstance(e, asyncio.CancelledError)), None)
            raise real if isinstance(real, ModelError) else ModelError("The model gave an empty answer." if real is None else f"{type(real).__name__}: {real}")
        d.metrics.update(model=getattr(self.core.llm, "used", self.core.llm.model), prompt_tokens=usage.prompt_tokens, answer_tokens=usage.answer_tokens)
        if d.outcome != "unsure":
            d.hits = _supporting(said, found.hits)
        elif d.outcome == "unsure":
            d.hits = []

    async def _search(self, cols: list[str], question: str) -> Found:
        """Follow-up questions ("how heavy is it?") are searched together with the question before them."""
        query = question
        if self._history and manners.follow_up(question, self.lang):
            query = f"{self._history[-1][0]} {question}"
        found = await self.core.knowledge.search(cols, query, limit=4)
        ids = tuple(h.chunk for h in found.hits)
        if self._primed and ids and set(ids[:2]) <= set(self._primed):
            found.hits = self._primed_hits  # the model has already read exactly these notes
        return found

    # ---------------------------------------------------------------- reading ahead
    async def _prime_system(self) -> None:
        """Let a local model read its instructions before the first question."""
        if self.core.can_prime:
            with contextlib.suppress(ModelError, OSError):
                await self.core.prime([{"role": "system", "content": prompts.system_prompt(self.avatar, self.lang)}, {"role": "user", "content": "Reference notes:\n"}])

    async def _prime_notes(self, partial: str) -> None:
        """While the visitor is still talking, let the model read the passages it will probably need."""
        cols = self._collections()
        if not cols:
            return
        question = self.core.knowledge.repair(cols, [self.avatar["name"]], partial)
        if self._history and manners.follow_up(question, self.lang):
            question = f"{self._history[-1][0]} {question}"
        found = await self.core.knowledge.search(cols, question, limit=4)
        ids = tuple(h.chunk for h in found.hits)
        if found.confidence < 0.3 or not ids or set(ids[:2]) <= set(self._primed):
            return
        self._primed, self._primed_hits = ids, found.hits
        with contextlib.suppress(ModelError, OSError):
            m = prompts.conversation(self.avatar, self.lang, self._history, "", found.hits)
            m[-1]["content"] = prompts.before_the_question(m[-1]["content"])
            await self.core.prime(m)

    # ---------------------------------------------------------------- memory and records
    def _remember(self, question: str, answer: str) -> None:
        if question and answer:
            self._history = [*self._history[-5:], (question, answer)]

    def _record(self, d: Draft, answer: str) -> None:
        if d.outcome in ("greeting", "not_heard", "nudge") or not d.heard:
            return
        privacy = self.core.settings["privacy"]
        if not self._conversation:
            self._conversation = new_id()
            self.core.db.run("INSERT INTO conversations VALUES(?,?,?,?,NULL)", (self._conversation, self.avatar["id"], self.stage.get("id"), time.time()))
        keep = privacy["keep_text"] and d.outcome != "care"  # nobody's worst moment is kept in a list
        m = {k: v for k, v in d.metrics.items() if k != "first_piece"}
        self.core.db.run("INSERT INTO turns(conversation_id,at,lang,heard,question,answer,sources,metrics,outcome) VALUES(?,?,?,?,?,?,?,?,?)",
                         (self._conversation, time.time(), d.lang, d.heard if keep else "", d.question if keep else "", answer if keep else "",
                          json.dumps([_source(h) for h in d.hits], ensure_ascii=False), json.dumps(m), d.outcome))

    def _end_conversation(self) -> None:
        if self._conversation:
            self.core.db.run("UPDATE conversations SET ended=? WHERE id=?", (time.time(), self._conversation))
            self._conversation = None

    async def _idle(self) -> None:
        """Notice that the visitor has gone."""
        while True:
            await asyncio.sleep(1)
            if not self.awake or self.speaking or self._ear or self._active:
                continue
            if time.monotonic() - self._last_activity > max(10, float(self.stage.get("reset_after", 45))):
                self._spawn(self.reset())
                self.awake = False


def found_nothing(d: Draft) -> bool:
    return False if d.metrics.get("error") else not d.hits


def _public(m: dict) -> dict:
    return {k: m[k] for k in ("hear_ms", "sure", "wait_ms", "search_ms", "think_ms", "voice_ms", "delay_ms", "sound_ms", "model") if k in m}


def _source(h: Hit) -> dict:
    return {"document": h.document, "title": h.title, "page": h.page, "heading": h.heading}


def _supporting(answer: str, hits: list[Hit]) -> list[Hit]:
    """The passages the answer was really built on, judged by the numbers and rare words they share."""
    from ..knowledge import phonetic

    common = phonetic.common_words()
    said = {w.lower() for w in languages.words(answer)}
    keys = {phonetic.key(w) for w in said if len(w) >= 4}

    def score(h: Hit) -> float:
        s = 0.0
        for w in {x.lower() for x in languages.words(f"{h.heading} {h.text}")}:
            if any(c.isdigit() for c in w):
                s += 2.0 * (w in said)
            elif len(w) >= 4:
                s += (w in said) * (1.6 if w not in common else 0.5) or (1.2 if w not in common and phonetic.key(w) in keys else 0.0)
        return s

    ranked = sorted(((score(h), -i, h) for i, h in enumerate(hits)), reverse=True)
    if not ranked:
        return []
    if ranked[0][0] < 1.0:
        return []
    return [h for s, _, h in ranked[:2] if s >= max(1.0, ranked[0][0] * 0.6)]
