"""GTPv1-U (GTP-U) and 5G PDU Session Container Codec.

References:
- 3GPP TS 29.281: General Packet Radio System (GPRS) Tunnelling Protocol User Plane (GTPv1-U).
  - §5.1 GTP-U header
  - §5.2 GTP-U Extension Headers
  - §5.2.1 Extension Header Types (0x85 = PDU Session Container)
- 3GPP TS 38.415: PDU Session User Plane Protocol.
  - §5.5.2.1 DL PDU SESSION INFORMATION (PDU Type = 0)
  - §5.5.2.2 UL PDU SESSION INFORMATION (PDU Type = 1)
"""

from __future__ import annotations

import struct
from typing import Any, Dict, List, Optional, Tuple

# GTP-U UDP Port (TS 29.281 §4.4.2)
GTPU_PORT = 2152

# GTP-U Message Types (TS 29.281 §6.1)
GTPU_MSG_TYPE_ECHO_REQ = 1
GTPU_MSG_TYPE_ECHO_RESP = 2
GTPU_MSG_TYPE_ERROR_IND = 26
GTPU_MSG_TYPE_END_MARKER = 254
GTPU_MSG_TYPE_GPDU = 255

# Extension Header Types (TS 29.281 §5.2.1)
EXT_HDR_NO_MORE = 0x00
EXT_HDR_PDU_SESSION_CONTAINER = 0x85

# PDU Session Container PDU Types (TS 38.415 §5.5.2)
PDU_TYPE_DL_USER_DATA = 0  # DL PDU SESSION INFORMATION (§5.5.2.1)
PDU_TYPE_UL_USER_DATA = 1  # UL PDU SESSION INFORMATION (§5.5.2.2)


def encode_gtpu(
    teid: int,
    payload: bytes,
    qfi: Optional[int] = 1,
    is_dl: bool = False,
    msg_type: int = GTPU_MSG_TYPE_GPDU,
    seq_num: int = 0,
) -> bytes:
    """Encode a GTP-U packet according to TS 29.281 and TS 38.415.

    Args:
        teid: Tunnel Endpoint Identifier (32 bits).
        payload: User plane payload (e.g. IPv4 packet).
        qfi: QoS Flow Identifier (0..63) for PDU Session Container. If None, no extension header.
        is_dl: True for DL PDU SESSION INFORMATION (Type 0), False for UL (Type 1).
        msg_type: GTP-U message type (default 255 for G-PDU).
        seq_num: Sequence number if S=1 or E=1 (default 0).

    Returns:
        Encoded GTP-U datagram bytes.
    """
    if qfi is not None:
        # Octet 1: Version=1 (bits 7-5: 001), PT=1 (bit 4: 1), Reserved=0 (bit 3: 0),
        #          E=1 (bit 2: 1), S=0 (bit 1: 0), PN=0 (bit 0: 0) -> 0x34
        flags = 0x34

        # Extension Header: PDU Session Container (TS 38.415 §5.5.2)
        # Length in 4-octet units: 1 unit = 4 octets
        pdu_type = PDU_TYPE_DL_USER_DATA if is_dl else PDU_TYPE_UL_USER_DATA
        ext_hdr = bytearray()
        ext_hdr.append(1)  # Length: 1 (4 octets total)
        ext_hdr.append((pdu_type & 0x0F) << 4)  # PDU Type (bits 7..4), flags=0 (bits 3..0)
        ext_hdr.append(qfi & 0x3F)  # Spare (bit 7), RQI (bit 6), QFI (bits 5..0)
        ext_hdr.append(EXT_HDR_NO_MORE)  # Next Extension Header Type: 0x00

        # Optional fields following mandatory 8 octets:
        # Octet 9-10: Sequence number (0 or seq_num)
        # Octet 11: N-PDU number (0)
        # Octet 12: Next extension header type (0x85)
        opt_fields = struct.pack(">HBB", seq_num, 0, EXT_HDR_PDU_SESSION_CONTAINER)

        # Length field: total octets following the mandatory 8 octets
        # = len(opt_fields) + len(ext_hdr) + len(payload)
        length = len(opt_fields) + len(ext_hdr) + len(payload)
        hdr = struct.pack(">BBHI", flags, msg_type, length, teid)
        return hdr + opt_fields + bytes(ext_hdr) + payload
    else:
        # No optional fields or extension headers: flags = 0x30 (Ver=1, PT=1)
        flags = 0x30
        length = len(payload)
        hdr = struct.pack(">BBHI", flags, msg_type, length, teid)
        return hdr + payload


def decode_gtpu(data: bytes) -> Dict[str, Any]:
    """Decode a GTP-U packet.

    Raises:
        ValueError: If datagram is truncated or malformed.
    """
    if len(data) < 8:
        raise ValueError(f"GTP-U packet too short: {len(data)} bytes (minimum 8)")

    flags = data[0]
    version = (flags >> 5) & 0x07
    if version != 1:
        raise ValueError(f"Unsupported GTP version: {version} (expected 1)")

    pt = (flags >> 4) & 0x01
    has_e = bool((flags >> 2) & 0x01)
    has_s = bool((flags >> 1) & 0x01)
    has_pn = bool(flags & 0x01)

    msg_type = data[1]
    length = struct.unpack(">H", data[2:4])[0]
    teid = struct.unpack(">I", data[4:8])[0]

    seq_num = 0
    npdu = 0
    next_ext = 0
    qfi: Optional[int] = None
    pdu_type: Optional[int] = None
    extensions: List[Dict[str, Any]] = []

    offset = 8
    if has_e or has_s or has_pn:
        if len(data) < 12:
            raise ValueError("GTP-U packet truncated optional fields")
        seq_num = struct.unpack(">H", data[8:10])[0]
        npdu = data[10]
        next_ext = data[11]
        offset = 12

        while next_ext != EXT_HDR_NO_MORE and offset < len(data):
            curr_type = next_ext
            ext_len_units = data[offset]
            ext_len_bytes = ext_len_units * 4
            if ext_len_bytes == 0 or offset + ext_len_bytes > len(data):
                break
            ext_data = data[offset : offset + ext_len_bytes]
            next_ext = ext_data[-1] if len(ext_data) >= 4 else EXT_HDR_NO_MORE

            if curr_type == EXT_HDR_PDU_SESSION_CONTAINER and len(ext_data) >= 4:
                pdu_type = (ext_data[1] >> 4) & 0x0F
                qfi = ext_data[2] & 0x3F

            extensions.append({
                "type": curr_type,
                "len_units": ext_len_units,
                "data": ext_data,
            })
            offset += ext_len_bytes

    payload = data[offset:]

    return {
        "version": version,
        "pt": pt,
        "msg_type": msg_type,
        "length": length,
        "teid": teid,
        "seq_num": seq_num,
        "npdu": npdu,
        "qfi": qfi,
        "pdu_type": pdu_type,
        "extensions": extensions,
        "payload": payload,
    }
