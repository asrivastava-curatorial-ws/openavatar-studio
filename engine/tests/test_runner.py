"""The Runner: its own settings, its set-up page, and the Studio on the network."""

import asyncio
import json
import sys
import time

import httpx
import pytest
import uvicorn
import websockets

from openavatar import core as studio_core
from openavatar import project, runners
from openavatar.api.app import create_app
from openavatar.api.security import Gate, certificate
from openavatar.runner import browser
from openavatar.runner.core import RunnerCore
from openavatar.runner.library import RunnerPaths
from openavatar.runner.pairing import Door, identity, proof, stretch
from openavatar.runtime.processes import free_port
from openavatar.server import Control
from openavatar.tts.engines import Voice
from tests.conftest import FakeClient, FakeModel, FakeStt, FakeTts


@pytest.fixture
async def published(core, tmp_path):
    a = core.avatars()[0]
    core.save_avatar(a["id"], {"desk": {"on": True, "hours": {"mon": ["10:00", "17:00"]}, "notice": ""}})
    p = project.save(core, None, {"name": "Entrance", "displays": [core.stages()[0]["id"]]})
    head = await asyncio.to_thread(project.write, core, p, tmp_path / "entrance.oav")
    project.noted(core, head)
    return core, project.get(core, p["id"]), tmp_path / "entrance.oav"


class Kiosk:
    """A Runner on another PC, with quick stand-ins for its models."""

    def __init__(self, folder):
        self.folder, self.core, self.restarts, self.http = folder, None, [], free_port()

    async def start(self):
        c = self.core = RunnerCore(RunnerPaths(self.folder / "projects", self.folder / "models"))
        c.site.change(settings={**c.site["settings"], "ollama": {"url": "http://127.0.0.1:9"}})
        c.settings["ollama"]["url"] = "http://127.0.0.1:9"
        await c.start()
        c.fake_stt, c.fake_tts, c.fake_llm = FakeStt(), FakeTts(), FakeModel()
        c.stt.configure({"fake": (("en", "hi", "kn"), lambda: c.fake_stt)}, {})
        c.tts.configure({"fake": lambda: c.fake_tts}, [Voice("fake:f", "fake", "F", "F", ("en", "hi", "kn"), "f")])
        c.llm = c.fake_llm
        self.gate, self.control = Gate(c.paths), Control(c, "127.0.0.1", self.http)
        self.control.app = create_app(c, self.gate, self.control)
        self.control.restart = self.restarts.append
        self.words = []
        self.control.tell_shell = self.words.append
        self.server = uvicorn.Server(uvicorn.Config(self.control.app, port=self.http, log_config=None, ws="websockets-sansio"))
        self.task = asyncio.create_task(self.server._serve())
        while not self.server.started:
            await asyncio.sleep(0.01)
        self.web = httpx.AsyncClient(base_url=f"http://127.0.0.1:{self.http}", timeout=20)
        await self.web.post("/api/login", json={"key": self.gate.token})
        return self

    async def lan(self):
        self.core.save_settings({"network": {"lan": True}})
        await self.control.network(True)
        s = self.control._lan[0]
        while not s.started:
            await asyncio.sleep(0.01)
        return f"127.0.0.1:{self.control.ports['https']}"

    async def stop(self):
        await self.web.aclose()
        await self.control.network(False)
        self.server.should_exit = True
        await self.task
        await self.core.stop()

    async def again(self):
        await self.stop()
        self.http = free_port()
        return await self.start()

    async def job(self, r):
        assert r.status_code == 200, r.text
        jid = r.json()["id"]
        for _ in range(600):
            j = (await self.web.get(f"/api/jobs/{jid}")).json()
            if j["state"] != "working":
                return j
            await asyncio.sleep(0.02)
        raise AssertionError(j)


@pytest.fixture
async def kiosk(tmp_path, monkeypatch):
    monkeypatch.setattr(studio_core.Core, "warm", lambda self: asyncio.sleep(0))
    monkeypatch.setattr(RunnerCore, "warm", lambda self: asyncio.sleep(0))
    k = await Kiosk(tmp_path / "kiosk").start()
    yield k
    await k.stop()


async def playing(kiosk, file):
    j = await kiosk.job(await kiosk.web.post("/api/runner/projects", json={"path": str(file)}))
    assert j["state"] == "done" and kiosk.restarts, j
    return await kiosk.again()


