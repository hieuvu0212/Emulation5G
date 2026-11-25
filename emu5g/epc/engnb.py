"""5G NSA Secondary gNodeB (en-gNB / SgNB) Node for EN-DC Option 3x.

Operates over real TCP sockets (X2AP with MeNB) and real UDP sockets (GTP-U S1-U with SGW).
Routes downlink user plane data over the AirProcess medium to the Dual-Connectivity UE.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from emu5g.common.framing import async_read_frame, send_frame
from emu5g.epc.x2ap import (
    PROC_SGNB_ADDITION_PREPARATION,
    PROC_SGNB_RECONFIGURATION_COMPLETION,
    build_x2ap_sgnb_addition_request_ack,
    decode_x2ap_pdu,
)
from emu5g.radio.air import AirClient, LocalClock
from emu5g.rrc.nr_rrc_dcch import build_cg_config

logger = logging.getLogger(__name__)


class _EnGnbS1uProtocol(asyncio.DatagramProtocol):
    def __init__(self, node: "EnGnbNode") -> None:
        self.node = node

    def datagram_received(self, data: bytes, addr: Tuple[str, int]) -> None:
        self.node.on_s1u_datagram(data, addr)


class EnGnbNode:
    """5G NSA Secondary gNodeB (SgNB) for EN-DC Option 3x."""

    def __init__(
        self,
        ip: str = "127.0.0.2",
        x2_port: int = 0,
        s1u_port: int = 0,
        cell_id: int = 10,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        local_clock: Optional[LocalClock] = None,
        broadcast_interval_ms: int = 20,
        position: Tuple[float, float] = (0.0, 0.0),
    ) -> None:
        self.ip = ip
        self.x2_port = x2_port
        self.s1u_port = s1u_port
        self.cell_id = cell_id
        self.trace_callback = trace_callback
        self.local_clock = local_clock or LocalClock()
        self.broadcast_interval_ms = broadcast_interval_ms
        self.position = position

        self.is_running = False
        self._x2_server: Optional[asyncio.Server] = None
        self._s1u_transport: Optional[asyncio.DatagramTransport] = None
        self.air_client: Optional[AirClient] = None
        self._broadcast_timer: Optional[Any] = None

        self.active_connections: List[asyncio.StreamWriter] = []
        self._client_tasks: set[asyncio.Task] = set()

        self.sgnb_ue_x2ap_id = 2
        self.allocated_s1u_teid = 5001
        self.scg_active = False
        self.s_kgnb: Optional[bytes] = None
        self._active_ue_ids: List[str] = []
        self._teid_to_ue_id: Dict[int, str] = {}
        self.dl_packets_received: List[bytes] = []
        self.dl_packets_forwarded: int = 0

    async def start(self) -> None:
        """Start X2 TCP server and S1-U UDP listener."""
        self.is_running = True
        loop = asyncio.get_running_loop()

        self._x2_server = await asyncio.start_server(
            self._handle_x2_client, self.ip, self.x2_port
        )
        self.x2_port = self._x2_server.sockets[0].getsockname()[1]

        transport, _ = await loop.create_datagram_endpoint(
            lambda: _EnGnbS1uProtocol(self),
            local_addr=(self.ip, self.s1u_port),
        )
        self._s1u_transport = transport
        self.s1u_port = transport.get_extra_info("sockname")[1]
        logger.info(f"en-gNB#{self.cell_id} started on X2 TCP {self.ip}:{self.x2_port}, S1-U UDP {self.ip}:{self.s1u_port}")

    def setup_air(self, air_port: int, local_clock: Optional[LocalClock] = None) -> None:
        """Connect to AirProcess medium and broadcast NR SSB presence."""
        clock = local_clock or self.local_clock
        self.air_client = AirClient(
            entity_id=f"gnb{self.cell_id}",
            entity_type="gnb",
            air_port=air_port,
            pci=self.cell_id,
            position=self.position,
            local_clock=clock,
        )
        self.air_client.on_message_callback = self._handle_air_message
        self.air_client.connect()
        self._broadcast_nr_ssb()
        self._schedule_broadcast(clock)

    def _broadcast_nr_ssb(self) -> None:
        if not self.is_running or not self.air_client:
            return
        try:
            self.air_client.send({
                "msg_type": "BROADCAST",
                "rat": "NR",
                "pci": self.cell_id,
                "ssb_arfcn": 636666,
            })
        except Exception:
            pass

    def _schedule_broadcast(self, clock: Optional[Any]) -> None:
        if not clock or not hasattr(clock, "call_later") or not self.is_running:
            return
        def _tick() -> None:
            if not self.is_running or not self.air_client:
                return
            self._broadcast_nr_ssb()
            self._schedule_broadcast(clock)
        self._broadcast_timer = clock.call_later(self.broadcast_interval_ms, _tick)

    def _handle_air_message(self, msg: Dict[str, Any]) -> None:
        if msg.get("msg_type") == "PRACH_MSG1":
            ue_id = msg.get("ue_id")
            if ue_id:
                if ue_id not in self._active_ue_ids:
                    self._active_ue_ids.append(ue_id)
                self._teid_to_ue_id[self.allocated_s1u_teid] = ue_id

    async def stop(self) -> None:
        """Stop all network interfaces cleanly."""
        self.is_running = False
        if self._broadcast_timer is not None and self.local_clock and hasattr(self.local_clock, "cancel"):
            try:
                self.local_clock.cancel(self._broadcast_timer)
            except Exception:
                pass
            self._broadcast_timer = None

        if self.air_client:
            self.air_client.close()
            self.air_client = None

        if self._s1u_transport:
            self._s1u_transport.close()
            self._s1u_transport = None

        for t in list(self._client_tasks):
            t.cancel()
        self._client_tasks.clear()

        for w in list(self.active_connections):
            try:
                w.close()
                await asyncio.wait_for(w.wait_closed(), timeout=0.2)
            except Exception:
                pass
        self.active_connections.clear()

        if self._x2_server:
            self._x2_server.close()
            await self._x2_server.wait_closed()
            self._x2_server = None

        logger.info(f"en-gNB#{self.cell_id} stopped")

    def _emit_x2ap_trace(self, src: str, dst: str, name: str, raw: bytes, is_rx: bool = False, peer_ip: str = "127.0.0.20") -> None:
        if not self.trace_callback:
            return
        ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
        src_ip = peer_ip if is_rx else self.ip
        dst_ip = self.ip if is_rx else peer_ip
        self.trace_callback({
            "proto": "x2ap",
            "src": src,
            "dst": dst,
            "raw_hex": raw.hex(),
            "ts_sim_ms": ts,
            "name": name,
            "l4": {"src": f"{src_ip}:36422", "dst": f"{dst_ip}:36422", "ppid": 27},
        })

    async def _handle_x2_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.active_connections.append(writer)
        cur_task = asyncio.current_task()
        if cur_task:
            self._client_tasks.add(cur_task)
        peer_addr = writer.get_extra_info("peername")
        peer_ip = peer_addr[0] if peer_addr else "127.0.0.20"

        try:
            while self.is_running:
                data = await async_read_frame(reader)
                if not data:
                    break
                await self._process_x2ap_msg(data, writer, peer_ip)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.debug(f"en-gNB X2 conn error: {e}")
        finally:
            if cur_task:
                self._client_tasks.discard(cur_task)
            if writer in self.active_connections:
                self.active_connections.remove(writer)
            try:
                writer.close()
            except Exception:
                pass

    async def _process_x2ap_msg(self, data: bytes, writer: asyncio.StreamWriter, peer_ip: str) -> None:
        dec = decode_x2ap_pdu(data)
        proc = dec.get("procedure_code")

        if proc == PROC_SGNB_ADDITION_PREPARATION:
            menb_ue_id = dec.get("menb_ue_x2ap_id", 1)
            self.s_kgnb = dec.get("k_sgnb")
            cg_cfg = build_cg_config(scg_pci=self.cell_id, drb_id=2, eps_bearer_id=5)

            ack = build_x2ap_sgnb_addition_request_ack(
                menb_ue_x2ap_id=menb_ue_id,
                sgnb_ue_x2ap_id=self.sgnb_ue_x2ap_id,
                erab_id=5,
                sgnb_ip=self.ip,
                sgnb_teid=self.allocated_s1u_teid,
                cg_config=cg_cfg,
            )
            self._emit_x2ap_trace(
                src=f"sgnb{self.cell_id}",
                dst="enb1",
                name="SgNBAdditionRequestAcknowledge",
                raw=ack,
                is_rx=False,
                peer_ip=peer_ip,
            )
            send_frame(writer, ack)
            await writer.drain()

        elif proc == PROC_SGNB_RECONFIGURATION_COMPLETION:
            self.scg_active = True
            logger.info(f"en-gNB#{self.cell_id}: EN-DC SCG Bearer is now ACTIVE")

    def on_s1u_datagram(self, data: bytes, addr: Tuple[str, int]) -> None:
        """Handle incoming GTPv1-U DL datagram from SGW and forward to SCG UE via Air."""
        if len(data) < 8:
            return
        teid = int.from_bytes(data[4:8], "big")
        flags = data[0]
        offset = 12 if (flags & 0x07) and len(data) >= 12 else 8
        payload = data[offset:]

        ue_id = self._teid_to_ue_id.get(teid) or (self._active_ue_ids[-1] if self._active_ue_ids else None)
        if not ue_id:
            logger.warning(f"en-gNB#{self.cell_id}: No UE mapped for S1-U TEID 0x{teid:x}")
            return

        self.dl_packets_received.append(payload)
        self.dl_packets_forwarded += 1

        if self.air_client:
            self.air_client.send({
                "msg_type": "DL_DRB_MESSAGE",
                "ue_id": ue_id,
                "pci": self.cell_id,
                "drb_id": 2,
                "pdu": payload.hex(),
            })
