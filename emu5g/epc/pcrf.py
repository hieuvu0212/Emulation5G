"""4G LTE Policy and Charging Rules Function (PCRF) Network Function (TS 23.203 / TS 29.212 / TS 29.214).

Task T7.1:
- Binds to IP loopback 127.0.0.25.
- Interfaces:
  - Gx: TCP 3868 (Diameter Gx towards PGW)
  - Rx: TCP 3869 (Diameter Rx towards P-CSCF)
"""

import asyncio
import logging
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


class PcrfNode:
    """4G Policy and Charging Rules Function (PCRF)."""

    DEFAULT_IP = "127.0.0.25"

    def __init__(
        self,
        ip: str = DEFAULT_IP,
        gx_port: int = 3868,
        rx_port: int = 3869,
        pcrf_id: int = 1,
    ) -> None:
        self.ip = ip
        self.gx_port = gx_port
        self.rx_port = rx_port
        self.pcrf_id = pcrf_id

        self._gx_server: Optional[asyncio.Server] = None
        self._rx_server: Optional[asyncio.Server] = None
        self.is_running: bool = False
        self.active_connections: List[asyncio.StreamWriter] = []
        self._client_tasks: set[asyncio.Task] = set()

    async def start(self) -> None:
        """Start listening on PCRF Diameter interfaces."""
        if self.is_running:
            return

        self._gx_server = await asyncio.start_server(
            self._handle_gx_conn, host=self.ip, port=self.gx_port
        )
        self._rx_server = await asyncio.start_server(
            self._handle_rx_conn, host=self.ip, port=self.rx_port
        )
        self.is_running = True
        logger.info(f"PCRF#{self.pcrf_id} started on {self.ip} (Gx:{self.gx_port}, Rx:{self.rx_port})")

    async def stop(self) -> None:
        """Gracefully stop PCRF servers."""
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
                logger.warning(f"PCRF#{self.pcrf_id}: active connection wait_closed timed out")
            except Exception as e:
                logger.warning(f"PCRF#{self.pcrf_id}: active connection close error: {e}")
        self.active_connections.clear()

        if self._gx_server:
            self._gx_server.close()
            try:
                await asyncio.wait_for(self._gx_server.wait_closed(), timeout=0.5)
            except asyncio.TimeoutError:
                logger.warning(f"PCRF#{self.pcrf_id}: gx server wait_closed timed out")
            except Exception as e:
                logger.warning(f"PCRF#{self.pcrf_id}: gx server wait_closed error: {e}")
            self._gx_server = None

        if self._rx_server:
            self._rx_server.close()
            try:
                await asyncio.wait_for(self._rx_server.wait_closed(), timeout=0.5)
            except asyncio.TimeoutError:
                logger.warning(f"PCRF#{self.pcrf_id}: rx server wait_closed timed out")
            except Exception as e:
                logger.warning(f"PCRF#{self.pcrf_id}: rx server wait_closed error: {e}")
            self._rx_server = None
        await asyncio.sleep(0.05)

        logger.info(f"PCRF#{self.pcrf_id} stopped")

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
