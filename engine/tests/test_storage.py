"""The two storage folders: choosing, remembering, moving, and refusing to lose anything."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from openavatar import paths
from openavatar.db import Database


@pytest.fixture(autouse=True)
def clean(tmp_path, monkeypatch):
    for k in ("OPENAVATAR_HOME", "OPENAVATAR_PROJECTS", "OPENAVATAR_MODELS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("OPENAVATAR_CONFIG", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))


def test_two_folders_are_remembered(tmp_path):
    first = paths.Paths()
    assert not first.chosen and first.projects != first.models
    first.remember(projects=tmp_path / "work" / "projects", models=tmp_path / "big" / "models")
    again = paths.Paths()
    assert again.chosen
    assert again.projects == tmp_path / "work" / "projects" and again.models == tmp_path / "big" / "models"
    assert again.ollama_models.is_relative_to(again.models) and again.db.is_relative_to(again.projects)


def _others(folder: Path) -> str:
    """The rights of the folder, if other people who use this PC may look into it."""
    if os.name == "posix":
        return oct(folder.stat().st_mode) if folder.stat().st_mode & 0o077 else ""
    said = subprocess.run(["icacls", str(folder)], capture_output=True, text=True, check=True, stdin=subprocess.DEVNULL).stdout
    return said if said.count("(F)") != 3 or said.count(":(") != 3 or "(I)" in said else ""  # this person, the system and the administrators, and nothing from the drive


@pytest.mark.skipif(sys.platform == "win32" and hasattr(__import__("ctypes").windll.ntdll, "wine_get_version"), reason="Wine does not change such rights")
def test_projects_are_closed_to_other_people(tmp_path):
    p = paths.Paths(tmp_path / "a" / "projects", tmp_path / "a" / "models")
    p.voices.joinpath("v.wav").write_bytes(b"x")
    assert not _others(p.projects)
    paths.move_folder(p.projects, tmp_path / "b")
    assert (tmp_path / "b" / "voices" / "v.wav").read_bytes() == b"x" and not _others(tmp_path / "b")
    q = paths.Paths(tmp_path / "b", p.models)
    assert q.projects == tmp_path / "b" and not _others(q.projects)


def test_environment_wins(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAVATAR_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("OPENAVATAR_MODELS", str(tmp_path / "elsewhere"))
    p = paths.Paths()
    assert p.projects == tmp_path / "home" / "projects" and p.models == tmp_path / "elsewhere"


def test_missing_drive_is_reported_instead_of_starting_empty(tmp_path):
    p = paths.Paths(tmp_path / "usb" / "projects", tmp_path / "usb" / "models")
    p.remember()
    os.rename(tmp_path / "usb", tmp_path / "unplugged")
    with pytest.raises(paths.StorageError, match="drive connected"):
        paths.Paths()
    assert not (tmp_path / "usb").exists()
    os.rename(tmp_path / "unplugged", tmp_path / "usb")
    assert paths.Paths().projects == tmp_path / "usb" / "projects"


@pytest.mark.parametrize("other_drive", [False, True])
def test_move_keeps_every_file(tmp_path, monkeypatch, other_drive):
    p = paths.Paths(tmp_path / "a" / "projects", tmp_path / "a" / "models")
    db = Database(p.db)
    db.set("hello", "world")
    db.close()
    (p.documents / "ಕನ್ನಡ ಮಾರ್ಗದರ್ಶಿ.pdf").write_bytes(b"x" * 5000)
    if other_drive:
        real = os.stat

        class Stat:
            def __init__(self, s, dev):
                self._s, self.st_dev = s, dev

            def __getattr__(self, k):
                return getattr(self._s, k)

        monkeypatch.setattr(Path, "stat", lambda self, **k: Stat(real(self, **k), 1 if str(self).startswith(str(tmp_path / "a")) else 2))
    seen = []
    paths.move_folder(p.projects, tmp_path / "b" / "projects", lambda f, t: seen.append(f))
    monkeypatch.undo()
    assert (tmp_path / "b/projects/documents/ಕನ್ನಡ ಮಾರ್ಗದರ್ಶಿ.pdf").read_bytes() == b"x" * 5000
    d = Database(tmp_path / "b" / "projects" / "openavatar.db")
    assert d.get("hello") == "world" and seen[-1] == 1.0
    d.close()
    assert not (tmp_path / "a" / "projects").exists()  # nothing is left behind


def test_failed_copy_changes_nothing(tmp_path, monkeypatch):
    src, dst = tmp_path / "src", tmp_path / "dst"
    src.mkdir()
    for i in range(3):
        (src / f"{i}.bin").write_bytes(bytes([i]) * 1000)
    real = os.stat

    class Stat:
        def __init__(self, s, dev):
            self._s, self.st_dev = s, dev

        def __getattr__(self, k):
            return getattr(self._s, k)

    monkeypatch.setattr(Path, "stat", lambda self, **k: Stat(real(self, **k), 1 if "src" in str(self) else 2))
    good = paths.shutil.copy2
    monkeypatch.setattr(paths.shutil, "copy2", lambda a, b: Path(b).write_bytes(b"corrupt") if Path(a).name == "2.bin" else good(a, b))
    with pytest.raises(paths.StorageError, match="does not match"):
        paths.move_folder(src, dst)
    monkeypatch.undo()
    assert sorted(f.name for f in src.iterdir()) == ["0.bin", "1.bin", "2.bin"]
    assert not list(dst.rglob("*.bin"))


def test_unsafe_choices_are_explained(tmp_path):
    ok = paths.inspect(str(tmp_path / "new"))
    assert ok["ok"] and ok["free_gb"] > 0
    assert not paths.inspect("relative/path")["ok"]
    assert not paths.inspect("/")["ok"] and not paths.inspect(str(Path.home()))["ok"] and not paths.inspect("/etc")["ok"]
    assert "inside each other" in paths.inspect(str(tmp_path / "m" / "p"), other=tmp_path / "m")["message"]
    assert "are needed" in paths.inspect(str(tmp_path / "new"), need_gb=10**7)["message"]
    with pytest.raises(paths.StorageError):
        paths.move_folder(tmp_path, tmp_path / "inside")
    (tmp_path / "s").mkdir()
    (tmp_path / "t").mkdir()
    (tmp_path / "s" / "a.txt").write_text("1")
    (tmp_path / "t" / "a.txt").write_text("2")
    with pytest.raises(paths.StorageError, match="same name"):
        paths.move_folder(tmp_path / "s", tmp_path / "t")
    assert (tmp_path / "t" / "a.txt").read_text() == "2"


def test_pointer_survives_nonsense(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "storage.json").write_text("{broken")
    assert not paths.Paths().chosen
    (tmp_path / "config" / "storage.json").write_text(json.dumps({"projects": 5}))
    assert not paths.Paths().chosen


def test_a_drive_that_is_closed_to_us_is_left_out(tmp_path, monkeypatch):
    """Another person's USB stick is in the list of drives, but not even its name may be looked up."""
    import psutil

    mine, theirs = tmp_path / "mine", tmp_path / "media" / "other" / "STICK"
    mine.mkdir()
    real = Path.exists

    def exists(self, **kw):
        if self.is_relative_to(theirs):
            raise PermissionError(13, "Permission denied", str(self))
        return real(self, **kw)

    monkeypatch.setattr(Path, "exists", exists)
    part = psutil.disk_partitions(all=True)[0]._replace(fstype="ext4", opts="rw")
    monkeypatch.setattr(psutil, "disk_partitions", lambda all=False: [part._replace(mountpoint=str(m)) for m in (mine, theirs)])
    monkeypatch.setattr(paths.os, "access", lambda p, _m: Path(p).is_relative_to(mine))
    assert [d["folder"] for d in paths.suggest()] == [str(mine / "OpenAvatar-Studio")]
    assert paths.inspect(str(theirs / "OpenAvatar-Studio"))["message"] == "You do not have permission to write here."


