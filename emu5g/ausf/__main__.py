"""AUSF executable entry point."""

import asyncio
import logging
from emu5g.ausf.ue_auth import AusfServer

logging.basicConfig(level=logging.INFO)


async def main() -> None:
    server = AusfServer()
    await server.start()
    try:
        while True:
            await asyncio.sleep(3600)
    except asyncio.CancelledError:
        pass
    finally:
        await server.stop()


if __name__ == "__main__":
    asyncio.run(main())
