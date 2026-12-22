"""Body language that fits the words: greetings, pointing, counting, nodding, smiling. No model involved, so it is
instant and predictable. Each cue is {t: milliseconds, do: name}; the stage decides how the chosen avatar performs it."""

from __future__ import annotations

import random
import re

_G = lambda *w: re.compile("|".join(w), re.I)  # noqa: E731
_HELLO = _G(r"\b(hello|hi|welcome|good (morning|afternoon|evening)|greetings)\b", "नमस्ते", "नमस्कार", "स्वागत", "ನಮಸ್ಕಾರ", "ನಮಸ್ತೆ", "নমস্কাৰ", "স্বাগতম", "ಸ್ವಾಗತ")
_BYE = _G(r"\b(goodbye|bye|see you|have a (nice|great|good)|enjoy your)\b", "अलविदा", "फिर मिलेंगे", "ಮತ್ತೆ ಸಿಗೋಣ", "ಶುಭ ದಿನ")
_THANKS = _G(r"\b(thank|thanks|you're welcome|glad|happy to help|my pleasure)\b", "धन्यवाद", "शुक्रिया", "खुशी", "ಧನ್ಯವಾದ", "ಸಂತೋಷ")
_NO = _G(r"\b(no|not|never|cannot|can't|isn't|wasn't|don't|doesn't|nothing)\b", r"(?<!\S)नहीं(?!\S)", r"(?<!\S)मत(?!\S)", "ಇಲ್ಲ", "ಅಲ್ಲ", "ಬೇಡ")
_YES = _G(r"^(yes|yeah|sure|of course|certainly|exactly|right)\b", r"^(हाँ|हां|जी|बिल्कुल|ज़रूर)", "^(ಹೌದು|ಖಂಡಿತ)")
_UNSURE = _G(r"\b(not sure|don't know|perhaps|maybe|unsure)\b", "पक्का नहीं", "नहीं पता", "शायद", "ಗೊತ್ತಿಲ್ಲ", "ಖಚಿತವಾಗಿ", "ಬಹುಶಃ")
_FIRST = _G(r"\b(first|one|important|remember|notice|look|see|imagine|here|this is)\b", "पहला", "पहले", "देखिए", "याद", "ध्यान", "सोचिए", "ಮೊದಲ", "ನೋಡಿ", "ಗಮನಿಸಿ", "ಮುಖ್ಯ")
_BIG = _G(r"\b(huge|giant|largest|biggest|enormous|tall|wide|heavy|tonnes?|massive|great|high)\b", "बड़ा", "बड़ी", "विशाल", "भारी", "सबसे", "ದೊಡ್ಡ", "ಬೃಹತ್", "ಅತಿ", "ಟನ್")
_WOW = _G(r"\b(amazing|wonderful|incredible|fantastic|exciting|famous|love|beautiful|fun)\b", "शानदार", "अद्भुत", "कमाल", "मज़ेदार", "सुंदर", "ಅದ್ಭುತ", "ಸುಂದರ", "ಮಜಾ", "ಪ್ರಸಿದ್ಧ")
_SAD = _G(r"\b(sadly|unfortunately|sorry|died|death|accident|lost)\b", "दुर्भाग्य", "माफ़", "मृत्यु", "निधन", "ದುರದೃಷ್ಟ", "ಕ್ಷಮಿಸಿ", "ನಿಧನ")


def plan(text: str, ms: int, first: bool, last: bool, energy: float = 0.7, rng: random.Random | None = None) -> list[dict]:
    """Cues for one spoken piece. `energy` 0..1 comes from the avatar's settings."""
    r = rng or random.Random(text)
    cues: list[dict] = []

    def at(pattern: re.Pattern) -> int | None:
        m = pattern.search(text)
        return None if m is None else max(0, int(ms * m.start() / max(1, len(text))) - 150)

    def add(t: int, do: str, chance: float = 1.0) -> None:
        if r.random() <= chance * min(1.0, energy + 0.3):
            cues.append({"t": min(t, max(0, ms - 200)), "do": do})

    if _SAD.search(text):
        cues.append({"t": 0, "do": "face:sad"})
    elif _WOW.search(text) or _HELLO.search(text) or _THANKS.search(text) or text.rstrip().endswith("!"):
        cues.append({"t": 0, "do": "face:happy"})
    elif first:
        cues.append({"t": 0, "do": "face:warm"})

    hand = None
    if (t := at(_HELLO)) is not None and first:
        hand = (t, "namaste")
    elif (t := at(_BYE)) is not None:
        hand = (t, "wave")
    elif (t := at(_UNSURE)) is not None:
        hand = (t, "shrug")
    elif (t := at(_BIG)) is not None:
        hand = (t, "wide")
    elif (t := at(_FIRST)) is not None:
        hand = (t, "index")
    elif (t := at(_THANKS)) is not None:
        hand = (t, "thumbs" if r.random() < 0.4 else "side")
    elif "?" in text:
        hand = (int(ms * 0.55), "side")
    if hand:
        add(*hand, chance=0.95 if first or hand[1] in ("namaste", "wave", "shrug") else 0.7)

    if (t := at(_YES)) is not None or (first and not cues):
        add(t or 0, "nod", 0.8)
    if (t := at(_NO)) is not None and not _UNSURE.search(text):
        add(t, "shake", 0.6)

    # talking hands: small beats spread over longer pieces, away from the main gesture
    busy = [c["t"] for c in cues if not c["do"].startswith("face")]
    t = r.randint(300, 1100)
    while t < ms - 700:
        if all(abs(t - b) > 1500 for b in busy):
            add(t, "beat", 0.55 + energy * 0.4)
        t += r.randint(1500, 2700)
    if last and ms > 1200:
        add(ms - 500, "nod", 0.45)
    return sorted(cues, key=lambda c: c["t"])
