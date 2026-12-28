"""Models for a PC without internet: packed into one file (.oam) or sent over the network, and unpacked on the other side.

The file is a tar archive squeezed with zstd. Its first entry says what is inside, its last one holds the checksums. Nothing is
put in place before all of it has arrived and matches. Programs are accepted only if they are the very ones this version knows.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import posixpath
import queue
import re
import secrets
import shutil
import tarfile
import time
from collections.abc import Callable, Iterable
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, BinaryIO

import zstandard

from ..paths import Paths, atomic_write, free_gb
from .catalog import BY_ID, CARRIED, OLLAMA, Item
from .installer import MARK, InstallError, _sha256

if TYPE_CHECKING:
    from ..core import Core

log = logging.getLogger("openavatar.carry")
KIND, FORMAT, SUFFIX = "openavatar-models", 1, ".oam"
Tell = Callable[[float, str], None]
Files = dict[str, list[tuple[Path, str]]]  # item -> its files and their names in the archive


def _quiet(_f: float, _t: str) -> None:
    return None


# ---------------------------------------------------------------- packing
def _stores(core: Core) -> list[Path]:
    """Where Ollama may keep its models: our own folder, the person's, or the one of the system service."""
    return [core.paths.ollama_models, Path.home() / ".ollama" / "models", Path("/usr/share/ollama/.ollama/models")]


NEW, OLD = "manifests-v2/ollama.com", "manifests/registry.ollama.ai"  # since 0.40, Ollama keeps a link to a blob where it used to keep a file; it still reads the old way


def _ollama_files(core: Core, name: str) -> list[tuple[Path, str]]:
    """A model as Ollama has it. It always travels in the old way, which every version can read."""
    base, _, tag = name.partition(":")
    space, _, model = base.rpartition("/")
    at = f"{space or 'library'}/{model}/{tag or 'latest'}"
    for f, store in ((store / way / at, store) for store in _stores(core) for way in (NEW, OLD)):
        try:
            m = json.loads(f.read_text())
            blobs = [store / "blobs" / str(x["digest"]).replace(":", "-") for x in (m["config"], *m["layers"])]
            if all(b.is_file() for b in blobs):
                return [(f.resolve(), f"ollama/{OLD}/{at}")] + [(b, f"ollama/blobs/{b.name}") for b in dict.fromkeys(blobs)]
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return []


def files_of(core: Core, ids: Iterable[str]) -> Files:
    """The files behind these items, as far as they are on this PC."""
    out: Files = {}
    for iid in ids:
        item = BY_ID.get(iid)
        if item is None or item in CARRIED:
            continue
        if item.ollama:
            found = _ollama_files(core, item.ollama)
        else:
            base = core.installer.folder(item)
            found = [(f, f"items/{iid}/{f.relative_to(base).as_posix()}") for f in sorted(base.rglob("*")) if (f.is_file() or f.is_symlink()) and f.name != MARK] if (base / MARK).is_file() else []
        if found:
            out[iid] = found
    return out


def size_of(files: Files) -> int:
    return sum(p.lstat().st_size for x in files.values() for p, _ in x)


class _Counted(io.RawIOBase):
    """Reads a file, and takes its checksum on the way."""

    def __init__(self, f: BinaryIO, step: Callable[[int], None]):
        self._f, self._step, self.sum = f, step, hashlib.sha256()

    def readable(self) -> bool:
        return True

    def read(self, n: int = -1) -> bytes:
        b = self._f.read(n)
        self.sum.update(b)
        self._step(len(b))
        return b


def pack(files: Files, out: BinaryIO, tell: Tell = _quiet) -> None:
    total, done, sums = max(1, size_of(files)), 0, {}

    def step(n: int) -> None:
        nonlocal done
        done += n
        tell(min(0.99, done / total), f"{done / 1e9:.1f} of {total / 1e9:.1f} GB")

    def note(t: tarfile.TarFile, name: str, d: dict) -> None:
        raw = json.dumps(d).encode()
        i = tarfile.TarInfo(name)
        i.size, i.mtime, i.mode = len(raw), int(time.time()), 0o644
        t.addfile(i, io.BytesIO(raw))

    with zstandard.ZstdCompressor(level=1, threads=-1).stream_writer(out, closefd=False) as z, tarfile.open(fileobj=z, mode="w|", format=tarfile.PAX_FORMAT) as t:
        note(t, "models.json", {"kind": KIND, "format": FORMAT, "bytes": total, "items": [{"id": i, "title": BY_ID[i].title, "license": BY_ID[i].license, "source": BY_ID[i].source} for i in files]})
        for x in files.values():
            for path, name in x:
                if name in sums:  # two models may share a part
                    continue
                i = t.gettarinfo(str(path), name)
                i.uid = i.gid = 0
                i.uname = i.gname = ""
                if i.issym():
                    i.linkname = posixpath.normpath(i.linkname)
                    t.addfile(i)
                    sums[name] = f"-> {i.linkname}"
                    continue
                if i.islnk():
                    i.type, i.linkname, i.size = tarfile.REGTYPE, "", path.stat().st_size
                with path.open("rb") as f:
                    r = _Counted(f, step)
                    t.addfile(i, r)  # type: ignore[arg-type]
                sums[name] = r.sum.hexdigest()
        note(t, "checksums.json", sums)
    tell(1.0, "Saved")


