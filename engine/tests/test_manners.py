import pytest

from openavatar.dialogue import gestures, manners
from openavatar.dialogue.hearing import join, patience
from openavatar.dialogue.segment import Segmenter, split


@pytest.mark.parametrize(("heard", "spoken", "echo"), [
    ("the largest", "The largest machine in the hall is the Harrowgate steam engine.", True),
    ("the largest machine in the hall is the harrogate st", "The largest machine in the hall is the Harrowgate steam engine.", True),
    ("until nine", "drove the looms of a cotton mill until nineteen seventy one", True),
    ("until nine eighteen seventy one the engine", "until nineteen seventy one. The engine weighs thirty eight tonnes", True),
    ("stop", "The largest machine in the hall", False),
    ("what time does the museum open", "The engine weighs 38 tonnes", False),
    ("no tell me about the glider in the hall", "The largest machine in the hall is the engine", False),
    ("ಇಂಜಿನ್ ತೂಕ", "ಇಂಜಿನ್ ತೂಕ ಮೂವತ್ತೆಂಟು ಟನ್", True),
    ("", "anything", False),
])
def test_echo(heard, spoken, echo):
    assert manners.is_echo(heard, spoken) is echo


def test_first_piece_is_short_and_sentences_stay_whole():
    s = Segmenter()
    out = []
    for t in ["The Vayu glider, which ", "hangs above the main staircase, was", " designed by Dr. L. Shenvi in 1938. It weighs 3", ".5 tonnes. Look up!"]:
        out += s.feed(t)
    out += s.finish()
    assert out == ["The Vayu glider, which hangs above the main staircase,", "was designed by Dr. L. Shenvi in 1938.", "It weighs 3.5 tonnes.", "Look up!"]
    assert split("यह इंजन १९०७ में बना था। इसका वज़न ३८ टन है।") == ["यह इंजन १९०७ में बना था।", "इसका वज़न ३८ टन है।"]
    assert split("") == [] and split("...") == []


def test_joining_after_a_pause():
    assert join("Tell me about the.", "Vayu glider") == "Tell me about the vayu glider"
    assert join("", "Hello") == "Hello" and join("Well.", "I think so") == "Well I think so"


def test_patience_falls_with_certainty():
    waits = [patience(p / 10) for p in range(11)]
    assert waits == sorted(waits, reverse=True) and waits[0] > 1.0 and waits[-1] <= 0.3


def test_gestures_fit_and_stay_inside_the_piece():
    for text, want in [("Hello and welcome!", "namaste"), ("I am not sure about that.", "shrug"), ("It is a huge machine.", "wide")]:
        cues = gestures.plan(text, 3000, True, False, 1.0)
        assert want in [c["do"] for c in cues] and all(0 <= c["t"] <= 2800 for c in cues)
    assert gestures.plan("Same text.", 2000, False, False) == gestures.plan("Same text.", 2000, False, False)


def test_small_talk_and_follow_up_questions():
    assert manners.small_talk("Hello there!", "en") and manners.small_talk("ನಮಸ್ಕಾರ", "kn") and not manners.small_talk("Hello, when was the steam engine built and by whom?", "en")
    assert manners.follow_up("How heavy is it?", "en") and not manners.follow_up("When was the Harrowgate steam engine built?", "en")


def test_engines_are_loaded_again_only_when_something_changed(tmp_path):
    from functools import partial

    from openavatar.stt.engines import SttHub
    from openavatar.tts.hub import TtsHub

    made = []

    def make(what, *settings):
        made.append((what, *settings))
        return object()

    s, t = SttHub(), TtsHub(tmp_path)
    for steps in (5, 5, 8):
        s.configure({"ear": (("en",), partial(make, "ear", "/models/a"))}, {})
        t.configure({"mouth": partial(make, "mouth", steps)}, [])
        s.engine("en")
        t.engine("mouth")
    assert made == [("ear", "/models/a"), ("mouth", 5), ("mouth", 8)]


def test_the_part_read_ahead_is_the_start_of_the_real_prompt():
    from types import SimpleNamespace as Hit

    from openavatar.llm import prompts

    hits = [Hit(title="Guide", page=2, heading="Engine", document="d1", text="It was built in 1907."), Hit(title="Guide", page=3, heading="", document="d1", text="It weighs 38 tonnes.")]
    early, real = prompts.with_notes({}, "when was the", hits, "en"), prompts.with_notes({}, "When was the engine built?", hits, "en")
    ahead = prompts.before_the_question(early)
    assert real.startswith(ahead) and "1907" in ahead and "38 tonnes" in ahead and "Visitor asks" not in ahead


def test_initials_do_not_end_a_sentence():
    from openavatar.dialogue.segment import split

    assert split("ನಾನು ಸರ್ ಎಂ. ವಿಶ್ವೇಶ್ವರಯ್ಯ ಅವರ ಎಐ ರೂಪ. ನನ್ನನ್ನು ಕೇಳಿ.") == ["ನಾನು ಸರ್ ಎಂ. ವಿಶ್ವೇಶ್ವರಯ್ಯ ಅವರ ಎಐ ರೂಪ.", "ನನ್ನನ್ನು ಕೇಳಿ."]
    assert split("मैं सर एम. विश्वेश्वरय्या का एआई रूप हूँ। पूछिए।") == ["मैं सर एम. विश्वेश्वरय्या का एआई रूप हूँ।", "पूछिए।"]
    assert split("I am Sir M. Visvesvaraya. Ask me.") == ["I am Sir M. Visvesvaraya.", "Ask me."]
