"""The visitor languages: names, scripts, phrases the avatar needs, and clues that a question is finished."""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Language:
    code: str
    name: str
    native: str
    script: tuple[int, int] | None  # Unicode block, or None for Latin
    answer_in: str  # how the answering model is told to write
    sentence_end: str = ".?!…"
    more_to_come: tuple[str, ...] = ()  # words that mean "I'm not done"
    done_endings: tuple[str, ...] = ()  # word endings that usually close a sentence
    phrases: dict[str, str] = field(default_factory=dict)


ENGLISH = Language(
    "en", "English", "English", None, "English",
    more_to_come=("and", "but", "or", "so", "because", "the", "a", "an", "of", "to", "in", "on", "at", "for", "with", "is", "are", "was", "that",
                  "which", "um", "uh", "er", "hmm", "like", "about", "my", "your", "if", "when", "from", "into", "than", "then", "how", "what"),
    phrases={
        "greeting": "Hello! I'm {name}. Ask me anything about this place.",
        "portrait": "Hello! I am an AI portrayal of {name}. Ask me about my life and my work.",
        "label": "AI guide",
        "label_portrait": "AI portrayal of {name}",
        "resting": "Back in a moment",
        "listening": "I'm listening",
        "thinking": "Let me think",
        "not_heard": "Sorry, I didn't catch that. Could you say it again?",
        "no_answer": "I'm not sure about that one. Please ask a member of our staff, they will be happy to help.",
        "trouble": "I'm having a little trouble answering right now. Please try again in a moment.",
        "blocked": "Let's keep our chat friendly. What would you like to know about this place?",
        "declined": "I'd rather not talk about that. Would you like to ask about this place, or about science?",
        "care": "I'm really sorry you feel this way. Please talk to one of our staff right now, they will help you. You can also call 1 4 4 1 6 at any time, it is free.",
        "pause": "Let's take a short break. I'll be back in a moment.",
        "nudge": "Would you like to ask me something?",
    },
)
HINDI = Language(
    "hi", "Hindi", "हिन्दी", (0x0900, 0x097F), "Hindi, in Devanagari script, in simple everyday spoken words", sentence_end=".?!…।॥",
    more_to_come=("और", "लेकिन", "मगर", "या", "तो", "कि", "क्योंकि", "का", "की", "के", "में", "से", "को", "पर", "मतलब", "अगर", "जब", "वो", "उम", "ये", "यह"),
    done_endings=("है", "हैं", "था", "थी", "थे", "हूँ", "हूं", "क्या", "बताओ", "बताइए", "बताइये", "दीजिए", "गा", "गी", "गे", "कौन", "कहाँ", "कहां", "कब"),
    phrases={
        "greeting": "नमस्ते! मैं {name} हूँ। इस जगह के बारे में मुझसे कुछ भी पूछिए।",
        "portrait": "नमस्ते! मैं {name} का एआई चित्रण हूँ। मेरे जीवन और मेरे काम के बारे में पूछिए।",
        "label": "एआई गाइड",
        "label_portrait": "{name} का एआई चित्रण",
        "resting": "थोड़ी देर में वापस",
        "listening": "मैं सुन «रही|रहा» हूँ",
        "thinking": "एक पल सोचने दीजिए",
        "not_heard": "माफ़ कीजिए, मैं ठीक से सुन नहीं «पाई|पाया»। क्या आप दोबारा बोलेंगे?",
        "no_answer": "इसके बारे में मुझे पक्का नहीं पता। कृपया हमारे कर्मचारियों से पूछिए, वे आपकी मदद करेंगे।",
        "trouble": "अभी जवाब देने में थोड़ी दिक्कत हो रही है। कृपया थोड़ी देर बाद फिर पूछिए।",
        "blocked": "चलिए, हम अच्छी बातें करते हैं। आप इस जगह के बारे में क्या जानना चाहेंगे?",
        "declined": "इस बारे में मैं बात नहीं «करती|करता»। क्या आप इस जगह या विज्ञान के बारे में कुछ पूछना चाहेंगे?",
        "care": "मुझे बहुत दुख है कि आपको ऐसा लग रहा है। कृपया अभी हमारे किसी कर्मचारी से बात कीजिए, वे आपकी मदद करेंगे। आप कभी भी 1 4 4 1 6 पर मुफ़्त फ़ोन भी कर सकते हैं।",
        "pause": "चलिए, थोड़ी देर रुकते हैं। मैं अभी वापस «आती|आता» हूँ।",
        "nudge": "क्या आप मुझसे कुछ पूछना चाहेंगे?",
    },
)
KANNADA = Language(
    "kn", "Kannada", "ಕನ್ನಡ", (0x0C80, 0x0CFF), "Kannada, in Kannada script, in simple everyday spoken words", sentence_end=".?!…।",
    more_to_come=("ಮತ್ತು", "ಆದರೆ", "ಅಥವಾ", "ಮತ್ತೆ", "ಅಂದರೆ", "ಯಾಕಂದ್ರೆ", "ಏಕೆಂದರೆ", "ಈ", "ಆ", "ಒಂದು", "ಹಾಗೂ", "ನಂತರ"),
    done_endings=("ದೆ", "ವೆ", "ತ್ತೆ", "ದು", "ಏನು", "ಯಾರು", "ಎಲ್ಲಿ", "ಯಾವಾಗ", "ಹೇಗೆ", "ಯಾಕೆ", "ಏಕೆ", "ಎಷ್ಟು", "ಹೇಳಿ", "ತಿಳಿಸಿ", "ದರು", "ದನು", "ತ್ತಾರೆ", "ಇದೆಯೇ", "ಇದೆಯಾ", "ತ್ತದಾ"),
    phrases={
        "greeting": "ನಮಸ್ಕಾರ! ನಾನು {name}. ಈ ಜಾಗದ ಬಗ್ಗೆ ನನ್ನನ್ನು ಏನು ಬೇಕಾದರೂ ಕೇಳಿ.",
        "portrait": "ನಮಸ್ಕಾರ! ನಾನು {name} ಅವರ ಎಐ ರೂಪ. ನನ್ನ ಜೀವನ ಮತ್ತು ಕೆಲಸದ ಬಗ್ಗೆ ಕೇಳಿ.",
        "label": "ಎಐ ಗೈಡ್",
        "label_portrait": "{name} ಅವರ ಎಐ ರೂಪ",
        "resting": "ಸ್ವಲ್ಪ ಹೊತ್ತಿನಲ್ಲಿ ಬರುತ್ತೇನೆ",
        "listening": "ನಾನು ಕೇಳುತ್ತಿದ್ದೇನೆ",
        "thinking": "ಒಂದು ಕ್ಷಣ ಯೋಚಿಸುತ್ತೇನೆ",
        "not_heard": "ಕ್ಷಮಿಸಿ, ನನಗೆ ಸರಿಯಾಗಿ ಕೇಳಿಸಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಮತ್ತೊಮ್ಮೆ ಹೇಳುತ್ತೀರಾ?",
        "no_answer": "ಇದರ ಬಗ್ಗೆ ನನಗೆ ಖಚಿತವಾಗಿ ಗೊತ್ತಿಲ್ಲ. ದಯವಿಟ್ಟು ನಮ್ಮ ಸಿಬ್ಬಂದಿಯನ್ನು ಕೇಳಿ, ಅವರು ನಿಮಗೆ ಸಹಾಯ ಮಾಡುತ್ತಾರೆ.",
        "trouble": "ಈಗ ಉತ್ತರಿಸಲು ಸ್ವಲ್ಪ ತೊಂದರೆ ಆಗುತ್ತಿದೆ. ದಯವಿಟ್ಟು ಸ್ವಲ್ಪ ಸಮಯದ ನಂತರ ಮತ್ತೆ ಕೇಳಿ.",
        "blocked": "ನಾವು ಸ್ನೇಹದಿಂದ ಮಾತನಾಡೋಣ. ಈ ಜಾಗದ ಬಗ್ಗೆ ನಿಮಗೆ ಏನು ತಿಳಿಯಬೇಕು?",
        "declined": "ಆ ವಿಷಯದ ಬಗ್ಗೆ ನಾನು ಮಾತನಾಡುವುದಿಲ್ಲ. ಈ ಜಾಗದ ಬಗ್ಗೆ ಅಥವಾ ವಿಜ್ಞಾನದ ಬಗ್ಗೆ ಏನಾದರೂ ಕೇಳುತ್ತೀರಾ?",
        "care": "ನಿಮಗೆ ಹೀಗೆ ಅನಿಸುತ್ತಿರುವುದು ಕೇಳಿ ತುಂಬಾ ಬೇಸರವಾಯಿತು. ದಯವಿಟ್ಟು ಈಗಲೇ ನಮ್ಮ ಸಿಬ್ಬಂದಿಯೊಂದಿಗೆ ಮಾತನಾಡಿ, ಅವರು ನಿಮಗೆ ಸಹಾಯ ಮಾಡುತ್ತಾರೆ. ನೀವು ಯಾವಾಗ ಬೇಕಾದರೂ 1 4 4 1 6 ಗೆ ಉಚಿತವಾಗಿ ಕರೆ ಮಾಡಬಹುದು.",
        "pause": "ಸ್ವಲ್ಪ ಹೊತ್ತು ವಿರಾಮ ತೆಗೆದುಕೊಳ್ಳೋಣ. ನಾನು ಈಗಲೇ ಮರಳಿ ಬರುತ್ತೇನೆ.",
        "nudge": "ನನ್ನನ್ನು ಏನಾದರೂ ಕೇಳಲು ಬಯಸುತ್ತೀರಾ?",
    },
)

