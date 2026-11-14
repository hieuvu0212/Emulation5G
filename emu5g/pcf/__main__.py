"""PCF entry point for standalone execution."""

import asyncio
import logging

from emu5g.pcf.sbi import PcfServer

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("emu5g.pcf")


async def main() -> None:
    server = PcfServer()
    await server.start()
    logger.info("PCF running...")
    try:
        while True:
            await asyncio.sleep(3600)
    except asyncio.CancelledError:
        pass
    finally:
        await server.stop()


if __name__ == "__main__":
    asyncio.run(main())
