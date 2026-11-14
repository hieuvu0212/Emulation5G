"""XnAP (Xn Application Protocol) APER Codec per 3GPP TS 38.423.

Provides thread-safe APER encoding and decoding under GLOBAL_ASN1_LOCK for:
- HandoverRequest (InitiatingMessage, procedureCode 0)
- HandoverRequestAcknowledge (SuccessfulOutcome, procedureCode 0)
- SNStatusTransfer (InitiatingMessage, procedureCode 4)
- UEContextRelease (InitiatingMessage, procedureCode 5)
"""

import logging
import socket
from typing import Any, Dict, List, Optional, Tuple

from pycrate_asn1dir import XnAP, NGAP

from emu5g.common.asn1_lock import GLOBAL_ASN1_LOCK
from emu5g.ngap.codec import plmn_to_bytes, bytes_to_plmn

logger = logging.getLogger(__name__)

C = XnAP.XnAP_Constants
PDU_DESC = XnAP.XnAP_PDU_Descriptions.XnAP_PDU


def encode_handover_request(
    source_ue_id: int,
    target_pci: int,
    amf_ue_ngap_id: int,
    k_gnb_star: bytes,
    rrc_context: bytes,
    mcc: str = "001",
    mnc: str = "01",
    source_ip: str = "127.0.0.2",
    upf_ip: str = "127.0.0.10",
    upf_teid: bytes = b"\x00\x00\x00\x01",
    pdu_session_id: int = 1,
    sst: int = 1,
    qfi: int = 1,
    ncc: int = 0,
    dl_ambr: int = 1000000000,
    ul_ambr: int = 500000000,
) -> bytes:
    """Encode XnAP HandoverRequest (TS 38.423 §9.1.1.1)."""
    plmn_b = plmn_to_bytes(mcc, mnc)
    src_ip_int = int.from_bytes(socket.inet_aton(source_ip), "big")
    upf_ip_int = int.from_bytes(socket.inet_aton(upf_ip), "big")
    k_gnb_star_int = int.from_bytes(k_gnb_star, "big")

    # Encode LastVisitedNGRANCellInformation (TS 38.413 / TS 38.423)
    info = NGAP.NGAP_IEs.LastVisitedNGRANCellInformation
    info.set_val({
        "globalCellID": ("nR-CGI", {"pLMNIdentity": plmn_b, "nRCellIdentity": (target_pci, 36)}),
        "cellType": {"cellSize": "verysmall"},
        "timeUEStayedInCell": 10,
    })
    last_visited_cell_raw = info.to_aper()

    ies = [
        {
            "id": C.id_sourceNG_RANnodeUEXnAPID.get_val(),
            "criticality": "reject",
            "value": ("NG-RANnodeUEXnAPID", source_ue_id),
        },
        {
            "id": C.id_Cause.get_val(),
            "criticality": "ignore",
            "value": ("Cause", ("radioNetwork", "handover-desirable-for-radio-reasons")),
        },
        {
            "id": C.id_targetCellGlobalID.get_val(),
            "criticality": "reject",
            "value": (
                "Target-CGI",
                (
                    "nr",
                    {
                        "plmn-id": plmn_b,
                        "nr-CI": (target_pci, 36),
                    },
                ),
            ),
        },
        {
            "id": C.id_GUAMI.get_val(),
            "criticality": "reject",
            "value": (
                "GUAMI",
                {
                    "plmn-ID": plmn_b,
                    "amf-region-id": (1, 8),
                    "amf-set-id": (1, 10),
                    "amf-pointer": (0, 6),
                },
            ),
        },
        {
            "id": C.id_UEContextInfoHORequest.get_val(),
            "criticality": "reject",
            "value": (
                "UEContextInfoHORequest",
                {
                    "ng-c-UE-reference": amf_ue_ngap_id,
                    "cp-TNL-info-source": (
                        "endpointIPAddress",
                        (src_ip_int, 32),
                    ),
                    "ueSecurityCapabilities": {
                        "nr-EncyptionAlgorithms": (0b1110000000000000, 16),
                        "nr-IntegrityProtectionAlgorithms": (0b1110000000000000, 16),
                        "e-utra-EncyptionAlgorithms": (0b1110000000000000, 16),
                        "e-utra-IntegrityProtectionAlgorithms": (0b1110000000000000, 16),
                    },
                    "securityInformation": {
                        "key-NG-RAN-Star": (k_gnb_star_int, 256),
                        "ncc": ncc,
                    },
                    "ue-AMBR": {
                        "dl-UE-AMBR": dl_ambr,
                        "ul-UE-AMBR": ul_ambr,
                    },
                    "pduSessionResourcesToBeSetup-List": [
                        {
                            "pduSessionId": pdu_session_id,
                            "s-NSSAI": {"sst": bytes([sst & 0xFF])},
                            "pduSessionType": "ipv4",
                            "uL-NG-U-TNLatUPF": (
                                "gtpTunnel",
                                {
                                    "tnl-address": (upf_ip_int, 32),
                                    "gtp-teid": upf_teid,
                                },
                            ),
                            "qosFlowsToBeSetup-List": [
                                {
                                    "qfi": qfi,
                                    "qosFlowLevelQoSParameters": {
                                        "qos-characteristics": ("non-dynamic", {"fiveQI": 9}),
                                        "allocationAndRetentionPrio": {
                                            "priorityLevel": 1,
                                            "pre-emption-capability": "shall-not-trigger-preemption",
                                            "pre-emption-vulnerability": "not-preemptable",
                                        },
                                    },
                                }
                            ],
                        }
                    ],
                    "rrc-Context": rrc_context,
                },
            ),
        },
        {
            "id": C.id_UEHistoryInformation.get_val(),
            "criticality": "ignore",
            "value": (
                "UEHistoryInformation",
                [
                    (
                        "nG-RAN-Cell",
                        last_visited_cell_raw,
                    )
                ],
            ),
        },
    ]

    val = (
        "initiatingMessage",
        {
            "procedureCode": C.id_handoverPreparation.get_val(),
            "criticality": "reject",
            "value": ("HandoverRequest", {"protocolIEs": ies}),
        },
    )

    with GLOBAL_ASN1_LOCK:
        PDU_DESC.set_val(val)
        return PDU_DESC.to_aper()