ASSAMESE = Language(
    "as", "Assamese", "অসমীয়া", (0x0980, 0x09FF), "Assamese, in Assamese script (with ৰ and ৱ, never Bengali), in simple everyday spoken words", sentence_end=".?!…।",
    more_to_come=("আৰু", "কিন্তু", "বা", "নাইবা", "যে", "কাৰণ", "কিয়নো", "যদি", "যেতিয়া", "এই", "সেই", "এটা", "মানে", "তাৰ", "আপোনাৰ", "মোৰ"),
    done_endings=("আছে", "নাই", "হয়", "নহয়", "কি", "ক'ত", "কত", "কেতিয়া", "কেনেকৈ", "কিমান", "কিয়", "কওক", "কোৱা", "আছিল", "হ'ল", "নে", "নেকি", "লাগে", "লাগিব", "কৰে", "যায়", "পাৰি"),
    phrases={
        "greeting": "নমস্কাৰ! মই {name}। এই ঠাইৰ বিষয়ে মোক যিকোনো কথা সুধিব পাৰে।",
        "portrait": "নমস্কাৰ! মই {name}ৰ এআই ৰূপ। মোৰ জীৱন আৰু কামৰ বিষয়ে সোধক।",
        "label": "এআই গাইড",
        "label_portrait": "{name}ৰ এআই ৰূপ",
        "resting": "অলপ পিছত আহিম",
        "listening": "মই শুনি আছোঁ",
        "thinking": "এক মুহূৰ্ত, ভাবি চাওঁ",
        "not_heard": "ক্ষমা কৰিব, মই ভালকৈ শুনা নাপালোঁ। অনুগ্ৰহ কৰি আকৌ এবাৰ ক'বনে?",
        "no_answer": "এই বিষয়ে মই নিশ্চিত নহওঁ। অনুগ্ৰহ কৰি আমাৰ কৰ্মচাৰীসকলক সোধক, তেওঁলোকে আপোনাক সহায় কৰিব।",
        "trouble": "এতিয়া উত্তৰ দিবলৈ অলপ অসুবিধা হৈছে। অনুগ্ৰহ কৰি অলপ পিছত আকৌ সোধক।",
        "blocked": "আহক, আমি ভাল কথা পাতোঁ। এই ঠাইৰ বিষয়ে আপুনি কি জানিব বিচাৰে?",
        "declined": "সেই বিষয়ে মই কথা নাপাতোঁ। এই ঠাইৰ বিষয়ে বা বিজ্ঞানৰ বিষয়ে কিবা সুধিব নেকি?",
        "care": "আপোনাৰ এনে লাগিছে বুলি জানি মোৰ বৰ বেয়া লাগিল। অনুগ্ৰহ কৰি এতিয়াই আমাৰ কোনো কৰ্মচাৰীৰ লগত কথা পাতক, তেওঁলোকে আপোনাক সহায় কৰিব। আপুনি যিকোনো সময়তে 1 4 4 1 6 নম্বৰত বিনামূলীয়াকৈ ফোনো কৰিব পাৰে।",
        "pause": "এতিয়া অলপ জিৰণি লওঁ আহক। মই অলপ পিছতে উভতি আহিম।",
        "nudge": "মোক কিবা সুধিব বিচাৰে নেকি?",
    },
)

