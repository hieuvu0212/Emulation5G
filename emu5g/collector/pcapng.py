"""PCAPNG packet encapsulation and writer for Emu5G Collector according to PLAN §2.2.

Provides single-source-of-truth mapping from TraceEvent v1 to standard Wireshark
PCAPNG formats:
- Exported PDU (linktype 252) for RRC and standalone NAS
- Ethernet / IPv4 / SCTP DATA chunk with Little-Endian CRC32c for NGAP, S1AP, XnAP
- Ethernet / IPv4 / UDP with heuristic mac_nr_udp / mac_lte_udp framing for MAC RAR
- Ethernet / IPv4 / UDP for PFCP, GTP-U, GTPv2-C, SIP
- Ethernet / IPv4 / TCP for HTTP/1.1 SBI and Diameter
- 2-frame export for NAS after SMC (ciphered wire frame + plaintext with comment)
"""

import os
import struct
import threading
import time
from binascii import unhexlify
from typing import Any, Dict, List, Optional, Tuple, Union

# Linktypes
LINKTYPE_ETHERNET = 1
LINKTYPE_WIRESHARK_UPPER_PDU = 252

# Default NF IP mapping (PLAN §1.2)
NF_IP_MAP = {
    "AIR": [127, 0, 0, 1],
    "GNB#1": [127, 0, 0, 2],
    "GNB": [127, 0, 0, 2],
    "GNB#2": [127, 0, 0, 3],
    "SMF": [127, 0, 0, 4],
    "AMF": [127, 0, 0, 5],
    "UPF": [127, 0, 0, 7],
    "AUSF": [127, 0, 0, 8],
    "UDM": [127, 0, 0, 9],
    "PCF": [127, 0, 0, 10],
    "UE#1": [127, 0, 0, 11],
    "UE": [127, 0, 0, 11],
    "UE#2": [127, 0, 0, 12],
    "ENB#1": [127, 0, 0, 20],
    "ENB": [127, 0, 0, 20],
    "MME": [127, 0, 0, 21],
    "SGW": [127, 0, 0, 22],
    "PGW": [127, 0, 0, 23],
    "HSS": [127, 0, 0, 24],
    "P-CSCF": [127, 0, 0, 25],
    "S-CSCF": [127, 0, 0, 26],
}


def resolve_ip(name: str, fallback_last_octet: int = 1) -> List[int]:
    """Resolve entity name to a 4-byte loopback IP in 127.0.0.x."""
    if not name:
        return [127, 0, 0, fallback_last_octet]
    key = name.strip().upper()
    if key in NF_IP_MAP:
        return list(NF_IP_MAP[key])
    for k, ip in NF_IP_MAP.items():
        if k in key:
            return list(ip)
    # Hash name into range 30..90
    octet = 30 + (abs(hash(key)) % 60)
    return [127, 0, 0, octet]


def _blk(block_type: int, body: bytes) -> bytes:
    """Pack PCAPNG block with 4-byte padding and redundant length at start and end."""
    pad_len = (-len(body)) % 4
    if pad_len:
        body += b"\x00" * pad_len
    total_len = 12 + len(body)
    return struct.pack("<II", block_type, total_len) + body + struct.pack("<I", total_len)


def _csum(data: bytes) -> int:
    """Calculate standard Internet Checksum (RFC 1071) for IPv4 header."""
    if len(data) % 2:
        data += b"\x00"
    num_words = len(data) // 2
    words = struct.unpack(f">{num_words}H", data)
    s = sum(words)
    while s > 0xFFFF:
        s = (s >> 16) + (s & 0xFFFF)
    return ~s & 0xFFFF


def _crc32c(data: bytes) -> int:
    """Calculate SCTP CRC32c (Castagnoli) checksum (RFC 4960 Annex B)."""
    crc = 0xFFFFFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ (0x82F63B78 if crc & 1 else 0)
    return crc ^ 0xFFFFFFFF


