"""Quick stand-ins for the big models, so that the conversation logic can be tested in seconds and without downloads.

Fake speech: a "word" is 0.2 s of a loud tone whose level encodes its place in the script the test has prepared.
"""

from __future__ import annotations

import asyncio
import re
import time

import numpy as np
import pytest

from openavatar.audio import vad
from openavatar.dialogue import guard
from openavatar.paths import Paths
from openavatar.tts.engines import Speech, Voice

RATE = 16000


class FakeVad:
    """Loud means speech."""

    def __init__(self):
        self._rest = np.zeros(0, np.float32)

    def reset(self):
        self._rest = np.zeros(0, np.float32)

    def push(self, x):
        x = np.concatenate([self._rest, x])
        n = x.size // vad.FRAME
        self._rest = x[n * vad.FRAME :]
        return [(f, 0.95 if np.abs(f).max() > 0.05 else 0.02) for f in x[: n * vad.FRAME].reshape(-1, vad.FRAME)]


class FakeStt:
    """Every 0.2 s of sound releases the next word of `script`."""

    id = "fake"
    languages = ("en", "hi", "kn")

    def __init__(self, live=True):
        self.live = live
        self.script: list[str] = []

    def stream(self, lang):
        engine = self

        class S:
            heard_silence = 0.0

            def __init__(self):
                self.n = 0
                self.out: list[str] = []

            def feed(self, x):
                self.n += int((np.abs(x) > 0.05).sum())
                while self.n >= RATE * 0.2 * 0.9 and engine.script:
                    self.n -= int(RATE * 0.2 * 0.9)
                    self.out.append(engine.script.pop(0))

            def text(self, final=False):
                return " ".join(self.out)

        return S()


class FakeTts:
    id = "fake"
    clones = ()

    def __init__(self):
        self.said: list[str] = []

    def say(self, text, lang, ref, speed):
        self.said.append(text)
        n = int(24000 * max(0.15, 0.03 * len(text)))
        return Speech((0.2 * np.sin(np.arange(n) / 10)).astype(np.float32), 24000)


class FakeModel:
    kind, model, local, used = "fake", "fake", True, "fake"

    def __init__(self):
        self.answer = "The engine was built in 1907. It weighs 38 tonnes."
        self.delay, self.calls, self.cancelled, self.error = 0.02, [], 0, None
        self.verdict, self.verdict_after, self.judged = "ok", 0.01, []

    async def stream(self, messages, *, max_tokens, temperature, usage=None):
        if messages[0]["content"].startswith(guard.JUDGE):
            self.judged.append(messages[-1]["content"])
            await asyncio.sleep(self.verdict_after)
            yield self.verdict
            return
        self.calls.append(messages)
        try:
            await asyncio.sleep(self.delay)
            if self.error:
                raise self.error
            for w in re.findall(r"\S+\s*", self.answer):
                yield w
                await asyncio.sleep(0.001)
        except asyncio.CancelledError:
            self.cancelled += 1
            raise

    async def check(self):
        return {}

    async def aclose(self):
        return None


