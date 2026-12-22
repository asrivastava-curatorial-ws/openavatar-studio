"""Matching by sound. A speech recogniser may write "Vizves Varaya", a PDF says "Visvesvaraya" and a Hindi visitor
says "विश्वेश्वरय्या". All three get the same sound key, so search and spelling repair work across scripts."""

from __future__ import annotations

import gzip
import re
from functools import lru_cache

from ..languages import words
from ..paths import PACKAGE

_CONS = dict(zip("कखगघङचछजझञटठडढणतथदधनपफबभमयरऱलळवशषसह", "k kh g gh n ch chh j jh n t th d dh n t th d dh n p ph b bh m y r r l l v sh sh s h".split(), strict=True))
_VOW = dict(zip("अआइईउऊऋऎएऐऒओऔऑऍ", "a aa i ee u oo ri e e ai o o au o e".split(), strict=True))
_SIGN = dict(zip("ािीुूृॆेैॊोौॉॅ", "aa i ee u oo ri e e ai o o au o e".split(), strict=True))


def romanise(text: str, drop_schwa: bool | None = None) -> str:
    """Hindi, Kannada or Assamese written in Latin letters, close to how people spell names in English."""
    if drop_schwa is None:
        drop_schwa = any(0x0900 <= ord(c) <= 0x097F for c in text)
    if any(0x0980 <= ord(c) <= 0x09FF for c in text):  # Assamese says "s" for these two, and leaves the last "a" unspoken
        text, drop_schwa = "".join({"\u099a": "स", "\u099b": "स", "\u09f0": "र", "\u09f1": "व", "\u09ce": "त", "\u09dc": "र", "\u09dd": "र", "\u09df": "य"}.get(c) or (chr(ord(c) - 0x80) if 0x0980 <= ord(c) <= 0x09DF else c) for c in text), True
    t = "".join(chr(ord(c) - 0x380) if 0x0C80 <= ord(c) <= 0x0CDF else c for c in text)
    out: list[str] = []
    i = 0
    while i < len(t):
        c = t[i]
        if c in _CONS:
            s, j = _CONS[c], i + 1
            if j < len(t) and t[j] == "़":
                s, j = {"फ": "f", "ज": "z"}.get(c, s), j + 1
            if j < len(t) and t[j] == "्":
                out.append(s)
                j += 1
            elif j < len(t) and t[j] in _SIGN:
                out.append(s + _SIGN[t[j]])
                j += 1
            else:
                end = j >= len(t) or not (0x0900 <= ord(t[j]) <= 0x097F)
                out.append(s + ("" if end and drop_schwa else "a"))
            i = j
            continue
        out.append(_VOW.get(c) or {"ं": "n", "ँ": "n", "ः": "h", "\u200c": "", "\u200d": "", "़": "", "्": ""}.get(c, c))
        i += 1
    return "".join(out)


_FOLD = [("sch", "s"), ("tch", "c"), ("chh", "c"), ("ch", "c"), ("sh", "s"), ("ph", "f"), ("gh", "g"), ("kh", "k"), ("th", "t"), ("dh", "t"), ("bh", "b"), ("jh", "j"), ("ck", "k"), ("wh", "v"),
         ("qu", "kv"), ("x", "ks"), ("q", "k"), ("w", "v"), ("z", "s"), ("d", "t")]


@lru_cache(maxsize=65536)
def key(word: str) -> str:
    """Consonant skeleton. Spelling differences between Indian names in English mostly vanish here."""
    w = word.lower()
    if not w.isascii():
        w = romanise(w).lower()
    w = re.sub(r"[^a-z]", "", w)
    if not w:
        return ""
    w = re.sub(r"^kn", "n", re.sub(r"^wr", "r", w))
    w = re.sub(r"(?<=[aeo])w(?![aeiou])", "", w)  # the w in "row" is silent
    w = re.sub(r"c(?=[eiy])", "s", w).replace("ch", "\0").replace("c", "k").replace("\0", "ch")
    for a, b in _FOLD:
        w = w.replace(a, b)
    first = "a" if w[0] in "aeiou" else "h" if w[0] == "h" else ""
    body = re.sub(r"[aeiouyh]", "", w)
    body = re.sub(r"(.)\1+", r"\1", body)
    return first + body


