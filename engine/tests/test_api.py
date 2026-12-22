"""The web side: who may do what, uploads, displays, exports and the live connection."""

import asyncio
import io
import json
import zipfile

import httpx
import numpy as np
import pytest
import uvicorn
import websockets
from PIL import Image

from openavatar.api.app import create_app
from openavatar.api.security import Gate
from openavatar.audio import dsp
from openavatar.runtime.processes import free_port
from openavatar.server import Control


@pytest.fixture
async def web(core):
    gate, port = Gate(core.paths), free_port()
    control = Control(core, "127.0.0.1", port)
    control.app = create_app(core, gate, control)
    s = uvicorn.Server(uvicorn.Config(control.app, port=port, log_config=None, ws="websockets-sansio"))
    t = asyncio.create_task(s._serve())
    while not s.started:
        await asyncio.sleep(0.01)
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", timeout=20) as c:
        c.gate, c.control, c.port = gate, control, port
        yield c
    s.should_exit = True
    await t


async def sign_in(web):
    r = await web.post("/api/login", json={"key": web.gate.token})
    assert r.status_code == 200 and "httponly" in r.headers["set-cookie"].lower() and "samesite=strict" in r.headers["set-cookie"].lower()


async def test_nothing_is_open_without_signing_in(web):
    schema = [(m, r.path) for r in web.control.app.router.routes for m in getattr(r, "methods", None) or []]
    inner = []
    for r in web.control.app.router.routes:
        for x in getattr(getattr(r, "original_router", None), "routes", []) or []:
            inner += [(m, x.path) for m in getattr(x, "methods", None) or []]
    checked = 0
    for method, path in {*schema, *inner}:
        if not path.startswith("/api/") or path in ("/api/health", "/api/me", "/api/login", "/api/logout", "/api/assets/{name}") or path.startswith("/api/stage/"):
            continue
        url = path.replace("{", "").replace("}", "")
        r = await web.request(method, url)
        assert r.status_code == 401, (method, path, r.status_code)
        checked += 1
    assert checked > 50


async def test_every_file_of_the_interface_is_served(web):
    from openavatar.paths import Paths

    ui = Paths.ui()
    if ui is None:
        pytest.skip("the interface has not been built")
    for f in ui.rglob("*"):
        if f.is_file():
            r = await web.get("/" + f.relative_to(ui).as_posix())
            assert r.status_code == 200 and len(r.content) == f.stat().st_size, f


async def test_sign_in_with_key_and_pin(web):
    assert (await web.get("/api/me")).json()["admin"] is False
    assert (await web.post("/api/login", json={"key": "wrong"})).status_code == 401
    await sign_in(web)
    assert (await web.get("/api/me")).json()["admin"] is True
    assert (await web.put("/api/pin", json={"pin": "123"})).status_code == 400
    assert (await web.put("/api/pin", json={"pin": "museum-42"})).json() == {"has_pin": True}
    assert (await web.get("/api/me")).json()["admin"] is False  # a new PIN ends old sessions
    for _ in range(5):
        assert (await web.post("/api/login", json={"pin": "nope"})).status_code == 401
    assert (await web.post("/api/login", json={"pin": "museum-42"})).status_code == 429


async def test_other_websites_cannot_reach_in(web):
    await sign_in(web)
    assert (await web.get("/api/status", headers={"host": "evil.example"})).status_code == 421
    assert (await web.post("/api/avatars", json={}, headers={"origin": "https://evil.example"})).status_code == 403
    r = await web.get("/api/status")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["cache-control"] == "no-store"
    with pytest.raises(websockets.exceptions.InvalidStatus):
        async with websockets.connect(f"ws://127.0.0.1:{web.port}/ws/stage/x", origin="https://evil.example"):
            pass


