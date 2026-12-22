"""The knowledge store: takes documents in, keeps them searchable, and finds the passages that answer a question."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .. import languages
from ..db import Database, new_id
from . import parse, phonetic
from .embed import Embedder, LetterGroups

log = logging.getLogger("openavatar.knowledge")

_STOP = {
    "en": LetterGroups._STOP | frozenset("me my we our they them their he she his her not no yes please any some more very just than then so if also into over under up down out off".split()),
    "hi": frozenset("है हैं था थी थे का की के को में से पर और या क्या यह ये वह वो कि तो ने भी ही हो एक इस उस कैसे कब कहाँ कहां कौन क्यों कितना कितने कितनी मुझे मैं हम आप बताओ बताइए बारे करता करती करते होता होती होते गया गई गए जी".split()),
    "as": frozenset("এই সেই আৰু বা কি কোন ক'ত কেতিয়া কেনেকৈ কিয় কিমান এটা এটি এখন আছে নাই হয় নহয় বিষয়ে কওক মোক মই আপুনি আমি কৰে কৰা হ'ল আছিল ইয়াত তাত ই সি যে ৰ পৰা লৈ দিয়া হৈ".split()),
    "kn": frozenset("ಈ ಆ ಮತ್ತು ಅಥವಾ ಏನು ಯಾವ ಯಾರು ಎಲ್ಲಿ ಯಾವಾಗ ಹೇಗೆ ಏಕೆ ಯಾಕೆ ಎಷ್ಟು ಒಂದು ಇದು ಅದು ಇದೆ ಇವೆ ಬಗ್ಗೆ ಹೇಳಿ ತಿಳಿಸಿ ನನಗೆ ನಾನು ನೀವು ಮಾಡುತ್ತದೆ ಆಗಿದೆ ಅವರು ಇಲ್ಲಿ ಅಲ್ಲಿ".split()),
}
_ALL_STOP = frozenset().union(*_STOP.values())


@dataclass
class Hit:
    chunk: int
    document: str
    title: str
    page: int
    heading: str
    text: str
    score: float


@dataclass
class Found:
    hits: list[Hit] = field(default_factory=list)
    confidence: float = 0.0  # 0..1: how sure we are that the passages are about the question


@dataclass
class Faq:
    id: str
    question: str
    answer: str
    lang: str


def _stem(w: str) -> str:
    """Enough English stemming for search: engines, engineering, engineered -> engine-."""
    for s in ("ingly", "edly", "ations", "ation", "ings", "ing", "ies", "ied", "ers", "er", "ed", "es", "s", "ly", "e", "y"):
        if w.endswith(s) and len(w) - len(s) >= 4:
            return w[: -len(s)]
    return w


def index_text(heading: str, text: str) -> str:
    body = f"{heading}\n{text}".lower()
    ws = languages.words(f"{heading} {text}")
    keys = {k for w in ws if len(w) >= 4 and w.lower() not in _ALL_STOP and len(k := phonetic.key(w)) >= 4}
    pairs = {k for a, b in zip(ws, ws[1:], strict=False) if a[:1].isupper() and b[:1].isupper() and len(k := phonetic.key(a + b)) >= 5}
    return body + "\n" + " ".join("zz" + k for k in sorted(keys | pairs))


def chunk_pages(pages: list[parse.Page], size: int = 850) -> list[tuple[int, str, str]]:
    """(page, heading, text) pieces of about 130 words. Headings travel with their text; the last sentence repeats."""
    out: list[tuple[int, str, str]] = []
    heading, buf, page = "", "", pages[0].number if pages else 1

    def flush(keep_tail: bool) -> str:
        nonlocal buf
        t = buf.strip()
        if len(t) > 20 or (t and re.search(r"\w{3,}", t)):
            out.append((page, heading, t))
        tail = ""
        if keep_tail and t:
            last = re.split(r"(?<=[.?!।])\s+", t)[-1]
            tail = last if len(last) < 220 else ""
        buf = ""
        return tail

    for p in pages:
        if buf and p.number != page:  # every passage belongs to one page, so that the shown page is the right one
            done, _, rest = (buf.rstrip(), "", "") if buf.rstrip()[-1:] in ".?!।|:" else (*buf.rstrip().rpartition(". ")[:2], buf.rstrip().rpartition(". ")[2])
            buf = done
            flush(False)
            buf, page = rest, p.number  # a sentence that runs over the page break stays in one piece
        for para in re.split(r"\n\s*\n|\n(?=# )", p.text):
            para = para.strip()
            if not para:
                continue
            if para.startswith("# "):
                first, _, rest = para[2:].partition("\n")
                flush(False)
                heading, page, para = first.strip()[:160], p.number, rest.strip()
                if not para:
                    continue
            if not buf:
                page = p.number
            for sent in re.split(r"(?<=[.?!।])\s+(?=\S)", para):
                while len(sent) > size * 1.6:  # tables and lists without full stops
                    cut = sent.rfind(" ", 0, size)
                    cut = cut if cut > size // 2 else size
                    buf = f"{buf} {sent[:cut]}".strip()
                    flush(False)
                    page, sent = p.number, sent[cut:].strip()
                if len(buf) + len(sent) > size and buf:
                    tail = flush(True)
                    buf, page = tail, p.number
                buf = f"{buf} {sent}".strip()
            buf += "\n"
    flush(False)
    return out


_TITLE_WORD = r"[A-Z][a-zA-Z'’\-]+"


def find_terms(pages: list[parse.Page]) -> Counter[str]:
    """Names and special words of a document, for spelling repair."""
    text = "\n".join(p.text for p in pages)
    common = phonetic.common_words()
    out: Counter[str] = Counter()
    for m in re.finditer(rf"(?<![.?!।]\s)(?<!^)\b({_TITLE_WORD}(?:\s+(?:of|the|and)?\s*{_TITLE_WORD}){{0,3}})", text, re.M):
        t = re.sub(r"\s+", " ", m[1]).strip()
        ws = t.split()
        while ws and ws[0].lower() in ("the", "a", "an", "in", "on", "at", "this", "it", "he", "she", "sir", "dr", "mr", "mrs", "of", "and"):
            ws = ws[1:]
        if ws and any(w.lower() not in common for w in ws):
            out[" ".join(ws)] += 1
    for w in re.findall(rf"\b{_TITLE_WORD}\b", text):
        if w.lower() not in common and len(w) >= 4:
            out[w] += 1
    return Counter(dict(out.most_common(1500)))


class KnowledgeStore:
    MAX_FILE = 200 * 1024 * 1024

    def __init__(self, db: Database, folder: Path):
        self.db, self.folder = db, folder
        self.embedder: Embedder = LetterGroups()
        self.progress: dict[str, dict] = {}
        self._matrix: dict[tuple[str, str], tuple[np.ndarray, np.ndarray]] = {}
        self._repair: dict[tuple[str, ...], phonetic.SpellingRepair] = {}
        self._faq_vec: dict[tuple[str, str], np.ndarray] = {}
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._worker: asyncio.Task | None = None

    # life cycle ----------------------------------------------------------------------------------
    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self.db.run("UPDATE documents SET status='queued' WHERE status IN ('reading','indexing')")
        for d in self.db.all("SELECT id FROM documents WHERE status='queued' ORDER BY created"):
            self._queue.put_nowait(d["id"])
        self._worker = asyncio.create_task(self._work(), name="knowledge")

    async def stop(self) -> None:
        if self._worker:
            self._worker.cancel()
            await asyncio.gather(self._worker, return_exceptions=True)

    def use(self, embedder: Embedder) -> None:
        if embedder.id != self.embedder.id:
            self._matrix.clear()
            self._faq_vec.clear()
        self.embedder = embedder

    # collections and documents -------------------------------------------------------------------
    def collections(self) -> list[dict]:
        return self.db.all("""SELECT c.*, (SELECT count(*) FROM documents d WHERE d.collection_id=c.id) documents,
          (SELECT count(*) FROM faqs f WHERE f.collection_id=c.id) faqs FROM collections c ORDER BY c.created""")

    def create_collection(self, name: str, description: str = "") -> str:
        cid = new_id()
        self.db.run("INSERT INTO collections VALUES(?,?,?,?)", (cid, name.strip()[:120] or "Untitled", description[:500], time.time()))
        return cid

    def delete_collection(self, cid: str) -> None:
        for d in self.db.all("SELECT id FROM documents WHERE collection_id=?", (cid,)):
            self.delete_document(d["id"])
        self.db.run("DELETE FROM collections WHERE id=?", (cid,))
        self._forget(cid)

    def documents(self, cid: str) -> list[dict]:
        rows = self.db.all("SELECT * FROM documents WHERE collection_id=? ORDER BY created", (cid,))
        return [{**r, "progress": self.progress.get(r["id"])} for r in rows]

    def file(self, doc: dict) -> Path:
        return self.folder / f"{doc['id']}{Path(doc['filename']).suffix.lower()}"

    def _enqueue(self, did: str) -> None:
        """Uploads arrive on worker threads; the queue belongs to the event loop."""
        try:
            here = asyncio.get_running_loop()
        except RuntimeError:
            here = None
        if self._loop is None or here is self._loop:
            self._queue.put_nowait(did)
        else:
            self._loop.call_soon_threadsafe(self._queue.put_nowait, did)

    async def settled(self) -> None:
        """Wait until every document has been read."""
        await asyncio.sleep(0.05)
        await self._queue.join()

    def add_document(self, cid: str, filename: str, raw: bytes) -> str:
        name = Path(filename.replace("\\", "/")).name[:200] or "document"
        kind = parse.KINDS.get(Path(name).suffix.lower())
        if kind is None:
            raise parse.ParseError("This file type is not supported. Use PDF, Word, PowerPoint, Excel, CSV, HTML, Markdown or plain text.")
        if len(raw) > self.MAX_FILE:
            raise parse.ParseError("This file is larger than 200 MB.")
        if not self.db.one("SELECT 1 FROM collections WHERE id=?", (cid,)):
            raise parse.ParseError("This collection no longer exists.")
        sha = hashlib.sha256(raw).hexdigest()
        if self.db.one("SELECT 1 FROM documents WHERE collection_id=? AND sha256=?", (cid, sha)):
            raise parse.ParseError("This file is already in the collection.")
        did = new_id()
        (self.folder / f"{did}{Path(name).suffix.lower()}").write_bytes(raw)
        title = re.sub(r"[_\-]+", " ", Path(name).stem).strip() or name
        self.db.run("INSERT INTO documents(id,collection_id,title,filename,kind,size,sha256,status,created) VALUES(?,?,?,?,?,?,?,?,?)",
                    (did, cid, title, name, kind, len(raw), sha, "queued", time.time()))
        self._enqueue(did)
        return did

    def delete_document(self, did: str) -> None:
        d = self.db.one("SELECT * FROM documents WHERE id=?", (did,))
        if d:
            with self.db.tx() as c:
                c.execute("DELETE FROM chunks WHERE document_id=?", (did,))
                c.execute("DELETE FROM terms WHERE document_id=?", (did,))
                c.execute("DELETE FROM documents WHERE id=?", (did,))
            self.file(d).unlink(missing_ok=True)
            self._forget(d["collection_id"])

    def retry(self, did: str) -> None:
        self.db.run("UPDATE documents SET status='queued', detail='' WHERE id=?", (did,))
        self._enqueue(did)

    def _forget(self, cid: str) -> None:
        self._matrix = {k: v for k, v in self._matrix.items() if k[0] != cid}
        self._faq_vec = {k: v for k, v in self._faq_vec.items() if k[0] != cid}
        self._repair.clear()

    # reading and indexing ------------------------------------------------------------------------
    async def _work(self) -> None:
        while True:
            did = await self._queue.get()
            try:
                await self._ingest(did)
            except asyncio.CancelledError:
                raise
            except parse.ParseError as e:
                self.db.run("UPDATE documents SET status='failed', detail=? WHERE id=?", (str(e), did))
            except Exception as e:
                log.exception("could not read document %s", did)
                self.db.run("UPDATE documents SET status='failed', detail=? WHERE id=?", (f"Something went wrong while reading this file ({type(e).__name__}).", did))
            finally:
                self.progress.pop(did, None)
                self._queue.task_done()

    async def _ingest(self, did: str) -> None:
        d = self.db.one("SELECT * FROM documents WHERE id=?", (did,))
        if not d:
            return
        self.db.run("UPDATE documents SET status='reading', detail='' WHERE id=?", (did,))

        def tell(f: float, t: str) -> None:
            self.progress[did] = {"fraction": round(f * 0.6, 3), "text": t}

        pages, note = await asyncio.to_thread(parse.read, self.file(d), d["kind"], tell)
        pieces = chunk_pages(pages)
        if not pieces:
            raise parse.ParseError("No readable text was found in this file.")
        rows = [(did, d["collection_id"], pg, h, t, index_text(h, t), i) for i, (pg, h, t) in enumerate(pieces)]
        terms = find_terms(pages)
        with self.db.tx() as c:
            c.execute("DELETE FROM chunks WHERE document_id=?", (did,))
            c.execute("DELETE FROM terms WHERE document_id=?", (did,))
            c.executemany("INSERT INTO chunks(document_id,collection_id,page,heading,text,search,ord) VALUES(?,?,?,?,?,?,?)", rows)
            c.executemany("INSERT INTO terms VALUES(?,?,?,?)", [(d["collection_id"], did, t, n) for t, n in terms.items()])
            c.execute("UPDATE documents SET status='indexing', pages=? WHERE id=?", (max(p.number for p in pages), did))
        await self._embed_missing(d["collection_id"], did)
        self.db.run("UPDATE documents SET status='ready', detail=? WHERE id=?", (note, did))
        self._forget(d["collection_id"])

    async def _embed_missing(self, cid: str, did: str | None = None) -> None:
        e = self.embedder
        rows = self.db.all(f"""SELECT id, heading, text FROM chunks c WHERE collection_id=? {'AND document_id=?' if did else ''}
          AND NOT EXISTS (SELECT 1 FROM vectors v WHERE v.chunk_id=c.id AND v.model=?)""", (cid, did, e.id) if did else (cid, e.id))
        for i in range(0, len(rows), 24):
            part = rows[i : i + 24]
            if did:
                self.progress[did] = {"fraction": round(0.6 + 0.4 * i / len(rows), 3), "text": f"Indexing passage {i + 1} of {len(rows)}"}
            try:
                vec = await e.embed([f"{r['heading']}\n{r['text']}" if r["heading"] else r["text"] for r in part])
            except Exception as err:  # keyword search still works, and the vectors are added later
                log.warning("could not index by meaning: %s", err)
                return
            with self.db.tx() as c:
                c.executemany("INSERT OR REPLACE INTO vectors VALUES(?,?,?,?)", [(r["id"], e.id, vec.shape[1], v.astype(np.float16).tobytes()) for r, v in zip(part, vec, strict=True)])
            await asyncio.sleep(0)

    async def reindex(self) -> None:
        """Add vectors that are missing for the current model, e.g. after switching to BGE-M3."""
        for c in self.collections():
            await self._embed_missing(c["id"])
            self._forget(c["id"])

    # searching -----------------------------------------------------------------------------------
    def _vectors(self, cid: str) -> tuple[np.ndarray, np.ndarray]:
        k = (cid, self.embedder.id)
        if k not in self._matrix:
            rows = self.db.all("SELECT v.chunk_id, v.vec FROM vectors v JOIN chunks c ON c.id=v.chunk_id WHERE c.collection_id=? AND v.model=?", k)
            ids = np.array([r["chunk_id"] for r in rows], np.int64)
            self._matrix[k] = (ids, np.stack([np.frombuffer(r["vec"], np.float16).astype(np.float32) for r in rows]) if rows else np.zeros((0, 1), np.float32))
        return self._matrix[k]

    @staticmethod
    def _match(query: str) -> tuple[str, list[str]]:
        """Full-text query and its content words."""
        content, parts = [], []
        for w in languages.words(query):
            x = w.lower().replace("'s", "").replace("’s", "")
            if x in _ALL_STOP or (len(x) < 2 and not x.isdigit()):
                continue
            content.append(x)
            if x.isascii():
                s = _stem(x)
                # short stems would match too much ("open" finds "OpenOffice"), so list their endings instead
                parts += [f'"{s}"*'] if len(s) >= 5 else [f'"{f}"' for f in dict.fromkeys((x, s, s + "s", s + "ed", s + "ing", s + "er", s + "e", s + "es"))]
            else:
                parts.append(f'"{x[: max(3, round(len(x) * 0.7))]}"*' if len(x) >= 5 else f'"{x}"')
                k = phonetic.key(x)
                parts += [f'"zz{k[:n]}"' for n in range(max(4, round(len(k) * 0.6)), len(k) + 1)]
        parts += [f'"zz{k}"' for k in phonetic.keys_for_query(query)]
        return " OR ".join(dict.fromkeys(parts)), content

    async def search(self, collections: list[str], query: str, limit: int = 5) -> Found:
        if not collections or not query.strip():
            return Found()
        marks = ",".join("?" * len(collections))
        match, content = self._match(query)
        ranks: dict[int, float] = {}
        if match:
            rows = self.db.all(f"SELECT c.id, bm25(chunks_fts) s FROM chunks_fts JOIN chunks c ON c.id=chunks_fts.rowid WHERE chunks_fts MATCH ? AND c.collection_id IN ({marks}) ORDER BY s LIMIT 30",
                               (match, *collections))
            for i, r in enumerate(rows):
                ranks[r["id"]] = ranks.get(r["id"], 0) + 1.0 / (12 + i)
        best_cos = 0.0
        cos_of: dict[int, float] = {}
        try:
            q = (await self.embedder.embed([query], query=True))[0]
            found = []
            for cid in collections:
                ids, m = self._vectors(cid)
                if ids.size and m.shape[1] == q.shape[0]:
                    s = m @ q
                    top = np.argsort(-s)[:30]
                    found += [(float(s[j]), int(ids[j])) for j in top]
            found.sort(reverse=True)
            weight = 1.15 if self.embedder.semantic else 0.45
            floor = 0.3 if self.embedder.semantic else 0.12
            for i, (s, cid_) in enumerate(found[:30]):
                cos_of[cid_] = s
                if s > floor:
                    ranks[cid_] = ranks.get(cid_, 0) + weight / (12 + i)
            best_cos = found[0][0] if found else 0.0
        except Exception as e:
            log.warning("search by meaning is unavailable: %s", e)
        if not ranks:
            return Found()
        order = sorted(ranks, key=lambda i: -ranks[i])[: limit * 3]
        rows = {r["id"]: r for r in self.db.all(f"SELECT c.id, c.document_id, c.page, c.heading, c.text, c.ord, d.title FROM chunks c JOIN documents d ON d.id=c.document_id WHERE c.id IN ({','.join('?' * len(order))})", order)}
        hits: list[Hit] = []
        for i in order:
            r = rows.get(i)
            if not r or any(h.document == r["document_id"] and _overlap(h.text, r["text"]) > 0.6 for h in hits):
                continue
            hits.append(Hit(i, r["document_id"], r["title"], r["page"], r["heading"], r["text"], ranks[i]))
            if len(hits) == limit:
                break
        cover = self._coverage(content, hits[:3])
        conf = max(cover, min(1.0, max(0.0, (best_cos - 0.38) / 0.22))) if self.embedder.semantic else cover
        return Found(hits, round(conf, 2))

    @staticmethod
    def _coverage(content: list[str], hits: list[Hit]) -> float:
        """How many of the question's own words (or their sounds) the passages contain; rare words count more."""
        if not content or not hits:
            return 0.0
        text = " ".join(f"{h.heading} {h.text}" for h in hits).lower()
        keys = {phonetic.key(w) for w in languages.words(text) if len(w) >= 4}
        common = phonetic.common_words()
        got = total = 0.0
        for w in dict.fromkeys(content):
            weight = 1.0 if w in common else 1.8
            total += weight
            k = phonetic.key(w)
            if (_stem(w) if w.isascii() else w[: max(3, round(len(w) * 0.7))]) in text or (len(k) >= 4 and any(k.startswith(x) and len(x) >= 4 or x == k for x in keys)):
                got += weight
        return got / total

    # spelling and prepared answers ---------------------------------------------------------------
    def repair(self, collections: list[str], extra: list[str], text: str) -> str:
        k = (*collections, "|", *extra)
        if k not in self._repair:
            marks = ",".join("?" * len(collections)) or "''"
            rows = self.db.all(f"SELECT term, sum(count) n FROM terms WHERE collection_id IN ({marks}) GROUP BY term ORDER BY n DESC LIMIT 4000", collections)
            self._repair[k] = phonetic.SpellingRepair([*extra, *(r["term"] for r in rows)])
        return self._repair[k](text)

    def faqs(self, cid: str) -> list[dict]:
        return [{**r, "variants": json.loads(r["variants"])} for r in self.db.all("SELECT * FROM faqs WHERE collection_id=? ORDER BY updated DESC", (cid,))]

    def save_faq(self, cid: str, lang: str, question: str, answer: str, variants: list[str], fid: str | None = None) -> str:
        fid = fid or new_id()
        self.db.run("INSERT INTO faqs VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET lang=excluded.lang, question=excluded.question, variants=excluded.variants, answer=excluded.answer, updated=excluded.updated",
                    (fid, cid, lang, question.strip()[:500], json.dumps([v.strip()[:500] for v in variants if v.strip()][:20], ensure_ascii=False), answer.strip()[:2000], time.time()))
        self._forget(cid)
        return fid

    def delete_faq(self, fid: str) -> None:
        r = self.db.one("SELECT collection_id FROM faqs WHERE id=?", (fid,))
        self.db.run("DELETE FROM faqs WHERE id=?", (fid,))
        if r:
            self._forget(r["collection_id"])

    async def prepared(self, collections: list[str], question: str, lang: str) -> Faq | None:
        """A curator's own answer, when the question is clearly the same one."""
        rows = [r for c in collections for r in self.faqs(c) if r["lang"] == lang]
        if not rows:
            return None
        ask = _bag(question)
        best: tuple[float, dict] | None = None
        for r in rows:
            for q in (r["question"], *r["variants"]):
                b = _bag(q)
                s = 2 * len(ask & b) / (len(ask) + len(b)) if ask and b else (1.0 if question.strip().lower() == q.strip().lower() else 0.0)
                if best is None or s > best[0]:
                    best = (s, r)
        if best and best[0] >= 0.8:
            return Faq(best[1]["id"], best[1]["question"], best[1]["answer"], lang)
        if self.embedder.semantic:
            try:
                texts = [(q, r) for r in rows for q in (r["question"], *r["variants"])]
                k = ("|".join(sorted(collections)), f"{lang}:{self.embedder.id}:{hash(tuple(t for t, _ in texts))}")
                if k not in self._faq_vec:
                    self._faq_vec = {a: b for a, b in self._faq_vec.items() if a[0] != k[0]} | {k: await self.embedder.embed([t for t, _ in texts])}
                s = self._faq_vec[k] @ (await self.embedder.embed([question], query=True))[0]
                j = int(s.argmax())
                if s[j] >= 0.88 or (s[j] >= 0.8 and best and best[1]["id"] == texts[j][1]["id"] and best[0] >= 0.45):
                    r = texts[j][1]
                    return Faq(r["id"], r["question"], r["answer"], lang)
            except Exception as e:
                log.warning("prepared answers could not be matched by meaning: %s", e)
        return None


def _bag(t: str) -> set[str]:
    return {(_stem(w) if w.isascii() else w[: max(3, round(len(w) * 0.8))]) for w in (x.lower() for x in languages.words(t)) if w not in _ALL_STOP}


def _overlap(a: str, b: str) -> float:
    x, y = set(a.lower().split()), set(b.lower().split())
    return len(x & y) / max(1, min(len(x), len(y)))
