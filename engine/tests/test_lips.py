"""Mouth shapes: every word can be shaped, and the timing follows the sound."""

import numpy as np
import pytest

from openavatar.knowledge.phonetic import common_words
from openavatar.lipsync import visemes


def test_every_english_word_has_a_shape():
    for w in common_words():
        assert all(0 <= u.viseme < 15 for u in visemes.units(w, "en"))


@pytest.mark.parametrize(("lang", "text", "first"), [("en", "Mother", "PP"), ("hi", "माँ", "PP"), ("kn", "ಮರ", "PP"), ("en", "Fan", "FF"), ("kn", "ಉದ್ಯಾನ", "U")])
def test_first_shape(lang, text, first):
    u = [x for x in visemes.units(text, lang) if x.viseme != visemes.SIL]
    assert visemes.VISEMES[u[0].viseme] == first


@pytest.mark.parametrize("lang", ["en", "hi", "kn"])
def test_timeline_is_ordered_and_inside_the_audio(lang):
    rate = 24000
    rng = np.random.default_rng(1)
    x = (rng.normal(0, 0.1, rate * 2) * np.abs(np.sin(np.arange(rate * 2) / 3000))).astype(np.float32)
    t = visemes.timeline({"en": "The big wheel turns.", "hi": "बड़ा पहिया घूमता है।", "kn": "ದೊಡ್ಡ ಚಕ್ರ ತಿರುಗುತ್ತದೆ."}[lang], lang, x, rate, None)
    starts = [a[0] for a in t]
    assert starts == sorted(starts) and 0 <= starts[0] and starts[-1] <= 2000
    assert t[-1][1] == visemes.SIL and all(0 <= w <= 1 for *_, w in t)


def test_odd_text_does_not_break():
    for s in ("", "...", "₹ 5 ©", "ABC123", "a" * 500):
        visemes.timeline(s, "en", np.zeros(2400, np.float32), 24000, None)
