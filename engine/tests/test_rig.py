"""From movements to motors: points, ends, speed, and the meeting of lips and sound."""

import math
import random
import re
from pathlib import Path

import pytest

from openavatar.animator import figures, signals, templates
from openavatar.animator.rig import Limiter, Rig, Stream, along, back
from openavatar.animator.signals import INDEX, REST


def test_the_pages_know_the_same_movements():
    ts = (Path(__file__).parent.parent.parent / "ui" / "src" / "avatars" / "signals.ts").read_text("utf-8")
    names = re.search(r'SIGNALS = \("([^)]*)"\)', ts)
    assert names and names[1].replace('"', "").replace("+", "").split() == [s.id for s in signals.SIGNALS]


def test_points():
    p = [[-45, 2000], [0, 1500], [45, 900]]
    assert along(p, 0) == 1500 and along(p, -45) == 2000 and along(p, 22.5) == 1200 and along(p, 60) == pytest.approx(700)
    for x in (-45, -10, 0, 3, 44):
        assert back(p, along(p, x)) == pytest.approx(x)


def test_limiter_never_too_fast_and_never_beyond():
    rng = random.Random(4)
    for gather in (0, 0.1, 0.4):
        x, goal, fastest = Limiter(0.0), 0.0, 0.0
        for i in range(4000):
            if i % 60 == 0:
                goal = rng.uniform(-100, 100)
            old = x.pos
            x.step(goal, 0.02, 200, gather)
            fastest = max(fastest, abs(x.pos - old) / 0.02)
            assert -100 <= x.pos <= 100
        assert fastest <= 200.01
        for _ in range(200):
            x.step(goal, 0.02, 200, gather)
        assert x.pos == pytest.approx(goal, abs=0.01)
    # it slows down in time instead of running past its goal
    x, far = Limiter(0.0), 0.0
    for _ in range(300):
        far = max(far, x.step(50, 0.02, 200, 0.3))
    assert far <= 50.001


def test_stream_follows_the_clock_of_the_sender():
    s, rng = Stream(), random.Random(1)
    for i in range(200):  # the sender's clock is 1000 s ahead, messages take 2 to 30 ms
        t = i * 0.02
        s.put(1000 + t, [math.sin(t)], t + 0.002 + rng.random() * 0.028)
    for when in (2.0, 2.5, 3.333):
        assert s.at(when)[0] == pytest.approx(math.sin(when - 0.002), abs=0.01)
    assert s.fresh(4.0) and not s.fresh(5.0)
    s.put(5, [0.5], 100)  # another sender
    assert s.at(100) == [0.5]


@pytest.mark.parametrize("name", list(templates.READY))
def test_no_motor_ever_passes_its_ends_or_its_speed(name):
    f = templates.make(name)
    assert figures.problems(f) == [] and figures.check(f) == f
    rig, rng = Rig(f), random.Random(name)
    rig.begin({})
    wild = [list(REST) for _ in range(2)]
    ends = {m["id"]: m["ends"] for m in f["motors"]}
    last = rig.rest()
    for i in range(1500):
        if i % 10 == 0:
            wild = [wild[1], [rng.uniform(s.lo * 1.5 - 1, s.hi * 1.5 + 1) for s in signals.SIGNALS]]
        at = rig.step(i * 0.02, 0.02, lambda _t: wild[1])
        for k, v in at.items():
            assert ends[k][0] <= v <= ends[k][1]
            m = rig.by[k]
            assert abs(v - last[k]) <= m.speed * 0.02 + 0.2 * m.per + 1e-6
        last = at


def test_lips_meet_the_sound():
    """The jaw is told to open exactly so much earlier as its motor is slow."""
    f = templates.make("sir-table")
    rig = Rig(f)
    jaw = rig.by["jaw"]
    assert rig.lead >= jaw.lag + 40 and rig.lead < 250
    # the display knows the lips `lead` ms ahead: a frame of time t holds the mouth that is heard at t + lead
    opens = 2.0  # heard at this moment
    grow = lambda t: min(1.0, max(0.0, (t - opens) / 0.14 + 0.5))  # as in speech: open within a seventh of a second, half open at the sound  # noqa: E731
    at = lambda t: [grow(t + rig.lead / 1000) if i == INDEX["jaw"] else REST[i] for i in range(len(REST))]  # noqa: E731
    rig.begin({})
    half = (along(jaw.points, 0) + along(jaw.points, 1)) / 2
    told = next(i * 0.02 for i in range(200) if rig.step(i * 0.02, 0.02, at)["jaw"] > half)
    seen = told + f["motors"][0]["lag"] / 1000
    assert abs(seen - opens) < 0.06, "the mouth is half open when the sound comes"


def test_the_way_back_for_the_picture():
    for name in ("sir-full", "jonaki-table", "head"):
        rig = Rig(templates.make(name))
        assert rig.shown(rig.rest()) == pytest.approx(REST, abs=0.02)
        v = list(REST)
        for k, x in {"turn": 20, "jaw": 0.5, "eyeX": -10, "lidL": 1, "lidR": 1, "elbowL": 90}.items():
            v[INDEX[k]] = x
        got = rig.shown({m.id: m.place(v, 1.0) for m in rig.motors})
        assert got[INDEX["turn"]] == pytest.approx(20) and got[INDEX["jaw"]] == pytest.approx(0.5) and got[INDEX["lidR"]] == pytest.approx(1)
        if name != "head":
            assert got[INDEX["elbowL"]] == pytest.approx(90)
    rig = Rig(templates.make("sir-full"))
    for k in ("wide", "round"):
        v = list(REST)
        v[INDEX[k]] = 0.8
        got = rig.shown({m.id: m.place(v, 1.0) for m in rig.motors})
        assert got[INDEX[k]] == pytest.approx(0.8) and got[INDEX["round" if k == "wide" else "wide"]] == 0


def test_figure_files(tmp_path):
    store = figures.Figures(tmp_path)
    f = store.save(templates.make("jonaki-full"))
    assert store.get(f["id"])["motors"] == f["motors"] and store.all()[0]["motors"] == 26
    again = store.take((tmp_path / f"{f['id']}.oaf").read_bytes())
    assert again["id"] != f["id"] and len(store.all()) == 2
    for bad in (b"", b"[]", b"{}", b"\xff\xfe", b'{"openavatar_figure": 99}'):
        with pytest.raises(figures.BadFigure):
            store.take(bad)
    # rubbish becomes something harmless
    g = figures.check({"name": 5, "boards": [{"id": "x", "kind": "nonsense", "baud": "fast"}, 3], "motors": [{"id": "m", "board": "x", "points": [[0, 99999], [float("nan"), 3], [1, -5]], "ends": [9e9, -9e9], "follows": [["jaw", 1], ["jaw", 2], ["nothing", 1], 7]}, "no"], "strength": "x"})
    m = g["motors"][0]
    assert m["ends"] == [400, 2600] and m["follows"] == [["jaw", 1]] and all(400 <= p[1] <= 2600 for p in m["points"]) and g["strength"] == 1
    two = templates.make("jaw")
    two["motors"].append({**two["motors"][0], "id": "again", "name": "Second"})
    assert "same socket" in figures.problems(two)[0]
