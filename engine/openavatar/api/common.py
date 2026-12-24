"""Small helpers that every program's routes need. Nothing heavy is loaded here: the Animator runs without speech and language models."""

from __future__ import annotations

import json
from typing import Any

from fastapi import HTTPException, Request

MB = 1024 * 1024


async def body(request: Request) -> dict[str, Any]:
    raw = await request.body()
    if len(raw) > 2 * MB:
        raise HTTPException(413, "Too much data.")
    try:
        d = json.loads(raw or b"{}")
    except ValueError as e:
        raise HTTPException(400, "The request is not valid JSON.") from e
    if not isinstance(d, dict):
        raise HTTPException(400, "The request is not valid.")
    return d


async def raw_body(request: Request, limit: int) -> bytes:
    """A file that is sent as it is."""
    out = bytearray()
    async for part in request.stream():
        out += part
        if len(out) > limit:
            raise HTTPException(413, f"This file is larger than {limit // MB} MB.")
    return bytes(out)


def need(x, what: str = "This item"):
    if not x:
        raise HTTPException(404, f"{what} no longer exists.")
    return x
