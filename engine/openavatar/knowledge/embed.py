"""Turns text into vectors for search by meaning. A model such as BGE-M3 also matches a Kannada question to an English
page. Without a model, a built-in method compares letter groups, which still copes with spelling variants."""

from __future__ import annotations

import re
import zlib
from typing import Protocol

import httpx
import numpy as np

from .phonetic import romanise


class Embedder(Protocol):
    id: str  # changes whenever old vectors cannot be compared with new ones
    semantic: bool

    async def embed(self, texts: list[str], query: bool = False) -> np.ndarray: ...


def _unit(v: np.ndarray) -> np.ndarray:
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)


class LetterGroups:
    id = "letters-1"
    semantic = False
    DIM = 512
    _STOP = frozenset("the a an of to in on at is are was were be been it its this that these those and or for with as by from what which who whom whose when where why how do does did can could would should tell me about you your there here".split())

    async def embed(self, texts: list[str], query: bool = False) -> np.ndarray:
        out = np.zeros((len(texts), self.DIM), np.float32)
        for i, t in enumerate(texts):
            for w in re.findall(r"[a-z0-9]+", romanise(t).lower()):
                if w in self._STOP:
                    continue
                w = f"^{w}$"
                for n, weight in ((3, 1.0), (4, 1.3)):
                    for k in range(len(w) - n + 1):
                        h = zlib.crc32(w[k : k + n].encode())
                        out[i, h % self.DIM] += weight if h & 0x10000 else -weight
        return _unit(np.sign(out) * np.sqrt(np.abs(out)))


class OllamaEmbedder:
    semantic = True

    def __init__(self, base: str, model: str = "bge-m3", on_cpu: bool = False):
        self.id, self._model, self._url = f"ollama:{model}", model, base.rstrip("/") + "/api/embed"
        self._opts = {"num_gpu": 0} if on_cpu else {}
        self._c = httpx.AsyncClient(timeout=httpx.Timeout(120, connect=5))

    async def embed(self, texts: list[str], query: bool = False) -> np.ndarray:
        r = await self._c.post(self._url, json={"model": self._model, "input": texts, "keep_alive": -1, "truncate": True, "options": self._opts})
        r.raise_for_status()
        return _unit(np.asarray(r.json()["embeddings"], np.float32))


class OpenAIEmbedder:
    semantic = True

    def __init__(self, base: str, model: str, key: str = ""):
        self.id, self._model, self._url = f"openai:{model}", model, base.rstrip("/") + "/embeddings"
        self._c = httpx.AsyncClient(timeout=httpx.Timeout(60, connect=6), headers={"Authorization": f"Bearer {key}"} if key else {})

    async def embed(self, texts: list[str], query: bool = False) -> np.ndarray:
        r = await self._c.post(self._url, json={"model": self._model, "input": texts})
        r.raise_for_status()
        rows = sorted(r.json()["data"], key=lambda d: d["index"])
        return _unit(np.asarray([d["embedding"] for d in rows], np.float32))