async def test_avatars_can_be_made_changed_and_carried_over(core, web):
    await sign_in(web)
    a = (await web.get("/api/avatars")).json()[0]
    r = (await web.put(f"/api/avatars/{a['id']}", json={"name": "Tara", "answers": {"max_sentences": 99, "mode": "x"}, "persona": {"role": "an engineer"}, "nonsense": 1})).json()
    assert (r["name"], r["answers"]["max_sentences"], r["answers"]["mode"], r["persona"]["role"]) == ("Tara", 6, "guided", "an engineer")
    assert r["answers"]["knowledge"] == a["answers"]["knowledge"] and "nonsense" not in r
    assert (await web.delete(f"/api/avatars/{a['id']}")).status_code == 409  # still on a display
    from PIL import Image

    pic = io.BytesIO()
    Image.new("RGB", (3000, 1500), "red").save(pic, "JPEG", exif=b"Exif\x00\x00MM\x00*\x00\x00\x00\x08\x00\x00")
    up = (await web.post("/api/assets", data={"kind": "photo"}, files={"file": ("me.jpg", pic.getvalue())})).json()
    assert up["width"] == 1600
    await web.put(f"/api/avatars/{a['id']}", json={"look": {"kind": "photo", "model": up["asset"]}})
    blob = (await web.get(f"/api/avatars/{a['id']}/export")).content
    names = zipfile.ZipFile(io.BytesIO(blob)).namelist()
    assert "avatar.json" in names and any(n.endswith(".webp") for n in names) and any(n.endswith("Sample visitor guide.pdf") for n in names)
    b = (await web.post("/api/avatars/import", files={"file": ("x.openavatar", blob)})).json()
    assert b["name"] == "Tara" and b["id"] != a["id"] and b["look"]["model"] != up["asset"]
    assert (await web.get(b["look"]["model"].replace("asset:", "/api/assets/"))).status_code == 200
    assert (await web.post("/api/avatars/import", files={"file": ("x.openavatar", b"junk")})).status_code == 400
    assert (await web.post("/api/assets", data={"kind": "avatar"}, files={"file": ("x.glb", b"junk" * 9)})).status_code == 400


def glb(nodes: list[dict], shapes: tuple[str, ...] = (), **more) -> bytes:
    """The smallest file that looks like a 3D character."""
    g = {"asset": {"version": "2.0"}, "nodes": nodes, "accessors": [{"count": 300}], "meshes": [{"primitives": [{"indices": 0}], "extras": {"targetNames": list(shapes)}}], **more}
    j = json.dumps(g).encode()
    j += b" " * (-len(j) % 4)
    return b"glTF" + (2).to_bytes(4, "little") + (20 + len(j)).to_bytes(4, "little") + len(j).to_bytes(4, "little") + b"JSON" + j


async def test_own_characters_stand_beside_the_built_in_ones(core, web):
    from openavatar import characters

    await sign_in(web)
    first = (await web.get("/api/characters")).json()
    assert all(c["id"].startswith("builtin:") and c["model"] == c["id"] for c in first)
    whole = [{"name": f"mixamorig:{b}"} for b in characters.BONES]
    add = lambda raw, name="sir.glb", **d: web.post("/api/characters", data={"name": "Sir MV", "gender": "M", **d}, files={"file": (name, raw)})  # noqa: E731
    assert (await add(b"junk" * 9)).status_code == 400
    r = await add(glb([{"name": "Hips"}], ("viseme_aa",)))
    assert r.status_code == 400 and "Studio" in r.json()["detail"]
    c = (await add(glb(whole, ("viseme_aa",)))).json()
    assert (c["name"], c["gender"], c["kind"], c["own"], c["speaks"], c["used"]) == ("Sir MV", "M", "3d", True, True, [])
    bust = (await add(glb([{"name": "Bust", "extras": {"bust": {"eye": 1.6}}}], ("viseme_aa",)))).json()
    vrm = (await add(glb([], extensions={"VRMC_vrm": {}}), "x.vrm")).json()
    assert (bust["kind"], vrm["kind"], vrm["model"][-4:]) == ("bust", "vrm", ".vrm")
    assert len((await web.get("/api/characters")).json()) == len(first) + 3
    assert (await web.get(c["model"].replace("asset:", "/api/assets/"))).content[:4] == b"glTF"

    a = (await web.get("/api/avatars")).json()[0]
    a = (await web.put(f"/api/avatars/{a['id']}", json={"look": {"kind": "bust", "model": bust["model"]}})).json()
    assert a["look"]["kind"] == "bust"
    assert (await web.delete(f"/api/characters/{bust['id']}")).status_code == 409  # an avatar needs it
    assert (await web.put(f"/api/characters/{c['id']}", json={"name": "Visvesvaraya"})).status_code == 200
    f = core.paths.assets / c["model"][6:]
    assert f.is_file() and (await web.delete(f"/api/characters/{c['id']}")).status_code == 200 and not f.exists()
    assert (await web.delete(f"/api/characters/{c['id']}")).status_code == 404

    # an avatar file brings its character along
    blob = (await web.get(f"/api/avatars/{a['id']}/export")).content
    b = (await web.post("/api/avatars/import", files={"file": ("x.openavatar", blob)})).json()
    mine = [x for x in (await web.get("/api/characters")).json() if x["model"] == b["look"]["model"]]
    assert len(mine) == 1 and mine[0]["name"] == "Sir MV" and b["look"]["model"] != bust["model"]