# ---------------------------------------------------------------- unpacking
_BLOB = re.compile(r"ollama/blobs/sha256-([0-9a-f]{64})")
_MANIFEST = re.compile(r"ollama/manifests/registry\.ollama\.ai/[\w.\-]{1,80}/[\w.\-]{1,80}/[\w.\-]{1,80}")


def _allowed(name: str, items: set[str]) -> bool:
    p = PurePosixPath(name)
    if p.is_absolute() or ".." in p.parts or "\\" in name or p.as_posix() != name:
        return False
    return bool(_BLOB.fullmatch(name) or _MANIFEST.fullmatch(name)) or (len(p.parts) > 2 and p.parts[0] == "items" and p.parts[1] in items)


def tree(sums: dict[str, str]) -> str:
    """One checksum for a whole folder."""
    return hashlib.sha256("".join(f"{n}\0{s}\n" for n, s in sorted(sums.items())).encode()).hexdigest()


def unpack(source: BinaryIO, paths: Paths, folder: Callable[[Item], Path], tell: Tell = _quiet) -> list[str]:
    """Returns the items that were put in place."""
    work = paths.models / f".incoming-{secrets.token_hex(4)}"
    work.mkdir(parents=True)
    try:
        items, sums, want, links, done = [], {}, None, {}, 0
        try:
            with zstandard.ZstdDecompressor().stream_reader(source) as z, tarfile.open(fileobj=z, mode="r|") as t:
                for m in t:
                    if not items:
                        head = json.loads(t.extractfile(m).read(1 << 20)) if m.name == "models.json" and m.isreg() else {}  # type: ignore[union-attr]
                        if head.get("kind") != KIND:
                            raise InstallError("This is not a models file from OpenAvatar Studio.")
                        if head.get("format", 99) > FORMAT:
                            raise InstallError("This models file was made with a newer version of the Studio. Update this app first.")
                        items = [i["id"] for i in head["items"] if i["id"] in BY_ID and BY_ID[i["id"]] not in CARRIED]
                        total = max(1, int(head["bytes"]))
                        if not items:
                            raise InstallError("This version cannot use the models in this file.")
                        if free_gb(paths.models) * 1024**3 < total * 1.03 + 200e6:
                            raise InstallError(f"There is not enough room in {paths.models}: {total / 1e9:.1f} GB are needed, {free_gb(paths.models):g} GB are free.")
                        continue
                    if m.name == "checksums.json" and m.isreg():
                        want = json.loads(t.extractfile(m).read(64 << 20))  # type: ignore[union-attr]
                        continue
                    if m.isdir():
                        continue
                    if not _allowed(m.name, set(items)) or not (m.isreg() or m.issym()):
                        raise InstallError(f"This models file holds something that does not belong there: {m.name[:80]}")
                    to = work / m.name
                    to.parent.mkdir(parents=True, exist_ok=True)
                    if m.issym():
                        if not m.name.startswith("items/program-") or "/" in m.linkname or m.linkname in ("", ".", ".."):  # only to a neighbour in the same folder
                            raise InstallError(f"This models file holds a link that does not belong there: {m.name[:80]}")
                        links[m.name] = m.linkname
                        sums[m.name] = f"-> {m.linkname}"
                        continue
                    h, r = hashlib.sha256(), t.extractfile(m)
                    with to.open("wb") as w:
                        while b := r.read(1 << 20):  # type: ignore[union-attr]
                            h.update(b)
                            w.write(b)
                            done += len(b)
                            tell(min(0.98, done / total), f"{done / 1e9:.1f} of {total / 1e9:.1f} GB")
                    to.chmod(0o755 if m.mode & 0o111 and m.name.startswith("items/program-") else 0o644)
                    sums[m.name] = h.hexdigest()
        except (tarfile.TarError, zstandard.ZstdError, EOFError, ValueError, KeyError, TypeError) as e:
            raise InstallError("This models file is damaged or was not copied completely. Copy it again.") from e
        if want != sums:
            raise InstallError("This models file is damaged or was not copied completely. Copy it again.")
        if bad := next((n for n, s in sums.items() if (b := _BLOB.fullmatch(n)) and b[1] != s), None):
            raise InstallError(f"A part of this models file does not match its name: {bad[-20:]}")
        for iid in list(items):
            if BY_ID[iid].kind == "program":
                own = {n.split("/", 2)[2]: s for n, s in sums.items() if n.startswith(f"items/{iid}/")}
                if own and (mark := tree(own)) != BY_ID[iid].extras.get("tree"):
                    if mark in {t for _, t in OLLAMA.values()}:  # saved on Linux, opened on Windows: the models fit, the program does not
                        log.warning("%s in this models file is for another system and was left out", BY_ID[iid].title)
                        items.remove(iid)
                        links = {n: to for n, to in links.items() if not n.startswith(f"items/{iid}/")}
                        continue
                    raise InstallError(f"{BY_ID[iid].title} in this models file is not the version that belongs to this app. Save the file again with the same version of the Studio, or download {BY_ID[iid].title} here.")
        for name, to_ in links.items():
            (work / name).symlink_to(to_)
        placed = []
        for iid in items:
            item, src = BY_ID[iid], work / "items" / iid
            if item.ollama:
                placed.append(iid)
            elif src.is_dir():
                _swap(src, folder(item), item)
                placed.append(iid)
        store = work / "ollama"
        for f in sorted(store.rglob("*"), key=lambda f: "manifests" in f.parts) if store.is_dir() else []:  # a model counts once its manifest is there, so that comes last
            if f.is_file():
                to = paths.ollama_models / f.relative_to(store)
                to.parent.mkdir(parents=True, exist_ok=True)
                if f.parent.name != "blobs" or not to.exists():
                    f.replace(to)
                if to.is_relative_to(paths.ollama_models / OLD):  # what was there under this name must not win over the one that has just come
                    (paths.ollama_models / NEW / to.relative_to(paths.ollama_models / OLD)).unlink(missing_ok=True)
        tell(1.0, "Installed")
        return placed
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _swap(src: Path, final: Path, item: Item) -> None:
    atomic_write(src / MARK, json.dumps({"id": item.id, "license": item.license, "source": item.source, "at": time.time()}))
    final.parent.mkdir(parents=True, exist_ok=True)
    old = final.with_name(f".{item.id}.old")
    shutil.rmtree(old, ignore_errors=True)
    if final.exists():
        final.rename(old)
    src.rename(final)
    shutil.rmtree(old, ignore_errors=True)