def keys_for_query(text: str) -> list[str]:
    """Sound keys of the words, and of neighbouring words joined, since recognisers like to split names."""
    ws = [w for w in words(text) if not w.isdigit()]
    out = []
    for i, w in enumerate(ws):
        out.append(key(w))
        if i + 1 < len(ws) and len(w) > 1:
            out.append(key(w + ws[i + 1]))
    return [k for k in dict.fromkeys(out) if len(k) >= 4]


@lru_cache(maxsize=1)
def common_words() -> frozenset[str]:
    """Ordinary English words, which must never be "repaired" into a name."""
    return frozenset(gzip.decompress((PACKAGE / "data" / "words_en.txt.gz").read_bytes()).decode().split("\n"))


def distance(a: str, b: str, limit: int = 99) -> int:
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[-1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def likeness(a: str, b: str) -> float:
    a, b = re.sub(r"[^a-z]", "", romanise(a).lower()), re.sub(r"[^a-z]", "", romanise(b).lower())
    m = max(len(a), len(b))
    return 1.0 - distance(a, b) / m if m else 0.0


# Words that sound the same. The recogniser prefers the commoner one, which is rarely what somebody asks in a museum.
_SAME_SOUND = {"damn": "dam", "damned": "dam", "damns": "dams", "currant": "current", "currants": "currents", "waive": "wave", "waives": "waves", "plain": "plane", "plains": "planes",
               "wail": "whale", "wails": "whales", "quarts": "quartz", "cole": "coal", "kohl": "coal", "belle": "bell", "belles": "bells", "leaver": "lever", "leavers": "levers",
               "hoarse": "horse", "corps": "core", "gneiss": "nice"}


class SpellingRepair:
    """Puts names back the way the museum writes them: "Vizves Varaya" becomes "Visvesvaraya"."""

    def __init__(self, terms: list[str]):
        self._by_key: dict[str, list[str]] = {}
        self._plain = {w.lower() for t in terms for w in words(t)}
        for t in terms:
            k = key("".join(words(t)))
            if len(k) >= 4 or (len(t) >= 5 and len(k) >= 3):
                self._by_key.setdefault(k, []).append(t)

    def _find(self, phrase: str) -> tuple[float, str] | None:
        k = key("".join(words(phrase)))
        best = None
        keys = [k] + ([o for o in self._by_key if len(k) >= 5 and o != k and distance(k, o, 1) <= 1] if len(k) >= 5 else [])
        for o in keys:
            for t in self._by_key.get(o, []):
                s = likeness("".join(words(phrase)), "".join(words(t))) + (0.12 if o == k else 0.0)
                if best is None or s > best[0]:
                    best = (s, t)
        return best

    def __call__(self, text: str) -> str:
        # only when the documents know the one word and not the other
        text = re.sub(r"[A-Za-z]+", lambda m: _SAME_SOUND[w] if (w := m[0].lower()) in _SAME_SOUND and w not in self._plain and _SAME_SOUND[w] in self._plain else m[0], text)
        if not self._by_key:
            return text
        spans = [(m.start(), m.end()) for m in re.finditer(r"[A-Za-z][A-Za-z'’]*", text)]
        if not spans:
            return text
        common = common_words()

        def known(w: str) -> bool:
            return w.lower() in self._plain or w.lower() in common

        def score(i: int, n: int) -> tuple[float, str] | None:
            """Best name for the n words from i, or None when they are ordinary words."""
            if n < 1 or i + n > len(spans):
                return None
            chunk = text[spans[i][0] : spans[i + n - 1][1]]
            parts = [text[x:y] for x, y in spans[i : i + n]]
            if re.search(r"[.?!,;:]", chunk) or all(known(p) for p in parts):
                return None
            hit = self._find(chunk)
            return hit if hit and hit[0] >= (0.72 if n == 1 else 0.78) and hit[1].lower() != chunk.lower() else None

        out, pos, i = [], 0, 0
        while i < len(spans):
            for n in (4, 3, 2, 1):
                hit = score(i, n)
                if not hit:
                    continue
                # "M Vizves Varaya" also resembles the name, but less than "Vizves Varaya" alone does
                if any(h and h[0] > hit[0] for h in (score(i + 1, n - 1), score(i, n - 1))):
                    continue
                out += [text[pos : spans[i][0]], hit[1]]
                pos, i = spans[i + n - 1][1], i + n - 1
                break
            i += 1
        return "".join(out) + text[pos:]
