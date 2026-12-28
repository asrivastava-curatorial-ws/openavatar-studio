"""Reads documents into pages of clean text. PDF, Word, PowerPoint, Excel/CSV, web pages, Markdown and plain text."""

from __future__ import annotations

import csv
import io
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import zipfile
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree as ET

log = logging.getLogger("openavatar.knowledge")

KINDS = {".pdf": "pdf", ".docx": "docx", ".pptx": "pptx", ".xlsx": "xlsx", ".csv": "csv", ".tsv": "csv", ".html": "html", ".htm": "html", ".md": "text", ".txt": "text"}
MAX_UNPACKED = 400 * 1024 * 1024
PDF_LOCK = threading.RLock()  # PDFium must never be used by two threads at once
HIDDEN: dict = {"creationflags": 0x08000000} if sys.platform == "win32" else {}  # no black window for a helper program
GET_TESSERACT = {"win32": "https://github.com/UB-Mannheim/tesseract/wiki, with Hindi and Kannada chosen during its set-up", "darwin": "brew install tesseract tesseract-lang"}.get(sys.platform, "sudo apt install tesseract-ocr tesseract-ocr-hin tesseract-ocr-kan")


class ParseError(ValueError):
    """The message is shown to the curator."""


@dataclass
class Page:
    number: int
    text: str  # headings are marked with a leading "# "


Progress = Callable[[float, str], None]


def read(path: Path, kind: str, progress: Progress = lambda _f, _t: None) -> tuple[list[Page], str]:
    """All pages, and a note for the curator (empty when all is well)."""
    fn = {"pdf": _pdf, "docx": _docx, "pptx": _pptx, "xlsx": _xlsx, "csv": _csv, "html": _html, "text": _text}[kind]
    pages, note = fn(path, progress)
    pages = [Page(p.number, t) for p in pages if (t := _clean(p.text))]
    if not pages:
        raise ParseError(note or "No readable text was found in this file.")
    return pages, note


