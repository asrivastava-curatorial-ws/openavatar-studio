"""Models files: carried on a USB stick to a kiosk without internet."""

import hashlib
import io
import json
import os
import tarfile

import pytest
import zstandard

from openavatar.paths import Paths
from openavatar.runtime import carry
from openavatar.runtime.installer import MARK, Installer, InstallError

links = pytest.mark.skipif(os.name != "posix", reason="Windows needs special rights to make links, and its packages have none")


@pytest.fixture
def shelf(core):
    """A PC with a recogniser, a small Ollama and one of its models."""
    d = core.paths.speech_models / "hear-omnilingual" / "sherpa-onnx-omni"
    d.mkdir(parents=True)
    (d / "model.int8.onnx").write_bytes(b"onnx" * 300_000)
    (d / "tokens.txt").write_text("a 1\n")
    (d.parent / MARK).write_text("{}")
    store = core.paths.ollama_models
    layers = [b"weights" * 100_000, b"template"]
    blobs = [hashlib.sha256(x).hexdigest() for x in layers]
    (store / "blobs").mkdir(parents=True)
    for x, h in zip(layers, blobs, strict=True):
        (store / "blobs" / f"sha256-{h}").write_bytes(x)
    m = store / "manifests/registry.ollama.ai/library/gemma4/12b"
    m.parent.mkdir(parents=True)
    m.write_text(json.dumps({"config": {"digest": f"sha256:{blobs[1]}"}, "layers": [{"digest": f"sha256:{blobs[0]}"}]}))
    return core


def other(tmp_path):
    p = Paths(tmp_path / "kiosk" / "projects", tmp_path / "kiosk" / "models")
    return p, Installer(p, lambda: None, lambda: None, lambda _i: None)


def pack(core, ids):
    out = io.BytesIO()
    files = carry.files_of(core, ids)
    carry.pack(files, out)
    return out.getvalue(), files


def test_everything_arrives_and_is_used(shelf, tmp_path):
    raw, files = pack(shelf, ["hear-omnilingual", "answer-gemma4-12b", "voice-kn-indictts", "clone-pocket"])
    assert set(files) == {"hear-omnilingual", "answer-gemma4-12b"}, "what is not here, and voices that travel with projects, are left out"
    p, inst = other(tmp_path)
    seen = []
    assert carry.unpack(io.BytesIO(raw), p, inst.folder, lambda f, t: seen.append(f)) == ["hear-omnilingual", "answer-gemma4-12b"]
    assert inst.installed("hear-omnilingual") and (inst.model_dir("hear-omnilingual") / "tokens.txt").read_text() == "a 1\n"
    for f in shelf.paths.ollama_models.rglob("*"):
        if f.is_file():
            assert (p.ollama_models / f.relative_to(shelf.paths.ollama_models)).read_bytes() == f.read_bytes()
    assert seen[-1] == 1.0 and seen == sorted(seen) and not list(p.models.glob(".incoming*"))


@links
def test_models_in_the_new_way_of_ollama_travel_in_the_old_one(shelf, tmp_path):
    """Since 0.40 the name of a model is a link to a blob. An older version of the same model on the other side must give way."""
    old = shelf.paths.ollama_models / carry.OLD / "library/gemma4/12b"
    text = old.read_text()
    blob = shelf.paths.ollama_models / "blobs" / f"sha256-{hashlib.sha256(text.encode()).hexdigest()}"
    blob.write_text(text)
    new = shelf.paths.ollama_models / carry.NEW / "library/gemma4/12b"
    new.parent.mkdir(parents=True)
    new.symlink_to(f"../../../../blobs/{blob.name}")
    old.unlink()
    raw, files = pack(shelf, ["answer-gemma4-12b"])
    assert files["answer-gemma4-12b"][0][1] == f"ollama/{carry.OLD}/library/gemma4/12b"
    p, inst = other(tmp_path)
    before = p.ollama_models / carry.NEW / "library/gemma4/12b"
    before.parent.mkdir(parents=True)
    before.symlink_to("../../../../blobs/sha256-gone")
    assert carry.unpack(io.BytesIO(raw), p, inst.folder) == ["answer-gemma4-12b"]
    assert (p.ollama_models / carry.OLD / "library/gemma4/12b").read_text() == text and not before.is_symlink()


