"""The rules of a good conversation: answer promptly, never cut in, stop when interrupted, admit not knowing."""

import asyncio
import json

from openavatar.llm.providers import ModelError


async def test_a_question_is_answered_with_its_source(core, talk):
    s, client, say = talk
    await say("when was the harrogate steam engine built", 1.2)
    await client.until("done")
    assert client.of("final")[0]["text"].startswith("when was the Harrowgate")
    assert "1907" in client.spoken()
    assert client.of("sources")[0]["items"][0]["page"] == 2
    head = client.of("speech")[0]
    assert head["bytes"] == round(head["ms"] * 24) * 2 or abs(head["bytes"] / 48 - head["ms"]) < 2
    assert head["lips"] and head["rate"] == 24000
    await client.state("listening")
    turn = core.db.one("SELECT * FROM turns")
    assert turn["outcome"] == "answered" and json.loads(turn["metrics"])["delay_ms"] < 1500
    assert core.db.one("SELECT count(*) n FROM conversations")["n"] == 1


async def test_a_pause_does_not_cut_the_question(core, talk):
    s, client, say = talk
    await say("tell me about the", 0.55)  # sounds unfinished, so wait
    assert not client.of("final")
    await say("vayu glider please", 1.3)
    await client.until("done")
    assert len(client.of("final")) == 1
    assert "vayu glider" in client.of("final")[0]["text"].lower()


async def test_a_draft_is_thrown_away_when_the_visitor_goes_on(core, talk):
    s, client, say = talk
    core.fake_llm.delay = 0.5
    await say("how heavy is the engine", 0.30)  # a draft starts here
    assert s._draft
    await say("of the glider", 1.2)
    await client.until("done")
    assert [m["text"] for m in client.of("final")] == ["how heavy is the engine of the glider"]
    assert core.fake_llm.cancelled == 1 or len(core.fake_llm.calls) == 1
    await client.state("listening")
    assert len(core.db.all("SELECT 1 FROM turns")) == 1


async def test_a_second_half_that_comes_late_is_joined(core, talk):
    s, client, say = talk
    client.SPEED = 1
    core.fake_llm.delay = 0.4
    await say("how heavy is the engine?", 0.55)  # long enough to be taken as finished
    assert len(client.of("final")) == 1
    await say("and who was the person that built it?", 1.2)
    await client.until("final", 2)
    assert client.of("final")[1]["text"] == "how heavy is the engine? and who was the person that built it?"
    await client.until("done")
    assert [t["heard"] for t in core.db.all("SELECT heard FROM turns")] in ([], [client.of("final")[1]["text"]])


async def test_the_visitor_can_interrupt(core, talk):
    s, client, say = talk
    client.SPEED = 1
    core.fake_llm.answer = "This is a long answer that goes on for quite a while. " * 3 + "It has many different parts to it."
    await say("tell me everything about the engine?", 1.0)
    await client.until("speech")
    await asyncio.sleep(0.3)
    core.fake_llm.answer = "We open at half past nine."
    await say("stop what time does the museum open?", 1.2)
    await client.until("stop")
    await client.until("done", 1)
    assert client.of("final")[-1]["text"].startswith("stop what time")
    assert "half past nine" in client.of("speech")[-1]["text"]
    await client.until("stop")
    outcomes = [t["outcome"] for t in core.db.all("SELECT outcome FROM turns ORDER BY id")]
    assert outcomes[0] == "interrupted"


async def test_the_avatar_does_not_answer_itself(core, talk):
    s, client, say = talk
    client.SPEED = 1
    await say("when was the engine built?", 1.0)
    await client.until("speech")
    await say("the engine was built in nineteen oh seven", 0.4)  # its own words come back through the microphone
    assert not client.of("stop") and len(client.of("final")) == 1
    assert "echo" in core.problems


async def test_a_cough_is_ignored(core, talk):
    s, client, say = talk
    x = [0.0] * 100
    x[10:12] = [0.4] * 2
    import numpy as np

    await s.audio((np.repeat(np.array(x), 160) * 32767).astype("<i2").tobytes())
    await say("", 0.8)
    assert not client.of("final") and not client.of("speech")


async def test_not_sure_is_said_and_listed(core, talk):
    s, client, say = talk
    core.fake_llm.answer = "[?] I am not sure about that. Our staff can help."
    await s.ask("Who painted the ceiling?")
    await client.until("done")
    assert "[?]" not in client.spoken() and "not sure" in client.spoken()
    await client.state("listening")
    assert core.db.one("SELECT outcome FROM turns")["outcome"] == "unsure" and not client.of("sources")


async def test_strict_mode_does_not_ask_the_model_without_notes(core, talk):
    s, client, say = talk
    s.avatar["answers"]["mode"] = "strict"
    await s.ask("What is the capital of France?")
    await client.until("done")
    assert not core.fake_llm.calls and "staff" in client.spoken()
    await client.state("listening")
    assert core.db.one("SELECT outcome FROM turns")["outcome"] == "unanswered"


