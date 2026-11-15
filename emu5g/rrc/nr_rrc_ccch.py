"""NR RRC CCCH Message Encoding and Decoding (Task T1.1 per 3GPP TS 38.331 and TS 38.321).

Implements:
- UL-CCCH-Message: RRCSetupRequest (TS 38.331 §6.2.2).
- DL-CCCH-Message: RRCSetup (TS 38.331 §5.3.3.4) and RRCReject (TS 38.331 §5.3.15).
- CellGroupConfig UPER encoding for masterCellGroup.
- MAC CE UE Contention Resolution Identity (TS 38.321 §6.1.3.4).
- Thread-safe ASN.1 serialization via pycrate RRCNR.
"""

from binascii import hexlify, unhexlify
import logging
import random
import secrets
import threading
from typing import Any, Dict, Optional, Tuple

from pycrate_asn1dir import RRCNR

logger = logging.getLogger(__name__)

NR = RRCNR.NR_RRC_Definitions
from emu5g.common.asn1_lock import GLOBAL_ASN1_LOCK as _ASN1_LOCK

T300_MS_MAP: Dict[str, int] = {
    "ms100": 100,
    "ms200": 200,
    "ms300": 300,
    "ms400": 400,
    "ms600": 600,
    "ms1000": 1000,
    "ms1500": 1500,
    "ms2000": 2000,
}


def parse_t300_ms(t300_val: Any, default_ms: int = 1000) -> int:
    """Parse SIB1 ue-TimersAndConstants.t300 value into milliseconds."""
    if isinstance(t300_val, int) and not isinstance(t300_val, bool):
        return t300_val
    if isinstance(t300_val, str):
        val_lower = t300_val.lower().strip()
        if val_lower in T300_MS_MAP:
            return T300_MS_MAP[val_lower]
        if val_lower.startswith("ms") and val_lower[2:].isdigit():
            return int(val_lower[2:])
        if val_lower.isdigit():
            return int(val_lower)
    return default_ms


def generate_random_value_39(seed: Optional[int] = None) -> int:
    """Generate cryptographically secure 39-bit randomValue (TS 38.331 §6.2.2).
    
    In test mode with an explicit seed, uses deterministic pseudo-random generator.
    """
    if seed is not None:
        rng = random.Random(seed)
        return rng.getrandbits(39)
    return secrets.randbits(39)


def encode_rrc_setup_request(
    rand_val: Optional[int] = None,
    establishment_cause: str = "mo-Signalling",
    seed: Optional[int] = None,
    s_tmsi: Optional[int] = None,
) -> Tuple[bytes, int]:
    """Encode RRCSetupRequest into UL-CCCH-Message UPER bytes (6 bytes).
    
    Args:
        rand_val: 39-bit integer (0..2^39 - 1). If None, generated automatically.
        establishment_cause: 3GPP EstablishmentCause string, default 'mo-Signalling'.
        seed: Optional seed for random value generation if rand_val is None.
        s_tmsi: Optional 48-bit 5G-S-TMSI integer. If present, ue-Identity uses
                ng-5G-S-TMSI-Part1 (39 bits LSB) per TS 38.331 §5.3.3.3.
        
    Returns:
        Tuple of (uper_bytes, val_used).
    """
    if s_tmsi is not None:
        part1 = s_tmsi & ((1 << 39) - 1)
        ue_identity = ("ng-5G-S-TMSI-Part1", (part1, 39))
        val_used = part1
    else:
        if rand_val is None:
            rand_val = generate_random_value_39(seed)
        rand_val = rand_val & ((1 << 39) - 1)
        ue_identity = ("randomValue", (rand_val, 39))
        val_used = rand_val
    
    msg3_dict = {
        "message": (
            "c1",
            (
                "rrcSetupRequest",
                {
                    "rrcSetupRequest": {
                        "ue-Identity": ue_identity,
                        "establishmentCause": establishment_cause,
                        "spare": (0, 1),
                    }
                },
            ),
        )
    }
    
    with _ASN1_LOCK:
        NR.UL_CCCH_Message.set_val(msg3_dict)
        raw_bytes = NR.UL_CCCH_Message.to_uper()
        
    return raw_bytes, val_used


