"""English words inside Hindi or Kannada answers, written the way they sound, so that Indian voices can say them.
Common museum and technology words come from a list; the rest are respelled by rule."""

from __future__ import annotations

import re
from functools import lru_cache

# English: (Devanagari, Kannada)
_KNOWN: dict[str, tuple[str, str]] = {
    "engine": ("इंजन", "ಎಂಜಿನ್"), "engines": ("इंजन", "ಎಂಜಿನ್‌ಗಳು"), "steam": ("स्टीम", "ಸ್ಟೀಮ್"), "museum": ("म्यूज़ियम", "ಮ್ಯೂಸಿಯಂ"), "science": ("साइंस", "ಸೈನ್ಸ್"),
    "gallery": ("गैलरी", "ಗ್ಯಾಲರಿ"), "computer": ("कंप्यूटर", "ಕಂಪ್ಯೂಟರ್"), "machine": ("मशीन", "ಮಷೀನ್"), "motor": ("मोटर", "ಮೋಟಾರ್"), "train": ("ट्रेन", "ಟ್ರೈನ್"),
    "ticket": ("टिकट", "ಟಿಕೆಟ್"), "robot": ("रोबोट", "ರೋಬೋಟ್"), "internet": ("इंटरनेट", "ಇಂಟರ್ನೆಟ್"), "electric": ("इलेक्ट्रिक", "ಎಲೆಕ್ಟ್ರಿಕ್"), "electricity": ("इलेक्ट्रिसिटी", "ಎಲೆಕ್ಟ್ರಿಸಿಟಿ"),
    "power": ("पावर", "ಪವರ್"), "energy": ("एनर्जी", "ಎನರ್ಜಿ"), "piston": ("पिस्टन", "ಪಿಸ್ಟನ್"), "cylinder": ("सिलेंडर", "ಸಿಲಿಂಡರ್"), "boiler": ("बॉयलर", "ಬಾಯ್ಲರ್"),
    "turbine": ("टरबाइन", "ಟರ್ಬೈನ್"), "valve": ("वाल्व", "ವಾಲ್ವ್"), "wheel": ("व्हील", "ವೀಲ್"), "dam": ("डैम", "ಡ್ಯಾಮ್"), "aeroplane": ("एयरोप्लेन", "ಏರೋಪ್ಲೇನ್"),
    "airplane": ("एयरोप्लेन", "ಏರೋಪ್ಲೇನ್"), "aircraft": ("एयरक्राफ्ट", "ಏರ್‌ಕ್ರಾಫ್ಟ್"), "rocket": ("रॉकेट", "ರಾಕೆಟ್"), "satellite": ("सैटेलाइट", "ಸ್ಯಾಟಲೈಟ್"), "space": ("स्पेस", "ಸ್ಪೇಸ್"),
    "planet": ("प्लैनेट", "ಪ್ಲಾನೆಟ್"), "gravity": ("ग्रैविटी", "ಗ್ರಾವಿಟಿ"), "light": ("लाइट", "ಲೈಟ್"), "sound": ("साउंड", "ಸೌಂಡ್"), "model": ("मॉडल", "ಮಾಡೆಲ್"),
    "show": ("शो", "ಶೋ"), "floor": ("फ़्लोर", "ಫ್ಲೋರ್"), "counter": ("काउंटर", "ಕೌಂಟರ್"), "lift": ("लिफ़्ट", "ಲಿಫ್ಟ್"), "toilet": ("टॉयलेट", "ಟಾಯ್ಲೆಟ್"), "parking": ("पार्किंग", "ಪಾರ್ಕಿಂಗ್"),
    "school": ("स्कूल", "ಸ್ಕೂಲ್"), "student": ("स्टूडेंट", "ಸ್ಟೂಡೆಂಟ್"), "students": ("स्टूडेंट्स", "ಸ್ಟೂಡೆಂಟ್ಸ್"), "camera": ("कैमरा", "ಕ್ಯಾಮೆರಾ"), "video": ("वीडियो", "ವಿಡಿಯೋ"), "radio": ("रेडियो", "ರೇಡಿಯೋ"),
    "television": ("टेलीविज़न", "ಟೆಲಿವಿಷನ್"), "telephone": ("टेलीफ़ोन", "ಟೆಲಿಫೋನ್"), "phone": ("फ़ोन", "ಫೋನ್"), "battery": ("बैटरी", "ಬ್ಯಾಟರಿ"), "magnet": ("मैग्नेट", "ಮ್ಯಾಗ್ನೆಟ್"),
    "technology": ("टेक्नोलॉजी", "ಟೆಕ್ನಾಲಜಿ"), "technological": ("टेक्नोलॉजिकल", "ಟೆಕ್ನಾಲಜಿಕಲ್"), "industrial": ("इंडस्ट्रियल", "ಇಂಡಸ್ಟ್ರಿಯಲ್"), "university": ("यूनिवर्सिटी", "ಯೂನಿವರ್ಸಿಟಿ"),
    "wright": ("राइट", "ರೈಟ್"), "flyer": ("फ़्लायर", "ಫ್ಲೈಯರ್"), "brothers": ("ब्रदर्स", "ಬ್ರದರ್ಸ್"), "bangalore": ("बैंगलोर", "ಬೆಂಗಳೂರು"), "bengaluru": ("बेंगलुरु", "ಬೆಂಗಳೂರು"),
    "mysore": ("मैसूर", "ಮೈಸೂರು"), "karnataka": ("कर्नाटक", "ಕರ್ನಾಟಕ"), "india": ("इंडिया", "ಇಂಡಿಯಾ"), "visvesvaraya": ("विश्वेश्वरय्या", "ವಿಶ್ವೇಶ್ವರಯ್ಯ"), "sir": ("सर", "ಸರ್"),
    "ok": ("ओके", "ಓಕೆ"), "please": ("प्लीज़", "ಪ್ಲೀಸ್"), "the": ("द", "ದಿ"), "of": ("ऑफ़", "ಆಫ್"), "and": ("एंड", "ಆಂಡ್"), "x-ray": ("एक्स-रे", "ಎಕ್ಸ್-ರೇ"), "laser": ("लेज़र", "ಲೇಸರ್"), "radar": ("रडार", "ರಾಡಾರ್"),
}