async def test_a_prepared_answer_comes_word_for_word(core, talk):
    s, client, say = talk
    cid = core.knowledge.collections()[0]["id"]
    core.knowledge.save_faq(cid, "en", "Where are the toilets?", "Behind the big staircase, on the left.", [])
    await s.ask("where are the toilets")
    await client.until("done")
    assert client.spoken() == "Behind the big staircase, on the left." and not core.fake_llm.calls


async def test_rude_words_are_turned_away(core, talk):
    s, client, say = talk
    await s.ask("you are a stupid bitch")
    await client.until("done")
    assert not core.fake_llm.calls and "friendly" in client.spoken()


async def test_a_broken_model_gives_a_polite_line(core, talk):
    s, client, say = talk
    core.fake_llm.error = ModelError("The local model server (Ollama) is not running.")
    await s.ask("How heavy is the engine?")
    await client.until("done")
    assert "trouble" in client.spoken()
    assert "not running" in core.problems["answering"]["message"]


async def test_follow_up_questions_keep_their_subject(core, talk):
    s, client, say = talk
    await s.ask("Tell me about the Vayu glider")
    await client.until("done")
    await client.state("listening")
    core.fake_llm.answer = "Its wings span 11 metres."
    await s.ask("How wide is it?")
    await client.until("done", 2)
    asked = core.fake_llm.calls[-1]
    assert "11 metres" in asked[-1]["content"]  # the right notes were found although "glider" was not said
    assert [m["role"] for m in asked] == ["system", "user", "assistant", "user"]


async def test_languages_switch_with_a_greeting(core, talk):
    s, client, say = talk
    await s.set_language("kn")
    await client.until("done")
    assert client.of("lang")[0]["lang"] == "kn" and "ನಮಸ್ಕಾರ" in client.spoken()
    await s.set_language("xx")
    assert s.lang == "kn"


async def test_hold_to_talk_answers_on_release(core, talk):
    s, client, say = talk
    await s.listen(False)
    s.stage["listen"] = "hold"
    await s.listen(True)
    await say("how heavy is the", 0.8)  # a long pause does not matter while the button is held
    assert not client.of("final")
    await say("engine")
    await s.listen(False)
    await client.until("done")
    assert client.of("final")[0]["text"] == "how heavy is the engine"


async def test_the_next_visitor_starts_afresh(core, talk):
    s, client, say = talk
    await s.ask("Tell me about the Vayu glider")
    await client.until("done")
    await client.state("listening")
    s.stage["reset_after"] = 10
    s._last_activity -= 60
    await client.until("reset", timeout=4)
    assert not s._history and not s.awake
    assert core.db.one("SELECT ended FROM conversations")["ended"]


async def test_text_can_be_left_out_of_the_records(core, talk):
    s, client, say = talk
    core.save_settings({"privacy": {"keep_text": False}})
    await s.ask("Tell me about the Vayu glider")
    await client.until("done")
    await client.state("listening")
    t = core.db.one("SELECT * FROM turns")
    assert (t["heard"], t["question"], t["answer"]) == ("", "", "") and t["outcome"] == "answered"


async def test_after_a_tap_each_visitor_taps_again(core, talk):
    s, client, say = talk
    s.stage["listen"] = "tap"
    s.stage["reset_after"] = 45
    await say("when was the steam engine built", 1.2)
    await client.until("done")
    await client.state("listening")
    await s.reset()  # the visitor has left
    n = len(client.of("final"))
    await say("people talking as they walk past", 1.2)
    assert not s.listening and len(client.of("final")) == n
    await s.listen(True)
    await s.greet()
    await say("who built the engine", 1.2)
    await client.until("final", n + 1)


async def test_a_long_first_sentence_starts_before_it_is_finished(core, talk):
    import numpy as np

    from openavatar.tts.engines import Speech

    s, client, say = talk
    said = "The Harrowgate steam engine was built in 1907 for the waterworks of the old city."
    core.fake_llm.answer = said + " It weighs 38 tonnes."

    def parts(text, lang, ref, speed):
        cut = text.index(" ", 20) + 1
        for a, b in ((0, cut), (cut, len(text))):
            yield Speech(np.full(24000 * (b - a) // 60, 0.1, np.float32), 24000, [(0, 0.0)], (a, b), len(text) / 60)

    core.fake_tts.parts = parts
    await say("when was the steam engine built", 1.2)
    await client.until("done")
    pieces = [m for m in client.of("speech") if not m.get("filler")]
    assert [bool(m.get("joined")) for m in pieces] == [False, True, False]
    assert pieces[0]["text"] == said and pieces[1]["text"] == ""
    assert all(0 <= c["t"] < m["ms"] for m in pieces for c in m["cues"])
    await client.state("listening")
    assert core.db.one("SELECT answer FROM turns")["answer"] == core.fake_llm.answer