def decode_handover_request(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode XnAP HandoverRequest APER bytes."""
    with GLOBAL_ASN1_LOCK:
        PDU_DESC.from_aper(raw_bytes)
        val = PDU_DESC.get_val()

    msg_type, body = val[0], val[1]
    if msg_type != "initiatingMessage":
        raise ValueError(f"Expected initiatingMessage, got {msg_type}")

    ies = body["value"][1].get("protocolIEs", [])
    res: Dict[str, Any] = {
        "msg_name": "HandoverRequest",
        "procedure_code": body.get("procedureCode"),
    }

    for ie in ies:
        iid = ie.get("id")
        val_tuple = ie.get("value", ())
        if not val_tuple:
            continue
        vdata = val_tuple[1]

        if iid == C.id_sourceNG_RANnodeUEXnAPID.get_val():
            res["source_ue_id"] = vdata
        elif iid == C.id_Cause.get_val():
            res["cause"] = vdata
        elif iid == C.id_targetCellGlobalID.get_val():
            res["target_cgi"] = vdata
            if isinstance(vdata, tuple) and vdata[0] == "nr":
                nr_ci = vdata[1].get("nr-CI", (0, 0))[0]
                res["target_pci"] = nr_ci
        elif iid == C.id_UEContextInfoHORequest.get_val():
            res["amf_ue_ngap_id"] = vdata.get("ng-c-UE-reference")
            sec_info = vdata.get("securityInformation", {})
            k_star_val = sec_info.get("key-NG-RAN-Star", (0, 256))[0]
            res["k_gnb_star"] = k_star_val.to_bytes(32, "big")
            res["ncc"] = sec_info.get("ncc", 0)
            res["rrc_context"] = vdata.get("rrc-Context", b"")
            sessions = []
            for s in vdata.get("pduSessionResourcesToBeSetup-List", []):
                tnl = s.get("uL-NG-U-TNLatUPF", (None, {}))[1]
                ip_int = tnl.get("tnl-address", (0, 32))[0]
                sessions.append({
                    "pdu_session_id": s.get("pduSessionId"),
                    "sst": s.get("s-NSSAI", {}).get("sst", b"\x01")[0],
                    "upf_ip": socket.inet_ntoa(ip_int.to_bytes(4, "big")),
                    "upf_teid": tnl.get("gtp-teid", b"\x00\x00\x00\x01"),
                })
            res["pdu_sessions"] = sessions

    return res


def encode_handover_request_ack(
    source_ue_id: int,
    target_ue_id: int,
    pdu_session_id: int = 1,
    qfi: int = 1,
    rrc_container: bytes = b"",
) -> bytes:
    """Encode XnAP HandoverRequestAcknowledge (TS 38.423 §9.1.1.2)."""
    ies = [
        {
            "id": C.id_sourceNG_RANnodeUEXnAPID.get_val(),
            "criticality": "ignore",
            "value": ("NG-RANnodeUEXnAPID", source_ue_id),
        },
        {
            "id": C.id_targetNG_RANnodeUEXnAPID.get_val(),
            "criticality": "ignore",
            "value": ("NG-RANnodeUEXnAPID", target_ue_id),
        },
        {
            "id": C.id_PDUSessionResourcesAdmitted_List.get_val(),
            "criticality": "ignore",
            "value": (
                "PDUSessionResourcesAdmitted-List",
                [
                    {
                        "pduSessionId": pdu_session_id,
                        "pduSessionResourceAdmittedInfo": {
                            "qosFlowsAdmitted-List": [{"qfi": qfi}],
                        },
                    }
                ],
            ),
        },
        {
            "id": C.id_Target2SourceNG_RANnodeTranspContainer.get_val(),
            "criticality": "ignore",
            "value": ("OCTET STRING", rrc_container),
        },
    ]

    val = (
        "successfulOutcome",
        {
            "procedureCode": C.id_handoverPreparation.get_val(),
            "criticality": "reject",
            "value": ("HandoverRequestAcknowledge", {"protocolIEs": ies}),
        },
    )

    with GLOBAL_ASN1_LOCK:
        PDU_DESC.set_val(val)
        return PDU_DESC.to_aper()


def decode_handover_request_ack(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode XnAP HandoverRequestAcknowledge APER bytes."""
    with GLOBAL_ASN1_LOCK:
        PDU_DESC.from_aper(raw_bytes)
        val = PDU_DESC.get_val()

    msg_type, body = val[0], val[1]
    if msg_type != "successfulOutcome":
        raise ValueError(f"Expected successfulOutcome, got {msg_type}")

    ies = body["value"][1].get("protocolIEs", [])
    res: Dict[str, Any] = {
        "msg_name": "HandoverRequestAcknowledge",
        "procedure_code": body.get("procedureCode"),
    }

    for ie in ies:
        iid = ie.get("id")
        val_tuple = ie.get("value", ())
        if not val_tuple:
            continue
        vdata = val_tuple[1]

        if iid == C.id_sourceNG_RANnodeUEXnAPID.get_val():
            res["source_ue_id"] = vdata
        elif iid == C.id_targetNG_RANnodeUEXnAPID.get_val():
            res["target_ue_id"] = vdata
        elif iid == C.id_Target2SourceNG_RANnodeTranspContainer.get_val():
            res["rrc_container"] = vdata
        elif iid == C.id_PDUSessionResourcesAdmitted_List.get_val():
            res["admitted_sessions"] = [s.get("pduSessionId") for s in vdata]

    return res


def encode_sn_status_transfer(
    source_ue_id: int,
    target_ue_id: int,
    drb_id: int = 1,
    ul_sn: int = 0,
    dl_sn: int = 0,
    ul_hfn: int = 0,
    dl_hfn: int = 0,
) -> bytes:
    """Encode XnAP SNStatusTransfer (TS 38.423 §9.1.1.4)."""
    ies = [
        {
            "id": C.id_sourceNG_RANnodeUEXnAPID.get_val(),
            "criticality": "reject",
            "value": ("NG-RANnodeUEXnAPID", source_ue_id),
        },
        {
            "id": C.id_targetNG_RANnodeUEXnAPID.get_val(),
            "criticality": "reject",
            "value": ("NG-RANnodeUEXnAPID", target_ue_id),
        },
        {
            "id": C.id_DRBsSubjectToStatusTransfer_List.get_val(),
            "criticality": "ignore",
            "value": (
                "DRBsSubjectToStatusTransfer-List",
                [
                    {
                        "drbID": drb_id,
                        "pdcpStatusTransfer-UL": (
                            "pdcp-sn-12bits",
                            {"cOUNTValue": {"pdcp-SN12": ul_sn, "hfn-PDCP-SN12": ul_hfn}},
                        ),
                        "pdcpStatusTransfer-DL": (
                            "pdcp-sn-12bits",
                            {"cOUNTValue": {"pdcp-SN12": dl_sn, "hfn-PDCP-SN12": dl_hfn}},
                        ),
                    }
                ],
            ),
        },
    ]

    val = (
        "initiatingMessage",
        {
            "procedureCode": C.id_sNStatusTransfer.get_val(),
            "criticality": "ignore",
            "value": ("SNStatusTransfer", {"protocolIEs": ies}),
        },
    )

    with GLOBAL_ASN1_LOCK:
        PDU_DESC.set_val(val)
        return PDU_DESC.to_aper()


def decode_sn_status_transfer(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode XnAP SNStatusTransfer APER bytes."""
    with GLOBAL_ASN1_LOCK:
        PDU_DESC.from_aper(raw_bytes)
        val = PDU_DESC.get_val()

    msg_type, body = val[0], val[1]
    ies = body["value"][1].get("protocolIEs", [])
    res: Dict[str, Any] = {
        "msg_name": "SNStatusTransfer",
        "procedure_code": body.get("procedureCode"),
    }

    for ie in ies:
        iid = ie.get("id")
        val_tuple = ie.get("value", ())
        if not val_tuple:
            continue
        vdata = val_tuple[1]

        if iid == C.id_sourceNG_RANnodeUEXnAPID.get_val():
            res["source_ue_id"] = vdata
        elif iid == C.id_targetNG_RANnodeUEXnAPID.get_val():
            res["target_ue_id"] = vdata
        elif iid == C.id_DRBsSubjectToStatusTransfer_List.get_val():
            drbs = []
            for d in vdata:
                ul = d.get("pdcpStatusTransfer-UL", (None, {}))[1].get("cOUNTValue", {})
                dl = d.get("pdcpStatusTransfer-DL", (None, {}))[1].get("cOUNTValue", {})
                drbs.append({
                    "drb_id": d.get("drbID"),
                    "ul_sn": ul.get("pdcp-SN12", 0),
                    "ul_hfn": ul.get("hfn-PDCP-SN12", 0),
                    "dl_sn": dl.get("pdcp-SN12", 0),
                    "dl_hfn": dl.get("hfn-PDCP-SN12", 0),
                })
            res["drbs"] = drbs

    return res


def encode_ue_context_release(
    source_ue_id: int,
    target_ue_id: int,
) -> bytes:
    """Encode XnAP UEContextRelease (TS 38.423 §9.1.1.5)."""
    ies = [
        {
            "id": C.id_sourceNG_RANnodeUEXnAPID.get_val(),
            "criticality": "reject",
            "value": ("NG-RANnodeUEXnAPID", source_ue_id),
        },
        {
            "id": C.id_targetNG_RANnodeUEXnAPID.get_val(),
            "criticality": "reject",
            "value": ("NG-RANnodeUEXnAPID", target_ue_id),
        },
    ]

    val = (
        "initiatingMessage",
        {
            "procedureCode": C.id_uEContextRelease.get_val(),
            "criticality": "ignore",
            "value": ("UEContextRelease", {"protocolIEs": ies}),
        },
    )

    with GLOBAL_ASN1_LOCK:
        PDU_DESC.set_val(val)
        return PDU_DESC.to_aper()


def decode_ue_context_release(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode XnAP UEContextRelease APER bytes."""
    with GLOBAL_ASN1_LOCK:
        PDU_DESC.from_aper(raw_bytes)
        val = PDU_DESC.get_val()

    body = val[1]
    ies = body["value"][1].get("protocolIEs", [])
    res: Dict[str, Any] = {
        "msg_name": "UEContextRelease",
        "procedure_code": body.get("procedureCode"),
    }

    for ie in ies:
        iid = ie.get("id")
        val_tuple = ie.get("value", ())
        if not val_tuple:
            continue
        vdata = val_tuple[1]

        if iid == C.id_sourceNG_RANnodeUEXnAPID.get_val():
            res["source_ue_id"] = vdata
        elif iid == C.id_targetNG_RANnodeUEXnAPID.get_val():
            res["target_ue_id"] = vdata

    return res


def decode_xnap_pdu(raw_bytes: bytes) -> Dict[str, Any]:
    """Generic XnAP APER decoder dispatching to specific message parser."""
    with GLOBAL_ASN1_LOCK:
        PDU_DESC.from_aper(raw_bytes)
        val = PDU_DESC.get_val()

    body = val[1]
    msg_val = body.get("value", ())
    msg_name = msg_val[0] if msg_val else "Unknown"

    if msg_name == "HandoverRequest":
        return decode_handover_request(raw_bytes)
    elif msg_name == "HandoverRequestAcknowledge":
        return decode_handover_request_ack(raw_bytes)
    elif msg_name == "SNStatusTransfer":
        return decode_sn_status_transfer(raw_bytes)
    elif msg_name == "UEContextRelease":
        return decode_ue_context_release(raw_bytes)
    else:
        return {"msg_name": msg_name, "raw": val}
