"""5G NSA Secondary gNodeB (en-gNB / SgNB) Node for EN-DC Option 3x.

Operates over real TCP sockets (X2AP with MeNB) and real UDP sockets (GTP-U S1-U with SGW).
Routes downlink user plane data over the AirProcess medium to the Dual-Connectivity UE.
"""

from __future__ import annotations

import asyncio
import logging
import socket
import struct
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from emu5g.common.framing import async_read_frame, send_frame
from emu5g.gtpu.codec import decode_gtpu, encode_gtpu
from emu5g.epc.x2ap import (
    PROC_SGNB_ADDITION_PREPARATION,
    PROC_SGNB_RECONFIGURATION_COMPLETION,
    build_x2ap_sgnb_addition_request_ack,
    decode_x2ap_pdu,
)
from emu5g.radio.air import AirClient, LocalClock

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
        s1u_port: int = 2152,
        cell_id: int = 10,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        local_clock: Optional[LocalClock] = None,
    ) -> None:
        self.ip = ip
        self.x2_port = x2_port
        self.s1u_port = s1u_port
        self.cell_id = cell_id
        self.trace_callback = trace_callback
        self.local_clock = local_clock or LocalClock()

        self.is_running = False
        self._x2_server: Optional[asyncio.Server] = None
        self._s1u_transport: Optional[asyncio.DatagramTransport] = None
        self.air_client: Optional[AirClient] = None

        self.active_connections: List[asyncio.StreamWriter] = []
        self._client_tasks: set[asyncio.Task] = set()

        self.sgnb_ue_x2ap_id = 2
        self.allocated_s1u_teid = 5001
        self.scg_active = False
        self.dl_packets_received: List[bytes] = []
        self.dl_packets_forwarded: int = 0

    async def start(self) -> None:
        """Start X2 TCP server and S1-U UDP listener."""
        self.is_running = True
        loop = asyncio.get_running_loop()

        # 1. Start X2AP TCP Server
        self._x2_server = await asyncio.start_server(
            self._handle_x2_client, self.ip, self.x2_port
        )
        self.x2_port = self._x2_server.sockets[0].getsockname()[1]

        # 2. Start S1-U UDP Server
        transport, _ = await loop.create_datagram_endpoint(
            lambda: _EnGnbS1uProtocol(self),
            local_addr=(self.ip, self.s1u_port),
        )
        self._s1u_transport = transport
        self.s1u_port = transport.get_extra_info("sockname")[1]
        logger.info(f"en-gNB#{self.cell_id} started on X2 TCP {self.ip}:{self.x2_port}, S1-U UDP {self.ip}:{self.s1u_port}")

    def setup_air(self, air_port: int, local_clock: Optional[LocalClock] = None) -> None:
        """Connect to AirProcess medium."""
        clock = local_clock or self.local_clock
        self.air_client = AirClient(
            entity_id=f"gnb{self.cell_id}",
            entity_type="gnb",
            air_port=air_port,
            pci=self.cell_id,
            local_clock=clock,
        )
        self.air_client.connect()

    async def stop(self) -> None:
        """Stop all network interfaces cleanly."""
        self.is_running = False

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
            # SgNBAdditionRequest received from MeNB
            menb_ue_id = dec.get("menb_ue_x2ap_id", 1)
            self._emit_x2ap_trace(
                src=f"enb1",
                dst=f"sgnb{self.cell_id}",
                name="SgNBAdditionRequest",
                raw=data,
                is_rx=True,
                peer_ip=peer_ip,
            )

            # Build SgNBAdditionRequestAcknowledge
            ack = build_x2ap_sgnb_addition_request_ack(
                menb_ue_x2ap_id=menb_ue_id,
                sgnb_ue_x2ap_id=self.sgnb_ue_x2ap_id,
                erab_id=5,
                sgnb_ip=self.ip,
                sgnb_teid=self.allocated_s1u_teid,
            )
            self._emit_x2ap_trace(
                src=f"sgnb{self.cell_id}",
                dst=f"enb1",
                name="SgNBAdditionRequestAcknowledge",
                raw=ack,
                is_rx=False,
                peer_ip=peer_ip,
            )
            send_frame(writer, ack)
            await writer.drain()

        elif proc == PROC_SGNB_RECONFIGURATION_COMPLETION:
            # SgNBReconfigurationComplete received from MeNB
            self._emit_x2ap_trace(
                src=f"enb1",
                dst=f"sgnb{self.cell_id}",
                name="SgNBReconfigurationComplete",
                raw=data,
                is_rx=True,
                peer_ip=peer_ip,
            )
            self.scg_active = True
            logger.info(f"en-gNB#{self.cell_id}: EN-DC SCG Bearer is now ACTIVE")

    def on_s1u_datagram(self, data: bytes, addr: Tuple[str, int]) -> None:
        """Handle incoming GTPv1-U DL datagram from SGW."""
        if len(data) < 8:
            return
        teid = int.from_bytes(data[4:8], "big")
        payload = data[8:]
        # GTP header flags check: if extension header / sequence number present
        flags = data[0]
        offset = 8
        if flags & 0x07:
            offset = 12
            if len(data) >= offset:
                payload = data[offset:]

        self.dl_packets_received.append(payload)
        self.dl_packets_forwarded += 1

        if self.trace_callback:
            ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
            self.trace_callback({
                "proto": "gtp",
                "src": "sgw1",
                "dst": f"sgnb{self.cell_id}",
                "raw_hex": data.hex(),
                "ts_sim_ms": ts,
                "name": "GTP-U G-PDU (DL)",
                "l4": {"src": f"{addr[0]}:{addr[1]}", "dst": f"{self.ip}:{self.s1u_port}"},
            })

        # Forward over AirProcess to UE
        if self.air_client:
            self.air_client.send({
                "msg_type": "DL_DRB_MESSAGE",
                "ue_id": "ue4g_001010000000001",
                "pci": self.cell_id,
                "drb_id": 2,
                "pdu": payload.hex(),
                "endc": True,
            })
