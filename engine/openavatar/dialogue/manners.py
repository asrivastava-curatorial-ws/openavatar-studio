"""Small talk, rude words and echoes: what to answer without a model, and what not to answer at all."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from .. import languages
from ..knowledge import phonetic

# A short starter list. Curators add their own words in Settings.
_RUDE = {
    "en": "fuck fucking fucker motherfucker shit bullshit bitch bastard asshole dick pussy slut whore cunt wanker",
    "hi": "मादरचोद बहनचोद भोसडीके भोसड़ी चूतिया चूतिये गांडू रंडी हरामी हरामज़ादे कुत्ते कमीने madarchod behenchod bhenchod chutiya bhosdike gandu randi harami",
    "as": "কেলা কেলাহঁত কেলাটো চুদা চোদা চুদিব চুদি মাগী বেশ্যা ৰেণ্ডী হাৰামী হাৰামজাদা হাৰামি বাস্টাৰ্ড",
    "kn": "ಸೂಳೆ ಬೋಳಿಮಗ ಬೋಳಿಮಗನೆ ತುಲ್ಲು sulemaga bolimaga thullu",
}
_SMALL = {
    "en": r"^(hi|hello|hey|good (morning|afternoon|evening)|thanks?( you)?( so much)?|thank you very much|bye|goodbye|ok(ay)?|how are you|who are you|what('s| is) your name|nice to meet you|yes|no|please)\b[\s\w,!.?']{0,24}$",
    "hi": r"^(नमस्ते|नमस्कार|हेलो|हैलो|हाय|धन्यवाद|शुक्रिया|अलविदा|बाय|ठीक है|आप कैसे हैं|आप कैसी हैं|तुम कौन हो|आप कौन हैं|आपका नाम क्या है|तुम्हारा नाम क्या है|हाँ|नहीं)[\s\w,!.?\u0900-\u097F]{0,24}$",
    "as": r"^(নমস্কাৰ|হেল্ল'|হেলো|হেল্লো|ধন্যবাদ|বিদায়|বাই|ঠিক আছে|আপোনাৰ ভালনে|আপুনি কেনে আছে|আপুনি কোন|তুমি কোন|আপোনাৰ নাম কি|তোমাৰ নাম কি|হয়|নহয়)[\s\w,!.?'\u0980-\u09FF]{0,24}$",
    "kn": r"^(ನಮಸ್ಕಾರ|ನಮಸ್ತೆ|ಹಲೋ|ಹಾಯ್|ಧನ್ಯವಾದ|ಥ್ಯಾಂಕ್ಸ್|ಬೈ|ಸರಿ|ಹೇಗಿದ್ದೀರಾ|ನೀವು ಯಾರು|ನಿಮ್ಮ ಹೆಸರೇನು|ಹೌದು|ಇಲ್ಲ)[\s\w,!.?\u0C80-\u0CFF]{0,24}$",
}
_SMALL_RX = {k: re.compile(v, re.I) for k, v in _SMALL.items()}


class RudeWords:
    def __init__(self, extra: list[str] | None = None):
        self._w = {w.lower() for v in _RUDE.values() for w in v.split()} | {w.strip().lower() for w in extra or [] if w.strip()}

    def __call__(self, text: str) -> bool:
        return any(w.lower() in self._w for w in languages.words(text))


def small_talk(text: str, lang: str) -> bool:
    return bool(_SMALL_RX.get(lang, _SMALL_RX["en"]).match(text.strip()))


def is_echo(heard: str, spoken: str) -> bool:
    """The microphone picked up the avatar's own voice: the heard words appear in what it is saying."""
    said = [w.lower() for w in languages.words(spoken)]
    h = [w.lower() for w in languages.words(heard)]
    if not h or not said:
        return False
    # Recognisers spell the same sound differently ("harrogate", "Harrowgate"), so words may also match by sound.
    by_sound = {k: w for w in said if len(k := phonetic.key(w)) >= 3}
    known = set(said)
    h = [w if w in known else by_sound.get(phonetic.key(w), w) for w in h]
    same = sum(b.size for b in SequenceMatcher(None, h, said, autojunk=False).get_matching_blocks())
    if h[-1] not in known and any(w.startswith(h[-1]) for w in said):
        same += 1  # the last word may still be incomplete
    if len(h) <= 2:
        return same >= len(h)
    return same / len(h) >= 0.55


def follow_up(question: str, lang: str) -> bool:
    """Does this only make sense together with the question before it? ("How heavy is it?")"""
    w = [x.lower() for x in languages.words(question)]
    if len(w) > 9:
        return False
    pointers = {"en": {"it", "its", "that", "this", "they", "them", "their", "he", "she", "his", "her", "there", "those", "these", "more", "else"},
                "hi": {"यह", "ये", "वह", "वो", "इसका", "इसकी", "इसके", "उसका", "उसकी", "उसके", "इसे", "उसे", "इसमें", "उसमें", "वहाँ", "और", "इन्होंने", "उन्होंने", "वे"},
                "kn": {"ಇದು", "ಅದು", "ಇದರ", "ಅದರ", "ಅವರು", "ಅವರ", "ಇವರು", "ಇವರ", "ಅಲ್ಲಿ", "ಇಲ್ಲಿ", "ಇನ್ನೂ", "ಇದನ್ನು", "ಅದನ್ನು"},
                "as": {"ই", "এইটো", "সেইটো", "ইয়াৰ", "তাৰ", "ইয়াত", "তাত", "তেওঁ", "তেওঁৰ", "এওঁ", "সেইবোৰ", "এইবোৰ", "আৰু", "ইয়াক", "তাক"}}.get(lang, set())
    return bool(pointers & set(w)) or len(w) <= 2
