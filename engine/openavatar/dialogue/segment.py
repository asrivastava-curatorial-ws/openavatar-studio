"""Cuts the model's stream of words into pieces to speak. The first piece is short, so the voice starts early."""

from __future__ import annotations

import re

from ..tts.translit import LETTERS

_END = re.compile(r"([.?!…।॥]+[\"'”’)\]]*)(\s+|$)|\n+")
_SOFT = re.compile(r"[,;:](?=\s)|\s[–—](?=\s)")
_ABBR = re.compile(r"(?:\b(?:Dr|Mr|Mrs|Ms|Prof|Sr|Jr|St|No|vs|approx|Fig|Rs|Co|Ltd|e\.g|i\.e|etc|a\.m|p\.m)|\b[A-Z])\.$"
                   # initials in Indian scripts: ಸರ್ ಎಂ. ವಿಶ್ವೇಶ್ವರಯ್ಯ
                   + "|(?:^|[\\s(.])(?:" + "|".join(sorted({x for v in LETTERS.values() for x in v} | {"डॉ", "ಡಾ", "ড", "प्रो", "ಪ್ರೊ", "रु", "ರೂ"}, key=len, reverse=True)) + ")\\.$")


class Segmenter:
    def __init__(self, quick: bool = True, first_min: int = 24, first_max: int = 120, later_max: int = 260):
        self._buf = ""
        self._count = 0
        self._quick, self._first_min, self._first_max, self._later_max = quick, first_min, first_max, later_max

    def _cut(self, at: int) -> str | None:
        piece, self._buf = self._buf[:at].strip(), self._buf[at:].lstrip()
        if not re.search(r"\w", piece):
            return None
        self._count += 1
        return piece

    def _next(self, final: bool) -> int | None:
        b = self._buf
        for m in _END.finditer(b):
            if m.end() == len(b) and not final and not m[0].startswith("\n"):
                break  # "3." may become "3.5": wait for the next character
            if m[1] and m[1][0] == "." and _ABBR.search(b[: m.start() + 1]):
                continue
            if m.start() + len(m[1] or "") < 2:
                continue
            return m.end()
        if self._quick and self._count == 0:
            for m in _SOFT.finditer(b):
                if m.end() >= self._first_min:
                    return m.end()
        limit = self._first_max if self._quick and self._count == 0 else self._later_max
        if len(b) > limit:
            soft = [m.end() for m in _SOFT.finditer(b[:limit])]
            if soft and soft[-1] > limit * 0.4:
                return soft[-1]
            space = b.rfind(" ", 0, limit)
            if space > limit * 0.4:
                return space
        return None

    def feed(self, text: str) -> list[str]:
        self._buf += text
        out = []
        while (at := self._next(False)) is not None:
            if p := self._cut(at):
                out.append(p)
        return out

    def finish(self) -> list[str]:
        out = []
        while self._buf.strip():
            at = self._next(True) or len(self._buf)
            if p := self._cut(at):
                out.append(p)
        return out


def split(text: str) -> list[str]:
    """Pieces of a finished text, such as a prepared answer."""
    s = Segmenter(quick=False)
    return s.feed(text) + s.finish()
