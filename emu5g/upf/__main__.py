"""UPF executable entry point."""

import asyncio
import logging
import sys

from emu5g.upf.n4 import UpfN4Server

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("emu5g.upf")


async def main() -> None:
    ip = "127.0.0.7"
    port = 8805
    if len(sys.argv) > 1:
        ip = sys.argv[1]
    if len(sys.argv) > 2:
        port = int(sys.argv[2])

    server = UpfN4Server(ip=ip, port=port)
    await server.start()
    logger.info("UPF running on %s:%d. Press Ctrl+C to terminate.", ip, port)
    try:
        while True:
            await asyncio.sleep(3600)
    except asyncio.CancelledError:
        pass
    finally:
        await server.stop()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
