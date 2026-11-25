"""Shared async process runner registering OS signals before server startup."""

import asyncio
import logging
import signal
from typing import Any, Awaitable, Callable, Optional, Sequence


async def run_until_signal(
    server: Any,
    extra_start: Optional[Callable[[], Awaitable[None]]] = None,
    extra_stop: Optional[Callable[[], Awaitable[None]]] = None,
    logger: Optional[logging.Logger] = None,
    startup_msg: Optional[str] = None,
) -> None:
    """Register signal handlers before starting, then run until interrupted."""
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    def _on_signal(*_args: Any) -> None:
        loop.call_soon_threadsafe(stop_event.set)

    signals: Sequence[Optional[int]] = (
        signal.SIGINT,
        signal.SIGTERM,
        getattr(signal, "SIGBREAK", None),
    )
    for sig in signals:
        if sig is not None:
            try:
                signal.signal(sig, _on_signal)
            except Exception:
                pass

    if extra_start is not None:
        await extra_start()
    await server.start()
    if logger is not None and startup_msg:
        logger.info(startup_msg)

    try:
        while not stop_event.is_set():
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=0.2)
            except asyncio.TimeoutError:
                pass
    except asyncio.CancelledError:
        pass
    finally:
        try:
            await server.stop()
        finally:
            if extra_stop is not None:
                await extra_stop()
