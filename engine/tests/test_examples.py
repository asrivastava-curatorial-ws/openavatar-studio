"""The two ready-made avatars: complete, safe, and quick for the questions on their display."""

import asyncio

import pytest

from openavatar import characters, examples, languages
from openavatar.dialogue.guard import Guard
from openavatar.dialogue.session import Session
from openavatar.llm import prompts

IDS = ("visvesvaraya", "guwahati")


def test_both_are_offered(core):
    found = {x["id"]: x for x in examples.all_examples(core)}
    assert set(found) == set(IDS)
    shipped = {c["model"] for c in characters.shipped(core.paths)}
    for i in IDS:
        assert examples._read(i)["avatar"]["look"]["model"] in shipped or not shipped, "its 3D character is part of the app"
        assert found[i]["avatar"] is None
    with pytest.raises(KeyError):
        examples.add(core, "../../etc")


@pytest.mark.parametrize("eid", IDS)
async def test_an_example_is_complete(core, eid):
    d = examples._read(eid)
    made = examples.add(core, eid)
    await core.knowledge.settled()
    a = core.avatar(made["avatar"])
    assert core.stage(made["stage"])["avatar"] == made["avatar"]
    docs = core.knowledge.documents(made["collection"])
    assert [x["status"] for x in docs] == ["ready"]
    assert a["answers"]["knowledge"] == [made["collection"]]
    assert next(x for x in examples.all_examples(core) if x["id"] == eid)["avatar"] == made["avatar"]
    for lang in a["languages"]:
        assert a["greetings"][lang]
        assert 3 <= len(a["quick"][lang]) <= 6
        for text in [a["greetings"][lang], *a["quick"][lang], *(q[k] for q in d["faqs"] if q["lang"] == lang for k in ("question", "answer"))]:
            assert languages.script_share(text, languages.get(lang)) > 0.7, f"not written in {lang}: {text}"
            assert Guard(a).may_be_said(text)
            assert Guard(a).quick(text) is None, text
    # what the notes say can be found
    q = "How long is the Krishnaraja Sagara dam?" if eid == "visvesvaraya" else "What is in the Space Odyssey Building?"
    found = await core.knowledge.search(a["answers"]["knowledge"], q, limit=3)
    assert ("2,620" if eid == "visvesvaraya" else "Astronomy Gallery") in " ".join(h.text for h in found.hits)


async def test_tap_questions_of_sir_mv_are_answered_without_a_model(core):
    from tests.conftest import FakeClient

    made = examples.add(core, "visvesvaraya")
    await core.knowledge.settled()
    a = core.avatar(made["avatar"])
    client = FakeClient()
    s = Session(core, core.stage(made["stage"]), a, client, core.hear_pool, core.speak_pool)
    client.session = s
    await s.start()
    n = 0
    for lang in a["languages"]:
        s.lang = lang
        for q in a["quick"][lang]:
            await s.ask(q)
            n += 1
            done = await client.until("done", n)
            assert done["outcome"] == "prepared", q
            while s._active:
                await asyncio.sleep(0.01)
    assert core.fake_llm.calls == []
    await s.close()


async def test_the_receptionist_says_that_she_is_a_program(core):
    a = core.avatar(examples.add(core, "guwahati")["avatar"])
    await core.knowledge.settled()
    for lang, question, word in (("en", "Who are you?", "computer program"), ("en", "Are you a robot?", "computer program"), ("hi", "आप कौन हैं?", "कंप्यूटर प्रोग्राम"), ("as", "আপুনি কোন?", "প্ৰগ্ৰাম")):
        faq = await core.knowledge.prepared(a["answers"]["knowledge"], question, lang)
        assert faq and word in faq.answer, question


async def test_sir_mv_speaks_for_himself_and_says_what_he_is(core):
    a = core.avatar(examples.add(core, "visvesvaraya")["avatar"])
    t = prompts.system_prompt(a, "kn")
    assert "in the first person" in t
    assert "AI portrayal" in t
    assert "You lived until 1962" in t
    assert all(any(w in a["greetings"][c] for w in ("AI", "एआई", "ಎಐ")) for c in a["languages"]), "the greeting says that he is an AI"
    g = core.avatar(examples.add(core, "guwahati")["avatar"])
    assert "Not known: opening hours, ticket prices" in prompts.system_prompt(g, "as")
