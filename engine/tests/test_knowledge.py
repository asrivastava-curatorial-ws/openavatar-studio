"""Documents in, right passage and right page out, in three languages."""

import asyncio
from pathlib import Path

import pytest

from openavatar.db import Database
from openavatar.knowledge import parse
from openavatar.knowledge.store import KnowledgeStore, chunk_pages
from openavatar.paths import PACKAGE

GUIDE = PACKAGE / "data" / "samples" / "Sample visitor guide.pdf"


@pytest.fixture
async def store(tmp_path):
    (tmp_path / "docs").mkdir()
    k = KnowledgeStore(Database(tmp_path / "x.db"), tmp_path / "docs")
    await k.start()
    cid = k.create_collection("Museum")
    k.add_document(cid, GUIDE.name, GUIDE.read_bytes())
    await asyncio.wait_for(k._queue.join(), 20)
    yield k, cid
    await k.stop()
    k.db.close()


async def test_every_answer_is_credited_to_its_page(store):
    k, cid = store
    doc = k.documents(cid)[0]
    assert (doc["status"], doc["pages"]) == ("ready", 4)
    for question, page, inside in [
        ("When was the Harrowgate engine built?", 2, "Harrowgate"),
        ("what time do you open", 1, "9:30"),
        ("who designed the vayu glider", 3, "Lalitha"),
        ("which village did the Kaveri water wheel light", 3, "Hosahalli"),
        ("हैरोगेट इंजन कब बना था", 2, "Harrowgate"),
        ("ವಾಯು ಗ್ಲೈಡರ್ ಯಾರು ವಿನ್ಯಾಸಗೊಳಿಸಿದರು", 3, "Vayu"),
    ]:
        found = await k.search([cid], question)
        assert found.hits, question
        top = found.hits[0]
        assert inside in top.text or inside in top.heading, (question, top)
        assert top.page == page, (question, top.page, top.text[:80])


async def test_unrelated_question_finds_nothing(store):
    k, cid = store
    found = await k.search([cid], "what is the capital of France")
    assert found.confidence < 0.2


async def test_misheard_names_are_repaired(store):
    k, cid = store
    fixed = k.repair([cid], [], "how heavy is the harrow gate engine and who is lalita shenvy")
    assert "Lalitha Shenvi" in fixed


async def test_prepared_answers(store):
    k, cid = store
    k.save_faq(cid, "en", "Where are the toilets?", "Behind the staircase.", ["where is the washroom"])
    assert (await k.prepared([cid], "where is the toilet please", "en")).answer == "Behind the staircase."
    assert (await k.prepared([cid], "where is the washroom?", "en")).answer == "Behind the staircase."
    assert await k.prepared([cid], "where is the engine", "en") is None
    assert await k.prepared([cid], "where are the toilets", "hi") is None


async def test_bad_files_are_refused_kindly(store):
    k, cid = store
    with pytest.raises(parse.ParseError, match="not supported"):
        k.add_document(cid, "virus.exe", b"MZ")
    with pytest.raises(parse.ParseError, match="already"):
        k.add_document(cid, "again.pdf", GUIDE.read_bytes())
    did = k.add_document(cid, "../../etc/broken.pdf", b"%PDF-1.4 nonsense")
    await asyncio.wait_for(k._queue.join(), 20)
    d = next(x for x in k.documents(cid) if x["id"] == did)
    assert d["status"] == "failed" and "damaged" in d["detail"] and d["filename"] == "broken.pdf"
    assert not list(Path(k.folder).parent.glob("etc*"))


async def test_deleting_removes_everything(store):
    k, cid = store
    did = k.documents(cid)[0]["id"]
    k.delete_document(did)
    assert not (await k.search([cid], "Harrowgate engine")).hits
    assert not list(k.folder.iterdir()) and k.db.one("SELECT count(*) n FROM vectors")["n"] == 0


def test_passages_never_mix_pages():
    pages = [parse.Page(1, "# One\nAlpha is first. It ends here."), parse.Page(2, "Beta is second. This sentence runs"), parse.Page(3, "over the page. Gamma is third.")]
    pieces = chunk_pages(pages)
    where = {w: p for w in ("Alpha", "Beta", "Gamma") for p, _, t in pieces if w in t}
    assert where == {"Alpha": 1, "Beta": 2, "Gamma": 3}
    assert any("This sentence runs over the page." in t for _, _, t in pieces)


def test_words_that_sound_the_same_follow_the_documents():
    from openavatar.knowledge.phonetic import SpellingRepair

    r = SpellingRepair(["dam", "Krishnaraja Sagara", "plane"])
    assert r("Which damn did you build?") == "Which dam did you build?"
    assert r("Is it plain?") == "Is it plane?"
    assert SpellingRepair(["engine"])("damn") == "damn"
    assert SpellingRepair(["dam", "damn"])("damn") == "damn"
