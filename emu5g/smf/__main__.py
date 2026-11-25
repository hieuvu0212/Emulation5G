"""SMF entry point for standalone execution."""

import asyncio
import logging

from emu5g.common.runner import run_until_signal
from emu5g.smf.n4 import SmfN4Client
from emu5g.smf.sbi import SmfServer

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("emu5g.smf")


async def main() -> None:
    n4 = SmfN4Client()
    server = SmfServer(n4_client=n4)
    await run_until_signal(
        server,
        extra_start=n4.start,
        extra_stop=n4.stop,
        logger=logger,
        startup_msg="SMF running...",
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
