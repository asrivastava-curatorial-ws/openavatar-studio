"""Assamese: spelling of what was heard, numbers and foreign words in what is said."""

import unicodedata

import pytest

from openavatar import languages
from openavatar.stt import assamese
from openavatar.tts.speakable import speakable
from openavatar.tts.translit import latin_to_indic, spell_name


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


@pytest.mark.parametrize(("text", "said"), [
    ("টিকট ₹50", "টিকট পঞ্চাশ টকা"),
    ("10:30 বজাত", "চাৰে দহ বজাত"),
    ("Eureka Gallery আৰু VR Theatre", "ইউৰেকা গেলেৰী আৰু ভি আৰ থিয়েটাৰ"),
])
def test_numbers_and_english_words_are_said_in_assamese(text, said):
    assert nfc(said) in nfc(speakable(nfc(text), "as"))


def test_names_keep_their_sound():
    assert spell_name("Jonaki", "as") == nfc("জোনাকী")
    assert spell_name("M. Visvesvaraya", "as").startswith(nfc("এম"))
    assert latin_to_indic("Guwahati", "as") == nfc("গুৱাহাটী")
    assert all("\u0980" <= c <= "\u09ff" or c in "'\u200c\u200d" for c in latin_to_indic("Barnabas", "as"))


def test_the_recogniser_may_write_another_script_but_the_visitor_reads_assamese():
    from openavatar.stt.engines import Omnilingual

    o = Omnilingual.__new__(Omnilingual)
    o._tok, o._folds = {1: "क", 2: "ক", 3: "र", 4: "ৰ", 5: "स", 6: "a", 7: " "}, {}
    fold = {t: set(ids.tolist()) for t, ids in o._fold("as")}
    assert fold["ক"] == {1, 2}
    assert fold["ৰ"] == {3, 4}
    assert fold["ছ"] == {5}  # the other scripts' "s" is not the Assamese স, which is a breathed "h"
    assert "a" not in fold


def test_everyday_words_win_over_rare_ones():
    s = assamese.speller()
    assert s.usual(nfc("অছে"))[1] == nfc("আছে")
    assert s.usual(nfc("আছে")) == (0.0, nfc("আছে"))
    assert s(nfc("টি কটৰ দাম কিমান")) == nfc("টিকটৰ দাম কিমান")
    assert s("2026") == "2026"


def test_the_language_is_told_apart_by_its_letters():
    assert languages.get("as").name == "Assamese"
    for p in ("greeting", "listening", "thinking", "not_heard", "no_answer", "blocked", "declined", "care", "pause"):
        assert languages.get("as").phrases[p]