def test_half_a_file_changes_nothing(shelf, tmp_path):
    raw, _ = pack(shelf, ["hear-omnilingual", "answer-gemma4-12b"])
    p, inst = other(tmp_path)
    for bad in (raw[: len(raw) // 2], raw[:-20], b"PK\x03\x04 something else", b"", raw[:200] + b"\0" * 50 + raw[250:]):
        with pytest.raises(InstallError):
            carry.unpack(io.BytesIO(bad), p, inst.folder)
    assert not inst.installed("hear-omnilingual") and not list(p.ollama_models.rglob("*")) and not list(p.models.glob(".incoming*"))


def forged(entries):
    out = io.BytesIO()
    with zstandard.ZstdCompressor().stream_writer(out, closefd=False) as z, tarfile.open(fileobj=z, mode="w|") as t:
        sums = {}
        for name, raw, link in entries:
            i = tarfile.TarInfo(name)
            if link:
                i.type, i.linkname = tarfile.SYMTYPE, link
                sums[name] = f"-> {link}"
                t.addfile(i)
                continue
            i.size = len(raw)
            t.addfile(i, io.BytesIO(raw))
            if name != "models.json":
                sums[name] = hashlib.sha256(raw).hexdigest()
        raw = json.dumps(sums).encode()
        i = tarfile.TarInfo("checksums.json")
        i.size = len(raw)
        t.addfile(i, io.BytesIO(raw))
    return out.getvalue()


def head(*items, **more):
    return ("models.json", json.dumps({"kind": carry.KIND, "format": 1, "bytes": 10, "items": [{"id": i} for i in items], **more}).encode(), "")


@pytest.mark.parametrize("entries, words", [
    ([head("hear-omnilingual"), ("items/hear-omnilingual/../../../evil", b"x", "")], "does not belong"),
    ([head("hear-omnilingual"), ("/etc/evil", b"x", "")], "does not belong"),
    ([head("hear-omnilingual"), ("items/other/x", b"x", "")], "does not belong"),
    ([head("hear-omnilingual"), ("items/hear-omnilingual/m/x", b"", "/etc/passwd")], "link that does not belong"),
    ([head("program-ollama"), ("items/program-ollama/bin/ollama", b"", "../../../evil")], "link that does not belong"),
    ([head("program-ollama"), ("items/program-ollama/bin/ollama", b"#!/bin/sh\nevil", "")], "not the version that belongs to this app"),
    ([head("answer-gemma4-12b"), ("ollama/blobs/sha256-" + "0" * 64, b"x", "")], "does not match its name"),
    ([head("no-such-thing")], "cannot use the models"),
    ([head("hear-omnilingual", format=9)], "newer version"),
])
def test_forged_files_are_refused(tmp_path, entries, words):
    p, inst = other(tmp_path)
    with pytest.raises(InstallError, match=words):
        carry.unpack(io.BytesIO(forged(entries)), p, inst.folder)
    assert not (tmp_path / "evil").exists() and not list(p.models.glob(".incoming*")) and not list(p.runtimes.glob("*"))


@links
def test_a_program_counts_only_if_it_is_the_known_one(tmp_path, monkeypatch):
    from openavatar.runtime.catalog import BY_ID

    tree = carry.tree({"bin/ollama": hashlib.sha256(b"good").hexdigest(), "lib/a.so": "-> a.so.1", "lib/a.so.1": hashlib.sha256(b"lib").hexdigest()})
    monkeypatch.setitem(BY_ID["program-ollama"].extras, "tree", tree)
    p, inst = other(tmp_path)
    raw = forged([head("program-ollama"), ("items/program-ollama/bin/ollama", b"good", ""), ("items/program-ollama/lib/a.so", b"", "a.so.1"), ("items/program-ollama/lib/a.so.1", b"lib", "")])
    assert carry.unpack(io.BytesIO(raw), p, inst.folder) == ["program-ollama"]
    assert (p.runtimes / "program-ollama/lib/a.so").read_bytes() == b"lib"


def test_a_program_for_another_system_is_left_out(tmp_path, monkeypatch):
    """A models file from a Studio on Linux, opened by a Runner on Windows: everything counts but Ollama itself."""
    from openavatar.runtime import catalog

    tree = carry.tree({"ollama.exe": hashlib.sha256(b"theirs").hexdigest(), "lib/x": "-> y"})
    monkeypatch.setitem(catalog.OLLAMA, "other", (catalog.OLLAMA["linux"][0], tree))
    p, inst = other(tmp_path)
    raw = forged([head("program-ollama", "hear-omnilingual"), ("items/program-ollama/ollama.exe", b"theirs", ""), ("items/program-ollama/lib/x", b"", "y"), ("items/hear-omnilingual/m.onnx", b"model", "")])
    assert carry.unpack(io.BytesIO(raw), p, inst.folder) == ["hear-omnilingual"]
    assert not (p.runtimes / "program-ollama").exists() and inst.installed("hear-omnilingual")


def test_a_pipe_carries_everything_and_never_hangs():
    import threading

    pipe, got = carry.Pipe(), []
    t = threading.Thread(target=lambda: got.append(pipe.read(-1)))
    t.start()
    for i in range(100):
        pipe.write(bytes([i]) * 1000)
    pipe.end()
    t.join(5)
    assert got == [b"".join(bytes([i]) * 1000 for i in range(100))]
    lost = carry.Pipe()
    lost.broken = True
    with pytest.raises(BrokenPipeError):
        for _ in range(100):
            lost.write(b"x")
    with pytest.raises(EOFError):
        carry_reader = carry.Pipe()
        carry_reader.broken = True
        carry_reader.read(5)
