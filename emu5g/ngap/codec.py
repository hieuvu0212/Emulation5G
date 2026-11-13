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
        set_id = fiveg_s_tmsi.get("set_id", 1)
        ptr = fiveg_s_tmsi.get("pointer", 0)
        tmsi_b = fiveg_s_tmsi.get("tmsi_bytes", b"\x00\x00\x00\x01")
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
            named_ies["ran_ue_ngap_id"] = v
        elif ie_id == C.id_AMF_UE_NGAP_ID.get_val():
            named_ies["amf_ue_ngap_id"] = v
        elif ie_id == C.id_NAS_PDU.get_val():
            named_ies["nas_pdu"] = bytes(v) if isinstance(v, (bytes, bytearray)) else v
        elif ie_id == C.id_UserLocationInformation.get_val():
            named_ies["user_location_information"] = v
        elif ie_id == C.id_RRCEstablishmentCause.get_val():
            named_ies["rrc_establishment_cause"] = v
        elif ie_id == C.id_FiveG_S_TMSI.get_val():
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
        elif ie_id == C.id_UERadioCapability.get_val():
            named_ies["ue_radio_capability"] = bytes(v) if isinstance(v, (bytes, bytearray)) else v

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