class FakeClient:
    """Plays speech at 20 times the real speed and remembers everything it was told."""

    SPEED = 20

    def __init__(self):
        self.log: list[dict] = []
        self.session = None
        self._end = 0.0
        self._tasks: list[asyncio.Task] = []

    async def send(self, m):
        self.log.append(m)
        if m["type"] == "stop":
            self._end = 0
            for t in self._tasks:
                t.cancel()

    async def send_speech(self, h, pcm):
        self.log.append({**h, "bytes": len(pcm)})
        a = max(time.monotonic(), self._end)
        self._end = a + h["ms"] / 1000 / self.SPEED

        async def play(i, start, end):
            await asyncio.sleep(max(0, start - time.monotonic()))
            await self.session.played(i, "start")
            await asyncio.sleep(max(0, end - time.monotonic()))
            await self.session.played(i, "end")

        self._tasks.append(asyncio.create_task(play(h["id"], a, self._end)))

    def kinds(self):
        return [m["type"] for m in self.log]

    def of(self, kind):
        return [m for m in self.log if m["type"] == kind]

    def spoken(self):
        return " ".join(m["text"] for m in self.of("speech"))

    async def until(self, kind, n=1, timeout=6.0):
        end = time.monotonic() + timeout
        while len(self.of(kind)) < n:
            if time.monotonic() > end:
                raise AssertionError(f"no {kind!r} in {self.kinds()}")
            await asyncio.sleep(0.01)
        return self.of(kind)[n - 1]

    async def state(self, name, timeout=6.0):
        end = time.monotonic() + timeout
        while not (self.of("state") and self.of("state")[-1]["state"] == name):
            if time.monotonic() > end:
                raise AssertionError(f"state never became {name}: {[m['state'] for m in self.of('state')]}")
            await asyncio.sleep(0.01)


@pytest.fixture(autouse=True)
def _own_config(tmp_path_factory, monkeypatch):
    for k in ("OPENAVATAR_HOME", "OPENAVATAR_PROJECTS", "OPENAVATAR_MODELS", "OPENAVATAR_PACKS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("OPENAVATAR_CONFIG", str(tmp_path_factory.mktemp("config")))


@pytest.fixture
async def core(tmp_path, monkeypatch):
    from openavatar import core as c
    from openavatar.dialogue import hearing, session

    monkeypatch.setattr(session, "SpeechDetector", FakeVad)
    monkeypatch.setattr(hearing, "turn_complete", lambda x: 0.9)
    monkeypatch.setattr(Paths, "packs", staticmethod(lambda: []))
    monkeypatch.setattr(c.Core, "warm", lambda self: asyncio.sleep(0))
    monkeypatch.setattr(c.Core, "ollama_binary", lambda self: None)
    x = c.Core(Paths(tmp_path / "projects", tmp_path / "models"))
    x.save_settings({"ollama": {"url": "http://127.0.0.1:9"}})
    await x.start()
    await asyncio.wait_for(x.knowledge._queue.join(), 20)
    x.fake_stt, x.fake_tts, x.fake_llm = FakeStt(), FakeTts(), FakeModel()
    x.stt.configure({"fake": (("en", "hi", "kn"), lambda: x.fake_stt)}, {})
    x.tts.configure({"fake": lambda: x.fake_tts}, [Voice("fake:f", "fake", "F", "F", ("en", "hi", "kn"), "f")])
    x.llm = x.fake_llm
    yield x
    await x.stop()


@pytest.fixture
async def web(core):
    import httpx
    import uvicorn

    from openavatar.api.app import create_app
    from openavatar.api.security import Gate
    from openavatar.runtime.processes import free_port
    from openavatar.server import Control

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


@pytest.fixture
async def talk(core):
    """A conversation at the sample display: (session, client, say)."""
    from openavatar.dialogue.session import Session

    stage = core.stages()[0]
    client = FakeClient()
    s = Session(core, stage, core.avatar(stage["avatar"]), client, core.hear_pool, core.speak_pool)
    client.session = s
    await s.start()
    await s.listen(True)

    async def say(words="", silence=0.0, live=True):
        """Speak words at real speed, then stay silent for a while."""
        w = words.split()
        core.fake_stt.script += w
        x = np.concatenate([np.tile(np.concatenate([np.full(int(RATE * 0.18), 0.3), np.zeros(int(RATE * 0.02))]), len(w)), np.zeros(int(RATE * silence))]).astype(np.float32)
        t = time.monotonic()
        for i in range(0, x.size, 512):
            await s.audio((x[i : i + 512] * 32767).astype("<i2").tobytes())
            t += 512 / RATE
            await asyncio.sleep(max(0, t - time.monotonic()))

    yield s, client, say
    await s.close()
