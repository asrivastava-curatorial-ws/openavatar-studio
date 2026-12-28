"""Where the app keeps its files.

The curator chooses two folders, and can change either one later:
  models    everything downloaded: speech, voices and local answering models (large, can be downloaded again)
  projects  everything made here: avatars, cloned voices, documents, conversations, backups (small, precious)

A tiny file in the user's configuration folder remembers the choice.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger("openavatar.paths")

PACKAGE = Path(__file__).resolve().parent
TITLES = {"studio": "OpenAvatar Studio", "runner": "OpenAvatar Runner", "animator": "OpenAvatar Animator"}
SLUGS = {"studio": "openavatar-studio", "runner": "openavatar-runner", "animator": "openavatar-animator"}
DRIVES = ":"  # stands above the drives of Windows when somebody looks for a folder
MODELS_MARK, PROJECTS_MARK = ".openavatar-models", ".openavatar-projects"


class StorageError(RuntimeError):
    """The message is shown to the curator."""


def config_dir(app: str = "studio") -> Path:
    if env := os.environ.get("OPENAVATAR_CONFIG"):
        return Path(env)
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home())) / TITLES[app]
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / TITLES[app]
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / SLUGS[app]


def default_home(app: str = "studio") -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / TITLES[app]
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / TITLES[app] / "data"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / SLUGS[app]


def atomic_write(path: Path, data: bytes | str, mode: int = 0o644) -> None:
    """Write a file so that a crash or power cut never leaves half of it behind."""
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = data.encode() if isinstance(data, str) else data
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def temp_file(folder: Path, suffix: str) -> Path:
    """An empty file with a name of its own. It is closed: Windows does not let go of a name while the file is open."""
    fd, name = tempfile.mkstemp(suffix=suffix, dir=folder)
    os.close(fd)
    return Path(name)


def private(folder: Path) -> None:
    """Close a folder to other people who use this PC: visitors' questions, voice samples and keys are in it."""
    if os.name == "posix":
        os.chmod(folder, 0o700)
        return
    # On Windows: away with rights that somebody has given to this very folder; then this person, the system and the administrators get theirs,
    # and only after that the rights that come from the drive are taken away. So nobody is locked out.
    me = "\\".join(v for v in (os.environ.get("USERDOMAIN"), os.environ.get("USERNAME")) if v)
    for step in (["/reset"], ["/grant:r", *(f"{who}:(OI)(CI)F" for who in (me, "*S-1-5-18", "*S-1-5-32-544"))], ["/inheritance:r"]):
        try:
            subprocess.run(["icacls", str(folder), *step, "/q"], stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError, subprocess.SubprocessError) as e:  # a USB stick, for example, has no such rights
            log.warning("other people who use this PC may be able to open %s (%s)", folder, type(e).__name__)
            return


def _there(p: Path) -> bool:
    try:
        return p.exists()
    except OSError:  # behind a folder that is closed to us, such as another person's USB stick
        return False


def _existing(p: Path) -> Path:
    while not _there(p) and p != p.parent:
        p = p.parent
    return p


def free_gb(p: Path) -> float:
    try:
        return round(shutil.disk_usage(_existing(p)).free / 1024**3, 1)
    except OSError:
        return 0.0


