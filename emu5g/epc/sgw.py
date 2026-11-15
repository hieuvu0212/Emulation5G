"""4G LTE Serving Gateway (SGW) Network Function (TS 23.401 / TS 29.274 / TS 29.281).

Task T7.1:
- Binds to IP loopback 127.0.0.22.
- Interfaces:
  - S11: UDP 2123 (GTPv2-C towards MME)
  - S1-U / S5-U: UDP 2152 (GTPv1-U user plane towards eNodeB / PGW)
"""

import asyncio
import logging
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


class _SgwUdpProtocol(asyncio.DatagramProtocol):
    def __init__(self, node: "SgwNode", iface: str) -> None:
        self.node = node
        self.iface = iface

    def datagram_received(self, data: bytes, addr: Tuple[str, int]) -> None:
        self.node.on_udp_datagram(self.iface, data, addr)


class SgwNode:
    """4G Serving Gateway (SGW)."""

    DEFAULT_IP = "127.0.0.22"

    def __init__(
        self,
        ip: str = DEFAULT_IP,
        s11_port: int = 2123,
        s1u_port: int = 2152,
        sgw_id: int = 1,
    ) -> None:
        self.ip = ip
        self.s11_port = s11_port
        self.s1u_port = s1u_port
        self.sgw_id = sgw_id

        self._s11_transport: Optional[asyncio.DatagramTransport] = None
        self._s1u_transport: Optional[asyncio.DatagramTransport] = None
        self.is_running: bool = False

    async def start(self) -> None:
        """Start listening on SGW interfaces."""
        if self.is_running:
            return

        loop = asyncio.get_running_loop()

        # 1. S11 GTPv2-C Endpoint
        t11, _ = await loop.create_datagram_endpoint(
            lambda: _SgwUdpProtocol(self, "S11"),
            local_addr=(self.ip, self.s11_port),
        )
        self._s11_transport = t11

        # 2. S1-U GTPv1-U Endpoint
        t1u, _ = await loop.create_datagram_endpoint(
            lambda: _SgwUdpProtocol(self, "S1-U"),
            local_addr=(self.ip, self.s1u_port),
        )
        self._s1u_transport = t1u
        self.is_running = True
        logger.info(f"SGW#{self.sgw_id} started on {self.ip} (S11:{self.s11_port}, S1-U:{self.s1u_port})")

    async def stop(self) -> None:
        """Gracefully stop SGW transports."""
        self.is_running = False

        if self._s11_transport:
            self._s11_transport.close()
            self._s11_transport = None

        if self._s1u_transport:
            self._s1u_transport.close()
            self._s1u_transport = None

        logger.info(f"SGW#{self.sgw_id} stopped")

    def on_udp_datagram(self, iface: str, data: bytes, addr: Tuple[str, int]) -> None:
        pass
