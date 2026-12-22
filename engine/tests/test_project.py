"""Project files: what the Studio puts in, and what a kiosk gets out."""

import asyncio
import io
import json
import zipfile

import numpy as np
import pytest

from openavatar import examples, project
from openavatar.audio import dsp
from openavatar.db import Database
from openavatar.runner.library import Library, RunnerPaths
from openavatar.runner.site import FILE, Site


@pytest.fixture
async def published(core):
    """The Sir MV example with a cloned voice, ready to be published."""
    made = examples.add(core, "visvesvaraya")
    await asyncio.wait_for(core.knowledge.settled(), 60)
    voice = core.save_clone("Archive", "en", "", (0.3 * np.sin(np.arange(24000 * 6) / 12)).astype(np.float32), 24000, {"speaker": "Sir MV", "given_by": "The family", "agreed": True})
    core.save_avatar(made["avatar"], {"voice": {"en": voice["id"]}})
    p = project.save(core, None, {"name": "Entrance hall", "displays": [made["stage"]]})
    return core, p, made


def paths_for(tmp_path, name="kiosk"):
    return RunnerPaths(tmp_path / name / "projects", tmp_path / name / "models")


async def test_only_what_belongs_to_the_displays_goes_in(published, tmp_path):
    core, p, made = published
    core.db.run("INSERT INTO conversations VALUES('c1','a','s',1,2)")
    core.db.run("INSERT INTO turns(conversation_id,at,lang,heard,question,answer,outcome) VALUES('c1',1,'en','x','a private question','x','answered')")
    core.set_secret("cloud_key", "sk-secret")
    head = await asyncio.to_thread(project.write, core, p, tmp_path / "x.oav")
    raw = (tmp_path / "x.oav").read_bytes()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names, everything = set(z.namelist()), b"".join(z.read(n) for n in z.namelist())
    assert head["version"] == 1 and [a["name"] for a in head["avatars"]] == ["Sir M. Visvesvaraya"]
    assert b"a private question" not in everything and b"sk-secret" not in everything and b"Nandi" not in everything
    assert core.stage(made["stage"])["token"].encode() not in everything, "links are made afresh on every kiosk"
    assert sum(n.startswith("voices/") for n in names) == 1 and sum(n.startswith("documents/") for n in names) == 1
    assert json.loads(project.look(tmp_path / "x.oav")["voices"][0]["consent"])["given_by"] == "The family"


async def test_the_version_counts_changes_not_files(published, tmp_path):
    core, p, made = published
    for want in (1, 1):
        head = await asyncio.to_thread(project.write, core, project.get(core, p["id"]), tmp_path / "x.oav")
        project.noted(core, head)
        assert head["version"] == want
    assert not project.overview(core, project.get(core, p["id"]))["changed"]
    core.save_avatar(made["avatar"], {"persona": {"style": "Shorter answers."}})
    assert project.overview(core, project.get(core, p["id"]))["changed"]
    assert (await asyncio.to_thread(project.write, core, project.get(core, p["id"]), tmp_path / "x.oav"))["version"] == 2


async def test_a_kiosk_finds_the_same_answers(published, tmp_path):
    core, p, made = published
    await asyncio.to_thread(project.write, core, p, tmp_path / "x.oav")
    paths = paths_for(tmp_path)
    lib = Library(paths, Site(paths.projects / FILE))
    d = lib.add(tmp_path / "x.oav")
    there = RunnerPaths(tmp_path / "kiosk" / "projects", tmp_path / "kiosk" / "models")
    assert there.project.name.startswith("v1-") and there.db.is_file() and d["name"] == "Entrance hall"
    from openavatar.knowledge.store import KnowledgeStore

    k = KnowledgeStore(Database(there.db), there.documents)
    cols = core.avatar(made["avatar"])["answers"]["knowledge"]
    for q in ("How long is the Krishnaraja Sagara dam?", "Where was he born?", "मेरा सबसे बड़ा बाँध"):
        a, b = await core.knowledge.search(cols, q), await k.search(cols, q)
        assert [(h.document, h.page, h.text) for h in a.hits] == [(h.document, h.page, h.text) for h in b.hits] and a.confidence == b.confidence, q
    assert (await k.prepared(cols, "Who are you?", "en")).answer == (await core.knowledge.prepared(cols, "Who are you?", "en")).answer
    assert k.repair(cols, [], "krishna raja sagar") == core.knowledge.repair(cols, [], "krishna raja sagar")
    doc = k.documents(cols[0])[0]
    assert k.file(doc).read_bytes() == core.knowledge.file(core.knowledge.documents(cols[0])[0]).read_bytes()
    k.db.close()


async def test_sentences_already_spoken_travel_along(published, tmp_path):
    core, p, _ = published
    await project.speak_answers(core, p)
    await asyncio.to_thread(project.write, core, p, tmp_path / "x.oav")
    paths = paths_for(tmp_path)
    Library(paths, Site(paths.projects / FILE)).add(tmp_path / "x.oav")
    spoken = list((paths.cache / "speech").glob("*/*.oas"))
    assert len(spoken) > 20 and all((core.paths.cache / "speech" / f.parent.name / f.name).read_bytes() == f.read_bytes() for f in spoken)