class Paths:
    """Resolved folders. Environment variables win over the remembered choice, which wins over the defaults."""

    APP = "studio"

    def __init__(self, projects: Path | str | None = None, models: Path | str | None = None):
        self.config = config_dir(self.APP)
        self._pointer = self.config / "storage.json"
        kept = self._read()
        home = os.environ.get("OPENAVATAR_HOME")
        self.chosen = bool(projects or home or kept)  # False until the curator has picked folders
        self.projects = self._abs(projects or os.environ.get("OPENAVATAR_PROJECTS") or (f"{home}/projects" if home else None) or kept.get("projects") or default_home(self.APP) / "projects")
        self.models = self._abs(models or os.environ.get("OPENAVATAR_MODELS") or (f"{home}/models" if home else None) or kept.get("models") or (self.projects.parent / "models" if projects else self._default_models()))
        self._require_mounted(kept)
        self._make()
        if kept and not (self._was_used("projects") and self._was_used("models")) and self._abs(kept.get("projects", "")) == self.projects and self._abs(kept.get("models", "")) == self.models:
            self.remember()  # the chosen folders now exist, so from here on a missing one means a missing drive

    def _default_models(self) -> Path:
        return default_home(self.APP) / "models"

    @staticmethod
    def _abs(p: Path | str) -> Path:
        return Path(p).expanduser().resolve()

    def _read(self) -> dict[str, str]:
        try:
            d = json.loads(self._pointer.read_text())
            return {k: d[k] for k in ("projects", "models") if isinstance(d.get(k), str)}
        except (OSError, ValueError):
            return {}

    def _require_mounted(self, kept: dict[str, str]) -> None:
        """If a remembered folder is on a drive that is not plugged in, say so. Never start an empty copy elsewhere."""
        for name, folder, mark in (("projects", self.projects, PROJECTS_MARK), ("models", self.models, MODELS_MARK)):
            if kept.get(name) and self._abs(kept[name]) == folder and not (folder / mark).exists() and self._was_used(name):
                raise StorageError(f"The {name} folder {folder} cannot be found. Is its drive connected and mounted? "
                                   f"To choose another folder, run: {'openavatar' if self.APP == 'studio' else SLUGS[self.APP]} storage --{name} /new/folder")

    def _was_used(self, name: str) -> bool:
        try:
            return bool(json.loads(self._pointer.read_text()).get("used", {}).get(name))
        except (OSError, ValueError):
            return False

    def _make(self) -> None:
        for d in (self.models, self.speech_models, self.runtimes, self.projects, self.assets, self.voices, self.documents, self.cache, self.logs, self.backups):
            try:
                d.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                raise StorageError(f"The folder {d} cannot be created: {e.strerror or e}.") from e
        new = not (self.projects / PROJECTS_MARK).exists()
        for folder, mark in ((self.models, MODELS_MARK), (self.projects, PROJECTS_MARK)):
            m = folder / mark
            if not m.exists():
                try:
                    m.write_text(f"{TITLES[self.APP]} keeps its files in this folder.\n")
                except OSError as e:
                    raise StorageError(f"The folder {folder} is read-only. Choose one that you can write to.") from e
        if new or os.name == "posix":
            private(self.projects)

    def remember(self, projects: Path | None = None, models: Path | None = None) -> None:
        """Keep a choice for the next start."""
        p, m = projects or self.projects, models or self.models
        atomic_write(self._pointer, json.dumps({"projects": str(p), "models": str(m), "used": {"projects": (p / PROJECTS_MARK).exists(), "models": (m / MODELS_MARK).exists()}}, indent=1))

    # what lives where
    db = property(lambda s: s.projects / "openavatar.db")
    assets = property(lambda s: s.projects / "assets")
    voices = property(lambda s: s.projects / "voices")
    documents = property(lambda s: s.projects / "documents")
    backups = property(lambda s: s.projects / "backups")
    cache = property(lambda s: s.projects / "cache")
    logs = property(lambda s: s.projects / "logs")
    secrets = property(lambda s: s.projects / "secrets.json")
    token = property(lambda s: s.projects / "admin.token")
    tls = property(lambda s: s.projects / "tls")
    speech_models = property(lambda s: s.models / "speech")
    ollama_models = property(lambda s: s.models / "ollama")
    runtimes = property(lambda s: s.models / "programs")

    @staticmethod
    def packs() -> list[Path]:
        """Folders with voice packs that ship with the installer (or sit in a source checkout)."""
        found = [Path(p) for p in os.environ.get("OPENAVATAR_PACKS", "").split(os.pathsep) if p]
        found += [PACKAGE / "data" / "packs", PACKAGE.parent.parent / "packs"]
        return [p for p in found if p.is_dir()]

    @staticmethod
    def ui() -> Path | None:
        """The built web interface."""
        for p in (os.environ.get("OPENAVATAR_UI"), PACKAGE / "ui", PACKAGE.parent.parent / "ui" / "dist"):
            if p and (Path(p) / "stage.html").is_file():
                return Path(p)
        return None

    @staticmethod
    def bundled_bin(name: str) -> Path | None:
        """A helper program shipped with the app, e.g. the cloning voice server."""
        exe = f"{name}.exe" if sys.platform == "win32" else name
        for p in (os.environ.get("OPENAVATAR_BIN"), PACKAGE / "bin", PACKAGE.parent.parent / "bin"):
            if p and (Path(p) / exe).is_file():
                return Path(p) / exe
        return None


