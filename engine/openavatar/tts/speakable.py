"""Turns written answers into words a voice can say: numbers, years, money, units, times and initials,
in English, Hindi, Kannada and Assamese, with the Indian lakh and crore system."""

from __future__ import annotations

import re

from ..languages import LANGUAGES
from .translit import LETTERS, latin_to_indic

# ------------------------------------------------------------------ numbers
_EN1 = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_EN10 = "- - twenty thirty forty fifty sixty seventy eighty ninety".split()
_HI = (
    "शून्य एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस "
    "सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस चालीस इकतालीस बयालीस तैंतालीस चवालीस पैंतालीस "
    "छियालीस सैंतालीस अड़तालीस उनचास पचास इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ "
    "सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उन्यासी अस्सी इक्यासी बयासी तिरासी चौरासी पचासी "
    "छियासी सत्तासी अट्ठासी नवासी नब्बे इक्यानवे बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे"
).split()
_KN = (
    "ಸೊನ್ನೆ ಒಂದು ಎರಡು ಮೂರು ನಾಲ್ಕು ಐದು ಆರು ಏಳು ಎಂಟು ಒಂಬತ್ತು ಹತ್ತು ಹನ್ನೊಂದು ಹನ್ನೆರಡು ಹದಿಮೂರು ಹದಿನಾಲ್ಕು ಹದಿನೈದು ಹದಿನಾರು ಹದಿನೇಳು ಹದಿನೆಂಟು ಹತ್ತೊಂಬತ್ತು"
).split()
_KN10 = ["", "", "ಇಪ್ಪತ್ತ", "ಮೂವತ್ತ", "ನಲವತ್ತ", "ಐವತ್ತ", "ಅರವತ್ತ", "ಎಪ್ಪತ್ತ", "ಎಂಬತ್ತ", "ತೊಂಬತ್ತ"]
_KN_JOIN = ["ು", "ೊಂದು", "ೆರಡು", "ಮೂರು", "ನಾಲ್ಕು", "ೈದು", "ಾರು", "ೇಳು", "ೆಂಟು", "ೊಂಬತ್ತು"]
_KN100 = ["", "ನೂರ", "ಇನ್ನೂರ", "ಮುನ್ನೂರ", "ನಾನೂರ", "ಐನೂರ", "ಆರುನೂರ", "ಏಳುನೂರ", "ಎಂಟುನೂರ", "ಒಂಬೈನೂರ"]

# checked against AI4Bharat's indic-numtowords (MIT)
_AS = (
    "শূন্য এক দুই তিনি চাৰি পাঁচ ছয় সাত আঠ ন দহ এঘাৰ বাৰ তেৰ চৈধ্য পোন্ধৰ ষোল্ল সোতৰ ওঠৰ ঊনৈশ বিশ একৈশ বাইশ তেইশ চৌবিশ পঁচিশ ছাব্বিশ সাতাইশ আঠাইশ ঊনত্ৰিশ ত্ৰিশ একত্ৰিশ বত্ৰিশ তেত্ৰিশ চৌত্ৰিশ পঁয়ত্ৰিশ "
    "ছয়ত্ৰিশ সাতত্ৰিশ আঠত্ৰিশ ঊনচল্লিশ চল্লিশ একচল্লিশ বিয়াল্লিশ তিয়াল্লিশ চৌচল্লিশ পঁয়তাল্লিশ ছয়চল্লিশ সাতচল্লিশ আঠচল্লিশ ঊনপঞ্চাশ পঞ্চাশ একাৱন বাৱন তেপন চৌৱন পঁচপন ছাপন সাতাৱন আঠাৱন ঊনষাঠি ষাঠি একষষ্ঠি বাষষ্ঠি "
    "তেষষ্ঠি চৌষষ্ঠি পঁয়ষষ্ঠি ছয়ষষ্ঠি সাতষষ্ঠি আঠষষ্ঠি ঊনসত্তৰ সত্তৰ এসত্তৰ বাসত্তৰ তেসত্তৰ চৌসত্তৰ পঁয়সত্তৰ ছয়সত্তৰ সাতসত্তৰ আঠসত্তৰ ঊনাশী আশী একাশী বিৰাশী তিৰাশী চৌৰাশী পঁচাশী ছিয়াশী সাতাশী আঠাশী ঊননব্বৈ "
    "নব্বৈ একানব্বৈ বিৰানব্বৈ তিৰানব্বৈ চৌৰানব্বৈ পঁচানব্বৈ ছিয়ানব্বৈ সাতানব্বৈ আঠানব্বৈ নিৰানব্বৈ"
).split()
_AS100 = ["", "এশ", "দুশ", "তিনিশ", "চাৰিশ", "পাঁচশ", "ছয়শ", "সাতশ", "আঠশ", "নশ"]


