"""Spelling for Assamese. The recogniser hears the sounds well but spells them like its better-known languages: "হুৰ্জোৰ্" for
"সূৰ্যৰ". Here every unknown word is replaced by the word of the dictionary that sounds most like it, if one is close enough."""

from __future__ import annotations

import gzip
import re
import unicodedata
from functools import lru_cache

from ..paths import PACKAGE

_C = {
    "ক": "k", "খ": "K", "গ": "g", "ঘ": "G", "ঙ": "N", "ং": "N", "চ": "s", "ছ": "s", "জ": "z", "ঝ": "z", "য": "z", "ঞ": "n", "ট": "t", "ত": "t", "ৎ": "t", "ঠ": "T", "থ": "T", "ড": "d", "দ": "d",
    "ঢ": "D", "ধ": "D", "ণ": "n", "ন": "n", "প": "p", "ফ": "P", "ব": "b", "ভ": "B", "ম": "m", "ৰ": "r", "ল": "l", "ৱ": "w", "শ": "x", "ষ": "x", "স": "x", "হ": "h"}
_V = {"অ": "o", "আ": "a", "ই": "i", "ঈ": "i", "উ": "u", "ঊ": "u", "ঋ": "ri", "এ": "e", "ঐ": "oi", "ও": "o", "ঔ": "ou"}
_S = {"া": "a", "ি": "i", "ী": "i", "ু": "u", "ূ": "u", "ৃ": "ri", "ে": "e", "ৈ": "oi", "ো": "o", "ৌ": "ou"}
_COARSE = str.maketrans({"k": "k", "K": "k", "g": "k", "G": "k", "N": "n", "s": "s", "x": "s", "h": "s", "z": "z", "t": "t", "T": "t", "d": "t", "D": "t", "n": "n", "p": "p", "P": "p", "b": "p", "B": "p", "w": "p", "m": "m", "r": "r", "l": "l",
                          **{c: None for c in "aeiouy"}})
_NEAR = {frozenset(p): c for p, c in (("xh", 0.1), ("xs", 0.25), ("sh", 0.35), ("sz", 0.45), ("kK", 0.25), ("gG", 0.2), ("kg", 0.4), ("tT", 0.25), ("dD", 0.2), ("td", 0.35), ("pP", 0.35), ("bB", 0.2), ("bw", 0.2), ("pb", 0.45),
                                      ("ou", 0.25), ("ao", 0.35), ("ei", 0.35), ("ae", 0.5), ("nN", 0.2), ("nm", 0.5), ("zy", 0.35), ("rl", 0.6), ("nl", 0.5))}
_DROP = {"o": 0.22, "h": 0.4, "y": 0.35, "u": 0.55, "i": 0.55, "w": 0.45, "N": 0.4}


def sound(word: str) -> str:
    """How a word is said, one letter for each sound."""
    w, out, i = word, [], 0
    while i < len(w):
        c = w[i]
        if c in _C:
            s, i = _C[c], i + 1
            if i < len(w) and w[i] == "\u09bc":  # the dot: ড় and ঢ় are said as r, য় as y
                s, i = "y" if c == "য" else "r", i + 1
            out.append(s)
            if i < len(w) and w[i] in _S:
                out.append(_S[w[i]])
                i += 1
            elif i < len(w) and w[i] == "\u09cd":
                i += 1
            elif i < len(w) and s != "N":
                out.append("o")
            continue
        out.append(_V.get(c, ""))
        i += 1
    return re.sub(r"(.)\1", r"\1", "".join(out))


def _cost(a: str, b: str, limit: float) -> float:
    prev = [0.0]
    for c in b:
        prev.append(prev[-1] + _DROP.get(c, 0.8))
    for x in a:
        cur = [prev[0] + _DROP.get(x, 0.8)]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + _DROP.get(x, 0.8), cur[-1] + _DROP.get(y, 0.8), prev[j - 1] + (0.0 if x == y else _NEAR.get(frozenset((x, y)), 1.0))))
        if min(cur) > limit:
            return limit + 1
        prev = cur
    return prev[-1]


