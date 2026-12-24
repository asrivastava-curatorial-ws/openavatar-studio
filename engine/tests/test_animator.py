"""The Animator as a whole: it finds the avatar, the motors do what the avatar does, shows are recorded and played, and every way of stopping works."""

import asyncio
import contextlib
import io
import json
import time
import wave
import zipfile

import httpx
import numpy as np
import pytest
import uvicorn
import websockets

from openavatar.animator import figures, follow, templates
from openavatar.animator.core import AnimatorCore, AnimatorPaths
from openavatar.animator.follow import FollowError, read_link
from openavatar.animator.shows import BadShow, Shows, read_wav, write_wav
from openavatar.animator.signals import INDEX, REST, SIGNALS
from openavatar.api.app import create_app
from openavatar.api.security import Gate
from openavatar.runtime.processes import free_port
from openavatar.server import Control


async def until(f, seconds=8.0, what=""):
    end = time.monotonic() + seconds
    while not (x := f()):
        assert time.monotonic() < end, f"never happened: {what or f}"
        await asyncio.sleep(0.01)
    return x


def simulated(name="sir-table"):
    f = templates.make(name)
    for b in f["boards"]:
        b["kind"] = "simulated"
    return f


@pytest.fixture
async def animator(tmp_path, monkeypatch, tmp_path_factory):
    """The Animator with its pages; no Studio is running."""
    monkeypatch.setenv("OPENAVATAR_PEERS", str(tmp_path / "nobody"))
    a = AnimatorCore(AnimatorPaths(tmp_path / "animator"))
    gate, port = Gate(a.paths), free_port()
    control = Control(a, "127.0.0.1", port)
    control.app = create_app(a, gate, control)
    await a.start()
    s = uvicorn.Server(uvicorn.Config(control.app, port=port, log_config=None, ws="websockets-sansio"))
    t = asyncio.create_task(s._serve())
    await until(lambda: s.started)
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", timeout=20, headers={"Authorization": f"Bearer {gate.token}"}) as c:
        a.web, a.gate, a.port, a.control = c, gate, port, control
        yield a
    s.should_exit = True
    await a.stop()
    await t


@contextlib.asynccontextmanager
async def page(a, desktop=False):
    """An open page of the Animator."""
    r = await a.web.post("/api/login", json={"key": a.gate.token})
    cookie = r.headers["set-cookie"].split(";")[0]
    async with websockets.connect(f"ws://127.0.0.1:{a.port}/ws/animator", additional_headers={"Cookie": cookie}, proxy=None) as ws:
        class P:
            log = []

            @staticmethod
            async def send(d):
                await ws.send(json.dumps(d))

            async def until(self, kind, seconds=5.0):
                await until(lambda: any(m["type"] == kind for m in self.log), seconds, kind)
                return [m for m in self.log if m["type"] == kind][-1]

        p = P()
        p.log = []

        async def hear():
            async for m in ws:
                p.log.append(json.loads(m))

        t = asyncio.create_task(hear())
        if desktop is not None:
            await p.send({"type": "player", "desktop": desktop})
        yield p
        t.cancel()


@pytest.fixture
async def studio(web, core, animator, monkeypatch):
    """A running Studio that the Animator can find."""
    core.figures.announce(web.port)
    monkeypatch.setenv("OPENAVATAR_PEERS", str(core.paths.config))
    yield core
    core.figures.withdraw()


class Display:
    """A display that sends movements as the page does."""

    def __init__(self, ws):
        self.ws, self.log, self.v, self.on, self.said, self.t0 = ws, [], list(REST), False, [], 1000.0 - time.monotonic()
        self.lead = 0
        self.tasks = [asyncio.create_task(self.hear()), asyncio.create_task(self.move())]

    def now(self):  # a clock of its own
        return time.monotonic() + self.t0

    async def hear(self):
        with contextlib.suppress(websockets.ConnectionClosed):
            async for m in self.ws:
                if isinstance(m, bytes):
                    n = int.from_bytes(m[:4], "little")
                    self.said.append((json.loads(m[4 : 4 + n]), m[4 + n :]))
                    continue
                d = json.loads(m)
                self.log.append(d)
                if d["type"] == "figure":
                    self.on, self.lead = d["on"], d["lead"]

    async def move(self):
        with contextlib.suppress(websockets.ConnectionClosed):
            while True:
                if self.on:
                    await self.ws.send(json.dumps({"type": "motion", "t": round(self.now(), 4), "v": self.v}, separators=(",", ":")))
                await asyncio.sleep(0.02)


