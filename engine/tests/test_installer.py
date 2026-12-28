"""Downloads: resumed, checked, unpacked safely, paused, and added from a file."""

import asyncio
import hashlib
import io
import random
import tarfile
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from openavatar.paths import Paths
from openavatar.runtime import installer
from openavatar.runtime.catalog import Item, Part
from openavatar.runtime.installer import Installer, InstallError


def archive(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:bz2") as t:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    return out.getvalue()


@pytest.fixture
def web():
    """A small web server that understands ranges and can cut a transfer short."""
    files: dict[str, bytes] = {}
    asked: list[tuple[str, str]] = []
    cut: dict[str, int] = {}

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            name = self.path.lstrip("/")
            asked.append((name, self.headers.get("Range", "")))
            if name not in files:
                self.send_error(404)
                return
            data, start = files[name], 0
            if r := self.headers.get("Range"):
                start = int(r.removeprefix("bytes=").rstrip("-"))
            self.send_response(206 if start else 200)
            self.send_header("Content-Length", str(len(data) - start))
            self.end_headers()
            body = data[start:]
            if name in cut:
                body = body[: cut.pop(name)]
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield type("Web", (), {"files": files, "asked": asked, "cut": cut, "url": f"http://127.0.0.1:{srv.server_port}"})
    srv.shutdown()


@pytest.fixture
def make(tmp_path, monkeypatch, web):
    items: dict[str, Item] = {}
    monkeypatch.setattr(installer, "BY_ID", items)
    changed: list[str] = []

    def add(iid: str, data: bytes, sha: str | None = None, kind: str = "hear") -> Item:
        web.files[f"{iid}.tar.bz2"] = data
        items[iid] = Item(iid, kind, iid, "", (), "MIT", "", (Part(f"{web.url}/{iid}.tar.bz2", len(data), hashlib.sha256(data).hexdigest() if sha is None else sha),))
        return items[iid]

    return type("Kit", (), {"add": staticmethod(add), "changed": changed, "new": staticmethod(lambda: Installer(Paths(tmp_path / "p", tmp_path / "m"), lambda: None, lambda: None, changed.append))})


async def finished(i: Installer, *ids: str) -> None:
    await asyncio.wait_for(asyncio.gather(*(i._tasks[x] for x in ids)), 20)


def test_several_downloads_are_checked_and_unpacked(make):
    async def go():
        i = make.new()
        for n in ("a", "b", "c"):
            make.add(n, archive({f"model-{n}/weights.onnx": n.encode() * 50000, f"model-{n}/tokens.txt": b"x"}))
            i.start(n)
        await finished(i, "a", "b", "c")
        for n in ("a", "b", "c"):
            assert i.installed(n)
            assert (i.model_dir(n) / "weights.onnx").read_bytes() == n.encode() * 50000
        assert sorted(make.changed) == ["a", "b", "c"]
        assert not [f for f in i.paths.speech_models.iterdir() if f.name.startswith(".")]  # nothing half-finished is left

    asyncio.run(go())


def test_a_broken_transfer_continues_where_it_stopped(make, web):
    async def go():
        i = make.new()
        noise = random.Random(1).randbytes(1_500_000)
        data = archive({"m/w.onnx": noise})
        make.add("a", data)
        web.cut["a.tar.bz2"] = len(data) // 2
        i.start("a")
        await finished(i, "a")
        assert i.installed("a"), i.jobs["a"]
        assert (i.model_dir("a") / "w.onnx").read_bytes() == noise
        kept = int(web.asked[1][1].removeprefix("bytes=").rstrip("-"))
        assert len(data) // 2 - (1 << 18) <= kept <= len(data) // 2  # only the last piece is fetched again

    asyncio.run(go())


def test_wrong_files_are_refused_with_a_reason(make, web):
    async def go():
        i = make.new()
        make.add("forged", archive({"m/w": b"1"}), sha="0" * 64)
        make.add("gone", archive({"m/w": b"1"}))
        del web.files["gone.tar.bz2"]
        make.add("climbing", archive({"../../outside.txt": b"no"}))
        for n in ("forged", "gone", "climbing"):
            i.start(n)
        await finished(i, "forged", "gone", "climbing")
        assert "checksum" in i.jobs["forged"]["error"]
        assert "no longer available" in i.jobs["gone"]["error"]
        assert "could not be unpacked" in i.jobs["climbing"]["error"]
        assert not any(i.installed(n) for n in ("forged", "gone", "climbing"))
        assert not list(i.paths.models.rglob("outside.txt"))

    asyncio.run(go())


def test_a_file_carried_over_by_hand_is_checked_too(make, tmp_path):
    async def go():
        i = make.new()
        data = archive({"m/w.onnx": b"good"})
        make.add("a", data)
        bad, good = tmp_path / "bad.tar.bz2", tmp_path / "good.tar.bz2"
        bad.write_bytes(data[:-9])
        good.write_bytes(data)
        with pytest.raises(InstallError, match="not the expected file"):
            await i.add_from_file("a", bad)
        assert not i.installed("a")
        await i.add_from_file("a", good)
        assert i.installed("a")
        await i.remove("a")
        assert not i.installed("a")

    asyncio.run(go())


def test_zip_archives_as_for_windows(tmp_path):
    good, bad = tmp_path / "good.zip", tmp_path / "bad.zip"
    with zipfile.ZipFile(good, "w") as z:
        z.writestr("ollama.exe", b"program")
        z.writestr("lib/ollama/ggml.dll", b"library")
    installer.unpack(good, tmp_path / "a")
    assert (tmp_path / "a/ollama.exe").read_bytes() == b"program" and (tmp_path / "a/lib/ollama/ggml.dll").is_file()
    for name in ("../evil", "/evil", "C:/evil", "x/..\\..\\evil"):
        with zipfile.ZipFile(bad, "w") as z:
            z.writestr(name, b"x")
        with pytest.raises(InstallError, match="leave its folder"):
            installer.unpack(bad, tmp_path / "b")
    bad.write_bytes(b"no archive")
    with pytest.raises(InstallError, match="could not be unpacked"):
        installer.unpack(bad, tmp_path / "c")
