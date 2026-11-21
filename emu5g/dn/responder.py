"""Data Network (DN) Responder on N6 interface (3GPP TS 23.501 §4.2.3).

Terminates N6 IP traffic from UPF, inspects IPv4 datagrams, and responds to
services such as ICMP Echo Request with genuine ICMP Echo Replies.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable, Dict, List, Optional, Tuple

from emu5g.ue.ip import (
    ICMP_TYPE_ECHO_REPLY,
    ICMP_TYPE_ECHO_REQUEST,
    IP_PROTO_ICMP,
    build_icmp_echo_reply,
    build_ipv4_packet,
    parse_icmp_packet,
    parse_ipv4_packet,
)

logger = logging.getLogger(__name__)

DN_DEFAULT_IP = "127.0.0.8"
DN_DEFAULT_PORT = 2153


class DnProtocol(asyncio.DatagramProtocol):
    """UDP Datagram Protocol for Data Network N6 interface."""

    def __init__(self, responder: DataNetworkResponder) -> None:
        self.responder = responder

    def connection_made(self, transport: asyncio.DatagramTransport) -> None:  # type: ignore[override]
        self.responder.transport = transport

    def datagram_received(self, data: bytes, addr: Tuple[str, int]) -> None:
        self.responder.handle_ip_packet(data, addr)

    def error_received(self, exc: Exception) -> None:
        logger.warning(f"Data Network UDP error: {exc}")


class DataNetworkResponder:
    """Standalone Data Network node terminating N6 traffic."""

    def __init__(
        self,
        ip: str = DN_DEFAULT_IP,
        port: int = DN_DEFAULT_PORT,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> None:
        self.ip = ip
        self.port = port
        self.trace_callback = trace_callback
        self.transport: Optional[asyncio.DatagramTransport] = None
        self.received_packets: List[Dict[str, Any]] = []
        self.sent_packets: List[Dict[str, Any]] = []
        self.is_running: bool = False

    async def start(self) -> None:
        """Start UDP listener on N6 interface."""
        loop = asyncio.get_running_loop()
        transport, _ = await loop.create_datagram_endpoint(
            lambda: DnProtocol(self),
            local_addr=(self.ip, self.port),
        )
        self.transport = transport
        self.is_running = True
        logger.info(f"Data Network Responder listening on {self.ip}:{self.port}")

    async def stop(self) -> None:
        """Stop UDP listener."""
        self.is_running = False
        if self.transport and not self.transport.is_closing():
            self.transport.close()
        self.transport = None
        await asyncio.sleep(0.05)
        logger.info("Data Network Responder stopped")

    def handle_ip_packet(self, data: bytes, sender_addr: Tuple[str, int]) -> None:
        """Process incoming raw IPv4 datagram from UPF N6."""
        try:
            ip_info = parse_ipv4_packet(data)
        except Exception as e:
            logger.warning(f"DN: Failed to parse incoming IPv4 packet: {e}")
            return

        self.received_packets.append({"ip": ip_info, "raw": data, "from": sender_addr})

        if ip_info["proto"] == IP_PROTO_ICMP:
            try:
                icmp_info = parse_icmp_packet(ip_info["payload"])
            except Exception as e:
                logger.warning(f"DN: Failed to parse ICMP payload: {e}")
                return

            if icmp_info["type"] == ICMP_TYPE_ECHO_REQUEST:
                reply_icmp = build_icmp_echo_reply(
                    ident=icmp_info["ident"],
                    seq=icmp_info["seq"],
                    payload=icmp_info["payload"],
                )
                reply_ip = build_ipv4_packet(
                    src_ip=ip_info["dst_ip"],
                    dst_ip=ip_info["src_ip"],
                    proto=IP_PROTO_ICMP,
                    payload=reply_icmp,
                    ident=ip_info["ident"] + 1,
                )
                if self.transport:
                    self.transport.sendto(reply_ip, sender_addr)
                    self.sent_packets.append({"ip": reply_ip, "dest": sender_addr})
                    logger.info(
                        f"DN: Sent ICMP Echo Reply {ip_info['dst_ip']} -> {ip_info['src_ip']} (seq={icmp_info['seq']}) to {sender_addr}"
                    )