@contextlib.asynccontextmanager
async def display(web, core, which=0):
    st = core.stages()[which]
    async with websockets.connect(f"ws://127.0.0.1:{web.port}/ws/stage/{st['id']}", proxy=None) as ws:
        await ws.send(json.dumps({"type": "hello", "token": st["token"]}))
        d = Display(ws)
        await until(lambda: any(m["type"] == "ready" for m in d.log))
        yield d
        for t in d.tasks:
            t.cancel()


# ---------------------------------------------------------------- the avatar and the figure
async def test_the_figure_does_what_the_avatar_does(web, studio, animator):
    a = animator
    f = a.use(a.library.save(simulated())["id"])
    assert a.drive.rig.lead > 0
    async with display(web, studio) as d:
        d.v[INDEX["awake"]] = 1
        await until(lambda: d.on)
        await until(lambda: d.lead == a.drive.rig.lead)
        await until(lambda: a.drive.live.fresh(time.monotonic()))
        assert (await a.web.post("/api/motors/start")).status_code == 200
        await until(lambda: a.drive.state == "on")
        d.v[INDEX["jaw"]], d.v[INDEX["turn"]] = 1.0, 20.0
        jaw, turn = (next(m for m in f["motors"] if m["id"] == k) for k in ("jaw", "turn"))
        await until(lambda: abs(a.drive.positions.get("jaw", 0) - jaw["points"][-1][1]) < 3)
        await until(lambda: abs(a.drive.positions.get("turn", 0) - a.drive.goal("turn", 20 * 0.95)) < 8)
        assert turn["points"][1][1] != a.drive.positions.get("turn", 0)
        shown = dict(zip([s.id for s in SIGNALS], a.drive.view()["shown"], strict=True))
        assert shown["jaw"] > 0.9 and 14 < shown["turn"] < 24
    await until(lambda: not a.follow.open)  # the display was closed: back to rest
    await until(lambda: abs(a.drive.positions.get("jaw", 0) - a.drive.rig.by["jaw"].rest) < 3)
    assert a.drive.state == "on"
    async with display(web, studio) as d:  # and it goes on as soon as it is back
        d.v[INDEX["jaw"]] = 1.0
        await until(lambda: a.follow.open)
        await until(lambda: abs(a.drive.positions.get("jaw", 0) - jaw["points"][-1][1]) < 3)


async def test_questions_and_answers_are_shown_and_can_be_greeted(web, studio, animator):
    a = animator
    async with display(web, studio) as d:
        await until(lambda: a.follow.open)
        await d.ws.send(json.dumps({"type": "text", "text": "When was the engine built?"}))
        await until(lambda: "1907" in a.follow.talk["answer"])
        assert a.follow.talk["question"].startswith("When was")
        n = len([m for m in d.log if m["type"] == "wake"])
        assert await a.follow.greet()
        await until(lambda: len([m for m in d.log if m["type"] == "wake"]) > n)
    await until(lambda: not a.follow.open)
    assert not await a.follow.greet()


async def test_the_studio_may_come_later_and_go_away(web, core, animator, monkeypatch):
    a = animator
    await asyncio.sleep(0.3)
    assert a.follow.state == "searching"
    core.figures.announce(web.port)
    monkeypatch.setenv("OPENAVATAR_PEERS", str(core.paths.config))
    await until(lambda: a.follow.state == "connected")
    (await a.web.post("/api/follow", json={"mode": "none"})).raise_for_status()
    await until(lambda: a.follow.state == "off")
    assert not any(core.figures.followers.values())
    (await a.web.post("/api/follow", json={"mode": "auto"})).raise_for_status()
    await until(lambda: a.follow.state == "connected")
    core.figures.withdraw()


