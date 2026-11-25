"""5GS Session Management (5GSM) message builder and dissector (3GPP TS 24.501).

Implements codec functions for:
- PDU Session Establishment Request (§8.3.1)
- PDU Session Establishment Accept (§8.3.2)
- PDU Session Establishment Reject (§8.3.3)
- UL NAS Transport container (§8.2.10)
- DL NAS Transport container (§8.2.11)
- Authorized QoS rules (§9.11.4.13), Session-AMBR (§9.11.4.14), PDU Address (§9.11.4.11)

Uses standard 3GPP IE encodings for Wireshark/tshark dissection without malformed errors.
"""

import logging
import socket
import struct
from typing import Any, Dict, List, Optional, Tuple, Union

import pycrate_mobile.TS24501_IE as ies5g
from emu5g.common.asn1_lock import GLOBAL_ASN1_LOCK

logger = logging.getLogger(__name__)

# Protocol Discriminators
EPD_5GS_SESSION_MGMT = 0x2E  # 5GSM (TS 24.501 §9.2)
EPD_5GS_MOBILITY_MGMT = 0x7E  # 5GMM (TS 24.501 §9.2)

# Message Types (TS 24.501 §9.7, §9.8)
MSG_TYPE_UL_NAS_TRANSPORT = 0x67  # UL NAS Transport (5GMM)
MSG_TYPE_DL_NAS_TRANSPORT = 0x68  # DL NAS Transport (5GMM)
MSG_TYPE_PDU_SESSION_ESTAB_REQ = 0xC1  # PDU Session Establishment Request (5GSM)
MSG_TYPE_PDU_SESSION_ESTAB_ACC = 0xC2  # PDU Session Establishment Accept (5GSM)
MSG_TYPE_PDU_SESSION_ESTAB_REJ = 0xC3  # PDU Session Establishment Reject (5GSM)
MSG_TYPE_PDU_SESSION_MODIF_REQ = 0xC9  # PDU Session Modification Request (5GSM)
MSG_TYPE_PDU_SESSION_MODIF_REJ = 0xCA  # PDU Session Modification Reject (5GSM)
MSG_TYPE_PDU_SESSION_MODIF_CMD = 0xCB  # PDU Session Modification Command (5GSM)
MSG_TYPE_PDU_SESSION_MODIF_CPL = 0xCC  # PDU Session Modification Complete (5GSM)
MSG_TYPE_PDU_SESSION_MODIF_CMD_REJ = 0xCD  # PDU Session Modification Command Reject (5GSM)
MSG_TYPE_PDU_SESSION_RELEASE_REQ = 0xD1  # PDU Session Release Request (5GSM)
MSG_TYPE_PDU_SESSION_RELEASE_REJ = 0xD2  # PDU Session Release Reject (5GSM)
MSG_TYPE_PDU_SESSION_RELEASE_CMD = 0xD3  # PDU Session Release Command (5GSM)
MSG_TYPE_PDU_SESSION_RELEASE_CPL = 0xD4  # PDU Session Release Complete (5GSM)

# Payload Container Types (TS 24.501 §9.11.3.40)
PAYLOAD_CONTAINER_N1_SM_INFO = 0x01

# Request Types (TS 24.501 §9.11.3.47)
REQ_TYPE_INITIAL_REQUEST = 0x01
REQ_TYPE_EXISTING_PDU_SESSION = 0x02

# 5GSM Causes (TS 24.501 §9.11.4.2)
CAUSE_INSUFFICIENT_RESOURCES = 26  # #26
CAUSE_MISSING_OR_UNKNOWN_DNN = 27  # #27
CAUSE_UNKNOWN_PDU_SESSION_TYPE = 28
CAUSE_USER_AUTHENTICATION_FAILED = 29
CAUSE_REQUEST_REJECTED_UNSPECIFIED = 31
CAUSE_SERVICE_OPTION_NOT_SUPPORTED = 32
CAUSE_REGULAR_DEACTIVATION = 36  # #36
CAUSE_INVALID_PDU_SESSION_IDENTITY = 43  # #43
CAUSE_INVALID_PTI_VALUE = 81
CAUSE_SEMANTIC_ERRORS_IN_PACKET_FILTER = 83
CAUSE_SYNTACTICAL_ERROR_IN_PACKET_FILTER = 84

# IE identifiers in 5GSM / 5GMM
IEI_PDU_SESSION_ID = 0x12  # Type 3 (TV, 2 octets) in UL/DL NAS Transport
IEI_S_NSSAI = 0x22  # Type 4 (TLV) in UL NAS Transport
IEI_DNN = 0x25  # Type 4 (TLV) in UL NAS Transport & 5GSM Accept
IEI_5GSM_CAUSE = 0x59  # Type 3 (TV, 2 octets) in 5GSM Reject/Accept
IEI_PDU_ADDRESS = 0x29  # Type 4 (TLV) in 5GSM Accept
IEI_AUTHORIZED_QOS_FLOW_DESCRIPTIONS = 0x79  # Type 6 (TLV-E) in 5GSM Accept/ModifCmd
IEI_AUTHORIZED_QOS_RULES = 0x7A  # Type 6 (TLV-E) in 5GSM Accept/ModifCmd
IEI_SESSION_AMBR = 0x2A  # Type 4 (TLV) in 5GSM Accept


