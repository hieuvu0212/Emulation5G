"""Shared async virtual-clock wait helper for integration tests."""

from __future__ import annotations

import asyncio
from typing import Any, Callable


async def wait_until(
    predicate: Callable[[], bool],
    clock: Any = None,
    step_ms: int = 10,
    timeout_ms: int = 3000,
    sleep_s: float = 0.008,
) -> bool:
    """Poll predicate while advancing virtual clock up to timeout_ms."""
    steps = max(1, int(timeout_ms // max(1, step_ms)))
    for _ in range(steps):
        if predicate():
            return True
        await asyncio.sleep(sleep_s)
        if clock is not None and hasattr(clock, "advance_by"):
            clock.advance_by(step_ms)
    return bool(predicate())
