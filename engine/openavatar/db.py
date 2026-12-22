"""SQLite storage: one file, write-ahead logging, numbered migrations and automatic backups."""

from __future__ import annotations

import json
import logging
import secrets
import sqlite3
import threading
import time
from collections.abc import Iterable
from contextlib import contextmanager
from pathlib import Path
from typing import Any

log = logging.getLogger("openavatar.db")

MIGRATIONS: list[str] = [
    """
    CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE avatars (id TEXT PRIMARY KEY, name TEXT NOT NULL, data TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL);
    CREATE TABLE stages (id TEXT PRIMARY KEY, name TEXT NOT NULL, token TEXT NOT NULL, data TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL);
    CREATE TABLE voices (id TEXT PRIMARY KEY, name TEXT NOT NULL, engine TEXT NOT NULL, data TEXT NOT NULL, consent TEXT NOT NULL, created REAL NOT NULL);
    CREATE TABLE collections (id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', created REAL NOT NULL);
    CREATE TABLE documents (
      id TEXT PRIMARY KEY, collection_id TEXT NOT NULL REFERENCES collections(id) ON DELETE CASCADE, title TEXT NOT NULL,
      filename TEXT NOT NULL, kind TEXT NOT NULL, size INTEGER NOT NULL, sha256 TEXT NOT NULL, pages INTEGER NOT NULL DEFAULT 0,
      status TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', created REAL NOT NULL);
    CREATE INDEX documents_by_collection ON documents(collection_id);
    CREATE TABLE chunks (
      id INTEGER PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE, collection_id TEXT NOT NULL,
      page INTEGER NOT NULL, heading TEXT NOT NULL DEFAULT '', text TEXT NOT NULL, search TEXT NOT NULL, ord INTEGER NOT NULL);
    CREATE INDEX chunks_by_document ON chunks(document_id);
    CREATE INDEX chunks_by_collection ON chunks(collection_id);
    CREATE VIRTUAL TABLE chunks_fts USING fts5(search, content='chunks', content_rowid='id',
      tokenize="unicode61 remove_diacritics 0 categories 'L* N* Co Mn Mc'");
    CREATE TRIGGER chunks_ai AFTER INSERT ON chunks BEGIN INSERT INTO chunks_fts(rowid, search) VALUES (new.id, new.search); END;
    CREATE TRIGGER chunks_ad AFTER DELETE ON chunks BEGIN INSERT INTO chunks_fts(chunks_fts, rowid, search) VALUES('delete', old.id, old.search); END;
    CREATE TABLE vectors (chunk_id INTEGER NOT NULL REFERENCES chunks(id) ON DELETE CASCADE, model TEXT NOT NULL, dim INTEGER NOT NULL,
      vec BLOB NOT NULL, PRIMARY KEY (chunk_id, model));
    CREATE TABLE terms (collection_id TEXT NOT NULL REFERENCES collections(id) ON DELETE CASCADE, document_id TEXT NOT NULL, term TEXT NOT NULL,
      count INTEGER NOT NULL, PRIMARY KEY (document_id, term));
    CREATE INDEX terms_by_collection ON terms(collection_id);
    CREATE TABLE faqs (id TEXT PRIMARY KEY, collection_id TEXT NOT NULL REFERENCES collections(id) ON DELETE CASCADE, lang TEXT NOT NULL,
      question TEXT NOT NULL, variants TEXT NOT NULL DEFAULT '[]', answer TEXT NOT NULL, updated REAL NOT NULL);
    CREATE TABLE conversations (id TEXT PRIMARY KEY, avatar_id TEXT NOT NULL, stage_id TEXT, started REAL NOT NULL, ended REAL);
    CREATE TABLE turns (id INTEGER PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE, at REAL NOT NULL,
      lang TEXT NOT NULL, heard TEXT NOT NULL, question TEXT NOT NULL, answer TEXT NOT NULL, sources TEXT NOT NULL DEFAULT '[]',
      metrics TEXT NOT NULL DEFAULT '{}', outcome TEXT NOT NULL, reviewed INTEGER NOT NULL DEFAULT 0);
    CREATE INDEX turns_by_time ON turns(at);
    CREATE INDEX turns_by_conversation ON turns(conversation_id);
    """,
    "CREATE TABLE characters (id TEXT PRIMARY KEY, name TEXT NOT NULL, data TEXT NOT NULL, created REAL NOT NULL);",
    # what is published for the Runner, the Runners on the network, and where a visitor's question was asked ("runner:number"; empty: here)
    """
    CREATE TABLE projects (id TEXT PRIMARY KEY, name TEXT NOT NULL, data TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL);
    CREATE TABLE runners (id TEXT PRIMARY KEY, name TEXT NOT NULL, data TEXT NOT NULL, created REAL NOT NULL);
    ALTER TABLE turns ADD COLUMN origin TEXT NOT NULL DEFAULT '';
    CREATE UNIQUE INDEX turns_by_origin ON turns(origin) WHERE origin <> '';
    """,
]


