"""AMF executable entry point."""

import asyncio
import logging

from emu5g.amf.n2 import AmfN2Server
from emu5g.common.runner import run_until_signal

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("emu5g.amf")


async def main() -> None:
    server = AmfN2Server()
    await run_until_signal(
        server,
        logger=logger,
        startup_msg="AMF running. Press Ctrl+C to terminate.",
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
