"""UDM executable entry point."""

import asyncio
import logging

from emu5g.common.runner import run_until_signal
from emu5g.udm.ueau import UdmServer

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("emu5g.udm")


async def main() -> None:
    server = UdmServer()
    await run_until_signal(
        server,
        logger=logger,
        startup_msg="UDM running...",
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
