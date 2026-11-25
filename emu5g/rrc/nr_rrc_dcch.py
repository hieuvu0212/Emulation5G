"""NR RRC Dedicated Control Channel (DCCH) codec (Task T1.2 per TS 38.331 §6.2.2).

Implements encoding and decoding for UL-DCCH-Message:
- RRCSetupComplete carrying dedicatedNAS-Message (Registration Request).
- Selected PLMN identity.
- Optional registeredAMF (GUAMI) and ng-5G-S-TMSI (only present when UE has prior 5G-GUTI).
- Task T8.1: 5G VoNR QoS Flow 5QI 1 DRB and SDAP configuration.
Thread-safe pycrate ASN.1 UPER codec with _ASN1_LOCK.
"""

import logging
import threading
from typing import Any, Dict, List, Optional, Tuple

from pycrate_asn1dir import RRCNR
from emu5g.crypto.nia2 import compute_nia2

logger = logging.getLogger(__name__)

NR = RRCNR.NR_RRC_Definitions
from emu5g.common.asn1_lock import GLOBAL_ASN1_LOCK as _ASN1_LOCK


def coords_to_ellipsoid_point(x: float, y: float) -> bytes:
    """Convert Cartesian coordinates (x, y) in meters to 7-byte LPP Ellipsoid-Point (TS 37.355)."""
    lat = 21.0 + y * 0.0001
    lon = 105.8 + x * 0.0001
    lat_sign = 0 if lat >= 0 else 1
    lat_deg = int(abs(lat) / 90.0 * (1 << 23)) & 0x7FFFFF
    lon_deg = int(lon / 360.0 * (1 << 24)) & 0xFFFFFF
    return ((lat_sign << 47) | (lat_deg << 24) | lon_deg).to_bytes(7, "big")


def ellipsoid_point_to_coords(b: bytes) -> Tuple[float, float]:
    """Convert 7-byte LPP Ellipsoid-Point bytes back to (x, y) coordinates."""
    if len(b) < 7:
        return 0.0, 0.0
    val = int.from_bytes(b[:7], "big")
    lat_sign = (val >> 47) & 1
    lat_deg = (val >> 24) & 0x7FFFFF
    lon_deg = val & 0xFFFFFF
    if lon_deg >= (1 << 23):
        lon_deg -= (1 << 24)
    lat = lat_deg * 90.0 / (1 << 23)
    if lat_sign:
        lat = -lat
    lon = lon_deg * 360.0 / (1 << 24)
    x = (lon - 105.8) / 0.0001
    y = (lat - 21.0) / 0.0001
    return round(x, 1), round(y, 1)


def encode_rrc_setup_complete(
    tx_id: int = 1,
    selected_plmn_id: int = 1,
    dedicated_nas_bytes: bytes = b"",
    registered_amf: Optional[Dict[str, Any]] = None,
    s_tmsi: Optional[int] = None,
    log_meas_available: bool = False,
) -> bytes:
    """Encode RRCSetupComplete into UL-DCCH-Message UPER bytes (TS 38.331 §6.2.2).
    
    Args:
        tx_id: RRC transaction identifier (0..3), matching the RRCSetup message.
        selected_plmn_id: Index into PLMN list from SIB1 (1-based, typically 1).
        dedicated_nas_bytes: Raw NAS PDU (Registration Request).
        registered_amf: Optional GUAMI dictionary (only present if UE has 5G-GUTI).
        s_tmsi: Optional 5G-S-TMSI integer (only present if UE has 5G-GUTI).
    """
    if tx_id < 0 or tx_id > 3:
        raise ValueError(f"tx_id must be in range 0..3, got {tx_id}")
    if selected_plmn_id < 1:
        raise ValueError(f"selected_plmn_id must be >= 1, got {selected_plmn_id}")

    ies: Dict[str, Any] = {
        "selectedPLMN-Identity": selected_plmn_id,
        "dedicatedNAS-Message": dedicated_nas_bytes,
    }

    if log_meas_available:
        ies["nonCriticalExtension"] = {
            "ue-MeasurementsAvailable-r16": {
                "logMeasAvailable-r16": "true",
            }
        }

    if registered_amf is not None:
        # GUAMI: plmn-Identity, amf-RegionId (BIT STRING 8), amf-SetId (BIT STRING 10), amf-Pointer (BIT STRING 6)
        plmn = registered_amf.get("plmn", {})
        mcc = [int(c) for c in plmn.get("mcc", "001")]
        mnc = [int(c) for c in plmn.get("mnc", "01")]
        region_id = registered_amf.get("region_id", 1)
        set_id = registered_amf.get("set_id", 1)
        ptr = registered_amf.get("pointer", 0)
        amf_int = ((region_id & 0xFF) << 16) | ((set_id & 0x3FF) << 6) | (ptr & 0x3F)

        ies["registeredAMF"] = {
            "plmn-Identity": {
                "mcc": mcc,
                "mnc": mnc,
            },
            "amf-Identifier": (amf_int, 24),
        }

    if s_tmsi is not None:
        if isinstance(s_tmsi, tuple):
            ies["ng-5G-S-TMSI-Value"] = s_tmsi
        else:
            part2 = (s_tmsi >> 39) & 0x1FF
            ies["ng-5G-S-TMSI-Value"] = ("ng-5G-S-TMSI-Part2", (part2, 9))

    msg_dict = {
        "message": (
            "c1",
            (
                "rrcSetupComplete",
                {
                    "rrc-TransactionIdentifier": tx_id,
                    "criticalExtensions": (
                        "rrcSetupComplete",
                        ies,
                    ),
                },
            ),
        )
    }

    with _ASN1_LOCK:
        NR.UL_DCCH_Message.set_val(msg_dict)
        return NR.UL_DCCH_Message.to_uper()


