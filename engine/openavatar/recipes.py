"""How an engine is made, in a form that can be compared: loading a model again costs seconds, so it is done only when something changed."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial


def same(a: Callable | None, b: Callable | None) -> bool:
    """True if both would make the same engine: the same call with the same arguments."""
    if isinstance(a, partial) and isinstance(b, partial):
        return (a.func, a.args, a.keywords) == (b.func, b.args, b.keywords)
    return a is b