async def test_a_display_of_another_pc_is_followed_by_its_link(web, studio, animator):
    a, st = animator, studio.stages()[0]
    (await a.web.post("/api/follow", json={"mode": "none"})).raise_for_status()
    web.gate.set_pin("246810")
    studio.save_settings({"network": {"lan": True}})
    web.control.ports["https"] = free_port()
    await web.control.network(True)
    await asyncio.sleep(0.5)
    try:
        link = f"https://127.0.0.1:{web.control.ports['https']}/stage/{st['id']}#t={st['token']}"
        r = await a.web.post("/api/follow", json={"link": link[:-1] + ("a" if link[-1] != "a" else "b")})
        assert r.status_code == 400 and "no longer valid" in r.json()["detail"]
        r = await a.web.post("/api/follow", json={"link": link})
        assert r.status_code == 200, r.text
        await until(lambda: a.follow.state == "connected")
        text = json.dumps((await a.web.get("/api/animator")).json())
        assert st["token"] not in text and "CERTIFICATE" not in text
        a.site.change(follow={**a.site["follow"], "certificate": a.site["follow"]["certificate"].replace("A", "B", 3)})
        a.follow.restart()  # somebody else answers in its place: he is not listened to
        await until(lambda: a.follow.state == "searching" and a.follow.error)
    finally:
        await web.control.network(False)
    for bad in ("", "https://example.org/", "javascript:alert(1)", "http://x/stage/../../etc#t=12345678", "file:///stage/a#t=1234567890"):
        with pytest.raises(FollowError):
            read_link(bad)


async def test_what_a_microphone_hears_of_a_show_is_not_a_question(web, studio, animator):
    a = animator
    async with display(web, studio) as d:
        await until(lambda: a.follow.open)
        await a.follow_pause(True)
        sid = studio.stages()[0]["id"]
        await until(lambda: any(f.pause for f in studio.figures.followers[sid]))
        s = next(iter(studio.sessions.values()))
        got = []
        s.audio = lambda raw: got.append(raw) or asyncio.sleep(0)
        await d.ws.send(b"\x11\x22" * 256)
        await until(lambda: got)
        assert got[0] == bytes(512)
        await a.follow_pause(False)
        await until(lambda: not any(f.pause for f in studio.figures.followers[sid]))
        await d.ws.send(b"\x11\x22" * 256)
        await until(lambda: len(got) > 1)
        assert got[1] == b"\x11\x22" * 256


# ---------------------------------------------------------------- shows
def tone(seconds, rate=24000):
    return write_wav((8000 * np.sin(np.arange(int(seconds * rate)) / 9)).astype("<i2"), rate)


def movements(seconds, **k):
    v = np.tile(np.array(REST) * 100, (int(seconds * 50), 1))
    for name, x in k.items():
        v[:, INDEX[name]] = np.asarray(x) * 100
    return np.round(v).astype("<i2").tobytes()


async def test_a_conversation_is_recorded_and_played_again(web, studio, animator):
    a = animator
    a.use(a.library.save(simulated())["id"])
    async with display(web, studio) as d:
        await until(lambda: d.on and a.follow.open)
        r = await a.web.post("/api/show/record", json={})
        assert r.status_code == 200, r.text
        await until(lambda: a.recorder and a.recorder.seconds > 0.4)
        await d.ws.send(json.dumps({"type": "text", "text": "When was the engine built?"}))
        head, pcm = await until(lambda: d.said and d.said[0])
        start = d.now() + 0.3  # it is heard a little later; the jaw opens `lead` before
        await d.ws.send(json.dumps({"type": "played", "id": head["id"], "state": "start", "at": start}))
        await asyncio.sleep(max(0, start - d.now() - d.lead / 1000))
        d.v[INDEX["jaw"]] = 1.0
        await asyncio.sleep(0.5)
        d.v[INDEX["jaw"]] = 0.0
        await asyncio.sleep(1.2)
        r = await a.web.post("/api/show/record", json={"stop": True, "name": "First words"})
        assert r.status_code == 200, r.text
    show = r.json()
    assert show["name"] == "First words" and show["sound"] and show["made"] == "live" and "1907" in show["text"]
    m = np.frombuffer((await a.web.get(f"/api/shows/{show['id']}/motion")).content, "<i2").reshape(-1, len(SIGNALS))
    x, rate = read_wav((await a.web.get(f"/api/shows/{show['id']}/sound")).content)
    assert abs(len(m) / 50 - show["seconds"]) < 0.05 and abs(len(x) / rate - show["seconds"]) < 0.1
    opens = np.argmax(m[:, INDEX["jaw"]] > 50) / 50
    heard = np.argmax(np.abs(x) > 300) / rate
    assert abs(opens - heard) < 0.09, (opens, heard)  # lips and sound have met again
    # played: the motors do the same, without any display
    (await a.web.post("/api/motors/start")).raise_for_status()
    await until(lambda: a.drive.state == "on")
    (await a.web.post(f"/api/shows/{show['id']}/play", json={})).raise_for_status()
    top = a.library.get(a.site["figure"])["motors"][0]["points"][-1][1]
    await until(lambda: a.drive.view()["source"] == "show")
    await until(lambda: abs(a.drive.positions.get("jaw", 0) - top) < 60)
    await until(lambda: a.playing is None, 12)
    assert a.drive.view()["source"] in ("", "live")


