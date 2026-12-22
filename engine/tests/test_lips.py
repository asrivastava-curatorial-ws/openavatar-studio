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


def test_names_are_written_in_the_visitors_script():
    from openavatar.languages import phrase
    from openavatar.tts.translit import name_in, spell_name

    assert spell_name("Asha", "hi") == "आशा" and spell_name("Asha", "kn") == "ಆಶಾ" and spell_name("Asha", "en") == "Asha"
    assert spell_name("Dr. Rao", "hi") == "डॉ. राव" and spell_name("Dr Rao", "kn") == "ಡಾ. ರಾವ್"
    assert spell_name("ಆಶಾ", "hi") == "ಆಶಾ"  # already in a script of its own
    assert spell_name("Vishnu", "hi") == "विष्णु"  # an Indian name that is not in the list
    assert "मैं आशा हूँ" in phrase("hi", "greeting", name_in({"name": "Asha"}, "hi"))
    assert name_in({"name": "Asha", "names": {"kn": "ಆಶಾದೇವಿ"}}, "kn") == "ಆಶಾದೇವಿ"


def test_a_sentence_in_parts_equals_the_sentence_in_one_go(tmp_path):
    from openavatar.tts.engines import Speech, Voice
    from openavatar.tts.hub import TtsHub

    rate, rng = 22050, np.random.default_rng(3)
    text = "The great wheel of the old steam engine turned forty times in every single minute."
    whole = (np.convolve(rng.normal(0, 0.2, rate * 4), np.ones(9) / 9, "same") * (0.5 + 0.5 * np.sin(np.arange(rate * 4) / 1500))).astype(np.float32)

    class InParts:
        clones = ()

        def say(self, text, lang, ref, speed):
            return Speech(whole, rate, [(i, i * 4 / len(text)) for i in range(len(text))])

        def parts(self, text, lang, ref, speed):
            cuts = [0, 24, 51, len(text)]
            for a, b in zip(cuts, cuts[1:], strict=False):
                lo, hi = a * whole.size // len(text), b * whole.size // len(text)
                yield Speech(whole[lo:hi], rate, [(i - a, (i - a) * 4 / len(text)) for i in range(a, b)], (a, b), 4.0)

    def hub(folder):
        h = TtsHub(tmp_path / folder)
        h.configure({"p": InParts}, [Voice("p:f", "p", "F", "F", ("en",), "f")])
        return h

    h = hub("one")
    got = list(h.say_parts(text, "en"))
    assert [u.joined for u in got] == [False, True, True] and [bool(u.text) for u in got] == [True, False, False]
    joined, once = np.concatenate([u.audio for u in got]), hub("two").say(text, "en").audio
    n = min(joined.size, once.size) - 300
    k = float(joined[300:n] @ once[300:n] / (once[300:n] @ once[300:n]))
    assert np.abs(joined[300:n] - k * once[300:n]).max() < 2e-3  # no click and no gap at the joins
    again = list(h.say_parts(text, "en"))
    assert len(again) == 1 and again[0].made_in == 0 and again[0].audio.size == joined.size  # remembered as one
    starts = [t for t, *_ in again[0].lips]
    assert starts == sorted(starts) and starts[-1] <= again[0].ms + 1
