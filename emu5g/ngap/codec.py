"""NGAP (N2 Application Protocol) APER codec using pycrate_asn1dir.NGAP (Task T2.1 per TS 38.413).

Provides thread-safe encoding and decoding for:
- NGSetupRequest (InitiatingMessage, procedureCode 21)
- NGSetupResponse (SuccessfulOutcome, procedureCode 21)
- NGSetupFailure (UnsuccessfulOutcome, procedureCode 21)
- InitialUEMessage (InitiatingMessage, procedureCode 15)
- DownlinkNASTransport (InitiatingMessage, procedureCode 4)
- UplinkNASTransport (InitiatingMessage, procedureCode 46)
- ErrorIndication (InitiatingMessage, procedureCode 9)
"""

import logging
import socket
import struct
import threading
from typing import Any, Dict, List, Optional, Tuple

from pycrate_asn1dir import NGAP, RRCNR

logger = logging.getLogger(__name__)

from emu5g.common.asn1_lock import GLOBAL_ASN1_LOCK as _ASN1_LOCK

C = NGAP.NGAP_Constants
PDU_DESC = NGAP.NGAP_PDU_Descriptions.NGAP_PDU


def plmn_to_bytes(mcc: str, mnc: str) -> bytes:
    """Encode MCC and MNC to 3-byte 3GPP BCD format (TS 38.413 §9.3.3.5 / TS 24.501).
    
    Octet 1: MCC digit 2 | MCC digit 1
    Octet 2: MNC digit 3 (or 0xF) | MCC digit 3
    Octet 3: MNC digit 2 | MNC digit 1
    """
    mcc_digits = [int(d) for d in str(mcc)]
    mnc_digits = [int(d) for d in str(mnc)]
    if len(mcc_digits) != 3:
        raise ValueError(f"MCC must have exactly 3 digits, got {mcc}")
    if len(mnc_digits) not in (2, 3):
        raise ValueError(f"MNC must have 2 or 3 digits, got {mnc}")

    d1, d2, d3 = mcc_digits[0], mcc_digits[1], mcc_digits[2]
    if len(mnc_digits) == 2:
        m1, m2 = mnc_digits[0], mnc_digits[1]
        m3 = 0x0F
    else:
        m1, m2, m3 = mnc_digits[0], mnc_digits[1], mnc_digits[2]

    b1 = (d2 << 4) | d1
    b2 = (m3 << 4) | d3
    b3 = (m2 << 4) | m1
    return bytes([b1, b2, b3])


def bytes_to_plmn(b: bytes) -> Tuple[str, str]:
    """Decode 3-byte 3GPP BCD format into MCC and MNC strings."""
    if len(b) != 3:
        raise ValueError(f"PLMN identity must be 3 bytes, got {len(b)}")
    b1, b2, b3 = b[0], b[1], b[2]
    d1 = b1 & 0x0F
    d2 = (b1 >> 4) & 0x0F
    d3 = b2 & 0x0F
    mcc = f"{d1}{d2}{d3}"

    m3 = (b2 >> 4) & 0x0F
    m1 = b3 & 0x0F
    m2 = (b3 >> 4) & 0x0F
    if m3 == 0x0F:
        mnc = f"{m1}{m2}"
    else:
        mnc = f"{m1}{m2}{m3}"
    return mcc, mnc


def encode_ng_setup_request(
    gnb_id: int,
    gnb_id_bits: int = 28,
    mcc: str = "001",
    mnc: str = "01",
    tac: bytes = b"\x00\x00\x01",
    sst: int = 1,
    default_paging_drx: str = "v128",
    ran_node_name: Optional[str] = None,
) -> bytes:
    """Encode NGSetupRequest (TS 38.413 §9.2.6.1) to APER bytes.
    
    Mandatory IEs:
    - GlobalRANNodeID (globalGNB-ID with gNB-ID)
    - SupportedTAList (TAC + broadcastPLMNList with S-NSSAI)
    - DefaultPagingDRX
    Optional IE:
    - RANNodeName
    """
    plmn_b = plmn_to_bytes(mcc, mnc)
    ies = [
        {
            "id": C.id_GlobalRANNodeID.get_val(),
            "criticality": "reject",
            "value": (
                "GlobalRANNodeID",
                (
                    "globalGNB-ID",
                    {
                        "pLMNIdentity": plmn_b,
                        "gNB-ID": ("gNB-ID", (gnb_id, gnb_id_bits)),
                    },
                ),
            ),
        },
        {
            "id": C.id_SupportedTAList.get_val(),
            "criticality": "reject",
            "value": (
                "SupportedTAList",
                [
                    {
                        "tAC": tac,
                        "broadcastPLMNList": [
                            {
                                "pLMNIdentity": plmn_b,
                                "tAISliceSupportList": [
                                    {"s-NSSAI": {"sST": bytes([sst & 0xFF])}}
                                ],
                            }
                        ],
                    }
                ],
            ),
        },
        {
            "id": C.id_DefaultPagingDRX.get_val(),
            "criticality": "ignore",
            "value": ("PagingDRX", default_paging_drx),
        },
    ]

    if ran_node_name:
        ies.append({
            "id": C.id_RANNodeName.get_val(),
            "criticality": "ignore",
            "value": ("RANNodeName", ran_node_name),
        })

    val = (
        "initiatingMessage",
        {
            "procedureCode": C.id_NGSetup.get_val(),
            "criticality": "reject",
            "value": ("NGSetupRequest", {"protocolIEs": ies}),
        },
    )

    with _ASN1_LOCK:
        PDU_DESC.set_val(val)
        return PDU_DESC.to_aper()


def encode_ng_setup_response(
    amf_name: str = "amf1",
    mcc: str = "001",
    mnc: str = "01",
    region_id: int = 1,
    set_id: int = 1,
    pointer: int = 0,
    relative_amf_capacity: int = 255,
    sst: int = 1,
) -> bytes:
    """Encode NGSetupResponse (TS 38.413 §9.2.6.2) to APER bytes.
    
    Mandatory IEs:
    - AMFName
    - ServedGUAMIList (GUAMI: PLMN + AMF Region 8 bits, Set 10 bits, Pointer 6 bits)
    - RelativeAMFCapacity (0..255)
    - PLMNSupportList (PLMN + sliceSupportList)
    """
    plmn_b = plmn_to_bytes(mcc, mnc)
    ies = [
        {
            "id": C.id_AMFName.get_val(),
            "criticality": "reject",
            "value": ("AMFName", amf_name),
        },
        {
            "id": C.id_ServedGUAMIList.get_val(),
            "criticality": "reject",
            "value": (
                "ServedGUAMIList",
                [
                    {
                        "gUAMI": {
                            "pLMNIdentity": plmn_b,
                            "aMFRegionID": (region_id, 8),
                            "aMFSetID": (set_id, 10),
                            "aMFPointer": (pointer, 6),
                        }
                    }
                ],
            ),
        },
        {
            "id": C.id_RelativeAMFCapacity.get_val(),
            "criticality": "ignore",
            "value": ("RelativeAMFCapacity", relative_amf_capacity),
        },
        {
            "id": C.id_PLMNSupportList.get_val(),
            "criticality": "reject",
            "value": (
                "PLMNSupportList",
                [
                    {
                        "pLMNIdentity": plmn_b,
                        "sliceSupportList": [
                            {"s-NSSAI": {"sST": bytes([sst & 0xFF])}}
                        ],
                    }
                ],
            ),
        },
    ]

    val = (
        "successfulOutcome",
        {
            "procedureCode": C.id_NGSetup.get_val(),
            "criticality": "reject",
            "value": ("NGSetupResponse", {"protocolIEs": ies}),
        },
    )

    with _ASN1_LOCK:
        PDU_DESC.set_val(val)
        return PDU_DESC.to_aper()


def encode_ng_setup_failure(
    cause: Tuple[str, str] = ("misc", "unknown-PLMN-or-SNPN"),
    time_to_wait: Optional[str] = None,
) -> bytes:
    """Encode NGSetupFailure (TS 38.413 §9.2.6.3) to APER bytes."""
    ies = [
        {
            "id": C.id_Cause.get_val(),
            "criticality": "ignore",
            "value": ("Cause", cause),
        }
    ]
    if time_to_wait:
        ies.append({
            "id": C.id_TimeToWait.get_val(),
            "criticality": "ignore",
            "value": ("TimeToWait", time_to_wait),
        })

    val = (
        "unsuccessfulOutcome",
        {
            "procedureCode": C.id_NGSetup.get_val(),
            "criticality": "reject",
            "value": ("NGSetupFailure", {"protocolIEs": ies}),
        },
    )

    with _ASN1_LOCK:
        PDU_DESC.set_val(val)
        return PDU_DESC.to_aper()


def encode_initial_ue_message(
    ran_ue_ngap_id: int,
    nas_pdu: bytes,
    cell_identity: int,
    tac: bytes = b"\x00\x00\x01",
    mcc: str = "001",
    mnc: str = "01",
    establishment_cause: str = "mo-Signalling",
    fiveg_s_tmsi: Optional[Dict[str, Any]] = None,
) -> bytes:
    """Encode InitialUEMessage (TS 38.413 §9.2.5.1) to APER bytes.
    
    Mandatory IEs:
    - RAN-UE-NGAP-ID (0..2^32-1)
    - NAS-PDU (OCTET STRING)
    - UserLocationInformation (nR-CGI 36-bit + TAI)
    - RRCEstablishmentCause
    Optional IE:
    - FiveG-S-TMSI (if UE provided ng-5G-S-TMSI in RRCSetupComplete)
    """
    if not (0 <= ran_ue_ngap_id < (1 << 32)):
        raise ValueError(f"RAN-UE-NGAP-ID out of range: {ran_ue_ngap_id}")
    if not (0 <= cell_identity < (1 << 36)):
        raise ValueError(f"CellIdentity out of range: {cell_identity}")
    if len(tac) != 3:
        raise ValueError(f"TAC must be 3 bytes, got {len(tac)}")

    plmn_b = plmn_to_bytes(mcc, mnc)
    uli = (
        "userLocationInformationNR",
        {
            "nR-CGI": {
                "pLMNIdentity": plmn_b,
                "nRCellIdentity": (cell_identity, 36),
            },
            "tAI": {
                "pLMNIdentity": plmn_b,
                "tAC": tac,
            },
        },
    )

    ies = [
        {
            "id": C.id_RAN_UE_NGAP_ID.get_val(),
            "criticality": "reject",
            "value": ("RAN-UE-NGAP-ID", ran_ue_ngap_id),
        },
        {
            "id": C.id_NAS_PDU.get_val(),
            "criticality": "reject",
            "value": ("NAS-PDU", nas_pdu),
        },
        {
            "id": C.id_UserLocationInformation.get_val(),
            "criticality": "reject",
            "value": ("UserLocationInformation", uli),
        },
        {
            "id": C.id_RRCEstablishmentCause.get_val(),
            "criticality": "ignore",
            "value": ("RRCEstablishmentCause", establishment_cause),
        },
    ]

    if fiveg_s_tmsi is not None:
        if isinstance(fiveg_s_tmsi, tuple) and len(fiveg_s_tmsi) == 2 and isinstance(fiveg_s_tmsi[1], tuple):
            val, _ = fiveg_s_tmsi[1]
            fiveg_s_tmsi = val
        if isinstance(fiveg_s_tmsi, int):
            tmsi_val = fiveg_s_tmsi & 0xFFFFFFFF
            tmsi_b = tmsi_val.to_bytes(4, "big")
            ptr = (fiveg_s_tmsi >> 32) & 0x3F
            set_id = (fiveg_s_tmsi >> 38) & 0x3FF
        elif isinstance(fiveg_s_tmsi, (bytes, bytearray)):
            if len(fiveg_s_tmsi) >= 6:
                set_id = (fiveg_s_tmsi[0] << 2) | ((fiveg_s_tmsi[1] >> 6) & 0x03)
                ptr = fiveg_s_tmsi[1] & 0x3F
                tmsi_b = bytes(fiveg_s_tmsi[2:6])
            else:
                set_id = 1
                ptr = 0
                tmsi_b = bytes(fiveg_s_tmsi).rjust(4, b"\x00")
        elif isinstance(fiveg_s_tmsi, dict):
            set_id = fiveg_s_tmsi.get("set_id", 1)
            ptr = fiveg_s_tmsi.get("pointer", 0)
            tmsi_b = fiveg_s_tmsi.get("tmsi_bytes", b"\x00\x00\x00\x01")
            if isinstance(tmsi_b, int):
                tmsi_b = tmsi_b.to_bytes(4, "big")
        else:
            set_id = 1
            ptr = 0
            tmsi_b = b"\x00\x00\x00\x01"

        ies.append({
            "id": C.id_FiveG_S_TMSI.get_val(),
            "criticality": "reject",
            "value": (
                "FiveG-S-TMSI",
                {
                    "aMFSetID": (set_id, 10),
                    "aMFPointer": (ptr, 6),
                    "fiveG-TMSI": tmsi_b,
                },
            ),
        })

    val = (
        "initiatingMessage",
        {
            "procedureCode": C.id_InitialUEMessage.get_val(),
            "criticality": "ignore",
            "value": ("InitialUEMessage", {"protocolIEs": ies}),
        },
    )

    with _ASN1_LOCK:
        PDU_DESC.set_val(val)
        return PDU_DESC.to_aper()


def encode_downlink_nas_transport(
    amf_ue_ngap_id: int,
    ran_ue_ngap_id: int,
    nas_pdu: bytes,
) -> bytes:
    """Encode DownlinkNASTransport (TS 38.413 §9.2.5.3) to APER bytes.
    
    Mandatory IEs:
    - AMF-UE-NGAP-ID (0..2^40-1)
    - RAN-UE-NGAP-ID (0..2^32-1)
    - NAS-PDU
    """
    if not (0 <= amf_ue_ngap_id < (1 << 40)):
        raise ValueError(f"AMF-UE-NGAP-ID out of range: {amf_ue_ngap_id}")
    if not (0 <= ran_ue_ngap_id < (1 << 32)):
        raise ValueError(f"RAN-UE-NGAP-ID out of range: {ran_ue_ngap_id}")

    ies = [
        {
            "id": C.id_AMF_UE_NGAP_ID.get_val(),
            "criticality": "reject",
            "value": ("AMF-UE-NGAP-ID", amf_ue_ngap_id),
        },
        {
            "id": C.id_RAN_UE_NGAP_ID.get_val(),
            "criticality": "reject",
            "value": ("RAN-UE-NGAP-ID", ran_ue_ngap_id),
        },
        {
            "id": C.id_NAS_PDU.get_val(),
            "criticality": "reject",
            "value": ("NAS-PDU", nas_pdu),
        },
    ]

    val = (
        "initiatingMessage",
        {
            "procedureCode": C.id_DownlinkNASTransport.get_val(),
            "criticality": "ignore",
            "value": ("DownlinkNASTransport", {"protocolIEs": ies}),
        },
    )

    with _ASN1_LOCK:
        PDU_DESC.set_val(val)
        return PDU_DESC.to_aper()


