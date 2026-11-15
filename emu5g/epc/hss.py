"""4G LTE Home Subscriber Server (HSS) Network Function (TS 23.401 / TS 29.272 / TS 29.228).

Task T7.1:
- Binds to IP loopback 127.0.0.24.
- Interfaces:
  - S6a / Cx: TCP 3868 (Diameter S6a towards MME, Diameter Cx towards IMS CSCF)
"""

import asyncio
import logging
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


class HssNode:
    """4G Home Subscriber Server (HSS)."""

    DEFAULT_IP = "127.0.0.24"

    def __init__(
        self,
        ip: str = DEFAULT_IP,
        s6a_port: int = 3868,
        hss_id: int = 1,
    ) -> None:
        self.ip = ip
        self.s6a_port = s6a_port
        self.hss_id = hss_id

        self._diameter_server: Optional[asyncio.Server] = None
        self.is_running: bool = False
        self.active_connections: List[asyncio.StreamWriter] = []

    async def start(self) -> None:
        """Start listening on HSS Diameter interface."""
        if self.is_running:
            return

        self._diameter_server = await asyncio.start_server(
            self._handle_diameter_conn, host=self.ip, port=self.s6a_port
        )
        self.is_running = True
        logger.info(f"HSS#{self.hss_id} started on {self.ip}:{self.s6a_port}")

    async def stop(self) -> None:
        """Gracefully stop HSS server."""
        self.is_running = False

        for w in self.active_connections:
            try:
                w.close()
                await w.wait_closed()
            except Exception:
                pass
        self.active_connections.clear()

        if self._diameter_server:
            self._diameter_server.close()
            await self._diameter_server.wait_closed()
            self._diameter_server = None

        logger.info(f"HSS#{self.hss_id} stopped")

    async def _handle_diameter_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.active_connections.append(writer)
