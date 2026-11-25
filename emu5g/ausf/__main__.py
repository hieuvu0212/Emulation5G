"""AUSF executable entry point."""

import asyncio
import logging

from emu5g.ausf.ue_auth import AusfServer
from emu5g.common.runner import run_until_signal

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("emu5g.ausf")


async def main() -> None:
    server = AusfServer()
    await run_until_signal(
        server,
        logger=logger,
        startup_msg="AUSF running...",
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
