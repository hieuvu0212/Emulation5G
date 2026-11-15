"""4G LTE Mobility Management Entity (MME) Network Function (TS 23.401 / TS 36.413 / TS 29.274).

Task T7.1:
- Binds to IP loopback 127.0.0.21.
- Interfaces:
  - S1-MME: TCP 36412 (S1AP server towards eNodeBs)
  - S11: UDP 2123 (GTPv2-C towards SGW)
  - S6a: TCP 3868 (Diameter S6a towards HSS)
"""

import asyncio
import logging
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


class _MmeUdpProtocol(asyncio.DatagramProtocol):
    def __init__(self, node: "MmeNode") -> None:
        self.node = node

    def datagram_received(self, data: bytes, addr: Tuple[str, int]) -> None:
        self.node.on_udp_datagram(data, addr)


class MmeNode:
    """4G Mobility Management Entity (MME)."""

    DEFAULT_IP = "127.0.0.21"

    def __init__(
        self,
        ip: str = DEFAULT_IP,
        s1ap_port: int = 36412,
        s11_port: int = 2123,
        s6a_port: int = 3868,
        mme_id: int = 1,
        mme_group_id: int = 1,
        mme_code: int = 1,
    ) -> None:
        self.ip = ip
        self.s1ap_port = s1ap_port
        self.s11_port = s11_port
        self.s6a_port = s6a_port
        self.mme_id = mme_id
        self.mme_group_id = mme_group_id
        self.mme_code = mme_code

        self._s1ap_server: Optional[asyncio.Server] = None
        self._s6a_server: Optional[asyncio.Server] = None
        self._s11_transport: Optional[asyncio.DatagramTransport] = None
        self.is_running: bool = False
        self.active_connections: List[asyncio.StreamWriter] = []

    async def start(self) -> None:
        """Start listening on MME interfaces."""
        if self.is_running:
            return

        loop = asyncio.get_running_loop()

        # 1. S1AP TCP Server
        self._s1ap_server = await asyncio.start_server(
            self._handle_s1ap_conn, host=self.ip, port=self.s1ap_port
        )

        # 2. S6a TCP Server (for test/local diameter)
        self._s6a_server = await asyncio.start_server(
            self._handle_s6a_conn, host=self.ip, port=self.s6a_port
        )

        # 3. S11 GTPv2-C UDP Endpoint
        t, _ = await loop.create_datagram_endpoint(
            lambda: _MmeUdpProtocol(self),
            local_addr=(self.ip, self.s11_port),
        )
        self._s11_transport = t
        self.is_running = True
        logger.info(f"MME#{self.mme_id} started on {self.ip} (S1AP:{self.s1ap_port}, S11:{self.s11_port}, S6a:{self.s6a_port})")

    async def stop(self) -> None:
        """Gracefully stop MME servers."""
        self.is_running = False

        for w in self.active_connections:
            try:
                w.close()
                await w.wait_closed()
            except Exception:
                pass
        self.active_connections.clear()

        if self._s1ap_server:
            self._s1ap_server.close()
            await self._s1ap_server.wait_closed()
            self._s1ap_server = None

        if self._s6a_server:
            self._s6a_server.close()
            await self._s6a_server.wait_closed()
            self._s6a_server = None

        if self._s11_transport:
            self._s11_transport.close()
            self._s11_transport = None

        logger.info(f"MME#{self.mme_id} stopped")

    async def _handle_s1ap_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.active_connections.append(writer)

    async def _handle_s6a_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.active_connections.append(writer)

    def on_udp_datagram(self, data: bytes, addr: Tuple[str, int]) -> None:
        pass