def decode_rrc_setup_complete(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode UL-DCCH-Message UPER bytes containing RRCSetupComplete.
    
    Returns:
        Dict containing: message_type, tx_id, selected_plmn_id, dedicated_nas_bytes, registered_amf, s_tmsi.
    """
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 9000:
        raise ValueError(f"UL-DCCH PDU size exceeds maximum limit (9000 bytes): {len(raw_bytes)}")

    with _ASN1_LOCK:
        NR.UL_DCCH_Message.from_uper(raw_bytes)
        val = NR.UL_DCCH_Message.get_val()

    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "c1":
        raise ValueError(f"UL-DCCH-Message not c1 choice: {msg_choice}")

    c1_choice = msg_choice[1]
    if c1_choice[0] != "rrcSetupComplete":
        raise ValueError(f"Expected rrcSetupComplete, got {c1_choice[0]}")

    body = c1_choice[1]
    tx_id = body.get("rrc-TransactionIdentifier", 0)
    crit = body.get("criticalExtensions", ())

    selected_plmn = 1
    nas_bytes = b""
    reg_amf = None
    s_tmsi = None

    log_meas_avail = False
    if crit and crit[0] == "rrcSetupComplete":
        ies = crit[1]
        selected_plmn = ies.get("selectedPLMN-Identity", 1)
        nas_bytes = bytes(ies.get("dedicatedNAS-Message", b""))
        reg_amf = ies.get("registeredAMF")
        s_tmsi = ies.get("ng-5G-S-TMSI-Value")
        non_crit = ies.get("nonCriticalExtension", {})
        ue_meas = non_crit.get("ue-MeasurementsAvailable-r16", {})
        log_meas_avail = bool(ue_meas.get("logMeasAvailable-r16") is not None)

    return {
        "message_type": "rrcSetupComplete",
        "tx_id": tx_id,
        "selected_plmn_id": selected_plmn,
        "dedicated_nas_bytes": nas_bytes,
        "registered_amf": reg_amf,
        "s_tmsi": s_tmsi,
        "log_meas_available": log_meas_avail,
    }


def encode_dl_information_transfer(
    tx_id: int = 1,
    dedicated_nas_bytes: bytes = b"",
) -> bytes:
    """Encode DLInformationTransfer into DL-DCCH-Message UPER bytes (TS 38.331 §6.2.2)."""
    if tx_id < 0 or tx_id > 3:
        raise ValueError(f"tx_id must be in range 0..3, got {tx_id}")

    msg_dict = {
        "message": (
            "c1",
            (
                "dlInformationTransfer",
                {
                    "rrc-TransactionIdentifier": tx_id,
                    "criticalExtensions": (
                        "dlInformationTransfer",
                        {
                            "dedicatedNAS-Message": dedicated_nas_bytes,
                        },
                    ),
                },
            ),
        )
    }

    with _ASN1_LOCK:
        NR.DL_DCCH_Message.set_val(msg_dict)
        return NR.DL_DCCH_Message.to_uper()


def decode_dl_information_transfer(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode DL-DCCH-Message UPER bytes containing DLInformationTransfer."""
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 9000:
        raise ValueError(f"DL-DCCH PDU size exceeds maximum limit (9000 bytes): {len(raw_bytes)}")

    with _ASN1_LOCK:
        NR.DL_DCCH_Message.from_uper(raw_bytes)
        val = NR.DL_DCCH_Message.get_val()

    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "c1":
        raise ValueError(f"DL-DCCH-Message not c1 choice: {msg_choice}")

    c1_choice = msg_choice[1]
    if c1_choice[0] != "dlInformationTransfer":
        raise ValueError(f"Expected dlInformationTransfer, got {c1_choice[0]}")

    body = c1_choice[1]
    tx_id = body.get("rrc-TransactionIdentifier", 0)
    crit = body.get("criticalExtensions", ())

    nas_bytes = b""
    if crit and crit[0] == "dlInformationTransfer":
        ies = crit[1]
        nas_bytes = bytes(ies.get("dedicatedNAS-Message", b""))

    return {
        "message_type": "dlInformationTransfer",
        "tx_id": tx_id,
        "dedicated_nas_bytes": nas_bytes,
    }


def encode_ul_information_transfer(
    dedicated_nas_bytes: bytes = b"",
) -> bytes:
    """Encode ULInformationTransfer into UL-DCCH-Message UPER bytes (TS 38.331 §6.2.2)."""
    msg_dict = {
        "message": (
            "c1",
            (
                "ulInformationTransfer",
                {
                    "criticalExtensions": (
                        "ulInformationTransfer",
                        {
                            "dedicatedNAS-Message": dedicated_nas_bytes,
                        },
                    ),
                },
            ),
        )
    }

    with _ASN1_LOCK:
        NR.UL_DCCH_Message.set_val(msg_dict)
        return NR.UL_DCCH_Message.to_uper()


def decode_ul_information_transfer(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode UL-DCCH-Message UPER bytes containing ULInformationTransfer."""
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 9000:
        raise ValueError(f"UL-DCCH PDU size exceeds maximum limit (9000 bytes): {len(raw_bytes)}")

    with _ASN1_LOCK:
        NR.UL_DCCH_Message.from_uper(raw_bytes)
        val = NR.UL_DCCH_Message.get_val()

    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "c1":
        raise ValueError(f"UL-DCCH-Message not c1 choice: {msg_choice}")

    c1_choice = msg_choice[1]
    if c1_choice[0] != "ulInformationTransfer":
        raise ValueError(f"Expected ulInformationTransfer, got {c1_choice[0]}")

    body = c1_choice[1]
    crit = body.get("criticalExtensions", ())

    nas_bytes = b""
    if crit and crit[0] == "ulInformationTransfer":
        ies = crit[1]
        nas_bytes = bytes(ies.get("dedicatedNAS-Message", b""))

    return {
        "message_type": "ulInformationTransfer",
        "dedicated_nas_bytes": nas_bytes,
    }


def encode_rrc_security_mode_command(
    tx_id: int = 1,
    ciphering_algorithm: str = "nea2",
    integrity_algorithm: str = "nia2",
) -> bytes:
    """Encode SecurityModeCommand into DL-DCCH-Message UPER bytes (TS 38.331 §6.2.2).

    Args:
        tx_id: RRC transaction identifier (0..3).
        ciphering_algorithm: 'nea0', 'nea1', 'nea2', or 'nea3'.
        integrity_algorithm: 'nia0', 'nia1', 'nia2', or 'nia3'.
    """
    if tx_id < 0 or tx_id > 3:
        raise ValueError(f"tx_id must be in range 0..3, got {tx_id}")
    valid_ciph = ("nea0", "nea1", "nea2", "nea3")
    valid_integ = ("nia0", "nia1", "nia2", "nia3")
    if ciphering_algorithm not in valid_ciph:
        raise ValueError(f"Invalid ciphering_algorithm: {ciphering_algorithm}, must be one of {valid_ciph}")
    if integrity_algorithm not in valid_integ:
        raise ValueError(f"Invalid integrity_algorithm: {integrity_algorithm}, must be one of {valid_integ}")

    msg_dict = {
        "message": (
            "c1",
            (
                "securityModeCommand",
                {
                    "rrc-TransactionIdentifier": tx_id,
                    "criticalExtensions": (
                        "securityModeCommand",
                        {
                            "securityConfigSMC": {
                                "securityAlgorithmConfig": {
                                    "cipheringAlgorithm": ciphering_algorithm,
                                    "integrityProtAlgorithm": integrity_algorithm,
                                }
                            }
                        },
                    ),
                },
            ),
        )
    }

    with _ASN1_LOCK:
        NR.DL_DCCH_Message.set_val(msg_dict)
        return NR.DL_DCCH_Message.to_uper()


def decode_rrc_security_mode_command(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode DL-DCCH-Message UPER bytes containing SecurityModeCommand."""
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 9000:
        raise ValueError(f"DL-DCCH PDU size exceeds maximum limit (9000 bytes): {len(raw_bytes)}")

    with _ASN1_LOCK:
        NR.DL_DCCH_Message.from_uper(raw_bytes)
        val = NR.DL_DCCH_Message.get_val()

    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "c1":
        raise ValueError(f"DL-DCCH-Message not c1 choice: {msg_choice}")

    c1_choice = msg_choice[1]
    if c1_choice[0] != "securityModeCommand":
        raise ValueError(f"Expected securityModeCommand, got {c1_choice[0]}")

    body = c1_choice[1]
    tx_id = body.get("rrc-TransactionIdentifier", 0)
    crit = body.get("criticalExtensions", ())

    ciph_algo = "nea0"
    integ_algo = "nia2"
    if crit and crit[0] == "securityModeCommand":
        ies = crit[1]
        sec_cfg = ies.get("securityConfigSMC", {})
        alg_cfg = sec_cfg.get("securityAlgorithmConfig", {})
        ciph_algo = alg_cfg.get("cipheringAlgorithm", "nea0")
        integ_algo = alg_cfg.get("integrityProtAlgorithm", "nia2")

    return {
        "message_type": "securityModeCommand",
        "tx_id": tx_id,
        "ciphering_algorithm": ciph_algo,
        "integrity_algorithm": integ_algo,
    }


def encode_rrc_security_mode_complete(
    tx_id: int = 1,
) -> bytes:
    """Encode SecurityModeComplete into UL-DCCH-Message UPER bytes (TS 38.331 §6.2.2)."""
    if tx_id < 0 or tx_id > 3:
        raise ValueError(f"tx_id must be in range 0..3, got {tx_id}")

    msg_dict = {
        "message": (
            "c1",
            (
                "securityModeComplete",
                {
                    "rrc-TransactionIdentifier": tx_id,
                    "criticalExtensions": (
                        "securityModeComplete",
                        {},
                    ),
                },
            ),
        )
    }

    with _ASN1_LOCK:
        NR.UL_DCCH_Message.set_val(msg_dict)
        return NR.UL_DCCH_Message.to_uper()


def decode_rrc_security_mode_complete(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode UL-DCCH-Message UPER bytes containing SecurityModeComplete."""
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 9000:
        raise ValueError(f"UL-DCCH PDU size exceeds maximum limit (9000 bytes): {len(raw_bytes)}")

    with _ASN1_LOCK:
        NR.UL_DCCH_Message.from_uper(raw_bytes)
        val = NR.UL_DCCH_Message.get_val()

    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "c1":
        raise ValueError(f"UL-DCCH-Message not c1 choice: {msg_choice}")

    c1_choice = msg_choice[1]
    if c1_choice[0] != "securityModeComplete":
        raise ValueError(f"Expected securityModeComplete, got {c1_choice[0]}")

    body = c1_choice[1]
    tx_id = body.get("rrc-TransactionIdentifier", 0)

    return {
        "message_type": "securityModeComplete",
        "tx_id": tx_id,
    }


def encode_rrc_security_mode_failure(
    tx_id: int = 1,
) -> bytes:
    """Encode SecurityModeFailure into UL-DCCH-Message UPER bytes (TS 38.331 §6.2.2)."""
    if tx_id < 0 or tx_id > 3:
        raise ValueError(f"tx_id must be in range 0..3, got {tx_id}")

    msg_dict = {
        "message": (
            "c1",
            (
                "securityModeFailure",
                {
                    "rrc-TransactionIdentifier": tx_id,
                    "criticalExtensions": (
                        "securityModeFailure",
                        {},
                    ),
                },
            ),
        )
    }

    with _ASN1_LOCK:
        NR.UL_DCCH_Message.set_val(msg_dict)
        return NR.UL_DCCH_Message.to_uper()


def decode_rrc_security_mode_failure(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode UL-DCCH-Message UPER bytes containing SecurityModeFailure."""
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 9000:
        raise ValueError(f"UL-DCCH PDU size exceeds maximum limit (9000 bytes): {len(raw_bytes)}")

    with _ASN1_LOCK:
        NR.UL_DCCH_Message.from_uper(raw_bytes)
        val = NR.UL_DCCH_Message.get_val()

    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "c1":
        raise ValueError(f"UL-DCCH-Message not c1 choice: {msg_choice}")

    c1_choice = msg_choice[1]
    if c1_choice[0] != "securityModeFailure":
        raise ValueError(f"Expected securityModeFailure, got {c1_choice[0]}")

    body = c1_choice[1]
    tx_id = body.get("rrc-TransactionIdentifier", 0)

    return {
        "message_type": "securityModeFailure",
        "tx_id": tx_id,
    }



def encode_rrc_ue_capability_enquiry(
    tx_id: int = 1,
    rat_types: Optional[List[str]] = None,
) -> bytes:
    """Encode UECapabilityEnquiry into DL-DCCH-Message UPER bytes (TS 38.331 ?6.2.2).
    
    Args:
        tx_id: RRC transaction identifier (0..3).
        rat_types: List of RAT-Types requested, default ["nr", "eutra-nr", "eutra"].
    """
    if tx_id < 0 or tx_id > 3:
        raise ValueError(f"tx_id must be in range 0..3, got {tx_id}")
    if rat_types is None:
        rat_types = ["nr", "eutra-nr", "eutra"]

    req_list = [{"rat-Type": r} for r in rat_types]
    msg_dict = {
        "message": (
            "c1",
            (
                "ueCapabilityEnquiry",
                {
                    "rrc-TransactionIdentifier": tx_id,
                    "criticalExtensions": (
                        "ueCapabilityEnquiry",
                        {
                            "ue-CapabilityRAT-RequestList": req_list,
                        },
                    ),
                },
            ),
        )
    }
    with _ASN1_LOCK:
        NR.DL_DCCH_Message.set_val(msg_dict)
        return NR.DL_DCCH_Message.to_uper()


def decode_rrc_ue_capability_enquiry(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode DL-DCCH-Message UPER bytes containing UECapabilityEnquiry."""
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 65536:
        raise ValueError(f"DL-DCCH PDU size exceeds maximum limit: {len(raw_bytes)}")

    with _ASN1_LOCK:
        NR.DL_DCCH_Message.from_uper(raw_bytes)
        val = NR.DL_DCCH_Message.get_val()

    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "c1":
        raise ValueError(f"DL-DCCH-Message not c1 choice: {msg_choice}")

    c1_choice = msg_choice[1]
    if c1_choice[0] != "ueCapabilityEnquiry":
        raise ValueError(f"Expected ueCapabilityEnquiry, got {c1_choice[0]}")

    body = c1_choice[1]
    tx_id = body.get("rrc-TransactionIdentifier", 0)
    crit = body.get("criticalExtensions", ())
    req_list = []
    if crit and crit[0] == "ueCapabilityEnquiry":
        for item in crit[1].get("ue-CapabilityRAT-RequestList", []):
            req_list.append(item.get("rat-Type"))

    return {
        "message_type": "ueCapabilityEnquiry",
        "tx_id": tx_id,
        "rat_types": req_list,
    }


def encode_rrc_ue_capability_information(
    tx_id: int = 1,
    containers: Optional[List[Dict[str, Any]]] = None,
) -> bytes:
    """Encode UECapabilityInformation into UL-DCCH-Message UPER bytes (TS 38.331 ?6.2.2).
    
    Args:
        tx_id: RRC transaction identifier (0..3).
        containers: List of dicts, each with 'rat-Type' (str) and 'ue-CapabilityRAT-Container' (bytes).
    """
    if tx_id < 0 or tx_id > 3:
        raise ValueError(f"tx_id must be in range 0..3, got {tx_id}")
    if containers is None:
        containers = []

    msg_dict = {
        "message": (
            "c1",
            (
                "ueCapabilityInformation",
                {
                    "rrc-TransactionIdentifier": tx_id,
                    "criticalExtensions": (
                        "ueCapabilityInformation",
                        {
                            "ue-CapabilityRAT-ContainerList": containers,
                        },
                    ),
                },
            ),
        )
    }
    with _ASN1_LOCK:
        NR.UL_DCCH_Message.set_val(msg_dict)
        return NR.UL_DCCH_Message.to_uper()


def decode_rrc_ue_capability_information(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode UL-DCCH-Message UPER bytes containing UECapabilityInformation."""
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 65536:
        raise ValueError(f"UL-DCCH PDU size exceeds maximum limit (64 KiB): {len(raw_bytes)}")

    with _ASN1_LOCK:
        NR.UL_DCCH_Message.from_uper(raw_bytes)
        val = NR.UL_DCCH_Message.get_val()

    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "c1":
        raise ValueError(f"UL-DCCH-Message not c1 choice: {msg_choice}")

    c1_choice = msg_choice[1]
    if c1_choice[0] != "ueCapabilityInformation":
        raise ValueError(f"Expected ueCapabilityInformation, got {c1_choice[0]}")

    body = c1_choice[1]
    tx_id = body.get("rrc-TransactionIdentifier", 0)
    crit = body.get("criticalExtensions", ())
    container_list = []
    if crit and crit[0] == "ueCapabilityInformation":
        container_list = crit[1].get("ue-CapabilityRAT-ContainerList", [])

    return {
        "message_type": "ueCapabilityInformation",
        "tx_id": tx_id,
        "containers": container_list,
    }


def encode_rrc_reconfiguration(
    tx_id: int = 1,
    srb_id: Optional[int] = 2,
    dedicated_nas_list: Optional[List[bytes]] = None,
    drb_id: Optional[int] = None,
    pdu_session_id: Optional[int] = None,
    qfi_list: Optional[List[int]] = None,
    drb_to_release_list: Optional[List[int]] = None,
    meas_config: Optional[Dict[str, Any]] = None,
    reconfiguration_with_sync: Optional[Dict[str, Any]] = None,
    as_rrc_reconfiguration_only: bool = False,
) -> bytes:
    """Encode RRCReconfiguration into DL-DCCH-Message UPER bytes (TS 38.331 §5.3.5, §6.2.2).
    
    Args:
        tx_id: RRC transaction identifier (0..3).
        srb_id: SRB identity to add/modify (default 2 for SRB2, None if not adding SRB).
        dedicated_nas_list: List of dedicated NAS messages (e.g. Registration Accept).
        drb_id: DRB identity to add/modify (e.g. 1 for DRB1).
        pdu_session_id: PDU session ID associated with SDAP config (default 1).
        qfi_list: Mapped QoS flows for SDAP config (default [1]).
        drb_to_release_list: List of DRB identities to release (e.g. [1]).
        meas_config: Optional MeasConfig dictionary (TS 38.331 §5.5, §6.2.2).
    """
    if tx_id < 0 or tx_id > 3:
        raise ValueError(f"tx_id must be in range 0..3, got {tx_id}")
    if dedicated_nas_list is None:
        dedicated_nas_list = []

    rrc_ies: Dict[str, Any] = {}
    rbc: Dict[str, Any] = {}
    if srb_id:
        rbc["srb-ToAddModList"] = [{"srb-Identity": srb_id}]
    if drb_to_release_list:
        rbc["drb-ToReleaseList"] = drb_to_release_list
    if drb_id:
        rbc["drb-ToAddModList"] = [
            {
                "drb-Identity": drb_id,
                "cnAssociation": (
                    "sdap-Config",
                    {
                        "pdu-Session": pdu_session_id or 1,
                        "sdap-HeaderDL": "absent",
                        "sdap-HeaderUL": "present",
                        "defaultDRB": True,
                        "mappedQoS-FlowsToAdd": qfi_list or [1],
                    },
                ),
                "pdcp-Config": {
                    "drb": {
                        "pdcp-SN-SizeUL": "len18bits",
                        "pdcp-SN-SizeDL": "len18bits",
                        "discardTimer": "ms100",
                        "headerCompression": ("notUsed", 0),
                    },
                },
            }
        ]

    if rbc:
        rrc_ies["radioBearerConfig"] = rbc

    if meas_config is not None:
        rrc_ies["measConfig"] = meas_config

    nce: Dict[str, Any] = {}
    if dedicated_nas_list:
        nce["dedicatedNAS-MessageList"] = dedicated_nas_list

    if reconfiguration_with_sync:
        cgc = NR.CellGroupConfig
        target_pci = reconfiguration_with_sync.get("target_pci", 1)
        new_c_rnti = reconfiguration_with_sync.get("new_c_rnti", 0x4602)
        t304 = reconfiguration_with_sync.get("t304", "ms1000")
        cgc.set_val({
            "cellGroupId": 0,
            "spCellConfig": {
                "reconfigurationWithSync": {
                    "spCellConfigCommon": {
                        "physCellId": target_pci,
                        "dmrs-TypeA-Position": "pos2",
                        "ss-PBCH-BlockPower": -60,
                    },
                    "newUE-Identity": new_c_rnti,
                    "t304": t304,
                }
            }
        })
        nce["masterCellGroup"] = cgc.to_uper()
        ncc = reconfiguration_with_sync.get("ncc")
        if ncc is not None:
            nce["masterKeyUpdate"] = {
                "keySetChangeIndicator": True,
                "nextHopChainingCount": int(ncc),
            }

    if nce:
        rrc_ies["nonCriticalExtension"] = nce

    rrc_seq = {
        "rrc-TransactionIdentifier": tx_id,
        "criticalExtensions": (
            "rrcReconfiguration",
            rrc_ies,
        ),
    }
    if as_rrc_reconfiguration_only:
        with _ASN1_LOCK:
            NR.RRCReconfiguration.set_val(rrc_seq)
            return NR.RRCReconfiguration.to_uper()

    val = {
        "message": (
            "c1",
            (
                "rrcReconfiguration",
                rrc_seq,
            ),
        )
    }
    with _ASN1_LOCK:
        NR.DL_DCCH_Message.set_val(val)
        return NR.DL_DCCH_Message.to_uper()


def decode_rrc_reconfiguration(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode DL-DCCH-Message UPER bytes containing RRCReconfiguration."""
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 65536:
        raise ValueError(f"DL-DCCH PDU size exceeds maximum limit: {len(raw_bytes)}")

    body = None
    with _ASN1_LOCK:
        try:
            NR.DL_DCCH_Message.from_uper(raw_bytes)
            val = NR.DL_DCCH_Message.get_val()
            msg_choice = val.get("message", ())
            if msg_choice and msg_choice[0] == "c1" and msg_choice[1][0] == "rrcReconfiguration":
                body = msg_choice[1][1]
        except Exception:
            pass

        if body is None:
            try:
                NR.RRCReconfiguration.from_uper(raw_bytes)
                body = NR.RRCReconfiguration.get_val()
            except Exception:
                try:
                    NR.RRCReconfiguration.from_aper(raw_bytes)
                    body = NR.RRCReconfiguration.get_val()
                except Exception as e:
                    raise ValueError(f"Failed to decode RRCReconfiguration: {e}") from e
    tx_id = body.get("rrc-TransactionIdentifier", 0)
    crit = body.get("criticalExtensions", ())

    srbs = []
    drbs = []
    drbs_to_release = []
    sdap_configs = []
    nas_list = []
    meas_config = None
    if crit and crit[0] == "rrcReconfiguration":
        crit_dict = crit[1]
        if "radioBearerConfig" in crit_dict:
            rbc = crit_dict["radioBearerConfig"]
            for item in rbc.get("srb-ToAddModList", []):
                srbs.append(item.get("srb-Identity"))
            for item in rbc.get("drb-ToAddModList", []):
                drbs.append(item.get("drb-Identity"))
                cn_assoc = item.get("cnAssociation", ())
                if cn_assoc and cn_assoc[0] == "sdap-Config":
                    sdap_configs.append(cn_assoc[1])
            drbs_to_release = list(rbc.get("drb-ToReleaseList", []))
        if "measConfig" in crit_dict:
            meas_config = crit_dict["measConfig"]
        reconfig_sync = None
        if "nonCriticalExtension" in crit_dict:
            nce = crit_dict["nonCriticalExtension"]
            nas_list = nce.get("dedicatedNAS-MessageList", [])
            mcg = nce.get("masterCellGroup")
            if mcg:
                if isinstance(mcg, tuple) and mcg[0] == "CellGroupConfig":
                    cgc_dict = mcg[1]
                elif isinstance(mcg, (bytes, bytearray)):
                    cgc_obj = NR.CellGroupConfig
                    cgc_obj.from_uper(mcg)
                    cgc_dict = cgc_obj.get_val()
                else:
                    cgc_dict = {}
                sync_val = cgc_dict.get("spCellConfig", {}).get("reconfigurationWithSync", {})
                if sync_val:
                    mku = nce.get("masterKeyUpdate")
                    reconfig_sync = {
                        "target_pci": sync_val.get("spCellConfigCommon", {}).get("physCellId"),
                        "new_c_rnti": sync_val.get("newUE-Identity"),
                        "t304": sync_val.get("t304"),
                    }
                    if mku:
                        reconfig_sync["ncc"] = mku.get("nextHopChainingCount")

    return {
        "message_type": "rrcReconfiguration",
        "tx_id": tx_id,
        "srb_ids": srbs,
        "drb_ids": drbs,
        "drb_to_release_list": drbs_to_release,
        "sdap_configs": sdap_configs,
        "dedicated_nas_list": nas_list,
        "meas_config": meas_config,
        "reconfiguration_with_sync": reconfig_sync,
    }


def encode_rrc_reconfiguration_complete(tx_id: int = 1) -> bytes:
    """Encode RRCReconfigurationComplete into UL-DCCH-Message UPER bytes (TS 38.331 §5.3.5, §6.2.2)."""
    if tx_id < 0 or tx_id > 3:
        raise ValueError(f"tx_id must be in range 0..3, got {tx_id}")

    val = {
        "message": (
            "c1",
            (
                "rrcReconfigurationComplete",
                {
                    "rrc-TransactionIdentifier": tx_id,
                    "criticalExtensions": (
                        "rrcReconfigurationComplete",
                        {},
                    ),
                },
            ),
        )
    }
    with _ASN1_LOCK:
        NR.UL_DCCH_Message.set_val(val)
        return NR.UL_DCCH_Message.to_uper()


def decode_rrc_reconfiguration_complete(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode UL-DCCH-Message UPER bytes containing RRCReconfigurationComplete."""
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 65536:
        raise ValueError(f"UL-DCCH PDU size exceeds maximum limit: {len(raw_bytes)}")

    with _ASN1_LOCK:
        NR.UL_DCCH_Message.from_uper(raw_bytes)
        val = NR.UL_DCCH_Message.get_val()

    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "c1":
        raise ValueError(f"UL-DCCH-Message not c1 choice: {msg_choice}")

    c1_choice = msg_choice[1]
    if c1_choice[0] != "rrcReconfigurationComplete":
        raise ValueError(f"Expected rrcReconfigurationComplete, got {c1_choice[0]}")

    body = c1_choice[1]
    tx_id = body.get("rrc-TransactionIdentifier", 0)

    return {
        "message_type": "rrcReconfigurationComplete",
        "tx_id": tx_id,
    }


def encode_rrc_release(
    tx_id: int = 1,
    suspend_config: Optional[Dict[str, Any]] = None,
    redirected_carrier_info: Optional[Dict[str, Any]] = None,
) -> bytes:
    """Encode RRCRelease into DL-DCCH-Message UPER bytes (TS 38.331 §5.3.8, §6.2.2).
    
    If suspend_config is None and redirected_carrier_info is None -> RRCRelease to RRC_IDLE.
    If suspend_config is provided -> RRCRelease to RRC_INACTIVE.
    If redirected_carrier_info is provided -> RRCRelease with redirection (e.g. EPS Fallback to E-UTRA).
    """
    if tx_id < 0 or tx_id > 3:
        raise ValueError(f"tx_id must be in range 0..3, got {tx_id}")

    rrc_release_ies: Dict[str, Any] = {}
    if suspend_config is not None:
        full_irnti = suspend_config.get("full_i_rnti", 0x123456789A)
        short_irnti = suspend_config.get("short_i_rnti", 0x123456)
        paging_cycle = suspend_config.get("ran_paging_cycle", "rf32")
        t380 = suspend_config.get("t380", "min30")
        ncc = suspend_config.get("next_hop_chaining_count", 0)
        cell_id = suspend_config.get("cell_id", 1)

        rrc_release_ies["suspendConfig"] = {
            "fullI-RNTI": (full_irnti, 40),
            "shortI-RNTI": (short_irnti, 24),
            "ran-PagingCycle": paging_cycle,
            "ran-NotificationAreaInfo": ("cellList", [{"ran-AreaCells": [(cell_id, 36)]}]),
            "t380": t380,
            "nextHopChainingCount": ncc,
        }

    if redirected_carrier_info is not None:
        if "eutra" in redirected_carrier_info:
            einfo = redirected_carrier_info["eutra"]
            earfcn = einfo.get("eutraFrequency", einfo.get("earfcn", 1800))
            cn_type = einfo.get("cnType", einfo.get("cn_type", "epc"))
            rrc_release_ies["redirectedCarrierInfo"] = (
                "eutra",
                {
                    "eutraFrequency": earfcn,
                    "cnType": cn_type,
                },
            )
        elif "nr" in redirected_carrier_info:
            rrc_release_ies["redirectedCarrierInfo"] = ("nr", redirected_carrier_info["nr"])

    val = {
        "message": (
            "c1",
            (
                "rrcRelease",
                {
                    "rrc-TransactionIdentifier": tx_id,
                    "criticalExtensions": (
                        "rrcRelease",
                        rrc_release_ies,
                    ),
                },
            ),
        )
    }
    with _ASN1_LOCK:
        NR.DL_DCCH_Message.set_val(val)
        return NR.DL_DCCH_Message.to_uper()


def decode_rrc_release(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode DL-DCCH-Message UPER bytes containing RRCRelease."""
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 65536:
        raise ValueError(f"DL-DCCH PDU size exceeds maximum limit: {len(raw_bytes)}")

    with _ASN1_LOCK:
        NR.DL_DCCH_Message.from_uper(raw_bytes)
        val = NR.DL_DCCH_Message.get_val()

    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "c1":
        raise ValueError(f"DL-DCCH-Message not c1 choice: {msg_choice}")

    c1_choice = msg_choice[1]
    if c1_choice[0] != "rrcRelease":
        raise ValueError(f"Expected rrcRelease, got {c1_choice[0]}")

    body = c1_choice[1]
    tx_id = body.get("rrc-TransactionIdentifier", 0)
    crit = body.get("criticalExtensions", ())
    sc_dict = None
    if crit and crit[0] == "rrcRelease":
        ies = crit[1]
        sc_raw = ies.get("suspendConfig")
        if sc_raw:
            full_i_rnti_tup = sc_raw.get("fullI-RNTI", (0, 40))
            short_i_rnti_tup = sc_raw.get("shortI-RNTI", (0, 24))
            sc_dict = {
                "full_i_rnti": full_i_rnti_tup[0] if isinstance(full_i_rnti_tup, tuple) else full_i_rnti_tup,
                "short_i_rnti": short_i_rnti_tup[0] if isinstance(short_i_rnti_tup, tuple) else short_i_rnti_tup,
                "ran_paging_cycle": sc_raw.get("ran-PagingCycle"),
                "t380": sc_raw.get("t380"),
                "next_hop_chaining_count": sc_raw.get("nextHopChainingCount", 0),
            }

        red_raw = ies.get("redirectedCarrierInfo")
        red_dict = None
        if red_raw and isinstance(red_raw, tuple) and len(red_raw) == 2:
            red_choice, red_val = red_raw
            if red_choice == "eutra":
                red_dict = {
                    "type": "eutra",
                    "earfcn": red_val.get("eutraFrequency"),
                    "cn_type": red_val.get("cnType"),
                }
            elif red_choice == "nr":
                red_dict = {
                    "type": "nr",
                    "carrier_info": red_val,
                }

    return {
        "message_type": "rrcRelease",
        "tx_id": tx_id,
        "suspend_config": sc_dict,
        "redirected_carrier_info": red_dict,
    }


def encode_rrc_resume(tx_id: int = 1) -> bytes:
    """Encode RRCResume into DL-DCCH-Message UPER bytes (TS 38.331 §5.3.13, §6.2.2)."""
    if tx_id < 0 or tx_id > 3:
        raise ValueError(f"tx_id must be in range 0..3, got {tx_id}")

    val = {
        "message": (
            "c1",
            (
                "rrcResume",
                {
                    "rrc-TransactionIdentifier": tx_id,
                    "criticalExtensions": (
                        "rrcResume",
                        {},
                    ),
                },
            ),
        )
    }
    with _ASN1_LOCK:
        NR.DL_DCCH_Message.set_val(val)
        return NR.DL_DCCH_Message.to_uper()


def decode_rrc_resume(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode DL-DCCH-Message UPER bytes containing RRCResume."""
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 65536:
        raise ValueError(f"DL-DCCH PDU size exceeds maximum limit: {len(raw_bytes)}")

    with _ASN1_LOCK:
        NR.DL_DCCH_Message.from_uper(raw_bytes)
        val = NR.DL_DCCH_Message.get_val()

    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "c1":
        raise ValueError(f"DL-DCCH-Message not c1 choice: {msg_choice}")

    c1_choice = msg_choice[1]
    if c1_choice[0] != "rrcResume":
        raise ValueError(f"Expected rrcResume, got {c1_choice[0]}")

    body = c1_choice[1]
    tx_id = body.get("rrc-TransactionIdentifier", 0)

    return {
        "message_type": "rrcResume",
        "tx_id": tx_id,
    }


def encode_rrc_resume_complete(tx_id: int = 1, selected_plmn_id: int = 1) -> bytes:
    """Encode RRCResumeComplete into UL-DCCH-Message UPER bytes (TS 38.331 §5.3.13, §6.2.2)."""
    if tx_id < 0 or tx_id > 3:
        raise ValueError(f"tx_id must be in range 0..3, got {tx_id}")

    val = {
        "message": (
            "c1",
            (
                "rrcResumeComplete",
                {
                    "rrc-TransactionIdentifier": tx_id,
                    "criticalExtensions": (
                        "rrcResumeComplete",
                        {
                            "selectedPLMN-Identity": selected_plmn_id,
                        },
                    ),
                },
            ),
        )
    }
    with _ASN1_LOCK:
        NR.UL_DCCH_Message.set_val(val)
        return NR.UL_DCCH_Message.to_uper()


def decode_rrc_resume_complete(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode UL-DCCH-Message UPER bytes containing RRCResumeComplete."""
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 65536:
        raise ValueError(f"UL-DCCH PDU size exceeds maximum limit: {len(raw_bytes)}")

    with _ASN1_LOCK:
        NR.UL_DCCH_Message.from_uper(raw_bytes)
        val = NR.UL_DCCH_Message.get_val()

    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "c1":
        raise ValueError(f"UL-DCCH-Message not c1 choice: {msg_choice}")

    c1_choice = msg_choice[1]
    if c1_choice[0] != "rrcResumeComplete":
        raise ValueError(f"Expected rrcResumeComplete, got {c1_choice[0]}")

    body = c1_choice[1]
    tx_id = body.get("rrc-TransactionIdentifier", 0)
    crit = body.get("criticalExtensions", ())
    selected_plmn_id = 1
    if crit and crit[0] == "rrcResumeComplete":
        selected_plmn_id = crit[1].get("selectedPLMN-Identity", 1)

    return {
        "message_type": "rrcResumeComplete",
        "tx_id": tx_id,
        "selected_plmn_id": selected_plmn_id,
    }


def encode_rrc_resume_request(
    short_i_rnti: int,
    resume_mac_i: int,
    resume_cause: str = "mo-Data",
) -> bytes:
    """Encode RRCResumeRequest into UL-CCCH-Message UPER bytes (TS 38.331 §5.3.13, §6.2.2)."""
    val = {
        "message": (
            "c1",
            (
                "rrcResumeRequest",
                {
                    "rrcResumeRequest": {
                        "resumeIdentity": (short_i_rnti, 24),
                        "resumeMAC-I": (resume_mac_i, 16),
                        "resumeCause": resume_cause,
                        "spare": (0, 1),
                    }
                },
            ),
        )
    }
    with _ASN1_LOCK:
        NR.UL_CCCH_Message.set_val(val)
        return NR.UL_CCCH_Message.to_uper()


def decode_rrc_resume_request(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode UL-CCCH-Message UPER bytes containing RRCResumeRequest."""
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 65536:
        raise ValueError(f"UL-CCCH PDU size exceeds maximum limit: {len(raw_bytes)}")

    with _ASN1_LOCK:
        NR.UL_CCCH_Message.from_uper(raw_bytes)
        val = NR.UL_CCCH_Message.get_val()

    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "c1":
        raise ValueError(f"UL-CCCH-Message not c1 choice: {msg_choice}")

    c1_choice = msg_choice[1]
    if c1_choice[0] != "rrcResumeRequest":
        raise ValueError(f"Expected rrcResumeRequest, got {c1_choice[0]}")

    body = c1_choice[1].get("rrcResumeRequest", {})
    r_id_tup = body.get("resumeIdentity", (0, 24))
    short_i_rnti = r_id_tup[0] if isinstance(r_id_tup, tuple) else r_id_tup
    mac_i_tup = body.get("resumeMAC-I", (0, 16))
    resume_mac_i = mac_i_tup[0] if isinstance(mac_i_tup, tuple) else mac_i_tup

    return {
        "message_type": "rrcResumeRequest",
        "short_i_rnti": short_i_rnti,
        "resume_mac_i": resume_mac_i,
        "resume_cause": body.get("resumeCause", "mo-Data"),
    }


def compute_resume_mac_i(
    k_rrc_int: bytes,
    pci: int,
    cell_id: int,
    c_rnti: int,
) -> int:
    """Compute 16-bit resumeMAC-I per 3GPP TS 38.331 §5.3.13.3.
    
    Calculated over VarResumeMAC-Input {sourcePhysCellId, targetCellIdentity, source-c-RNTI}
    with COUNT=0xFFFFFFFF, BEARER=0x1F, DIRECTION=1 using 128-NIA2.
    Returns 16-bit integer (least significant 16 bits of MAC-I).
    """
    with _ASN1_LOCK:
        v = RRCNR.NR_UE_Variables.VarResumeMAC_Input
        v.set_val({
            "sourcePhysCellId": pci,
            "targetCellIdentity": (cell_id, 36),
            "source-c-RNTI": c_rnti,
        })
        enc_uper = v.to_uper()

    mac_4 = compute_nia2(
        key=k_rrc_int,
        count=0xFFFFFFFF,
        bearer=0x1F,
        direction=1,
        message=enc_uper,
    )
    return int.from_bytes(mac_4[-2:], "big")


def verify_resume_mac_i(
    k_rrc_int: bytes,
    pci: int,
    cell_id: int,
    c_rnti: int,
    candidate_mac_i: int,
) -> bool:
    """Verify resumeMAC-I matching calculated 16-bit value."""
    expected = compute_resume_mac_i(k_rrc_int, pci, cell_id, c_rnti)
    return expected == candidate_mac_i


def build_meas_config(
    meas_id: int = 1,
    meas_object_id: int = 1,
    report_config_id: int = 1,
    ssb_frequency: int = 640000,
    ssb_subcarrier_spacing: str = "kHz30",
    carrier_freq_eutra: int = 1800,
    event_type: str = "eventA3",
    a3_offset_db: int = 2,
    offset_db: Optional[int] = None,
    thresh1_dbm: float = -80.0,
    thresh2_dbm: float = -75.0,
    hysteresis_db: float = 1.0,
    time_to_trigger: str = "ms320",
    filter_coefficient_rsrp: str = "fc4",
    filter_coefficient_rsrq: str = "fc4",
    filter_coefficient_sinr: str = "fc4",
    max_report_cells: int = 4,
    report_interval: str = "ms1024",
    report_amount: str = "r1",
) -> Dict[str, Any]:
    """Build a standard 3GPP MeasConfig dictionary for RRCReconfiguration (TS 38.331 §5.5, §6.2.2).
    
    Supports:
    - Intra-NR events: eventA1, eventA2, eventA3, eventA4, eventA5, eventA6.
    - Inter-RAT events: eventB1, eventB2 (with measObjectEUTRA and reportConfigInterRAT).
    """
    filt = {
        "filterCoefficientRSRP": filter_coefficient_rsrp,
        "filterCoefficientRSRQ": filter_coefficient_rsrq,
        "filterCoefficientRS-SINR": filter_coefficient_sinr,
    }

    def _rsrp_range(v: float) -> int:
        return max(0, min(127, int(round(v + 156))))

    def _rsrp_range_eutra(v: float) -> int:
        return max(0, min(97, int(round(v + 140))))

    eff_offset = offset_db if offset_db is not None else a3_offset_db
    hys_int = int(round(hysteresis_db * 2))
    is_inter_rat = event_type in ("eventB1", "eventB2")

    if event_type == "eventA1":
        event_id_val = (
            "eventA1",
            {
                "a1-Threshold": ("rsrp", _rsrp_range(thresh1_dbm)),
                "reportOnLeave": False,
                "hysteresis": hys_int,
                "timeToTrigger": time_to_trigger,
            },
        )
    elif event_type == "eventA2":
        event_id_val = (
            "eventA2",
            {
                "a2-Threshold": ("rsrp", _rsrp_range(thresh1_dbm)),
                "reportOnLeave": False,
                "hysteresis": hys_int,
                "timeToTrigger": time_to_trigger,
            },
        )
    elif event_type == "eventA3":
        event_id_val = (
            "eventA3",
            {
                "a3-Offset": ("rsrp", eff_offset),
                "reportOnLeave": False,
                "hysteresis": hys_int,
                "timeToTrigger": time_to_trigger,
                "useAllowedCellList": False,
            },
        )
    elif event_type == "eventA4":
        event_id_val = (
            "eventA4",
            {
                "a4-Threshold": ("rsrp", _rsrp_range(thresh1_dbm)),
                "reportOnLeave": False,
                "hysteresis": hys_int,
                "timeToTrigger": time_to_trigger,
                "useAllowedCellList": False,
            },
        )
    elif event_type == "eventA5":
        event_id_val = (
            "eventA5",
            {
                "a5-Threshold1": ("rsrp", _rsrp_range(thresh1_dbm)),
                "a5-Threshold2": ("rsrp", _rsrp_range(thresh2_dbm)),
                "reportOnLeave": False,
                "hysteresis": hys_int,
                "timeToTrigger": time_to_trigger,
                "useAllowedCellList": False,
            },
        )
    elif event_type == "eventA6":
        event_id_val = (
            "eventA6",
            {
                "a6-Offset": ("rsrp", eff_offset),
                "reportOnLeave": False,
                "hysteresis": hys_int,
                "timeToTrigger": time_to_trigger,
                "useAllowedCellList": False,
            },
        )
    elif event_type == "eventB1":
        event_id_val = (
            "eventB1",
            {
                "b1-ThresholdEUTRA": ("rsrp", _rsrp_range_eutra(thresh1_dbm)),
                "reportOnLeave": False,
                "hysteresis": hys_int,
                "timeToTrigger": time_to_trigger,
            },
        )
    elif event_type == "eventB2":
        event_id_val = (
            "eventB2",
            {
                "b2-Threshold1": ("rsrp", _rsrp_range(thresh1_dbm)),
                "b2-Threshold2EUTRA": ("rsrp", _rsrp_range_eutra(thresh2_dbm)),
                "reportOnLeave": False,
                "hysteresis": hys_int,
                "timeToTrigger": time_to_trigger,
            },
        )
    else:
        raise ValueError(f"Unsupported event_type: {event_type}")

    if is_inter_rat:
        meas_obj_val = (
            "measObjectEUTRA",
            {
                "carrierFreq": carrier_freq_eutra,
                "allowedMeasBandwidth": "mbw50",
                "eutra-PresenceAntennaPort1": True,
                "widebandRSRQ-Meas": False,
            },
        )
        report_cfg_val = (
            "reportConfigInterRAT",
            {
                "reportType": (
                    "eventTriggered",
                    {
                        "eventId": event_id_val,
                        "rsType": "ssb",
                        "reportInterval": report_interval,
                        "reportAmount": report_amount,
                        "reportQuantity": {
                            "rsrp": True,
                            "rsrq": True,
                            "sinr": True,
                        },
                        "maxReportCells": max_report_cells,
                    },
                )
            },
        )
    else:
        meas_obj_val = (
            "measObjectNR",
            {
                "ssbFrequency": ssb_frequency,
                "ssbSubcarrierSpacing": ssb_subcarrier_spacing,
                "referenceSignalConfig": {},
                "quantityConfigIndex": 1,
                "offsetMO": {
                    "rsrpOffsetSSB": "dB0",
                    "rsrqOffsetSSB": "dB0",
                    "sinrOffsetSSB": "dB0",
                    "rsrpOffsetCSI-RS": "dB0",
                    "rsrqOffsetCSI-RS": "dB0",
                    "sinrOffsetCSI-RS": "dB0",
                },
            },
        )
        report_cfg_val = (
            "reportConfigNR",
            {
                "reportType": (
                    "eventTriggered",
                    {
                        "eventId": event_id_val,
                        "rsType": "ssb",
                        "reportInterval": report_interval,
                        "reportAmount": report_amount,
                        "reportQuantityCell": {
                            "rsrp": True,
                            "rsrq": True,
                            "sinr": True,
                        },
                        "maxReportCells": max_report_cells,
                        "includeBeamMeasurements": False,
                    },
                )
            },
        )

    return {
        "measObjectToAddModList": [
            {
                "measObjectId": meas_object_id,
                "measObject": meas_obj_val,
            }
        ],
        "reportConfigToAddModList": [
            {
                "reportConfigId": report_config_id,
                "reportConfig": report_cfg_val,
            }
        ],
        "measIdToAddModList": [
            {
                "measId": meas_id,
                "measObjectId": meas_object_id,
                "reportConfigId": report_config_id,
            }
        ],
        "quantityConfig": {
            "quantityConfigNR-List": [
                {
                    "quantityConfigCell": {
                        "ssb-FilterConfig": filt,
                        "csi-RS-FilterConfig": filt,
                    }
                }
            ]
        },
    }


def encode_measurement_report(
    meas_id: int = 1,
    serv_pci: int = 1,
    serv_rsrp_dbm: float = -90.0,
    serv_rsrq_db: Optional[float] = None,
    serv_sinr_db: Optional[float] = None,
    neigh_meas_list: Optional[List[Dict[str, Any]]] = None,
    eutra_neigh_meas_list: Optional[List[Dict[str, Any]]] = None,
    location_coords: Optional[Tuple[float, float]] = None,
) -> bytes:
    """Encode MeasurementReport into UL-DCCH-Message UPER bytes (TS 38.331 §5.5.5, §6.2.2)."""
    def _rsrp_range(v: float) -> int:
        return max(0, min(127, int(round(v + 156))))

    def _rsrq_range(v: float) -> int:
        return max(0, min(127, int(round((v + 43) * 2))))

    def _sinr_range(v: float) -> int:
        return max(0, min(127, int(round((v + 23) * 2))))

    def _rsrp_range_eutra(v: float) -> int:
        return max(0, min(97, int(round(v + 140))))

    serv_cell_results: Dict[str, Any] = {
        "rsrp": _rsrp_range(serv_rsrp_dbm),
    }
    if serv_rsrq_db is not None:
        serv_cell_results["rsrq"] = _rsrq_range(serv_rsrq_db)
    else:
        serv_cell_results["rsrq"] = 50
    if serv_sinr_db is not None:
        serv_cell_results["sinr"] = _sinr_range(serv_sinr_db)
    else:
        serv_cell_results["sinr"] = 40

    meas_results: Dict[str, Any] = {
        "measId": meas_id,
        "measResultServingMOList": [
            {
                "servCellId": 0,
                "measResultServingCell": {
                    "physCellId": serv_pci,
                    "measResult": {
                        "cellResults": {
                            "resultsSSB-Cell": serv_cell_results,
                        }
                    },
                },
            }
        ],
    }

    if eutra_neigh_meas_list:
        nr_eutra = []
        for n in eutra_neigh_meas_list:
            n_pci = n.get("pci", 100)
            n_rsrp = n.get("rsrp_dbm", -80.0)
            n_cell_res: Dict[str, Any] = {
                "rsrp": _rsrp_range_eutra(n_rsrp),
                "rsrq": max(0, min(34, int(round((n.get("rsrq_db", -10.0) + 19.5) * 2)))) if n.get("rsrq_db") is not None else 20,
                "sinr": max(0, min(127, int(round((n.get("sinr_db", 15.0) + 23) * 2)))) if n.get("sinr_db") is not None else 45,
            }
            nr_eutra.append({
                "eutra-PhysCellId": n_pci,
                "measResult": n_cell_res,
            })
        meas_results["measResultNeighCells"] = ("measResultListEUTRA", nr_eutra)
    elif neigh_meas_list:
        nr_neighs = []
        for n in neigh_meas_list:
            n_pci = n.get("pci", 2)
            n_rsrp = n.get("rsrp_dbm", -80.0)
            n_cell_res: Dict[str, Any] = {
                "rsrp": _rsrp_range(n_rsrp),
            }
            if n.get("rsrq_db") is not None:
                n_cell_res["rsrq"] = _rsrq_range(n["rsrq_db"])
            else:
                n_cell_res["rsrq"] = 55
            if n.get("sinr_db") is not None:
                n_cell_res["sinr"] = _sinr_range(n["sinr_db"])
            else:
                n_cell_res["sinr"] = 45

            nr_neighs.append({
                "physCellId": n_pci,
                "measResult": {
                    "cellResults": {
                        "resultsSSB-Cell": n_cell_res,
                    }
                },
            })
        meas_results["measResultNeighCells"] = ("measResultListNR", nr_neighs)

    if location_coords is not None:
        meas_results["locationInfo-r16"] = {
            "commonLocationInfo-r16": {
                "locationCoordinate-r16": coords_to_ellipsoid_point(location_coords[0], location_coords[1]),
            }
        }

    val = {
        "message": (
            "c1",
            (
                "measurementReport",
                {
                    "criticalExtensions": (
                        "measurementReport",
                        {
                            "measResults": meas_results,
                        },
                    )
                },
            ),
        )
    }

    with _ASN1_LOCK:
        NR.UL_DCCH_Message.set_val(val)
        return NR.UL_DCCH_Message.to_uper()


def decode_measurement_report(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode UL-DCCH-Message UPER bytes containing MeasurementReport (TS 38.331 §6.2.2)."""
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 8192:
        raise ValueError(f"UL-DCCH MeasurementReport PDU size exceeds maximum limit: {len(raw_bytes)}")

    with _ASN1_LOCK:
        NR.UL_DCCH_Message.from_uper(raw_bytes)
        val = NR.UL_DCCH_Message.get_val()

    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "c1":
        raise ValueError(f"UL-DCCH-Message not c1 choice: {msg_choice}")

    c1_choice = msg_choice[1]
    if c1_choice[0] != "measurementReport":
        raise ValueError(f"Expected measurementReport, got {c1_choice[0]}")

    body = c1_choice[1]
    crit = body.get("criticalExtensions", ())
    if not crit or crit[0] != "measurementReport":
        raise ValueError(f"MeasurementReport missing criticalExtensions: {crit}")

    meas_results = crit[1].get("measResults", {})
    meas_id = meas_results.get("measId", 0)

    serv_mo_list = meas_results.get("measResultServingMOList", [])
    serv_cell_info: Dict[str, Any] = {}
    if serv_mo_list:
        serv_sc = serv_mo_list[0].get("measResultServingCell", {})
        pci = serv_sc.get("physCellId", 0)
        ssb_cell = serv_sc.get("measResult", {}).get("cellResults", {}).get("resultsSSB-Cell", {})
        serv_cell_info = {
            "pci": pci,
            "rsrp_dbm": (ssb_cell.get("rsrp", 0) - 156.0) if "rsrp" in ssb_cell else None,
            "rsrq_db": ((ssb_cell.get("rsrq", 0) / 2.0) - 43.0) if "rsrq" in ssb_cell else None,
            "sinr_db": ((ssb_cell.get("sinr", 0) / 2.0) - 23.0) if "sinr" in ssb_cell else None,
        }

    neigh_cells: List[Dict[str, Any]] = []
    eutra_cells: List[Dict[str, Any]] = []
    neigh_choice = meas_results.get("measResultNeighCells")
    if neigh_choice:
        if neigh_choice[0] == "measResultListNR":
            for n in neigh_choice[1]:
                pci = n.get("physCellId", 0)
                ssb_cell = n.get("measResult", {}).get("cellResults", {}).get("resultsSSB-Cell", {})
                neigh_cells.append({
                    "pci": pci,
                    "rsrp_dbm": (ssb_cell.get("rsrp", 0) - 156.0) if "rsrp" in ssb_cell else None,
                    "rsrq_db": ((ssb_cell.get("rsrq", 0) / 2.0) - 43.0) if "rsrq" in ssb_cell else None,
                    "sinr_db": ((ssb_cell.get("sinr", 0) / 2.0) - 23.0) if "sinr" in ssb_cell else None,
                })
        elif neigh_choice[0] == "measResultListEUTRA":
            for n in neigh_choice[1]:
                pci = n.get("eutra-PhysCellId", 0)
                mr = n.get("measResult", {})
                eutra_cells.append({
                    "pci": pci,
                    "rsrp_dbm": (mr.get("rsrp", 0) - 140.0) if "rsrp" in mr else None,
                    "rsrq_db": ((mr.get("rsrq", 0) / 2.0) - 19.5) if "rsrq" in mr else None,
                    "sinr_db": ((mr.get("sinr", 0) / 2.0) - 23.0) if "sinr" in mr else None,
                })

    loc_info = meas_results.get("locationInfo-r16")
    location_coords = None
    if loc_info:
        coord_bytes = loc_info.get("commonLocationInfo-r16", {}).get("locationCoordinate-r16")
        if coord_bytes:
            location_coords = ellipsoid_point_to_coords(coord_bytes)

    return {
        "message_type": "measurementReport",
        "meas_id": meas_id,
        "serv_cell": serv_cell_info,
        "neigh_cells": neigh_cells,
        "eutra_cells": eutra_cells,
        "location_coords": location_coords,
    }


def compute_short_mac_i(
    k_rrc_int: bytes,
    pci: int,
    cell_id: Any,
    c_rnti: int,
) -> int:
    """Compute 16-bit shortMAC-I per 3GPP TS 38.331 §5.3.7.4 and TS 33.501.
    
    Calculated over VarShortMAC-Input {sourcePhysCellId, targetCellIdentity, source-c-RNTI}
    with COUNT=0xFFFFFFFF, BEARER=0x1F, DIRECTION=1 using 128-NIA2.
    Returns 16-bit integer (least significant 16 bits of MAC-I).
    """
    if isinstance(cell_id, str):
        import re
        digits = re.sub(r"\D", "", cell_id)
        cell_id = int(digits) if digits else 1
    elif not isinstance(cell_id, int):
        cell_id = int(cell_id)

    if not isinstance(pci, int):
        pci = int(pci)
    if not isinstance(c_rnti, int):
        c_rnti = int(c_rnti)

    with _ASN1_LOCK:
        v = RRCNR.NR_UE_Variables.VarShortMAC_Input
        v.set_val({
            "sourcePhysCellId": pci,
            "targetCellIdentity": (cell_id, 36),
            "source-c-RNTI": c_rnti,
        })
        enc_uper = v.to_uper()

    mac_4 = compute_nia2(
        key=k_rrc_int,
        count=0xFFFFFFFF,
        bearer=0x1F,
        direction=1,
        message=enc_uper,
    )
    return int.from_bytes(mac_4[-2:], "big")


def verify_short_mac_i(
    k_rrc_int: bytes,
    pci: int,
    cell_id: int,
    c_rnti: int,
    received_short_mac_i: int,
) -> bool:
    """Verify received shortMAC-I against expected value."""
    if not k_rrc_int or len(k_rrc_int) != 16:
        return False
    expected = compute_short_mac_i(k_rrc_int, pci, cell_id, c_rnti)
    return expected == received_short_mac_i


def encode_rrc_reestablishment(
    ncc: int = 0,
    rrc_trans_id: int = 0,
) -> bytes:
    """Encode RRCReestablishment into DL-DCCH-Message UPER bytes (TS 38.331 §6.2.2).
    
    Args:
        ncc: Next hop chaining count (0..7).
        rrc_trans_id: RRC transaction identifier (0..3).
        
    Returns:
        UPER-encoded DL-DCCH-Message bytes.
    """
    if not (0 <= ncc <= 7):
        raise ValueError(f"ncc must be in range 0..7, got {ncc}")
    if not (0 <= rrc_trans_id <= 3):
        raise ValueError(f"rrc_trans_id must be in range 0..3, got {rrc_trans_id}")

    msg_dict = {
        "message": (
            "c1",
            (
                "rrcReestablishment",
                {
                    "rrc-TransactionIdentifier": rrc_trans_id,
                    "criticalExtensions": (
                        "rrcReestablishment",
                        {
                            "nextHopChainingCount": ncc,
                        },
                    ),
                },
            ),
        )
    }
    with _ASN1_LOCK:
        NR.DL_DCCH_Message.set_val(msg_dict)
        return NR.DL_DCCH_Message.to_uper()


def decode_rrc_reestablishment(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode DL-DCCH-Message UPER bytes containing RRCReestablishment.
    
    Returns parsed dictionary with:
    - message_type: 'rrcReestablishment'
    - tx_id: integer transaction ID
    - next_hop_chaining_count: integer NCC
    """
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")

    with _ASN1_LOCK:
        NR.DL_DCCH_Message.from_uper(raw_bytes)
        val = NR.DL_DCCH_Message.get_val()

    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "c1":
        raise ValueError(f"DL-DCCH-Message not c1 choice: {msg_choice}")

    c1_choice = msg_choice[1]
    if c1_choice[0] != "rrcReestablishment":
        raise ValueError(f"Expected rrcReestablishment, got {c1_choice[0]}")

    body = c1_choice[1]
    tx_id = body.get("rrc-TransactionIdentifier", 0)
    crit = body.get("criticalExtensions", ())
    crit_body = crit[1] if (crit and len(crit) > 1 and isinstance(crit[1], dict)) else {}
    ncc = crit_body.get("nextHopChainingCount", 0)

    return {
        "message_type": "rrcReestablishment",
        "tx_id": tx_id,
        "next_hop_chaining_count": ncc,
    }


def encode_rrc_reestablishment_complete(
    rrc_trans_id: int = 0,
) -> bytes:
    """Encode RRCReestablishmentComplete into UL-DCCH-Message UPER bytes (TS 38.331 §6.2.2).
    
    Args:
        rrc_trans_id: RRC transaction identifier (0..3).
        
    Returns:
        UPER-encoded UL-DCCH-Message bytes.
    """
    if not (0 <= rrc_trans_id <= 3):
        raise ValueError(f"rrc_trans_id must be in range 0..3, got {rrc_trans_id}")

    msg_dict = {
        "message": (
            "c1",
            (
                "rrcReestablishmentComplete",
                {
                    "rrc-TransactionIdentifier": rrc_trans_id,
                    "criticalExtensions": (
                        "rrcReestablishmentComplete",
                        {},
                    ),
                },
            ),
        )
    }
    with _ASN1_LOCK:
        NR.UL_DCCH_Message.set_val(msg_dict)
        return NR.UL_DCCH_Message.to_uper()


def decode_rrc_reestablishment_complete(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode UL-DCCH-Message UPER bytes containing RRCReestablishmentComplete.
    
    Returns parsed dictionary with:
    - message_type: 'rrcReestablishmentComplete'
    - tx_id: integer transaction ID
    """
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")

    with _ASN1_LOCK:
        NR.UL_DCCH_Message.from_uper(raw_bytes)
        val = NR.UL_DCCH_Message.get_val()

    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "c1":
        raise ValueError(f"UL-DCCH-Message not c1 choice: {msg_choice}")

    c1_choice = msg_choice[1]
    if c1_choice[0] != "rrcReestablishmentComplete":
        raise ValueError(f"Expected rrcReestablishmentComplete, got {c1_choice[0]}")

    body = c1_choice[1]
    tx_id = body.get("rrc-TransactionIdentifier", 0)

    return {
        "message_type": "rrcReestablishmentComplete",
        "tx_id": tx_id,
    }


def encode_logged_measurement_configuration(
    logging_interval: str = "ms1280",
    logging_duration: str = "min10",
    plmn: Tuple[str, str] = ("001", "01"),
    trace_id: bytes = b"\x00\x00\x01",
    trace_session_ref: bytes = b"\x00\x01",
    tce_id: bytes = b"\x01",
    absolute_time: int = 0x0123456789AB,
) -> bytes:
    """Encode LoggedMeasurementConfiguration-r16 into DL-DCCH-Message UPER bytes (TS 38.331 §6.2.2)."""
    mcc = [int(c) for c in plmn[0]]
    mnc = [int(c) for c in plmn[1]]
    val = {
        "message": (
            "c1",
            (
                "loggedMeasurementConfiguration-r16",
                {
                    "criticalExtensions": (
                        "loggedMeasurementConfiguration-r16",
                        {
                            "traceReference-r16": {
                                "plmn-Identity-r16": {
                                    "mcc": mcc,
                                    "mnc": mnc,
                                },
                                "traceId-r16": trace_id,
                            },
                            "traceRecordingSessionRef-r16": trace_session_ref,
                            "tce-Id-r16": tce_id,
                            "absoluteTimeInfo-r16": (absolute_time, 48),
                            "loggingDuration-r16": logging_duration,
                            "reportType": (
                                "periodical",
                                {
                                    "loggingInterval-r16": logging_interval,
                                },
                            ),
                        },
                    )
                },
            ),
        )
    }
    with _ASN1_LOCK:
        NR.DL_DCCH_Message.set_val(val)
        return NR.DL_DCCH_Message.to_uper()


def decode_logged_measurement_configuration(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode DL-DCCH-Message UPER bytes containing LoggedMeasurementConfiguration-r16."""
    with _ASN1_LOCK:
        NR.DL_DCCH_Message.from_uper(raw_bytes)
        val = NR.DL_DCCH_Message.get_val()
    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "c1":
        raise ValueError(f"DL-DCCH-Message not c1 choice: {msg_choice}")
    c1_choice = msg_choice[1]
    if c1_choice[0] != "loggedMeasurementConfiguration-r16":
        raise ValueError(f"Expected loggedMeasurementConfiguration-r16, got {c1_choice[0]}")
    crit = c1_choice[1].get("criticalExtensions", ())
    if not crit or crit[0] != "loggedMeasurementConfiguration-r16":
        raise ValueError(f"Unexpected criticalExtensions: {crit}")
    ies = crit[1]
    rep_type = ies.get("reportType", ())
    intv = "ms1280"
    if rep_type and rep_type[0] == "periodical":
        intv = rep_type[1].get("loggingInterval-r16", "ms1280")
    dur = ies.get("loggingDuration-r16", "min10")
    return {
        "message_type": "loggedMeasurementConfiguration",
        "logging_interval": intv,
        "logging_duration": dur,
        "ies": ies,
    }


def encode_ue_information_request(
    tx_id: int = 1,
    log_meas_report_req: bool = True,
) -> bytes:
    """Encode UEInformationRequest-r16 into DL-DCCH-Message UPER bytes (TS 38.331 §6.2.2)."""
    crit_ies: Dict[str, Any] = {}
    if log_meas_report_req:
        crit_ies["logMeasReportReq-r16"] = "true"
    val = {
        "message": (
            "c1",
            (
                "ueInformationRequest-r16",
                {
                    "rrc-TransactionIdentifier": tx_id,
                    "criticalExtensions": (
                        "ueInformationRequest-r16",
                        crit_ies,
                    ),
                },
            ),
        )
    }
    with _ASN1_LOCK:
        NR.DL_DCCH_Message.set_val(val)
        return NR.DL_DCCH_Message.to_uper()


def decode_ue_information_request(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode DL-DCCH-Message UPER bytes containing UEInformationRequest-r16."""
    with _ASN1_LOCK:
        NR.DL_DCCH_Message.from_uper(raw_bytes)
        val = NR.DL_DCCH_Message.get_val()
    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "c1":
        raise ValueError(f"DL-DCCH-Message not c1 choice: {msg_choice}")
    c1_choice = msg_choice[1]
    if c1_choice[0] != "ueInformationRequest-r16":
        raise ValueError(f"Expected ueInformationRequest-r16, got {c1_choice[0]}")
    body = c1_choice[1]
    tx_id = body.get("rrc-TransactionIdentifier", 1)
    crit = body.get("criticalExtensions", ())
    if not crit or crit[0] != "ueInformationRequest-r16":
        raise ValueError(f"Unexpected criticalExtensions: {crit}")
    ies = crit[1]
    return {
        "message_type": "ueInformationRequest",
        "tx_id": tx_id,
        "log_meas_report_req": bool(ies.get("logMeasReportReq-r16") is not None),
        "ies": ies,
    }


def encode_ue_information_response(
    tx_id: int = 1,
    log_meas_list: Optional[List[Dict[str, Any]]] = None,
    plmn: Tuple[str, str] = ("001", "01"),
    trace_id: bytes = b"\x00\x00\x01",
    trace_session_ref: bytes = b"\x00\x01",
    tce_id: bytes = b"\x01",
    absolute_time: int = 0x0123456789AB,
) -> bytes:
    """Encode UEInformationResponse-r16 into UL-DCCH-Message UPER bytes (TS 38.331 §6.2.2)."""
    def _rsrp_range(v: float) -> int:
        return max(0, min(127, int(round(v + 156))))

    def _rsrq_range(v: float) -> int:
        return max(0, min(127, int(round((v + 43) * 2))))

    mcc = [int(c) for c in plmn[0]]
    mnc = [int(c) for c in plmn[1]]

    info_items = []
    if log_meas_list:
        for entry in log_meas_list:
            rel_ts = int(entry.get("relative_timestamp_ms", 1000))
            x = float(entry.get("x", 0.0))
            y = float(entry.get("y", 0.0))
            rsrp = float(entry.get("rsrp_dbm", -85.0))
            rsrq = float(entry.get("rsrq_db", -10.0))
            coord_b = coords_to_ellipsoid_point(x, y)
            item: Dict[str, Any] = {
                "relativeTimeStamp-r16": rel_ts,
                "locationInfo-r16": {
                    "commonLocationInfo-r16": {
                        "locationCoordinate-r16": coord_b,
                    }
                },
                "measResultServingCell-r16": {
                    "resultsSSB-Cell": {
                        "rsrp": _rsrp_range(rsrp),
                        "rsrq": _rsrq_range(rsrq),
                    }
                },
                "measResultNeighCells-r16": {},
            }
            info_items.append(item)

    val = {
        "message": (
            "messageClassExtension",
            (
                "c2",
                (
                    "ueInformationResponse-r16",
                    {
                        "rrc-TransactionIdentifier": tx_id,
                        "criticalExtensions": (
                            "ueInformationResponse-r16",
                            {
                                "logMeasReport-r16": {
                                    "absoluteTimeStamp-r16": (absolute_time, 48),
                                    "traceReference-r16": {
                                        "plmn-Identity-r16": {
                                            "mcc": mcc,
                                            "mnc": mnc,
                                        },
                                        "traceId-r16": trace_id,
                                    },
                                    "traceRecordingSessionRef-r16": trace_session_ref,
                                    "tce-Id-r16": tce_id,
                                    "logMeasInfoList-r16": info_items,
                                }
                            },
                        ),
                    },
                ),
            ),
        )
    }
    with _ASN1_LOCK:
        NR.UL_DCCH_Message.set_val(val)
        return NR.UL_DCCH_Message.to_uper()


def decode_ue_information_response(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode UL-DCCH-Message UPER bytes containing UEInformationResponse-r16."""
    with _ASN1_LOCK:
        NR.UL_DCCH_Message.from_uper(raw_bytes)
        val = NR.UL_DCCH_Message.get_val()
    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "messageClassExtension":
        raise ValueError(f"UL-DCCH-Message not messageClassExtension: {msg_choice}")
    ext_choice = msg_choice[1]
    if ext_choice[0] != "c2":
        raise ValueError(f"Expected c2, got {ext_choice[0]}")
    c2_choice = ext_choice[1]
    if c2_choice[0] != "ueInformationResponse-r16":
        raise ValueError(f"Expected ueInformationResponse-r16, got {c2_choice[0]}")
    body = c2_choice[1]
    tx_id = body.get("rrc-TransactionIdentifier", 1)
    crit = body.get("criticalExtensions", ())
    if not crit or crit[0] != "ueInformationResponse-r16":
        raise ValueError(f"Unexpected criticalExtensions: {crit}")
    ies = crit[1]
    report = ies.get("logMeasReport-r16", {})
    raw_info_list = report.get("logMeasInfoList-r16", [])
    parsed_items = []
    for item in raw_info_list:
        rel_ts = item.get("relativeTimeStamp-r16", 0)
        loc = item.get("locationInfo-r16", {}).get("commonLocationInfo-r16", {})
        coord_bytes = loc.get("locationCoordinate-r16")
        coords = ellipsoid_point_to_coords(coord_bytes) if coord_bytes else (0.0, 0.0)
        ssb = item.get("measResultServingCell-r16", {}).get("resultsSSB-Cell", {})
        rsrp_val = ssb.get("rsrp", 60) - 156
        rsrq_val = ssb.get("rsrq", 50) / 2.0 - 43
        parsed_items.append({
            "relative_timestamp_ms": rel_ts,
            "x": coords[0],
            "y": coords[1],
            "rsrp_dbm": rsrp_val,
            "rsrq_db": rsrq_val,
        })
    return {
        "message_type": "ueInformationResponse",
        "tx_id": tx_id,
        "log_meas_report": {
            "log_meas_info_list": parsed_items,
        },
        "ies": ies,
    }

def encode_mobility_from_nr_command(
    tx_id: int = 1,
    target_rat: str = "eutra",
    target_container: bytes = b"",
    nas_security_param: Optional[bytes] = None,
) -> bytes:
    """Encode NR DL-DCCH MobilityFromNRCommand (TS 38.331 §6.2.2)."""
    ies: Dict[str, Any] = {
        "targetRAT-Type": target_rat,
        "targetRAT-MessageContainer": bytes(target_container),
    }
    if nas_security_param is not None:
        ies["nas-SecurityParamFromNR"] = bytes(nas_security_param)
    val = {
        "message": (
            "c1",
            (
                "mobilityFromNRCommand",
                {
                    "rrc-TransactionIdentifier": tx_id & 0x03,
                    "criticalExtensions": ("mobilityFromNRCommand", ies),
                },
            ),
        )
    }
    with _ASN1_LOCK:
        NR.DL_DCCH_Message.set_val(val)
        return NR.DL_DCCH_Message.to_uper()


def decode_mobility_from_nr_command(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode NR DL-DCCH MobilityFromNRCommand UPER bytes."""
    with _ASN1_LOCK:
        NR.DL_DCCH_Message.from_uper(raw_bytes)
        val = NR.DL_DCCH_Message.get_val()
    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "c1":
        raise ValueError(f"Expected c1 in DL-DCCH-Message, got {msg_choice}")
    c1 = msg_choice[1]
    if c1[0] != "mobilityFromNRCommand":
        raise ValueError(f"Expected mobilityFromNRCommand, got {c1[0]}")
    body = c1[1]
    crit = body.get("criticalExtensions", ())
    ies = crit[1] if crit and crit[0] == "mobilityFromNRCommand" else {}
    return {
        "message_type": "mobilityFromNRCommand",
        "tx_id": body.get("rrc-TransactionIdentifier", 0),
        "target_rat": ies.get("targetRAT-Type", "eutra"),
        "target_container": bytes(ies.get("targetRAT-MessageContainer", b"")),
        "nas_security_param": bytes(ies["nas-SecurityParamFromNR"]) if "nas-SecurityParamFromNR" in ies else None,
    }

def _build_nr_split_rb_config(drb_id: int = 2, eps_bearer_id: int = 5) -> bytes:
    IN_RB = NR.RadioBearerConfig
    IN_RB.set_val({
        "drb-ToAddModList": [{
            "cnAssociation": ("eps-BearerIdentity", eps_bearer_id),
            "drb-Identity": drb_id,
            "pdcp-Config": {"drb": {"pdcp-SN-SizeUL": "len18bits", "pdcp-SN-SizeDL": "len18bits", "headerCompression": ("notUsed", 0)}},
        }]
    })
    return IN_RB.to_uper()


def build_cg_config_info(drb_id: int = 2, eps_bearer_id: int = 5) -> bytes:
    """Encode NR InterNode CG-ConfigInfo for X2AP MeNBtoSgNBContainer (TS 38.331 §11.2.2)."""
    IN = RRCNR.NR_InterNodeDefinitions
    with _ASN1_LOCK:
        rb_bytes = _build_nr_split_rb_config(drb_id=drb_id, eps_bearer_id=eps_bearer_id)
        IN.CG_ConfigInfo.set_val({"criticalExtensions": ("c1", ("cg-ConfigInfo", {"mcg-RB-Config": rb_bytes}))})
        return IN.CG_ConfigInfo.to_uper()


def build_cg_config(
    scg_pci: int = 10,
    drb_id: int = 2,
    eps_bearer_id: int = 5,
    new_c_rnti: int = 0x4501,
) -> bytes:
    """Encode NR InterNode CG-Config carrying NR RRCReconfiguration + RadioBearerConfig (TS 38.331 §11.2.2)."""
    IN = RRCNR.NR_InterNodeDefinitions
    with _ASN1_LOCK:
        NR.CellGroupConfig.set_val({
            "cellGroupId": 1,
            "spCellConfig": {
                "servCellIndex": 1,
                "reconfigurationWithSync": {
                    "spCellConfigCommon": {"physCellId": scg_pci, "dmrs-TypeA-Position": "pos2", "ss-PBCH-BlockPower": 0},
                    "newUE-Identity": new_c_rnti,
                    "t304": "ms1000",
                },
            },
        })
        scg_cell_bytes = NR.CellGroupConfig.to_uper()
        NR.RRCReconfiguration.set_val({
            "rrc-TransactionIdentifier": 0,
            "criticalExtensions": ("rrcReconfiguration", {"secondaryCellGroup": scg_cell_bytes}),
        })
        nr_recfg_bytes = NR.RRCReconfiguration.to_uper()
        rb_bytes = _build_nr_split_rb_config(drb_id=drb_id, eps_bearer_id=eps_bearer_id)
        IN.CG_Config.set_val({
            "criticalExtensions": ("c1", ("cg-Config", {
                "scg-CellGroupConfig": nr_recfg_bytes,
                "scg-RB-Config": rb_bytes,
            }))
        })
        return IN.CG_Config.to_uper()


def _extract_scg_pci(scg_recfg_bytes: bytes) -> Optional[int]:
    if not scg_recfg_bytes:
        return None
    NR.RRCReconfiguration.from_uper(scg_recfg_bytes)
    rc = NR.RRCReconfiguration.get_val().get("criticalExtensions", ())
    rc_ies = rc[1] if rc and rc[0] == "rrcReconfiguration" else {}
    cell_grp_raw = rc_ies.get("secondaryCellGroup")
    if not cell_grp_raw:
        return None
    if isinstance(cell_grp_raw, tuple) and len(cell_grp_raw) == 2 and isinstance(cell_grp_raw[1], dict):
        cg_val = cell_grp_raw[1]
    else:
        NR.CellGroupConfig.from_uper(bytes(cell_grp_raw))
        cg_val = NR.CellGroupConfig.get_val()
    return cg_val.get("spCellConfig", {}).get("reconfigurationWithSync", {}).get("spCellConfigCommon", {}).get("physCellId")


def decode_nr_scg_config_pci(scg_recfg_bytes: bytes) -> Optional[int]:
    """Decode physCellId from NR RRCReconfiguration UPER bytes (nr-SecondaryCellGroupConfig-r15)."""
    with _ASN1_LOCK:
        try:
            return _extract_scg_pci(scg_recfg_bytes)
        except Exception:
            return None


def decode_cg_config(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode NR InterNode CG-Config UPER bytes into scg-CellGroupConfig & scg-RB-Config."""
    IN = RRCNR.NR_InterNodeDefinitions
    with _ASN1_LOCK:
        IN.CG_Config.from_uper(raw_bytes)
        val = IN.CG_Config.get_val()
        crit = val.get("criticalExtensions", ())
        ies = crit[1][1] if (crit and crit[0] == "c1" and isinstance(crit[1], tuple)) else {}
        scg_raw_or_tuple = ies.get("scg-CellGroupConfig", b"")
        if isinstance(scg_raw_or_tuple, tuple) and len(scg_raw_or_tuple) == 2 and isinstance(scg_raw_or_tuple[1], dict):
            NR.RRCReconfiguration.set_val(scg_raw_or_tuple[1])
            scg_recfg_bytes = NR.RRCReconfiguration.to_uper()
        else:
            scg_recfg_bytes = bytes(scg_raw_or_tuple)
        rb_raw_or_tuple = ies.get("scg-RB-Config", b"")
        if isinstance(rb_raw_or_tuple, tuple) and len(rb_raw_or_tuple) == 2 and isinstance(rb_raw_or_tuple[1], dict):
            NR.RadioBearerConfig.set_val(rb_raw_or_tuple[1])
            rb_bytes = NR.RadioBearerConfig.to_uper()
        else:
            rb_bytes = bytes(rb_raw_or_tuple)
        scg_pci = None
        if scg_recfg_bytes:
            try:
                scg_pci = _extract_scg_pci(scg_recfg_bytes)
            except Exception:
                pass
        return {
            "scg_cell_group_config": scg_recfg_bytes,
            "scg_rb_config": rb_bytes,
            "scg_pci": scg_pci,
        }