# ---------------------------------------------------------------------------
# Helper Encoders for 5GSM Information Elements
# ---------------------------------------------------------------------------

def encode_dnn(dnn_str: str) -> bytes:
    """Encode Domain Name String as APN/DNN labels (RFC 1035 / TS 23.003)."""
    parts = dnn_str.split(".")
    buf = bytearray()
    for part in parts:
        b = part.encode("ascii")
        buf.append(len(b))
        buf.extend(b)
    return bytes(buf)


def decode_dnn(raw: bytes) -> str:
    """Decode APN/DNN labels into domain string."""
    labels = []
    idx = 0
    while idx < len(raw):
        length = raw[idx]
        idx += 1
        if length == 0:
            break
        labels.append(raw[idx : idx + length].decode("ascii", errors="replace"))
        idx += length
    return ".".join(labels)


def build_authorized_qos_rules(
    rule_id: int = 1,
    qfi: int = 1,
    precedence: int = 255,
    op_code: int = 1,
    dqr: Optional[int] = None,
) -> bytes:
    """Build Authorized QoS rules IE (TS 24.501 ?9.11.4.13).

    Supports creating a QoS rule (op_code=1) or deleting an existing rule (op_code=2).
    Returns:
        Raw bytes for QoS rules value (container length 2 bytes + rule content).
    """
    if op_code == 2:
        with GLOBAL_ASN1_LOCK:
            qr = ies5g.QoSRules()
            qr.set_val([{"ID": rule_id & 0xFF, "OpCode": 2, "DQR": 0, "PktFilterList": []}])
            raw_rule = qr.to_bytes()
        return struct.pack(">H", len(raw_rule)) + raw_rule

    if dqr is None:
        dqr = 1 if qfi == 1 else 0

    rule_buf = bytearray()
    rule_buf.append(rule_id & 0xFF)

    cbuf = bytearray()
    # OpCode (3 bits) | DQR (1 bit) | Number of packet filters = 1 (4 bits)
    cbuf.append(((op_code & 0x07) << 5) | ((dqr & 0x01) << 4) | 0x01)

    # Packet filter list: bidirectional (11) | packet filter id = 1
    cbuf.append(0x31)
    cbuf.append(1)  # Length
    cbuf.append(0x01)  # Match-all component

    # QoS rule precedence (1 octet) & Segregation/QFI (1 octet)
    cbuf.append(precedence & 0xFF)
    cbuf.append(qfi & 0x3F)

    rule_buf.extend(struct.pack(">H", len(cbuf)))
    rule_buf.extend(cbuf)

    return struct.pack(">H", len(rule_buf)) + bytes(rule_buf)


def build_authorized_qos_flow_descriptions(
    flows: List[Dict[str, Any]],
) -> bytes:
    """Build Authorized QoS flow descriptions IE value (TS 24.501 ?9.11.4.12).

    Returns 2-byte TLV-E length prefix + QoSFlowDesc payload.
    """
    items: List[Dict[str, Any]] = []
    for fl in flows:
        op_code = int(fl.get("op_code", 1))
        qfi = int(fl.get("qfi", 2)) & 0x3F
        if op_code == 2:
            items.append({"QFI": qfi, "OpCode": 2, "E": 0, "Params": []})
            continue
        params: List[Dict[str, Any]] = [
            {"Type": 1, "Content": int(fl.get("five_qi", 1))},
        ]
        if fl.get("gfbr_ul_kbps") is not None or fl.get("gfbr_kbps") is not None:
            gfbr_ul = int(fl.get("gfbr_ul_kbps", fl.get("gfbr_kbps", 64)))
            gfbr_dl = int(fl.get("gfbr_dl_kbps", fl.get("gfbr_kbps", 64)))
            params.append({"Type": 2, "Content": {"Unit": 1, "Value": gfbr_ul}})
            params.append({"Type": 3, "Content": {"Unit": 1, "Value": gfbr_dl}})
        if fl.get("mfbr_ul_kbps") is not None or fl.get("mfbr_kbps") is not None:
            mfbr_ul = int(fl.get("mfbr_ul_kbps", fl.get("mfbr_kbps", 128)))
            mfbr_dl = int(fl.get("mfbr_dl_kbps", fl.get("mfbr_kbps", 128)))
            params.append({"Type": 4, "Content": {"Unit": 1, "Value": mfbr_ul}})
            params.append({"Type": 5, "Content": {"Unit": 1, "Value": mfbr_dl}})
        items.append({"QFI": qfi, "OpCode": op_code, "E": 1, "Params": params})

    with GLOBAL_ASN1_LOCK:
        qfd = ies5g.QoSFlowDesc()
        qfd.set_val(items)
        raw_qfd = qfd.to_bytes()
    return struct.pack(">H", len(raw_qfd)) + raw_qfd


def build_session_ambr(
    dl_mbps: int = 100,
    ul_mbps: int = 50,
) -> bytes:
    """Build Session-AMBR IE value (TS 24.501 §9.11.4.14).

    Unit 0x06 = 1 Mbps.
    """
    # Octet 3: Unit for DL (0x06 = 1 Mbps)
    # Octet 4-5: Value for DL
    # Octet 6: Unit for UL (0x06 = 1 Mbps)
    # Octet 7-8: Value for UL
    return bytes([
        0x06,
        (dl_mbps >> 8) & 0xFF,
        dl_mbps & 0xFF,
        0x06,
        (ul_mbps >> 8) & 0xFF,
        ul_mbps & 0xFF,
    ])


