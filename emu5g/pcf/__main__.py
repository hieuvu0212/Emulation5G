"""PCF entry point for standalone execution."""

import asyncio
import logging

from emu5g.common.runner import run_until_signal
from emu5g.pcf.sbi import PcfServer

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("emu5g.pcf")


async def main() -> None:
    server = PcfServer()
    await run_until_signal(
        server,
        logger=logger,
        startup_msg="PCF running...",
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