def new_id() -> str:
    return secrets.token_hex(6)


class Database:
    """A small thread-safe wrapper. Rows come back as dictionaries; JSON columns are decoded by callers."""

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.RLock()
        self._c = self._open(path)
        self._migrate()

    def _open(self, path: Path) -> sqlite3.Connection:
        try:
            return self._connect(path)
        except sqlite3.DatabaseError:
            # A damaged file is set aside, never deleted, and the newest good backup takes its place.
            broken = path.with_suffix(f".damaged-{int(time.time())}")
            path.replace(broken)
            log.error("the database was damaged and has been set aside as %s", broken.name)
            for b in sorted((path.parent / "backups").glob("openavatar-*.db"), reverse=True):
                try:
                    c = sqlite3.connect(b)
                    ok = c.execute("PRAGMA quick_check").fetchone()[0] == "ok"
                    c.close()
                except sqlite3.DatabaseError:
                    ok = False
                if ok:
                    path.write_bytes(b.read_bytes())
                    log.warning("restored the backup %s", b.name)
                    break
            return self._connect(path)

    @staticmethod
    def _connect(path: Path) -> sqlite3.Connection:
        c = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=15)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=NORMAL")
        c.execute("PRAGMA foreign_keys=ON")
        if c.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            c.close()
            raise sqlite3.DatabaseError("quick_check failed")
        return c

    def _migrate(self) -> None:
        have = self._c.execute("PRAGMA user_version").fetchone()[0]
        if have > len(MIGRATIONS):
            raise RuntimeError("This data folder was made by a newer version of OpenAvatar Studio. Please update the app.")
        if 0 < have < len(MIGRATIONS):
            self.backup("before-update")
        for i, script in enumerate(MIGRATIONS[have:], start=have + 1):
            self._c.executescript(f"BEGIN; {script} PRAGMA user_version={i}; COMMIT;")

    @contextmanager
    def tx(self):
        """All statements inside succeed together or not at all."""
        with self._lock:
            self._c.execute("BEGIN IMMEDIATE")
            try:
                yield self._c
                self._c.execute("COMMIT")
            except BaseException:
                self._c.execute("ROLLBACK")
                raise

    def all(self, sql: str, args: Iterable[Any] = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._c.execute(sql, tuple(args)).fetchall()]

    def one(self, sql: str, args: Iterable[Any] = ()) -> dict | None:
        with self._lock:
            r = self._c.execute(sql, tuple(args)).fetchone()
            return dict(r) if r else None

    def run(self, sql: str, args: Iterable[Any] = ()) -> int:
        with self._lock:
            return self._c.execute(sql, tuple(args)).rowcount

    # settings ------------------------------------------------------------------------------------
    def get(self, key: str, default: Any = None) -> Any:
        r = self.one("SELECT value FROM settings WHERE key=?", (key,))
        return json.loads(r["value"]) if r else default

    def set(self, key: str, value: Any) -> None:
        self.run("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))

    # upkeep --------------------------------------------------------------------------------------
    def backup(self, label: str = "auto", keep: int = 10) -> Path:
        folder = self.path.parent / "backups"
        folder.mkdir(exist_ok=True)
        dst = folder / f"openavatar-{time.strftime('%Y%m%d-%H%M%S')}-{label}.db"
        with self._lock:
            out = sqlite3.connect(dst)
            self._c.backup(out)
            out.close()
        for old in sorted(folder.glob("openavatar-*.db"))[:-keep]:
            old.unlink(missing_ok=True)
        return dst

    def close(self) -> None:
        with self._lock:
            try:
                self._c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                self._c.close()