def _clean(t: str) -> str:
    t = t.replace("\r\n", "\n").replace("\r", "\n").replace("\u00ad", "").replace("\ufffe", "").replace("\x00", "").replace("\u00a0", " ")
    for a, b in (("ﬁ", "fi"), ("ﬂ", "fl"), ("ﬀ", "ff"), ("ﬃ", "ffi"), ("ﬄ", "ffl")):
        t = t.replace(a, b)
    t = re.sub(r"[ \t]+", " ", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


# ------------------------------------------------------------------ PDF
def _pdf(path: Path, progress: Progress) -> tuple[list[Page], str]:
    import pypdfium2 as pdfium

    with PDF_LOCK:
        try:
            doc = pdfium.PdfDocument(path)
        except pdfium.PdfiumError as e:
            raise ParseError("This PDF is protected by a password." if "assword" in str(e) else "This PDF is damaged and cannot be opened.") from e
        count = len(doc)
    try:
        raw: list[str] = []
        for i in range(count):
            with PDF_LOCK:
                page = doc[i]
                tp = page.get_textpage()
                raw.append(_mark_large_lines(tp))
                tp.close()
                page.close()
            progress((i + 1) / count * 0.5, f"Reading page {i + 1} of {count}")
        blank = [i for i, t in enumerate(raw) if len(t.replace(_BIG, "").strip()) < 25]
        odd = [i for i, t in enumerate(raw) if i not in blank and garbled(t)]
        todo, note = blank + odd, ""
        if todo:
            ocr = _Ocr.find()
            if ocr:
                for n, i in enumerate(todo):
                    progress(0.5 + 0.5 * n / len(todo), f"Reading the picture of page {i + 1}")
                    with PDF_LOCK:
                        page = doc[i]
                        picture = page.render(scale=300 / 72, grayscale=True).to_pil()
                        page.close()
                    better = ocr.read(picture)
                    if len(better.strip()) > (0 if i in odd else 25):
                        raw[i] = better
                note = f"{len(todo)} scanned page{'s' if len(todo) > 1 else ''} read from pictures. Please check a few answers."
            elif len(todo) > len(raw) * 0.2:
                what = "scanned pictures" if len(blank) >= len(odd) else "an old Indian-language font that is not Unicode"
                note = f"{len(todo)} of {len(raw)} pages are {what}. Install the free Tesseract program to read them: {GET_TESSERACT}"
                for i in odd:
                    raw[i] = ""
        return [Page(i + 1, _headings(t)) for i, t in enumerate(_drop_running_lines(raw))], note
    finally:
        with PDF_LOCK:
            doc.close()


_BIG = "\ue0f0"  # private mark at the start of a line that is set in larger or bolder type


def _mark_large_lines(tp) -> str:
    """The page's text, with lines in larger type than the running text marked as possible headings."""
    import ctypes

    import pypdfium2.raw as raw

    text = tp.get_text_range()
    lines, at = [], 0
    for x in re.split(r"(\r\n|\n|\r)", text):
        if x.strip("\r\n"):
            lines.append((at, x))
        at += len(x)
    if len(lines) < 2:
        return text
    box, info = raw.FS_RECTF(), []
    for start, x in lines:
        spots = [start + i for i, ch in enumerate(x) if ch.isalnum()]
        heights, bold = [], 0
        for i in spots[:: max(1, len(spots) // 5)][:6]:
            if raw.FPDFText_GetLooseCharBox(tp, i, ctypes.byref(box)):
                heights.append(abs(box.top - box.bottom))
            bold += raw.FPDFText_GetFontWeight(tp, i) >= 600
        info.append((sorted(heights)[len(heights) // 2] if heights else 0.0, bold * 2 > len(spots[:6]) > 0, len(x)))
    sized = sorted((h, n) for h, _, n in info if h > 0)
    if not sized:
        return text
    half, seen, body = sum(n for _, n in sized) / 2, 0, sized[-1][0]
    for h, n in sized:
        seen += n
        if seen >= half:
            body = h
            break
    mostly_bold = sum(n for _, b, n in info if b) > sum(n for *_, n in info) / 2
    out, last = [], 0
    for (start, x), (h, bold, _) in zip(lines, info, strict=True):
        s = x.strip()
        if (h > body * 1.12 or (bold and not mostly_bold)) and len(s) <= 110 and len(s.split()) <= 16 and re.search(r"\w{2}", s) and not (s[-1] in ".;,।" and h <= body * 1.3):
            out += [text[last:start], _BIG]
            last = start
    return "".join([*out, text[last:]])


def garbled(t: str) -> bool:
    """Old Kannada and Hindi fonts (Nudi, Kruti Dev) store Latin letters that only look right in that font."""
    letters = [c for c in t if c.isalpha()]
    if len(letters) < 80:
        return False
    if any(0xE000 <= ord(c) <= 0xF8FF for c in t) and sum(0xE000 <= ord(c) <= 0xF8FF for c in t) > len(t) * 0.05:
        return True
    latin = [c for c in letters if c.isascii() or 0xC0 <= ord(c) <= 0x24F]
    if len(latin) < len(letters) * 0.6:
        return False
    accents = sum(not c.isascii() for c in latin) / len(latin)
    vowels = sum(c in "aeiouAEIOU" for c in latin) / len(latin)
    ws = re.findall(r"\S+", t)
    broken = sum(bool(re.search(r"[A-Za-z][^\w\s'’\-./,&()@:]+[A-Za-z]", w)) for w in ws) / max(1, len(ws))
    return accents > 0.12 or vowels < 0.2 or broken > 0.18


def tesseract() -> str | None:
    """The program that reads pictures of text, if it is there. Its Windows installer does not tell the system about it."""
    places = [Path(os.environ[v]) / "Tesseract-OCR" / "tesseract.exe" for v in ("PROGRAMFILES", "LOCALAPPDATA") if v in os.environ]
    return shutil.which("tesseract") or next((str(p) for p in places if p.is_file()), None)


class _Ocr:
    def __init__(self, exe: str, langs: str):
        self.exe, self.langs = exe, langs

    @classmethod
    def find(cls) -> _Ocr | None:
        exe = tesseract()
        if not exe:
            return None
        try:
            have = subprocess.run([exe, "--list-langs"], capture_output=True, stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace", timeout=10, **HIDDEN).stdout.split()
        except (OSError, subprocess.SubprocessError):
            return None
        langs = [x for x in ("eng", "hin", "kan") if x in have]
        return cls(exe, "+".join(langs)) if langs else None

    def read(self, image) -> str:
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "page.png"
            image.save(f)
            try:
                return subprocess.run([self.exe, str(f), "-", "-l", self.langs, "--psm", "3"], capture_output=True, stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace", timeout=120, **HIDDEN).stdout
            except (OSError, subprocess.SubprocessError) as e:
                log.warning("text recognition failed: %s", e)
                return ""


def _drop_running_lines(pages: list[str]) -> list[str]:
    """Remove headers, footers and page numbers, which repeat on most pages."""
    norm = lambda s: re.sub(r"\d+", "#", s.replace(_BIG, "").strip().lower())  # noqa: E731
    split = [p.replace("\r", "").split("\n") for p in pages]
    if len(pages) >= 4:
        seen = Counter(norm(x) for ls in split for x in {*ls[:3], *ls[-3:]} if x.strip())
        often = {k for k, n in seen.items() if n >= max(3, len(pages) * 0.5) and len(k) < 120}
        split = [[x for j, x in enumerate(ls) if not (norm(x) in often and (j < 3 or j >= len(ls) - 3))] for ls in split]
    return ["\n".join(x for x in ls if not re.fullmatch(r"\s*(?:page\s*)?\d{1,4}(?:\s*(?:/|of)\s*\d{1,4})?\s*", x, re.I)) for ls in split]


def _headings(t: str) -> str:
    """Mark headings. Larger type decides where the PDF has it; otherwise short lines before a longer paragraph count."""
    lines = t.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    by_size = any(x.startswith(_BIG) for x in lines)
    out: list[str] = []
    for i, x in enumerate(lines):
        big, s = x.startswith(_BIG), x.replace(_BIG, "").strip()
        nxt = next((y.replace(_BIG, "").strip() for y in lines[i + 1 : i + 3] if y.strip()), "")
        words = s.split()
        if by_size:
            title = big and bool(s)
            if title and out and out[-1].startswith("\n# ") and len(out[-1]) + len(s) < 150:  # a heading over two lines
                out[-1] = out[-1].rstrip("\n") + f" {s}\n"
                continue
        else:
            title = bool(s) and len(s) <= 70 and len(words) <= 10 and s[-1] not in ".,;:-।" and len(nxt) > len(s) * 1.4 and (
                s.isupper() or re.match(r"^\d+(\.\d+)*\.?\s+\S", s) is not None or sum(w[:1].isupper() for w in words) >= max(1, len(words) * 0.6)
                or (not s.isascii() and len(words) <= 6) or (s[:1].isupper() and 2 <= len(words) <= 8 and len(nxt) > 60))
            prev = out[-1] if out else ""
            # a line that continues the sentence before it is not a heading
            if title and prev.strip() and not prev.startswith("\n#") and prev.strip()[-1] not in ".?!:।":
                title = False
        out.append(f"\n# {s}\n" if title else x.replace(_BIG, ""))
    text = "\n".join(out)
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # words split at the line end
    return re.sub(r"(?<![.?!:।\n])\n(?![\n#•▪\-*\d])", " ", text)  # join wrapped lines


# ------------------------------------------------------------------ Office files
def _open_zip(path: Path) -> zipfile.ZipFile:
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile as e:
        raise ParseError("This file is damaged and cannot be opened.") from e
    if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
        raise ParseError("This file is too large when unpacked.")
    return z


def _xml(z: zipfile.ZipFile, name: str) -> ET.Element:
    raw = z.read(name)
    if b"<!DOCTYPE" in raw[:4096] or b"<!ENTITY" in raw:
        raise ParseError("This file contains unsafe content.")
    return ET.fromstring(raw)  # noqa: S314  (entities are refused above)


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def _docx(path: Path, progress: Progress) -> tuple[list[Page], str]:
    with _open_zip(path) as z:
        try:
            body = _xml(z, "word/document.xml").find(f"{_W}body")
        except KeyError as e:
            raise ParseError("This is not a Word document.") from e
    pages, cur, n = [], [], 1
    for el in body if body is not None else []:
        if el.tag == f"{_W}tbl":
            for row in el.iter(f"{_W}tr"):
                cells = ["".join(t.text or "" for t in c.iter(f"{_W}t")).strip() for c in row.iter(f"{_W}tc")]
                cur.append(" | ".join(c for c in cells if c))
            continue
        if el.tag != f"{_W}p":
            continue
        parts = []
        for r in el.iter():
            if r.tag == f"{_W}t":
                parts.append(r.text or "")
            elif r.tag == f"{_W}tab":
                parts.append(" ")
            elif r.tag == f"{_W}lastRenderedPageBreak" or (r.tag == f"{_W}br" and r.get(f"{_W}type") == "page"):
                pages.append(Page(n, "\n".join(cur)))
                cur, n = [], n + 1
        text = "".join(parts).strip()
        style = el.find(f"{_W}pPr/{_W}pStyle")
        head = style is not None and re.match(r"(?i)(heading|title)", style.get(f"{_W}val", ""))
        cur.append(("\n# " if head else "") + text)
    pages.append(Page(n, "\n".join(cur)))
    progress(1.0, "Read")
    return pages, ""


def _pptx(path: Path, progress: Progress) -> tuple[list[Page], str]:
    out = []
    with _open_zip(path) as z:
        names = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=lambda n: int(re.findall(r"\d+", n)[0]))
        for i, name in enumerate(names, 1):
            paras = ["".join(t.text or "" for t in p.iter(f"{_A}t")).strip() for p in _xml(z, name).iter(f"{_A}p")]
            paras = [p for p in paras if p]
            if paras:
                out.append(Page(i, "# " + "\n".join(paras)))
            progress(i / len(names), f"Reading slide {i}")
    return out, ""


def _rows_to_text(rows: list[list[str]]) -> str:
    """Each row becomes a sentence with its column names, so that a row makes sense on its own."""
    rows = [[c.strip() for c in r] for r in rows if any(c.strip() for c in r)]
    if not rows:
        return ""
    head = rows[0]
    if len(rows) < 2 or len([h for h in head if h]) < 2:
        return "\n".join(", ".join(c for c in r if c) for r in rows)
    return "\n\n".join("; ".join(f"{h}: {c}" if h else c for h, c in zip(head, r, strict=False) if c) + "." for r in rows[1:])


def _xlsx(path: Path, progress: Progress) -> tuple[list[Page], str]:
    out = []
    with _open_zip(path) as z:
        shared = ["".join(t.text or "" for t in si.iter(f"{_S}t")) for si in _xml(z, "xl/sharedStrings.xml")] if "xl/sharedStrings.xml" in z.namelist() else []
        names = sorted((n for n in z.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)), key=lambda n: int(re.findall(r"\d+", n)[0]))
        for i, name in enumerate(names, 1):
            rows = []
            for row in _xml(z, name).iter(f"{_S}row"):
                cells: dict[int, str] = {}
                for c in row.iter(f"{_S}c"):
                    letters = re.match(r"[A-Z]+", c.get("r", "A"))
                    col = 0
                    for ch in letters[0] if letters else "A":
                        col = col * 26 + ord(ch) - 64
                    v, inline = c.find(f"{_S}v"), c.find(f"{_S}is")
                    if inline is not None:
                        cells[col] = "".join(t.text or "" for t in inline.iter(f"{_S}t"))
                    elif v is not None and v.text:
                        cells[col] = shared[int(v.text)] if c.get("t") == "s" and v.text.isdigit() and int(v.text) < len(shared) else v.text
                if cells:
                    rows.append([cells.get(k, "") for k in range(1, max(cells) + 1)])
            out.append(Page(i, _rows_to_text(rows)))
            progress(i / len(names), f"Reading sheet {i}")
    return out, ""


def _csv(path: Path, progress: Progress) -> tuple[list[Page], str]:
    text = _decode(path.read_bytes())
    try:
        dialect: type[csv.Dialect] | csv.Dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    return [Page(1, _rows_to_text(list(csv.reader(io.StringIO(text), dialect))))], ""


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig",):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("cp1252", errors="replace")


def _text(path: Path, progress: Progress) -> tuple[list[Page], str]:
    t = _decode(path.read_bytes())
    return [Page(1, re.sub(r"(?m)^#{1,6}\s*(.+?)\s*#*$", r"\n# \1", t))], ""


class _Html(HTMLParser):
    SKIP = {"script", "style", "nav", "footer", "header", "noscript", "svg", "form", "button"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        elif tag in ("h1", "h2", "h3", "h4", "title"):
            self.out.append("\n\n# ")
        elif tag in ("p", "div", "br", "tr", "section", "article", "li"):
            self.out.append("\n")
        elif tag in ("td", "th"):
            self.out.append(" ")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self._skip = max(0, self._skip - 1)
        elif tag in ("h1", "h2", "h3", "h4", "title", "p"):
            self.out.append("\n\n")

    def handle_data(self, data):
        if not self._skip:
            self.out.append(re.sub(r"\s+", " ", data))


def _html(path: Path, progress: Progress) -> tuple[list[Page], str]:
    p = _Html()
    p.feed(_decode(path.read_bytes()))
    return [Page(1, "".join(p.out))], ""