def decode_rrc_setup_request(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode UL-CCCH-Message UPER bytes containing RRCSetupRequest.
    
    Returns parsed dictionary with:
    - message_type: 'rrcSetupRequest'
    - ue_identity_type: 'randomValue' or 'ng-5G-S-TMSI-Part1'
    - random_value: integer value if randomValue
    - s_tmsi_part1: integer value if ng-5G-S-TMSI-Part1
    - establishment_cause: string enum
    """
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 1024:
        raise ValueError(f"UL-CCCH PDU size exceeds maximum limit (1024 bytes): {len(raw_bytes)}")
        
    with _ASN1_LOCK:
        NR.UL_CCCH_Message.from_uper(raw_bytes)
        val = NR.UL_CCCH_Message.get_val()
        
    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "c1":
        raise ValueError(f"UL-CCCH-Message not c1 choice: {msg_choice}")
        
    c1_choice = msg_choice[1]
    if c1_choice[0] != "rrcSetupRequest":
        raise ValueError(f"Expected rrcSetupRequest, got {c1_choice[0]}")
        
    req_body = c1_choice[1].get("rrcSetupRequest", {})
    ue_id_choice = req_body.get("ue-Identity", ())
    cause = req_body.get("establishmentCause", "")
    
    ue_id_type = ue_id_choice[0] if ue_id_choice else ""
    rand_val = None
    s_tmsi_part1 = None
    if ue_id_type == "randomValue":
        # Pycrate returns tuple (int_value, bit_length)
        rv = ue_id_choice[1]
        rand_val = rv[0] if isinstance(rv, (tuple, list)) else int(rv)
    elif ue_id_type == "ng-5G-S-TMSI-Part1":
        rv = ue_id_choice[1]
        s_tmsi_part1 = rv[0] if isinstance(rv, (tuple, list)) else int(rv)
        
    return {
        "message_type": "rrcSetupRequest",
        "ue_identity_type": ue_id_type,
        "random_value": rand_val,
        "s_tmsi_part1": s_tmsi_part1,
        "establishment_cause": cause,
    }


def encode_cell_group_config(cell_group_id: int = 0) -> bytes:
    """Encode CellGroupConfig containing cellGroupId, rlc-BearerToAddModList for SRB1,
    mac-CellGroupConfig, and physicalCellGroupConfig (TS 38.331 §6.2.2).
    """
    cgc_val = {
        "cellGroupId": cell_group_id,
        "rlc-BearerToAddModList": [
            {
                "logicalChannelIdentity": 1,
                "servedRadioBearer": ("srb-Identity", 1),
                "rlc-Config": (
                    "am",
                    {
                        "ul-AM-RLC": {
                            "sn-FieldLength": "size12",
                            "t-PollRetransmit": "ms45",
                            "pollPDU": "p4",
                            "pollByte": "kB25",
                            "maxRetxThreshold": "t4",
                        },
                        "dl-AM-RLC": {
                            "sn-FieldLength": "size12",
                            "t-Reassembly": "ms35",
                            "t-StatusProhibit": "ms0",
                        },
                    },
                ),
                "mac-LogicalChannelConfig": {
                    "ul-SpecificParameters": {
                        "priority": 1,
                        "prioritisedBitRate": "infinity",
                        "bucketSizeDuration": "ms5",
                        "logicalChannelGroup": 0,
                        "schedulingRequestID": 0,
                        "logicalChannelSR-Mask": False,
                        "logicalChannelSR-DelayTimerApplied": False,
                    }
                },
            }
        ],
        "mac-CellGroupConfig": {"skipUplinkTxDynamic": False},
        "physicalCellGroupConfig": {"pdsch-HARQ-ACK-Codebook": "dynamic"},
    }
    with _ASN1_LOCK:
        NR.CellGroupConfig.set_val(cgc_val)
        return NR.CellGroupConfig.to_uper()


def encode_rrc_setup(
    tx_id: int = 1,
    srb_id: int = 1,
    cell_group_id: int = 0,
) -> bytes:
    """Encode RRCSetup into DL-CCCH-Message UPER bytes (TS 38.331 §5.3.3.4).
    
    Includes:
    - rrc-TransactionIdentifier: tx_id (0..3)
    - radioBearerConfig.srb-ToAddModList: [{'srb-Identity': srb_id}]
    - masterCellGroup: OCTET STRING containing UPER encoded CellGroupConfig
    """
    cgc_bytes = encode_cell_group_config(cell_group_id)
    
    msg4_dict = {
        "message": (
            "c1",
            (
                "rrcSetup",
                {
                    "rrc-TransactionIdentifier": tx_id,
                    "criticalExtensions": (
                        "rrcSetup",
                        {
                            "radioBearerConfig": {
                                "srb-ToAddModList": [{"srb-Identity": srb_id}],
                            },
                            "masterCellGroup": cgc_bytes,
                        },
                    ),
                },
            ),
        )
    }
    
    with _ASN1_LOCK:
        NR.DL_CCCH_Message.set_val(msg4_dict)
        return NR.DL_CCCH_Message.to_uper()


def decode_rrc_setup(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode DL-CCCH-Message UPER bytes containing RRCSetup."""
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 2048:
        raise ValueError(f"DL-CCCH PDU size exceeds maximum limit (2048 bytes): {len(raw_bytes)}")
        
    with _ASN1_LOCK:
        NR.DL_CCCH_Message.from_uper(raw_bytes)
        val = NR.DL_CCCH_Message.get_val()
        
    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "c1":
        raise ValueError(f"DL-CCCH-Message not c1 choice: {msg_choice}")
        
    c1_choice = msg_choice[1]
    if c1_choice[0] != "rrcSetup":
        raise ValueError(f"Expected rrcSetup, got {c1_choice[0]}")
        
    setup_body = c1_choice[1]
    tx_id = setup_body.get("rrc-TransactionIdentifier", 0)
    crit = setup_body.get("criticalExtensions", ())
    
    srb_list = []
    cgc_bytes = b""
    cgc_val = {}
    if crit and crit[0] == "rrcSetup":
        ies = crit[1]
        rb_cfg = ies.get("radioBearerConfig", {})
        srb_list = rb_cfg.get("srb-ToAddModList", [])
        cgc = ies.get("masterCellGroup")
        if isinstance(cgc, (bytes, bytearray)):
            cgc_bytes = bytes(cgc)
            try:
                NR.CellGroupConfig.from_uper(cgc_bytes)
                cgc_val = NR.CellGroupConfig.get_val()
            except Exception:
                cgc_val = {}
        elif isinstance(cgc, (tuple, list)) and len(cgc) == 2:
            cgc_val = cgc[1] if isinstance(cgc[1], dict) else {}
            cgc_bytes = encode_cell_group_config(cgc_val.get("cellGroupId", 0))

    return {
        "message_type": "rrcSetup",
        "tx_id": tx_id,
        "srb_to_add_mod_list": srb_list,
        "master_cell_group": cgc_bytes,
        "cell_group_config": cgc_val,
    }


def encode_rrc_reject(wait_time_s: int = 2) -> bytes:
    """Encode RRCReject into DL-CCCH-Message UPER bytes (TS 38.331 §5.3.15).
    
    Args:
        wait_time_s: integer in 1..16 seconds.
    """
    if wait_time_s < 1 or wait_time_s > 16:
        raise ValueError(f"Reject waitTime must be between 1 and 16 seconds, got {wait_time_s}")
        
    reject_dict = {
        "message": (
            "c1",
            (
                "rrcReject",
                {
                    "criticalExtensions": (
                        "rrcReject",
                        {
                            "waitTime": wait_time_s,
                        },
                    )
                },
            ),
        )
    }
    
    with _ASN1_LOCK:
        NR.DL_CCCH_Message.set_val(reject_dict)
        return NR.DL_CCCH_Message.to_uper()


def decode_rrc_reject(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode DL-CCCH-Message UPER bytes containing RRCReject."""
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 1024:
        raise ValueError(f"DL-CCCH PDU size exceeds maximum limit (1024 bytes): {len(raw_bytes)}")
        
    with _ASN1_LOCK:
        NR.DL_CCCH_Message.from_uper(raw_bytes)
        val = NR.DL_CCCH_Message.get_val()
        
    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "c1":
        raise ValueError(f"DL-CCCH-Message not c1 choice: {msg_choice}")
        
    c1_choice = msg_choice[1]
    if c1_choice[0] != "rrcReject":
        raise ValueError(f"Expected rrcReject, got {c1_choice[0]}")
        
    reject_body = c1_choice[1]
    crit = reject_body.get("criticalExtensions", ())
    wait_time = None
    if crit and crit[0] == "rrcReject":
        wait_time = crit[1].get("waitTime")
        
    return {
        "message_type": "rrcReject",
        "wait_time_s": wait_time,
    }


def build_contention_resolution_ce(msg3_sdu: bytes) -> bytes:
    """Build MAC CE UE Contention Resolution Identity (TS 38.321 §6.1.3.4).
    
    Contains the first 48 bits (6 bytes) of the CCCH SDU sent in Msg3.
    """
    if not isinstance(msg3_sdu, (bytes, bytearray)):
        raise TypeError(f"msg3_sdu must be bytes, got {type(msg3_sdu)}")
    if len(msg3_sdu) < 6:
        raise ValueError(f"Msg3 CCCH SDU must have at least 6 bytes, got {len(msg3_sdu)}")
    return bytes(msg3_sdu[:6])


def verify_contention_resolution_ce(mac_ce: bytes, msg3_sdu: bytes) -> bool:
    """Verify MAC CE against Msg3 SDU per TS 38.321 §5.1.5."""
    if not mac_ce or len(mac_ce) < 6 or not msg3_sdu or len(msg3_sdu) < 6:
        return False
    return mac_ce[:6] == msg3_sdu[:6]


def build_mac_dl_sch_pdu(ce: bytes, ccch_sdu: bytes) -> bytes:
    """Build single MAC PDU DL-SCH containing MAC CE (LCID 62) and CCCH (LCID 0).
    
    Format per TS 38.321 §6.1.2:
    - Subheader for LCID 62: byte 0x3E (fixed 6 octets, no L field)
    - MAC CE payload: 6 octets (UE Contention Resolution Identity)
    - Subheader for LCID 0:
        If len < 256: byte 0x00, byte len
        If len >= 256: byte 0x40, 2 bytes len
    - CCCH payload: RRCSetup / RRCReject bytes
    """
    if not isinstance(ce, (bytes, bytearray)):
        raise TypeError(f"ce must be bytes, got {type(ce)}")
    if not isinstance(ccch_sdu, (bytes, bytearray)):
        raise TypeError(f"ccch_sdu must be bytes, got {type(ccch_sdu)}")
    pdu = bytearray([0x3E]) + bytes(ce[:6])
    sdu_len = len(ccch_sdu)
    if sdu_len < 256:
        pdu += bytes([0x00, sdu_len]) + ccch_sdu
    else:
        pdu += bytes([0x40]) + sdu_len.to_bytes(2, "big") + ccch_sdu
    return bytes(pdu)


def parse_mac_dl_sch_pdu(pdu: bytes) -> Tuple[Optional[bytes], Optional[bytes]]:
    """Parse MAC PDU DL-SCH containing MAC CE (LCID 62) and CCCH (LCID 0).
    
    Returns (ce, ccch_sdu).
    """
    if not isinstance(pdu, (bytes, bytearray)) or len(pdu) < 8:
        return None, None
    ce = None
    ccch_sdu = None
    offset = 0
    pdu_len = len(pdu)
    while offset < pdu_len:
        b0 = pdu[offset]
        offset += 1
        lcid = b0 & 0x3F
        if lcid == 62:  # 0x3E - UE Contention Resolution Identity (fixed 6 bytes)
            if offset + 6 <= pdu_len:
                ce = bytes(pdu[offset:offset+6])
                offset += 6
            else:
                break
        elif lcid == 0:  # CCCH (variable length with L field)
            f_bit = (b0 >> 6) & 1
            if f_bit == 0:
                if offset < pdu_len:
                    l_val = pdu[offset]
                    offset += 1
                else:
                    break
            else:
                if offset + 2 <= pdu_len:
                    l_val = int.from_bytes(pdu[offset:offset+2], "big")
                    offset += 2
                else:
                    break
            if offset + l_val <= pdu_len:
                ccch_sdu = bytes(pdu[offset:offset+l_val])
                offset += l_val
            else:
                ccch_sdu = bytes(pdu[offset:])
                offset = pdu_len
        else:
            break
    return ce, ccch_sdu


def encode_rrc_reestablishment_request(
    c_rnti: int,
    phys_cell_id: int,
    short_mac_i: int,
    cause: str = "otherFailure",
) -> bytes:
    """Encode RRCReestablishmentRequest into UL-CCCH-Message UPER bytes (TS 38.331 §6.2.2).
    
    Args:
        c_rnti: 16-bit integer C-RNTI used in the source cell.
        phys_cell_id: Physical cell identity (0..1007) of the source cell.
        short_mac_i: 16-bit integer ShortMAC-I computed over VarShortMAC-Input.
        cause: ReestablishmentCause string ('reconfigurationFailure', 'handoverFailure', 'otherFailure').
        
    Returns:
        6 bytes of UPER-encoded UL-CCCH-Message.
    """
    if not (0 <= c_rnti <= 0xFFFF):
        raise ValueError(f"c_rnti must be 16-bit unsigned integer (0..65535), got {c_rnti}")
    if not (0 <= phys_cell_id <= 1007):
        raise ValueError(f"phys_cell_id must be in range 0..1007, got {phys_cell_id}")
    if not (0 <= short_mac_i <= 0xFFFF):
        raise ValueError(f"short_mac_i must be 16-bit unsigned integer (0..65535), got {short_mac_i}")

    valid_causes = {"reconfigurationFailure", "handoverFailure", "otherFailure", "spare1"}
    if cause not in valid_causes:
        cause = "otherFailure"

    msg_dict = {
        "message": (
            "c1",
            (
                "rrcReestablishmentRequest",
                {
                    "rrcReestablishmentRequest": {
                        "ue-Identity": {
                            "c-RNTI": c_rnti,
                            "physCellId": phys_cell_id,
                            "shortMAC-I": (short_mac_i, 16),
                        },
                        "reestablishmentCause": cause,
                        "spare": (0, 1),
                    }
                },
            ),
        )
    }
    with _ASN1_LOCK:
        NR.UL_CCCH_Message.set_val(msg_dict)
        return NR.UL_CCCH_Message.to_uper()


def decode_rrc_reestablishment_request(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode UL-CCCH-Message UPER bytes containing RRCReestablishmentRequest.
    
    Returns parsed dictionary with:
    - message_type: 'rrcReestablishmentRequest'
    - c_rnti: integer C-RNTI
    - phys_cell_id: integer PCI
    - short_mac_i: integer ShortMAC-I
    - reestablishment_cause: string enum
    """
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 1024:
        raise ValueError(f"UL-CCCH PDU size exceeds maximum limit (1024 bytes): {len(raw_bytes)}")

    with _ASN1_LOCK:
        NR.UL_CCCH_Message.from_uper(raw_bytes)
        val = NR.UL_CCCH_Message.get_val()

    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "c1":
        raise ValueError(f"UL-CCCH-Message not c1 choice: {msg_choice}")

    c1_choice = msg_choice[1]
    if c1_choice[0] != "rrcReestablishmentRequest":
        raise ValueError(f"Expected rrcReestablishmentRequest, got {c1_choice[0]}")

    req_body = c1_choice[1].get("rrcReestablishmentRequest", {})
    ue_id = req_body.get("ue-Identity", {})
    c_rnti = ue_id.get("c-RNTI", 0)
    pci = ue_id.get("physCellId", 0)
    mac_i_val = ue_id.get("shortMAC-I")
    if isinstance(mac_i_val, (tuple, list)):
        short_mac_i = mac_i_val[0]
    else:
        short_mac_i = int(mac_i_val) if mac_i_val is not None else 0

    cause = req_body.get("reestablishmentCause", "")
    return {
        "message_type": "rrcReestablishmentRequest",
        "c_rnti": c_rnti,
        "phys_cell_id": pci,
        "short_mac_i": short_mac_i,
        "reestablishment_cause": cause,
    }

