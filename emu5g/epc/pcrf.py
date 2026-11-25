"""4G LTE Policy and Charging Rules Function (PCRF) Network Function (TS 23.203 / TS 29.212 / TS 29.214).

Handles:
- Diameter Rx TCP server (connected from P-CSCF)
- Diameter Gx TCP client (towards PGW for bearer QoS installation)
"""

import asyncio
import logging
import time
from typing import Any, Dict, List, Optional, Tuple

from emu5g.epc.diameter import (
    APP_GX,
    APP_RX,
    CMD_AA,
    CMD_RE_AUTH,
    CMD_SESSION_TERMINATION,
    DIAMETER_SUCCESS,
    build_gx_rar,
    build_gx_rar_remove,
    build_rx_aaa,
    build_rx_sta,
    decode_diameter_msg,
    decode_rx_aar,
)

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
        pgw_ip: str = "127.0.0.23",
        pgw_gx_port: int = 3868,
        trace_callback: Optional[Any] = None,
        local_clock: Optional[Any] = None,
    ) -> None:
        self.ip = ip
        self.gx_port = gx_port
        self.rx_port = rx_port
        self.pcrf_id = pcrf_id
        self.pgw_ip = pgw_ip
        self.pgw_gx_port = pgw_gx_port
        self.trace_callback = trace_callback
        self.local_clock = local_clock

        self._gx_server: Optional[asyncio.Server] = None
        self._rx_server: Optional[asyncio.Server] = None
        self.is_running: bool = False
        self.active_connections: List[asyncio.StreamWriter] = []
        self._client_tasks: set[asyncio.Task] = set()

    async def start(self) -> None:
        """Start listening on PCRF Diameter interfaces."""
        if self.is_running:
            return

        if self.gx_port is not None:
            self._gx_server = await asyncio.start_server(
                self._handle_gx_conn, host=self.ip, port=self.gx_port
            )
            if self.gx_port == 0 and self._gx_server.sockets:
                self.gx_port = self._gx_server.sockets[0].getsockname()[1]

        if self.rx_port is not None:
            self._rx_server = await asyncio.start_server(
                self._handle_rx_conn, host=self.ip, port=self.rx_port
            )
            if self.rx_port == 0 and self._rx_server.sockets:
                self.rx_port = self._rx_server.sockets[0].getsockname()[1]

        self.is_running = True
        logger.info(f"PCRF#{self.pcrf_id} started on {self.ip} (Gx:{self.gx_port}, Rx:{self.rx_port}, PGW Gx target:{self.pgw_ip}:{self.pgw_gx_port})")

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
                pass
            except Exception as e:
                logger.warning(f"PCRF#{self.pcrf_id}: active connection close error: {e}")
        self.active_connections.clear()

        if self._gx_server:
            self._gx_server.close()
            try:
                await asyncio.wait_for(self._gx_server.wait_closed(), timeout=0.5)
            except Exception:
                pass
            self._gx_server = None

        if self._rx_server:
            self._rx_server.close()
            try:
                await asyncio.wait_for(self._rx_server.wait_closed(), timeout=0.5)
            except Exception:
                pass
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

    def _emit_trace(self, src: str, dst: str, name: str, raw: bytes) -> None:
        if not self.trace_callback:
            return
        ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
        self.trace_callback({
            "proto": "diameter",
            "src": src,
            "dst": dst,
            "raw_hex": raw.hex(),
            "ts_sim_ms": ts,
            "name": name,
        })

    async def _handle_rx_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        cur_task = asyncio.current_task()
        if cur_task:
            self._client_tasks.add(cur_task)
        self.active_connections.append(writer)
        try:
            while self.is_running:
                hdr = await reader.read(4)
                if not hdr or len(hdr) < 4:
                    break
                msg_len = int.from_bytes(hdr[1:4], "big")
                rest = await reader.readexactly(msg_len - 4)
                full_pkt = hdr + rest

                hdr_info = decode_diameter_msg(full_pkt)
                if hdr_info.get("command_code") == CMD_SESSION_TERMINATION:
                    import socket as _sock
                    sess_id = "pcscf;1"
                    framed_ip = None
                    for a in hdr_info.get("avps", []):
                        if a["code"] == 263:
                            sess_id = a["data"].decode("utf-8", errors="ignore")
                        elif a["code"] == 8 and len(a["data"]) == 4:
                            framed_ip = _sock.inet_ntoa(a["data"])
                    sta = build_rx_sta(
                        session_id=sess_id,
                        result_code=DIAMETER_SUCCESS,
                        hbid=hdr_info.get("hop_by_hop_id", 12),
                        eeid=hdr_info.get("end_to_end_id", 22),
                    )
                    self._emit_trace("PCRF", "P-CSCF", "STA", sta)
                    writer.write(sta)
                    await writer.drain()
                    await self._trigger_gx_rar_remove(ue_ip=framed_ip, session_id=f"pgw;{sess_id}")
                else:
                    dec = decode_rx_aar(full_pkt)
                    sess_id = dec.get("session_id", "pcscf;1")
                    aaa = build_rx_aaa(
                        session_id=sess_id,
                        result_code=DIAMETER_SUCCESS,
                        hbid=dec.get("hop_by_hop_id", 10),
                        eeid=dec.get("end_to_end_id", 20),
                    )
                    self._emit_trace("PCRF", "P-CSCF", "AAA", aaa)
                    writer.write(aaa)
                    await writer.drain()

                    # Trigger Gx RAR towards PGW
                    await self._trigger_gx_rar(ue_ip=dec.get("framed_ip"), session_id=f"pgw;{sess_id}")
        except asyncio.IncompleteReadError:
            pass
        except Exception as e:
            logger.debug(f"PCRF Rx conn error: {e}")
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

    async def _trigger_gx_rar(self, ue_ip: Optional[str] = None, session_id: str = "pgw;1") -> None:
        """Connect to PGW over TCP Gx and send RAR (QCI 1, volte-voice)."""
        try:
            reader, writer = await asyncio.open_connection(self.pgw_ip, self.pgw_gx_port)
            rar = build_gx_rar(session_id=session_id, qci=1, rule_name="volte-voice", hbid=11, eeid=21, ue_ip=ue_ip)
            self._emit_trace("PCRF", "PGW", "RAR", rar)
            writer.write(rar)
            await writer.drain()

            hdr = await reader.read(4)
            if hdr and len(hdr) == 4:
                msg_len = int.from_bytes(hdr[1:4], "big")
                rest = await reader.readexactly(msg_len - 4)
                raa = hdr + rest

            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass
        except Exception as e:
            logger.error(f"PCRF error triggering Gx RAR to PGW: {e}")

    async def _trigger_gx_rar_remove(self, ue_ip: Optional[str] = None, session_id: str = "pgw;1") -> None:
        """Connect to PGW over TCP Gx and send RAR removing volte-voice rule."""
        try:
            reader, writer = await asyncio.open_connection(self.pgw_ip, self.pgw_gx_port)
            rar = build_gx_rar_remove(session_id=session_id, rule_name="volte-voice", hbid=13, eeid=23, ue_ip=ue_ip)
            self._emit_trace("PCRF", "PGW", "RAR", rar)
            writer.write(rar)
            await writer.drain()

            hdr = await reader.read(4)
            if hdr and len(hdr) == 4:
                msg_len = int.from_bytes(hdr[1:4], "big")
                rest = await reader.readexactly(msg_len - 4)
                _ = hdr + rest

            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass
        except Exception as e:
            logger.error(f"PCRF error triggering Gx RAR remove to PGW: {e}")