LANGUAGES: dict[str, Language] = {x.code: x for x in (ENGLISH, HINDI, KANNADA, ASSAMESE)}
DEFAULT = "en"


def get(code: str | None) -> Language:
    return LANGUAGES.get((code or DEFAULT).split("-")[0].lower(), ENGLISH)


def phrase(code: str, key: str, name: str = "", gender: str = "F") -> str:
    """A ready-made line. «feminine|masculine» marks wording that depends on the avatar's gender."""
    text = get(code).phrases[key].format(name=name)
    return re.sub(r"«([^|»]*)\|([^»]*)»", lambda m: m[2 if gender == "M" else 1], text)


def script_share(text: str, lang: Language) -> float:
    """Share of the letters that are in the language's own script."""
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return 0.0
    if lang.script is None:
        return sum(c.isascii() for c in letters) / len(letters)
    lo, hi = lang.script
    return sum(lo <= ord(c) <= hi for c in letters) / len(letters)


def detect(text: str, allowed: list[str] | None = None, fallback: str = DEFAULT) -> str:
    """Guess the language of typed text from its script."""
    best = max((LANGUAGES[c] for c in (allowed or LANGUAGES) if c in LANGUAGES), key=lambda x: script_share(text, x), default=ENGLISH)
    return best.code if script_share(text, best) > 0.3 else fallback