def test_the_home_folder_is_offered_even_if_its_drive_counts_as_read_only(tmp_path, monkeypatch):
    """The system's drive of a Mac is sealed; what people write is on another one that is mounted into it."""
    import psutil

    disk = tmp_path / "Volumes" / "Disk"
    disk.mkdir(parents=True)
    part = psutil.disk_partitions(all=True)[0]
    monkeypatch.setattr(psutil, "disk_partitions", lambda all=False: [part._replace(mountpoint=Path.home().anchor, fstype="apfs", opts="ro,local"), part._replace(mountpoint=str(disk), fstype="apfs", opts="rw,local")])
    assert sorted(d["folder"] for d in paths.suggest()) == sorted([str(Path.home() / "OpenAvatar-Studio"), str(disk / "OpenAvatar-Studio")])


def test_looking_for_a_folder_goes_up_to_the_drives_on_windows(tmp_path):
    (tmp_path / "here").mkdir()
    d = paths.browse(str(tmp_path))
    assert d["folders"] == ["here"] and d["parent"] == str(tmp_path.parent)
    top = paths.browse(tmp_path.anchor)
    if sys.platform != "win32":
        assert top["parent"] is None
        return
    assert top["parent"] == paths.DRIVES
    drives = paths.browse(paths.DRIVES)
    assert tmp_path.anchor in drives["folders"] and drives["folder"] == "" and drives["parent"] is None