async def test_the_page_makes_the_sound_and_its_clock_leads(animator):
    a = animator
    a.use(a.library.save(simulated("jaw"))["id"])
    s = a.shows.save({"name": "Beep"})
    a.shows.put_sound(s["id"], tone(2))
    jaw = np.zeros(100)
    jaw[50:] = 1  # opens after exactly one second
    a.shows.put_motion(s["id"], movements(2, jaw=jaw))
    async with page(a, desktop=True) as p:
        assert (await p.until("player"))["on"]
        async with page(a, desktop=False) as other:  # a browser on the same PC does not take over from the program itself
            await asyncio.sleep(0.1)
            assert not any(m["type"] == "player" and m["on"] for m in other.log)
        play = asyncio.create_task(a.play(s["id"]))
        ask = await p.until("play")
        assert ask["show"] == s["id"]
        await p.send({"type": "playing", "in": 0.5})
        heard = time.monotonic() + 0.5
        await play
        assert abs(a.playing.began - heard) < 0.05
        lead = a.drive.rig.lead / 1000
        assert a.playing.at(heard + 1 - lead - 0.05)[0] < 0.2 and a.playing.at(heard + 1 - lead + 0.05)[0] > 0.8  # orders go out earlier by the lead
        await p.send({"type": "ended", "show": s["id"]})
        await until(lambda: a.playing is None)
        await p.until("hush")
    await until(lambda: not a.players)
    await a.play(s["id"])  # nobody can make the sound: the motors move all the same
    assert a.playing
    await a.end_show()