def exported_pdu(dissector: str, payload: bytes) -> bytes:
    """Format Wireshark Exported PDU (linktype 252) with Tag 12 (Dissector Name)."""
    dissector_bytes = dissector.encode("utf-8") + b"\x00"
    pad_len = (-len(dissector_bytes)) % 4
    if pad_len:
        dissector_bytes += b"\x00" * pad_len

    # Tag 12: EXP_PDU_TAG_DISSECTOR_NAME, length, value
    tag12 = struct.pack(">HH", 12, len(dissector_bytes)) + dissector_bytes
    # End of tags: Tag 0, length 0
    end_tag = struct.pack(">HH", 0, 0)
    return tag12 + end_tag + payload


def ipv4(proto: int, src: List[int], dst: List[int], payload: bytes) -> bytes:
    """Encapsulate payload into standard Ethernet (0x0800) + IPv4 frame with valid checksum."""
    eth_hdr = b"\x00\x00\x00\x00\x00\x02\x00\x00\x00\x00\x00\x01\x08\x00"
    total_ip_len = 20 + len(payload)
    ip_hdr = struct.pack(
        ">BBHHHBBH4s4s",
        0x45,               # Version 4, IHL 5
        0,                  # DSCP / ECN
        total_ip_len,
        0,                  # Identification
        0x4000,             # Flags: Don't Fragment
        64,                 # TTL
        proto,              # Protocol (132=SCTP, 17=UDP, 6=TCP)
        0,                  # Checksum placeholder
        bytes(src),
        bytes(dst),
    )
    ip_csum = _csum(ip_hdr)
    ip_hdr = ip_hdr[:10] + struct.pack(">H", ip_csum) + ip_hdr[12:]
    return eth_hdr + ip_hdr + payload


def udp(src: List[int], dst: List[int], sport: int, dport: int, payload: bytes) -> bytes:
    """Encapsulate payload into Ethernet + IPv4 + UDP."""
    udp_len = 8 + len(payload)
    udp_hdr = struct.pack(">HHHH", sport, dport, udp_len, 0)  # Checksum 0 = disabled/optional in IPv4
    return ipv4(17, src, dst, udp_hdr + payload)


def tcp(
    src: List[int],
    dst: List[int],
    sport: int,
    dport: int,
    seq: int,
    ack: int,
    flags: int,
    payload: bytes,
) -> bytes:
    """Encapsulate payload into Ethernet + IPv4 + TCP."""
    tcp_hdr = struct.pack(
        ">HHIIBBHHH",
        sport,
        dport,
        seq,
        ack,
        0x50,               # Data offset 5 (20 bytes)
        flags,              # Flags (e.g. 0x18 PSH|ACK)
        65535,              # Window
        0,                  # Checksum 0
        0,                  # Urgent pointer
    )
    return ipv4(6, src, dst, tcp_hdr + payload)


_sctp_tsn = 1
_sctp_tsn_lock = threading.Lock()

def sctp(src: List[int], dst: List[int], sport: int, dport: int, ppid: int, payload: bytes) -> bytes:
    """Encapsulate payload into Ethernet + IPv4 + SCTP DATA chunk with Little-Endian CRC32c."""
    global _sctp_tsn
    with _sctp_tsn_lock:
        tsn = _sctp_tsn
        _sctp_tsn += 1

    chunk_len = 16 + len(payload)
    # DATA chunk: Type(1B)=0, Flags(1B)=3, Length(2B), TSN(4B), StreamID(2B)=0, SSN(2B)=0, PPID(4B)
    chunk = struct.pack(">BBHIHHI", 0, 0x03, chunk_len, tsn, 0, 0, ppid) + payload
    pad_len = (-len(chunk)) % 4
    if pad_len:
        chunk += b"\x00" * pad_len

    # SCTP Common Header: Source Port(2B), Dest Port(2B), Verification Tag(4B)=1, Checksum(4B)=0
    common = struct.pack(">HHII", sport, dport, 1, 0)
    crc = _crc32c(common + chunk)
    common = common[:8] + struct.pack("<I", crc)
    return ipv4(132, src, dst, common + chunk)


