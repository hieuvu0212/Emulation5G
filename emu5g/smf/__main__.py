"""SMF entry point for standalone execution."""

import asyncio
import logging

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
    try:
        while True:
            await asyncio.sleep(3600)
    except asyncio.CancelledError:
        pass
    finally:
        await server.stop()
        await n4.stop()


if __name__ == "__main__":
    asyncio.run(main())
