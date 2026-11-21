"""AMF executable entry point."""

import asyncio
import logging
import signal
import sys

from emu5g.amf.n2 import AmfN2Server

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("emu5g.amf")


async def main() -> None:
    server = AmfN2Server()
    await server.start()
    logger.info("AMF running. Press Ctrl+C to terminate.")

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
        await stop_event.wait()
    except asyncio.CancelledError:
        pass
    finally:
        await server.stop()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