async def test_voices_need_permission(core, web):
    await sign_in(web)
    x = (0.3 * np.sin(np.arange(24000 * 8) / 20) * (np.sin(np.arange(24000 * 8) / 4000) > -0.6)).astype(np.float32)
    wav = dsp.write_wav(x, 24000)
    form = {"name": "Director", "language": "en", "speaker": "A. Person", "agreed": "no"}
    assert (await web.post("/api/voices/clone", data=form, files={"file": ("a.wav", wav)})).status_code == 400
    assert (await web.post("/api/voices/clone", data={**form, "agreed": "yes"}, files={"file": ("a.wav", b"RIFFjunk")})).status_code == 400
    r = await web.post("/api/voices/clone", data={**form, "agreed": "yes"}, files={"file": ("a.wav", wav)})
    assert r.status_code == 200, r.text
    v = (await web.get("/api/voices")).json()["clones"][0]
    assert v["consent"]["speaker"] == "A. Person" and v["consent"]["date"]
    blob = zipfile.ZipFile(io.BytesIO((await web.get(f"/api/avatars/{core.avatars()[0]['id']}/export")).content))
    assert "clone:" not in blob.read("avatar.json").decode()
    await web.delete(f"/api/voices/{v['id']}")
    assert not (await web.get("/api/voices")).json()["clones"] and not list(core.paths.voices.glob("*.wav"))


async def test_a_display_talks(core, web):
    stage = core.stages()[0]
    assert (await web.get(f"/api/stage/{stage['id']}")).status_code == 403
    cfg = (await web.get(f"/api/stage/{stage['id']}", headers={"x-stage-token": stage["token"]})).json()
    assert cfg["avatar"]["name"] == "Asha" and "persona" not in json.dumps(cfg) and stage["token"] not in json.dumps(cfg)
    url = f"ws://127.0.0.1:{web.port}/ws/stage/{stage['id']}"
    async with websockets.connect(url) as ws:
        await ws.send(json.dumps({"type": "hello", "token": "wrong"}))
        assert json.loads(await ws.recv())["code"] == "token"
    async with websockets.connect(url) as ws:
        await ws.send(json.dumps({"type": "hello", "token": stage["token"]}))
        assert json.loads(await ws.recv())["type"] == "ready"
        await ws.send(json.dumps({"type": "text", "text": "How heavy is the engine?"}))
        seen = []
        while "done" not in seen:
            m = await asyncio.wait_for(ws.recv(), 5)
            if isinstance(m, bytes):
                n = int.from_bytes(m[:4], "little")
                h = json.loads(m[4 : 4 + n])
                assert (4 + n) % 4 == 0 and abs((len(m) - 4 - n) / 2 / 24 - h["ms"]) < 2
                seen.append("speech")
                await ws.send(json.dumps({"type": "played", "id": h["id"], "state": "start"}))
                await ws.send(json.dumps({"type": "played", "id": h["id"], "state": "end"}))
            else:
                d = json.loads(m)
                seen.append(d["type"])
                if d["type"] == "sources":
                    s = d["items"][0]
                    page = await web.get(f"/api/stage/{stage['id']}/page/{s['document']}/{s['page']}", headers={"x-stage-token": stage["token"]})
                    assert page.headers["content-type"] == "image/webp" and page.content[:4] == b"RIFF"
                    part = await web.get(f"/api/stage/{stage['id']}/page/{s['document']}/{s['page']}", params={"h": s["heading"]}, headers={"x-stage-token": stage["token"]})
                    whole, cut = (Image.open(io.BytesIO(x.content)).size for x in (page, part))
                    assert whole[1] > whole[0] and cut[0] > cut[1]  # the page stands upright; the passage on it is wide enough to read
        assert "speech" in seen and "sources" in seen
        assert (await web.post(f"/api/stage/{stage['id']}/wake", headers={"x-stage-token": stage["token"]})).json() == {"displays": 1}
        await sign_in(web)
        await web.post(f"/api/stages/{stage['id']}/token")  # old links stop working
        with pytest.raises(websockets.exceptions.ConnectionClosed):
            while True:
                await asyncio.wait_for(ws.recv(), 5)
    assert not core.sessions


async def test_the_studio_learns_that_a_display_cannot_hear(core, web):
    stage = core.stages()[0]
    area = f"mic {stage['id']}"

    async def shown(yes):
        for _ in range(200):
            if (area in core.problems) is yes:
                return
            await asyncio.sleep(0.01)
        raise AssertionError(core.problems)

    async with websockets.connect(f"ws://127.0.0.1:{web.port}/ws/stage/{stage['id']}") as ws:
        await ws.send(json.dumps({"type": "hello", "token": stage["token"]}))
        assert json.loads(await ws.recv())["type"] == "ready"
        await ws.send(json.dumps({"type": "mic", "why": "missing"}))
        await shown(True)
        assert core.problems[area]["message"].startswith(f"{stage['name']}: No microphone")
        await ws.send(json.dumps({"type": "mic", "why": ""}))
        await shown(False)
        await ws.send(json.dumps({"type": "mic", "why": "<b>anything</b>"}))  # only known reasons are shown
        await ws.send(json.dumps({"type": "mic", "why": "lost"}))
        await shown(True)
        assert "disconnected" in core.problems[area]["message"]
    await shown(False)  # a closed display needs no microphone


