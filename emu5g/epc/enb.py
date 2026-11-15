"""4G LTE eNodeB (eNB) Network Function Entity (TS 36.300 / TS 36.413 / TS 36.423).

Task T7.1:
- Binds to IP loopback 127.0.0.20.
- Interfaces:
  - S1-MME: TCP 36412 (S1AP towards MME)
  - S1-U: UDP 2152 (GTPv1-U towards SGW)
  - X2: TCP 36422 (X2AP towards peer eNB)
  - Uu: TCP 36401 (Uu radio link towards Air simulation)
"""

import asyncio
import logging
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


class _EnbUdpProtocol(asyncio.DatagramProtocol):
    def __init__(self, node: "EnbNode") -> None:
        self.node = node

    def datagram_received(self, data: bytes, addr: Tuple[str, int]) -> None:
        self.node.on_udp_datagram(data, addr)


class EnbNode:
    """4G E-UTRAN Node B (eNB) entity."""

    DEFAULT_IP = "127.0.0.20"

    def __init__(
        self,
        ip: str = DEFAULT_IP,
        s1ap_port: int = 36412,
        s1u_port: int = 2152,
        x2ap_port: int = 36422,
        uu_port: int = 36401,
        enb_id: int = 1,
        mcc: str = "001",
        mnc: str = "01",
        tac: int = 1,
    ) -> None:
        self.ip = ip
        self.s1ap_port = s1ap_port
        self.s1u_port = s1u_port
        self.x2ap_port = x2ap_port
        self.uu_port = uu_port
        self.enb_id = enb_id
        self.mcc = mcc
        self.mnc = mnc
        self.tac = tac

        self._s1ap_server: Optional[asyncio.Server] = None
        self._x2ap_server: Optional[asyncio.Server] = None
        self._uu_server: Optional[asyncio.Server] = None
        self._s1u_transport: Optional[asyncio.DatagramTransport] = None
        self.is_running: bool = False
        self.active_connections: List[asyncio.StreamWriter] = []

    async def start(self) -> None:
        """Start listening on eNB interfaces."""
        if self.is_running:
            return

        loop = asyncio.get_running_loop()

        # 1. S1-MME TCP Server (or client listener)
        self._s1ap_server = await asyncio.start_server(
            self._handle_s1ap_conn, host=self.ip, port=self.s1ap_port
        )

        # 2. X2AP TCP Server
        self._x2ap_server = await asyncio.start_server(
            self._handle_x2ap_conn, host=self.ip, port=self.x2ap_port
        )

        # 3. Uu TCP Server
        self._uu_server = await asyncio.start_server(
            self._handle_uu_conn, host=self.ip, port=self.uu_port
        )

        # 4. S1-U UDP Endpoint
        t, _ = await loop.create_datagram_endpoint(
            lambda: _EnbUdpProtocol(self),
            local_addr=(self.ip, self.s1u_port),
        )
        self._s1u_transport = t
        self.is_running = True
        logger.info(f"eNB#{self.enb_id} started on {self.ip} (S1AP:{self.s1ap_port}, S1-U:{self.s1u_port}, X2:{self.x2ap_port}, Uu:{self.uu_port})")

    async def stop(self) -> None:
        """Gracefully stop eNB servers."""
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

        if self._x2ap_server:
            self._x2ap_server.close()
            await self._x2ap_server.wait_closed()
            self._x2ap_server = None

        if self._uu_server:
            self._uu_server.close()
            await self._uu_server.wait_closed()
            self._uu_server = None

        if self._s1u_transport:
            self._s1u_transport.close()
            self._s1u_transport = None

        logger.info(f"eNB#{self.enb_id} stopped")

    async def _handle_s1ap_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.active_connections.append(writer)

    async def _handle_x2ap_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.active_connections.append(writer)

    async def _handle_uu_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.active_connections.append(writer)

    def on_udp_datagram(self, data: bytes, addr: Tuple[str, int]) -> None:
        pass