# ------------------------------------------------------------------ choosing and moving folders
def suggest() -> list[dict]:
    """Drives with room for the app, most free space first, for the first-start screen."""
    import psutil

    out, seen = [], set()
    home = Path.home()
    for part in psutil.disk_partitions(all=False):
        mount = Path(part.mountpoint)
        if part.fstype in ("squashfs", "tmpfs", "devtmpfs", "iso9660", "overlay") or "ro" in part.opts.split(",") or str(mount).startswith(("/boot", "/snap", "/sys", "/proc", "/run/docker", "/System")) or "cdrom" in part.opts:
            continue
        base = home / "OpenAvatar-Studio" if home.is_relative_to(mount) and not any(home.is_relative_to(Path(p.mountpoint)) and len(p.mountpoint) > len(part.mountpoint) for p in psutil.disk_partitions(all=False)) else mount / "OpenAvatar-Studio"
        if base in seen or not os.access(_existing(base), os.W_OK):
            continue
        seen.add(base)
        out.append({"folder": str(base), "free_gb": free_gb(base)})
    if home / "OpenAvatar-Studio" not in seen and (os.access(home, os.W_OK) or not out):  # the system's drive of a Mac counts as read-only
        out.append({"folder": str(home / "OpenAvatar-Studio"), "free_gb": free_gb(home)})
    return sorted(out, key=lambda d: -d["free_gb"])


def browse(folder: str) -> dict:
    """Folder names for choosing a place in the browser; the desktop apps use their own dialog."""
    import psutil
    from fastapi import HTTPException

    if sys.platform == "win32" and folder == DRIVES:
        return {"folder": "", "parent": None, "folders": [d.mountpoint for d in psutil.disk_partitions() if "cdrom" not in d.opts], "free_gb": 0.0}
    p = Path(folder).expanduser() if folder else Path.home()
    if not p.is_absolute() or not p.is_dir():
        raise HTTPException(400, "This folder does not exist.")
    try:
        names = sorted((x.name for x in p.iterdir() if x.is_dir() and not x.name.startswith(".")), key=str.lower)[:500]
    except OSError as e:
        raise HTTPException(403, "This folder cannot be opened.") from e
    return {"folder": str(p), "parent": str(p.parent) if p.parent != p else DRIVES if sys.platform == "win32" else None, "folders": names, "free_gb": free_gb(p)}


def _of_the_system(p: Path) -> bool:
    """Folders in which Windows and macOS, or their programs, keep their own things."""
    if sys.platform == "win32":
        return any(p.is_relative_to(Path(os.environ[v])) for v in ("SYSTEMROOT", "PROGRAMFILES", "PROGRAMFILES(X86)") if os.environ.get(v))
    return sys.platform == "darwin" and p.parts[1] in ("System", "Library", "Applications", "Users", "private", "Volumes", "cores") and (len(p.parts) == 2 or p.parts[1] in ("System", "Library"))


def inspect(folder: str, need_gb: float = 0.0, other: Path | None = None) -> dict:
    """Can this folder be used? Explains why not in plain words."""
    out = {"folder": folder, "ok": False, "message": "", "free_gb": 0.0, "has_files": False}
    if not folder.strip():
        return {**out, "message": "Type or choose a folder."}
    p = Path(folder).expanduser()
    if not p.is_absolute():
        return {**out, "message": "Use a full path that starts with / (or a drive letter on Windows)."}
    p = p.resolve()
    out["folder"], out["free_gb"] = str(p), free_gb(p)
    if p in (Path(p.anchor), Path.home()) or _of_the_system(p) or (len(p.parts) == 2 and p.parts[1] in ("etc", "usr", "bin", "boot", "dev", "proc", "sys", "lib", "var", "root", "run", "sbin", "tmp", "snap")) or (len(p.parts) > 1 and p.parts[1] in ("dev", "proc", "sys")):
        return {**out, "message": "Please choose a folder of its own, for example " + str(Path.home() / "OpenAvatar-Studio") + "."}
    if _there(p) and not p.is_dir():
        return {**out, "message": "This is a file, not a folder."}
    if other and (p == other or p.is_relative_to(other) or other.is_relative_to(p)):
        return {**out, "message": "The models and projects folders must not sit inside each other. Use two separate folders."}
    if not os.access(_existing(p), os.R_OK | os.W_OK | os.X_OK):
        return {**out, "message": "You do not have permission to write here."}
    if need_gb and out["free_gb"] < need_gb:
        return {**out, "message": f"Only {out['free_gb']:g} GB are free here, and about {need_gb:g} GB are needed."}
    out["has_files"] = p.is_dir() and any(not f.name.startswith(".openavatar") for f in p.iterdir())
    return {**out, "ok": True, "message": f"{out['free_gb']:g} GB free"}