# rule-based fallback: spelling -> sound units (longest first)
_CONS = {"sch": "sk", "tch": "c", "ch": "c", "sh": "S", "ph": "f", "th": "T", "gh": "g", "wh": "v", "ck": "k", "qu": "kv", "dge": "j", "ng": "N", "kn": "n", "wr": "r", "x": "ks",
         "b": "b", "c": "k", "d": "d", "f": "f", "g": "g", "h": "h", "j": "j", "k": "k", "l": "l", "m": "m", "n": "n", "p": "p", "q": "k", "r": "r", "s": "s", "t": "t", "v": "v", "w": "v", "z": "z"}
_VOW = {"tion": "SAn", "sion": "SAn", "ture": "cAr", "igh": "ai", "ough": "O", "eau": "O", "oo": "U", "ee": "I", "ea": "I", "ai": "E", "ay": "E", "oa": "O", "ou": "au", "ow": "O", "oi": "OY", "oy": "OY",
        "au": "o", "aw": "o", "ie": "I", "ei": "E", "ey": "I", "ue": "U", "ew": "yU", "ar": "Ar", "er": "ar", "ir": "ar", "or": "or", "ur": "ar", "a": "A", "e": "e", "i": "i", "o": "o", "u": "a", "y": "i"}

_IND = {
    "hi": ({"k": "क", "g": "ग", "N": "ंग", "c": "च", "j": "ज", "T": "थ", "t": "ट", "d": "ड", "n": "न", "p": "प", "f": "फ़", "b": "ब", "m": "म", "y": "य", "r": "र", "l": "ल", "v": "व", "S": "श", "s": "स", "h": "ह", "z": "ज़"},
           {"a": ("अ", ""), "A": ("ऐ", "ै"), "i": ("इ", "ि"), "I": ("ई", "ी"), "u": ("उ", "ु"), "U": ("ऊ", "ू"), "e": ("ए", "े"), "E": ("ए", "े"), "o": ("ऑ", "ॉ"), "O": ("ओ", "ो"), "ai": ("आइ", "ाइ"), "au": ("आउ", "ाउ"), "OY": ("ऑय", "ॉय")}, "्"),
    "kn": ({"k": "ಕ", "g": "ಗ", "N": "ಂಗ", "c": "ಚ", "j": "ಜ", "T": "ಥ", "t": "ಟ", "d": "ಡ", "n": "ನ", "p": "ಪ", "f": "ಫ", "b": "ಬ", "m": "ಮ", "y": "ಯ", "r": "ರ", "l": "ಲ", "v": "ವ", "S": "ಶ", "s": "ಸ", "h": "ಹ", "z": "ಜ"},
           {"a": ("ಅ", ""), "A": ("ಆ", "ಾ"), "i": ("ಇ", "ಿ"), "I": ("ಈ", "ೀ"), "u": ("ಉ", "ು"), "U": ("ಊ", "ೂ"), "e": ("ಎ", "ೆ"), "E": ("ಏ", "ೇ"), "o": ("ಆ", "ಾ"), "O": ("ಓ", "ೋ"), "ai": ("ಐ", "ೈ"), "au": ("ಔ", "ೌ"), "OY": ("ಆಯ್", "ಾಯ್")}, "್"),
}


