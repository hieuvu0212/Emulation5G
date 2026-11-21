"""4G LTE Packet Data Network Gateway (PGW) Network Function (TS 23.401 / TS 29.274 / TS 29.212).

Task T7.1:
- Binds to IP loopback 127.0.0.23.
- Interfaces:
  - S5/S8-C: UDP 2123 (GTPv2-C towards SGW)
  - S5/S8-U: UDP 2152 (GTPv1-U user plane towards SGW)
  - Gx: TCP 3868 (Diameter Gx towards PCRF)
"""

import asyncio
import logging
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


class _PgwUdpProtocol(asyncio.DatagramProtocol):
    def __init__(self, node: "PgwNode", iface: str) -> None:
        self.node = node
        self.iface = iface

    def datagram_received(self, data: bytes, addr: Tuple[str, int]) -> None:
        self.node.on_udp_datagram(self.iface, data, addr)


class PgwNode:
    """4G Packet Data Network Gateway (PGW)."""

    DEFAULT_IP = "127.0.0.23"

    def __init__(
        self,
        ip: str = DEFAULT_IP,
        s5c_port: int = 2123,
        s5u_port: int = 2152,
        gx_port: int = 3868,
        pgw_id: int = 1,
    ) -> None:
        self.ip = ip
        self.s5c_port = s5c_port
        self.s5u_port = s5u_port
        self.gx_port = gx_port
        self.pgw_id = pgw_id

        self._s5c_transport: Optional[asyncio.DatagramTransport] = None
        self._s5u_transport: Optional[asyncio.DatagramTransport] = None
        self._gx_server: Optional[asyncio.Server] = None
        self.is_running: bool = False
        self.active_connections: List[asyncio.StreamWriter] = []
        self._client_tasks: set[asyncio.Task] = set()

    async def start(self) -> None:
        """Start listening on PGW interfaces."""
        if self.is_running:
            return

        loop = asyncio.get_running_loop()

        # 1. S5-C GTPv2-C Endpoint
        t5c, _ = await loop.create_datagram_endpoint(
            lambda: _PgwUdpProtocol(self, "S5-C"),
            local_addr=(self.ip, self.s5c_port),
        )
        self._s5c_transport = t5c

        # 2. S5-U GTPv1-U Endpoint
        t5u, _ = await loop.create_datagram_endpoint(
            lambda: _PgwUdpProtocol(self, "S5-U"),
            local_addr=(self.ip, self.s5u_port),
        )
        self._s5u_transport = t5u

        # 3. Gx TCP Server
        self._gx_server = await asyncio.start_server(
            self._handle_gx_conn, host=self.ip, port=self.gx_port
        )
        self.is_running = True
        logger.info(f"PGW#{self.pgw_id} started on {self.ip} (S5-C:{self.s5c_port}, S5-U:{self.s5u_port}, Gx:{self.gx_port})")

    async def stop(self) -> None:
        """Gracefully stop PGW servers and transports."""
        self.is_running = False

        for t in list(self._client_tasks):
            if not t.done():
                t.cancel()
        if self._client_tasks:
            await asyncio.gather(*self._client_tasks, return_exceptions=True)
            self._client_tasks.clear()

        for w in list(self.active_connections):
            try:
                w.close()
                await asyncio.wait_for(w.wait_closed(), timeout=0.2)
            except asyncio.TimeoutError:
                logger.warning(f"PGW#{self.pgw_id}: active connection wait_closed timed out")
            except Exception as e:
                logger.warning(f"PGW#{self.pgw_id}: active connection close error: {e}")
        self.active_connections.clear()

        if self._gx_server:
            self._gx_server.close()
            try:
                await asyncio.wait_for(self._gx_server.wait_closed(), timeout=0.5)
            except asyncio.TimeoutError:
                logger.warning(f"PGW#{self.pgw_id}: gx server wait_closed timed out")
            except Exception as e:
                logger.warning(f"PGW#{self.pgw_id}: gx server wait_closed error: {e}")
            self._gx_server = None

        if self._s5c_transport:
            self._s5c_transport.close()
            self._s5c_transport = None

        if self._s5u_transport:
            self._s5u_transport.close()
            self._s5u_transport = None
        await asyncio.sleep(0.05)

        logger.info(f"PGW#{self.pgw_id} stopped")

    async def _handle_gx_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        cur_task = asyncio.current_task()
        if cur_task:
            self._client_tasks.add(cur_task)
        self.active_connections.append(writer)
        try:
            while self.is_running:
                data = await reader.read(4096)
                if not data:
                    break
        except Exception:
            pass
        finally:
            if cur_task:
                self._client_tasks.discard(cur_task)
            try:
                writer.close()
                await asyncio.wait_for(writer.wait_closed(), timeout=0.2)
            except Exception:
                pass
            if writer in self.active_connections:
                self.active_connections.remove(writer)

    def on_udp_datagram(self, iface: str, data: bytes, addr: Tuple[str, int]) -> None:
        pass
