"""Old recordings: cleaning, choosing the best part, and the record of who allowed the use of the voice."""

import numpy as np
import pytest

from openavatar.audio import dsp, restore

RATE = 24000


def voice(seconds=9.0, seed=3) -> np.ndarray:
    """Something like speech: pitch pulses through three moving resonances, in words with pauses."""
    rng, n = np.random.default_rng(seed), int(seconds * RATE)
    t = np.arange(n) / RATE
    pitch = 120 + 12 * np.sin(2 * np.pi * 0.7 * t)
    phase = np.cumsum(pitch) / RATE
    x = np.zeros(n)
    for k in range(1, 34):
        f = pitch * k
        shape = sum(a / (1 + ((f - c * (1 + 0.15 * np.sin(2 * np.pi * r * t))) / 130) ** 2) for a, c, r in ((1, 550, 1.1), (0.6, 1500, 0.8), (0.3, 2600, 0.5)))
        x += shape * np.sin(2 * np.pi * k * phase + rng.uniform(0, 6))
    words = (np.sin(2 * np.pi * 0.55 * t) > -0.6) * np.clip(np.sin(2 * np.pi * 2.3 * t) + 0.8, 0, 1)
    return (0.2 * x * words / np.abs(x).max()).astype(np.float32)


def snr(clean, x):
    g = (x @ clean) / (clean @ clean)
    return 10 * np.log10(g * g * (clean @ clean) / ((x - g * clean) @ (x - g * clean)))


def test_hum_crackle_and_hiss_are_taken_out():
    x, rng = voice(), np.random.default_rng(1)
    t, p = np.arange(x.size) / RATE, np.sqrt((x**2).mean())
    y = x + 0.3 * p * np.sin(2 * np.pi * 49.8 * t) + 0.2 * p * np.sin(2 * np.pi * 99.6 * t) + 0.2 * p * rng.normal(size=x.size)
    for i in rng.integers(100, x.size - 100, 60):
        y[i : i + 5] += rng.choice([-0.6, 0.6])
    y = y.astype(np.float32)
    assert restore._hum(y, RATE) == pytest.approx(49.8, abs=0.21)
    assert restore._hum(x, RATE) == 0
    z = restore.restore(y, RATE, 0.7)
    assert z.size == y.size
    assert snr(x, z) > snr(x, y) + 5


def test_a_clean_recording_is_hardly_touched():
    x = voice()
    assert np.array_equal(restore.restore(x, RATE, 0), x)
    assert len(restore._clicks(x, RATE, 4000)) < 12


def test_the_clearest_part_is_found():
    x, rng = voice(30), np.random.default_rng(2)
    noisy = x + 0.05 * rng.normal(size=x.size).astype(np.float32)
    noisy[12 * RATE : 26 * RATE] = x[12 * RATE : 26 * RATE]
    d = restore.describe(noisy, RATE)
    assert 0 <= d["start"] < d["end"] <= 30
    assert d["end"] - d["start"] <= 20.5
    assert restore.piece(noisy, RATE, 2, 6, 0.5).size == 4 * RATE
    with pytest.raises(ValueError, match="half a second"):
        restore.piece(noisy, RATE, 5, 5.1, 0.5)


async def test_a_voice_from_an_archive(core):
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient

    from openavatar.api import admin

    class Gate:
        async def admin(self):
            return None

    app = FastAPI()
    app.include_router(admin.routes(core, Gate(), None))
    async with AsyncClient(transport=ASGITransport(app), base_url="http://t") as c:
        r = (await c.post("/api/voices/recordings", files={"file": ("talk.wav", dsp.write_wav(voice(), RATE))})).json()
        assert r["seconds"] == 9
        assert len(r["wave"]) >= 400
        rid, cut = r["id"], {"start": 1, "end": 8, "amount": 0.6}
        s = await c.post(f"/api/voices/recordings/{rid}/sound", json=cut)
        assert s.headers["content-type"] == "audio/wav"
        assert dsp.read_wav(s.content)[0].size == 7 * RATE
        core.fake_stt.script = "we built the dam".split()
        assert (await c.post(f"/api/voices/recordings/{rid}/text", json={**cut, "lang": "en"})).json()["text"]
        form = {"recording": rid, **cut, "name": "Archive voice", "language": "en", "speaker": "An engineer", "agreed": "no", "given_by": "The family trust", "reference": "Letter 12/2026"}
        assert (await c.post("/api/voices/clone", data=form)).status_code == 400
        assert (await c.post("/api/voices/clone", data={**form, "agreed": "yes"})).status_code == 200
        consent = (await c.get("/api/voices")).json()["clones"][0]["consent"]
        assert (consent["speaker"], consent["given_by"], consent["reference"]) == ("An engineer", "The family trust", "Letter 12/2026")
        assert (await c.post(f"/api/voices/recordings/{rid}/sound", json=cut)).status_code == 400, "the upload is gone"
        assert (await c.post("/api/voices/recordings/../../x/sound", json=cut)).status_code in (400, 404, 405)