def build_pdu_address_ipv4(ip_str: str) -> bytes:
    """Build PDU address IE value (TS 24.501 §9.11.4.11).

    Octet 3: spare (5 bits) + PDU session type value (3 bits): 1 = IPv4
    Octet 4-7: IPv4 address (4 octets)
    """
    ip_bytes = socket.inet_aton(ip_str)
    return bytes([0x01]) + ip_bytes


# ---------------------------------------------------------------------------
# 5GSM Message Builders
# ---------------------------------------------------------------------------

def build_pdu_session_establishment_request(
    pdu_session_id: int = 1,
    pti: int = 1,
    pdu_session_type: int = 1,  # 1 = IPv4
    ssc_mode: int = 1,  # 1 = SSC mode 1
) -> bytes:
    """Build PDU Session Establishment Request (TS 24.501 §8.3.1).

    Mandatory fields:
    - Extended Protocol Discriminator: 0x2E (5GSM)
    - PDU Session ID: 1 octet (1..15)
    - Procedure Transaction Identity: 1 octet
    - Message Type: 0xC1
    - Integrity protection maximum data rate: 2 octets (0xFF, 0xFF = full rate)
    Optional IEs:
    - PDU session type (IEI 0x9-, half octet)
    - SSC mode (IEI 0xA-, half octet)
    """
    if pdu_session_id < 1 or pdu_session_id > 15:
        raise ValueError(f"pdu_session_id must be in range 1..15, got {pdu_session_id}")


    buf = bytearray()
    buf.append(EPD_5GS_SESSION_MGMT)
    buf.append(pdu_session_id & 0xFF)
    buf.append(pti & 0xFF)
    buf.append(MSG_TYPE_PDU_SESSION_ESTAB_REQ)

    # Integrity protection maximum data rate (M, 2 octets, §9.11.4.7)
    # 0xFF = full rate for UL, 0xFF = full rate for DL
    buf.append(0xFF)
    buf.append(0xFF)

    # PDU session type (O, Type 1, IEI 0x9) | SSC mode (O, Type 1, IEI 0xA)
    # Can be separate half octets: 0x91, 0xA1
    buf.append(0x90 | (pdu_session_type & 0x07))
    buf.append(0xA0 | (ssc_mode & 0x07))

    return bytes(buf)