def _en_small(n: int) -> str:
    if n < 20:
        return _EN1[n]
    if n < 100:
        return _EN10[n // 10] + ("-" + _EN1[n % 10] if n % 10 else "")
    rest = n % 100
    return _EN1[n // 100] + " hundred" + (" and " + _en_small(rest) if rest else "")


def _groups(n: int) -> list[tuple[int, int]]:
    """Indian grouping: (value, unit) for crore, lakh, thousand and the rest."""
    return [(n // 10**7, 7), (n // 10**5 % 100, 5), (n // 1000 % 100, 3), (n % 1000, 0)]


def _en(n: int) -> str:
    if n < 1000:
        return _en_small(n)
    out = []
    for v, u in _groups(n):
        if v:
            name = {7: " crore", 5: " lakh", 3: " thousand", 0: ""}[u]
            small = u == 0 and v < 100 and out
            out.append(("and " if small else "") + (_en(v) if v >= 1000 else _en_small(v)) + name)
    return " ".join(out)


def _hi(n: int) -> str:
    if n < 100:
        return _HI[n]
    if n < 1000:
        return _HI[n // 100] + " सौ" + (" " + _HI[n % 100] if n % 100 else "")
    names = {7: " करोड़", 5: " लाख", 3: " हज़ार", 0: ""}
    return " ".join(_hi(v) + names[u] for v, u in _groups(n) if v)


def _kn(n: int) -> str:
    if n < 20:
        return _KN[n]
    if n < 100:
        return _KN10[n // 10] + _KN_JOIN[n % 10]
    if n < 1000:
        return _KN100[n // 100] + (" " + _kn(n % 100) if n % 100 else "ು")
    out = []
    parts = [(v, u) for v, u in _groups(n) if v]
    for i, (v, u) in enumerate(parts):
        last = i == len(parts) - 1
        if u == 0:
            out.append(_kn(v))
            continue
        name = {7: "ಕೋಟಿ", 5: "ಲಕ್ಷ", 3: "ಸಾವಿರ"}[u]
        if not last and u != 7:
            name += "ದ"
        out.append((_kn(v) + " " if not (v == 1 and u == 3 and not last) else "") + name)
    return " ".join(out)


def _as(n: int) -> str:
    if n < 100:
        return _AS[n]
    if n < 1000:
        return _AS100[n // 100] + (" " + _AS[n % 100] if n % 100 else "")
    out = []
    for v, u in _groups(n):
        if v:
            out.append({(1, 3): "এহেজাৰ", (2, 3): "দুহেজাৰ"}.get((v, u)) or _as(v) + {7: " কোটি", 5: " লাখ", 3: " হাজাৰ", 0: ""}[u])
    return " ".join(out)


_CARD = {"en": _en, "hi": _hi, "kn": _kn, "as": _as}
_POINT = {"en": "point", "hi": "दशमलव", "kn": "ಪಾಯಿಂಟ್", "as": "দশমিক"}
_MINUS = {"en": "minus", "hi": "माइनस", "kn": "ಮೈನಸ್", "as": "মাইনাছ"}


def cardinal(n: int, lang: str) -> str:
    f = _CARD.get(lang, _en)
    if n < 0:
        return f"{_MINUS.get(lang, 'minus')} {f(-n)}"
    if n >= 10**12:  # far beyond anything a sign would say: read the digits
        return " ".join(f(int(d)) for d in str(n))
    return f(n)


def year(n: int, lang: str) -> str:
    if lang == "en":
        hi, lo = divmod(n, 100)
        if n % 1000 < 10:
            return _en(n)
        if lo == 0:
            return _en_small(hi) + " hundred"
        return _en_small(hi) + " " + ("oh " + _EN1[lo] if lo < 10 else _en_small(lo))
    if lang == "hi" and n < 2000:
        return _HI[n // 100] + " सौ" + (" " + _HI[n % 100] if n % 100 else "")
    if lang == "as" and n < 2000:
        return _AS[n // 100] + " শ" + (" " + _AS[n % 100] if n % 100 else "")
    return cardinal(n, lang)


_ORD = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth", "nine": "ninth", "twelve": "twelfth"}


def ordinal_en(n: int) -> str:
    w = _en(n)
    head, sep, last = w.rpartition("-") if "-" in w.split(" ")[-1] else w.rpartition(" ")
    last = _ORD.get(last) or (last[:-1] + "ieth" if last.endswith("y") else last + "th")
    return f"{head}{sep}{last}"


def _decimal(s: str, lang: str) -> str:
    whole, _, frac = s.partition(".")
    out = cardinal(int(whole or 0), lang)
    return f"{out} {_POINT.get(lang, 'point')} " + " ".join(cardinal(int(d), lang) for d in frac) if frac else out


# ------------------------------------------------------------------ units and signs
_UNITS: dict[str, tuple[str, str, str]] = {
    "km/h": ("kilometres per hour", "किलोमीटर प्रति घंटा", "ಕಿಲೋಮೀಟರ್ ಪ್ರತಿ ಗಂಟೆಗೆ"), "kmph": ("kilometres per hour", "किलोमीटर प्रति घंटा", "ಕಿಲೋಮೀಟರ್ ಪ್ರತಿ ಗಂಟೆಗೆ"),
    "m/s": ("metres per second", "मीटर प्रति सेकंड", "ಮೀಟರ್ ಪ್ರತಿ ಸೆಕೆಂಡಿಗೆ"), "°C": ("degrees Celsius", "डिग्री सेल्सियस", "ಡಿಗ್ರಿ ಸೆಲ್ಸಿಯಸ್"),
    "°F": ("degrees Fahrenheit", "डिग्री फ़ारेनहाइट", "ಡಿಗ್ರಿ ಫ್ಯಾರನ್‌ಹೀಟ್"), "°": ("degrees", "डिग्री", "ಡಿಗ್ರಿ"), "%": ("percent", "प्रतिशत", "ಪ್ರತಿಶತ"),
    "km": ("kilometres", "किलोमीटर", "ಕಿಲೋಮೀಟರ್"), "cm": ("centimetres", "सेंटीमीटर", "ಸೆಂಟಿಮೀಟರ್"), "mm": ("millimetres", "मिलीमीटर", "ಮಿಲಿಮೀಟರ್"),
    "m": ("metres", "मीटर", "ಮೀಟರ್"), "kg": ("kilograms", "किलोग्राम", "ಕಿಲೋಗ್ರಾಂ"), "mg": ("milligrams", "मिलीग्राम", "ಮಿಲಿಗ್ರಾಂ"), "g": ("grams", "ग्राम", "ಗ್ರಾಂ"),
    "kV": ("kilovolts", "किलोवोल्ट", "ಕಿಲೋವೋಲ್ಟ್"), "V": ("volts", "वोल्ट", "ವೋಲ್ಟ್"), "MW": ("megawatts", "मेगावाट", "ಮೆಗಾವ್ಯಾಟ್"), "kW": ("kilowatts", "किलोवाट", "ಕಿಲೋವ್ಯಾಟ್"),
    "W": ("watts", "वाट", "ವ್ಯಾಟ್"), "hp": ("horsepower", "हॉर्सपावर", "ಹಾರ್ಸ್‌ಪವರ್"), "HP": ("horsepower", "हॉर्सपावर", "ಹಾರ್ಸ್‌ಪವರ್"), "rpm": ("r p m", "आर पी एम", "ಆರ್ ಪಿ ಎಂ"),
    "Hz": ("hertz", "हर्ट्ज़", "ಹರ್ಟ್ಸ್"), "ft": ("feet", "फ़ुट", "ಅಡಿ"), "L": ("litres", "लीटर", "ಲೀಟರ್"), "GB": ("gigabytes", "गीगाबाइट", "ಗಿಗಾಬೈಟ್"), "MB": ("megabytes", "मेगाबाइट", "ಮೆಗಾಬೈಟ್"),
}
_SINGULAR = {"kilometres": "kilometre", "metres": "metre", "centimetres": "centimetre", "millimetres": "millimetre", "kilograms": "kilogram", "grams": "gram", "degrees Celsius": "degree Celsius", "degrees": "degree", "feet": "foot", "litres": "litre", "volts": "volt", "watts": "watt", "kilowatts": "kilowatt", "megawatts": "megawatt"}
_UNITS_AS = {
    "km/h": "কিলোমিটাৰ প্ৰতি ঘণ্টা", "kmph": "কিলোমিটাৰ প্ৰতি ঘণ্টা", "m/s": "মিটাৰ প্ৰতি ছেকেণ্ড", "°C": "ডিগ্ৰী চেলছিয়াছ", "°F": "ডিগ্ৰী ফাৰেনহাইট", "°": "ডিগ্ৰী", "%": "শতাংশ", "km": "কিলোমিটাৰ", "cm": "চেণ্টিমিটাৰ",
    "mm": "মিলিমিটাৰ", "m": "মিটাৰ", "kg": "কিলোগ্ৰাম", "mg": "মিলিগ্ৰাম", "g": "গ্ৰাম", "kV": "কিলোভল্ট", "V": "ভল্ট", "MW": "মেগাৱাট", "kW": "কিলোৱাট", "W": "ৱাট", "hp": "হৰ্চপাৱাৰ", "HP": "হৰ্চপাৱাৰ", "rpm": "আৰ পি এম",
    "Hz": "হাৰ্টজ", "ft": "ফুট", "L": "লিটাৰ", "GB": "গিগাবাইট", "MB": "মেগাবাইট",
}
_IX = {"en": 0, "hi": 1, "kn": 2}
_RUPEES = {"en": "rupees", "hi": "रुपये", "kn": "ರೂಪಾಯಿ", "as": "টকা"}
_TO = {"en": " to ", "hi": " से ", "kn": " ರಿಂದ ", "as": "ৰ পৰা "}
_AND = {"en": " and ", "hi": " और ", "kn": " ಮತ್ತು ", "as": " আৰু "}
_SCALE_WORDS = r"crore|lakh|million|billion|thousand|hundred|करोड़|लाख|हज़ार|हजार|ಕೋಟಿ|ಲಕ್ಷ|ಸಾವಿರ|কোটি|লাখ|হাজাৰ"

_SAID_AS_WORDS = {"NASA", "ISRO", "LASER", "RADAR", "SONAR", "SCUBA", "UNESCO", "UNICEF", "AIDS", "SIM", "PIN", "RAM", "ROM", "OK"}
_ABBR = [(r"\bDr\.?(?=\s+[A-Z])", "Doctor"), (r"\bMr\.?(?=\s+[A-Z])", "Mister"), (r"\bMrs\.?(?=\s+[A-Z])", "Missus"), (r"\bProf\.?(?=\s+[A-Z])", "Professor"),
         (r"\be\.g\.,?", "for example,"), (r"\bi\.e\.,?", "that is,"), (r"\betc\.", "and so on."), (r"\bvs\.?\b", "versus"), (r"\bapprox\.", "approximately"),
         (r"\bNo\.\s*(?=\d)", "number "), (r"\bSt\.(?=\s+[A-Z])", "Saint"), (r"\bCo\.", "Company"), (r"\bLtd\.?", "Limited")]


def _digits_to_ascii(t: str) -> str:
    return t.translate({base + i: str(i) for base in (0x0966, 0x09E6, 0x0CE6) for i in range(10)})


def _plain(t: str) -> str:
    """Drop markdown, emoji, links and note numbers that a model may add even when told not to."""
    t = re.sub(r"```.*?```", " ", t, flags=re.S)
    t = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"\[(?:\d+(?:\s*[,–-]\s*\d+)*)\]", "", t)
    t = re.sub(r"https?://\S+", " ", t)
    t = re.sub(r"(?m)^\s*(?:[-*•#>]+|\d+[.)])\s+", "", t)
    t = re.sub(r"[*_`~|<>{}\\^]+", " ", t)
    t = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200b\u2060]", "", t)
    return t


def speakable(text: str, lang: str = "en", pronounce: list[tuple[str, str]] | None = None) -> str:
    """The words to hand to the voice. `pronounce` holds the curator's own respellings."""
    t = _plain(_digits_to_ascii(text))
    for src, dst in pronounce or []:
        t = re.sub(rf"(?<!\w){re.escape(src)}(?!\w)", lambda _m, d=dst: d, t, flags=re.I)
    i = _IX.get(lang, 0)
    if lang == "en":
        for pat, rep in _ABBR:
            t = re.sub(pat, rep, t)
    num = r"\d+(?:,\d{2,3})*(?:\.\d+)?"

    def value(s: str) -> str:
        return _decimal(s.replace(",", ""), lang)

    t = re.sub(rf"(?:₹|\bRs\.?|\bINR)\s*({num})(\s*(?:{_SCALE_WORDS}))?", lambda m: f"{value(m[1])}{m[2] or ''} {_RUPEES.get(lang, 'rupees')}", t)
    t = re.sub(r"\b([AaPp])\.\s?[Mm]\.(?=\s+[a-z,]|,)", r"\1m", t)  # p.m. inside a sentence
    t = re.sub(r"\b([AaPp])\.\s?[Mm]\b\.?", r"\1m.", t)
    t = re.sub(r"(?<!\d)(\d{1,2}):(\d{2})(?!\d)(?:\s*([AaPp])[Mm]\b)?(?:\s*(?:बजे|ಗಂಟೆ|বজা))?", lambda m: _clock(m, lang), t)
    t = re.sub(r"(?<![\d.])(\d{1,2})\s*([AaPp])[Mm]\b", lambda m: _clock_as(int(m[1]), 0, m[2]) if lang == "as" else f"{cardinal(int(m[1]), lang)} {_ampm(m[2], lang)}", t)
    t = re.sub(rf"({num})\s*[–—-]\s*(?=\d)", lambda m: m[1] + _TO.get(lang, " to "), t)
    if lang == "en":
        t = re.sub(r"\b(\d+)(?:st|nd|rd|th)\b", lambda m: ordinal_en(int(m[1])), t)
        t = re.sub(r"\b(\d{3})0s\b", lambda m: _decade(int(m[1] + "0")), t)
    if lang == "kn":  # 1907ರಲ್ಲಿ and 5ನೇ: the ending is part of the number's last word
        t = re.sub(r"(\d)(ನೇ|ನೆಯ|ರ(?:ಲ್ಲಿ|ಂದು|ಿಂದ|ವರೆಗೆ)?)(?![\w\u0CBC-\u0CD6])", r"\1 \2", t)
    units = "|".join(re.escape(u) for u in sorted(_UNITS, key=len, reverse=True))

    def with_unit(m: re.Match) -> str:
        name = _UNITS_AS[m[2]] if lang == "as" else _UNITS[m[2]][i]
        if lang == "en" and m[1] in ("1", "1.0"):
            name = _SINGULAR.get(name, name)
        return f"{value(m[1])} {name}"

    t = re.sub(rf"({num})\s?({units})(?![A-Za-z°/])", with_unit, t)
    t = re.sub(r"(?<![\d.,])(1[1-9]\d\d|20\d\d)(?!\d|[.,]\d)", lambda m: year(int(m[1]), lang), t)
    t = re.sub(rf"(?<![\w.])-({num})", lambda m: f"{_MINUS.get(lang, 'minus')} {value(m[1])}", t)
    t = re.sub(num, lambda m: value(m[0]), t)
    t = t.replace("&", _AND.get(lang, " and ")).replace("+", {"en": " plus ", "hi": " प्लस ", "kn": " ಪ್ಲಸ್ ", "as": " প্লাছ "}.get(lang, " ")).replace("=", {"en": " equals ", "hi": " बराबर ", "kn": " ಸಮ ", "as": " সমান "}.get(lang, " "))
    t = _initials(t, lang)
    if lang in LETTERS:
        t = re.sub(r"\b(Mr|Mrs|Ms|Prof|Smt)\.", r"\1", re.sub(r"\bDr\b\.?", "Doctor", t))
        t = t.replace("डॉ.", "डॉक्टर").replace("ಡಾ.", "ಡಾಕ್ಟರ್").replace("ড°", "ডক্টৰ").replace("ড০", "ডক্টৰ")
        t = re.sub(r"[A-Za-z][A-Za-z'’]*", lambda m: latin_to_indic(m[0], lang), t)
        if lang == "kn":
            t = re.sub(r"ು\s+(ನೇ|ನೆಯ|ರ(?:ಲ್ಲಿ|ಂದು|ಿಂದ|ವರೆಗೆ)?)(?![\w\u0CBC-\u0CD6])", r"\1", t.replace("।", "."))  # 1908 ರಲ್ಲಿ is said as one word
    t = re.sub(r"\s*[–—]\s*", ", ", t)
    t = re.sub(r"[()\[\]\"“”/]", " ", t)
    t = re.sub(r"\s+([,.;:!?।])", r"\1", t)
    return re.sub(r"\s+", " ", t).strip()


def _ampm(x: str, lang: str) -> str:
    am = x.lower() == "a"
    return {"en": "a m" if am else "p m", "hi": "ए एम" if am else "पी एम", "kn": "ಎ ಎಂ" if am else "ಪಿ ಎಂ"}.get(lang, "a m" if am else "p m")


def _clock(m: re.Match, lang: str) -> str:
    h, mi = int(m[1]), int(m[2])
    if h > 24 or mi > 59:
        return m[0].replace(":", " ")
    if lang == "as":
        return _clock_as(h, mi, m[3] or "")
    hw = cardinal(h, lang)
    if lang == "hi":
        nxt = cardinal(h % 12 + 1, lang)
        out = {0: f"{hw} बजे", 15: f"सवा {hw} बजे", 45: f"पौने {nxt} बजे", 30: {1: "डेढ़ बजे", 2: "ढाई बजे"}.get(h, f"साढ़े {hw} बजे")}.get(mi, f"{hw} बजकर {cardinal(mi, lang)} मिनट")
    elif lang == "kn":
        out = f"{hw} ಗಂಟೆ" if mi == 0 else f"{hw} ಗಂಟೆ {cardinal(mi, lang)} ನಿಮಿಷ"
    else:
        out = hw if mi == 0 and m[3] else f"{hw} o'clock" if mi == 0 else f"{hw} " + (f"oh {_EN1[mi]}" if mi < 10 else cardinal(mi, lang))
    return out + (" " + _ampm(m[3], lang) if m[3] else "")


def _clock_as(h: int, mi: int, half: str) -> str:
    """Quarter past, half past and quarter to have their own words; morning and evening come first."""
    day = h if not half else h % 12 + (12 if half.lower() == "p" else 0)
    part = ("ৰাতিপুৱা " if day < 12 else "আবেলি " if day < 17 else "সন্ধিয়া " if day < 20 else "ৰাতি ") if half or h > 12 else ""
    h12 = h % 12 or 12
    w = _AS[h12]
    if mi == 30:
        return part + ({1: "ডেৰ", 2: "আঢ়ৈ"}.get(h12) or f"চাৰে {w}") + " বজা"
    return part + {0: f"{w} বজা", 15: f"ছোৱা {w} বজা", 45: f"পোনে {_AS[h12 % 12 + 1]} বজা"}.get(mi, f"{w} বাজি {_AS[mi]} মিনিট")


def _decade(n: int) -> str:
    tens = {10: "tens", 20: "twenties", 30: "thirties", 40: "forties", 50: "fifties", 60: "sixties", 70: "seventies", 80: "eighties", 90: "nineties"}
    lo = n % 100
    return _en_small(n // 100) + " " + (tens[lo] if lo else "hundreds") if n % 1000 else _en(n) + "s"


def _initials(t: str, lang: str) -> str:
    """NCSM -> N C S M, and M. Visvesvaraya -> M Visvesvaraya, so no voice stops at the dot."""
    t = re.sub(r"\b([A-Z])\.(?=\s?[A-Z])", r"\1 ", t)

    def spell(m: re.Match) -> str:
        w = m[0]
        if w in _SAID_AS_WORDS:
            return w.capitalize()
        if len(w) >= 4 and re.search(r"[AEIOU]", w) and not re.search(r"[^AEIOU]{4}", w) and len(w) > 5:
            return w.capitalize()  # a shouted word, not an abbreviation
        return " ".join(w)

    t = re.sub(r"\b[A-Z]{2,}\b", spell, t)
    if lang in LETTERS:
        names = LETTERS[lang]
        t = re.sub(r"(?<![A-Za-z])([A-Z])(?![A-Za-z])", lambda m: names[ord(m[1]) - 65], t)
    return t


def supported(lang: str) -> bool:
    return lang in LANGUAGES