async def test_settings_keep_keys_secret(core, web, monkeypatch):
    await sign_in(web)
    r = await web.put("/api/settings", json={"answering": {"use": "cloud", "cloud": {"service": "openai", "model": "x"}}, "secrets": {"cloud_key": "sk-very-secret"}})
    assert r.status_code == 200 and "sk-very-secret" not in r.text and r.json()["secrets"]["cloud_key"] is True
    assert core.llm.kind == "openai" and oct(core.paths.secrets.stat().st_mode)[-3:] == "600"
    assert "sk-very-secret" not in (await web.get("/api/backup")).content.decode(errors="ignore")


async def test_visitor_questions_can_be_reviewed_and_exported(core, web):
    await sign_in(web)
    core.db.run("INSERT INTO conversations VALUES('c','a','s',1,2)")
    import time

    core.db.run("INSERT INTO turns(conversation_id,at,lang,heard,question,answer,outcome) VALUES('c',?,'en','=1+1','=1+1','I am not sure','unsure')", (time.time(),))
    t = (await web.get("/api/turns", params={"show": "open"})).json()
    assert len(t) == 1
    csv = (await web.get("/api/turns.csv")).text
    assert "'=1+1" in csv
    cid = core.knowledge.collections()[0]["id"]
    await web.put(f"/api/collections/{cid}/faqs", json={"lang": "en", "question": "What is one plus one", "answer": "Two.", "turn": t[0]["id"]})
    assert not (await web.get("/api/turns", params={"show": "open"})).json()
    assert (await web.get("/api/insights")).json()["questions"] == 1


async def test_backup_and_restore(core, web, tmp_path):
    from openavatar.server import restore_if_asked

    await sign_in(web)
    core.save_avatar(None, {"name": "Second"})
    blob = (await web.get("/api/backup")).content
    core.db.run("DELETE FROM avatars WHERE name='Second'")
    evil = io.BytesIO()
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("openavatar.db", "x")
        z.writestr("../../evil.txt", "x")
    assert (await web.post("/api/restore", content=evil.getvalue())).status_code == 400
    assert (await web.post("/api/restore", content=blob)).status_code == 200
    assert web.control.again
    core.db.close()
    restore_if_asked(core.paths)
    from openavatar.db import Database

    core.db = Database(core.paths.db)
    assert {a["name"] for a in core.avatars()} == {"Asha", "Second"}
    assert list(core.paths.documents.glob("*.pdf")) and list(core.paths.backups.glob("before-restore-*"))


async def test_folders_are_checked_and_moved(core, web, tmp_path):
    await sign_in(web)
    s = (await web.get("/api/storage")).json()
    assert s["projects"].endswith("projects") and s["projects_bytes"] > 0
    bad = (await web.post("/api/storage/check", json={"which": "projects", "folder": str(core.paths.models / "inside")})).json()
    assert not bad["ok"] and "inside each other" in bad["message"]
    new = tmp_path / "ನನ್ನ projects"
    r = await web.post("/api/storage/move", json={"projects": str(new)})
    assert r.status_code == 200, r.text
    await asyncio.wait_for(web.control.exit.wait(), 10)
    assert web.control.moving["state"] == "done" and web.control.again
    from openavatar.db import Database
    from openavatar.paths import Paths

    p = Paths()
    assert p.projects == new and p.models == core.paths.models and list(p.documents.glob("*.pdf"))
    core.db = Database(p.db)
    assert core.avatars()[0]["name"] == "Asha"


async def test_wild_input_is_refused_not_crashed(core, web):
    await sign_in(web)
    aid = core.avatars()[0]["id"]
    for bad in ({"languages": ["xx"]}, {"languages": "en"}, {"name": None}, {"energy": "NaN"}, {"voice": {"speed": "fast"}}, {"greetings": {"en": "x" * 9999}}):
        r = await web.put(f"/api/avatars/{aid}", json=bad)
        assert r.status_code in (200, 400), (bad, r.text)
        a = core.avatar(aid)
        assert a["languages"] and a["name"] and 0 <= a["energy"] <= 1 and 0.6 <= a["voice"]["speed"] <= 1.6
    assert (await web.post("/api/avatars", content=b"[1,2]")).status_code == 400
    assert (await web.get("/api/assets/..%2F..%2Fopenavatar.db")).status_code == 404
    assert (await web.get("/..%2f..%2fetc/passwd")).status_code == 404
