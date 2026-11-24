"""SMF entry point for standalone execution."""

import asyncio
import logging
import signal
import sys

from emu5g.smf.n4 import SmfN4Client
from emu5g.smf.sbi import SmfServer

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("emu5g.smf")


async def main() -> None:
    n4 = SmfN4Client()
    await n4.start()
    server = SmfServer(n4_client=n4)
    await server.start()
    logger.info("SMF running...")

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    def _on_signal(*_args) -> None:
        loop.call_soon_threadsafe(stop_event.set)

    for sig in (signal.SIGINT, signal.SIGTERM, getattr(signal, "SIGBREAK", None)):
        if sig is not None:
            try:
                signal.signal(sig, _on_signal)
            except Exception:
                pass

    try:
        while not stop_event.is_set():
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=0.2)
            except asyncio.TimeoutError:
                pass
    except asyncio.CancelledError:
        pass
    finally:
        await server.stop()
        await n4.stop()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
