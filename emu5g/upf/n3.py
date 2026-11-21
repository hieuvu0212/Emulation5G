"""UPF N3 User Plane GTP-U Server (3GPP TS 29.281 / TS 38.415 / TS 29.244).

Listens on UDP port 2152 to terminate uplink GTP-U tunnels from gNodeB,
performs Outer Header Removal and PDR matching, and encapsulates downlink
traffic (such as ICMP Echo Replies) to gNodeB.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable, Dict, Optional, Tuple

from emu5g.gtpu.codec import (
    GTPU_MSG_TYPE_ECHO_REQ,
    GTPU_MSG_TYPE_ECHO_RESP,
    GTPU_MSG_TYPE_GPDU,
    GTPU_PORT,
    decode_gtpu,
    encode_gtpu,
)
from emu5g.ue.ip import (
    ICMP_TYPE_ECHO_REPLY,
    ICMP_TYPE_ECHO_REQUEST,
    IP_PROTO_ICMP,
    build_icmp_echo_reply,
    build_ipv4_packet,
    parse_icmp_packet,
    parse_ipv4_packet,
)
from emu5g.upf.rules import (
    APPLY_ACTION_BUFF,
    APPLY_ACTION_FORW,
    INTERFACE_ACCESS,
    INTERFACE_CORE,
    OUTER_HEADER_REMOVAL_GTPU_UDP_IPV4,
    SessionContext,
)

logger = logging.getLogger(__name__)


class UpfN3Protocol(asyncio.DatagramProtocol):
    """UDP Datagram Protocol for UPF N3 interface."""

    def __init__(self, server: "UpfN3Server") -> None:
        self.server = server

    def connection_made(self, transport: asyncio.DatagramTransport) -> None:  # type: ignore[override]
        self.server.transport = transport

    def datagram_received(self, data: bytes, addr: Tuple[str, int]) -> None:
        self.server.handle_datagram(data, addr)

    def error_received(self, exc: Exception) -> None:
        logger.warning(f"UPF N3 UDP error: {exc}")


class UpfN6Protocol(asyncio.DatagramProtocol):
    """UDP Datagram Protocol for UPF N6 interface to Data Network."""

    def __init__(self, server: "UpfN3Server") -> None:
        self.server = server

    def connection_made(self, transport: asyncio.DatagramTransport) -> None:  # type: ignore[override]
        self.server.n6_transport = transport

    def datagram_received(self, data: bytes, addr: Tuple[str, int]) -> None:
        self.server.handle_n6_datagram(data, addr)

    def error_received(self, exc: Exception) -> None:
        logger.warning(f"UPF N6 UDP error: {exc}")


class UpfN3Server:
    """UPF N3 User Plane Server terminating GTP-U tunnels and routing N6 traffic."""

    def __init__(
        self,
        ip: str = "127.0.0.7",
        port: int = GTPU_PORT,
        n6_port: int = 2154,
        dn_ip: str = "127.0.0.8",
        dn_port: int = 2153,
        upf_n4: Optional[Any] = None,
        mtu: int = 1500,
        clock: Optional[Any] = None,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> None:
        self.ip = ip
        self.port = port
        self.n6_port = n6_port
        self.dn_ip = dn_ip
        self.dn_port = dn_port
        self.upf_n4 = upf_n4
        if self.upf_n4 is not None:
            self.upf_n4.n3_server = self
        self.mtu = mtu
        self.clock = clock
        self.trace_callback = trace_callback

        self.transport: Optional[asyncio.DatagramTransport] = None
        self.n6_transport: Optional[asyncio.DatagramTransport] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self.received_packets: list[Dict[str, Any]] = []
        self.sent_packets: list[Dict[str, Any]] = []

    async def start(self) -> None:
        """Start UDP listeners for N3 GTP-U and N6 DN interface."""
        loop = asyncio.get_running_loop()
        self._loop = loop
        transport, _ = await loop.create_datagram_endpoint(
            lambda: UpfN3Protocol(self),
            local_addr=(self.ip, self.port),
        )
        self.transport = transport

        n6_trans, _ = await loop.create_datagram_endpoint(
            lambda: UpfN6Protocol(self),
            local_addr=(self.ip, self.n6_port),
        )
        self.n6_transport = n6_trans
        logger.info(f"UPF listening on N3 {self.ip}:{self.port} and N6 {self.ip}:{self.n6_port}")

    async def stop(self) -> None:
        """Stop UDP listeners."""
        if self.transport and not self.transport.is_closing():
            self.transport.close()
        self.transport = None
        if self.n6_transport and not self.n6_transport.is_closing():
            self.n6_transport.close()
        self.n6_transport = None
        await asyncio.sleep(0.05)
        logger.info("UPF N3 and N6 stopped")

    def handle_datagram(self, data: bytes, addr: Tuple[str, int]) -> None:
        """Process an incoming UDP datagram on port 2152."""
        # Enforce MTU check
        if len(data) > self.mtu:
            logger.warning(
                f"UPF N3: Dropping oversized datagram ({len(data)} bytes > MTU {self.mtu}) from {addr}"
            )
            return

        try:
            gtp = decode_gtpu(data)
        except Exception as e:
            logger.warning(f"UPF N3: Error decoding GTP-U datagram from {addr}: {e}")
            return

        msg_type = gtp["msg_type"]
        teid = gtp["teid"]

        if msg_type == GTPU_MSG_TYPE_ECHO_REQ:
            # GTP-U Echo Request -> Echo Response (TS 29.281 §7.2.2)
            resp = encode_gtpu(teid=0, payload=b"", qfi=None, msg_type=GTPU_MSG_TYPE_ECHO_RESP, seq_num=gtp["seq_num"])
            if self.transport:
                self.transport.sendto(resp, addr)
            return

        if msg_type != GTPU_MSG_TYPE_GPDU:
            logger.debug(f"UPF N3: Ignoring unsupported GTP-U message type {msg_type}")
            return

        # Record received packet
        self.received_packets.append({"teid": teid, "qfi": gtp.get("qfi"), "data": data, "addr": addr})

        if self.trace_callback:
            now_ms = int(self.clock.now() * 1000) if self.clock else 1000
            self.trace_callback({
                "kind": "msg",
                "proto": "gtp",
                "udp_sport": addr[1],
                "udp_dport": self.port,
                "raw_hex": data.hex(),
                "ts_sim_ms": now_ms,
            })

        # Match active session on UPF N4
        matched_sess: Optional[SessionContext] = None
        matched_pdr = None

        if self.upf_n4 and hasattr(self.upf_n4, "sessions"):
            for sess in self.upf_n4.sessions.values():
                pdr = sess.match_pdr(source_interface=INTERFACE_ACCESS, teid=teid)
                if pdr is not None:
                    matched_sess = sess
                    matched_pdr = pdr
                    break

        if matched_sess is None or matched_pdr is None:
            # Security Pitfall: reject/drop packet with unknown TEID
            logger.warning(f"UPF N3: Dropping G-PDU with unknown TEID 0x{teid:08X} from {addr}")
            return

        # Check QER gating (if QER closed, drop packet)
        if matched_pdr.qer_id is not None and matched_pdr.qer_id in matched_sess.qers:
            qer = matched_sess.qers[matched_pdr.qer_id]
            if qer.gate_status[0] == 1:  # UL Gate closed
                logger.warning(f"UPF N3: UL Gate closed for QER {qer.qer_id}, dropping packet")
                return

        # Outer Header Removal: extract inner IP packet
        inner_ip = gtp["payload"]
        try:
            ip_info = parse_ipv4_packet(inner_ip)
        except Exception as e:
            logger.warning(f"UPF N3: Failed to parse inner IPv4 packet: {e}")
            return

        # Check UL FAR
        far_ul = matched_sess.fars.get(matched_pdr.far_id)
        if far_ul and far_ul.apply_action == APPLY_ACTION_FORW:
            # Forward decapsulated packet out N6 interface to Data Network
            if self.n6_transport:
                self.n6_transport.sendto(inner_ip, (self.dn_ip, self.dn_port))
                logger.info(
                    f"UPF N3: Forwarded UL packet ({len(inner_ip)} bytes) out N6 to DN {self.dn_ip}:{self.dn_port}"
                )

    def handle_n6_datagram(self, data: bytes, addr: Tuple[str, int]) -> None:
        """Process downlink IPv4 packet arriving from Data Network on N6."""
        try:
            ip_info = parse_ipv4_packet(data)
        except Exception as e:
            logger.warning(f"UPF N6: Failed to parse inner IPv4 packet from {addr}: {e}")
            return

        dst_ip = ip_info["dst_ip"]
        matched_sess = None
        matched_dl_pdr = None

        if self.upf_n4:
            for sess in self.upf_n4.sessions.values():
                dl_pdr = sess.match_pdr(source_interface=INTERFACE_CORE, ip_dst=dst_ip)
                if dl_pdr is not None:
                    matched_sess = sess
                    matched_dl_pdr = dl_pdr
                    break

        if matched_sess is None or matched_dl_pdr is None:
            logger.warning(f"UPF N6: No DL PDR matched for destination {dst_ip}")
            return

        # Check DL QER gate
        if matched_dl_pdr.qer_id is not None and matched_dl_pdr.qer_id in matched_sess.qers:
            qer = matched_sess.qers[matched_dl_pdr.qer_id]
            if qer.gate_status[1] == 1:  # DL Gate closed
                logger.warning(f"UPF N6: DL Gate closed for QER {qer.qer_id}, dropping packet")
                return

        far = matched_sess.fars.get(matched_dl_pdr.far_id)
        if not far:
            logger.warning(f"UPF N6: FAR {matched_dl_pdr.far_id} not found for DL PDR {matched_dl_pdr.pdr_id}")
            return

        if far.apply_action == APPLY_ACTION_FORW:
            params = far.forwarding_parameters
            if not params or not params.outer_header_creation:
                logger.warning("UPF N6: Missing Outer Header Creation in DL FAR")
                return

            gnb_dl_teid = params.outer_header_creation.get("teid", 0)
            gnb_ip = params.outer_header_creation.get("ipv4", "127.0.0.2")

            # Encapsulate into GTP-U Downlink (PDU Type 0 per TS 38.415 §5.5.2.1)
            dl_gtp = encode_gtpu(
                teid=gnb_dl_teid,
                payload=data,
                qfi=1,
                is_dl=True,
            )

            if self.transport:
                self.transport.sendto(dl_gtp, (gnb_ip, GTPU_PORT))
                self.sent_packets.append({"teid": gnb_dl_teid, "dest": (gnb_ip, GTPU_PORT), "data": dl_gtp})
                logger.info(
                    f"UPF N6: Sent DL GTP-U packet (TEID 0x{gnb_dl_teid:08X}) to gNB {gnb_ip}:{GTPU_PORT}"
                )

                if self.trace_callback:
                    now_ms = int(self.clock.now() * 1000) if self.clock else 1050
                    self.trace_callback({
                        "kind": "msg",
                        "proto": "gtp",
                        "udp_sport": self.port,
                        "udp_dport": GTPU_PORT,
                        "raw_hex": dl_gtp.hex(),
                        "ts_sim_ms": now_ms,
                    })

        elif far.apply_action & APPLY_ACTION_BUFF:
            # Buffering for Downlink Data Notification (Task T4.2)
            if not hasattr(matched_sess, "buffered_packets"):
                matched_sess.buffered_packets = []  # type: ignore[attr-defined]
            max_buf = 10
            if len(matched_sess.buffered_packets) >= max_buf:
                matched_sess.buffered_packets.pop(0)  # drop oldest
                matched_sess.dropped_buffer_overflow_count = getattr(matched_sess, "dropped_buffer_overflow_count", 0) + 1
            matched_sess.buffered_packets.append((data, 1))
            logger.info(f"UPF N6: Buffered DL packet ({len(data)} bytes) per FAR BUFF (queue_len={len(matched_sess.buffered_packets)})")

            if not getattr(matched_sess, "dldr_notified", False):
                matched_sess.dldr_notified = True
                if self.upf_n4:
                    self.upf_n4.send_session_report_request(matched_sess.cp_seid, pdr_id=matched_dl_pdr.pdr_id)

    def send_dl_packet(self, sess: Any, ip_payload: bytes, qfi: int = 1) -> bool:
        """Send an encapsulated GTP-U Downlink packet to gNodeB."""
        for pdr in sess.pdrs.values():
            if pdr.pdr_id == 2:  # DL PDR
                far = sess.fars.get(pdr.far_id)
                if not far or far.apply_action != APPLY_ACTION_FORW:
                    return False
                params = far.forwarding_parameters
                if not params or not params.outer_header_creation:
                    return False
                gnb_dl_teid = params.outer_header_creation.get("teid", 0)
                gnb_ip = params.outer_header_creation.get("ipv4", "127.0.0.2")

                dl_gtp = encode_gtpu(
                    teid=gnb_dl_teid,
                    payload=ip_payload,
                    qfi=qfi,
                    is_dl=True,
                )
                if self.transport:
                    self.transport.sendto(dl_gtp, (gnb_ip, GTPU_PORT))
                    self.sent_packets.append({"teid": gnb_dl_teid, "dest": (gnb_ip, GTPU_PORT), "data": dl_gtp})
                    logger.info(f"UPF N3: Sent DL packet ({len(ip_payload)} bytes, TEID 0x{gnb_dl_teid:08X}) to {gnb_ip}:{GTPU_PORT}")
                    if self.trace_callback:
                        now_ms = int(self.clock.now() * 1000) if self.clock else 1050
                        self.trace_callback({
                            "kind": "msg",
                            "proto": "gtp",
                            "udp_sport": self.port,
                            "udp_dport": GTPU_PORT,
                            "raw_hex": dl_gtp.hex(),
                            "ts_sim_ms": now_ms,
                        })
                return True
        return False

    def flush_buffered_packets(self, sess: Any) -> int:
        """Flush all queued DL packets for the session in FIFO order."""
        if not hasattr(sess, "buffered_packets") or not sess.buffered_packets:
            return 0
        packets = list(sess.buffered_packets)
        sess.buffered_packets.clear()
        sess.dldr_notified = False
        count = 0
        for item in packets:
            if isinstance(item, tuple):
                pkt, q = item[0], item[1]
            else:
                pkt, q = item, 1
            if self.send_dl_packet(sess, pkt, qfi=q):
                count += 1
        return count
