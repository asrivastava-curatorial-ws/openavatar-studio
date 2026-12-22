"""Measures how long a visitor would wait on this PC, step by step."""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING

from .. import languages
from ..audio import dsp
from ..llm import prompts
from ..llm.providers import ModelError
from ..tts.hub import NoVoice
from . import hardware

if TYPE_CHECKING:
    from ..core import Core

QUESTIONS = {"en": "How heavy is the largest machine in this hall?", "hi": "इस हॉल की सबसे बड़ी मशीन कितनी भारी है?", "kn": "ಈ ಸಭಾಂಗಣದ ಅತಿ ದೊಡ್ಡ ಯಂತ್ರ ಎಷ್ಟು ಭಾರವಾಗಿದೆ?",
             "as": "এই হলৰ আটাইতকৈ ডাঙৰ যন্ত্ৰটোৰ ওজন কিমান?"}
ANSWERS = {"as": "ইয়াৰ আটাইতকৈ ডাঙৰ যন্ত্ৰটোৰ ওজন আঠত্ৰিশ টন।", "en": "The largest machine here weighs thirty eight tonnes.", "hi": "यहाँ की सबसे बड़ी मशीन का वज़न अड़तीस टन है।", "kn": "ಇಲ್ಲಿನ ಅತಿ ದೊಡ್ಡ ಯಂತ್ರ ಮೂವತ್ತೆಂಟು ಟನ್ ತೂಗುತ್ತದೆ."}


async def benchmark(core: Core, langs: list[str]) -> dict:
    loop = asyncio.get_running_loop()
    out: dict = {"hardware": hardware.profile(fresh=True), "languages": {}}
    for lang in langs:
        row: dict = {"name": languages.get(lang).name}
        out["languages"][lang] = row
        try:
            # the avatar's own voice asks the question; that is enough to time the recogniser
            await loop.run_in_executor(core.speak_pool, core.tts.warm, None, lang)
            q = await loop.run_in_executor(core.speak_pool, lambda lang=lang: core.tts.say(QUESTIONS[lang], lang, speed=1.0))
            t = time.perf_counter()
            await loop.run_in_executor(core.speak_pool, lambda lang=lang: core.tts.say(ANSWERS[lang] + f" {time.time_ns() % 97}", lang, speed=1.02))
            row["voice_ms"] = round((time.perf_counter() - t) * 1000)
        except NoVoice as e:
            row["problem"] = str(e)
            continue
        engine = await loop.run_in_executor(core.hear_pool, core.stt.engine, lang)
        if engine is None:
            row["problem"] = "Listening is not installed for this language."
            continue
        x = dsp.resample(q.audio, 24000, 16000)

        def hear(engine=engine, lang=lang, x=x) -> tuple[float, str]:
            s = engine.stream(lang)
            s.feed(x)
            if engine.live:
                s.text()  # this part happens while the visitor is still speaking
            t = time.perf_counter()
            text = s.text(final=True)
            return time.perf_counter() - t, text

        await loop.run_in_executor(core.hear_pool, hear)
        sec, row["heard"] = await loop.run_in_executor(core.hear_pool, hear)
        row["hear_ms"] = round(sec * 1000)
        row["think_ms"] = await _first_word(core, lang)
        if row["think_ms"] is not None:
            # drafting starts after about 0.22 s of silence and runs while the app waits to be sure (0.4 s)
            row["delay_ms"] = round(max(400, 220 + row["hear_ms"] + row["think_ms"] + row["voice_ms"]) + 40)
    return out


async def _first_word(core: Core, lang: str) -> int | None:
    """Until the first few words of an answer have arrived, with the instructions already read."""
    avatar = next(iter(core.avatars()), None)
    if avatar is None:
        return None
    try:
        for n in range(2):
            m = prompts.conversation(avatar, lang, [], QUESTIONS[lang] + " " * n, [])
            t, words = time.perf_counter(), 0
            async for w in core.llm.stream(m, max_tokens=24, temperature=0.0):
                words += len(w.split())
                if words >= 8:
                    break
            took = time.perf_counter() - t
        return round(took * 1000)
    except ModelError as e:
        core.report_problem("answering", str(e))
        return None