# ---------------------------------------------------------------- a kiosk by itself
async def test_in_a_browser_the_set_up_opens_on_the_kiosk_itself_only_without_a_pin(kiosk, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    async with httpx.AsyncClient(base_url=str(kiosk.web.base_url)) as visitor:
        assert (await visitor.post("/api/login", json={"here": True})).status_code == 401  # the Runner's own window brings a key
        kiosk.gate.at_home = True
        assert (await visitor.post("/api/login", json={"here": True})).status_code == 200
        kiosk.control.desk.autostart = browser.start_with_pc
        assert (await visitor.put("/api/runner", json={"autostart": True})).status_code == 200
        entry = tmp_path / "config/autostart/openavatar-runner.desktop"
        assert sys.platform != "linux" or "--browser" in entry.read_text()
        await visitor.put("/api/runner", json={"autostart": False})
        assert not entry.exists()
        kiosk.gate.set_pin("246810")
        visitor.cookies.clear()
        assert (await visitor.post("/api/login", json={"here": True})).status_code == 401


async def test_leaving_the_set_up_ends_the_session(kiosk):
    kiosk.gate.set_pin("246810")
    await kiosk.web.post("/api/login", json={"pin": "246810"})
    assert (await kiosk.web.get("/api/me")).json()["admin"]
    await kiosk.web.post("/api/runner/do/start", json={})  # from a phone: stays
    assert (await kiosk.web.get("/api/me")).json()["admin"]
    await kiosk.web.post("/api/runner/do/start", json={"bye": True})
    assert not (await kiosk.web.get("/api/me")).json()["admin"] and kiosk.words[-2:] == ["start", "start"]


async def test_another_project_takes_over_the_monitors(published, kiosk, tmp_path):
    core, _, file = published
    await playing(kiosk, file)
    beamer = {"id": 7, "label": "Projector", "x": 1920, "y": 0, "width": 1920, "height": 1080}
    await kiosk.web.put("/api/runner", json={"screens": [{"display": core.stages()[0]["id"], "monitor": beamer, "area": None}]})
    new = [core.save_stage(None, {"name": n, "avatar": core.avatars()[0]["id"]}) for n in ("Left", "Right")]
    p = project.save(core, None, {"name": "Second hall", "displays": new})
    await asyncio.to_thread(project.write, core, p, tmp_path / "second.oav")
    await playing(kiosk, tmp_path / "second.oav")
    have = [s["id"] for s in kiosk.core.stages()]
    assert sorted(have) == sorted(new) and kiosk.core.site["screens"] == [{"display": have[0], "monitor": beamer, "area": None}]


async def test_an_open_display_takes_over_changes_without_a_break(published, kiosk):
    await playing(kiosk, published[2])
    stage = kiosk.core.stages()[0]
    async with websockets.connect(f"ws://127.0.0.1:{kiosk.http}/ws/stage/{stage['id']}") as ws:
        await ws.send(json.dumps({"type": "hello", "token": stage["token"]}))

        async def told(change):
            await kiosk.web.put(f"/api/stages/{stage['id']}", json=change)
            while True:
                m = json.loads(await asyncio.wait_for(ws.recv(), 5))
                if m["type"] in ("adjust", "reload"):
                    return m

        m = await told({"layout": "stereo", "stereo": "tab", "depth": 1.4, "corners": [0.1, 0, 0, 0, 0, 0, 0, 0]})
        assert m["type"] == "adjust" and (m["stage"]["layout"], m["stage"]["stereo"], m["stage"]["depth"], m["stage"]["corners"][0]) == ("stereo", "tab", 1.4, 0.1)
        assert "token" not in m["stage"] and next(iter(kiosk.core.sessions.values())).stage["layout"] == "stereo"
        assert (await told({"captions": "off", "interrupt": "off"}))["stage"]["captions"] == "off"
        assert (await told({"listen": "hold"}))["type"] == "reload" and (await told({"layout": "transparent"}))["type"] == "reload"


async def test_a_kiosk_starts_empty_and_plays_what_it_is_given(published, kiosk):
    core, p, file = published
    about = (await kiosk.web.get("/api/runner")).json()
    assert about["project"] is None and (await kiosk.web.get("/api/runner/shell")).json()["ready"] is False and not kiosk.core.avatars()
    await playing(kiosk, file)
    about = (await kiosk.web.get("/api/runner")).json()
    assert about["project"]["name"] == "Entrance" and about["project"]["version"] == 1
    s = (await kiosk.web.get("/api/stages")).json()[0]
    assert s["id"] == core.stages()[0]["id"] and s["token"] != core.stages()[0]["token"]
    assert about["screens"] == [{"display": s["id"], "monitor": None, "area": None}] and (await kiosk.web.get("/api/runner/shell")).json()["ready"], "one display goes to the main monitor by itself"
    await kiosk.web.put("/api/runner", json={"screens": [{"display": s["id"], "monitor": {"id": 7, "label": "HDMI", "width": 1920, "height": 1080}}, {"display": "../x"}]})
    assert kiosk.words == ["apply"]
    shell = (await kiosk.web.get("/api/runner/shell")).json()
    assert shell["ready"] and shell["windows"][0]["url"] == f"/stage/{s['id']}#t={s['token']}" and len(shell["windows"]) == 1
    # and a visitor can talk with it
    stage = kiosk.core.stages()[0]
    async with websockets.connect(f"ws://127.0.0.1:{kiosk.http}/ws/stage/{stage['id']}") as ws:
        await ws.send(json.dumps({"type": "hello", "token": stage["token"]}))
        ready = json.loads(await ws.recv())
        assert ready["type"] == "ready" and ready["app"] == "runner"
        await ws.send(json.dumps({"type": "text", "text": "How heavy is the engine?"}))
        kinds = set()
        while "done" not in kinds:
            m = await asyncio.wait_for(ws.recv(), 5)
            if isinstance(m, bytes):
                n = int.from_bytes(m[:4], "little")
                i = json.loads(m[4 : 4 + n])["id"]
                await ws.send(json.dumps({"type": "played", "id": i, "state": "start"}))
                await ws.send(json.dumps({"type": "played", "id": i, "state": "end"}))
            else:
                kinds.add(json.loads(m)["type"])
        assert "sources" in kinds, "the knowledge has come along"


async def test_changes_on_site_survive_a_new_version_of_the_project(published, kiosk, tmp_path):
    core, p, file = published
    await playing(kiosk, file)
    s = kiosk.core.stages()[0]
    r = (await kiosk.web.put(f"/api/stages/{s['id']}", json={"layout": "pyramid", "scale": 1.4, "listen": "hold", "corners": [0.1] * 8, "nonsense": 1})).json()
    assert r["changed"] == ["corners", "layout", "listen", "scale"] and (r["layout"], r["scale"]) == ("pyramid", 1.4)
    await kiosk.web.put(f"/api/stages/{s['id']}", json={"listen": "open"})
    assert "listen" not in kiosk.core.changed_here(s["id"]), "the same as in the project again"
    await kiosk.web.put("/api/settings", json={"answering": {"use": "cloud"}, "secrets": {"cloud_key": "sk-x"}})
    # the Studio changes other things and one of the same
    core.save_stage(s["id"], {"captions": "answer", "scale": 0.8})
    core.save_settings({"speaking": {"steps": 8}})
    head = await asyncio.to_thread(project.write, core, project.get(core, p["id"]), file)
    assert head["version"] == 2
    await playing(kiosk, file)
    now = kiosk.core.stage(s["id"])
    assert (now["captions"], now["scale"], now["layout"], now["token"]) == ("answer", 1.4, "pyramid", s["token"])
    assert kiosk.core.settings["answering"]["use"] == "cloud" and kiosk.core.settings["speaking"]["steps"] == 8 and kiosk.core.secret("cloud_key") == "sk-x"
    r = (await kiosk.web.post(f"/api/stages/{s['id']}/reset")).json()
    assert (r["layout"], r["scale"], r["changed"]) == ("screen", 0.8, [])
    # go back to version 1
    old = next(x for x in (await kiosk.web.get("/api/runner/projects")).json() if x["version"] == 1)
    assert (await kiosk.web.post("/api/runner/play", json={"key": old["key"]})).status_code == 200
    await kiosk.again()
    assert kiosk.core.stage(s["id"])["captions"] == "both"
    assert (await kiosk.web.delete(f"/api/runner/projects/{p['id']}")).status_code == 409, "it is being played"


async def test_facts_changed_at_the_desk_count_until_the_studio_has_new_ones(published, kiosk):
    core, p, file = published
    await playing(kiosk, file)
    aid = kiosk.core.avatars()[0]["id"]
    facts = {**kiosk.core.avatar(aid)["desk"], "notice": "The lift is out of order."}
    assert (await kiosk.web.put(f"/api/avatars/{aid}/desk", json={"facts": facts})).json()["desk_changed"] is True
    assert kiosk.core.avatar(aid)["desk"]["notice"]
    core.save_avatar(aid, {"persona": {"style": "Calm"}})  # something else changes: the notice stays
    await asyncio.to_thread(project.write, core, project.get(core, p["id"]), file)
    await playing(kiosk, file)
    assert kiosk.core.avatar(aid)["desk"]["notice"] and kiosk.core.avatar(aid)["persona"]["style"] == "Calm"
    core.save_avatar(aid, {"desk": {**core.avatar(aid)["desk"], "hours": {"mon": ["09:00", "17:00"]}}})
    await asyncio.to_thread(project.write, core, project.get(core, p["id"]), file)
    await playing(kiosk, file)
    now = kiosk.core.avatar(aid)
    assert now["desk"]["hours"]["mon"] == ["09:00", "17:00"] and not now["desk"]["notice"] and not now["desk_changed"]


async def test_dark_and_deaf_outside_opening_hours(published, kiosk):
    from openavatar.dialogue.session import Session

    await playing(kiosk, published[2])
    c = kiosk.core
    monday = time.mktime((2026, 12, 21, 12, 0, 0, 0, 0, -1))
    assert c.awake_now(monday)
    c.site.change(hours={"on": True, "days": {"mon": ["10:00", "17:00"], "tue": []}})
    assert c.awake_now(monday) and not c.awake_now(monday - 3 * 3600) and not c.awake_now(monday + 5 * 3600) and not c.awake_now(monday + 86400) and c.awake_now(monday + 2 * 86400)
    stage, client = c.stages()[0], FakeClient()
    s = Session(c, stage, c.avatar(stage["avatar"]), client, c.hear_pool, c.speak_pool)
    client.session, c.sessions["x"] = s, s
    await s.start()
    await s.listen(True)
    c.awake_now = lambda at=None: False
    await c.look_at_the_clock()
    await client.state("asleep")
    await s.listen(True)
    await s.greet()
    await s.ask("How old is the engine?")
    await asyncio.sleep(0.1)
    assert s.state == "asleep" and not s.listening and not client.of("speech")
    del c.awake_now
    c.wake_for(60)
    await c.look_at_the_clock()
    await client.state("idle")
    await s.ask("How old is the engine?")
    await client.until("done")
    c.sessions.clear()
    await s.close()


async def test_only_the_operator_gets_into_the_set_up(published, kiosk):
    await playing(kiosk, published[2])
    stranger = httpx.AsyncClient(base_url=f"http://127.0.0.1:{kiosk.http}")
    open_ = ("/api/health", "/api/me", "/api/login", "/api/logout", "/api/assets/{name}", "/api/pair/hello", "/api/pair")
    seen = 0
    for x in kiosk.control.app.router.routes:
        for y in [x, *(getattr(getattr(x, "original_router", None), "routes", []) or [])]:
            for m in getattr(y, "methods", None) or []:
                if y.path.startswith("/api/") and y.path not in open_ and not y.path.startswith("/api/stage/"):
                    assert (await stranger.request(m, y.path.replace("{", "").replace("}", ""))).status_code == 401, (m, y.path)
                    seen += 1
    assert seen > 40
    for studio_only in ("/api/collections", "/api/voices", "/api/examples", "/api/backup", "/api/projects", "/api/runners"):
        assert (await kiosk.web.get(studio_only)).status_code == 404, "the Runner cannot edit"
    assert (await kiosk.web.put("/api/pin", json={"pin": "482913"})).json()["has_pin"]
    assert (await stranger.post("/api/login", json={"pin": "482913"})).status_code == 200
    await stranger.aclose()


async def test_settings_can_be_copied_to_another_kiosk(published, kiosk):
    await playing(kiosk, published[2])
    s = kiosk.core.stages()[0]
    await kiosk.web.put(f"/api/stages/{s['id']}", json={"scale": 1.3})
    await kiosk.web.put("/api/runner", json={"name": "Hall 2", "kiosk": False})
    d = (await kiosk.web.get("/api/runner/settings-file")).json()
    assert d["displays"] == {s["id"]: {"scale": 1.3}} and d["kiosk"] is False and not {"name", "tokens", "pairs", "id", "links"} & set(d)
    kiosk.core.site.change(displays={}, kiosk=True)
    assert (await kiosk.web.post("/api/runner/settings-file", json={"hello": 1})).status_code == 400
    assert (await kiosk.web.post("/api/runner/settings-file", json=d)).status_code == 200
    assert kiosk.core.site["displays"] == {s["id"]: {"scale": 1.3}} and kiosk.core.site.name == "Hall 2"


async def test_damaged_settings_are_set_aside(tmp_path):
    from openavatar.runner.site import Site

    f = tmp_path / "runner.json"
    f.write_text('{"name": "Hall", "kiosk": fal')
    s = Site(f)
    assert s["kiosk"] is True and (tmp_path / "runner.damaged.json").exists()
    s.change(name="Hall 3", screens=[{"display": "abc", "area": [0, 0, 1, 99999999]}], hours="nonsense", pairs=[{"id": 1}])
    again = Site(f)
    assert again["name"] == "Hall 3" and again["id"] == s["id"] and again["screens"][0]["area"] == [0, 0, 64, 100000] and again["pairs"] == []


# ---------------------------------------------------------------- pairing
def test_the_code_works_once_and_only_at_the_right_door(tmp_path):
    cert, _ = certificate(tmp_path / "a")
    other, _ = certificate(tmp_path / "b")
    d, me = Door(cert), identity(cert.read_bytes())
    assert d.enter("", "x") is None
    code = d.open()
    key = stretch(code.lower().replace("-", " "), d.nonce)
    in_between = proof(key, "studio", identity(other.read_bytes()), d.nonce)
    assert d.enter(d.nonce, in_between) is None, "somebody in between shows another certificate"
    assert d.enter(d.nonce, proof(key, "studio", me, d.nonce)) == proof(key, "runner", me, d.nonce)
    assert d.enter(d.nonce, proof(key, "studio", me, d.nonce)) is None, "used up"
    d.open()
    for _ in range(5):
        assert d.enter(d.nonce, "wrong") is None
    assert not d.is_open


def test_a_new_address_does_not_change_who_the_pc_is(tmp_path, monkeypatch):
    from openavatar.api import security

    monkeypatch.setattr(security, "addresses", lambda: ["192.168.1.5"])
    a = identity(certificate(tmp_path)[0].read_bytes())
    monkeypatch.setattr(security, "addresses", lambda: ["192.168.1.77"])
    c = certificate(tmp_path)[0].read_bytes()
    assert identity(c) == a and b"BEGIN CERTIFICATE" in c


async def paired(core, kiosk):
    address = await kiosk.lan()
    about = (await kiosk.web.post("/api/runner/pairing")).json()
    return address, await runners.pair(core, address, about["pairing"]["code"])


async def test_a_wrong_code_and_other_programs_are_refused(core, kiosk):
    address = await kiosk.lan()
    with pytest.raises(runners.RunnerError, match="does not expect a code"):
        await runners.pair(core, address, "AAAA-AAAA")
    await kiosk.web.post("/api/runner/pairing")
    with pytest.raises(runners.RunnerError, match="code is not right"):
        await runners.pair(core, address, "AAAA-AAAA")
    with pytest.raises(runners.RunnerError, match="eight letters"):
        await runners.pair(core, address, "12")
    with pytest.raises(runners.RunnerError, match="No Runner answers"):
        await runners.pair(core, f"127.0.0.1:{free_port()}", "AAAA-AAAA")
    assert not runners.every(core)


async def test_a_paired_studio_sends_a_project(published, kiosk, monkeypatch):
    core, p, _ = published
    _, r = await paired(core, kiosk)
    assert (await kiosk.web.get("/api/runner")).json()["pairs"][0]["name"] and not kiosk.control.desk.door.is_open
    s = await runners.status(core, r)
    assert s["project"] is None and s["id"] == kiosk.core.site["id"]
    from openavatar.jobs import Job

    j = Job("send")
    done = await runners.send(core, runners.get(core, r["id"]), p, True, j)
    assert done["version"] == 1 and kiosk.restarts and runners.get(core, r["id"])["sent"]["version"] == 1
    assert kiosk.core.site["playing"].startswith(p["id"])
    # with the key of the pairing, and nothing but that, the remote door opens
    async with httpx.AsyncClient(verify=False) as c:
        base = f"https://127.0.0.1:{kiosk.control.ports['https']}"
        assert (await c.get(f"{base}/api/remote/status")).status_code == 401
        good = {"Authorization": f"Bearer {core.secret('runner_' + r['id'])}"}
        assert (await c.get(f"{base}/api/remote/status", headers=good)).status_code == 200
        assert (await c.get(f"{base}/api/runner", headers=good)).status_code == 401, "the set-up needs the PIN of the kiosk"
    await runners.forget(core, r)
    assert not kiosk.core.site["pairs"] and not core.secret(f"runner_{r['id']}")


async def test_models_travel_over_the_network(published, kiosk):
    core, p, _ = published
    from openavatar.runtime.installer import MARK

    d = core.paths.speech_models / "hear-nemotron" / "m"
    d.mkdir(parents=True)
    (d / "encoder.onnx").write_bytes(b"x" * 3_000_000)
    (d.parent / MARK).write_text("{}")
    _, r = await paired(core, kiosk)
    await runners._send_models(core, r, ["hear-nemotron"], lambda f, t: None)
    assert kiosk.core.installer.installed("hear-nemotron") and (kiosk.core.installer.model_dir("hear-nemotron") / "encoder.onnx").stat().st_size == 3_000_000


async def test_visitors_questions_come_back_once(published, kiosk):
    core, p, file = published
    await playing(kiosk, file)
    db = kiosk.core.db
    sid = kiosk.core.stages()[0]["id"]
    db.run("INSERT INTO conversations VALUES('abc','a',?,1,2)", (sid,))
    ask = lambda n: db.run("INSERT INTO turns(conversation_id,at,lang,heard,question,answer,sources,outcome) VALUES('abc',?,'en','q','Why?','Because.','[{\"title\":\"x\",\"page\":2}]','unanswered')", (time.time() - 100 + n,))  # noqa: E731
    ask(0)
    ask(1)
    _, r = await paired(core, kiosk)
    assert await runners.fetch_questions(core, r) == 2
    assert await runners.fetch_questions(core, runners.get(core, r["id"])) == 0
    ask(2)
    assert await runners.fetch_questions(core, runners.get(core, r["id"])) == 1
    t = core.db.all("SELECT * FROM turns ORDER BY at")
    assert len(t) == 3 and json.loads(t[0]["metrics"])["display"] == "Main display" and json.loads(t[0]["sources"])[0]["page"] == 2
    raw = (await kiosk.web.get("/api/runner/questions")).content
    assert runners.take_file(core, raw)[1] == 0, "the same questions from a file"
    core.db.run("DELETE FROM turns")
    assert runners.take_file(core, raw)[1] == 3
    with pytest.raises(runners.RunnerError):
        runners.take_file(core, b"something else")


async def test_a_weak_kiosk_shows_a_display_of_the_studio(published, kiosk):
    core, p, _ = published
    _, r = await paired(core, kiosk)
    s = core.stages()[0]
    cert, _ = certificate(core.paths.tls)
    await runners.show_from_here(core, r, s, cert, 8766)
    shell = (await kiosk.web.get("/api/runner/shell")).json()
    w = shell["windows"][0]
    assert shell["ready"] and w["url"].endswith(f":8766/stage/{s['id']}#t={s['token']}") and w["key"] == identity(cert.read_bytes())
    await runners.show_from_here(core, r, s, cert, 8766, on=False)
    assert (await kiosk.web.get("/api/runner/shell")).json()["windows"] == []


async def test_studio_and_runner_on_one_pc_share_ollama(core, kiosk, tmp_path):
    from openavatar import core as c

    port = free_port()

    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": b'{"version":"1","models":[]}'})

    s = uvicorn.Server(uvicorn.Config(app, port=port, log_config=None, lifespan="off"))
    t = asyncio.create_task(s._serve())
    while not s.started:
        await asyncio.sleep(0.01)
    f = core.paths.ollama_models / "serving.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"port": port, "pid": 1}))
    await core.ensure_ollama()
    assert core.ollama_url() == f"http://127.0.0.1:{port}" and not core.ollama.running
    s.should_exit = True
    await t
    assert await core._ollama_of_the_other() is None
    assert c.Core._watch_other
