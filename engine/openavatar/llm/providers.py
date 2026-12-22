"""Answering models: Ollama on this PC, any OpenAI-style server, or Anthropic. All stream their words."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Protocol

import httpx

log = logging.getLogger("openavatar.llm")


class ModelError(RuntimeError):
    """A problem the curator can act on; the message is shown in the Studio."""


@dataclass
class Usage:
    prompt_tokens: int = 0
    cached_tokens: int = 0
    answer_tokens: int = 0
    extra: dict = field(default_factory=dict)


class Provider(Protocol):
    kind: str
    model: str
    local: bool

    def stream(self, messages: list[dict], *, max_tokens: int, temperature: float, usage: Usage | None = None) -> AsyncIterator[str]: ...
    async def check(self) -> dict: ...
    async def aclose(self) -> None: ...


def _client(timeout: float = 60, **kw) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=6), **kw)


async def _fail(r: httpx.Response, who: str) -> None:
    if r.status_code < 400:
        return
    body = (await r.aread()).decode(errors="replace")
    try:
        d = json.loads(body)
        e = d.get("error", d) if isinstance(d, dict) else d
        body = e.get("message", str(e)) if isinstance(e, dict) else str(e)
    except ValueError:
        pass
    hint = {401: "The API key was not accepted.", 403: "This API key has no access to the model.", 404: "The model was not found.",
            429: "The service is busy or the quota is used up."}.get(r.status_code, "")
    raise ModelError(f"{who}: {hint or 'error ' + str(r.status_code) + '.'} {body[:200]}".strip())


class Ollama:
    kind = "ollama"
    local = True

    def __init__(self, base: str, model: str, context: int = 8192):
        self.base, self.model, self.context = base.rstrip("/"), model, context
        self._c = _client()

    async def stream(self, messages: list[dict], *, max_tokens: int, temperature: float, usage: Usage | None = None) -> AsyncIterator[str]:
        body = {"model": self.model, "messages": messages, "stream": True, "think": False, "keep_alive": -1,
                "options": {"num_ctx": self.context, "num_predict": max_tokens, "temperature": temperature, "top_p": 0.9, "repeat_penalty": 1.05}}
        try:
            async with self._c.stream("POST", f"{self.base}/api/chat", json=body) as r:
                await _fail(r, "Ollama")
                async for line in r.aiter_lines():
                    if not line.strip():
                        continue
                    d = json.loads(line)
                    if d.get("error"):
                        raise ModelError(f"Ollama: {d['error']}")
                    if text := d.get("message", {}).get("content"):
                        yield text
                    if d.get("done") and usage:
                        usage.prompt_tokens = d.get("prompt_eval_count") or 0
                        usage.cached_tokens = d.get("prompt_eval_cached_count") or 0
                        usage.answer_tokens = d.get("eval_count") or 0
                        usage.extra = {k: round((d.get(k) or 0) / 1e6) for k in ("load_duration", "prompt_eval_duration", "eval_duration")}
        except httpx.ConnectError as e:
            raise ModelError("The local model server (Ollama) is not running.") from e
        except httpx.TimeoutException as e:
            raise ModelError("The local model took too long to answer.") from e

    async def prime(self, messages: list[dict]) -> None:
        """Let the model read text it will need soon. Ollama keeps it in memory and skips it next time."""
        async for _ in self.stream(messages, max_tokens=1, temperature=0.0):
            pass

    async def warm(self) -> None:
        """Load the model into memory so that the first visitor does not wait for it."""
        await self._c.post(f"{self.base}/api/generate", json={"model": self.model, "prompt": "", "keep_alive": -1, "options": {"num_ctx": self.context}}, timeout=300)

    async def check(self) -> dict:
        try:
            r = await self._c.get(f"{self.base}/api/tags", timeout=5)
        except httpx.HTTPError as e:
            raise ModelError("The local model server (Ollama) is not running.") from e
        names = [m["name"] for m in r.json().get("models", [])]
        want = self.model if ":" in self.model else self.model + ":latest"
        if want not in names:
            raise ModelError(f"The model {self.model} is not downloaded yet.")
        return {"models": names}

    async def aclose(self) -> None:
        await self._c.aclose()


class OpenAIStyle:
    """OpenAI, Gemini, Groq, Sarvam, vLLM, llama.cpp and many others share this protocol."""

    kind = "openai"

    def __init__(self, base: str, model: str, key: str = ""):
        self.base, self.model = base.rstrip("/"), model
        self.local = any(h in self.base for h in ("127.0.0.1", "localhost", "[::1]"))
        self._c = _client(headers={"Authorization": f"Bearer {key}"} if key else {})
        self._token_field = "max_tokens"  # noqa: S105

    async def stream(self, messages: list[dict], *, max_tokens: int, temperature: float, usage: Usage | None = None) -> AsyncIterator[str]:
        for attempt in range(2):
            body = {"model": self.model, "messages": messages, "stream": True, self._token_field: max_tokens}
            if self._token_field == "max_tokens":  # noqa: S105
                body["temperature"] = temperature
            try:
                async with self._c.stream("POST", f"{self.base}/chat/completions", json=body) as r:
                    if r.status_code == 400 and attempt == 0 and b"max_completion_tokens" in await r.aread():
                        self._token_field = "max_completion_tokens"  # noqa: S105  (newer OpenAI models)
                        continue
                    await _fail(r, "The answering service")
                    async for line in r.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        d = json.loads(data)
                        if d.get("error"):
                            raise ModelError(f"The answering service: {str(d['error'])[:200]}")
                        if (u := d.get("usage")) and usage:
                            usage.prompt_tokens, usage.answer_tokens = u.get("prompt_tokens") or 0, u.get("completion_tokens") or 0
                        for ch in d.get("choices") or []:
                            if text := (ch.get("delta") or {}).get("content"):
                                yield text
                return
            except httpx.ConnectError as e:
                raise ModelError(f"Cannot reach the answering service at {self.base}. Check the internet connection or the address.") from e
            except httpx.TimeoutException as e:
                raise ModelError("The answering service took too long.") from e

    async def check(self) -> dict:
        try:
            r = await self._c.get(f"{self.base}/models", timeout=10)
        except httpx.HTTPError as e:
            raise ModelError(f"Cannot reach the answering service at {self.base}.") from e
        if r.status_code in (401, 403):
            raise ModelError("The API key was not accepted.")
        names = [m.get("id", "") for m in r.json().get("data", [])] if r.status_code == 200 else []
        return {"models": [n.removeprefix("models/") for n in names]}

    async def aclose(self) -> None:
        await self._c.aclose()


class Anthropic:
    kind = "anthropic"
    local = False
    base = "https://api.anthropic.com/v1"

    def __init__(self, model: str, key: str, base: str = ""):
        self.model = model
        self.base = (base or self.base).rstrip("/")
        self._c = _client(headers={"x-api-key": key, "anthropic-version": "2023-06-01"})

    async def stream(self, messages: list[dict], *, max_tokens: int, temperature: float, usage: Usage | None = None) -> AsyncIterator[str]:
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        body = {"model": self.model, "max_tokens": max_tokens, "stream": True, "messages": [m for m in messages if m["role"] != "system"],
                "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]}
        try:
            async with self._c.stream("POST", f"{self.base}/messages", json=body) as r:
                await _fail(r, "Claude")
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    d = json.loads(line[5:])
                    if d.get("type") == "error":
                        raise ModelError(f"Claude: {d['error'].get('message', '')[:200]}")
                    if d.get("type") == "content_block_delta" and (text := d["delta"].get("text")):
                        yield text
                    if usage and (u := d.get("usage") or d.get("message", {}).get("usage")):
                        usage.prompt_tokens = (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0) or usage.prompt_tokens
                        usage.cached_tokens = u.get("cache_read_input_tokens") or usage.cached_tokens
                        usage.answer_tokens = u.get("output_tokens") or usage.answer_tokens
        except httpx.ConnectError as e:
            raise ModelError("Cannot reach Claude. Check the internet connection.") from e
        except httpx.TimeoutException as e:
            raise ModelError("Claude took too long to answer.") from e

    async def check(self) -> dict:
        try:
            r = await self._c.get(f"{self.base}/models", params={"limit": 100}, timeout=10)
        except httpx.HTTPError as e:
            raise ModelError("Cannot reach Claude. Check the internet connection.") from e
        await _fail(r, "Claude")
        return {"models": [m["id"] for m in r.json().get("data", [])]}

    async def aclose(self) -> None:
        await self._c.aclose()


class WithFallback:
    """Tries the first model; if it cannot start answering, the second one takes over."""

    def __init__(self, first: Provider, second: Provider | None):
        self.first, self.second = first, second
        self.kind, self.model, self.local = first.kind, first.model, first.local
        self.used = first.model

    async def stream(self, messages: list[dict], *, max_tokens: int, temperature: float, usage: Usage | None = None) -> AsyncIterator[str]:
        started = False
        try:
            self.used = self.first.model
            async for t in self.first.stream(messages, max_tokens=max_tokens, temperature=temperature, usage=usage):
                started = True
                yield t
            return
        except (ModelError, httpx.HTTPError) as e:
            if started or self.second is None:
                raise
            log.warning("%s could not answer (%s); using %s", self.first.model, e, self.second.model)
        self.used = self.second.model
        async for t in self.second.stream(messages, max_tokens=max_tokens, temperature=temperature, usage=usage):
            yield t

    async def prime(self, messages: list[dict]) -> None:
        if hasattr(self.first, "prime"):
            await self.first.prime(messages)

    async def check(self) -> dict:
        return await self.first.check()

    async def aclose(self) -> None:
        await self.first.aclose()
        if self.second:
            await self.second.aclose()