# Vowel signs are "marks", not letters, to Python, so Indic words need them listed or they fall apart.
_MARKS = "\u0900-\u0903\u093A-\u094F\u0951-\u0957\u0962\u0963\u0981-\u0983\u09BC\u09BE-\u09CD\u09D7\u09E2\u09E3\u0C81-\u0C83\u0CBC-\u0CD6\u0CE2\u0CE3\u200c\u200d"
_WORD = re.compile(rf"(?:[^\W_]|[{_MARKS}])+(?:['’\-][^\W_](?:[^\W_]|[{_MARKS}])*)*")


def words(text: str) -> list[str]:
    return _WORD.findall(text)


def sounds_finished(text: str, lang: Language) -> float:
    """0..1 guess from the wording alone: does this read like a finished question?"""
    t = text.strip()
    if not t:
        return 0.0
    if t[-1] in "?!।":
        return 0.95
    w = words(t.lower())
    if not w:
        return 0.0
    if w[-1] in lang.more_to_come:
        # "How are you" and "what is a lathe" end on these words only by accident, so length softens the clue
        return 0.15
    if any(w[-1].endswith(e) for e in lang.done_endings):
        return 0.9
    if t[-1] == ".":
        return 0.8
    return 0.35 if len(w) == 1 else 0.55