# What people ask in a museum or science centre. These win over rare words that sound alike.
COMMON = frozenset(unicodedata.normalize("NFC", w) for w in (
    "আছে নাই হয় নহয় আছিল আছিলে আছোঁ আছা আছেনে হ'ব হ'ল হ'লে হৈছে হৈছিল হোৱা হওক কৰে কৰা কৰিব কৰক কৰি কৰিছে কৰিলে কৰোঁ পাৰে পাৰি পাৰোঁ পাৰিব লাগে লাগিব লাগিবনে যায় যাব যাওক যাওঁ যাম আহে আহিব আহক আহিছে দিয়ে দিব দিয়ক দিয়া পায় পাম পাব "
    "খায় খাব খোৱা থাকে থাকিব চাব চাওক চাবলৈ চাওঁ জানে জানিব জানিবলৈ জানো সুধিব কওক ক'ব ক'বনে কোৱা বুলি দেখা দেখুৱায় দেখুৱাব শুনা ক'ত কেতিয়া কেনেকৈ কেনে কিয় কি কোন কোনটো কোনবোৰ কোনখন কিমান কিমানটা কাৰ কাক কিবা কোনো কিহৰ কিহে "
    "এই সেই এইটো সেইটো এইবোৰ সেইবোৰ ই ইয়াত ইয়াৰ ইয়াক তাত তাৰ তাক তেওঁ তেওঁৰ মই মোৰ মোক আমি আমাৰ আমাক আপুনি আপোনাৰ আপোনাক তুমি তোমাৰ আপোনালোকে আৰু বা কিন্তু যে যদি কাৰণ বাবে বিষয়ে লগত পৰা ওপৰত তলত আগত পিছত ভিতৰত বাহিৰত ওচৰত মাজত "
    "চাৰিওফালে সোঁফালে বাওঁফালে এটা এখন এজন দুটা দুই তিনি চাৰি পাঁচ ছয় সাত আঠ আঠটা ন দহ বিশ সকলো বহুত অলপ বেছি কম ডাঙৰ আটাইতকৈ সৰু ভাল ভালকৈ বেয়া নতুন পুৰণি প্ৰথম দ্বিতীয় আজি কালি কাইলৈ এতিয়া দিন মাহ বছৰ চন বজাত বজাৰ বজালৈ বজালৈকে সময় ঘণ্টা মিনিট "
    "খোলা বন্ধ টিকট টিকটৰ দাম টকা শিশু শিশুৰ ল'ৰা ছোৱালী মানুহ মানুহৰ মানুহে ছাত্ৰ ছাত্ৰী শিক্ষক পৰিয়াল বিজ্ঞান বিজ্ঞানৰ বিজ্ঞানী নগৰী নগৰীৰ নগৰীলৈ মহাকাশ মহাকাশৰ তৰা গ্ৰহ উপগ্ৰহ সৌৰজগত সৌৰজগতত পৃথিৱী পৃথিৱীৰ সূৰ্য সূৰ্যৰ চন্দ্ৰ চন্দ্ৰত জোন আকাশ পানী পানীৰ "
    "বতাহ বতাহৰ বৰষুণ জুই পোহৰ শব্দ বিজুলী শক্তি যন্ত্ৰ যন্ত্ৰটো যন্ত্ৰটোৰ গছ গছৰ ফুল চৰাই জন্তু হাতী গঁড় মাছ নদী নদীৰ ব্ৰহ্মপুত্ৰ ব্ৰহ্মপুত্ৰৰ অসম অসমৰ গুৱাহাটী গুৱাহাটীত ভাৰত ভাৰতৰ শৌচালয় প্ৰৱেশ দুৱাৰ গাড়ী ঠাই ঠাইত ঘৰ ঘৰটো ঘৰটোত ঘৰত মহলা মহলাত মহলালৈ কোঠা "
    "চিনেমা ছবি প্ৰদৰ্শনী গেলেৰী গেলেৰীত সংগ্ৰহালয় কেণ্টিন কেণ্টিনখন চাহ খাদ্য নমস্কাৰ ধন্যবাদ স্বাগতম অনুগ্ৰহ ক্ষমা সহায় সহায়ত কাম কামৰ কথা নাম উত্তৰ প্ৰশ্ন ওজন উচ্চতা দীঘল বেগ দূৰ দূৰত ঘূৰে ঘূৰা চলে চলা উৰে উৰা জ্বলে সৃষ্টি উৎপন্ন নিৰ্মাণ আৱিষ্কাৰ শেষত আকৌ এবাৰ "
    "নেকি নে হৃদপিণ্ড হৃদপিণ্ডই তেজ মগজু দেহ শৰীৰ ৰোগ ডাক্তৰ কম্পিউটাৰ ৰকেট ইঞ্জিন নাপালোঁ ৰখা ডাল ভাঙে"
).split())