def encode_uplink_nas_transport(
    amf_ue_ngap_id: int,
    ran_ue_ngap_id: int,
    nas_pdu: bytes,
    cell_identity: int,
    tac: bytes = b"\x00\x00\x01",
    mcc: str = "001",
    mnc: str = "01",
) -> bytes:
    """Encode UplinkNASTransport (TS 38.413 §9.2.5.4) to APER bytes.
    
    Mandatory IEs:
    - AMF-UE-NGAP-ID
    - RAN-UE-NGAP-ID
    - NAS-PDU
    - UserLocationInformation
    """
    if not (0 <= amf_ue_ngap_id < (1 << 40)):
        raise ValueError(f"AMF-UE-NGAP-ID out of range: {amf_ue_ngap_id}")
    if not (0 <= ran_ue_ngap_id < (1 << 32)):
        raise ValueError(f"RAN-UE-NGAP-ID out of range: {ran_ue_ngap_id}")
    if not (0 <= cell_identity < (1 << 36)):
        raise ValueError(f"CellIdentity out of range: {cell_identity}")

    plmn_b = plmn_to_bytes(mcc, mnc)
    uli = (
        "userLocationInformationNR",
        {
            "nR-CGI": {
                "pLMNIdentity": plmn_b,
                "nRCellIdentity": (cell_identity, 36),
            },
            "tAI": {
                "pLMNIdentity": plmn_b,
                "tAC": tac,
            },
        },
    )

    ies = [
        {
            "id": C.id_AMF_UE_NGAP_ID.get_val(),
            "criticality": "reject",
            "value": ("AMF-UE-NGAP-ID", amf_ue_ngap_id),
        },
        {
            "id": C.id_RAN_UE_NGAP_ID.get_val(),
            "criticality": "reject",
            "value": ("RAN-UE-NGAP-ID", ran_ue_ngap_id),
        },
        {
            "id": C.id_NAS_PDU.get_val(),
            "criticality": "reject",
            "value": ("NAS-PDU", nas_pdu),
        },
        {
            "id": C.id_UserLocationInformation.get_val(),
            "criticality": "ignore",
            "value": ("UserLocationInformation", uli),
        },
    ]

    val = (
        "initiatingMessage",
        {
            "procedureCode": C.id_UplinkNASTransport.get_val(),
            "criticality": "ignore",
            "value": ("UplinkNASTransport", {"protocolIEs": ies}),
        },
    )

    with _ASN1_LOCK:
        PDU_DESC.set_val(val)
        return PDU_DESC.to_aper()


def nas_security_capabilities_to_ngap(sec_cap: Optional[Dict[str, Any]]) -> Optional[Tuple[int, int]]:
    """Map NAS UESecurityCapabilities dict to NGAP nRencryption/integrityAlgorithms bitmaps (TS 38.413 §9.3.1.86).

    Bitmap 16 bits (MSB-first):
        bit 1 (0x8000): 128-NEA1 / 128-NIA1
        bit 2 (0x4000): 128-NEA2 / 128-NIA2
        bit 3 (0x2000): 128-NEA3 / 128-NIA3
        NEA0 / NIA0 have no bit allocated (all bits equal to 0 indicates only NEA0).
    Returns:
        (nr_enc, nr_int) as 16-bit integers, or None if sec_cap is missing or empty.
    """
    if not sec_cap:
        return None

    nr_enc = 0
    if sec_cap.get("5G-EA1_128"):
        nr_enc |= 0x8000
    if sec_cap.get("5G-EA2_128"):
        nr_enc |= 0x4000
    if sec_cap.get("5G-EA3_128"):
        nr_enc |= 0x2000

    nr_int = 0
    if sec_cap.get("5G-IA1_128"):
        nr_int |= 0x8000
    if sec_cap.get("5G-IA2_128"):
        nr_int |= 0x4000
    if sec_cap.get("5G-IA3_128"):
        nr_int |= 0x2000

    return nr_enc, nr_int


def encode_initial_context_setup_request(
    amf_ue_ngap_id: int,
    ran_ue_ngap_id: int,
    k_gnb: bytes,
    mcc: str = "001",
    mnc: str = "01",
    region_id: int = 1,
    set_id: int = 1,
    pointer: int = 0,
    sst: int = 1,
    nr_enc: int = 0x4000,
    nr_int: int = 0x4000,
    eutra_enc: int = 0x0000,
    eutra_int: int = 0x0000,
    nas_pdu: Optional[bytes] = None,
    core_network_assistance_info: Optional[Dict[str, Any]] = None,
    pdu_session_resource_setup_list: Optional[List[Dict[str, Any]]] = None,
) -> bytes:
    """Encode InitialContextSetupRequest (TS 38.413 §9.2.2.1) to APER bytes.

    Mandatory IEs:
    - AMF-UE-NGAP-ID (0..2^40-1)
    - RAN-UE-NGAP-ID (0..2^32-1)
    - GUAMI (PLMN + AMF Region 8 bits, Set 10 bits, Pointer 6 bits)
    - AllowedNSSAI (S-NSSAI with SST)
    - UESecurityCapabilities (NR and E-UTRA enc/int bit strings)
    - SecurityKey (256-bit K_gNB BIT STRING)

    Optional IEs:
    - NAS-PDU (e.g. Registration Accept in T2.5b; stored by gNB)
    - CoreNetworkAssistanceInformationForInactive
    """
    if not (0 <= amf_ue_ngap_id < (1 << 40)):
        raise ValueError(f"AMF-UE-NGAP-ID out of range: {amf_ue_ngap_id}")
    if not (0 <= ran_ue_ngap_id < (1 << 32)):
        raise ValueError(f"RAN-UE-NGAP-ID out of range: {ran_ue_ngap_id}")
    if not isinstance(k_gnb, (bytes, bytearray)) or len(k_gnb) != 32:
        raise ValueError(f"SecurityKey (K_gNB) must be exactly 32 bytes, got {len(k_gnb) if isinstance(k_gnb, (bytes, bytearray)) else type(k_gnb)}")

    plmn_b = plmn_to_bytes(mcc, mnc)
    ies = [
        {
            "id": C.id_AMF_UE_NGAP_ID.get_val(),
            "criticality": "reject",
            "value": ("AMF-UE-NGAP-ID", amf_ue_ngap_id),
        },
        {
            "id": C.id_RAN_UE_NGAP_ID.get_val(),
            "criticality": "reject",
            "value": ("RAN-UE-NGAP-ID", ran_ue_ngap_id),
        },
        {
            "id": C.id_GUAMI.get_val(),
            "criticality": "reject",
            "value": (
                "GUAMI",
                {
                    "pLMNIdentity": plmn_b,
                    "aMFRegionID": (region_id, 8),
                    "aMFSetID": (set_id, 10),
                    "aMFPointer": (pointer, 6),
                },
            ),
        },
        {
            "id": C.id_AllowedNSSAI.get_val(),
            "criticality": "reject",
            "value": (
                "AllowedNSSAI",
                [
                    {
                        "s-NSSAI": {"sST": bytes([sst & 0xFF])}
                    }
                ],
            ),
        },
        {
            "id": C.id_UESecurityCapabilities.get_val(),
            "criticality": "reject",
            "value": (
                "UESecurityCapabilities",
                {
                    "nRencryptionAlgorithms": (nr_enc, 16),
                    "nRintegrityProtectionAlgorithms": (nr_int, 16),
                    "eUTRAencryptionAlgorithms": (eutra_enc, 16),
                    "eUTRAintegrityProtectionAlgorithms": (eutra_int, 16),
                },
            ),
        },
        {
            "id": C.id_SecurityKey.get_val(),
            "criticality": "reject",
            "value": ("SecurityKey", (int.from_bytes(k_gnb, "big"), 256)),
        },
    ]

    if nas_pdu is not None:
        ies.append({
            "id": C.id_NAS_PDU.get_val(),
            "criticality": "ignore",
            "value": ("NAS-PDU", bytes(nas_pdu)),
        })

    if core_network_assistance_info is not None:
        ies.append({
            "id": C.id_CoreNetworkAssistanceInformationForInactive.get_val(),
            "criticality": "ignore",
            "value": ("CoreNetworkAssistanceInformationForInactive", core_network_assistance_info),
        })

    if pdu_session_resource_setup_list:
        items = []
        for pdu_item in pdu_session_resource_setup_list:
            item_dict: Dict[str, Any] = {
                "pDUSessionID": pdu_item.get("pdu_session_id", 1),
                "s-NSSAI": {"sST": bytes([pdu_item.get("sst", 1)])},
                "pDUSessionResourceSetupRequestTransfer": bytes(pdu_item["transfer_bytes"]),
            }
            if pdu_item.get("nas_pdu"):
                item_dict["nAS-PDU"] = bytes(pdu_item["nas_pdu"])
            items.append(item_dict)
        ies.append({
            "id": C.id_PDUSessionResourceSetupListCxtReq.get_val(),
            "criticality": "reject",
            "value": ("PDUSessionResourceSetupListCxtReq", items),
        })

    val = (
        "initiatingMessage",
        {
            "procedureCode": C.id_InitialContextSetup.get_val(),
            "criticality": "reject",
            "value": ("InitialContextSetupRequest", {"protocolIEs": ies}),
        },
    )

    with _ASN1_LOCK:
        PDU_DESC.set_val(val)
        return PDU_DESC.to_aper()


def encode_error_indication(
    cause: Tuple[str, str],
    amf_ue_ngap_id: Optional[int] = None,
    ran_ue_ngap_id: Optional[int] = None,
) -> bytes:
    """Encode ErrorIndication (TS 38.413 §9.2.7.2) to APER bytes."""
    ies = []
    if amf_ue_ngap_id is not None:
        ies.append({
            "id": C.id_AMF_UE_NGAP_ID.get_val(),
            "criticality": "ignore",
            "value": ("AMF-UE-NGAP-ID", amf_ue_ngap_id),
        })
    if ran_ue_ngap_id is not None:
        ies.append({
            "id": C.id_RAN_UE_NGAP_ID.get_val(),
            "criticality": "ignore",
            "value": ("RAN-UE-NGAP-ID", ran_ue_ngap_id),
        })
    ies.append({
        "id": C.id_Cause.get_val(),
        "criticality": "ignore",
        "value": ("Cause", cause),
    })

    val = (
        "initiatingMessage",
        {
            "procedureCode": C.id_ErrorIndication.get_val(),
            "criticality": "ignore",
            "value": ("ErrorIndication", {"protocolIEs": ies}),
        },
    )

    with _ASN1_LOCK:
        PDU_DESC.set_val(val)
        return PDU_DESC.to_aper()


