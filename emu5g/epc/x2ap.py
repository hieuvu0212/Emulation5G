"""4G LTE X2 Application Protocol (X2AP) Codec per 3GPP TS 36.423.

Provides thread-safe APER encoding and decoding for:
- HandoverRequest (InitiatingMessage, procedureCode 0, PPID 27)
- HandoverRequestAcknowledge (SuccessfulOutcome, procedureCode 0, PPID 27)
- SNStatusTransfer (InitiatingMessage, procedureCode 4, PPID 27)
- UEContextRelease (InitiatingMessage, procedureCode 5, PPID 27)
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Tuple

import pycrate_asn1dir.X2AP as x2ap
from emu5g.common.asn1_lock import GLOBAL_ASN1_LOCK as _ASN1_LOCK
from emu5g.epc.s1ap import plmn_to_bytes

logger = logging.getLogger(__name__)

PDU = x2ap.X2AP_PDU_Descriptions.X2AP_PDU

PROC_HANDOVER_PREPARATION = 0
PROC_SN_STATUS_TRANSFER = 4
PROC_UE_CONTEXT_RELEASE = 5

ID_E_RABS_ADMITTED_LIST = 1
ID_E_RABS_TO_BE_SETUP_ITEM = 4
ID_CAUSE = 5
ID_NEW_ENB_UE_X2AP_ID = 9
ID_OLD_ENB_UE_X2AP_ID = 10
ID_TARGET_CELL_ID = 11
ID_TARGET_ENB_TO_SOURCE_CONTAINER = 12
ID_UE_CONTEXT_INFORMATION = 14
ID_UE_HISTORY_INFORMATION = 15
ID_E_RABS_SUBJECT_TO_STATUS_TRANSFER_LIST = 18
ID_E_RABS_SUBJECT_TO_STATUS_TRANSFER_ITEM = 19
ID_GUMMEI = 23

PROC_SGNB_ADDITION_PREPARATION = 27
PROC_SGNB_RECONFIGURATION_COMPLETION = 28

ID_MENB_UE_X2AP_ID = 111
ID_SGNB_UE_X2AP_ID = 207
ID_SGNB_SECURITY_KEY = 203
ID_SGNB_UE_AMBR = 204
ID_E_RABS_TO_BE_ADDED_SGNB_ADD_REQ_LIST = 205
ID_E_RABS_TO_BE_ADDED_SGNB_ADD_REQ_ITEM = 209
ID_MENB_TO_SGNB_CONTAINER = 206
ID_E_RABS_ADMITTED_TO_BE_ADDED_SGNB_ADD_REQ_ACK_LIST = 210
ID_E_RABS_ADMITTED_TO_BE_ADDED_SGNB_ADD_REQ_ACK_ITEM = 213
ID_SGNB_TO_MENB_CONTAINER = 211
ID_RESPONSE_INFORMATION_SGNB_RECONF_COMP = 214
ID_NR_UE_SECURITY_CAPABILITIES = 248


def build_x2ap_handover_request(
    old_enb_ue_x2ap_id: int,
    mme_ue_s1ap_id: int,
    target_cell_id: int = 2,
    erab_id: int = 5,
    qci: int = 9,
    sgw_ip: str = "127.0.0.22",
    sgw_teid: int = 1001,
    mcc: str = "001",
    mnc: str = "01",
    k_enb_star: bytes = b"\xaa" * 32,
    rrc_context: bytes = b"\x22\x08\x00\x05\x44",
) -> bytes:
    """Encode X2AP HandoverRequest (TS 36.423 §9.1.1.1)."""
    plmn_b = plmn_to_bytes(mcc, mnc)
    with _ASN1_LOCK:
        ip_parts = [int(p) for p in sgw_ip.split(".")]
        ip_int = (ip_parts[0] << 24) | (ip_parts[1] << 16) | (ip_parts[2] << 8) | ip_parts[3]

        val = (
            "initiatingMessage",
            {
                "procedureCode": PROC_HANDOVER_PREPARATION,
                "criticality": "reject",
                "value": (
                    "HandoverRequest",
                    {
                        "protocolIEs": [
                            {"id": ID_OLD_ENB_UE_X2AP_ID, "criticality": "reject", "value": ("UE-X2AP-ID", old_enb_ue_x2ap_id)},
                            {"id": ID_CAUSE, "criticality": "ignore", "value": ("Cause", ("radioNetwork", "handover-desirable-for-radio-reasons"))},
                            {"id": ID_TARGET_CELL_ID, "criticality": "reject", "value": ("ECGI", {"pLMN-Identity": plmn_b, "eUTRANcellIdentifier": (target_cell_id & 0x0FFFFFFF, 28)})},
                            {"id": ID_GUMMEI, "criticality": "reject", "value": ("GUMMEI", {"gU-Group-ID": {"pLMN-Identity": plmn_b, "mME-Group-ID": b"\x00\x01"}, "mME-Code": b"\x01"})},
                            {"id": ID_UE_CONTEXT_INFORMATION, "criticality": "reject", "value": ("UE-ContextInformation", {
                                "mME-UE-S1AP-ID": mme_ue_s1ap_id,
                                "uESecurityCapabilities": {"encryptionAlgorithms": (0, 16), "integrityProtectionAlgorithms": (0x4000, 16)},
                                "aS-SecurityInformation": {"key-eNodeB-star": (int.from_bytes(k_enb_star, "big"), 256), "nextHopChainingCount": 0},
                                "uEaggregateMaximumBitRate": {"uEaggregateMaximumBitRateDownlink": 100000000, "uEaggregateMaximumBitRateUplink": 50000000},
                                "e-RABs-ToBeSetup-List": [
                                    {"id": ID_E_RABS_TO_BE_SETUP_ITEM, "criticality": "ignore", "value": ("E-RABs-ToBeSetup-Item", {
                                        "e-RAB-ID": erab_id,
                                        "e-RAB-Level-QoS-Parameters": {"qCI": qci, "allocationAndRetentionPriority": {"priorityLevel": 1, "pre-emptionCapability": "shall-not-trigger-pre-emption", "pre-emptionVulnerability": "not-pre-emptable"}},
                                        "uL-GTPtunnelEndpoint": {"transportLayerAddress": (ip_int, 32), "gTP-TEID": sgw_teid.to_bytes(4, "big")}
                                    })}
                                ],
                                "rRC-Context": rrc_context,
                            })},
                            {"id": ID_UE_HISTORY_INFORMATION, "criticality": "ignore", "value": ("UE-HistoryInformation", [
                                ("e-UTRAN-Cell", {"global-Cell-ID": {"pLMN-Identity": plmn_b, "eUTRANcellIdentifier": (1, 28)}, "cellType": {"cell-Size": "verysmall"}, "time-UE-StayedInCell": 100})
                            ])}
                        ]
                    }
                ),
            },
        )
        PDU.set_val(val)
        return PDU.to_aper()


def build_x2ap_handover_request_ack(
    old_enb_ue_x2ap_id: int,
    new_enb_ue_x2ap_id: int,
    erab_id: int = 5,
    target_enb_ip: str = "127.0.0.30",
    target_enb_teid: int = 2001,
    rrc_container: bytes = b"\x22\x08\x00\x05\x44",
) -> bytes:
    """Encode X2AP HandoverRequestAcknowledge (TS 36.423 §9.1.1.2)."""
    with _ASN1_LOCK:
        ip_parts = [int(p) for p in target_enb_ip.split(".")]
        ip_int = (ip_parts[0] << 24) | (ip_parts[1] << 16) | (ip_parts[2] << 8) | ip_parts[3]

        val = (
            "successfulOutcome",
            {
                "procedureCode": PROC_HANDOVER_PREPARATION,
                "criticality": "reject",
                "value": (
                    "HandoverRequestAcknowledge",
                    {
                        "protocolIEs": [
                            {"id": ID_OLD_ENB_UE_X2AP_ID, "criticality": "ignore", "value": ("UE-X2AP-ID", old_enb_ue_x2ap_id)},
                            {"id": ID_NEW_ENB_UE_X2AP_ID, "criticality": "ignore", "value": ("UE-X2AP-ID", new_enb_ue_x2ap_id)},
                            {"id": ID_E_RABS_ADMITTED_LIST, "criticality": "ignore", "value": ("E-RABs-Admitted-List", [
                                {"id": 0, "criticality": "ignore", "value": ("E-RABs-Admitted-Item", {
                                    "e-RAB-ID": erab_id,
                                    "uL-GTP-TunnelEndpoint": {"transportLayerAddress": (ip_int, 32), "gTP-TEID": target_enb_teid.to_bytes(4, "big")}
                                })}
                            ])},
                            {"id": ID_TARGET_ENB_TO_SOURCE_CONTAINER, "criticality": "ignore", "value": ("TargeteNBtoSource-eNBTransparentContainer", rrc_container)}
                        ]
                    }
                ),
            },
        )
        PDU.set_val(val)
        return PDU.to_aper()


def build_x2ap_sn_status_transfer(
    old_enb_ue_x2ap_id: int,
    new_enb_ue_x2ap_id: int,
    erab_id: int = 5,
    ul_pdcp_sn: int = 0,
    dl_pdcp_sn: int = 0,
) -> bytes:
    """Encode X2AP SNStatusTransfer (TS 36.423 §9.1.1.4)."""
    with _ASN1_LOCK:
        val = (
            "initiatingMessage",
            {
                "procedureCode": PROC_SN_STATUS_TRANSFER,
                "criticality": "ignore",
                "value": (
                    "SNStatusTransfer",
                    {
                        "protocolIEs": [
                            {"id": ID_OLD_ENB_UE_X2AP_ID, "criticality": "reject", "value": ("UE-X2AP-ID", old_enb_ue_x2ap_id)},
                            {"id": ID_NEW_ENB_UE_X2AP_ID, "criticality": "reject", "value": ("UE-X2AP-ID", new_enb_ue_x2ap_id)},
                            {"id": ID_E_RABS_SUBJECT_TO_STATUS_TRANSFER_LIST, "criticality": "ignore", "value": ("E-RABs-SubjectToStatusTransfer-List", [
                                {"id": ID_E_RABS_SUBJECT_TO_STATUS_TRANSFER_ITEM, "criticality": "ignore", "value": ("E-RABs-SubjectToStatusTransfer-Item", {
                                    "e-RAB-ID": erab_id,
                                    "uL-COUNTvalue": {"pDCP-SN": ul_pdcp_sn, "hFN": 0},
                                    "dL-COUNTvalue": {"pDCP-SN": dl_pdcp_sn, "hFN": 0}
                                })}
                            ])}
                        ]
                    }
                ),
            },
        )
        PDU.set_val(val)
        return PDU.to_aper()


def build_x2ap_ue_context_release(
    old_enb_ue_x2ap_id: int,
    new_enb_ue_x2ap_id: int,
) -> bytes:
    """Encode X2AP UEContextRelease (TS 36.423 §9.1.1.5)."""
    with _ASN1_LOCK:
        val = (
            "initiatingMessage",
            {
                "procedureCode": PROC_UE_CONTEXT_RELEASE,
                "criticality": "ignore",
                "value": (
                    "UEContextRelease",
                    {
                        "protocolIEs": [
                            {"id": ID_OLD_ENB_UE_X2AP_ID, "criticality": "reject", "value": ("UE-X2AP-ID", old_enb_ue_x2ap_id)},
                            {"id": ID_NEW_ENB_UE_X2AP_ID, "criticality": "reject", "value": ("UE-X2AP-ID", new_enb_ue_x2ap_id)}
                        ]
                    }
                ),
            },
        )
        PDU.set_val(val)
        return PDU.to_aper()



def build_x2ap_sgnb_addition_request(
    menb_ue_x2ap_id: int,
    erab_id: int = 5,
    qci: int = 9,
    sgw_ip: str = "127.0.0.22",
    sgw_teid: int = 1001,
    k_sgnb: bytes = b"\xaa" * 32,
    cg_config_info: bytes = b"\x00\x00",
) -> bytes:
    """Encode X2AP SgNBAdditionRequest (TS 36.423 section 9.1.4.1)."""
    with _ASN1_LOCK:
        ip_parts = [int(p) for p in sgw_ip.split(".")]
        ip_int = (ip_parts[0] << 24) | (ip_parts[1] << 16) | (ip_parts[2] << 8) | ip_parts[3]

        val = (
            "initiatingMessage",
            {
                "procedureCode": PROC_SGNB_ADDITION_PREPARATION,
                "criticality": "reject",
                "value": (
                    "SgNBAdditionRequest",
                    {
                        "protocolIEs": [
                            {"id": ID_MENB_UE_X2AP_ID, "criticality": "reject", "value": ("UE-X2AP-ID", menb_ue_x2ap_id)},
                            {"id": ID_NR_UE_SECURITY_CAPABILITIES, "criticality": "reject", "value": ("NRUESecurityCapabilities", {"nRencryptionAlgorithms": (0, 16), "nRintegrityProtectionAlgorithms": (0x4000, 16)})},
                            {"id": ID_SGNB_SECURITY_KEY, "criticality": "reject", "value": ("SgNBSecurityKey", (int.from_bytes(k_sgnb, "big"), 256))},
                            {"id": ID_SGNB_UE_AMBR, "criticality": "reject", "value": ("UEAggregateMaximumBitRate", {"uEaggregateMaximumBitRateDownlink": 100000000, "uEaggregateMaximumBitRateUplink": 50000000})},
                            {"id": ID_E_RABS_TO_BE_ADDED_SGNB_ADD_REQ_LIST, "criticality": "reject", "value": ("E-RABs-ToBeAdded-SgNBAddReqList", [
                                {"id": ID_E_RABS_TO_BE_ADDED_SGNB_ADD_REQ_ITEM, "criticality": "ignore", "value": ("E-RABs-ToBeAdded-SgNBAddReq-Item", {
                                    "e-RAB-ID": erab_id,
                                    "drb-ID": 1,
                                    "en-DC-ResourceConfiguration": {"pDCPatSgNB": "present", "mCGresources": "not-present", "sCGresources": "present"},
                                    "resource-configuration": ("sgNBPDCPpresent", {
                                        "full-E-RAB-Level-QoS-Parameters": {"qCI": qci, "allocationAndRetentionPriority": {"priorityLevel": 1, "pre-emptionCapability": "shall-not-trigger-pre-emption", "pre-emptionVulnerability": "not-pre-emptable"}},
                                        "s1-UL-GTPtunnelEndpoint": {"transportLayerAddress": (ip_int, 32), "gTP-TEID": sgw_teid.to_bytes(4, "big")}
                                    })
                                })}
                            ])},
                            {"id": ID_MENB_TO_SGNB_CONTAINER, "criticality": "reject", "value": ("MeNBtoSgNBContainer", cg_config_info)},
                        ]
                    }
                ),
            },
        )
        PDU.set_val(val)
        return PDU.to_aper()


def build_x2ap_sgnb_addition_request_ack(
    menb_ue_x2ap_id: int,
    sgnb_ue_x2ap_id: int,
    erab_id: int = 5,
    sgnb_ip: str = "127.0.0.2",
    sgnb_teid: int = 5001,
    cg_config: bytes = b"\x00\x00",
) -> bytes:
    """Encode X2AP SgNBAdditionRequestAcknowledge (TS 36.423 section 9.1.4.2)."""
    with _ASN1_LOCK:
        ip_parts = [int(p) for p in sgnb_ip.split(".")]
        ip_int = (ip_parts[0] << 24) | (ip_parts[1] << 16) | (ip_parts[2] << 8) | ip_parts[3]

        val = (
            "successfulOutcome",
            {
                "procedureCode": PROC_SGNB_ADDITION_PREPARATION,
                "criticality": "reject",
                "value": (
                    "SgNBAdditionRequestAcknowledge",
                    {
                        "protocolIEs": [
                            {"id": ID_MENB_UE_X2AP_ID, "criticality": "ignore", "value": ("UE-X2AP-ID", menb_ue_x2ap_id)},
                            {"id": ID_SGNB_UE_X2AP_ID, "criticality": "ignore", "value": ("SgNB-UE-X2AP-ID", sgnb_ue_x2ap_id)},
                            {"id": ID_E_RABS_ADMITTED_TO_BE_ADDED_SGNB_ADD_REQ_ACK_LIST, "criticality": "ignore", "value": ("E-RABs-Admitted-ToBeAdded-SgNBAddReqAckList", [
                                {"id": ID_E_RABS_ADMITTED_TO_BE_ADDED_SGNB_ADD_REQ_ACK_ITEM, "criticality": "ignore", "value": ("E-RABs-Admitted-ToBeAdded-SgNBAddReqAck-Item", {
                                    "e-RAB-ID": erab_id,
                                    "en-DC-ResourceConfiguration": {"pDCPatSgNB": "present", "mCGresources": "not-present", "sCGresources": "present"},
                                    "resource-configuration": ("sgNBPDCPpresent", {
                                        "s1-DL-GTPtunnelEndpoint": {"transportLayerAddress": (ip_int, 32), "gTP-TEID": sgnb_teid.to_bytes(4, "big")}
                                    })
                                })}
                            ])},
                            {"id": ID_SGNB_TO_MENB_CONTAINER, "criticality": "ignore", "value": ("SgNBtoMeNBContainer", cg_config)},
                        ]
                    }
                ),
            },
        )
        PDU.set_val(val)
        return PDU.to_aper()


def build_x2ap_sgnb_reconfiguration_complete(
    menb_ue_x2ap_id: int,
    sgnb_ue_x2ap_id: int,
) -> bytes:
    """Encode X2AP SgNBReconfigurationComplete (TS 36.423 section 9.1.4.4)."""
    with _ASN1_LOCK:
        val = (
            "initiatingMessage",
            {
                "procedureCode": PROC_SGNB_RECONFIGURATION_COMPLETION,
                "criticality": "ignore",
                "value": (
                    "SgNBReconfigurationComplete",
                    {
                        "protocolIEs": [
                            {"id": ID_MENB_UE_X2AP_ID, "criticality": "ignore", "value": ("UE-X2AP-ID", menb_ue_x2ap_id)},
                            {"id": ID_SGNB_UE_X2AP_ID, "criticality": "ignore", "value": ("SgNB-UE-X2AP-ID", sgnb_ue_x2ap_id)},
                            {"id": ID_RESPONSE_INFORMATION_SGNB_RECONF_COMP, "criticality": "ignore", "value": ("ResponseInformationSgNBReconfComp", ("success-SgNBReconfComp", {}))},
                        ]
                    }
                ),
            },
        )
        PDU.set_val(val)
        return PDU.to_aper()


def decode_x2ap_pdu(raw: bytes) -> Dict[str, Any]:
    """Decode raw APER X2AP PDU into human-readable dictionary."""
    with _ASN1_LOCK:
        PDU.from_aper(raw)
        val = PDU.get_val()
        msg_choice = val[0]
        body = val[1]
        proc_code = body["procedureCode"]
        msg_name = body["value"][0]
        ies = body["value"][1].get("protocolIEs", [])

        result: Dict[str, Any] = {
            "pdu_type": msg_choice,
            "procedure_code": proc_code,
            "message_name": msg_name,
        }

        for ie in ies:
            ie_id = ie["id"]
            ie_val = ie["value"][1]
            if ie_id == ID_OLD_ENB_UE_X2AP_ID:
                result["old_enb_ue_x2ap_id"] = ie_val
            elif ie_id == ID_NEW_ENB_UE_X2AP_ID:
                result["new_enb_ue_x2ap_id"] = ie_val
            elif ie_id == ID_CAUSE:
                result["cause"] = ie_val
            elif ie_id == ID_TARGET_CELL_ID:
                result["target_cell_id"] = ie_val
            elif ie_id == ID_TARGET_ENB_TO_SOURCE_CONTAINER:
                result["target_to_source_container"] = ie_val
            elif ie_id == ID_MENB_UE_X2AP_ID:
                result["menb_ue_x2ap_id"] = ie_val
            elif ie_id == ID_SGNB_UE_X2AP_ID:
                result["sgnb_ue_x2ap_id"] = ie_val
            elif ie_id == ID_E_RABS_ADMITTED_TO_BE_ADDED_SGNB_ADD_REQ_ACK_LIST:
                result["admitted_list"] = ie_val
                for item in ie_val or []:
                    iv = item.get("value", (None, {}))[1]
                    rc = iv.get("resource-configuration", ())
                    if isinstance(rc, tuple) and rc[0] == "sgNBPDCPpresent" and isinstance(rc[1], dict):
                        ep = rc[1].get("s1-DL-GTPtunnelEndpoint", {})
                        tla = ep.get("transportLayerAddress")
                        if tla:
                            ip_int = tla[0]
                            result["sgnb_ip"] = ".".join(str((ip_int >> (8 * (3 - i))) & 0xFF) for i in range(4))
                        if ep.get("gTP-TEID"):
                            result["sgnb_teid"] = int.from_bytes(ep["gTP-TEID"], "big")
            elif ie_id == ID_E_RABS_TO_BE_ADDED_SGNB_ADD_REQ_LIST:
                result["to_be_added_list"] = ie_val
                for item in ie_val or []:
                    iv = item.get("value", (None, {}))[1]
                    rc = iv.get("resource-configuration", ())
                    if isinstance(rc, tuple) and rc[0] == "sgNBPDCPpresent" and isinstance(rc[1], dict):
                        ep = rc[1].get("s1-UL-GTPtunnelEndpoint", {})
                        tla = ep.get("transportLayerAddress")
                        if tla:
                            ip_int = tla[0]
                            result["sgw_ip"] = ".".join(str((ip_int >> (8 * (3 - i))) & 0xFF) for i in range(4))
                        if ep.get("gTP-TEID"):
                            result["sgw_teid"] = int.from_bytes(ep["gTP-TEID"], "big")
            elif ie_id == ID_MENB_TO_SGNB_CONTAINER:
                result["cg_config_info"] = bytes(ie_val)
            elif ie_id == ID_SGNB_TO_MENB_CONTAINER:
                result["cg_config"] = bytes(ie_val)
            elif ie_id == ID_SGNB_SECURITY_KEY:
                if isinstance(ie_val, tuple):
                    result["k_sgnb"] = ie_val[0].to_bytes(32, "big")

        return result