def _sounds(w: str) -> list[str]:
    w = re.sub(r"(.)\1", r"\1", w) if not re.search(r"oo|ee", w) else re.sub(r"([^oe])\1", r"\1", w)
    silent_e = bool(re.search(r"[aeiou][^aeiou\W]e$", w))
    if silent_e:
        long = {"a": "E", "e": "I", "i": "ai", "o": "O", "u": "yU"}
        w = w[:-1]
    out: list[str] = []
    i = 0
    while i < len(w):
        if silent_e and i == len(w) - 2 and w[i] in "aeiou":
            v = long[w[i]]
            out += ["y", "U"] if v == "yU" else [v]
            i += 1
            continue
        for n in (4, 3, 2, 1):
            s = w[i : i + n]
            if len(s) < n:
                continue
            if s in ("c", "sc") and w[i + n : i + n + 1] in ("e", "i", "y") and w[i + n : i + n + 1]:
                out.append("s")
                break
            if s == "g" and w[i + 1 : i + 2] in ("e", "i", "y") and w[i + 1 : i + 2] and i:
                out.append("j")
                break
            if s == "y" and i == 0:
                out.append("y")
                break
            if s in _VOW and (s[-1] != "r" or w[i + n : i + n + 1] not in tuple("aeiou") or not w[i + n : i + n + 1]):
                v = _VOW[s]
                out += [v] if v in ("ai", "au", "OY") else list(v)
                break
            if s in _CONS:
                out += list(_CONS[s])
                break
        else:
            n = 1
        i += n
    return out


@lru_cache(maxsize=4096)
def latin_to_indic(word: str, lang: str) -> str:
    key = word.lower().replace("’", "'")
    base = key.removesuffix("'s")
    ix = {"hi": 0, "kn": 1}[lang]
    if base in _KNOWN:
        return _KNOWN[base][ix]
    if not base or not base[0].isalpha():
        return word
    cons, vow, halant = _IND[lang]
    out, after_cons = [], False
    for s in _sounds(re.sub(r"[^a-z]", "", base)):
        if s in vow:
            full, sign = vow[s]
            out.append(sign if after_cons else full)
            after_cons = False
        elif s in cons:
            if after_cons and s != "N":
                out.append(halant)
            out.append(cons[s])
            after_cons = True
    if after_cons and lang == "kn":
        out.append(halant)
    return "".join(out) or word