def decode_pdu_session_establishment_request(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode PDU Session Establishment Request."""
    if len(raw_bytes) < 6:
        raise ValueError(f"PDU Session Establishment Request too short: {len(raw_bytes)} bytes")

    epd = raw_bytes[0]
    pdu_session_id = raw_bytes[1]
    pti = raw_bytes[2]
    msg_type = raw_bytes[3]

    if epd != EPD_5GS_SESSION_MGMT:
        raise ValueError(f"Invalid EPD for 5GSM: 0x{epd:02X}")
    if msg_type != MSG_TYPE_PDU_SESSION_ESTAB_REQ:
        raise ValueError(f"Invalid message type for PDU Session Estab Req: 0x{msg_type:02X}")

    max_dr_ul = raw_bytes[4]
    max_dr_dl = raw_bytes[5]

    pdu_session_type = 1
    ssc_mode = 1

    idx = 6
    while idx < len(raw_bytes):
        octet = raw_bytes[idx]
        iei = (octet >> 4) & 0x0F
        val = octet & 0x0F
        if iei == 0x09:  # PDU session type
            pdu_session_type = val
            idx += 1
        elif iei == 0x0A:  # SSC mode
            ssc_mode = val
            idx += 1
        else:
            idx += 1

    return {
        "epd": epd,
        "pdu_session_id": pdu_session_id,
        "pti": pti,
        "msg_type": msg_type,
        "max_data_rate": (max_dr_ul, max_dr_dl),
        "pdu_session_type": pdu_session_type,
        "ssc_mode": ssc_mode,
    }


def build_pdu_session_establishment_accept(
    pdu_session_id: int = 1,
    pti: int = 1,
    pdu_session_type: int = 1,  # 1 = IPv4
    ssc_mode: int = 1,
    ue_ip: Optional[str] = None,
    qfi: int = 1,
    dl_mbps: int = 100,
    ul_mbps: int = 50,
    dnn: Optional[str] = "internet",
    sst: Optional[int] = 1,
    pdu_address_ipv4: Optional[str] = None,
    s_nssai: Optional[int] = None,
    session_ambr_dl_kbps: Optional[int] = None,
    session_ambr_ul_kbps: Optional[int] = None,
    **kwargs: Any,
) -> bytes:
    """Build PDU Session Establishment Accept (TS 24.501 §8.3.2).

    Mandatory fields:
    - EPD: 0x2E
    - PDU Session ID: 1 octet
    - PTI: 1 octet
    - Message Type: 0xC2
    - Selected PDU session type & Selected SSC mode: 1 octet (0x11)
    - Authorized QoS rules (M, LV-E)
    - Session-AMBR (M, LV)
    Optional fields:
    - PDU Address (IEI 0x29, TLV)
    - DNN (IEI 0x25, TLV)
    - S-NSSAI (IEI 0x22, TLV)
    """
    if pdu_session_id < 1 or pdu_session_id > 15:
        raise ValueError(f"pdu_session_id must be in range 1..15, got {pdu_session_id}")

    actual_ip = pdu_address_ipv4 or ue_ip or "10.45.0.2"
    actual_sst = s_nssai if s_nssai is not None else sst
    if session_ambr_dl_kbps is not None:
        dl_mbps = max(1, session_ambr_dl_kbps // 1000)
    if session_ambr_ul_kbps is not None:
        ul_mbps = max(1, session_ambr_ul_kbps // 1000)

    buf = bytearray()
    buf.append(EPD_5GS_SESSION_MGMT)
    buf.append(pdu_session_id & 0xFF)
    buf.append(pti & 0xFF)
    buf.append(MSG_TYPE_PDU_SESSION_ESTAB_ACC)

    # Selected PDU session type & Selected SSC mode (M, 1 octet)
    # Bit 8-5: spare (0) | Selected SSC mode (bits 3-1)
    # Bit 4-1: Selected PDU session type
    type_and_ssc = ((ssc_mode & 0x07) << 4) | (pdu_session_type & 0x07)
    buf.append(type_and_ssc)

    # Authorized QoS rules (M, LV-E, 2-byte length)
    qos_rules_bytes = build_authorized_qos_rules(rule_id=1, qfi=qfi, precedence=255)
    buf.extend(qos_rules_bytes)

    # Session-AMBR (M, LV, 1-byte length)
    ambr_bytes = build_session_ambr(dl_mbps=dl_mbps, ul_mbps=ul_mbps)
    buf.append(len(ambr_bytes))
    buf.extend(ambr_bytes)

    # PDU address (O, IEI 0x29, TLV)
    if actual_ip:
        pdu_addr_val = build_pdu_address_ipv4(actual_ip)
        buf.append(IEI_PDU_ADDRESS)
        buf.append(len(pdu_addr_val))
        buf.extend(pdu_addr_val)

    # DNN (O, IEI 0x25, TLV)
    if dnn:
        dnn_val = encode_dnn(dnn)
        buf.append(IEI_DNN)
        buf.append(len(dnn_val))
        buf.extend(dnn_val)

    # S-NSSAI (O, IEI 0x22, TLV)
    if actual_sst is not None:
        buf.append(IEI_S_NSSAI)
        buf.append(1)  # Length
        buf.append(actual_sst & 0xFF)

    return bytes(buf)


def decode_pdu_session_establishment_accept(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode PDU Session Establishment Accept."""
    if len(raw_bytes) < 5:
        raise ValueError(f"PDU Session Establishment Accept too short: {len(raw_bytes)} bytes")

    epd = raw_bytes[0]
    pdu_session_id = raw_bytes[1]
    pti = raw_bytes[2]
    msg_type = raw_bytes[3]

    if epd != EPD_5GS_SESSION_MGMT:
        raise ValueError(f"Invalid EPD for 5GSM: 0x{epd:02X}")
    if msg_type != MSG_TYPE_PDU_SESSION_ESTAB_ACC:
        raise ValueError(f"Invalid message type for PDU Session Estab Accept: 0x{msg_type:02X}")

    type_and_ssc = raw_bytes[4]
    pdu_session_type = type_and_ssc & 0x07
    ssc_mode = (type_and_ssc >> 4) & 0x07

    idx = 5
    # Authorized QoS rules (2 octets length)
    qos_rules_len = struct.unpack(">H", raw_bytes[idx : idx + 2])[0]
    idx += 2
    qos_rules_raw = raw_bytes[idx : idx + qos_rules_len]
    idx += qos_rules_len

    # Parse QFI from rule
    rule_qfi = 1
    if len(qos_rules_raw) >= 4:
        rule_qfi = qos_rules_raw[-1] & 0x3F

    # Session-AMBR (1 octet length)
    ambr_len = raw_bytes[idx]
    idx += 1
    ambr_raw = raw_bytes[idx : idx + ambr_len]
    idx += ambr_len

    ue_ip = None
    dnn = None
    sst = None

    # Parse remaining optional TLV IEs
    while idx < len(raw_bytes):
        iei = raw_bytes[idx]
        idx += 1
        if iei == IEI_PDU_ADDRESS:
            length = raw_bytes[idx]
            idx += 1
            addr_bytes = raw_bytes[idx : idx + length]
            idx += length
            if len(addr_bytes) == 5 and addr_bytes[0] == 1:
                ue_ip = socket.inet_ntoa(addr_bytes[1:])
        elif iei == IEI_DNN:
            length = raw_bytes[idx]
            idx += 1
            dnn_bytes = raw_bytes[idx : idx + length]
            idx += length
            dnn = decode_dnn(dnn_bytes)
        elif iei == IEI_S_NSSAI:
            length = raw_bytes[idx]
            idx += 1
            snssai_bytes = raw_bytes[idx : idx + length]
            idx += length
            if length >= 1:
                sst = snssai_bytes[0]
        else:
            # Skip unknown TLV
            if idx < len(raw_bytes):
                length = raw_bytes[idx]
                idx += 1 + length

    return {
        "epd": epd,
        "pdu_session_id": pdu_session_id,
        "pti": pti,
        "msg_type": msg_type,
        "pdu_session_type": pdu_session_type,
        "ssc_mode": ssc_mode,
        "qfi": rule_qfi,
        "ue_ip": ue_ip,
        "dnn": dnn,
        "sst": sst,
    }


def build_pdu_session_establishment_reject(
    pdu_session_id: int = 1,
    pti: int = 1,
    cause: Optional[int] = None,
    cause_value: Optional[int] = None,
) -> bytes:
    """Build PDU Session Establishment Reject (TS 24.501 §8.3.3).

    Mandatory fields:
    - EPD: 0x2E
    - PDU Session ID: 1 octet
    - PTI: 1 octet
    - Message Type: 0xC3
    - 5GSM Cause: 1 octet (§9.11.4.2)
    """
    actual_cause = cause if cause is not None else (cause_value if cause_value is not None else CAUSE_MISSING_OR_UNKNOWN_DNN)
    if pdu_session_id < 1 or pdu_session_id > 15:
        raise ValueError(f"pdu_session_id must be in range 1..15, got {pdu_session_id}")


    buf = bytearray()
    buf.append(EPD_5GS_SESSION_MGMT)
    buf.append(pdu_session_id & 0xFF)
    buf.append(pti & 0xFF)
    buf.append(MSG_TYPE_PDU_SESSION_ESTAB_REJ)
    buf.append(actual_cause & 0xFF)
    return bytes(buf)


def decode_pdu_session_establishment_reject(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode PDU Session Establishment Reject."""
    if len(raw_bytes) < 5:
        raise ValueError(f"PDU Session Establishment Reject too short: {len(raw_bytes)} bytes")

    epd = raw_bytes[0]
    pdu_session_id = raw_bytes[1]
    pti = raw_bytes[2]
    msg_type = raw_bytes[3]
    cause = raw_bytes[4]

    if epd != EPD_5GS_SESSION_MGMT:
        raise ValueError(f"Invalid EPD for 5GSM: 0x{epd:02X}")
    if msg_type != MSG_TYPE_PDU_SESSION_ESTAB_REJ:
        raise ValueError(f"Invalid message type for PDU Session Estab Reject: 0x{msg_type:02X}")

    return {
        "epd": epd,
        "pdu_session_id": pdu_session_id,
        "pti": pti,
        "msg_type": msg_type,
        "cause": cause,
    }


# ---------------------------------------------------------------------------
# 5GMM Transport Containers for N1 SM Messages
# ---------------------------------------------------------------------------

def build_ul_nas_transport(
    n1_sm_msg: Optional[bytes] = None,
    pdu_session_id: int = 1,
    request_type: int = REQ_TYPE_INITIAL_REQUEST,
    dnn: Optional[str] = "internet",
    sst: Optional[int] = 1,
    payload_container: Optional[bytes] = None,
    s_nssai: Optional[int] = None,
) -> bytes:
    """Build UL NAS Transport (TS 24.501 §8.2.10) carrying N1 SM message.

    Fields:
    - 5GMM Header (EPD 0x7E, SecHdr 0x00, Message Type 0x67)
    - Spare half-octet (0) | Payload container type (1 = N1 SM information)
    - Payload container (LV, 2-octet length + N1 SM message)
    - PDU Session ID (IEI 0x12, Type 3, TV 2 octets)
    - Request type (IEI 0x8-, Type 1, 1 octet)
    - S-NSSAI (IEI 0x22, Type 4, TLV)
    - DNN (IEI 0x25, Type 4, TLV)
    """
    msg = payload_container if payload_container is not None else (n1_sm_msg or b"")
    actual_sst = s_nssai if s_nssai is not None else sst

    buf = bytearray()
    # 5GMM Header (plain NAS header type 0; outer security wrapper applied by security layer)
    buf.append(EPD_5GS_MOBILITY_MGMT)
    buf.append(0x00)  # Plain NAS
    buf.append(MSG_TYPE_UL_NAS_TRANSPORT)

    # Spare (4 bits) | Payload container type (4 bits: 1 = N1 SM info)
    buf.append(PAYLOAD_CONTAINER_N1_SM_INFO & 0x0F)

    # Payload container (LV, length 2 octets)
    buf.extend(struct.pack(">H", len(msg)))
    buf.extend(msg)

    # PDU Session ID (IEI 0x12, TV: IEI 1 octet + value 1 octet)
    buf.append(IEI_PDU_SESSION_ID)
    buf.append(pdu_session_id & 0xFF)

    # Request type (IEI 0x8-, Type 1 half-octet: 0x80 | request_type)
    buf.append(0x80 | (request_type & 0x07))

    # S-NSSAI (IEI 0x22, TLV)
    if actual_sst is not None:
        buf.append(IEI_S_NSSAI)
        buf.append(1)  # Length
        buf.append(actual_sst & 0xFF)

    # DNN (IEI 0x25, TLV)
    if dnn:
        dnn_bytes = encode_dnn(dnn)
        buf.append(IEI_DNN)
        buf.append(len(dnn_bytes))
        buf.extend(dnn_bytes)

    return bytes(buf)


def decode_ul_nas_transport(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode UL NAS Transport message."""
    if len(raw_bytes) < 6:
        raise ValueError(f"UL NAS Transport too short: {len(raw_bytes)} bytes")

    epd = raw_bytes[0]
    sec_hdr = raw_bytes[1]
    msg_type = raw_bytes[2]

    if epd != EPD_5GS_MOBILITY_MGMT:
        raise ValueError(f"Invalid EPD for 5GMM: 0x{epd:02X}")
    if msg_type != MSG_TYPE_UL_NAS_TRANSPORT:
        raise ValueError(f"Invalid message type for UL NAS Transport: 0x{msg_type:02X}")

    payload_container_type = raw_bytes[3] & 0x0F
    idx = 4

    # Payload container (LV, 2 octets length)
    payload_len = struct.unpack(">H", raw_bytes[idx : idx + 2])[0]
    idx += 2
    n1_sm_msg = raw_bytes[idx : idx + payload_len]
    idx += payload_len

    pdu_session_id = None
    request_type = None
    sst = None
    dnn = None

    while idx < len(raw_bytes):
        octet = raw_bytes[idx]
        # Check half-octet IEI (Type 1)
        if (octet >> 4) == 0x08:
            request_type = octet & 0x07
            idx += 1
            continue

        iei = octet
        idx += 1
        if iei == IEI_PDU_SESSION_ID:
            pdu_session_id = raw_bytes[idx]
            idx += 1
        elif iei == IEI_S_NSSAI:
            length = raw_bytes[idx]
            idx += 1
            sst = raw_bytes[idx]
            idx += length
        elif iei == IEI_DNN:
            length = raw_bytes[idx]
            idx += 1
            dnn_bytes = raw_bytes[idx : idx + length]
            idx += length
            dnn = decode_dnn(dnn_bytes)
        else:
            # Skip unknown TLV
            if idx < len(raw_bytes):
                length = raw_bytes[idx]
                idx += 1 + length

    return {
        "epd": epd,
        "sec_hdr": sec_hdr,
        "msg_type": msg_type,
        "payload_container_type": payload_container_type,
        "payload_container": n1_sm_msg,
        "n1_sm_msg": n1_sm_msg,
        "pdu_session_id": pdu_session_id,
        "request_type": request_type,
        "sst": sst,
        "s_nssai": sst,
        "dnn": dnn,
    }


def build_dl_nas_transport(
    n1_sm_msg: Optional[bytes] = None,
    pdu_session_id: int = 1,
    payload_container: Optional[bytes] = None,
) -> bytes:
    """Build DL NAS Transport (TS 24.501 §8.2.11) carrying N1 SM message."""
    msg = payload_container if payload_container is not None else (n1_sm_msg or b"")
    buf = bytearray()
    buf.append(EPD_5GS_MOBILITY_MGMT)
    buf.append(0x00)  # Plain NAS (will be ciphered/integrity protected by NAS security)
    buf.append(MSG_TYPE_DL_NAS_TRANSPORT)

    # Spare | Payload container type (1 = N1 SM information)
    buf.append(PAYLOAD_CONTAINER_N1_SM_INFO & 0x0F)

    # Payload container (LV, 2 octets length)
    buf.extend(struct.pack(">H", len(msg)))
    buf.extend(msg)

    # PDU Session ID (IEI 0x12, TV)
    buf.append(IEI_PDU_SESSION_ID)
    buf.append(pdu_session_id & 0xFF)

    return bytes(buf)


def decode_dl_nas_transport(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode DL NAS Transport message."""
    if len(raw_bytes) < 6:
        raise ValueError(f"DL NAS Transport too short: {len(raw_bytes)} bytes")

    epd = raw_bytes[0]
    sec_hdr = raw_bytes[1]
    msg_type = raw_bytes[2]

    if epd != EPD_5GS_MOBILITY_MGMT:
        raise ValueError(f"Invalid EPD for 5GMM: 0x{epd:02X}")
    if msg_type != MSG_TYPE_DL_NAS_TRANSPORT:
        raise ValueError(f"Invalid message type for DL NAS Transport: 0x{msg_type:02X}")

    payload_container_type = raw_bytes[3] & 0x0F
    idx = 4

    payload_len = struct.unpack(">H", raw_bytes[idx : idx + 2])[0]
    idx += 2
    n1_sm_msg = raw_bytes[idx : idx + payload_len]
    idx += payload_len

    pdu_session_id = None
    while idx < len(raw_bytes):
        iei = raw_bytes[idx]
        idx += 1
        if iei == IEI_PDU_SESSION_ID:
            pdu_session_id = raw_bytes[idx]
            idx += 1
        else:
            if idx < len(raw_bytes):
                length = raw_bytes[idx]
                idx += 1 + length

    return {
        "epd": epd,
        "sec_hdr": sec_hdr,
        "msg_type": msg_type,
        "payload_container_type": payload_container_type,
        "payload_container": n1_sm_msg,
        "n1_sm_msg": n1_sm_msg,
        "pdu_session_id": pdu_session_id,
    }


def build_pdu_session_modification_command(
    pdu_session_id: int,
    pti: int = 1,
    dl_mbps: int = 200,
    ul_mbps: int = 100,
    qfi: int = 1,
    five_qi: int = 9,
    rule_id: Optional[int] = None,
    delete_rule: bool = False,
    gbr_kbps: Optional[int] = None,
    mbr_kbps: Optional[int] = None,
) -> bytes:
    """Build PDU Session Modification Command (TS 24.501 ?8.3.9)."""
    if pdu_session_id < 1 or pdu_session_id > 15:
        raise ValueError(f"pdu_session_id must be in 1..15, got {pdu_session_id}")
    rid = rule_id if rule_id is not None else (2 if qfi >= 2 else 1)
    op_code = 2 if delete_rule else 1

    buf = bytearray()
    buf.append(EPD_5GS_SESSION_MGMT)
    buf.append(pdu_session_id & 0x0F)
    buf.append(pti & 0xFF)
    buf.append(MSG_TYPE_PDU_SESSION_MODIF_CMD)

    # Session-AMBR (IEI 0x2A, TLV)
    ambr_val = build_session_ambr(dl_mbps=dl_mbps, ul_mbps=ul_mbps)
    buf.append(IEI_SESSION_AMBR)
    buf.append(len(ambr_val))
    buf.extend(ambr_val)

    # Authorized QoS Rules (IEI 0x7A, TLV-E)
    buf.append(IEI_AUTHORIZED_QOS_RULES)
    buf.extend(
        build_authorized_qos_rules(
            rule_id=rid,
            qfi=qfi,
            precedence=10 if qfi >= 2 else 255,
            op_code=op_code,
        )
    )

    # Authorized QoS Flow Descriptions (IEI 0x79, TLV-E)
    flow_entry: Dict[str, Any] = {"qfi": qfi, "five_qi": five_qi, "op_code": op_code}
    if not delete_rule and (five_qi == 1 or gbr_kbps is not None):
        flow_entry["gfbr_kbps"] = gbr_kbps if gbr_kbps is not None else 64
        flow_entry["mfbr_kbps"] = mbr_kbps if mbr_kbps is not None else 128
    buf.append(IEI_AUTHORIZED_QOS_FLOW_DESCRIPTIONS)
    buf.extend(build_authorized_qos_flow_descriptions([flow_entry]))

    return bytes(buf)


def decode_pdu_session_modification_command(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode PDU Session Modification Command."""
    if len(raw_bytes) < 4:
        raise ValueError("PDU Session Modification Command too short")
    epd = raw_bytes[0]
    pdu_session_id = raw_bytes[1]
    pti = raw_bytes[2]
    msg_type = raw_bytes[3]
    if epd != EPD_5GS_SESSION_MGMT or msg_type != MSG_TYPE_PDU_SESSION_MODIF_CMD:
        raise ValueError(f"Invalid header for Modification Command: epd=0x{epd:02X}, type=0x{msg_type:02X}")

    session_ambr = None
    qos_rules = []
    qos_flow_descriptions = []
    idx = 4
    while idx < len(raw_bytes):
        iei = raw_bytes[idx]
        idx += 1
        if iei == IEI_SESSION_AMBR:
            length = raw_bytes[idx]
            idx += 1
            val_bytes = raw_bytes[idx : idx + length]
            idx += length
            if length >= 6:
                dl_unit = val_bytes[0]
                dl_val = struct.unpack(">H", val_bytes[1:3])[0]
                ul_unit = val_bytes[3]
                ul_val = struct.unpack(">H", val_bytes[4:6])[0]
                session_ambr = {"dl_unit": dl_unit, "dl_val": dl_val, "ul_unit": ul_unit, "ul_val": ul_val}
        elif iei == IEI_AUTHORIZED_QOS_RULES:
            if idx + 2 <= len(raw_bytes):
                length = struct.unpack(">H", raw_bytes[idx : idx + 2])[0]
                idx += 2
                val_bytes = raw_bytes[idx : idx + length]
                idx += length
                try:
                    with GLOBAL_ASN1_LOCK:
                        qr = ies5g.QoSRules()
                        qr.from_bytes(val_bytes)
                        for r_elt in qr:
                            flow_elt = r_elt["Flow"]
                            qfi_val = None
                            if not flow_elt.get_trans():
                                qfi_val = flow_elt["QFI"].get_val()
                            qos_rules.append({
                                "rule_id": r_elt["ID"].get_val(),
                                "op_code": r_elt["OpCode"].get_val(),
                                "qfi": qfi_val,
                            })
                except Exception:
                    pass
        elif iei == IEI_AUTHORIZED_QOS_FLOW_DESCRIPTIONS:
            if idx + 2 <= len(raw_bytes):
                length = struct.unpack(">H", raw_bytes[idx : idx + 2])[0]
                idx += 2
                val_bytes = raw_bytes[idx : idx + length]
                idx += length
                try:
                    with GLOBAL_ASN1_LOCK:
                        qfd = ies5g.QoSFlowDesc()
                        qfd.from_bytes(val_bytes)
                        for fl_elt in qfd:
                            five_qi_val = None
                            params_elt = fl_elt["Params"]
                            if not params_elt.get_trans():
                                for p_elt in params_elt:
                                    if p_elt["Type"].get_val() == 1:
                                        five_qi_val = p_elt["Content"].get_val()
                            qos_flow_descriptions.append({
                                "qfi": fl_elt["QFI"].get_val(),
                                "op_code": fl_elt["OpCode"].get_val(),
                                "five_qi": five_qi_val,
                            })
                except Exception:
                    pass
        else:
            if idx < len(raw_bytes):
                length = raw_bytes[idx]
                idx += 1 + length

    first_flow = qos_flow_descriptions[0] if qos_flow_descriptions else {}
    return {
        "pdu_session_id": pdu_session_id,
        "pti": pti,
        "msg_type": msg_type,
        "session_ambr": session_ambr,
        "qos_rules": qos_rules,
        "qos_flow_descriptions": qos_flow_descriptions,
        "qfi": first_flow.get("qfi"),
        "five_qi": first_flow.get("five_qi"),
        "delete_rule": first_flow.get("op_code") == 2,
    }


def build_pdu_session_modification_complete(
    pdu_session_id: int,
    pti: int = 1,
) -> bytes:
    """Build PDU Session Modification Complete (TS 24.501 §8.3.10)."""
    return bytes([
        EPD_5GS_SESSION_MGMT,
        pdu_session_id & 0x0F,
        pti & 0xFF,
        MSG_TYPE_PDU_SESSION_MODIF_CPL,
    ])


def decode_pdu_session_modification_complete(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode PDU Session Modification Complete."""
    if len(raw_bytes) < 4:
        raise ValueError("PDU Session Modification Complete too short")
    return {
        "epd": raw_bytes[0],
        "pdu_session_id": raw_bytes[1],
        "pti": raw_bytes[2],
        "msg_type": raw_bytes[3],
    }


def build_pdu_session_release_request(
    pdu_session_id: int,
    pti: int = 1,
    cause: int = CAUSE_REGULAR_DEACTIVATION,
) -> bytes:
    """Build PDU Session Release Request (TS 24.501 §8.3.12)."""
    if pdu_session_id < 1 or pdu_session_id > 15:
        raise ValueError(f"pdu_session_id must be in 1..15, got {pdu_session_id}")
    buf = bytearray()
    buf.append(EPD_5GS_SESSION_MGMT)
    buf.append(pdu_session_id & 0x0F)
    buf.append(pti & 0xFF)
    buf.append(MSG_TYPE_PDU_SESSION_RELEASE_REQ)
    # 5GSM cause (IEI 0x59, TV: 1 octet IEI + 1 octet cause)
    buf.append(IEI_5GSM_CAUSE)
    buf.append(cause & 0xFF)
    return bytes(buf)


def decode_pdu_session_release_request(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode PDU Session Release Request."""
    if len(raw_bytes) < 4:
        raise ValueError("PDU Session Release Request too short")
    epd = raw_bytes[0]
    pdu_session_id = raw_bytes[1]
    pti = raw_bytes[2]
    msg_type = raw_bytes[3]
    cause = None
    if len(raw_bytes) >= 6 and raw_bytes[4] == IEI_5GSM_CAUSE:
        cause = raw_bytes[5]
    return {
        "pdu_session_id": pdu_session_id,
        "pti": pti,
        "msg_type": msg_type,
        "cause": cause,
    }


def build_pdu_session_release_command(
    pdu_session_id: int,
    pti: int = 1,
    cause: int = CAUSE_REGULAR_DEACTIVATION,
) -> bytes:
    """Build PDU Session Release Command (TS 24.501 §8.3.14)."""
    if pdu_session_id < 1 or pdu_session_id > 15:
        raise ValueError(f"pdu_session_id must be in 1..15, got {pdu_session_id}")
    buf = bytearray()
    buf.append(EPD_5GS_SESSION_MGMT)
    buf.append(pdu_session_id & 0x0F)
    buf.append(pti & 0xFF)
    buf.append(MSG_TYPE_PDU_SESSION_RELEASE_CMD)
    buf.append(cause & 0xFF)
    return bytes(buf)


def decode_pdu_session_release_command(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode PDU Session Release Command."""
    if len(raw_bytes) < 5:
        raise ValueError("PDU Session Release Command too short")
    epd = raw_bytes[0]
    pdu_session_id = raw_bytes[1]
    pti = raw_bytes[2]
    msg_type = raw_bytes[3]
    cause = raw_bytes[4]
    return {
        "pdu_session_id": pdu_session_id,
        "pti": pti,
        "msg_type": msg_type,
        "cause": cause,
    }


def build_pdu_session_release_complete(
    pdu_session_id: int,
    pti: int = 1,
) -> bytes:
    """Build PDU Session Release Complete (TS 24.501 §8.3.15)."""
    return bytes([
        EPD_5GS_SESSION_MGMT,
        pdu_session_id & 0x0F,
        pti & 0xFF,
        MSG_TYPE_PDU_SESSION_RELEASE_CPL,
    ])


def decode_pdu_session_release_complete(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode PDU Session Release Complete."""
    if len(raw_bytes) < 4:
        raise ValueError("PDU Session Release Complete too short")
    return {
        "epd": raw_bytes[0],
        "pdu_session_id": raw_bytes[1],
        "pti": raw_bytes[2],
        "msg_type": raw_bytes[3],
    }


def build_pdu_session_release_reject(
    pdu_session_id: int,
    pti: int = 1,
    cause: int = CAUSE_INVALID_PDU_SESSION_IDENTITY,
) -> bytes:
    """Build PDU Session Release Reject (TS 24.501 §8.3.13)."""
    buf = bytearray()
    buf.append(EPD_5GS_SESSION_MGMT)
    buf.append(pdu_session_id & 0x0F)
    buf.append(pti & 0xFF)
    buf.append(MSG_TYPE_PDU_SESSION_RELEASE_REJ)
    buf.append(cause & 0xFF)
    return bytes(buf)


def decode_pdu_session_release_reject(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode PDU Session Release Reject."""
    if len(raw_bytes) < 5:
        raise ValueError("PDU Session Release Reject too short")
    return {
        "epd": raw_bytes[0],
        "pdu_session_id": raw_bytes[1],
        "pti": raw_bytes[2],
        "msg_type": raw_bytes[3],
        "cause": raw_bytes[4],
    }
