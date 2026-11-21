"""4G LTE / VoLTE Proxy-Call Session Control Function (P-CSCF) Entity (RFC 3261 / TS 23.228 / TS 29.214).

Task T7.1:
- Binds to IP loopback 127.0.0.26.
- Interfaces:
  - SIP: UDP 5060 & TCP 5060 (Session Initiation Protocol towards UE)
  - Rx / Cx: TCP 3868 (Diameter Rx towards PCRF / Cx towards HSS)
"""

import asyncio
import logging
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


class _PcscfUdpProtocol(asyncio.DatagramProtocol):
    def __init__(self, node: "PcscfNode") -> None:
        self.node = node

    def datagram_received(self, data: bytes, addr: Tuple[str, int]) -> None:
        self.node.on_udp_datagram(data, addr)


class PcscfNode:
    """4G VoLTE P-CSCF / S-CSCF entity."""

    DEFAULT_IP = "127.0.0.26"

    def __init__(
        self,
        ip: str = DEFAULT_IP,
        sip_udp_port: int = 5060,
        sip_tcp_port: int = 5060,
        rx_port: int = 3868,
        pcscf_id: int = 1,
    ) -> None:
        self.ip = ip
        self.sip_udp_port = sip_udp_port
        self.sip_tcp_port = sip_tcp_port
        self.rx_port = rx_port
        self.pcscf_id = pcscf_id

        self._sip_tcp_server: Optional[asyncio.Server] = None
        self._rx_server: Optional[asyncio.Server] = None
        self._sip_udp_transport: Optional[asyncio.DatagramTransport] = None
        self.is_running: bool = False
        self.active_connections: List[asyncio.StreamWriter] = []
        self._client_tasks: set[asyncio.Task] = set()

    async def start(self) -> None:
        """Start listening on P-CSCF interfaces."""
        if self.is_running:
            return

        loop = asyncio.get_running_loop()

        # 1. SIP TCP Server
        self._sip_tcp_server = await asyncio.start_server(
            self._handle_sip_conn, host=self.ip, port=self.sip_tcp_port
        )

        # 2. Rx Diameter TCP Server
        self._rx_server = await asyncio.start_server(
            self._handle_rx_conn, host=self.ip, port=self.rx_port
        )

        # 3. SIP UDP Endpoint
        t_sip, _ = await loop.create_datagram_endpoint(
            lambda: _PcscfUdpProtocol(self),
            local_addr=(self.ip, self.sip_udp_port),
        )
        self._sip_udp_transport = t_sip
        self.is_running = True
        logger.info(f"P-CSCF#{self.pcscf_id} started on {self.ip} (SIP UDP:{self.sip_udp_port}, SIP TCP:{self.sip_tcp_port}, Rx:{self.rx_port})")

    async def stop(self) -> None:
        """Gracefully stop P-CSCF servers and transports."""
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
                logger.warning(f"P-CSCF#{self.pcscf_id}: active connection wait_closed timed out")
            except Exception as e:
                logger.warning(f"P-CSCF#{self.pcscf_id}: active connection close error: {e}")
        self.active_connections.clear()

        if self._sip_tcp_server:
            self._sip_tcp_server.close()
            try:
                await asyncio.wait_for(self._sip_tcp_server.wait_closed(), timeout=0.5)
            except asyncio.TimeoutError:
                logger.warning(f"P-CSCF#{self.pcscf_id}: sip tcp server wait_closed timed out")
            except Exception as e:
                logger.warning(f"P-CSCF#{self.pcscf_id}: sip tcp server wait_closed error: {e}")
            self._sip_tcp_server = None

        if self._rx_server:
            self._rx_server.close()
            try:
                await asyncio.wait_for(self._rx_server.wait_closed(), timeout=0.5)
            except asyncio.TimeoutError:
                logger.warning(f"P-CSCF#{self.pcscf_id}: rx server wait_closed timed out")
            except Exception as e:
                logger.warning(f"P-CSCF#{self.pcscf_id}: rx server wait_closed error: {e}")
            self._rx_server = None

        if self._sip_udp_transport:
            self._sip_udp_transport.close()
            self._sip_udp_transport = None
        await asyncio.sleep(0.05)

        logger.info(f"P-CSCF#{self.pcscf_id} stopped")

    async def _handle_sip_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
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

    async def _handle_rx_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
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

    def on_udp_datagram(self, data: bytes, addr: Tuple[str, int]) -> None:
        pass