class Speller:
    LOOSE = 0.2  # allowed difference for each sound

    def __init__(self) -> None:
        self.words = set(gzip.decompress((PACKAGE / "data" / "words_as.txt.gz").read_bytes()).decode().split("\n"))
        self._by: dict[str, list[tuple[str, str]]] = {}
        for w in sorted(self.words):
            s = sound(w)
            self._by.setdefault(s.translate(_COARSE), []).append((s, w))
        self._common = [(sound(w), w) for w in sorted(COMMON)]

    @lru_cache(maxsize=4096)  # noqa: B019
    def usual(self, word: str) -> tuple[float, str] | None:
        """An everyday word that sounds nearly the same."""
        if word in COMMON:
            return 0.0, word
        s = sound(word)
        best = None
        limit = 0.13 * max(4, len(s))
        for t, w in self._common:
            if abs(len(t) - len(s)) <= 2 and (d := _cost(s, t, limit)) <= limit and (best is None or d < best[0]):
                best = (d, w)
        return best

    @lru_cache(maxsize=4096)  # noqa: B019  (one speller lives as long as the app)
    def best(self, word: str) -> tuple[float, str] | None:
        s = sound(word)
        k = s.translate(_COARSE)
        if not s:
            return None
        limit, best = self.LOOSE * max(4, len(s)), None
        keys = {k} | ({k[:i] + k[i + 1 :] for i in range(len(k))} if len(k) > 2 else set())
        if len(k) > 1:
            keys |= {k[:i] + c + k[i:] for i in range(len(k) + 1) for c in "ksztnpmrl"}
        for key in keys:
            for t, w in self._by.get(key, ()):
                if abs(len(t) - len(s)) > 3:
                    continue
                d = _cost(s, t, limit if best is None else best[0]) + (0.0 if key == k else 0.35)
                if d <= limit and (best is None or (d, abs(len(w) - len(word))) < (best[0], abs(len(best[1]) - len(word)))):
                    best = (d, w)
        return best

    def __call__(self, text: str) -> str:
        text = unicodedata.normalize("NFC", text)
        ws = text.split()
        out, i = [], 0
        while i < len(ws):
            w = ws[i].strip(".,?!।'")
            tail = ws[i][len(ws[i].rstrip(".,?!।")) :]
            if not re.search(r"[\u0985-\u09b9\u09f0\u09f1]", w):
                out.append(ws[i])
                i += 1
                continue
            nxt = ws[i + 1].strip(".,?!।'") if i + 1 < len(ws) and not tail else ""
            whole, first = self.usual(w + nxt) if nxt and w not in COMMON and nxt not in COMMON else None, self.usual(w)
            if whole and whole[0] < (first[0] if first else 1.0) + 0.3:
                out.append(whole[1] + ws[i + 1][len(ws[i + 1].rstrip(".,?!।")) :])
                i += 2
                continue
            if first or w in self.words:
                out.append((first[1] if first else w) + tail)
                i += 1
                continue
            one = self.best(w.rstrip("\u09cd"))
            if i + 1 < len(ws) and not tail and ws[i + 1].strip(".,?!।") not in self.words:  # one word heard as two
                two = self.best(w.rstrip("\u09cd") + ws[i + 1].strip(".,?!।").rstrip("\u09cd"))
                other = self.best(ws[i + 1].strip(".,?!।").rstrip("\u09cd"))
                if two and two[0] < (one[0] if one else 1.2) + (other[0] if other else 1.2):
                    out.append(two[1] + ws[i + 1][len(ws[i + 1].rstrip(".,?!।")) :])
                    i += 2
                    continue
            out.append((one[1] if one else w.rstrip("\u09cd")) + tail)
            i += 1
        return " ".join(out)


@lru_cache(maxsize=1)
def speller() -> Speller:
    return Speller()