def decode_ngap_pdu(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode NGAP APER bytes into a structured Python dictionary.
    
    Returns:
        Dict containing:
        - msg_type: e.g. 'initiatingMessage', 'successfulOutcome', 'unsuccessfulOutcome'
        - procedure_code: int
        - criticality: str
        - msg_name: str (e.g. 'NGSetupRequest', 'NGSetupResponse', 'InitialUEMessage', etc.)
        - ies: Dict[int, Any] keyed by protocol IE ID
        - named_ies: Dict[str, Any] convenience mapping for known fields
    """
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 1024 * 1024:
        raise ValueError(f"NGAP PDU exceeds maximum size limit (1MB): {len(raw_bytes)}")

    with _ASN1_LOCK:
        PDU_DESC.from_aper(raw_bytes)
        val = PDU_DESC.get_val()

    msg_type, body = val[0], val[1]
    procedure_code = body.get("procedureCode", 0)
    criticality = body.get("criticality", "ignore")
    msg_val = body.get("value", ())

    msg_name = msg_val[0] if msg_val else "Unknown"
    content = msg_val[1] if len(msg_val) > 1 else {}
    protocol_ies = content.get("protocolIEs", [])

    ies_by_id: Dict[int, Any] = {}
    named_ies: Dict[str, Any] = {}

    for ie in protocol_ies:
        ie_id = ie.get("id")
        ie_val = ie.get("value", ())
        v = ie_val[1] if isinstance(ie_val, tuple) and len(ie_val) == 2 else ie_val
        ies_by_id[ie_id] = v

        # Populate named_ies
        if ie_id == C.id_GlobalRANNodeID.get_val():
            named_ies["global_ran_node_id"] = v
        elif ie_id == C.id_SupportedTAList.get_val():
            named_ies["supported_ta_list"] = v
        elif ie_id == C.id_DefaultPagingDRX.get_val():
            named_ies["default_paging_drx"] = v
        elif ie_id == C.id_RANNodeName.get_val():
            named_ies["ran_node_name"] = v
        elif ie_id == C.id_AMFName.get_val():
            named_ies["amf_name"] = v
        elif ie_id == C.id_ServedGUAMIList.get_val():
            named_ies["served_guami_list"] = v
        elif ie_id == C.id_RelativeAMFCapacity.get_val():
            named_ies["relative_amf_capacity"] = v
        elif ie_id == C.id_PLMNSupportList.get_val():
            named_ies["plmn_support_list"] = v
        elif ie_id == C.id_Cause.get_val():
            named_ies["cause"] = v
        elif ie_id == C.id_TimeToWait.get_val():
            named_ies["time_to_wait"] = v
        elif ie_id == C.id_RAN_UE_NGAP_ID.get_val():
            named_ies["ran_ue_ngap_id"] = int.from_bytes(v, "big") if isinstance(v, (bytes, bytearray)) else v
        elif ie_id == C.id_AMF_UE_NGAP_ID.get_val():
            named_ies["amf_ue_ngap_id"] = int.from_bytes(v, "big") if isinstance(v, (bytes, bytearray)) else v
        elif ie_id == C.id_NAS_PDU.get_val():
            named_ies["nas_pdu"] = bytes(v) if isinstance(v, (bytes, bytearray)) else v
        elif ie_id == C.id_TargetID.get_val():
            named_ies["target_id"] = v
        elif ie_id == C.id_HandoverType.get_val():
            named_ies["handover_type"] = v
        elif ie_id == C.id_SourceToTarget_TransparentContainer.get_val():
            named_ies["source_to_target_container"] = v
        elif ie_id == C.id_TargetToSource_TransparentContainer.get_val():
            named_ies["target_to_source_container"] = v
        elif ie_id == C.id_UserLocationInformation.get_val():
            named_ies["user_location_information"] = v
        elif ie_id == C.id_RRCEstablishmentCause.get_val():
            named_ies["rrc_establishment_cause"] = v
        elif ie_id == C.id_FiveG_S_TMSI.get_val():
            if isinstance(v, tuple) and len(v) == 2 and v[0] == "FiveG-S-TMSI":
                st = v[1]
            elif isinstance(v, dict):
                st = v
            else:
                st = {}
            if st:
                set_id = st.get("aMFSetID", (0, 10))[0] if isinstance(st.get("aMFSetID"), tuple) else st.get("aMFSetID", 0)
                ptr = st.get("aMFPointer", (0, 6))[0] if isinstance(st.get("aMFPointer"), tuple) else st.get("aMFPointer", 0)
                tmsi_raw = st.get("fiveG-TMSI", b"\x00\x00\x00\x00")
                tmsi = int.from_bytes(tmsi_raw, "big") if isinstance(tmsi_raw, (bytes, bytearray)) else int(tmsi_raw)
                named_ies["fiveg_s_tmsi"] = (set_id << 38) | (ptr << 32) | tmsi
            else:
                named_ies["fiveg_s_tmsi"] = v
        elif ie_id == C.id_GUAMI.get_val():
            named_ies["guami"] = v
        elif ie_id == C.id_AllowedNSSAI.get_val():
            named_ies["allowed_nssai"] = v
        elif ie_id == C.id_UESecurityCapabilities.get_val():
            named_ies["ue_security_capabilities"] = v
        elif ie_id == C.id_SecurityKey.get_val():
            if isinstance(v, tuple):
                named_ies["security_key"] = v[0].to_bytes((v[1] + 7) // 8, "big")
            elif isinstance(v, (bytes, bytearray)):
                named_ies["security_key"] = bytes(v)
            else:
                named_ies["security_key"] = v
        elif ie_id == C.id_CoreNetworkAssistanceInformationForInactive.get_val():
            named_ies["core_network_assistance_info"] = v
        elif ie_id == C.id_PDUSessionResourceToBeSwitchedDLList.get_val():
            named_ies["pdu_session_resource_to_be_switched_dl_list"] = v
        elif ie_id == C.id_PDUSessionResourceSwitchedList.get_val():
            named_ies["pdu_session_resource_switched_list"] = v
        elif ie_id == C.id_SecurityContext.get_val():
            named_ies["security_context"] = v
        elif ie_id == C.id_UERadioCapability.get_val():
            named_ies["ue_radio_capability"] = bytes(v) if isinstance(v, (bytes, bytearray)) else v
        elif ie_id == C.id_UE_NGAP_IDs.get_val():
            if isinstance(v, tuple) and v[0] == "uE-NGAP-ID-pair":
                named_ies["amf_ue_ngap_id"] = v[1].get("aMF-UE-NGAP-ID")
                named_ies["ran_ue_ngap_id"] = v[1].get("rAN-UE-NGAP-ID")
            elif isinstance(v, tuple) and v[0] == "aMF-UE-NGAP-ID":
                named_ies["amf_ue_ngap_id"] = v[1]
        elif ie_id == C.id_UEPagingIdentity.get_val():
            if isinstance(v, tuple) and v[0] == "fiveG-S-TMSI":
                st = v[1]
                set_id = st.get("aMFSetID", (0, 10))[0] if isinstance(st.get("aMFSetID"), tuple) else st.get("aMFSetID", 0)
                ptr = st.get("aMFPointer", (0, 6))[0] if isinstance(st.get("aMFPointer"), tuple) else st.get("aMFPointer", 0)
                tmsi_raw = st.get("fiveG-TMSI", b"\x00\x00\x00\x00")
                tmsi = int.from_bytes(tmsi_raw, "big") if isinstance(tmsi_raw, (bytes, bytearray)) else int(tmsi_raw)
                s_tmsi_val = (set_id << 38) | (ptr << 32) | tmsi
                named_ies["fiveg_s_tmsi"] = s_tmsi_val
            named_ies["ue_paging_identity"] = v
        elif ie_id == C.id_TAIListForPaging.get_val():
            named_ies["tai_list_for_paging"] = v
        elif ie_id == C.id_PDUSessionResourceSetupListCxtReq.get_val():
            named_ies["pdu_session_resource_setup_list_cxt_req"] = v
            sessions_list = []
            if isinstance(v, list):
                for s in v:
                    if isinstance(s, dict):
                        sessions_list.append({
                            "pdu_session_id": s.get("pDUSessionID"),
                            "transfer": s.get("pDUSessionResourceSetupRequestTransfer"),
                            "nas_pdu": s.get("nAS-PDU") or s.get("pDUSessionNAS-PDU"),
                            "sst": s.get("s-NSSAI", {}).get("sST", b"\x01")[0] if isinstance(s.get("s-NSSAI"), dict) and isinstance(s.get("s-NSSAI", {}).get("sST"), (bytes, bytearray)) else 1,
                        })
            if sessions_list:
                named_ies["sessions"] = sessions_list
        elif ie_id == C.id_PDUSessionResourceSetupListSUReq.get_val():
            named_ies["pdu_session_resource_setup_list_su_req"] = v
            sessions_list = []
            if isinstance(v, list):
                for s in v:
                    if isinstance(s, dict):
                        sessions_list.append({
                            "pdu_session_id": s.get("pDUSessionID"),
                            "transfer": s.get("pDUSessionResourceSetupRequestTransfer"),
                            "nas_pdu": s.get("pDUSessionNAS-PDU"),
                            "sst": s.get("s-NSSAI", {}).get("sST", b"\x01")[0] if isinstance(s.get("s-NSSAI"), dict) and isinstance(s.get("s-NSSAI", {}).get("sST"), (bytes, bytearray)) else 1,
                        })
            named_ies["sessions"] = sessions_list
        elif ie_id == C.id_PDUSessionResourceSetupListSURes.get_val():
            named_ies["pdu_session_resource_setup_list_su_res"] = v
            sessions_list = []
            if isinstance(v, list):
                for s in v:
                    if isinstance(s, dict):
                        sessions_list.append({
                            "pdu_session_id": s.get("pDUSessionID"),
                            "transfer": s.get("pDUSessionResourceSetupResponseTransfer"),
                        })
            named_ies["sessions"] = sessions_list
        elif ie_id == C.id_PDUSessionResourceToReleaseListRelCmd.get_val():
            named_ies["pdu_session_resource_to_release_list_rel_cmd"] = v
            sessions_list = []
            if isinstance(v, list):
                for s in v:
                    if isinstance(s, dict):
                        sessions_list.append({
                            "pdu_session_id": s.get("pDUSessionID"),
                            "transfer": s.get("pDUSessionResourceReleaseCommandTransfer"),
                        })
            named_ies["sessions"] = sessions_list
        elif ie_id == C.id_PDUSessionResourceModifyListModReq.get_val():
            named_ies["pdu_session_resource_modify_list_mod_req"] = v
            sessions_list = []
            if isinstance(v, list):
                for s in v:
                    if isinstance(s, dict):
                        sessions_list.append({
                            "pdu_session_id": s.get("pDUSessionID"),
                            "transfer": s.get("pDUSessionResourceModifyRequestTransfer"),
                            "nas_pdu": s.get("nAS-PDU"),
                        })
            named_ies["sessions"] = sessions_list
        elif ie_id == C.id_PDUSessionResourceModifyListModRes.get_val():
            named_ies["pdu_session_resource_modify_list_mod_res"] = v
            sessions_list = []
            if isinstance(v, list):
                for s in v:
                    if isinstance(s, dict):
                        sessions_list.append({
                            "pdu_session_id": s.get("pDUSessionID"),
                            "transfer": s.get("pDUSessionResourceModifyResponseTransfer"),
                        })
            named_ies["sessions"] = sessions_list

    return {
        "msg_type": msg_type,
        "procedure_code": procedure_code,
        "criticality": criticality,
        "msg_name": msg_name,
        "ies": ies_by_id,
        "named_ies": named_ies,
    }



def encode_ue_radio_access_capability_information(
    containers: List[Dict[str, Any]],
) -> bytes:
    """Encode UERadioAccessCapabilityInformation UPER bytes (TS 38.331 ?6.2.2 / TS 38.413 ?9.3.1.74)."""
    with _ASN1_LOCK:
        cont_list_obj = RRCNR.NR_RRC_Definitions.UE_CapabilityRAT_ContainerList
        cont_list_obj.set_val(containers)
        cont_list_wire = cont_list_obj.to_uper()

        internode = RRCNR.NR_InterNodeDefinitions.UERadioAccessCapabilityInformation
        internode.set_val({
            "criticalExtensions": (
                "c1",
                (
                    "ueRadioAccessCapabilityInformation",
                    {"ue-RadioAccessCapabilityInfo": cont_list_wire},
                ),
            )
        })
        return internode.to_uper()


def encode_ue_radio_capability_info_indication(
    amf_ue_ngap_id: int,
    ran_ue_ngap_id: int,
    ue_radio_capability: bytes,
) -> bytes:
    """Encode NGAP UERadioCapabilityInfoIndication (TS 38.413 ?8.14.1, ?9.2.6.1)."""
    protocol_ies = [
        {
            "id": C.id_AMF_UE_NGAP_ID.get_val(),
            "criticality": "reject",
            "value": ("AMF-UE-NGAP-ID", amf_ue_ngap_id),
        },
        {
            "id": C.id_RAN_UE_NGAP_ID.get_val(),
            "criticality": "reject",
            "value": ("RAN-UE-NGAP-ID", ran_ue_ngap_id),
        },
        {
            "id": C.id_UERadioCapability.get_val(),
            "criticality": "ignore",
            "value": ("UERadioCapability", ue_radio_capability),
        },
    ]

    pdu_dict = (
        "initiatingMessage",
        {
            "procedureCode": C.id_UERadioCapabilityInfoIndication.get_val(),
            "criticality": "ignore",
            "value": (
                "UERadioCapabilityInfoIndication",
                {"protocolIEs": protocol_ies},
            ),
        },
    )

    with _ASN1_LOCK:
        PDU_DESC.set_val(pdu_dict)
        return PDU_DESC.to_aper()


def encode_initial_context_setup_response(
    amf_ue_ngap_id: int,
    ran_ue_ngap_id: int,
) -> bytes:
    """Encode NGAP InitialContextSetupResponse APER bytes (TS 38.413 §8.3.1, §9.2.2.2)."""
    protocol_ies = [
        {
            "id": C.id_AMF_UE_NGAP_ID.get_val(),
            "criticality": "ignore",
            "value": ("AMF-UE-NGAP-ID", amf_ue_ngap_id),
        },
        {
            "id": C.id_RAN_UE_NGAP_ID.get_val(),
            "criticality": "ignore",
            "value": ("RAN-UE-NGAP-ID", ran_ue_ngap_id),
        },
    ]

    pdu_dict = (
        "successfulOutcome",
        {
            "procedureCode": C.id_InitialContextSetup.get_val(),
            "criticality": "reject",
            "value": (
                "InitialContextSetupResponse",
                {"protocolIEs": protocol_ies},
            ),
        },
    )

    with _ASN1_LOCK:
        PDU_DESC.set_val(pdu_dict)
        return PDU_DESC.to_aper()



def encode_pdu_session_resource_setup_request_transfer(
    ul_teid: int,
    upf_ip: str = "127.0.0.7",
    dl_mbps: int = 100,
    ul_mbps: int = 50,
    five_qi: int = 9,
    qfi: int = 1,
) -> bytes:
    """Encode PDUSessionResourceSetupRequestTransfer APER bytes (TS 38.413 §9.3.4.1)."""
    ip_int = int.from_bytes(socket.inet_aton(upf_ip), "big")
    teid_bytes = struct.pack(">I", ul_teid)

    transfer = NGAP.NGAP_IEs.PDUSessionResourceSetupRequestTransfer
    ies = [
        {
            "id": C.id_PDUSessionAggregateMaximumBitRate.get_val(),
            "criticality": "reject",
            "value": (
                "PDUSessionAggregateMaximumBitRate",
                {
                    "pDUSessionAggregateMaximumBitRateDL": dl_mbps * 1_000_000,
                    "pDUSessionAggregateMaximumBitRateUL": ul_mbps * 1_000_000,
                },
            ),
        },
        {
            "id": C.id_UL_NGU_UP_TNLInformation.get_val(),
            "criticality": "reject",
            "value": (
                "UPTransportLayerInformation",
                (
                    "gTPTunnel",
                    {
                        "transportLayerAddress": (ip_int, 32),
                        "gTP-TEID": teid_bytes,
                    },
                ),
            ),
        },
        {
            "id": C.id_PDUSessionType.get_val(),
            "criticality": "reject",
            "value": ("PDUSessionType", "ipv4"),
        },
        {
            "id": C.id_QosFlowSetupRequestList.get_val(),
            "criticality": "reject",
            "value": (
                "QosFlowSetupRequestList",
                [
                    {
                        "qosFlowIdentifier": qfi,
                        "qosFlowLevelQosParameters": {
                            "qosCharacteristics": (
                                "nonDynamic5QI",
                                {"fiveQI": five_qi},
                            ),
                            "allocationAndRetentionPriority": {
                                "priorityLevelARP": 8,
                                "pre-emptionCapability": "shall-not-trigger-pre-emption",
                                "pre-emptionVulnerability": "not-pre-emptable",
                            },
                        },
                    }
                ],
            ),
        },
    ]

    with _ASN1_LOCK:
        transfer.set_val({"protocolIEs": ies})
        return transfer.to_aper()


def decode_pdu_session_resource_setup_request_transfer(raw_bytes: Any) -> Dict[str, Any]:
    """Decode PDUSessionResourceSetupRequestTransfer APER bytes or parsed tuple/dict."""
    if isinstance(raw_bytes, tuple):
        val = raw_bytes[1] if len(raw_bytes) > 1 and isinstance(raw_bytes[1], dict) else {}
    elif isinstance(raw_bytes, dict):
        val = raw_bytes
    else:
        transfer = NGAP.NGAP_IEs.PDUSessionResourceSetupRequestTransfer
        with _ASN1_LOCK:
            transfer.from_aper(raw_bytes)
            val = transfer.get_val()

    ies = val.get("protocolIEs", [])
    ul_teid = 0
    upf_ip = "127.0.0.7"
    five_qi = 9
    qfi = 1

    for item in ies:
        iid = item.get("id")
        val_tuple = item.get("value", ())
        if not val_tuple:
            continue
        vname, vdata = val_tuple
        if iid == C.id_UL_NGU_UP_TNLInformation.get_val():
            if vdata and vdata[0] == "gTPTunnel":
                gtp = vdata[1]
                tla = gtp.get("transportLayerAddress", (0, 32))[0]
                upf_ip = socket.inet_ntoa(tla.to_bytes(4, "big"))
                ul_teid = struct.unpack(">I", gtp.get("gTP-TEID", b"\x00\x00\x00\x00"))[0]
        elif iid == C.id_QosFlowSetupRequestList.get_val():
            if vdata and isinstance(vdata, list) and len(vdata) > 0:
                first_flow = vdata[0]
                qfi = first_flow.get("qosFlowIdentifier", 1)
                qos_params = first_flow.get("qosFlowLevelQosParameters", {})
                qos_char = qos_params.get("qosCharacteristics", ())
                if qos_char and qos_char[0] == "nonDynamic5QI":
                    five_qi = qos_char[1].get("fiveQI", 9)

    return {
        "ul_teid": ul_teid,
        "upf_ip": upf_ip,
        "qfi": qfi,
        "five_qi": five_qi,
    }


def encode_pdu_session_resource_setup_response_transfer(
    dl_teid: int,
    gnb_ip: str = "127.0.0.2",
    qfi: int = 1,
) -> bytes:
    """Encode PDUSessionResourceSetupResponseTransfer APER bytes (TS 38.413 §9.3.4.2)."""
    ip_int = int.from_bytes(socket.inet_aton(gnb_ip), "big")
    teid_bytes = struct.pack(">I", dl_teid)

    transfer = NGAP.NGAP_IEs.PDUSessionResourceSetupResponseTransfer
    val = {
        "dLQosFlowPerTNLInformation": {
            "uPTransportLayerInformation": (
                "gTPTunnel",
                {
                    "transportLayerAddress": (ip_int, 32),
                    "gTP-TEID": teid_bytes,
                },
            ),
            "associatedQosFlowList": [{"qosFlowIdentifier": qfi}],
        }
    }

    with _ASN1_LOCK:
        transfer.set_val(val)
        return transfer.to_aper()


def decode_pdu_session_resource_setup_response_transfer(raw_bytes: Any) -> Dict[str, Any]:
    """Decode PDUSessionResourceSetupResponseTransfer APER bytes or parsed tuple/dict."""
    if isinstance(raw_bytes, tuple):
        val = raw_bytes[1] if len(raw_bytes) > 1 and isinstance(raw_bytes[1], dict) else {}
    elif isinstance(raw_bytes, dict):
        val = raw_bytes
    else:
        transfer = NGAP.NGAP_IEs.PDUSessionResourceSetupResponseTransfer
        with _ASN1_LOCK:
            transfer.from_aper(raw_bytes)
            val = transfer.get_val()

    dl_info = val.get("dLQosFlowPerTNLInformation", {})
    uptnl = dl_info.get("uPTransportLayerInformation", ())
    dl_teid = 0
    gnb_ip = "127.0.0.2"
    if uptnl and uptnl[0] == "gTPTunnel":
        gtp = uptnl[1]
        tla = gtp.get("transportLayerAddress", (0, 32))[0]
        gnb_ip = socket.inet_ntoa(tla.to_bytes(4, "big"))
        dl_teid = struct.unpack(">I", gtp.get("gTP-TEID", b"\x00\x00\x00\x00"))[0]

    flows = dl_info.get("associatedQosFlowList", [])
    qfi = flows[0].get("qosFlowIdentifier", 1) if flows else 1

    return {
        "dl_teid": dl_teid,
        "gnb_ip": gnb_ip,
        "qfi": qfi,
    }


def encode_pdu_session_resource_setup_request(
    amf_ue_ngap_id: int,
    ran_ue_ngap_id: int,
    pdu_session_id: int,
    transfer_bytes: bytes,
    nas_pdu: Optional[bytes] = None,
    sst: int = 1,
) -> bytes:
    """Encode NGAP PDUSessionResourceSetupRequest APER bytes (TS 38.413 §9.2.1.1)."""
    item: Dict[str, Any] = {
        "pDUSessionID": pdu_session_id,
        "pDUSessionResourceSetupRequestTransfer": transfer_bytes,
        "s-NSSAI": {"sST": bytes([sst & 0xFF])},
    }
    if nas_pdu:
        item["pDUSessionNAS-PDU"] = nas_pdu

    protocol_ies = [
        {
            "id": C.id_AMF_UE_NGAP_ID.get_val(),
            "criticality": "reject",
            "value": ("AMF-UE-NGAP-ID", amf_ue_ngap_id),
        },
        {
            "id": C.id_RAN_UE_NGAP_ID.get_val(),
            "criticality": "reject",
            "value": ("RAN-UE-NGAP-ID", ran_ue_ngap_id),
        },
        {
            "id": C.id_PDUSessionResourceSetupListSUReq.get_val(),
            "criticality": "reject",
            "value": ("PDUSessionResourceSetupListSUReq", [item]),
        },
    ]

    pdu_dict = (
        "initiatingMessage",
        {
            "procedureCode": C.id_PDUSessionResourceSetup.get_val(),
            "criticality": "reject",
            "value": (
                "PDUSessionResourceSetupRequest",
                {"protocolIEs": protocol_ies},
            ),
        },
    )

    with _ASN1_LOCK:
        PDU_DESC.set_val(pdu_dict)
        return PDU_DESC.to_aper()


def decode_pdu_session_resource_setup_request(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode NGAP PDUSessionResourceSetupRequest APER bytes."""
    with _ASN1_LOCK:
        PDU_DESC.from_aper(raw_bytes)
        val = PDU_DESC.get_val()

    msg_type, msg_val = val
    if msg_type != "initiatingMessage":
        raise ValueError(f"Expected initiatingMessage, got {msg_type}")

    ies = msg_val["value"][1].get("protocolIEs", [])
    amf_id = 0
    ran_id = 0
    sessions = []

    for item in ies:
        iid = item.get("id")
        val_tuple = item.get("value", ())
        if not val_tuple:
            continue
        vname, vdata = val_tuple
        if iid == C.id_AMF_UE_NGAP_ID.get_val():
            amf_id = vdata
        elif iid == C.id_RAN_UE_NGAP_ID.get_val():
            ran_id = vdata
        elif iid == C.id_PDUSessionResourceSetupListSUReq.get_val():
            for s in vdata:
                sessions.append({
                    "pdu_session_id": s.get("pDUSessionID"),
                    "transfer": s.get("pDUSessionResourceSetupRequestTransfer"),
                    "nas_pdu": s.get("pDUSessionNAS-PDU"),
                    "sst": s.get("s-NSSAI", {}).get("sST", b"\x01")[0],
                })

    return {
        "procedure_code": msg_val.get("procedureCode"),
        "amf_ue_ngap_id": amf_id,
        "ran_ue_ngap_id": ran_id,
        "sessions": sessions,
    }


def encode_pdu_session_resource_setup_response(
    amf_ue_ngap_id: int,
    ran_ue_ngap_id: int,
    pdu_session_id: int,
    transfer_bytes: bytes,
) -> bytes:
    """Encode NGAP PDUSessionResourceSetupResponse APER bytes (TS 38.413 §9.2.1.2)."""
    item = {
        "pDUSessionID": pdu_session_id,
        "pDUSessionResourceSetupResponseTransfer": transfer_bytes,
    }

    protocol_ies = [
        {
            "id": C.id_AMF_UE_NGAP_ID.get_val(),
            "criticality": "ignore",
            "value": ("AMF-UE-NGAP-ID", amf_ue_ngap_id),
        },
        {
            "id": C.id_RAN_UE_NGAP_ID.get_val(),
            "criticality": "ignore",
            "value": ("RAN-UE-NGAP-ID", ran_ue_ngap_id),
        },
        {
            "id": C.id_PDUSessionResourceSetupListSURes.get_val(),
            "criticality": "ignore",
            "value": ("PDUSessionResourceSetupListSURes", [item]),
        },
    ]

    pdu_dict = (
        "successfulOutcome",
        {
            "procedureCode": C.id_PDUSessionResourceSetup.get_val(),
            "criticality": "reject",
            "value": (
                "PDUSessionResourceSetupResponse",
                {"protocolIEs": protocol_ies},
            ),
        },
    )

    with _ASN1_LOCK:
        PDU_DESC.set_val(pdu_dict)
        return PDU_DESC.to_aper()


def decode_pdu_session_resource_setup_response(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode NGAP PDUSessionResourceSetupResponse APER bytes."""
    with _ASN1_LOCK:
        PDU_DESC.from_aper(raw_bytes)
        val = PDU_DESC.get_val()

    msg_type, msg_val = val
    if msg_type != "successfulOutcome":
        raise ValueError(f"Expected successfulOutcome, got {msg_type}")

    ies = msg_val["value"][1].get("protocolIEs", [])
    amf_id = 0
    ran_id = 0
    sessions = []

    for item in ies:
        iid = item.get("id")
        val_tuple = item.get("value", ())
        if not val_tuple:
            continue
        vname, vdata = val_tuple
        if iid == C.id_AMF_UE_NGAP_ID.get_val():
            amf_id = vdata
        elif iid == C.id_RAN_UE_NGAP_ID.get_val():
            ran_id = vdata
        elif iid == C.id_PDUSessionResourceSetupListSURes.get_val():
            for s in vdata:
                sessions.append({
                    "pdu_session_id": s.get("pDUSessionID"),
                    "transfer": s.get("pDUSessionResourceSetupResponseTransfer"),
                })

    return {
        "procedure_code": msg_val.get("procedureCode"),
        "amf_ue_ngap_id": amf_id,
        "ran_ue_ngap_id": ran_id,
        "sessions": sessions,
    }



def encode_pdu_session_resource_release_command_transfer(
    cause: str = "unspecified",
) -> bytes:
    """Encode PDUSessionResourceReleaseCommandTransfer APER bytes."""
    with _ASN1_LOCK:
        transfer = NGAP.NGAP_IEs.PDUSessionResourceReleaseCommandTransfer
        transfer.set_val({"cause": ("radioNetwork", cause)})
        return transfer.to_aper()


def encode_pdu_session_resource_release_response_transfer() -> bytes:
    """Encode PDUSessionResourceReleaseResponseTransfer APER bytes."""
    with _ASN1_LOCK:
        transfer = NGAP.NGAP_IEs.PDUSessionResourceReleaseResponseTransfer
        transfer.set_val({})
        return transfer.to_aper()


def encode_pdu_session_resource_release_command(
    amf_ue_ngap_id: int,
    ran_ue_ngap_id: int,
    pdu_session_id: int,
    transfer_bytes: Optional[bytes] = None,
    nas_pdu: Optional[bytes] = None,
) -> bytes:
    """Encode NGAP PDUSessionResourceReleaseCommand APER bytes (TS 38.413 §9.2.1.3)."""
    if transfer_bytes is None:
        transfer_bytes = encode_pdu_session_resource_release_command_transfer()

    item: Dict[str, Any] = {
        "pDUSessionID": pdu_session_id,
        "pDUSessionResourceReleaseCommandTransfer": transfer_bytes,
    }

    protocol_ies = [
        {
            "id": C.id_AMF_UE_NGAP_ID.get_val(),
            "criticality": "reject",
            "value": ("AMF-UE-NGAP-ID", amf_ue_ngap_id),
        },
        {
            "id": C.id_RAN_UE_NGAP_ID.get_val(),
            "criticality": "reject",
            "value": ("RAN-UE-NGAP-ID", ran_ue_ngap_id),
        },
        {
            "id": C.id_PDUSessionResourceToReleaseListRelCmd.get_val(),
            "criticality": "reject",
            "value": ("PDUSessionResourceToReleaseListRelCmd", [item]),
        },
    ]
    if nas_pdu:
        protocol_ies.append({
            "id": C.id_NAS_PDU.get_val(),
            "criticality": "ignore",
            "value": ("NAS-PDU", nas_pdu),
        })

    pdu_dict = (
        "initiatingMessage",
        {
            "procedureCode": C.id_PDUSessionResourceRelease.get_val(),
            "criticality": "reject",
            "value": (
                "PDUSessionResourceReleaseCommand",
                {"protocolIEs": protocol_ies},
            ),
        },
    )

    with _ASN1_LOCK:
        PDU_DESC.set_val(pdu_dict)
        return PDU_DESC.to_aper()


def decode_pdu_session_resource_release_command(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode NGAP PDUSessionResourceReleaseCommand APER bytes."""
    with _ASN1_LOCK:
        PDU_DESC.from_aper(raw_bytes)
        val = PDU_DESC.get_val()

    msg_type, msg_val = val
    if msg_type != "initiatingMessage":
        raise ValueError(f"Expected initiatingMessage, got {msg_type}")

    ies = msg_val["value"][1].get("protocolIEs", [])
    amf_id = 0
    ran_id = 0
    nas_pdu = None
    sessions = []

    for item in ies:
        iid = item.get("id")
        val_tuple = item.get("value", ())
        if not val_tuple:
            continue
        vname, vdata = val_tuple
        if iid == C.id_AMF_UE_NGAP_ID.get_val():
            amf_id = vdata
        elif iid == C.id_RAN_UE_NGAP_ID.get_val():
            ran_id = vdata
        elif iid == C.id_NAS_PDU.get_val():
            nas_pdu = vdata
        elif iid == C.id_PDUSessionResourceToReleaseListRelCmd.get_val():
            for s in vdata:
                sessions.append({
                    "pdu_session_id": s.get("pDUSessionID"),
                    "transfer": s.get("pDUSessionResourceReleaseCommandTransfer"),
                })

    return {
        "procedure_code": msg_val.get("procedureCode"),
        "amf_ue_ngap_id": amf_id,
        "ran_ue_ngap_id": ran_id,
        "nas_pdu": nas_pdu,
        "sessions": sessions,
    }


def encode_pdu_session_resource_release_response(
    amf_ue_ngap_id: int,
    ran_ue_ngap_id: int,
    pdu_session_id: int,
    transfer_bytes: Optional[bytes] = None,
) -> bytes:
    """Encode NGAP PDUSessionResourceReleaseResponse APER bytes (TS 38.413 §9.2.1.4)."""
    if transfer_bytes is None:
        transfer_bytes = encode_pdu_session_resource_release_response_transfer()

    item = {
        "pDUSessionID": pdu_session_id,
        "pDUSessionResourceReleaseResponseTransfer": transfer_bytes,
    }

    protocol_ies = [
        {
            "id": C.id_AMF_UE_NGAP_ID.get_val(),
            "criticality": "ignore",
            "value": ("AMF-UE-NGAP-ID", amf_ue_ngap_id),
        },
        {
            "id": C.id_RAN_UE_NGAP_ID.get_val(),
            "criticality": "ignore",
            "value": ("RAN-UE-NGAP-ID", ran_ue_ngap_id),
        },
        {
            "id": C.id_PDUSessionResourceReleasedListRelRes.get_val(),
            "criticality": "ignore",
            "value": ("PDUSessionResourceReleasedListRelRes", [item]),
        },
    ]

    pdu_dict = (
        "successfulOutcome",
        {
            "procedureCode": C.id_PDUSessionResourceRelease.get_val(),
            "criticality": "reject",
            "value": (
                "PDUSessionResourceReleaseResponse",
                {"protocolIEs": protocol_ies},
            ),
        },
    )

    with _ASN1_LOCK:
        PDU_DESC.set_val(pdu_dict)
        return PDU_DESC.to_aper()


def decode_pdu_session_resource_release_response(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode NGAP PDUSessionResourceReleaseResponse APER bytes."""
    with _ASN1_LOCK:
        PDU_DESC.from_aper(raw_bytes)
        val = PDU_DESC.get_val()

    msg_type, msg_val = val
    if msg_type != "successfulOutcome":
        raise ValueError(f"Expected successfulOutcome, got {msg_type}")

    ies = msg_val["value"][1].get("protocolIEs", [])
    amf_id = 0
    ran_id = 0
    sessions = []

    for item in ies:
        iid = item.get("id")
        val_tuple = item.get("value", ())
        if not val_tuple:
            continue
        vname, vdata = val_tuple
        if iid == C.id_AMF_UE_NGAP_ID.get_val():
            amf_id = vdata
        elif iid == C.id_RAN_UE_NGAP_ID.get_val():
            ran_id = vdata
        elif iid == C.id_PDUSessionResourceReleasedListRelRes.get_val():
            for s in vdata:
                sessions.append({
                    "pdu_session_id": s.get("pDUSessionID"),
                    "transfer": s.get("pDUSessionResourceReleaseResponseTransfer"),
                })

    return {
        "procedure_code": msg_val.get("procedureCode"),
        "amf_ue_ngap_id": amf_id,
        "ran_ue_ngap_id": ran_id,
        "sessions": sessions,
    }


def encode_pdu_session_resource_modify_request_transfer(
    dl_mbps: int = 200,
    ul_mbps: int = 100,
    qfi: Optional[int] = None,
    five_qi: Optional[int] = None,
    add_or_modify_flows: Optional[List[Dict[str, Any]]] = None,
    release_flows: Optional[List[Dict[str, Any]]] = None,
) -> bytes:
    """Encode PDUSessionResourceModifyRequestTransfer APER bytes (TS 38.413 ?9.3.4.3)."""
    if add_or_modify_flows is None and qfi is not None and five_qi is not None:
        add_or_modify_flows = [{"qfi": qfi, "five_qi": five_qi}]

    protocol_ies: List[Dict[str, Any]] = [
        {
            "id": 130,  # id_PDUSessionAggregateMaximumBitRate
            "criticality": "reject",
            "value": (
                "PDUSessionAggregateMaximumBitRate",
                {
                    "pDUSessionAggregateMaximumBitRateDL": dl_mbps * 1_000_000,
                    "pDUSessionAggregateMaximumBitRateUL": ul_mbps * 1_000_000,
                },
            ),
        }
    ]

    if add_or_modify_flows:
        flow_items = []
        for f in add_or_modify_flows:
            fqfi = int(f.get("qfi", 2))
            f5qi = int(f.get("five_qi", 1))
            qos_params: Dict[str, Any] = {
                "qosCharacteristics": ("nonDynamic5QI", {"fiveQI": f5qi}),
                "allocationAndRetentionPriority": {
                    "priorityLevelARP": int(f.get("priority_level_arp", 2)),
                    "pre-emptionCapability": f.get("pre_emption_capability", "shall-not-trigger-pre-emption"),
                    "pre-emptionVulnerability": f.get("pre_emption_vulnerability", "pre-emptable"),
                },
            }
            if f.get("gbr_dl_bps") is not None or f.get("gbr_ul_bps") is not None or f5qi in (1, 2, 3, 4, 65, 66, 67):
                qos_params["gBR-QosInformation"] = {
                    "maximumFlowBitRateDL": int(f.get("mbr_dl_bps", 128_000)),
                    "maximumFlowBitRateUL": int(f.get("mbr_ul_bps", 128_000)),
                    "guaranteedFlowBitRateDL": int(f.get("gbr_dl_bps", 64_000)),
                    "guaranteedFlowBitRateUL": int(f.get("gbr_ul_bps", 64_000)),
                }
            flow_items.append({
                "qosFlowIdentifier": fqfi,
                "qosFlowLevelQosParameters": qos_params,
            })
        protocol_ies.append({
            "id": C.id_QosFlowAddOrModifyRequestList.get_val(),
            "criticality": "reject",
            "value": ("QosFlowAddOrModifyRequestList", flow_items),
        })

    if release_flows:
        rel_items = []
        for rf in release_flows:
            if isinstance(rf, int):
                rel_items.append({"qosFlowIdentifier": rf, "cause": ("nas", "normal-release")})
            else:
                rel_items.append({
                    "qosFlowIdentifier": int(rf.get("qfi", 2)),
                    "cause": rf.get("cause", ("nas", "normal-release")),
                })
        protocol_ies.append({
            "id": C.id_QosFlowToReleaseList.get_val(),
            "criticality": "ignore",
            "value": ("QosFlowListWithCause", rel_items),
        })

    with _ASN1_LOCK:
        transfer = NGAP.NGAP_IEs.PDUSessionResourceModifyRequestTransfer
        transfer.set_val({"protocolIEs": protocol_ies})
        return transfer.to_aper()


def decode_pdu_session_resource_modify_request_transfer(raw_bytes: Any) -> Dict[str, Any]:
    """Decode PDUSessionResourceModifyRequestTransfer APER bytes or pycrate tuple."""
    if not raw_bytes:
        return {"ambr": None, "add_or_modify_flows": [], "release_flows": []}
    if isinstance(raw_bytes, tuple) and len(raw_bytes) >= 2 and isinstance(raw_bytes[1], dict):
        val = raw_bytes[1]
    elif isinstance(raw_bytes, dict):
        val = raw_bytes
    else:
        with _ASN1_LOCK:
            transfer = NGAP.NGAP_IEs.PDUSessionResourceModifyRequestTransfer
            transfer.from_aper(raw_bytes)
            val = transfer.get_val()

    ambr = None
    add_or_modify_flows: List[Dict[str, Any]] = []
    release_flows: List[Dict[str, Any]] = []
    for item in val.get("protocolIEs", []):
        iid = item.get("id")
        _, vdata = item.get("value", (None, None))
        if iid == 130 and isinstance(vdata, dict):
            ambr = {
                "dl_bps": vdata.get("pDUSessionAggregateMaximumBitRateDL"),
                "ul_bps": vdata.get("pDUSessionAggregateMaximumBitRateUL"),
            }
        elif iid == C.id_QosFlowAddOrModifyRequestList.get_val() and isinstance(vdata, list):
            for fi in vdata:
                qp = fi.get("qosFlowLevelQosParameters", {})
                qc = qp.get("qosCharacteristics", (None, {}))
                five_qi = qc[1].get("fiveQI") if isinstance(qc, tuple) and qc[0] == "nonDynamic5QI" and isinstance(qc[1], dict) else None
                gbr = qp.get("gBR-QosInformation")
                entry: Dict[str, Any] = {
                    "qfi": fi.get("qosFlowIdentifier"),
                    "five_qi": five_qi,
                }
                if isinstance(gbr, dict):
                    entry["gbr_dl_bps"] = gbr.get("guaranteedFlowBitRateDL")
                    entry["gbr_ul_bps"] = gbr.get("guaranteedFlowBitRateUL")
                    entry["mbr_dl_bps"] = gbr.get("maximumFlowBitRateDL")
                    entry["mbr_ul_bps"] = gbr.get("maximumFlowBitRateUL")
                add_or_modify_flows.append(entry)
        elif iid == C.id_QosFlowToReleaseList.get_val() and isinstance(vdata, list):
            for rf in vdata:
                release_flows.append({
                    "qfi": rf.get("qosFlowIdentifier"),
                    "cause": rf.get("cause"),
                })

    return {
        "ambr": ambr,
        "add_or_modify_flows": add_or_modify_flows,
        "release_flows": release_flows,
    }


def encode_pdu_session_resource_modify_response_transfer(
    added_qfis: Optional[List[int]] = None,
    failed_flows: Optional[List[Dict[str, Any]]] = None,
    dl_teid: Optional[int] = None,
    gnb_ip: Optional[str] = None,
) -> bytes:
    """Encode PDUSessionResourceModifyResponseTransfer APER bytes."""
    val: Dict[str, Any] = {}
    if dl_teid is not None and gnb_ip is not None:
        val["dL-NGU-UP-TNLInformation"] = (
            "gTPTunnel",
            {"transportLayerAddress": (int.from_bytes(socket.inet_aton(gnb_ip), "big"), 32), "gTP-TEID": dl_teid.to_bytes(4, "big")},
        )
    if added_qfis:
        val["qosFlowAddOrModifyResponseList"] = [{"qosFlowIdentifier": int(q)} for q in added_qfis]
    if failed_flows:
        val["qosFlowFailedToAddOrModifyList"] = [
            {
                "qosFlowIdentifier": int(ff.get("qfi", 2)),
                "cause": ff.get("cause", ("radioNetwork", "ims-voice-eps-fallback-or-rat-fallback-triggered")),
            }
            for ff in failed_flows
        ]
    with _ASN1_LOCK:
        transfer = NGAP.NGAP_IEs.PDUSessionResourceModifyResponseTransfer
        transfer.set_val(val)
        return transfer.to_aper()


def decode_pdu_session_resource_modify_response_transfer(raw_bytes: Any) -> Dict[str, Any]:
    """Decode PDUSessionResourceModifyResponseTransfer APER bytes or pycrate tuple."""
    if not raw_bytes:
        return {"added_qfis": [], "failed_flows": []}
    if isinstance(raw_bytes, tuple) and len(raw_bytes) >= 2 and isinstance(raw_bytes[1], dict):
        val = raw_bytes[1]
    elif isinstance(raw_bytes, dict):
        val = raw_bytes
    else:
        with _ASN1_LOCK:
            transfer = NGAP.NGAP_IEs.PDUSessionResourceModifyResponseTransfer
            transfer.from_aper(raw_bytes)
            val = transfer.get_val()

    added_qfis = [
        item.get("qosFlowIdentifier")
        for item in val.get("qosFlowAddOrModifyResponseList", [])
        if "qosFlowIdentifier" in item
    ]
    failed_flows = [
        {"qfi": item.get("qosFlowIdentifier"), "cause": item.get("cause")}
        for item in val.get("qosFlowFailedToAddOrModifyList", [])
    ]
    return {"added_qfis": added_qfis, "failed_flows": failed_flows}


def encode_pdu_session_resource_modify_request(
    amf_ue_ngap_id: int,
    ran_ue_ngap_id: int,
    pdu_session_id: int,
    transfer_bytes: Optional[bytes] = None,
    nas_pdu: Optional[bytes] = None,
) -> bytes:
    """Encode NGAP PDUSessionResourceModifyRequest APER bytes (TS 38.413 §9.2.1.5)."""
    if transfer_bytes is None:
        transfer_bytes = encode_pdu_session_resource_modify_request_transfer()

    item: Dict[str, Any] = {
        "pDUSessionID": pdu_session_id,
        "pDUSessionResourceModifyRequestTransfer": transfer_bytes,
    }
    if nas_pdu:
        item["nAS-PDU"] = nas_pdu

    protocol_ies = [
        {
            "id": C.id_AMF_UE_NGAP_ID.get_val(),
            "criticality": "reject",
            "value": ("AMF-UE-NGAP-ID", amf_ue_ngap_id),
        },
        {
            "id": C.id_RAN_UE_NGAP_ID.get_val(),
            "criticality": "reject",
            "value": ("RAN-UE-NGAP-ID", ran_ue_ngap_id),
        },
        {
            "id": C.id_PDUSessionResourceModifyListModReq.get_val(),
            "criticality": "reject",
            "value": ("PDUSessionResourceModifyListModReq", [item]),
        },
    ]

    pdu_dict = (
        "initiatingMessage",
        {
            "procedureCode": C.id_PDUSessionResourceModify.get_val(),
            "criticality": "reject",
            "value": (
                "PDUSessionResourceModifyRequest",
                {"protocolIEs": protocol_ies},
            ),
        },
    )

    with _ASN1_LOCK:
        PDU_DESC.set_val(pdu_dict)
        return PDU_DESC.to_aper()


def decode_pdu_session_resource_modify_request(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode NGAP PDUSessionResourceModifyRequest APER bytes."""
    with _ASN1_LOCK:
        PDU_DESC.from_aper(raw_bytes)
        val = PDU_DESC.get_val()

    msg_type, msg_val = val
    if msg_type != "initiatingMessage":
        raise ValueError(f"Expected initiatingMessage, got {msg_type}")

    ies = msg_val["value"][1].get("protocolIEs", [])
    amf_id = 0
    ran_id = 0
    sessions = []

    for item in ies:
        iid = item.get("id")
        val_tuple = item.get("value", ())
        if not val_tuple:
            continue
        vname, vdata = val_tuple
        if iid == C.id_AMF_UE_NGAP_ID.get_val():
            amf_id = vdata
        elif iid == C.id_RAN_UE_NGAP_ID.get_val():
            ran_id = vdata
        elif iid == C.id_PDUSessionResourceModifyListModReq.get_val():
            for s in vdata:
                sessions.append({
                    "pdu_session_id": s.get("pDUSessionID"),
                    "transfer": s.get("pDUSessionResourceModifyRequestTransfer"),
                    "nas_pdu": s.get("nAS-PDU"),
                })

    return {
        "procedure_code": msg_val.get("procedureCode"),
        "amf_ue_ngap_id": amf_id,
        "ran_ue_ngap_id": ran_id,
        "sessions": sessions,
    }


def encode_pdu_session_resource_modify_response(
    amf_ue_ngap_id: int,
    ran_ue_ngap_id: int,
    pdu_session_id: int,
    transfer_bytes: Optional[bytes] = None,
) -> bytes:
    """Encode NGAP PDUSessionResourceModifyResponse APER bytes (TS 38.413 §9.2.1.6)."""
    if transfer_bytes is None:
        transfer_bytes = encode_pdu_session_resource_modify_response_transfer()

    item = {
        "pDUSessionID": pdu_session_id,
        "pDUSessionResourceModifyResponseTransfer": transfer_bytes,
    }

    protocol_ies = [
        {
            "id": C.id_AMF_UE_NGAP_ID.get_val(),
            "criticality": "ignore",
            "value": ("AMF-UE-NGAP-ID", amf_ue_ngap_id),
        },
        {
            "id": C.id_RAN_UE_NGAP_ID.get_val(),
            "criticality": "ignore",
            "value": ("RAN-UE-NGAP-ID", ran_ue_ngap_id),
        },
        {
            "id": C.id_PDUSessionResourceModifyListModRes.get_val(),
            "criticality": "ignore",
            "value": ("PDUSessionResourceModifyListModRes", [item]),
        },
    ]

    pdu_dict = (
        "successfulOutcome",
        {
            "procedureCode": C.id_PDUSessionResourceModify.get_val(),
            "criticality": "reject",
            "value": (
                "PDUSessionResourceModifyResponse",
                {"protocolIEs": protocol_ies},
            ),
        },
    )

    with _ASN1_LOCK:
        PDU_DESC.set_val(pdu_dict)
        return PDU_DESC.to_aper()


def decode_pdu_session_resource_modify_response(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode NGAP PDUSessionResourceModifyResponse APER bytes."""
    with _ASN1_LOCK:
        PDU_DESC.from_aper(raw_bytes)
        val = PDU_DESC.get_val()

    msg_type, msg_val = val
    if msg_type != "successfulOutcome":
        raise ValueError(f"Expected successfulOutcome, got {msg_type}")

    ies = msg_val["value"][1].get("protocolIEs", [])
    amf_id = 0
    ran_id = 0
    sessions = []

    for item in ies:
        iid = item.get("id")
        val_tuple = item.get("value", ())
        if not val_tuple:
            continue
        vname, vdata = val_tuple
        if iid == C.id_AMF_UE_NGAP_ID.get_val():
            amf_id = vdata
        elif iid == C.id_RAN_UE_NGAP_ID.get_val():
            ran_id = vdata
        elif iid == C.id_PDUSessionResourceModifyListModRes.get_val():
            for s in vdata:
                sessions.append({
                    "pdu_session_id": s.get("pDUSessionID"),
                    "transfer": s.get("pDUSessionResourceModifyResponseTransfer"),
                })

    return {
        "procedure_code": msg_val.get("procedureCode"),
        "amf_ue_ngap_id": amf_id,
        "ran_ue_ngap_id": ran_id,
        "sessions": sessions,
    }


def encode_ue_context_release_request(
    amf_ue_ngap_id: int,
    ran_ue_ngap_id: int,
    cause: Tuple[str, str] = ("radioNetwork", "user-inactivity"),
) -> bytes:
    """Encode UEContextReleaseRequest (TS 38.413 §9.2.3.1, procedureCode 42) to APER bytes."""
    if not (0 <= amf_ue_ngap_id < (1 << 40)):
        raise ValueError(f"AMF-UE-NGAP-ID out of range: {amf_ue_ngap_id}")
    if not (0 <= ran_ue_ngap_id < (1 << 32)):
        raise ValueError(f"RAN-UE-NGAP-ID out of range: {ran_ue_ngap_id}")

    ies = [
        {
            "id": C.id_AMF_UE_NGAP_ID.get_val(),
            "criticality": "ignore",
            "value": ("AMF-UE-NGAP-ID", amf_ue_ngap_id),
        },
        {
            "id": C.id_RAN_UE_NGAP_ID.get_val(),
            "criticality": "ignore",
            "value": ("RAN-UE-NGAP-ID", ran_ue_ngap_id),
        },
        {
            "id": C.id_Cause.get_val(),
            "criticality": "ignore",
            "value": ("Cause", cause),
        },
    ]
    val = (
        "initiatingMessage",
        {
            "procedureCode": C.id_UEContextReleaseRequest.get_val(),
            "criticality": "ignore",
            "value": (
                "UEContextReleaseRequest",
                {"protocolIEs": ies},
            ),
        },
    )
    with _ASN1_LOCK:
        PDU_DESC.set_val(val)
        return PDU_DESC.to_aper()


def encode_ue_context_release_command(
    amf_ue_ngap_id: int,
    ran_ue_ngap_id: int,
    cause: Tuple[str, str] = ("radioNetwork", "user-inactivity"),
) -> bytes:
    """Encode UEContextReleaseCommand (TS 38.413 §9.2.3.2, procedureCode 41) to APER bytes."""
    if not (0 <= amf_ue_ngap_id < (1 << 40)):
        raise ValueError(f"AMF-UE-NGAP-ID out of range: {amf_ue_ngap_id}")
    if not (0 <= ran_ue_ngap_id < (1 << 32)):
        raise ValueError(f"RAN-UE-NGAP-ID out of range: {ran_ue_ngap_id}")

    pair = {
        "aMF-UE-NGAP-ID": amf_ue_ngap_id,
        "rAN-UE-NGAP-ID": ran_ue_ngap_id,
    }
    ies = [
        {
            "id": C.id_UE_NGAP_IDs.get_val(),
            "criticality": "reject",
            "value": ("UE-NGAP-IDs", ("uE-NGAP-ID-pair", pair)),
        },
        {
            "id": C.id_Cause.get_val(),
            "criticality": "ignore",
            "value": ("Cause", cause),
        },
    ]
    val = (
        "initiatingMessage",
        {
            "procedureCode": C.id_UEContextRelease.get_val(),
            "criticality": "reject",
            "value": (
                "UEContextReleaseCommand",
                {"protocolIEs": ies},
            ),
        },
    )
    with _ASN1_LOCK:
        PDU_DESC.set_val(val)
        return PDU_DESC.to_aper()


def encode_ue_context_release_complete(
    amf_ue_ngap_id: int,
    ran_ue_ngap_id: int,
) -> bytes:
    """Encode UEContextReleaseComplete (TS 38.413 §9.2.3.3, procedureCode 41) to APER bytes."""
    if not (0 <= amf_ue_ngap_id < (1 << 40)):
        raise ValueError(f"AMF-UE-NGAP-ID out of range: {amf_ue_ngap_id}")
    if not (0 <= ran_ue_ngap_id < (1 << 32)):
        raise ValueError(f"RAN-UE-NGAP-ID out of range: {ran_ue_ngap_id}")

    ies = [
        {
            "id": C.id_AMF_UE_NGAP_ID.get_val(),
            "criticality": "ignore",
            "value": ("AMF-UE-NGAP-ID", amf_ue_ngap_id),
        },
        {
            "id": C.id_RAN_UE_NGAP_ID.get_val(),
            "criticality": "ignore",
            "value": ("RAN-UE-NGAP-ID", ran_ue_ngap_id),
        },
    ]
    val = (
        "successfulOutcome",
        {
            "procedureCode": C.id_UEContextRelease.get_val(),
            "criticality": "reject",
            "value": (
                "UEContextReleaseComplete",
                {"protocolIEs": ies},
            ),
        },
    )
    with _ASN1_LOCK:
        PDU_DESC.set_val(val)
        return PDU_DESC.to_aper()



def encode_paging(
    ue_paging_identity: Any,
    tai_list: Optional[List[Dict[str, Any]]] = None,
    paging_drx: Optional[str] = None,
) -> bytes:
    """Encode NGAP Paging message (TS 38.413 §9.2.4.1, procedureCode 24) to APER bytes.

    Args:
        ue_paging_identity: 48-bit integer 5G-S-TMSI or dict with set_id, pointer, tmsi.
        tai_list: Optional list of TAI dicts [{'plmn': '00101', 'tac': 1}].
        paging_drx: Optional PagingDRX enum string.
    """
    if isinstance(ue_paging_identity, int):
        set_id = (ue_paging_identity >> 38) & 0x3FF
        pointer = (ue_paging_identity >> 32) & 0x3F
        tmsi_b = (ue_paging_identity & 0xFFFFFFFF).to_bytes(4, "big")
    elif isinstance(ue_paging_identity, dict):
        set_id = ue_paging_identity.get("set_id", 1)
        pointer = ue_paging_identity.get("pointer", 0)
        tmsi = ue_paging_identity.get("tmsi", 1)
        tmsi_b = tmsi.to_bytes(4, "big") if isinstance(tmsi, int) else bytes(tmsi)
    else:
        set_id = 1
        pointer = 0
        tmsi_b = b"\x00\x00\x00\x01"

    ies = [
        {
            "id": C.id_UEPagingIdentity.get_val(),
            "criticality": "ignore",
            "value": (
                "UEPagingIdentity",
                (
                    "fiveG-S-TMSI",
                    {
                        "aMFSetID": (set_id, 10),
                        "aMFPointer": (pointer, 6),
                        "fiveG-TMSI": tmsi_b,
                    },
                ),
            ),
        }
    ]

    if tai_list:
        items = []
        for t in tai_list:
            plmn_str = str(t.get("plmn", "00101"))
            mcc = plmn_str[:3]
            mnc = plmn_str[3:]
            plmn_b = plmn_to_bytes(mcc, mnc)
            tac = t.get("tac", 1)
            tac_b = tac.to_bytes(3, "big") if isinstance(tac, int) else bytes.fromhex(str(tac))
            items.append({"tAI": {"pLMNIdentity": plmn_b, "tAC": tac_b}})
        ies.append({
            "id": C.id_TAIListForPaging.get_val(),
            "criticality": "ignore",
            "value": ("TAIListForPaging", items),
        })

    val = (
        "initiatingMessage",
        {
            "procedureCode": C.id_Paging.get_val(),
            "criticality": "ignore",
            "value": (
                "Paging",
                {"protocolIEs": ies},
            ),
        },
    )
    with _ASN1_LOCK:
        PDU_DESC.set_val(val)
        return PDU_DESC.to_aper()


def encode_path_switch_request(
    ran_ue_ngap_id: int,
    amf_ue_ngap_id: int,
    pdu_sessions: List[Dict[str, Any]],
    mcc: str = "001",
    mnc: str = "01",
    target_pci: int = 102,
    tac: bytes = b"\x00\x00\x01",
) -> bytes:
    """Encode NGAP PathSwitchRequest (TS 38.413 §9.1.5.1)."""
    plmn_b = plmn_to_bytes(mcc, mnc)
    
    switched_dl_items = []
    for s in pdu_sessions:
        pdu_id = s.get("pdu_session_id", 1)
        dl_ip = s.get("target_dl_ip", "127.0.0.3")
        dl_teid = s.get("target_dl_teid", b"\x00\x00\x00\x02")
        dl_ip_bytes = socket.inet_aton(dl_ip) if isinstance(dl_ip, str) else bytes(dl_ip)
        
        transfer = NGAP.NGAP_IEs.PathSwitchRequestTransfer
        transfer.set_val({
            "dL-NGU-UP-TNLInformation": (
                "gTPTunnel",
                {
                    "transportLayerAddress": (int.from_bytes(dl_ip_bytes, "big"), 32),
                    "gTP-TEID": dl_teid,
                },
            ),
            "qosFlowAcceptedList": [{"qosFlowIdentifier": s.get("qfi", 1)}],
        })
        transfer_bytes = transfer.to_aper()
        switched_dl_items.append({
            "pDUSessionID": pdu_id,
            "pathSwitchRequestTransfer": transfer_bytes,
        })

    ies = [
        {
            "id": C.id_RAN_UE_NGAP_ID.get_val(),
            "criticality": "reject",
            "value": ("RAN-UE-NGAP-ID", ran_ue_ngap_id),
        },
        {
            "id": C.id_AMF_UE_NGAP_ID.get_val(),
            "criticality": "reject",
            "value": ("AMF-UE-NGAP-ID", amf_ue_ngap_id),
        },
        {
            "id": C.id_UserLocationInformation.get_val(),
            "criticality": "ignore",
            "value": (
                "UserLocationInformation",
                (
                    "userLocationInformationNR",
                    {
                        "nR-CGI": {
                            "pLMNIdentity": plmn_b,
                            "nRCellIdentity": (target_pci, 36),
                        },
                        "tAI": {
                            "pLMNIdentity": plmn_b,
                            "tAC": tac,
                        },
                    },
                ),
            ),
        },
        {
            "id": C.id_UESecurityCapabilities.get_val(),
            "criticality": "ignore",
            "value": (
                "UESecurityCapabilities",
                {
                    "nRencryptionAlgorithms": (0b1110000000000000, 16),
                    "nRintegrityProtectionAlgorithms": (0b1110000000000000, 16),
                    "eUTRAencryptionAlgorithms": (0b1110000000000000, 16),
                    "eUTRAintegrityProtectionAlgorithms": (0b1110000000000000, 16),
                },
            ),
        },
        {
            "id": C.id_PDUSessionResourceToBeSwitchedDLList.get_val(),
            "criticality": "reject",
            "value": ("PDUSessionResourceToBeSwitchedDLList", switched_dl_items),
        },
    ]

    val = (
        "initiatingMessage",
        {
            "procedureCode": C.id_PathSwitchRequest.get_val(),
            "criticality": "reject",
            "value": ("PathSwitchRequest", {"protocolIEs": ies}),
        },
    )

    with _ASN1_LOCK:
        PDU_DESC.set_val(val)
        return PDU_DESC.to_aper()


def decode_path_switch_request(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode NGAP PathSwitchRequest APER bytes."""
    with _ASN1_LOCK:
        PDU_DESC.from_aper(raw_bytes)
        val = PDU_DESC.get_val()

    body = val[1]
    ies = body["value"][1].get("protocolIEs", [])
    res: Dict[str, Any] = {
        "msg_name": "PathSwitchRequest",
        "procedure_code": body.get("procedureCode"),
    }

    for ie in ies:
        iid = ie.get("id")
        val_tuple = ie.get("value", ())
        if not val_tuple:
            continue
        vdata = val_tuple[1]

        if iid == C.id_RAN_UE_NGAP_ID.get_val():
            res["ran_ue_ngap_id"] = int.from_bytes(vdata, "big") if isinstance(vdata, (bytes, bytearray)) else vdata
        elif iid == C.id_AMF_UE_NGAP_ID.get_val():
            res["amf_ue_ngap_id"] = int.from_bytes(vdata, "big") if isinstance(vdata, (bytes, bytearray)) else vdata
        elif iid == C.id_PDUSessionResourceToBeSwitchedDLList.get_val():
            sessions = []
            for item in vdata:
                pdu_id = item.get("pDUSessionID")
                if isinstance(pdu_id, (bytes, bytearray)):
                    pdu_id = int.from_bytes(pdu_id, "big")
                elif pdu_id is not None:
                    try:
                        pdu_id = int(pdu_id)
                    except Exception:
                        pdu_id = 1
                trans_raw = item.get("pathSwitchRequestTransfer")
                target_dl_ip = ""
                target_dl_teid = b""
                if trans_raw:
                    if isinstance(trans_raw, tuple) and len(trans_raw) == 2:
                        tval = trans_raw[1]
                    elif isinstance(trans_raw, (bytes, bytearray)):
                        transfer = NGAP.NGAP_IEs.PathSwitchRequestTransfer
                        transfer.from_aper(trans_raw)
                        tval = transfer.get_val()
                    else:
                        tval = {}
                    tnl = tval.get("dL-NGU-UP-TNLInformation", (None, {}))[1]
                    t_addr = tnl.get("transportLayerAddress", (0, 32))[0]
                    target_dl_ip = socket.inet_ntoa(t_addr.to_bytes(4, "big"))
                    target_dl_teid = tnl.get("gTP-TEID", b"")
                sessions.append({
                    "pdu_session_id": pdu_id,
                    "target_dl_ip": target_dl_ip,
                    "target_dl_teid": target_dl_teid,
                })
            res["pdu_sessions"] = sessions

    return res


def encode_path_switch_request_ack(
    amf_ue_ngap_id: int,
    ran_ue_ngap_id: int,
    pdu_sessions_switched: List[Dict[str, Any]],
    ncc: int = 0,
    nh_key: bytes = b"\x00" * 32,
    sst: int = 1,
) -> bytes:
    """Encode NGAP PathSwitchRequestAcknowledge (TS 38.413 §9.1.5.2)."""
    if isinstance(amf_ue_ngap_id, (bytes, bytearray)):
        amf_ue_ngap_id = int.from_bytes(amf_ue_ngap_id, "big")
    if isinstance(ran_ue_ngap_id, (bytes, bytearray)):
        ran_ue_ngap_id = int.from_bytes(ran_ue_ngap_id, "big")
    switched_items = []
    for s in pdu_sessions_switched:
        pdu_id = s.get("pdu_session_id", 1)
        upf_ip = s.get("upf_ip", "127.0.0.10")
        upf_teid = s.get("upf_teid", b"\x00\x00\x00\x01")
        upf_ip_bytes = socket.inet_aton(upf_ip) if isinstance(upf_ip, str) else bytes(upf_ip)

        transfer = NGAP.NGAP_IEs.PathSwitchRequestAcknowledgeTransfer
        transfer.set_val({
            "uL-NGU-UP-TNLInformation": (
                "gTPTunnel",
                {
                    "transportLayerAddress": (int.from_bytes(upf_ip_bytes, "big"), 32),
                    "gTP-TEID": upf_teid,
                },
            ),
            "securityIndication": {
                "integrityProtectionIndication": "not-needed",
                "confidentialityProtectionIndication": "not-needed",
            },
        })
        switched_items.append({
            "pDUSessionID": pdu_id,
            "pathSwitchRequestAcknowledgeTransfer": transfer.to_aper(),
        })

    nh_int = int.from_bytes(nh_key, "big") if isinstance(nh_key, bytes) else nh_key

    ies = [
        {
            "id": C.id_AMF_UE_NGAP_ID.get_val(),
            "criticality": "ignore",
            "value": ("AMF-UE-NGAP-ID", amf_ue_ngap_id),
        },
        {
            "id": C.id_RAN_UE_NGAP_ID.get_val(),
            "criticality": "ignore",
            "value": ("RAN-UE-NGAP-ID", ran_ue_ngap_id),
        },
        {
            "id": C.id_SecurityContext.get_val(),
            "criticality": "reject",
            "value": (
                "SecurityContext",
                {
                    "nextHopChainingCount": ncc,
                    "nextHopNH": (nh_int, 256),
                },
            ),
        },
        {
            "id": C.id_PDUSessionResourceSwitchedList.get_val(),
            "criticality": "ignore",
            "value": ("PDUSessionResourceSwitchedList", switched_items),
        },
        {
            "id": C.id_AllowedNSSAI.get_val(),
            "criticality": "reject",
            "value": (
                "AllowedNSSAI",
                [{"s-NSSAI": {"sST": bytes([sst & 0xFF])}}],
            ),
        },
    ]

    val = (
        "successfulOutcome",
        {
            "procedureCode": C.id_PathSwitchRequest.get_val(),
            "criticality": "reject",
            "value": ("PathSwitchRequestAcknowledge", {"protocolIEs": ies}),
        },
    )

    with _ASN1_LOCK:
        PDU_DESC.set_val(val)
        return PDU_DESC.to_aper()


def decode_path_switch_request_ack(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode NGAP PathSwitchRequestAcknowledge APER bytes."""
    with _ASN1_LOCK:
        PDU_DESC.from_aper(raw_bytes)
        val = PDU_DESC.get_val()

    body = val[1]
    ies = body["value"][1].get("protocolIEs", [])
    res: Dict[str, Any] = {
        "msg_name": "PathSwitchRequestAcknowledge",
        "procedure_code": body.get("procedureCode"),
    }

    for ie in ies:
        iid = ie.get("id")
        val_tuple = ie.get("value", ())
        if not val_tuple:
            continue
        vdata = val_tuple[1]

        if iid == C.id_AMF_UE_NGAP_ID.get_val():
            res["amf_ue_ngap_id"] = vdata
        elif iid == C.id_RAN_UE_NGAP_ID.get_val():
            res["ran_ue_ngap_id"] = vdata
        elif iid == C.id_SecurityContext.get_val():
            res["security_context"] = vdata
        elif iid == C.id_PDUSessionResourceSwitchedList.get_val():
            sessions = []
            for item in vdata:
                pdu_id = item.get("pDUSessionID")
                trans_raw = item.get("pathSwitchRequestAcknowledgeTransfer")
                upf_ip = ""
                upf_teid = b""
                if trans_raw:
                    if isinstance(trans_raw, tuple) and len(trans_raw) == 2:
                        tval = trans_raw[1]
                    elif isinstance(trans_raw, (bytes, bytearray)):
                        transfer = NGAP.NGAP_IEs.PathSwitchRequestAcknowledgeTransfer
                        transfer.from_aper(trans_raw)
                        tval = transfer.get_val()
                    else:
                        tval = {}
                    tnl = tval.get("uL-NGU-UP-TNLInformation", (None, {}))[1]
                    t_addr = tnl.get("transportLayerAddress", (0, 32))[0]
                    upf_ip = socket.inet_ntoa(t_addr.to_bytes(4, "big"))
                    upf_teid = tnl.get("gTP-TEID", b"")
                sessions.append({
                    "pdu_session_id": pdu_id,
                    "upf_ip": upf_ip,
                    "upf_teid": upf_teid,
                })
            res["pdu_sessions_switched"] = sessions

    return res


def build_source_to_target_container(
    rrc_container: bytes = b"\x00",
    target_pci: int = 102,
    mcc: str = "001",
    mnc: str = "01",
) -> bytes:
    if isinstance(rrc_container, int) and isinstance(target_pci, (bytes, bytearray)):
        rrc_container, target_pci = target_pci, rrc_container
    elif isinstance(rrc_container, int):
        target_pci = rrc_container
        rrc_container = b"\x00"
    """Encode SourceNGRANNode-ToTargetNGRANNode-TransparentContainer (TS 38.413 §9.3.1.27)."""
    if not rrc_container or rrc_container == b"\x00":
        try:
            from pycrate_asn1dir import RRCNR
            IN = RRCNR.NR_InterNodeDefinitions
            hpi = IN.HandoverPreparationInformation
            hpi.set_val({'criticalExtensions': ('c1', ('handoverPreparationInformation', {'ue-CapabilityRAT-List': []}))})
            rrc_container = hpi.to_aper()
        except Exception:
            rrc_container = b"\x00\x00"
    plmn_b = plmn_to_bytes(mcc, mnc)
    container = NGAP.NGAP_IEs.SourceNGRANNode_ToTargetNGRANNode_TransparentContainer
    container.set_val({
        "rRCContainer": rrc_container,
        "targetCell-ID": (
            "nR-CGI",
            {
                "pLMNIdentity": plmn_b,
                "nRCellIdentity": (target_pci, 36),
            },
        ),
        "uEHistoryInformation": [
            {
                "lastVisitedCellInformation": (
                    "nGRANCell",
                    {
                        "globalCellID": (
                            "nR-CGI",
                            {
                                "pLMNIdentity": plmn_b,
                                "nRCellIdentity": (101, 36),
                            },
                        ),
                        "cellType": {"cellSize": "verysmall"},
                        "timeUEStayedInCell": 10,
                    },
                ),
            }
        ],
    })
    return container.to_aper()


def build_target_to_source_container(rrc_container: bytes = b"\x00") -> bytes:
    """Encode TargetNGRANNode-ToSourceNGRANNode-TransparentContainer (TS 38.413 §9.3.1.28)."""
    if not rrc_container or rrc_container == b"\x00":
        rrc_container = b"\x00\x01\x00"
    else:
        try:
            from pycrate_asn1dir import RRCNR
            IN = RRCNR.NR_InterNodeDefinitions
            hc_chk = IN.HandoverCommand
            hc_chk.from_aper(rrc_container)
            val = hc_chk.get_val()
            if val.get('criticalExtensions', ())[1][0] != 'handoverCommand':
                raise ValueError("Not handoverCommand")
        except Exception:
            try:
                from pycrate_asn1dir import RRCNR
                IN = RRCNR.NR_InterNodeDefinitions
                hc = IN.HandoverCommand
                hc.set_val({'criticalExtensions': ('c1', ('handoverCommand', {'handoverCommandMessage': rrc_container}))})
                rrc_container = hc.to_aper()
            except Exception:
                pass
    container = NGAP.NGAP_IEs.TargetNGRANNode_ToSourceNGRANNode_TransparentContainer
    container.set_val({
        "rRCContainer": rrc_container,
    })
    return container.to_aper()


def build_pdu_session_setup_req_transfer(
    upf_ip: str = "127.0.0.10",
    upf_teid: bytes = b"\x00\x00\x00\x01",
) -> bytes:
    """Encode PDUSessionResourceSetupRequestTransfer (TS 38.413 §9.3.4.1)."""
    upf_ip_bytes = socket.inet_aton(upf_ip) if isinstance(upf_ip, str) else bytes(upf_ip)
    transfer = NGAP.NGAP_IEs.PDUSessionResourceSetupRequestTransfer
    ies = [
        {
            "id": 134,  # id_PDUSessionType
            "criticality": "reject",
            "value": ("PDUSessionType", "ipv4"),
        },
        {
            "id": 136,  # id_QosFlowSetupRequestList
            "criticality": "reject",
            "value": (
                "QosFlowSetupRequestList",
                [
                    {
                        "qosFlowIdentifier": 1,
                        "qosFlowLevelQosParameters": {
                            "qosCharacteristics": (
                                "nonDynamic5QI",
                                {"fiveQI": 9},
                            ),
                            "allocationAndRetentionPriority": {
                                "priorityLevelARP": 1,
                                "pre-emptionCapability": "shall-not-trigger-pre-emption",
                                "pre-emptionVulnerability": "not-pre-emptable",
                            },
                        },
                    }
                ],
            ),
        },
        {
            "id": 139,  # id_UL_NGU_UP_TNLInformation
            "criticality": "reject",
            "value": (
                "UPTransportLayerInformation",
                (
                    "gTPTunnel",
                    {
                        "transportLayerAddress": (int.from_bytes(upf_ip_bytes, "big"), 32),
                        "gTP-TEID": upf_teid,
                    },
                ),
            ),
        },
    ]
    transfer.set_val({"protocolIEs": ies})
    return transfer.to_aper()


def encode_handover_required(
    amf_ue_ngap_id: int,
    ran_ue_ngap_id: int,
    target_pci: int = 102,
    mcc: str = "001",
    mnc: str = "01",
    tac: bytes = b"\x00\x00\x01",
    source_to_target_container: Optional[bytes] = None,
    pdu_session_id: int = 1,
    handover_type: str = "intra5gs",
) -> bytes:
    """Encode NGAP HandoverRequired (TS 38.413 §9.1.5.6)."""
    plmn_b = plmn_to_bytes(mcc, mnc)
    if source_to_target_container is None:
        if handover_type == "fivegs-to-eps":
            from emu5g.epc.s1ap import build_source_to_target_container as build_s1_container
            source_to_target_container = build_s1_container(target_cell_id=target_pci, mcc=mcc, mnc=mnc)
        else:
            source_to_target_container = build_source_to_target_container(target_pci=target_pci, mcc=mcc, mnc=mnc)

    transfer = NGAP.NGAP_IEs.HandoverRequiredTransfer
    transfer.set_val({})
    transfer_bytes = transfer.to_aper()

    if handover_type == "fivegs-to-eps":
        eps_tac = tac[:2] if len(tac) >= 2 else (tac + b"\x00" * 2)[:2]
        target_id_val = (
            "TargetID",
            (
                "targeteNB-ID",
                {
                    "globalENB-ID": {
                        "pLMNIdentity": plmn_b,
                        "ngENB-ID": ("macroNgENB-ID", (target_pci, 20)),
                    },
                    "selected-EPS-TAI": {
                        "pLMNIdentity": plmn_b,
                        "ePS-TAC": eps_tac,
                    },
                },
            ),
        )
    else:
        target_id_val = (
            "TargetID",
            (
                "targetRANNodeID",
                {
                    "globalRANNodeID": (
                        "globalGNB-ID",
                        {
                            "pLMNIdentity": plmn_b,
                            "gNB-ID": ("gNB-ID", (target_pci, 32)),
                        },
                    ),
                    "selectedTAI": {
                        "pLMNIdentity": plmn_b,
                        "tAC": tac,
                    },
                },
            ),
        )

    ies = [
        {"id": C.id_AMF_UE_NGAP_ID.get_val(), "criticality": "reject", "value": ("AMF-UE-NGAP-ID", amf_ue_ngap_id)},
        {"id": C.id_RAN_UE_NGAP_ID.get_val(), "criticality": "reject", "value": ("RAN-UE-NGAP-ID", ran_ue_ngap_id)},
        {"id": C.id_HandoverType.get_val(), "criticality": "reject", "value": ("HandoverType", handover_type)},
        {"id": C.id_Cause.get_val(), "criticality": "ignore", "value": ("Cause", ("radioNetwork", "handover-desirable-for-radio-reason"))},
        {
            "id": C.id_TargetID.get_val(),
            "criticality": "reject",
            "value": target_id_val,
        },
        {
            "id": 61,  # id_PDUSessionResourceListHORqd
            "criticality": "reject",
            "value": (
                "PDUSessionResourceListHORqd",
                [
                    {
                        "pDUSessionID": pdu_session_id,
                        "handoverRequiredTransfer": transfer_bytes,
                    }
                ],
            ),
        },
        {
            "id": C.id_SourceToTarget_TransparentContainer.get_val(),
            "criticality": "reject",
            "value": ("SourceToTarget-TransparentContainer", source_to_target_container),
        },
    ]

    val = (
        "initiatingMessage",
        {
            "procedureCode": C.id_HandoverPreparation.get_val(),
            "criticality": "reject",
            "value": ("HandoverRequired", {"protocolIEs": ies}),
        },
    )

    with _ASN1_LOCK:
        PDU_DESC.set_val(val)
        return PDU_DESC.to_aper()


def decode_handover_required(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode NGAP HandoverRequired APER bytes."""
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 1024 * 1024:
        raise ValueError(f"NGAP PDU exceeds maximum size limit (1MB): {len(raw_bytes)}")
    try:
        with _ASN1_LOCK:
            PDU_DESC.from_aper(raw_bytes)
            val = PDU_DESC.get_val()
    except Exception as e:
        raise ValueError(f"Malformed HandoverRequired PDU: {e}") from e
    body = val[1]
    ies = body["value"][1].get("protocolIEs", [])
    res: Dict[str, Any] = {"msg_name": "HandoverRequired", "procedure_code": body.get("procedureCode")}
    for ie in ies:
        iid = ie.get("id")
        val_tuple = ie.get("value", ())
        if not val_tuple:
            continue
        vdata = val_tuple[1]
        if iid == C.id_AMF_UE_NGAP_ID.get_val():
            res["amf_ue_ngap_id"] = int.from_bytes(vdata, "big") if isinstance(vdata, (bytes, bytearray)) else vdata
        elif iid == C.id_RAN_UE_NGAP_ID.get_val():
            res["ran_ue_ngap_id"] = int.from_bytes(vdata, "big") if isinstance(vdata, (bytes, bytearray)) else vdata
        elif iid == C.id_HandoverType.get_val():
            res["handover_type"] = vdata
        elif iid == C.id_Cause.get_val():
            res["cause"] = vdata
        elif iid == C.id_TargetID.get_val():
            choice_name = vdata[0] if isinstance(vdata, (tuple, list)) and len(vdata) >= 1 else None
            choice_val = vdata[1] if isinstance(vdata, (tuple, list)) and len(vdata) >= 2 else {}
            if choice_name == "targetRANNodeID":
                gnb_id_tuple = choice_val.get("globalRANNodeID", (None, {}))[1].get("gNB-ID", (None, (0, 32)))[1]
                res["target_pci"] = gnb_id_tuple[0]
                res["target_type"] = "ran"
            elif choice_name == "targeteNB-ID":
                enb_tuple = choice_val.get("globalENB-ID", {}).get("ngENB-ID", (None, (0, 20)))[1]
                res["target_pci"] = enb_tuple[0] if isinstance(enb_tuple, tuple) else enb_tuple
                res["target_type"] = "enb"
            else:
                res["target_pci"] = 0
        elif iid == C.id_SourceToTarget_TransparentContainer.get_val():
            res["source_to_target_container"] = vdata
    return res


def encode_handover_request(
    amf_ue_ngap_id: int,
    ncc: int = 1,
    nh: bytes = b"\x00" * 32,
    target_pci: int = 102,
    source_to_target_container: Optional[bytes] = None,
    pdu_session_id: int = 1,
    sst: int = 1,
    mcc: str = "001",
    mnc: str = "01",
    pdu_sessions: Optional[List[Dict[str, Any]]] = None,
    upf_ip: str = "127.0.0.7",
    upf_teid: bytes = b"\x00\x00\x00\x01",
) -> bytes:
    """Encode NGAP HandoverRequest (TS 38.413 §9.1.5.1)."""
    if pdu_sessions:
        pdu_session_id = pdu_sessions[0].get("pdu_session_id", pdu_session_id)
        sst = pdu_sessions[0].get("sst", sst)
        upf_ip = pdu_sessions[0].get("upf_ip", upf_ip)
        upf_teid = pdu_sessions[0].get("upf_teid", upf_teid)
    plmn_b = plmn_to_bytes(mcc, mnc)
    if source_to_target_container is None:
        source_to_target_container = build_source_to_target_container(target_pci=target_pci, mcc=mcc, mnc=mnc)

    int_nh = int.from_bytes(nh, "big")
    transfer_bytes = build_pdu_session_setup_req_transfer(upf_ip=upf_ip, upf_teid=upf_teid)

    ies = [
        {"id": C.id_AMF_UE_NGAP_ID.get_val(), "criticality": "reject", "value": ("AMF-UE-NGAP-ID", amf_ue_ngap_id)},
        {"id": C.id_HandoverType.get_val(), "criticality": "reject", "value": ("HandoverType", "intra5gs")},
        {"id": C.id_Cause.get_val(), "criticality": "ignore", "value": ("Cause", ("radioNetwork", "handover-desirable-for-radio-reason"))},
        {
            "id": C.id_UEAggregateMaximumBitRate.get_val(),
            "criticality": "reject",
            "value": (
                "UEAggregateMaximumBitRate",
                {
                    "uEAggregateMaximumBitRateDL": 1000000000,
                    "uEAggregateMaximumBitRateUL": 500000000,
                },
            ),
        },
        {
            "id": C.id_UESecurityCapabilities.get_val(),
            "criticality": "reject",
            "value": (
                "UESecurityCapabilities",
                {
                    "nRencryptionAlgorithms": (0b1110000000000000, 16),
                    "nRintegrityProtectionAlgorithms": (0b1110000000000000, 16),
                    "eUTRAencryptionAlgorithms": (0b1110000000000000, 16),
                    "eUTRAintegrityProtectionAlgorithms": (0b1110000000000000, 16),
                },
            ),
        },
        {
            "id": 93,  # id_SecurityContext
            "criticality": "reject",
            "value": (
                "SecurityContext",
                {
                    "nextHopChainingCount": ncc,
                    "nextHopNH": (int_nh, 256),
                },
            ),
        },
        {
            "id": 73,  # id_PDUSessionResourceSetupListHOReq
            "criticality": "reject",
            "value": (
                "PDUSessionResourceSetupListHOReq",
                [
                    {
                        "pDUSessionID": pdu_session_id,
                        "s-NSSAI": {"sST": bytes([sst])},
                        "handoverRequestTransfer": transfer_bytes,
                    }
                ],
            ),
        },
        {
            "id": 0,  # id_AllowedNSSAI
            "criticality": "reject",
            "value": (
                "AllowedNSSAI",
                [
                    {
                        "s-NSSAI": {"sST": bytes([sst])},
                    }
                ],
            ),
        },
        {
            "id": C.id_SourceToTarget_TransparentContainer.get_val(),
            "criticality": "reject",
            "value": ("SourceToTarget-TransparentContainer", source_to_target_container),
        },
        {
            "id": 28,  # id_GUAMI
            "criticality": "reject",
            "value": (
                "GUAMI",
                {
                    "pLMNIdentity": plmn_b,
                    "aMFRegionID": (1, 8),
                    "aMFSetID": (1, 10),
                    "aMFPointer": (1, 6),
                },
            ),
        },
    ]

    val = (
        "initiatingMessage",
        {
            "procedureCode": C.id_HandoverResourceAllocation.get_val(),
            "criticality": "reject",
            "value": ("HandoverRequest", {"protocolIEs": ies}),
        },
    )

    with _ASN1_LOCK:
        PDU_DESC.set_val(val)
        return PDU_DESC.to_aper()


def decode_handover_request(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode NGAP HandoverRequest APER bytes."""
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 1024 * 1024:
        raise ValueError(f"NGAP PDU exceeds maximum size limit (1MB): {len(raw_bytes)}")
    try:
        with _ASN1_LOCK:
            PDU_DESC.from_aper(raw_bytes)
            val = PDU_DESC.get_val()
    except Exception as e:
        raise ValueError(f"Malformed HandoverRequest PDU: {e}") from e
    body = val[1]
    ies = body["value"][1].get("protocolIEs", [])
    res: Dict[str, Any] = {"msg_name": "HandoverRequest", "procedure_code": body.get("procedureCode")}
    for ie in ies:
        iid = ie.get("id")
        val_tuple = ie.get("value", ())
        if not val_tuple:
            continue
        vdata = val_tuple[1]
        if iid == C.id_AMF_UE_NGAP_ID.get_val():
            res["amf_ue_ngap_id"] = int.from_bytes(vdata, "big") if isinstance(vdata, (bytes, bytearray)) else vdata
        elif iid == C.id_HandoverType.get_val():
            res["handover_type"] = vdata
        elif iid == C.id_Cause.get_val():
            res["cause"] = vdata
        elif iid == 93:  # id_SecurityContext
            res["ncc"] = vdata.get("nextHopChainingCount", 0)
            nh_val = vdata.get("nextHopNH", (0, 256))[0]
            res["nh"] = nh_val.to_bytes(32, "big") if isinstance(nh_val, int) else nh_val
        elif iid == 73:  # id_PDUSessionResourceSetupListHOReq
            items = []
            for it in vdata:
                tr_bytes = it.get("handoverRequestTransfer")
                u_ip = "127.0.0.7"
                u_teid = 1
                if tr_bytes:
                    try:
                        dec_tr = decode_pdu_session_resource_setup_request_transfer(tr_bytes)
                        u_ip = dec_tr.get("upf_ip", u_ip)
                        u_teid = dec_tr.get("ul_teid", u_teid)
                    except Exception:
                        pass
                items.append({
                    "pdu_session_id": it.get("pDUSessionID", 1),
                    "sst": it.get("s-NSSAI", {}).get("sST", b"\x01")[0],
                    "transfer": tr_bytes,
                    "upf_ip": u_ip,
                    "ul_teid": u_teid,
                })
            res["pdu_sessions"] = items
        elif iid == C.id_SourceToTarget_TransparentContainer.get_val():
            res["source_to_target_container"] = vdata
    return res


def encode_handover_request_ack(
    amf_ue_ngap_id: int,
    ran_ue_ngap_id: int,
    target_to_source_container: Optional[bytes] = None,
    pdu_session_id: int = 1,
    target_dl_ip: str = "127.0.0.3",
    target_dl_teid: bytes = b"\x00\x00\x00\x02",
) -> bytes:
    """Encode NGAP HandoverRequestAcknowledge (TS 38.413 §9.1.5.2)."""
    if target_to_source_container is None:
        target_to_source_container = build_target_to_source_container()

    dl_ip_bytes = socket.inet_aton(target_dl_ip) if isinstance(target_dl_ip, str) else bytes(target_dl_ip)
    transfer = NGAP.NGAP_IEs.HandoverRequestAcknowledgeTransfer
    transfer.set_val({
        "dL-NGU-UP-TNLInformation": (
            "gTPTunnel",
            {
                "transportLayerAddress": (int.from_bytes(dl_ip_bytes, "big"), 32),
                "gTP-TEID": target_dl_teid,
            },
        ),
        "qosFlowSetupResponseList": [{"qosFlowIdentifier": 1}],
    })
    transfer_bytes = transfer.to_aper()

    ies = [
        {"id": C.id_AMF_UE_NGAP_ID.get_val(), "criticality": "ignore", "value": ("AMF-UE-NGAP-ID", amf_ue_ngap_id)},
        {"id": C.id_RAN_UE_NGAP_ID.get_val(), "criticality": "ignore", "value": ("RAN-UE-NGAP-ID", ran_ue_ngap_id)},
        {
            "id": 53,  # id_PDUSessionResourceAdmittedList
            "criticality": "ignore",
            "value": (
                "PDUSessionResourceAdmittedList",
                [
                    {
                        "pDUSessionID": pdu_session_id,
                        "handoverRequestAcknowledgeTransfer": transfer_bytes,
                    }
                ],
            ),
        },
        {
            "id": C.id_TargetToSource_TransparentContainer.get_val(),
            "criticality": "reject",
            "value": ("TargetToSource-TransparentContainer", target_to_source_container),
        },
    ]
    if nas_security_parameters is not None:
        ies.append({
            "id": C.id_NASSecurityParametersFromNGRAN.get_val(),
            "criticality": "ignore",
            "value": ("NASSecurityParametersFromNGRAN", bytes(nas_security_parameters)),
        })

    val = (
        "successfulOutcome",
        {
            "procedureCode": C.id_HandoverResourceAllocation.get_val(),
            "criticality": "reject",
            "value": ("HandoverRequestAcknowledge", {"protocolIEs": ies}),
        },
    )

    with _ASN1_LOCK:
        PDU_DESC.set_val(val)
        return PDU_DESC.to_aper()


def decode_handover_request_ack(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode NGAP HandoverRequestAcknowledge APER bytes."""
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 1024 * 1024:
        raise ValueError(f"NGAP PDU exceeds maximum size limit (1MB): {len(raw_bytes)}")
    try:
        with _ASN1_LOCK:
            PDU_DESC.from_aper(raw_bytes)
            val = PDU_DESC.get_val()
    except Exception as e:
        raise ValueError(f"Malformed HandoverRequestAcknowledge PDU: {e}") from e
    body = val[1]
    ies = body["value"][1].get("protocolIEs", [])
    res: Dict[str, Any] = {"msg_name": "HandoverRequestAcknowledge", "procedure_code": body.get("procedureCode")}
    for ie in ies:
        iid = ie.get("id")
        val_tuple = ie.get("value", ())
        if not val_tuple:
            continue
        vdata = val_tuple[1]
        if iid == C.id_AMF_UE_NGAP_ID.get_val():
            res["amf_ue_ngap_id"] = int.from_bytes(vdata, "big") if isinstance(vdata, (bytes, bytearray)) else vdata
        elif iid == C.id_RAN_UE_NGAP_ID.get_val():
            res["ran_ue_ngap_id"] = int.from_bytes(vdata, "big") if isinstance(vdata, (bytes, bytearray)) else vdata
        elif iid == 53:  # id_PDUSessionResourceAdmittedList
            items = []
            for it in vdata:
                pdu_id = it.get("pDUSessionID", 1)
                trans_raw = it.get("handoverRequestAcknowledgeTransfer")
                target_dl_ip = ""
                target_dl_teid = b""
                if trans_raw:
                    if isinstance(trans_raw, tuple) and len(trans_raw) == 2:
                        tval = trans_raw[1]
                    elif isinstance(trans_raw, (bytes, bytearray)):
                        transfer = NGAP.NGAP_IEs.HandoverRequestAcknowledgeTransfer
                        transfer.from_aper(trans_raw)
                        tval = transfer.get_val()
                    else:
                        tval = {}
                    tnl = tval.get("dL-NGU-UP-TNLInformation", (None, {}))[1]
                    t_addr = tnl.get("transportLayerAddress", (0, 32))[0]
                    target_dl_ip = socket.inet_ntoa(t_addr.to_bytes(4, "big"))
                    target_dl_teid = tnl.get("gTP-TEID", b"")
                items.append({
                    "pdu_session_id": pdu_id,
                    "target_dl_ip": target_dl_ip,
                    "target_dl_teid": target_dl_teid,
                })
            res["pdu_sessions"] = items
        elif iid == C.id_TargetToSource_TransparentContainer.get_val():
            res["target_to_source_container"] = vdata
        elif iid == C.id_NASSecurityParametersFromNGRAN.get_val():
            res["nas_security_parameters"] = bytes(vdata)
    return res


def encode_handover_command(
    amf_ue_ngap_id: int,
    ran_ue_ngap_id: int,
    target_to_source_container: Optional[bytes] = None,
    pdu_session_id: int = 1,
    handover_type: str = "intra5gs",
    nas_security_parameters: Optional[bytes] = None,
) -> bytes:
    """Encode NGAP HandoverCommand (TS 38.413 §9.1.5.7)."""
    if target_to_source_container is None:
        target_to_source_container = build_target_to_source_container()

    ies = [
        {"id": C.id_AMF_UE_NGAP_ID.get_val(), "criticality": "ignore", "value": ("AMF-UE-NGAP-ID", amf_ue_ngap_id)},
        {"id": C.id_RAN_UE_NGAP_ID.get_val(), "criticality": "ignore", "value": ("RAN-UE-NGAP-ID", ran_ue_ngap_id)},
        {"id": C.id_HandoverType.get_val(), "criticality": "reject", "value": ("HandoverType", handover_type)},
        {
            "id": C.id_TargetToSource_TransparentContainer.get_val(),
            "criticality": "reject",
            "value": ("TargetToSource-TransparentContainer", target_to_source_container),
        },
    ]

    val = (
        "successfulOutcome",
        {
            "procedureCode": C.id_HandoverPreparation.get_val(),
            "criticality": "reject",
            "value": ("HandoverCommand", {"protocolIEs": ies}),
        },
    )

    with _ASN1_LOCK:
        PDU_DESC.set_val(val)
        return PDU_DESC.to_aper()


def decode_handover_command(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode NGAP HandoverCommand APER bytes."""
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 1024 * 1024:
        raise ValueError(f"NGAP PDU exceeds maximum size limit (1MB): {len(raw_bytes)}")
    try:
        with _ASN1_LOCK:
            PDU_DESC.from_aper(raw_bytes)
            val = PDU_DESC.get_val()
    except Exception as e:
        raise ValueError(f"Malformed HandoverCommand PDU: {e}") from e
    body = val[1]
    ies = body["value"][1].get("protocolIEs", [])
    res: Dict[str, Any] = {"msg_name": "HandoverCommand", "procedure_code": body.get("procedureCode")}
    for ie in ies:
        iid = ie.get("id")
        val_tuple = ie.get("value", ())
        if not val_tuple:
            continue
        vdata = val_tuple[1]
        if iid == C.id_AMF_UE_NGAP_ID.get_val():
            res["amf_ue_ngap_id"] = int.from_bytes(vdata, "big") if isinstance(vdata, (bytes, bytearray)) else vdata
        elif iid == C.id_RAN_UE_NGAP_ID.get_val():
            res["ran_ue_ngap_id"] = int.from_bytes(vdata, "big") if isinstance(vdata, (bytes, bytearray)) else vdata
        elif iid == C.id_HandoverType.get_val():
            res["handover_type"] = vdata
        elif iid == C.id_TargetToSource_TransparentContainer.get_val():
            res["target_to_source_container"] = vdata
    return res


def encode_handover_notify(
    amf_ue_ngap_id: int,
    ran_ue_ngap_id: int,
    target_pci: int = 102,
    mcc: str = "001",
    mnc: str = "01",
    tac: bytes = b"\x00\x00\x01",
) -> bytes:
    """Encode NGAP HandoverNotify (TS 38.413 §9.1.5.3)."""
    plmn_b = plmn_to_bytes(mcc, mnc)
    ies = [
        {"id": C.id_AMF_UE_NGAP_ID.get_val(), "criticality": "ignore", "value": ("AMF-UE-NGAP-ID", amf_ue_ngap_id)},
        {"id": C.id_RAN_UE_NGAP_ID.get_val(), "criticality": "ignore", "value": ("RAN-UE-NGAP-ID", ran_ue_ngap_id)},
        {
            "id": C.id_UserLocationInformation.get_val(),
            "criticality": "ignore",
            "value": (
                "UserLocationInformation",
                (
                    "userLocationInformationNR",
                    {
                        "nR-CGI": {
                            "pLMNIdentity": plmn_b,
                            "nRCellIdentity": (target_pci, 36),
                        },
                        "tAI": {
                            "pLMNIdentity": plmn_b,
                            "tAC": tac,
                        },
                    },
                ),
            ),
        },
    ]

    val = (
        "initiatingMessage",
        {
            "procedureCode": C.id_HandoverNotification.get_val(),
            "criticality": "ignore",
            "value": ("HandoverNotify", {"protocolIEs": ies}),
        },
    )

    with _ASN1_LOCK:
        PDU_DESC.set_val(val)
        return PDU_DESC.to_aper()


def decode_handover_notify(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode NGAP HandoverNotify APER bytes."""
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise TypeError(f"raw_bytes must be bytes, got {type(raw_bytes)}")
    if len(raw_bytes) > 1024 * 1024:
        raise ValueError(f"NGAP PDU exceeds maximum size limit (1MB): {len(raw_bytes)}")
    try:
        with _ASN1_LOCK:
            PDU_DESC.from_aper(raw_bytes)
            val = PDU_DESC.get_val()
    except Exception as e:
        raise ValueError(f"Malformed HandoverNotify PDU: {e}") from e
    body = val[1]
    ies = body["value"][1].get("protocolIEs", [])
    res: Dict[str, Any] = {"msg_name": "HandoverNotify", "procedure_code": body.get("procedureCode")}
    for ie in ies:
        iid = ie.get("id")
        val_tuple = ie.get("value", ())
        if not val_tuple:
            continue
        vdata = val_tuple[1]
        if iid == C.id_AMF_UE_NGAP_ID.get_val():
            res["amf_ue_ngap_id"] = int.from_bytes(vdata, "big") if isinstance(vdata, (bytes, bytearray)) else vdata
        elif iid == C.id_RAN_UE_NGAP_ID.get_val():
            res["ran_ue_ngap_id"] = int.from_bytes(vdata, "big") if isinstance(vdata, (bytes, bytearray)) else vdata
        elif iid == C.id_UserLocationInformation.get_val():
            nr_cgi = vdata[1].get("nR-CGI", {})
            res["target_pci"] = nr_cgi.get("nRCellIdentity", (0, 36))[0]
    return res
