"""The front desk's facts, and avatars that show a real person."""

import copy
import time
from types import SimpleNamespace as Hit

import pytest

from openavatar.core import AVATAR, check_avatar, merged
from openavatar.dialogue import desk, manners
from openavatar.llm import prompts

DESK = desk.check({
    "on": True, "hours": {"mon": [], **{d: ["10:00", "17:30"] for d in ("tue", "wed", "thu", "fri", "sat", "sun")}}, "last_entry": "16.45", "closed": "Holi and Diwali",
    "tickets": [["Adult", "₹60"], ["Child", "₹30"], ["", "x"]], "shows": [{"name": "Dome film", "times": "11:00, 15:00 and 13:00", "where": "Dome", "price": "₹80"}, {"name": "Science show", "times": "12:00", "days": ["sun"]}],
    "places": [["Toilets", "ground floor, next to the lift"]], "contact": "", "notice": "",
})


def at(day: int, clock: str) -> float:
    """21 December 2026 is a Monday."""
    return time.mktime(time.strptime(f"2026-12-{20 + day} {clock}", "%Y-%m-%d %H:%M"))


def test_everything_that_was_filled_in_is_told_and_the_rest_is_admitted():
    t = desk.facts(DESK)
    assert "Monday closed; Tuesday to Sunday 10 am to 5:30 pm" in t
    assert "Last entry: 4:45 pm" in t
    assert "Adult ₹60; Child ₹30" in t
    assert "“Dome film”: 11 am, 1 pm, 3 pm, in Dome, ₹80" in t
    assert "“Science show”: 12 pm on Sunday" in t
    assert "Not known" not in t
    empty = desk.facts(desk.check({"on": True}))
    for x in ("opening hours", "ticket prices", "show times", "directions"):
        assert x in empty
    assert "ticket counter" in empty


@pytest.mark.parametrize(("when", "expected"), [
    (at(1, "12:00"), ["closed today; the next open day is Tuesday, from 10 am"]),
    (at(2, "09:15"), ["opens today at 10 am", "Dome film”: 11 am, in 105 minutes"]),
    (at(2, "11:30"), ["open now, until 5:30 pm", "Dome film”: 1 pm, in 90 minutes"]),
    (at(2, "17:00"), ["Last entry today was at 4:45 pm", "no more shows today"]),
    (at(7, "18:00"), ["closed for today; the next open day is Tuesday"]),
])
def test_open_now_and_next_show_are_worked_out(when, expected):
    said = desk.now(DESK, when)
    for x in expected:
        assert x in said
    assert ("Science show" in said) == (when >= at(7, "00:00"))


def test_odd_input_is_cleaned():
    d = desk.check({"hours": {"mon": ["18:00", "10:00"], "tue": ["25:00", "26:00"], "wed": "x", "fun": []}, "tickets": "x" * 0, "shows": [{"name": ""}, "x", {"name": "A", "times": "9:5 99:00 7:30"}], "last_entry": "soon"})
    assert d["hours"] == {}
    assert d["shows"][0]["times"] == "07:30"
    assert d["last_entry"] == ""


def avatar(**change) -> dict:
    return check_avatar(merged(AVATAR, change))


def test_the_front_desk_is_always_in_the_instructions_and_the_clock_stands_with_the_question():
    a = avatar(desk=DESK)
    assert "Adult ₹60" in prompts.system_prompt(a, "en")
    m = prompts.with_notes(a, "Are you open?", [], "en")
    assert "place" in m
    assert "Adult" not in m
    assert "Adult" not in prompts.system_prompt(avatar(), "en")


def test_a_portrayal_speaks_as_the_person_but_only_from_the_record():
    a = avatar(name="Sir M. Visvesvaraya", portrays={"name": "Sir M. Visvesvaraya", "until": "1962", "own": ["d1"]}, persona={"place": "the Visvesvaraya museum", "role": "an engineer"}, look={"gender": "M"})
    t = prompts.system_prompt(a, "en")
    assert "AI portrayal" in t
    assert "in the first person" in t
    assert "You lived until 1962" in t
    assert "Never make up a quotation" in t
    hits = [Hit(title="Memoirs", page=3, heading="", document="d1", text="I joined the Public Works Department."), Hit(title="Notes", page=1, heading="", document="d2", text="He became Dewan in 1912.")]
    m = prompts.with_notes(a, "What did you do?", hits, "en")
    assert "Memoirs, page 3, written by you" in m
    assert "Notes, page 1, written" not in m
    assert "portrayal" in manners.line(a, "en", "greeting")
    about = avatar(name="Guide", portrays={"name": "Sir M. Visvesvaraya", "speaks": "about"})
    assert 'never as "I"' in prompts.system_prompt(about, "en")
    assert "portrayal" not in manners.line(about, "en", "greeting")


async def test_the_label_of_a_portrayal_cannot_be_switched_off(core):
    from openavatar.api.live import public_config

    st = core.stages()[0]
    core.save_stage(st["id"], {"ai_label": False})
    assert public_config(core, core.stage(st["id"]))["stage"]["ai_label"] is False
    core.save_avatar(st["avatar"], {"name": "Sir M. Visvesvaraya", "portrays": {"name": "Sir M. Visvesvaraya"}, "quick": {"en": ["Who are you?", ""], "xx": ["no"]}})
    c = public_config(core, core.stage(st["id"]))
    assert c["stage"]["ai_label"] is True
    label = {x["code"]: x["phrases"]["label"] for x in c["languages"]}
    assert label["en"] == "AI portrayal of Sir M. Visvesvaraya"
    assert "विश्वेश्वरय्या" in label["hi"]
    assert c["languages"][0]["quick"] == ["Who are you?"]


def test_changing_one_part_replaces_it_completely():
    a = avatar(desk=DESK)
    b = check_avatar(merged(copy.deepcopy(a), {"desk": {**DESK, "hours": {"mon": ["09:00", "12:00"]}}}))
    assert list(b["desk"]["hours"]) == ["mon"]