def mac_nr_rar_frame(mac_pdu: bytes, rnti: int = 0x0010) -> bytes:
    """Wrap MAC-NR PDU with Wireshark mac_nr_udp heuristic framing (review/r3_mac_framing.py).

    Tag 0x02: RNTI (2 bytes Big-Endian)
    Tag 0x01: MAC PDU payload
    """
    header = b"mac-nr" + bytes([2, 1, 2]) + b"\x02" + rnti.to_bytes(2, "big") + b"\x01"
    return header + mac_pdu


def mac_lte_rar_frame(mac_pdu: bytes, rnti: int = 0x0002) -> bytes:
    """Wrap MAC-LTE PDU with Wireshark mac_lte_udp heuristic framing."""
    header = b"mac-lte" + bytes([1, 1, 2]) + b"\x02" + rnti.to_bytes(2, "big") + b"\x01"
    return header + mac_pdu


class PcapNGWriter:
    """Thread-safe PCAPNG stream writer with timestamp resolution and block flushing."""

    def __init__(self, file_path: Union[str, os.PathLike]):
        self.file_path = str(file_path)
        os.makedirs(os.path.dirname(os.path.abspath(self.file_path)), exist_ok=True)
        self.f = open(self.file_path, "wb")
        self._interfaces: Dict[int, int] = {}

        # 1. Section Header Block (SHB)
        # Magic: 0x1A2B3C4D, Major: 1, Minor: 0, Section Length: -1
        shb_body = struct.pack("<IHHq", 0x1A2B3C4D, 1, 0, -1)
        self.f.write(_blk(0x0A0D0D0A, shb_body))
        self.f.flush()

    def _get_or_create_if(self, linktype: int) -> int:
        """Return or declare Interface Description Block (IDB) for given linktype."""
        if linktype not in self._interfaces:
            if_id = len(self._interfaces)
            self._interfaces[linktype] = if_id

            # IDB: Linktype (2B), Reserved (2B), SnapLen (4B)
            # Option 9: if_tsresol = 3 (10^-3 s, milliseconds)
            tsresol_opt = struct.pack("<HH", 9, 1) + b"\x03\x00\x00\x00"
            end_opt = struct.pack("<HH", 0, 0)
            idb_body = struct.pack("<HHI", linktype, 0, 65535) + tsresol_opt + end_opt
            self.f.write(_blk(1, idb_body))
            self.f.flush()
        return self._interfaces[linktype]

    def write_pkt(
        self,
        linktype: int,
        data: bytes,
        ts_ms: int = 0,
        comment: Optional[str] = None,
    ) -> None:
        """Write Enhanced Packet Block (EPB) with optional timestamp and comment."""
        if_id = self._get_or_create_if(linktype)
        ts = int(ts_ms) if ts_ms >= 0 else 0
        ts_high = (ts >> 32) & 0xFFFFFFFF
        ts_low = ts & 0xFFFFFFFF

        caplen = len(data)
        origlen = len(data)

        options = b""
        if comment:
            c_bytes = comment.encode("utf-8")
            pad_len = (-len(c_bytes)) % 4
            c_padded = c_bytes + (b"\x00" * pad_len if pad_len else b"")
            options += struct.pack("<HH", 1, len(c_bytes)) + c_padded
        if options:
            options += struct.pack("<HH", 0, 0)

        # EPB header: Interface ID (4B), Timestamp High (4B), Timestamp Low (4B), CapLen (4B), OrigLen (4B)
        epb_hdr = struct.pack("<IIIII", if_id, ts_high, ts_low, caplen, origlen)

        # Body = Header + Data (padded to 4) + Options
        pad_data = (-len(data)) % 4
        padded_data = data + (b"\x00" * pad_data if pad_data else b"")

        body = epb_hdr + padded_data + options
        self.f.write(_blk(6, body))
        self.f.flush()

    def write_event(self, event: Dict[str, Any]) -> int:
        """Encapsulate and write a TraceEvent v1 record according to PLAN §2.2.

        Returns:
            Number of PCAP frames written (0 for phy events, 1 for normal, 2 for SMC NAS).
        """
        kind = event.get("kind", "msg")
        name = event.get("name", "")

        # 1. Skip Msg1 PRACH Preamble (PHY/Radio Event) per PLAN §2.2
        if kind == "phy" or "Preamble" in name or name == "PRACH Msg1" or name.startswith("Msg1"):
            return 0

        proto = event.get("proto", "").lower()
        iface = event.get("iface", "")
        channel = event.get("channel") or ""
        ts_ms = event.get("ts_sim_ms", 0)

        raw_hex = event.get("raw_hex", "")
        if not raw_hex:
            return 0

        try:
            raw_bytes = unhexlify(raw_hex)
        except Exception:
            return 0

        src_ip = resolve_ip(event.get("src", ""), fallback_last_octet=2)
        dst_ip = resolve_ip(event.get("dst", ""), fallback_last_octet=5)

        # Extract L4 port overrides if provided
        l4 = event.get("l4") or {}
        l4_ppid = l4.get("ppid")

        # -------------------------------------------------------------
        # Protocol Dispatch per PLAN §2.2
        # -------------------------------------------------------------
        # A. RRC Protocols (NR RRC and LTE RRC)
        if proto in ("nr-rrc", "lte-rrc") or "rrc" in proto:
            dissector = channel if channel else proto
            pdu_data = exported_pdu(dissector, raw_bytes)
            self.write_pkt(LINKTYPE_WIRESHARK_UPPER_PDU, pdu_data, ts_ms=ts_ms)
            return 1

        # B. Standalone NAS Protocols
        if proto in ("nas-5gs", "nas-eps"):
            # Check if this is post-SMC with plaintext provided
            plain_hex = event.get("plain_hex")
            if plain_hex and plain_hex != raw_hex:
                # Frame 1: Encrypted wire frame
                pdu_enc = exported_pdu(proto, raw_bytes)
                self.write_pkt(LINKTYPE_WIRESHARK_UPPER_PDU, pdu_enc, ts_ms=ts_ms)
                # Frame 2: Plaintext with comment 'plaintext'
                try:
                    plain_bytes = unhexlify(plain_hex)
                    pdu_plain = exported_pdu(proto, plain_bytes)
                    self.write_pkt(
                        LINKTYPE_WIRESHARK_UPPER_PDU,
                        pdu_plain,
                        ts_ms=ts_ms,
                        comment="plaintext",
                    )
                    return 2
                except Exception:
                    return 1

            pdu_data = exported_pdu(proto, raw_bytes)
            self.write_pkt(LINKTYPE_WIRESHARK_UPPER_PDU, pdu_data, ts_ms=ts_ms)
            return 1

        # C. MAC Layer (MAC-NR and MAC-LTE RAR)
        if proto in ("mac", "mac-nr", "mac-lte") or "RAR" in name:
            if "lte" in proto or "lte" in name.lower():
                framed = mac_lte_rar_frame(raw_bytes)
            else:
                framed = mac_nr_rar_frame(raw_bytes)
            packet = udp(src_ip, dst_ip, 40000, 9999, framed)
            self.write_pkt(LINKTYPE_ETHERNET, packet, ts_ms=ts_ms)
            return 1

        # D. SCTP-based Application Protocols: NGAP (PPID 60), S1AP (18), XnAP (61), X2AP (27)
        if proto == "ngap" or iface == "N2":
            ppid = l4_ppid if l4_ppid is not None else 60
            packet = sctp(src_ip, dst_ip, 38412, 38412, ppid, raw_bytes)
            self.write_pkt(LINKTYPE_ETHERNET, packet, ts_ms=ts_ms)
            return 1

        if proto == "s1ap" or iface == "S1-MME":
            ppid = l4_ppid if l4_ppid is not None else 18
            packet = sctp(src_ip, dst_ip, 36412, 36412, ppid, raw_bytes)
            self.write_pkt(LINKTYPE_ETHERNET, packet, ts_ms=ts_ms)
            return 1

        if proto in ("xnap", "xn"):
            ppid = l4_ppid if l4_ppid is not None else 61
            packet = sctp(src_ip, dst_ip, 38422, 38422, ppid, raw_bytes)
            self.write_pkt(LINKTYPE_ETHERNET, packet, ts_ms=ts_ms)
            return 1

        if proto in ("x2ap", "x2"):
            ppid = l4_ppid if l4_ppid is not None else 27
            packet = sctp(src_ip, dst_ip, 36422, 36422, ppid, raw_bytes)
            self.write_pkt(LINKTYPE_ETHERNET, packet, ts_ms=ts_ms)
            return 1

        # E. PFCP (UDP 8805)
        if proto == "pfcp" or iface == "N4":
            packet = udp(src_ip, dst_ip, 8805, 8805, raw_bytes)
            self.write_pkt(LINKTYPE_ETHERNET, packet, ts_ms=ts_ms)
            return 1

        # F. GTP-U (UDP 2152)
        if proto in ("gtpu", "gtp-u", "gtp"):
            packet = udp(src_ip, dst_ip, 2152, 2152, raw_bytes)
            self.write_pkt(LINKTYPE_ETHERNET, packet, ts_ms=ts_ms)
            return 1

        # G. GTPv2-C (UDP 2123)
        if proto in ("gtpv2", "gtpv2-c"):
            packet = udp(src_ip, dst_ip, 2123, 2123, raw_bytes)
            self.write_pkt(LINKTYPE_ETHERNET, packet, ts_ms=ts_ms)
            return 1

        # H. SBI (HTTP/1.1 over TCP 80)
        if proto in ("http", "sbi") or iface == "SBI":
            # If payload already starts with HTTP, write directly
            if raw_bytes.startswith((b"GET ", b"POST ", b"PUT ", b"DELETE ", b"PATCH ", b"HTTP/1.")):
                http_payload = raw_bytes
            else:
                # Wrap JSON payload into standard HTTP POST
                http_payload = (
                    b"POST /sbi-service/v1/resource HTTP/1.1\r\n"
                    b"Host: 127.0.0.8\r\n"
                    b"Content-Type: application/json\r\n"
                    b"Content-Length: " + str(len(raw_bytes)).encode() + b"\r\n\r\n" + raw_bytes
                )
            packet = tcp(src_ip, dst_ip, 50000, 80, 100, 1, 0x18, http_payload)
            self.write_pkt(LINKTYPE_ETHERNET, packet, ts_ms=ts_ms)
            return 1

        # I. Diameter (TCP 3868)
        if proto == "diameter":
            packet = tcp(src_ip, dst_ip, 50000, 3868, 100, 1, 0x18, raw_bytes)
            self.write_pkt(LINKTYPE_ETHERNET, packet, ts_ms=ts_ms)
            return 1

        # J. SIP (UDP 5060)
        if proto == "sip":
            packet = udp(src_ip, dst_ip, 5060, 5060, raw_bytes)
            self.write_pkt(LINKTYPE_ETHERNET, packet, ts_ms=ts_ms)
            return 1

        # Default fallback: Exported PDU with proto as dissector name
        pdu_data = exported_pdu(proto or "data", raw_bytes)
        self.write_pkt(LINKTYPE_WIRESHARK_UPPER_PDU, pdu_data, ts_ms=ts_ms)
        return 1

    def close(self) -> None:
        """Flush and close PCAPNG file."""
        if hasattr(self, "f") and self.f and not self.f.closed:
            try:
                self.f.flush()
                self.f.close()
            except Exception:
                pass
