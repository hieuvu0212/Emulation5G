"""Minimal IPv4 and ICMP Protocol Stack for User Plane Testing.

References:
- RFC 791: Internet Protocol (IPv4).
- RFC 792: Internet Control Message Protocol (ICMP).
- RFC 1071: Computing the Internet Checksum.
"""

from __future__ import annotations

import ipaddress
import struct
from typing import Any, Dict, Optional, Tuple

IP_PROTO_ICMP = 1
IP_PROTO_UDP = 17

ICMP_TYPE_ECHO_REPLY = 0
ICMP_TYPE_ECHO_REQUEST = 8


def compute_checksum(data: bytes) -> int:
    """Compute the 16-bit one's complement Internet Checksum (RFC 1071)."""
    if len(data) % 2 != 0:
        data = data + b"\x00"

    total = 0
    for i in range(0, len(data), 2):
        word = (data[i] << 8) + data[i + 1]
        total += word

    while (total >> 16) > 0:
        total = (total & 0xFFFF) + (total >> 16)

    return (~total) & 0xFFFF


def build_icmp_echo_request(
    ident: int = 1,
    seq: int = 1,
    payload: bytes = b"Emu5GPingTest",
) -> bytes:
    """Build an ICMP Echo Request packet (RFC 792)."""
    # Header: Type (8), Code (0), Checksum (0 initially), Identifier, Sequence Number
    hdr_no_cksum = struct.pack(">BBHHH", ICMP_TYPE_ECHO_REQUEST, 0, 0, ident & 0xFFFF, seq & 0xFFFF)
    cksum = compute_checksum(hdr_no_cksum + payload)
    hdr = struct.pack(">BBHHH", ICMP_TYPE_ECHO_REQUEST, 0, cksum, ident & 0xFFFF, seq & 0xFFFF)
    return hdr + payload


def build_icmp_echo_reply(
    ident: int = 1,
    seq: int = 1,
    payload: bytes = b"Emu5GPingTest",
) -> bytes:
    """Build an ICMP Echo Reply packet (RFC 792)."""
    # Header: Type (0), Code (0), Checksum (0 initially), Identifier, Sequence Number
    hdr_no_cksum = struct.pack(">BBHHH", ICMP_TYPE_ECHO_REPLY, 0, 0, ident & 0xFFFF, seq & 0xFFFF)
    cksum = compute_checksum(hdr_no_cksum + payload)
    hdr = struct.pack(">BBHHH", ICMP_TYPE_ECHO_REPLY, 0, cksum, ident & 0xFFFF, seq & 0xFFFF)
    return hdr + payload


def build_ipv4_packet(
    src_ip: str,
    dst_ip: str,
    proto: int,
    payload: bytes,
    ttl: int = 64,
    ident: int = 0x1234,
) -> bytes:
    """Build an IPv4 datagram (RFC 791)."""
    src_bytes = ipaddress.IPv4Address(src_ip).packed
    dst_bytes = ipaddress.IPv4Address(dst_ip).packed
    total_len = 20 + len(payload)

    # Version (4) + IHL (5) = 0x45, DSCP/ECN = 0x00, Flags (Don't Fragment = 0x4000)
    hdr_no_cksum = (
        struct.pack(">BBHHHBBH", 0x45, 0x00, total_len, ident & 0xFFFF, 0x4000, ttl & 0xFF, proto & 0xFF, 0)
        + src_bytes
        + dst_bytes
    )
    cksum = compute_checksum(hdr_no_cksum)
    hdr = (
        struct.pack(
            ">BBHHHBBH", 0x45, 0x00, total_len, ident & 0xFFFF, 0x4000, ttl & 0xFF, proto & 0xFF, cksum
        )
        + src_bytes
        + dst_bytes
    )
    return hdr + payload


def parse_ipv4_packet(data: bytes) -> Dict[str, Any]:
    """Parse an IPv4 datagram."""
    if len(data) < 20:
        raise ValueError(f"IPv4 packet too short: {len(data)} bytes")

    ver_ihl = data[0]
    version = ver_ihl >> 4
    ihl = (ver_ihl & 0x0F) * 4
    if version != 4:
        raise ValueError(f"Unsupported IP version: {version}")
    if len(data) < ihl:
        raise ValueError(f"IPv4 packet shorter than IHL ({ihl} bytes)")

    total_len = struct.unpack(">H", data[2:4])[0]
    ident = struct.unpack(">H", data[4:6])[0]
    ttl = data[8]
    proto = data[9]
    cksum = struct.unpack(">H", data[10:12])[0]
    src_ip = str(ipaddress.IPv4Address(data[12:16]))
    dst_ip = str(ipaddress.IPv4Address(data[16:20]))

    payload = data[ihl:total_len] if total_len <= len(data) else data[ihl:]

    return {
        "version": version,
        "ihl": ihl,
        "total_len": total_len,
        "ident": ident,
        "ttl": ttl,
        "proto": proto,
        "checksum": cksum,
        "src_ip": src_ip,
        "dst_ip": dst_ip,
        "payload": payload,
    }


def parse_icmp_packet(data: bytes) -> Dict[str, Any]:
    """Parse an ICMP packet."""
    if len(data) < 8:
        raise ValueError(f"ICMP packet too short: {len(data)} bytes")

    msg_type = data[0]
    code = data[1]
    cksum = struct.unpack(">H", data[2:4])[0]
    ident = struct.unpack(">H", data[4:6])[0]
    seq = struct.unpack(">H", data[6:8])[0]
    payload = data[8:]

    return {
        "type": msg_type,
        "code": code,
        "checksum": cksum,
        "ident": ident,
        "seq": seq,
        "payload": payload,
    }


def build_udp_datagram(
    src_port: int,
    dst_port: int,
    payload: bytes,
    src_ip: Optional[str] = None,
    dst_ip: Optional[str] = None,
) -> bytes:
    """Build a UDP datagram (RFC 768) with optional IPv4 pseudo-header checksum."""
    udp_len = 8 + len(payload)
    cksum = 0
    if src_ip and dst_ip:
        pseudo = (
            ipaddress.IPv4Address(src_ip).packed
            + ipaddress.IPv4Address(dst_ip).packed
            + struct.pack(">BBH", 0, IP_PROTO_UDP, udp_len)
        )
        hdr_zero = struct.pack(">HHHH", src_port & 0xFFFF, dst_port & 0xFFFF, udp_len, 0)
        cksum = compute_checksum(pseudo + hdr_zero + payload) or 0xFFFF
    return struct.pack(">HHHH", src_port & 0xFFFF, dst_port & 0xFFFF, udp_len, cksum) + payload


def parse_udp_datagram(data: bytes) -> Dict[str, Any]:
    """Parse a UDP datagram (RFC 768)."""
    if len(data) < 8:
        raise ValueError(f"UDP datagram too short: {len(data)} bytes")
    src_port, dst_port, length, checksum = struct.unpack(">HHHH", data[:8])
    payload = data[8:length] if length >= 8 and length <= len(data) else data[8:]
    return {
        "src_port": src_port,
        "dst_port": dst_port,
        "length": length,
        "checksum": checksum,
        "payload": payload,
    }