def damaged(src, dst, change):
    """A copy of a project file in which something is wrong."""
    with zipfile.ZipFile(src) as a, zipfile.ZipFile(dst, "w") as b:
        files = {n: a.read(n) for n in a.namelist()}
        change(files)
        for n, raw in files.items():
            b.writestr(n, raw)


async def test_damaged_and_strange_files_are_refused(published, tmp_path):
    core, p, _ = published
    good = tmp_path / "good.oav"
    await asyncio.to_thread(project.write, core, p, good)

    def head(inside, **change):
        inside["project.json"] = json.dumps({**json.loads(inside["project.json"]), **change}).encode()

    voice = next(n for n in zipfile.ZipFile(good).namelist() if n.startswith("voices/"))
    cases = {
        "checksum": lambda f: f.update({voice: f[voice][:-1] + b"x"}),
        "is missing": lambda f: f.pop(voice),
        "does not belong": lambda f: f.update({"../../evil.sh": b"x"}),
        "does not belong there": lambda f: (f.update({"packs/run.py": b"x"}), head(f, files={**json.loads(f["project.json"])["files"], "packs/run.py": "0"})),
        "newer version": lambda f: head(f, format=99),
        "not a project file": lambda f: head(f, kind="something"),
        "damaged": lambda f: head(f, avatars=[{"id": "../x", "name": "x"}]),
    }
    paths = paths_for(tmp_path)
    lib = Library(paths, Site(paths.projects / FILE))
    for words, change in cases.items():
        damaged(good, tmp_path / "bad.oav", change)
        with pytest.raises(project.BadProject, match=words):
            lib.add(tmp_path / "bad.oav")
    (tmp_path / "cut.oav").write_bytes(good.read_bytes()[:-5000])
    with pytest.raises(project.BadProject):
        lib.add(tmp_path / "cut.oav")
    assert not list(paths.library.glob("*")) and not lib.site["playing"], "nothing is left behind"


async def test_an_update_keeps_visitors_questions_and_one_version_to_go_back_to(published, tmp_path):
    core, p, made = published
    paths = paths_for(tmp_path)
    site = Site(paths.projects / FILE)
    lib = Library(paths, site)

    def start():
        """What happens when the engine starts again."""
        s = Site(paths.projects / FILE)
        now = RunnerPaths(tmp_path / "kiosk" / "projects", tmp_path / "kiosk" / "models")
        Library(now, s).settle()
        return Database(now.db), s

    for n in (1, 2, 3):
        core.save_avatar(made["avatar"], {"persona": {"style": f"Style {n}"}})
        head = await asyncio.to_thread(project.write, core, project.get(core, p["id"]), tmp_path / "x.oav")
        project.noted(core, head)
        lib.add(tmp_path / "x.oav")
        db, site = start()
        lib.site = site
        assert json.loads(db.one("SELECT data FROM avatars")["data"])["persona"]["style"] == f"Style {n}"
        assert db.one("SELECT count(*) n FROM turns")["n"] == n - 1, "the questions came along"
        db.run("INSERT INTO conversations VALUES(?,?,?,?,?)", (f"c{n}", "a", "s", n, n))
        db.run("INSERT INTO turns(conversation_id,at,lang,heard,question,answer,outcome) VALUES(?,?,'en','q','q','a','answered')", (f"c{n}", n))
        db.close()
    every = lib.every()
    assert [v["version"] for v in every] == [3, 2] and every[0]["playing"] and every[0]["newest"]
    lib.play(every[1]["key"])
    db, _ = start()
    assert json.loads(db.one("SELECT data FROM avatars")["data"])["persona"]["style"] == "Style 2" and db.one("SELECT count(*) n FROM turns")["n"] == 3
    db.close()


async def test_a_project_with_nothing_or_unread_documents(core, tmp_path):
    p = project.save(core, None, {"name": "  "})
    assert p["name"] == "My project" and not project.overview(core, p)["ready"]
    with pytest.raises(project.BadProject, match="at least one display"):
        project.write(core, p, tmp_path / "x.oav")
    p = project.save(core, p["id"], {"displays": [core.stages()[0]["id"], "gone"]})
    core.db.run("UPDATE documents SET status='reading'")
    o = project.overview(core, p)
    assert not o["ready"] and "still being read" in o["look"][0] and len(o["stages"]) == 1


async def test_vectors_travel_when_complete(core, tmp_path):
    p = project.save(core, None, {"name": "x", "displays": [core.stages()[0]["id"]]})
    head = await asyncio.to_thread(project.write, core, p, tmp_path / "x.oav")
    model = core.knowledge.embedder.id
    assert model in head["collections"][0]["vectors"]
    one = core.db.one("SELECT chunk_id FROM vectors")["chunk_id"]
    core.db.run("DELETE FROM vectors WHERE chunk_id=?", (one,))
    head = await asyncio.to_thread(project.write, core, p, tmp_path / "x.oav")
    assert not head["collections"][0]["vectors"], "an incomplete index is made again on the kiosk"


def test_the_recording_is_readable_after_the_journey():
    x = (0.2 * np.sin(np.arange(24000) / 9)).astype(np.float32)
    y, rate = dsp.read_wav(dsp.write_wav(x, 24000))
    assert rate == 24000 and np.abs(x - y).max() < 1e-3
