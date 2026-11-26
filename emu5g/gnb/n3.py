"""gNodeB N3 GTP-U Interface (3GPP TS 29.281 / TS 38.415 / TS 38.413).

Manages user plane transmission between UE Radio Bearer (DRB1) and UPF N3 GTP-U tunnel:
- Encapsulates UL IP packets from UE DRB1 into GTP-U (PDU Type 1 UL) to UPF.
- Decapsulates DL GTP-U packets (PDU Type 0 DL) from UPF and delivers to UE DRB1.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable, Dict, Optional, Tuple

from emu5g.gtpu.codec import (
    GTPU_MSG_TYPE_GPDU,
    GTPU_PORT,
    decode_gtpu,
    encode_gtpu,
)

logger = logging.getLogger(__name__)


class GnbN3Protocol(asyncio.DatagramProtocol):
    """UDP Datagram Protocol for gNodeB N3 interface."""

    def __init__(self, client: "GnbN3Client") -> None:
        self.client = client

    def connection_made(self, transport: asyncio.DatagramTransport) -> None:  # type: ignore[override]
        self.client.transport = transport

    def datagram_received(self, data: bytes, addr: Tuple[str, int]) -> None:
        self.client.handle_datagram(data, addr)

    def error_received(self, exc: Exception) -> None:
        logger.warning(f"gNodeB N3 UDP error: {exc}")


class GnbN3Client:
    """gNodeB N3 client for GTP-U user plane forwarding."""

    def __init__(
        self,
        gnb_ip: str = "127.0.0.2",
        port: int = GTPU_PORT,
        upf_port: int = GTPU_PORT,
        gnb_pdu: Optional[Any] = None,
        clock: Optional[Any] = None,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> None:
        self.gnb_ip = gnb_ip
        self.port = port
        self.upf_port = upf_port
        self.gnb_pdu = gnb_pdu
        self.clock = clock
        self.trace_callback = trace_callback

        self.transport: Optional[asyncio.DatagramTransport] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self.dl_callback: Optional[Callable[[int, int, int, bytes], None]] = None

        self.received_packets: list[Dict[str, Any]] = []
        self.sent_packets: list[Dict[str, Any]] = []

    async def start(self) -> None:
        """Start UDP listener for gNodeB N3 interface."""
        loop = asyncio.get_running_loop()
        self._loop = loop
        transport, _ = await loop.create_datagram_endpoint(
            lambda: GnbN3Protocol(self),
            local_addr=(self.gnb_ip, self.port),
        )
        self.transport = transport
        if self.port == 0:
            self.port = transport.get_extra_info("sockname")[1]
        if self.gnb_pdu and not getattr(self.gnb_pdu, "n3_client", None):
            self.gnb_pdu.n3_client = self
        logger.info(f"gNodeB N3 listening on {self.gnb_ip}:{self.port}")

    async def stop(self) -> None:
        """Stop UDP listener."""
        if self.transport and not self.transport.is_closing():
            self.transport.close()
        self.transport = None
        await asyncio.sleep(0.05)
        logger.info("gNodeB N3 stopped")

    def send_ul_data(
        self,
        c_rnti: int,
        pdu_session_id: int,
        ip_payload: bytes,
        qfi: int = 1,
    ) -> bytes:
        """Encapsulate UL user plane packet into GTP-U and send to UPF.

        Args:
            c_rnti: Radio Network Temporary Identifier of the sending UE.
            pdu_session_id: Active PDU Session ID.
            ip_payload: Decapsulated IPv4 packet from DRB1.
            qfi: QoS Flow Identifier (default 1).

        Returns:
            Encoded GTP-U packet bytes.
        """
        ul_teid = 0
        upf_ip = "127.0.0.7"

        if self.gnb_pdu and c_rnti in self.gnb_pdu.tunnels:
            tunnels = self.gnb_pdu.tunnels[c_rnti]
            if pdu_session_id in tunnels:
                tun = tunnels[pdu_session_id]
                ul_teid = tun.get("ul_teid", 0)
                upf_ip = tun.get("upf_ip", upf_ip)

        gtp_packet = encode_gtpu(
            teid=ul_teid,
            payload=ip_payload,
            qfi=qfi,
            is_dl=False,  # UL PDU SESSION INFORMATION (Type 1) per TS 38.415 §5.5.2.2
        )

        if self.transport:
            self.sent_packets.append({"teid": ul_teid, "dest": (upf_ip, self.upf_port), "data": gtp_packet})
            loop = getattr(self.transport, "_loop", None)
            if loop and loop.is_running():
                try:
                    cur_loop = asyncio.get_running_loop()
                except RuntimeError:
                    cur_loop = None
                if cur_loop is loop:
                    self.transport.sendto(gtp_packet, (upf_ip, self.upf_port))
                else:
                    loop.call_soon_threadsafe(self.transport.sendto, gtp_packet, (upf_ip, self.upf_port))
            else:
                self.transport.sendto(gtp_packet, (upf_ip, self.upf_port))
            logger.info(
                f"gNB N3: Forwarded UL packet ({len(ip_payload)} bytes) via GTP-U (TEID 0x{ul_teid:08X}) to {upf_ip}:{self.upf_port}"
            )

        if self.trace_callback:
            now_ms = int(self.clock.now_ms()) if (self.clock and hasattr(self.clock, "now_ms")) else (int(self.clock.now() * 1000) if self.clock else 1000)
            self.trace_callback({
                "kind": "msg",
                "proto": "gtp",
                "src": "gNB",
                "dst": "UPF",
                "name": "GTP-U G-PDU (UL)",
                "udp_sport": self.port,
                "udp_dport": self.upf_port,
                "l4": {"src": f"{self.gnb_ip}:{self.port}", "dst": f"{upf_ip}:{self.upf_port}"},
                "raw_hex": gtp_packet.hex(),
                "ts_sim_ms": now_ms,
            })

        return gtp_packet

    def handle_datagram(self, data: bytes, addr: Tuple[str, int]) -> None:
        """Process an incoming DL datagram from UPF."""
        try:
            gtp = decode_gtpu(data)
        except Exception as e:
            logger.warning(f"gNB N3: Error decoding incoming GTP-U datagram from {addr}: {e}")
            return

        dl_teid = gtp["teid"]
        qfi = gtp.get("qfi", 1)
        inner_payload = gtp["payload"]

        self.received_packets.append({"teid": dl_teid, "qfi": qfi, "data": data, "addr": addr})

        # Match DL TEID to local UE tunnel
        matched_c_rnti = None
        matched_pdu_id = None

        if self.gnb_pdu:
            for c_rnti, sessions in self.gnb_pdu.tunnels.items():
                for pdu_id, tun in sessions.items():
                    if tun.get("dl_teid") == dl_teid:
                        matched_c_rnti = c_rnti
                        matched_pdu_id = pdu_id
                        break
                if matched_c_rnti is not None:
                    break

        if matched_c_rnti is None or matched_pdu_id is None:
            logger.warning(f"gNB N3: Dropping DL G-PDU with unknown DL TEID 0x{dl_teid:08X} from {addr}")
            return

        logger.info(
            f"gNB N3: Received DL G-PDU for C-RNTI 0x{matched_c_rnti:04X}, PDU ID {matched_pdu_id}, QFI {qfi}"
        )

        # Forward down to UE radio interface
        if self.dl_callback:
            self.dl_callback(matched_c_rnti, matched_pdu_id, qfi, inner_payload)
        elif self.gnb_pdu and getattr(self.gnb_pdu, "rrc_conn", None) and getattr(self.gnb_pdu.rrc_conn, "air_client", None):
            air_cli = self.gnb_pdu.rrc_conn.air_client
            if getattr(air_cli, "sock", None) is None:
                return
            dl_drb_pdu = self.gnb_pdu.build_dl_drb_packet(matched_c_rnti, matched_pdu_id, inner_payload, qfi=qfi)
            ctx = getattr(self.gnb_pdu.rrc_conn, "ue_contexts", {}).get(matched_c_rnti, {})
            ue_id = ctx.get("ue_id") or getattr(self.gnb_pdu.rrc_conn, "c_rnti_to_ue_id", {}).get(matched_c_rnti, "ue1")
            try:
                air_cli.send({
                    "msg_type": "DL_DRB_MESSAGE",
                    "ue_id": ue_id,
                    "c_rnti": matched_c_rnti,
                    "pci": self.gnb_pdu.rrc_conn.pci,
                    "pdu_session_id": matched_pdu_id,
                    "drb_id": 1,
                    "pdu": dl_drb_pdu.hex(),
                })
            except (ConnectionError, OSError) as exc:
                logger.debug(f"gNB N3: Ignored AirClient send during teardown: {exc}")