def folder_size(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file() and not f.is_symlink())


def _digest(p: Path) -> bytes:
    import hashlib

    h = hashlib.blake2b(digest_size=16)
    with p.open("rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.digest()


def move_folder(src: Path, dst: Path, tell: Callable[[float, str], None] = lambda _f, _t: None, stop: Callable[[], bool] = lambda: False) -> None:
    """Move everything from src to dst. Originals go only after every copy has been read back and compared."""
    src, dst = src.resolve(), dst.expanduser().resolve()
    if src == dst:
        return
    if dst.is_relative_to(src) or src.is_relative_to(dst):
        raise StorageError("The new folder must not be inside the old one.")
    files = [f for f in sorted(src.rglob("*")) if f.is_file() or f.is_symlink()]
    size = sum(f.lstat().st_size for f in files)
    if free_gb(dst) * 1024**3 < size * 1.02 + 200 * 1024**2 and _existing(dst).stat().st_dev != src.stat().st_dev:
        raise StorageError(f"There is not enough room in {dst}: {size / 1024**3:.1f} GB are needed.")
    clash = [f for f in files if (dst / f.relative_to(src)).exists() and not f.name.startswith(".openavatar")]
    if clash:
        raise StorageError(f"The new folder already holds a file with the same name ({clash[0].relative_to(src)}). Choose an empty folder.")
    dst.mkdir(parents=True, exist_ok=True)
    if (src / PROJECTS_MARK).exists():
        private(dst)  # before the first file is in it
    if _existing(dst).stat().st_dev == src.stat().st_dev:  # same drive: a rename is instant and safe
        for child in sorted(src.iterdir()):
            target = dst / child.name
            if child.name.startswith(".openavatar") and target.exists():
                child.unlink()
                continue
            if child.is_dir() and target.is_dir():
                _merge(child, target)
            else:
                os.rename(child, target)
        _tidy(src)
        tell(1.0, "Moved")
        return
    done, made = 0, []
    try:
        for f in files:
            if stop():
                raise StorageError("Moving was cancelled. Nothing has changed.")
            t = dst / f.relative_to(src)
            t.parent.mkdir(parents=True, exist_ok=True)
            made.append(t)
            if f.is_symlink():
                t.unlink(missing_ok=True)
                t.symlink_to(os.readlink(f))
                continue
            shutil.copy2(f, t)
            if _digest(f) != _digest(t):
                raise StorageError(f"The copy of {f.name} does not match the original. The new drive may be faulty. Nothing has changed.")
            done += f.stat().st_size
            tell(done / max(1, size) * 0.98, f"Copied {done / 1024**3:.1f} of {size / 1024**3:.1f} GB")
    except BaseException as e:
        for t in made:  # leave the new folder as it was
            t.unlink(missing_ok=True)
        if isinstance(e, OSError):
            raise StorageError(f"Copying stopped: {e.strerror or e}. Nothing has changed.") from e
        raise
    for f in files:
        f.unlink(missing_ok=True)
    for d in sorted((d for d in src.rglob("*") if d.is_dir()), reverse=True):
        try:
            d.rmdir()
        except OSError:
            log.info("left %s in place because it is not empty", d)
    _tidy(src)
    tell(1.0, "Moved")


def _tidy(folder: Path) -> None:
    """Remove the old folder, and the one above it if it was ours and is empty too."""
    for d in (folder, folder.parent if folder.parent.name in (*SLUGS.values(), "OpenAvatar-Studio", "OpenAvatar-Runner") else None):
        if d and d.is_dir() and not any(d.iterdir()):
            d.rmdir()


def _merge(a: Path, b: Path) -> None:
    for c in sorted(a.iterdir()):
        t = b / c.name
        if c.is_dir() and t.is_dir():
            _merge(c, t)
        else:
            os.rename(c, t)
    a.rmdir()