def adopt_voices(source: Path, paths: Paths) -> list[str]:
    """Voices that travelled inside a project file move to the other models."""
    out = []
    for item in CARRIED:
        src, final = source / item.id, paths.speech_models / item.id
        if not (src / "vocoder.onnx").is_file():
            continue
        same = all((final / f.name).is_file() and (final / f.name).stat().st_size == f.stat().st_size for f in src.iterdir()) and (final / MARK).is_file()
        if not same or any(_sha256(final / f.name) != _sha256(f) for f in src.iterdir()):
            _swap(src, final, item)
        out.append(item.id)
    shutil.rmtree(source, ignore_errors=True)
    return out


# ---------------------------------------------------------------- between the event loop and a worker thread
class Pipe:
    """A file that one side writes while the other reads, without holding it all in memory."""

    def __init__(self) -> None:
        self._q: queue.Queue[bytes | None] = queue.Queue(maxsize=32)
        self._rest, self._ended = b"", False
        self.broken = False  # set by the side that gives up, so that the other one does not wait for ever

    def write(self, b: bytes) -> int:
        self._put(bytes(b))
        return len(b)

    def _put(self, b: bytes | None) -> None:
        while not self.broken:
            try:
                self._q.put(b, timeout=0.5)
                return
            except queue.Full:
                continue
        raise BrokenPipeError("The other side has stopped.")

    def flush(self) -> None:
        return None

    def end(self) -> None:
        try:
            self._put(None)
        except BrokenPipeError:
            pass

    def take(self) -> bytes | None:
        """The next piece; None at the end."""
        while not self._ended:
            try:
                b = self._q.get(timeout=0.5)
            except queue.Empty:
                if self.broken:
                    raise EOFError("The other side has stopped.") from None
                continue
            if b is None:
                self._ended = True
                break
            return b
        return None

    def read(self, n: int = -1) -> bytes:
        parts, have = [self._rest], len(self._rest)
        while n < 0 or have < n:
            b = self.take()
            if b is None:
                break
            parts.append(b)
            have += len(b)
        whole = b"".join(parts)
        self._rest = whole[n:] if n >= 0 else b""
        return whole[:n] if n >= 0 else whole