async def test_show_files(animator, tmp_path):
    a = animator
    s = a.shows.save({"name": "Welcome / 1", "text": "Good morning", "lang": "en"})
    a.shows.put_sound(s["id"], tone(1))
    a.shows.put_motion(s["id"], movements(1, jaw=np.linspace(0, 1, 50)))
    raw = (await a.web.get(f"/api/shows/{s['id']}/file")).content
    r = await a.web.post("/api/shows/file", content=raw)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["id"] != s["id"] and b["name"] == "Welcome / 1" and b["sound"] and b["seconds"] == 1
    assert np.array_equal(a.shows.motion(b["id"]), a.shows.motion(s["id"]))
    # a file from a later version with one movement more, in another order
    z = zipfile.ZipFile(io.BytesIO(raw))
    d = json.loads(z.read("show.json"))
    names = ["tail", *reversed(d["names"])]
    m = np.frombuffer(z.read("motion.bin"), "<i2").reshape(-1, len(d["names"]))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as y:
        y.writestr("show.json", json.dumps({**d, "names": names}))
        y.writestr("motion.bin", np.concatenate([np.full((len(m), 1), 77, "<i2"), m[:, ::-1]], 1).astype("<i2").tobytes())
    c = a.shows.take(out.getvalue())
    assert np.array_equal(a.shows.motion(c["id"]), a.shows.motion(s["id"])) and not c["sound"]
    for bad in (b"", b"PK\x03\x04", raw[:200], b"{}" * 50):
        r = await a.web.post("/api/shows/file", content=bad)
        assert r.status_code == 400 and "show file" in r.json()["detail"]
    with pytest.raises(BadShow):
        a.shows.get("../../etc")
    for w in (b"RIFF", tone(0.1)[:30]):
        assert (await a.web.put(f"/api/shows/{s['id']}/sound", content=w)).status_code == 400
    stereo = io.BytesIO()
    with wave.open(stereo, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(bytes(400))
    assert (await a.web.put(f"/api/shows/{s['id']}/sound", content=stereo.getvalue())).status_code == 400
    # a show that is taken away is no longer planned
    (await a.web.put("/api/animator", json={"schedule": [{"show": s["id"], "when": "time", "at": "11:00"}, {"show": b["id"], "when": "every", "minutes": 20}]})).raise_for_status()
    assert len(a.site["schedule"]) == 2
    (await a.web.delete(f"/api/shows/{s['id']}")).raise_for_status()
    assert [p["show"] for p in a.site["schedule"]] == [b["id"]]


async def test_planned_shows(animator, monkeypatch):
    a = animator
    a.use(a.library.save(simulated("jaw"))["id"])
    s = a.shows.save({"name": "On the hour"})
    a.shows.put_motion(s["id"], movements(0.6))
    now = time.localtime()
    a.site.change(schedule=[{"show": s["id"], "when": "time", "at": time.strftime("%H:%M", now), "days": [now.tm_wday]}])
    await a._plans("time", "00:01" if time.strftime("%H:%M", now) != "00:01" else "00:02")
    assert a.playing is None
    a.follow.talk["state"] = "speaking"  # somebody is being served: the show has to wait
    await a._plans("time", time.strftime("%H:%M", now))
    assert a.playing is None
    a.follow.talk["state"] = "idle"
    await a._plans("time", time.strftime("%H:%M", now))
    assert a.playing and a.playing.show["id"] == s["id"]
    await a.end_show()
    a.site.change(schedule=[{"show": s["id"], "when": "visitor", "minutes": 5}])
    await a._plans("visitor")
    assert a.playing
    await a.end_show()
    await a._plans("visitor")  # not again for every single visitor
    assert a.playing is None


async def test_lips_for_a_recording(animator):
    raw = tone(3)
    r = await animator.web.post("/api/shows/lips", params={"text": "Welcome to the museum, dear friends.", "lang": "en"}, content=raw)
    assert r.status_code == 200
    lips = r.json()["lips"]
    assert len(lips) > 15 and lips == sorted(lips, key=lambda x: x[0]) and lips[-1][0] == 3000
    r = await animator.web.post("/api/shows/lips", content=raw)
    assert r.status_code == 200 and r.json()["lips"][-1][0] == 3000


# ---------------------------------------------------------------- pages
async def test_figures_through_the_pages(animator):
    a = animator
    words = (await a.web.get("/api/animator/words")).json()
    assert {t["id"] for t in words["templates"]} == set(templates.READY) and len(words["signals"]) == len(SIGNALS)
    for t in templates.READY:
        r = await a.web.post("/api/figures", json={"template": t})
        assert r.status_code == 200, r.text
        assert not figures.problems(r.json())
    d = (await a.web.get("/api/animator")).json()
    assert len(d["figures"]) == len(templates.READY) and d["figure"]["id"] == a.site["figure"]
    f = d["figure"]
    f["name"] = "Changed"
    f["motors"][0]["ends"] = [900, 5000]
    r = await a.web.put(f"/api/figures/{f['id']}", json=f)
    assert r.json()["name"] == "Changed" and r.json()["motors"][0]["ends"] == [900, 2600]
    raw = (await a.web.get(f"/api/figures/{f['id']}/file"))
    assert "Changed.oaf" in raw.headers["content-disposition"]
    g = (await a.web.post("/api/figures/file", content=raw.content)).json()
    assert g["id"] != f["id"] and g["name"] == "Changed" and a.site["figure"] == g["id"]
    r = await a.web.post("/api/figures/file", content=b'{"openavatar_figure": 99}')
    assert r.status_code == 400 and "newer version" in r.json()["detail"]
    r = await a.web.post("/api/figures", json={"copy": g["id"]})
    assert r.json()["name"] == "Changed (copy)"
    (await a.web.delete(f"/api/figures/{r.json()['id']}")).raise_for_status()
    assert a.figure is None and a.drive.state == "off"
    assert (await a.web.post("/api/motors/start")).status_code == 409
    assert (await a.web.post("/api/figures/..%2F..%2Fx/use")).status_code in (400, 404, 405)


async def test_every_way_of_stopping(animator):
    a = animator
    a.use(a.library.save(simulated())["id"])
    await until(lambda: any(x.connected for x in a.drive.links.values()))
    async with page(a) as p:
        (await a.web.post("/api/motors/start")).raise_for_status()
        await until(lambda: a.drive.state == "on")
        assert (await p.until("view"))["type"] == "view"
        await p.send({"type": "halt"})
        await until(lambda: a.drive.state == "halted")
        r = await a.web.post("/api/motors/start")
        assert r.status_code == 409 and "Release" in r.json()["detail"] and a.drive.state == "halted"
        (await a.web.post("/api/motors/release")).raise_for_status()
        (await a.web.post("/api/motors/start")).raise_for_status()
        await until(lambda: a.drive.state == "on")
        (await a.web.post("/api/motors/stop")).raise_for_status()
        await until(lambda: a.drive.state == "off")


async def test_moving_one_motor_by_hand(animator):
    a = animator
    a.use(a.library.save(simulated())["id"])
    await until(lambda: any(x.connected for x in a.drive.links.values()))
    async with page(a) as p:
        await p.send({"type": "hand", "goals": {"jaw": 1500}})
        await until(lambda: a.drive.state == "hand" and abs(a.drive.positions.get("jaw", 0) - 1500) < 2)
        await p.send({"type": "hand", "goals": {"jaw": 2300}})  # behind its end
        await asyncio.sleep(1.0)
        end = a.drive.rig.by["jaw"].ends[1]
        assert a.drive.positions.get("jaw", 0) <= end < 2300
        for _ in range(8):  # looking for new ends
            await p.send({"type": "hand", "goals": {"jaw": 2300}, "free": {"jaw": [400, 2600]}})
            await asyncio.sleep(0.25)
        await until(lambda: a.drive.positions.get("jaw", 0) > 2290)
        await p.send({"type": "hand", "goals": None})
        await until(lambda: a.drive.state == "off")
        await p.send({"type": "hand", "goals": {"nobody": 1500}})
        assert "movement" in (await p.until("no"))["why"]
    async with page(a) as p:
        await p.send({"type": "hand", "goals": {"jaw": 1500}})
        await until(lambda: a.drive.state == "hand")
    await until(lambda: a.drive.state == "off", 7)  # the page was closed: the motor is let go


async def test_trying_movements_without_an_avatar(animator):
    a = animator
    a.use(a.library.save(simulated())["id"])
    await until(lambda: any(x.connected for x in a.drive.links.values()))
    async with page(a) as p:
        (await a.web.post("/api/motors/start")).raise_for_status()
        await until(lambda: a.drive.state == "on")
        v = list(REST)
        v[INDEX["jaw"]] = 1
        top = next(m for m in a.figure["motors"] if m["id"] == "jaw")["points"][-1][1]
        for i in range(80):
            await p.send({"type": "motion", "t": i / 50, "v": v})
            await asyncio.sleep(0.02)
        assert a.drive.view()["source"] == "trial" and abs(a.drive.positions.get("jaw", 0) - top) < 3
        await p.send({"type": "motion", "t": 0, "v": ["x"] * len(REST)})  # nonsense does no harm
        await p.send({"type": "motion", "t": None, "v": None})
        await p.send({"type": "faces", "list": [{"x": "a"}]})
        await until(lambda: a.drive.view()["source"] == "")


async def test_eye_contact(animator):
    a = animator
    a.use(a.library.save(simulated())["id"])
    (await a.web.put("/api/animator", json={"camera": {"on": True, "wide": 70, "height": 0, "strength": 1}})).raise_for_status()
    async with page(a, desktop=True) as p:
        await p.until("player")
        for _ in range(60):  # somebody stands on the figure's own left, that is on the left of its camera's picture
            await p.send({"type": "faces", "list": [{"x": 0.2, "y": 0.5, "w": 0.09, "ratio": 1.78}]})
            await asyncio.sleep(0.03)
        w = a.drive.wanted
        assert w[INDEX["visitor"]] == 1 and w[INDEX["turn"]] > 8 and w[INDEX["turn"]] + w[INDEX["eyeX"]] == pytest.approx(22.8, abs=3)
        await until(lambda: a.drive.wanted[INDEX["visitor"]] == 0)
        await until(lambda: abs(a.drive.wanted[INDEX["turn"]]) < 1.5)


async def test_the_motors_begin_by_themselves(animator):
    a = animator
    a.library.save({**simulated("jaw"), "id": "one"})
    (await a.web.put("/api/animator", json={"begin": True})).raise_for_status()
    a.use("one")
    await until(lambda: a.drive.state == "on", 6)
    (await a.web.post("/api/motors/halt")).raise_for_status()
    await asyncio.sleep(2.5)
    assert a.drive.state == "halted"  # never after an emergency stop
    (await a.web.post("/api/motors/release")).raise_for_status()
    await asyncio.sleep(6.5)
    assert a.drive.state == "off"  # nor after it was released
    (await a.web.post("/api/motors/start")).raise_for_status()
    await until(lambda: a.drive.state == "on")
    assert a.unattended
    (await a.web.post("/api/motors/stop")).raise_for_status()
    await until(lambda: a.drive.state == "off")
    a.unattended = True
    async with page(a) as p:  # somebody sets up a motor: the others stay off when it is let go
        await p.send({"type": "hand", "goals": {a.figure["motors"][0]["id"]: 1500}})
        await until(lambda: a.drive.state == "hand")
        await p.send({"type": "hand", "goals": None})
        await until(lambda: a.drive.state == "off")
    await asyncio.sleep(6.5)
    assert a.drive.state == "off"


async def test_care(animator):
    a = animator
    a.use(a.library.save(simulated("jaw"))["id"])
    (await a.web.post("/api/motors/start")).raise_for_status()
    await until(lambda: a.drive.state == "on")
    await asyncio.sleep(0.5)
    a._count()
    m = a.figure["motors"][0]["id"]
    assert a.care.of(a.site["figure"])[m]["seconds"] > 0.3
    (await a.web.post(f"/api/care/{m}")).raise_for_status()
    assert m not in a.care.of(a.site["figure"])


async def test_nothing_is_open_to_strangers(animator):
    a = animator
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{a.port}") as c:
        n = 0
        for x in a.control.app.router.routes:
            for r in getattr(getattr(x, "original_router", None), "routes", []) or [x]:
                for method in getattr(r, "methods", None) or []:
                    if not r.path.startswith("/api/") or r.path in ("/api/health", "/api/me", "/api/login", "/api/logout", "/api/assets/{name}"):
                        continue
                    assert (await c.request(method, r.path.replace("{", "").replace("}", ""))).status_code == 401, (method, r.path)
                    n += 1
        assert n > 30
        assert (await c.get("/api/animator", headers={"Host": "evil.example"})).status_code in (400, 403, 421)
    for headers in ({}, {"Cookie": "oa_session=forged"}, {"Origin": "https://evil.example"}):
        with pytest.raises((websockets.InvalidStatus, websockets.ConnectionClosed)):
            async with websockets.connect(f"ws://127.0.0.1:{a.port}/ws/animator", additional_headers=headers, proxy=None) as ws:
                await asyncio.wait_for(ws.recv(), 2)
    r = await a.web.put("/api/animator", json={"network": True})
    assert r.status_code == 400 and "PIN" in r.json()["detail"]


async def test_the_ready_files_are_the_templates(tmp_path):
    s = Shows(tmp_path)
    assert s.all() == []
    for t in templates.READY:
        f = templates.make(t)
        assert figures.check(f) == {**f, "updated": f["updated"]}


async def test_lips_and_sound_can_be_tried_with_tones(animator):
    a = animator
    a.use(a.library.save(simulated("jaw"))["id"])
    (await a.web.post("/api/shows/test/play", json={})).raise_for_status()
    assert a.playing.show["id"] == "test" and a.shows.all() == []
    x, rate = read_wav((await a.web.get("/api/shows/test/sound")).content)
    m = a.shows.motion("test")
    for s in range(8):  # the jaw is open for as long as each tone is heard
        i = np.flatnonzero(np.abs(x[s * rate : (s + 1) * rate]) > 1000) / rate
        k = np.flatnonzero(m[s * 50 : (s + 1) * 50, INDEX["jaw"]] > 50) / 50
        assert abs(i[0] - k[0]) < 0.03 and abs(i[-1] - k[-1]) < 0.03
    (await a.web.post("/api/show/stop")).raise_for_status()
    assert a.playing is None


async def test_a_tablet_is_signed_out_when_the_pin_changes(animator):
    a = animator
    key = {"json": {"key": a.gate.token}}
    a.gate.set_pin("135790")
    async with httpx.AsyncClient(base_url=a.web.base_url) as tablet:
        theirs = (await tablet.post("/api/login", json={"pin": "135790"})).headers["set-cookie"].split(";")[0]
        url = f"ws://127.0.0.1:{a.port}/ws/animator"

        async def ends(cookie):
            async with websockets.connect(url, additional_headers={"Cookie": cookie}, proxy=None) as ws:
                try:
                    async with asyncio.timeout(1.5):
                        while True:
                            await ws.recv()
                except TimeoutError:
                    return "open"
                except websockets.exceptions.ConnectionClosed as e:
                    return e.rcvd.code

        a.web.cookies.clear()
        (await a.web.post("/api/login", **key)).raise_for_status()
        t = asyncio.create_task(ends(theirs))
        await until(lambda: len(a.pages) == 1)
        r = await a.web.put("/api/pin", json={"pin": "975310"})
        assert r.json() == {"has_pin": True}
        assert await t == 1012  # told to connect anew
        assert await ends(theirs) == 4403  # and then asked for the new PIN
        assert await ends(r.headers["set-cookie"].split(";")[0]) == "open"  # but not the page on the PC


async def test_an_older_studio_is_named(animator, monkeypatch):
    from fastapi import FastAPI

    said, port = {"app": "OpenAvatar Studio", "version": "1.1.0", "ok": True}, free_port()
    old = FastAPI()
    old.get("/api/health")(lambda: said)
    s = uvicorn.Server(uvicorn.Config(old, port=port, log_config=None))
    t = asyncio.create_task(s._serve())
    await until(lambda: s.started)
    monkeypatch.setattr(follow, "USUAL", (free_port(), port))
    try:
        assert "1.1.0 is running" in await follow.outdated()
        await until(lambda: "please update it" in animator.follow.error)  # shown on the page
        for version in ("1.2.0", "2.0.1", "?"):
            said["version"] = version
            assert await follow.outdated() == ""
    finally:
        s.should_exit = True
        await t
    assert await follow.outdated() == ""


async def test_a_figure_goes_with_its_own_avatar(animator, monkeypatch):
    a, new = animator, {n: animator.library.save(templates.make(n))["id"] for n in ("sir-table", "jonaki-full")}
    here = [{"id": n[0], "name": f"Display {n}", "token": "t" * 12, "avatar": n, "open": False, "app": "studio", "version": "1.2.0", "port": 1} for n in ("Asha", "Sir M. Visvesvaraya", "Jonaki")]

    async def displays():
        return [dict(d) for d in here]

    async def goes_to():
        return (await a.follow._target())["display"]

    monkeypatch.setattr(follow, "displays", displays)
    a.use(new["jonaki-full"])
    assert await goes_to() == "J"
    a.use(new["sir-table"])
    assert await goes_to() == "S"
    here[0]["open"] = True  # what is open now is what visitors see
    assert await goes_to() == "A"
    here[1]["open"] = True
    assert await goes_to() == "S"
    a.library.delete(new["sir-table"])
    a.drive.load(figures.check({"boards": [{"kind": "simulated"}]}))  # a figure of one's own suits nobody in particular
    here[1]["open"] = False
    assert await goes_to() == "A"


async def test_another_figure_looks_for_its_avatar_again(web, studio, animator):
    a = animator
    (await a.web.post("/api/follow", json={"mode": "auto"})).raise_for_status()
    await until(lambda: a.follow.state == "connected")
    before = a.follow._turn
    a.use(a.library.save(templates.make("jonaki-table"))["id"])
    assert a.follow._turn == before + 1
    await until(lambda: a.follow.state == "connected" and a.follow._ws is not None)
