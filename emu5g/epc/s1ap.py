"""4G LTE S1 Application Protocol (S1AP) Codec per 3GPP TS 36.413.







Provides thread-safe APER encoding and decoding for:



- InitialUEMessage (InitiatingMessage, procedureCode 12, PPID 18)



- DownlinkNASTransport (InitiatingMessage, procedureCode 11, PPID 18)



- UplinkNASTransport (InitiatingMessage, procedureCode 13, PPID 18)



"""







from __future__ import annotations







import logging



from typing import Any, Dict, List, Optional, Tuple







import pycrate_asn1dir.S1AP as s1ap



from emu5g.common.asn1_lock import GLOBAL_ASN1_LOCK as _ASN1_LOCK







logger = logging.getLogger(__name__)







PDU = s1ap.S1AP_PDU_Descriptions.S1AP_PDU



C = s1ap.S1AP_Constants







# S1AP Protocol Constants



S1AP_PPID = 18







PROC_INITIAL_UE_MESSAGE = 12



PROC_DOWNLINK_NAS_TRANSPORT = 11



PROC_UPLINK_NAS_TRANSPORT = 13



PROC_INITIAL_CONTEXT_SETUP = 9

PROC_E_RAB_SETUP = 5

PROC_E_RAB_MODIFY = 6

PROC_E_RAB_RELEASE = 7



ID_E_RAB_TO_BE_SETUP_LIST_BEARER_SU_REQ = 16

ID_E_RAB_TO_BE_SETUP_ITEM_BEARER_SU_REQ = 17

ID_E_RAB_SETUP_LIST_BEARER_SU_RES = 28

ID_E_RAB_SETUP_ITEM_BEARER_SU_RES = 39

ID_E_RAB_TO_BE_RELEASED_LIST = 33

ID_E_RAB_ITEM = 35

ID_E_RAB_RELEASE_LIST_BEARER_REL_COMP = 69

ID_E_RAB_RELEASE_ITEM_BEARER_REL_COMP = 15

PROC_E_RAB_MODIFICATION_INDICATION = 50
ID_E_RAB_TO_BE_MODIFIED_LIST_BEARER_MOD_IND = 199
ID_E_RAB_TO_BE_MODIFIED_ITEM_BEARER_MOD_IND = 200
ID_E_RAB_MODIFY_LIST_BEARER_MOD_CONF = 203
ID_E_RAB_MODIFY_ITEM_BEARER_MOD_CONF = 204



PROC_PAGING = 10



PROC_UE_CONTEXT_RELEASE_REQUEST = 18



PROC_UE_CONTEXT_RELEASE = 23



PROC_HANDOVER_PREPARATION = 0



PROC_HANDOVER_RESOURCE_ALLOCATION = 1



PROC_HANDOVER_NOTIFICATION = 2



PROC_PATH_SWITCH_REQUEST = 3



PROC_ENB_STATUS_TRANSFER = 24



PROC_MME_STATUS_TRANSFER = 25







ID_MME_UE_S1AP_ID = 0



ID_HANDOVER_TYPE = 1



ID_CAUSE = 2



ID_TARGET_ID = 4



ID_ENB_UE_S1AP_ID = 8



ID_E_RAB_ADMITTED_LIST = 18



ID_E_RAB_TO_BE_SWITCHED_DL_LIST = 22



ID_E_RAB_TO_BE_SWITCHED_DL_ITEM = 23



ID_E_RAB_TO_BE_SETUP_LIST_CTXT_SU_REQ = 24



ID_NAS_PDU = 26



ID_SECURITY_CONTEXT = 40



ID_UE_PAGING_ID = 43



ID_TAI_LIST = 46



ID_TAI_ITEM = 47



ID_E_RAB_SETUP_LIST_CTXT_SU_RES = 51



ID_E_RAB_TO_BE_SETUP_LIST_HO_REQ = 53



ID_UE_AGGREGATE_MAX_BITRATE = 66



ID_TAI = 67



ID_SECURITY_KEY = 73



ID_UE_IDENTITY_INDEX_VALUE = 80



ID_SOURCE_MME_UE_S1AP_ID = 88



ID_ENB_STATUS_TRANSFER_CONTAINER = 90



ID_UE_S1AP_IDS = 99



ID_EUTRAN_CGI = 100



ID_SOURCE_TO_TARGET_CONTAINER = 104



ID_UE_SECURITY_CAPABILITIES = 107



ID_CN_DOMAIN = 109



ID_TARGET_TO_SOURCE_CONTAINER = 123



ID_RRC_ESTABLISHMENT_CAUSE = 134



ID_CAUSE = 2



ID_ENB_UE_S1AP_ID = 8



ID_NAS_PDU = 26



ID_UE_PAGING_ID = 43



ID_TAI_LIST = 46



ID_TAI_ITEM = 47



ID_TAI = 67



ID_EUTRAN_CGI = 100



ID_UE_IDENTITY_INDEX_VALUE = 80



ID_UE_S1AP_IDS = 99



ID_CN_DOMAIN = 109



ID_RRC_ESTABLISHMENT_CAUSE = 134



ID_UE_AGGREGATE_MAX_BITRATE = 66



ID_E_RAB_TO_BE_SETUP_LIST_CTXT_SU_REQ = 24



ID_E_RAB_SETUP_LIST_CTXT_SU_RES = 51



ID_UE_SECURITY_CAPABILITIES = 107



ID_SECURITY_KEY = 73











def plmn_to_bytes(mcc: str, mnc: str) -> bytes:



    """Encode MCC and MNC to 3-byte 3GPP BCD format (TS 36.413 §9.2.3.8)."""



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











def bytes_to_plmn(b: bytes) -> str:



    """Decode 3-byte 3GPP BCD to MCC+MNC string."""



    if len(b) != 3:



        raise ValueError(f"PLMN bytes must be 3 octets, got {len(b)}")



    d1 = b[0] & 0x0F



    d2 = (b[0] >> 4) & 0x0F



    d3 = b[1] & 0x0F



    m3 = (b[1] >> 4) & 0x0F



    m1 = b[2] & 0x0F



    m2 = (b[2] >> 4) & 0x0F



    mcc = f"{d1}{d2}{d3}"



    mnc = f"{m1}{m2}" if m3 == 0x0F else f"{m1}{m2}{m3}"



    return f"{mcc}{mnc}"











def build_initial_ue_message(



    enb_ue_s1ap_id: int,



    nas_pdu: bytes,



    plmn_id: bytes = b"\x00\xf1\x10",



    tac: int = 1,



    cell_id: int = 1,



    rrc_cause: str = "mo-Signalling",



) -> bytes:



    """Encode S1AP InitialUEMessage (TS 36.413 §9.1.7.1).







    Args:



        enb_ue_s1ap_id: Integer (0..16777215).



        nas_pdu: Raw NAS PDU bytes (e.g. Attach Request).



        plmn_id: 3-octet PLMN ID.



        tac: 16-bit Tracking Area Code.



        cell_id: 28-bit Cell Identity.



        rrc_cause: RRC establishment cause.







    Returns:



        APER encoded S1AP PDU bytes.



    """



    with _ASN1_LOCK:



        val = (



            "initiatingMessage",



            {



                "procedureCode": PROC_INITIAL_UE_MESSAGE,



                "criticality": "ignore",



                "value": (



                    "InitialUEMessage",



                    {



                        "protocolIEs": [



                            {



                                "id": ID_ENB_UE_S1AP_ID,



                                "criticality": "reject",



                                "value": ("ENB-UE-S1AP-ID", enb_ue_s1ap_id),



                            },



                            {



                                "id": ID_NAS_PDU,



                                "criticality": "reject",



                                "value": ("NAS-PDU", nas_pdu),



                            },



                            {



                                "id": ID_TAI,



                                "criticality": "reject",



                                "value": (



                                    "TAI",



                                    {



                                        "pLMNidentity": plmn_id,



                                        "tAC": tac.to_bytes(2, "big"),



                                    },



                                ),



                            },



                            {



                                "id": ID_EUTRAN_CGI,



                                "criticality": "ignore",



                                "value": (



                                    "EUTRAN-CGI",



                                    {



                                        "pLMNidentity": plmn_id,



                                        "cell-ID": (cell_id & 0x0FFFFFFF, 28),



                                    },



                                ),



                            },



                            {



                                "id": ID_RRC_ESTABLISHMENT_CAUSE,



                                "criticality": "ignore",



                                "value": ("RRC-Establishment-Cause", rrc_cause),



                            },



                        ]



                    },



                ),



            },



        )



        PDU.set_val(val)



        return PDU.to_aper()











def build_downlink_nas_transport(



    mme_ue_s1ap_id: int,



    enb_ue_s1ap_id: int,



    nas_pdu: bytes,



) -> bytes:



    """Encode S1AP DownlinkNASTransport (TS 36.413 §9.1.7.2).







    Args:



        mme_ue_s1ap_id: Integer allocated by MME.



        enb_ue_s1ap_id: Integer allocated by eNB.



        nas_pdu: Raw NAS PDU bytes (e.g. Authentication Request, Security Mode Command).







    Returns:



        APER encoded S1AP PDU bytes.



    """



    with _ASN1_LOCK:



        val = (



            "initiatingMessage",



            {



                "procedureCode": PROC_DOWNLINK_NAS_TRANSPORT,



                "criticality": "ignore",



                "value": (



                    "DownlinkNASTransport",



                    {



                        "protocolIEs": [



                            {



                                "id": ID_MME_UE_S1AP_ID,



                                "criticality": "reject",



                                "value": ("MME-UE-S1AP-ID", mme_ue_s1ap_id),



                            },



                            {



                                "id": ID_ENB_UE_S1AP_ID,



                                "criticality": "reject",



                                "value": ("ENB-UE-S1AP-ID", enb_ue_s1ap_id),



                            },



                            {



                                "id": ID_NAS_PDU,



                                "criticality": "reject",



                                "value": ("NAS-PDU", nas_pdu),



                            },



                        ]



                    },



                ),



            },



        )



        PDU.set_val(val)



        return PDU.to_aper()











def build_uplink_nas_transport(



    enb_ue_s1ap_id: int,



    mme_ue_s1ap_id: int,



    nas_pdu: bytes,



    plmn_id: bytes = b"\x00\xf1\x10",



    tac: int = 1,



    cell_id: int = 1,



) -> bytes:



    """Encode S1AP UplinkNASTransport (TS 36.413 §9.1.7.3).







    Args:



        enb_ue_s1ap_id: Integer allocated by eNB.



        mme_ue_s1ap_id: Integer allocated by MME.



        nas_pdu: Raw NAS PDU bytes (e.g. Authentication Response, Security Mode Complete).







    Returns:



        APER encoded S1AP PDU bytes.



    """



    with _ASN1_LOCK:



        val = (



            "initiatingMessage",



            {



                "procedureCode": PROC_UPLINK_NAS_TRANSPORT,



                "criticality": "ignore",



                "value": (



                    "UplinkNASTransport",



                    {



                        "protocolIEs": [



                            {



                                "id": ID_MME_UE_S1AP_ID,



                                "criticality": "reject",



                                "value": ("MME-UE-S1AP-ID", mme_ue_s1ap_id),



                            },



                            {



                                "id": ID_ENB_UE_S1AP_ID,



                                "criticality": "reject",



                                "value": ("ENB-UE-S1AP-ID", enb_ue_s1ap_id),



                            },



                            {



                                "id": ID_NAS_PDU,



                                "criticality": "reject",



                                "value": ("NAS-PDU", nas_pdu),



                            },



                            {



                                "id": ID_EUTRAN_CGI,



                                "criticality": "ignore",



                                "value": (



                                    "EUTRAN-CGI",



                                    {



                                        "pLMNidentity": plmn_id,



                                        "cell-ID": (cell_id & 0x0FFFFFFF, 28),



                                    },



                                ),



                            },



                            {



                                "id": ID_TAI,



                                "criticality": "ignore",



                                "value": (



                                    "TAI",



                                    {



                                        "pLMNidentity": plmn_id,



                                        "tAC": tac.to_bytes(2, "big"),



                                    },



                                ),



                            },



                        ]



                    },



                ),



            },



        )



        PDU.set_val(val)



        return PDU.to_aper()











def build_initial_context_setup_request(



    mme_ue_s1ap_id: int,



    enb_ue_s1ap_id: int,



    erab_id: int = 5,



    qci: int = 9,



    sgw_ip: str = "127.0.0.22",



    sgw_teid: int = 1001,



    nas_pdu: Optional[bytes] = None,



    k_enb: Optional[bytes] = None,



    dl_ambr: int = 100000000,



    ul_ambr: int = 50000000,



) -> bytes:



    """Encode S1AP InitialContextSetupRequest (TS 36.413 §9.1.4.1)."""



    sgw_ip_int = int.from_bytes(bytes([int(x) for x in sgw_ip.split(".")]), "big")



    k_enb_int = int.from_bytes(k_enb or (b"\xaa" * 32), "big")



    teid_bytes = sgw_teid.to_bytes(4, "big")







    with _ASN1_LOCK:



        val = (



            "initiatingMessage",



            {



                "procedureCode": PROC_INITIAL_CONTEXT_SETUP,



                "criticality": "reject",



                "value": (



                    "InitialContextSetupRequest",



                    {



                        "protocolIEs": [



                            {"id": ID_MME_UE_S1AP_ID, "criticality": "reject", "value": ("MME-UE-S1AP-ID", mme_ue_s1ap_id)},



                            {"id": ID_ENB_UE_S1AP_ID, "criticality": "reject", "value": ("ENB-UE-S1AP-ID", enb_ue_s1ap_id)},



                            {



                                "id": ID_UE_AGGREGATE_MAX_BITRATE,



                                "criticality": "reject",



                                "value": (



                                    "UEAggregateMaximumBitrate",



                                    {



                                        "uEaggregateMaximumBitRateDL": dl_ambr,



                                        "uEaggregateMaximumBitRateUL": ul_ambr,



                                    },



                                ),



                            },



                            {



                                "id": ID_E_RAB_TO_BE_SETUP_LIST_CTXT_SU_REQ,



                                "criticality": "reject",



                                "value": (



                                    "E-RABToBeSetupListCtxtSUReq",



                                    [



                                        {



                                            "id": 52,



                                            "criticality": "reject",



                                            "value": (



                                                "E-RABToBeSetupItemCtxtSUReq",



                                                {



                                                    "e-RAB-ID": erab_id,



                                                    "e-RABlevelQoSParameters": {



                                                        "qCI": qci,



                                                        "allocationRetentionPriority": {



                                                            "priorityLevel": 1,



                                                            "pre-emptionCapability": "shall-not-trigger-pre-emption",



                                                            "pre-emptionVulnerability": "not-pre-emptable",



                                                        },



                                                    },



                                                    "transportLayerAddress": (sgw_ip_int, 32),



                                                    "gTP-TEID": teid_bytes,



                                                    "nAS-PDU": nas_pdu or b"",



                                                },



                                            ),



                                        }



                                    ],



                                ),



                            },



                            {



                                "id": ID_UE_SECURITY_CAPABILITIES,



                                "criticality": "reject",



                                "value": (



                                    "UESecurityCapabilities",



                                    {



                                        "encryptionAlgorithms": (0b1100000000000000, 16),



                                        "integrityProtectionAlgorithms": (0b1100000000000000, 16),



                                    },



                                ),



                            },



                            {



                                "id": ID_SECURITY_KEY,



                                "criticality": "reject",



                                "value": ("SecurityKey", (k_enb_int, 256)),



                            },



                        ]



                    },



                ),



            },



        )



        PDU.set_val(val)



        return PDU.to_aper()











def build_initial_context_setup_response(



    mme_ue_s1ap_id: int,



    enb_ue_s1ap_id: int,



    erab_id: int = 5,



    enb_ip: str = "127.0.0.20",



    enb_teid: int = 2001,



) -> bytes:



    """Encode S1AP InitialContextSetupResponse (TS 36.413 §9.1.4.2)."""



    enb_ip_int = int.from_bytes(bytes([int(x) for x in enb_ip.split(".")]), "big")



    teid_bytes = enb_teid.to_bytes(4, "big")







    with _ASN1_LOCK:



        val = (



            "successfulOutcome",



            {



                "procedureCode": PROC_INITIAL_CONTEXT_SETUP,



                "criticality": "reject",



                "value": (



                    "InitialContextSetupResponse",



                    {



                        "protocolIEs": [



                            {"id": ID_MME_UE_S1AP_ID, "criticality": "ignore", "value": ("MME-UE-S1AP-ID", mme_ue_s1ap_id)},



                            {"id": ID_ENB_UE_S1AP_ID, "criticality": "ignore", "value": ("ENB-UE-S1AP-ID", enb_ue_s1ap_id)},



                            {



                                "id": ID_E_RAB_SETUP_LIST_CTXT_SU_RES,



                                "criticality": "ignore",



                                "value": (



                                    "E-RABSetupListCtxtSURes",



                                    [



                                        {



                                            "id": 50,



                                            "criticality": "ignore",



                                            "value": (



                                                "E-RABSetupItemCtxtSURes",



                                                {



                                                    "e-RAB-ID": erab_id,



                                                    "transportLayerAddress": (enb_ip_int, 32),



                                                    "gTP-TEID": teid_bytes,



                                                },



                                            ),



                                        }



                                    ],



                                ),



                            },



                        ]



                    },



                ),



            },



        )



        PDU.set_val(val)



        return PDU.to_aper()











def decode_s1ap_pdu(raw: bytes) -> Dict[str, Any]:



    """Decode S1AP PDU from APER bytes into a structured dict."""



    with _ASN1_LOCK:



        PDU.from_aper(raw)



        val = PDU.get_val()







    pdu_type, msg_body = val



    proc_code = msg_body.get("procedureCode")



    msg_name, msg_content = msg_body.get("value", (None, {}))



    ies = msg_content.get("protocolIEs", []) if isinstance(msg_content, dict) else []







    extracted_ies: Dict[int, Any] = {}



    for ie in ies:



        ie_id = ie.get("id")



        ie_val = ie.get("value", (None, None))[1]



        extracted_ies[ie_id] = ie_val







    result: Dict[str, Any] = {



        "pdu_type": pdu_type,



        "procedure_code": proc_code,



        "message_name": msg_name,



        "ies": extracted_ies,



        "enb_ue_s1ap_id": extracted_ies.get(ID_ENB_UE_S1AP_ID),



        "mme_ue_s1ap_id": extracted_ies.get(ID_MME_UE_S1AP_ID),



        "nas_pdu": bytes(extracted_ies[ID_NAS_PDU]) if ID_NAS_PDU in extracted_ies else None,



        "rrc_establishment_cause": extracted_ies.get(ID_RRC_ESTABLISHMENT_CAUSE),



    }







    if ID_TAI in extracted_ies:



        tai_info = extracted_ies[ID_TAI]



        result["plmn"] = bytes_to_plmn(tai_info.get("pLMNidentity", b"\x00\xf1\x10"))



        tac_bytes = tai_info.get("tAC", b"\x00\x00")



        result["tac"] = int.from_bytes(tac_bytes, "big")







    if ID_EUTRAN_CGI in extracted_ies:



        cgi_info = extracted_ies[ID_EUTRAN_CGI]



        cell_id_val, _ = cgi_info.get("cell-ID", (0, 28))



        result["cell_id"] = cell_id_val







    if ID_SECURITY_KEY in extracted_ies:



        sk_val, _ = extracted_ies[ID_SECURITY_KEY]



        result["k_enb"] = sk_val.to_bytes(32, "big")







    if ID_E_RAB_TO_BE_SETUP_LIST_CTXT_SU_REQ in extracted_ies:



        erab_list = extracted_ies[ID_E_RAB_TO_BE_SETUP_LIST_CTXT_SU_REQ]



        if isinstance(erab_list, list) and erab_list:



            item = erab_list[0].get("value", (None, {}))[1]



            result["erab_id"] = item.get("e-RAB-ID")



            tla_val, _ = item.get("transportLayerAddress", (0, 32))



            result["sgw_ip"] = ".".join(str((tla_val >> (8 * (3 - i))) & 0xFF) for i in range(4))



            result["sgw_teid"] = int.from_bytes(item.get("gTP-TEID", b"\x00\x00\x00\x00"), "big")



            if item.get("nAS-PDU"):



                result["nas_pdu"] = bytes(item.get("nAS-PDU"))







    if ID_E_RAB_SETUP_LIST_CTXT_SU_RES in extracted_ies:



        erab_res_list = extracted_ies[ID_E_RAB_SETUP_LIST_CTXT_SU_RES]



        if isinstance(erab_res_list, list) and erab_res_list:



            item = erab_res_list[0].get("value", (None, {}))[1]



            result["erab_id"] = item.get("e-RAB-ID")



            tla_val, _ = item.get("transportLayerAddress", (0, 32))



            result["enb_ip"] = ".".join(str((tla_val >> (8 * (3 - i))) & 0xFF) for i in range(4))



            result["enb_teid"] = int.from_bytes(item.get("gTP-TEID", b"\x00\x00\x00\x00"), "big")







    if ID_UE_S1AP_IDS in extracted_ies:



        ue_ids = extracted_ies[ID_UE_S1AP_IDS]



        if isinstance(ue_ids, tuple):



            if ue_ids[0] == "mME-UE-S1AP-ID":



                result["mme_ue_s1ap_id"] = ue_ids[1]



            elif ue_ids[0] in ("uE-S1AP-ID-pair", "ue-S1AP-ID-pair"):



                pair = ue_ids[1]



                result["mme_ue_s1ap_id"] = pair.get("mME-UE-S1AP-ID")



                result["enb_ue_s1ap_id"] = pair.get("eNB-UE-S1AP-ID")







    if ID_CAUSE in extracted_ies:



        cause_val = extracted_ies[ID_CAUSE]



        if isinstance(cause_val, tuple):



            result["cause_group"] = cause_val[0]



            result["cause_value"] = cause_val[1]







    if ID_UE_PAGING_ID in extracted_ies:



        pag_id = extracted_ies[ID_UE_PAGING_ID]



        if isinstance(pag_id, tuple) and pag_id[0] == "s-TMSI":



            s_tmsi = pag_id[1]



            result["mmec"] = int.from_bytes(s_tmsi.get("mMEC", b"\x00"), "big")



            result["m_tmsi"] = int.from_bytes(s_tmsi.get("m-TMSI", b"\x00\x00\x00\x00"), "big")







    if ID_SOURCE_MME_UE_S1AP_ID in extracted_ies:



        result["source_mme_ue_s1ap_id"] = extracted_ies[ID_SOURCE_MME_UE_S1AP_ID]







    if ID_HANDOVER_TYPE in extracted_ies:



        result["handover_type"] = extracted_ies[ID_HANDOVER_TYPE]







    if ID_TARGET_ID in extracted_ies:



        target_id_val = extracted_ies[ID_TARGET_ID]
        result["target_id"] = target_id_val
        if isinstance(target_id_val, tuple) and target_id_val[0] == "targeteNB-ID":
            enb_id_tuple = target_id_val[1].get("global-ENB-ID", {}).get("eNB-ID")
            if enb_id_tuple and isinstance(enb_id_tuple, tuple) and isinstance(enb_id_tuple[1], tuple):
                result["target_cell_id"] = enb_id_tuple[1][0]







    if ID_SOURCE_TO_TARGET_CONTAINER in extracted_ies:



        result["source_to_target_container"] = bytes(extracted_ies[ID_SOURCE_TO_TARGET_CONTAINER])







    if ID_TARGET_TO_SOURCE_CONTAINER in extracted_ies:



        result["target_to_source_container"] = bytes(extracted_ies[ID_TARGET_TO_SOURCE_CONTAINER])







    if ID_ENB_STATUS_TRANSFER_CONTAINER in extracted_ies:



        result["status_transfer_container"] = extracted_ies[ID_ENB_STATUS_TRANSFER_CONTAINER]







    if ID_E_RAB_TO_BE_SWITCHED_DL_LIST in extracted_ies:



        sw_list = extracted_ies[ID_E_RAB_TO_BE_SWITCHED_DL_LIST]



        if isinstance(sw_list, list) and sw_list:



            item = sw_list[0].get("value", (None, {}))[1]



            result["erab_id"] = item.get("e-RAB-ID")



            tla_val, _ = item.get("transportLayerAddress", (0, 32))



            result["enb_ip"] = ".".join(str((tla_val >> (8 * (3 - i))) & 0xFF) for i in range(4))



            result["enb_teid"] = int.from_bytes(item.get("gTP-TEID", b"\x00\x00\x00\x00"), "big")







    if ID_E_RAB_TO_BE_SETUP_LIST_HO_REQ in extracted_ies:



        ho_list = extracted_ies[ID_E_RAB_TO_BE_SETUP_LIST_HO_REQ]



        if isinstance(ho_list, list) and ho_list:



            item = ho_list[0].get("value", (None, {}))[1]



            result["erab_id"] = item.get("e-RAB-ID")



            tla_val, _ = item.get("transportLayerAddress", (0, 32))



            result["sgw_ip"] = ".".join(str((tla_val >> (8 * (3 - i))) & 0xFF) for i in range(4))



            result["sgw_teid"] = int.from_bytes(item.get("gTP-TEID", b"\x00\x00\x00\x00"), "big")



            qos = item.get("e-RABlevelQosParameters", {})



            result["qci"] = qos.get("qCI")







    if ID_E_RAB_ADMITTED_LIST in extracted_ies:



        adm_list = extracted_ies[ID_E_RAB_ADMITTED_LIST]



        if isinstance(adm_list, list) and adm_list:



            item = adm_list[0].get("value", (None, {}))[1]



            result["erab_id"] = item.get("e-RAB-ID")



            tla_val, _ = item.get("transportLayerAddress", (0, 32))



            result["enb_ip"] = ".".join(str((tla_val >> (8 * (3 - i))) & 0xFF) for i in range(4))



            result["enb_teid"] = int.from_bytes(item.get("gTP-TEID", b"\x00\x00\x00\x00"), "big")







    if ID_E_RAB_TO_BE_SETUP_LIST_BEARER_SU_REQ in extracted_ies:
        erab_list = extracted_ies[ID_E_RAB_TO_BE_SETUP_LIST_BEARER_SU_REQ]
        if isinstance(erab_list, list) and erab_list:
            item = erab_list[0].get("value", (None, {}))[1]
            result["erab_id"] = item.get("e-RAB-ID")
            tla_val, _ = item.get("transportLayerAddress", (0, 32))
            result["sgw_ip"] = ".".join(str((tla_val >> (8 * (3 - i))) & 0xFF) for i in range(4))
            result["sgw_teid"] = int.from_bytes(item.get("gTP-TEID", b"\x00\x00\x00\x00"), "big")
            qos = item.get("e-RABlevelQoSParameters", {})
            result["qci"] = qos.get("qCI")
            if item.get("nAS-PDU"):
                result["nas_pdu"] = bytes(item.get("nAS-PDU"))

    if ID_E_RAB_SETUP_LIST_BEARER_SU_RES in extracted_ies:
        erab_res = extracted_ies[ID_E_RAB_SETUP_LIST_BEARER_SU_RES]
        if isinstance(erab_res, list) and erab_res:
            item = erab_res[0].get("value", (None, {}))[1]
            result["erab_id"] = item.get("e-RAB-ID")
            tla_val, _ = item.get("transportLayerAddress", (0, 32))
            result["enb_ip"] = ".".join(str((tla_val >> (8 * (3 - i))) & 0xFF) for i in range(4))
            result["enb_teid"] = int.from_bytes(item.get("gTP-TEID", b"\x00\x00\x00\x00"), "big")

    if ID_E_RAB_TO_BE_RELEASED_LIST in extracted_ies:
        rel_list = extracted_ies[ID_E_RAB_TO_BE_RELEASED_LIST]
        if isinstance(rel_list, list) and rel_list:
            item = rel_list[0].get("value", (None, {}))[1]
            result["erab_id"] = item.get("e-RAB-ID")
            cause_val = item.get("cause")
            if isinstance(cause_val, tuple):
                result["cause_group"] = cause_val[0]
                result["cause_value"] = cause_val[1]

    if ID_E_RAB_RELEASE_LIST_BEARER_REL_COMP in extracted_ies:
        rel_comp = extracted_ies[ID_E_RAB_RELEASE_LIST_BEARER_REL_COMP]
        if isinstance(rel_comp, list) and rel_comp:
            item = rel_comp[0].get("value", (None, {}))[1]
            result["erab_id"] = item.get("e-RAB-ID")

    return result











def build_ue_context_release_request(



    mme_ue_s1ap_id: int,



    enb_ue_s1ap_id: int,



    cause_group: str = "radioNetwork",



    cause_value: str = "user-inactivity",



) -> bytes:



    """Encode S1AP UEContextReleaseRequest per TS 36.413 §9.1.4.15."""



    with _ASN1_LOCK:



        val = (



            "initiatingMessage",



            {



                "procedureCode": PROC_UE_CONTEXT_RELEASE_REQUEST,



                "criticality": "ignore",



                "value": (



                    "UEContextReleaseRequest",



                    {



                        "protocolIEs": [



                            {"id": ID_MME_UE_S1AP_ID, "criticality": "reject", "value": ("MME-UE-S1AP-ID", mme_ue_s1ap_id)},



                            {"id": ID_ENB_UE_S1AP_ID, "criticality": "reject", "value": ("ENB-UE-S1AP-ID", enb_ue_s1ap_id)},



                            {"id": ID_CAUSE, "criticality": "ignore", "value": ("Cause", (cause_group, cause_value))},



                        ]



                    },



                ),



            },



        )



        PDU.set_val(val)



        return PDU.to_aper()











def build_ue_context_release_command(



    mme_ue_s1ap_id: int,



    enb_ue_s1ap_id: Optional[int] = None,



    cause_group: str = "nas",



    cause_value: str = "normal-release",



) -> bytes:



    """Encode S1AP UEContextReleaseCommand per TS 36.413 §9.1.4.16."""



    with _ASN1_LOCK:



        if enb_ue_s1ap_id is not None:



            ue_s1ap_ids = (



                "UE-S1AP-IDs",



                (



                    "uE-S1AP-ID-pair",



                    {



                        "mME-UE-S1AP-ID": mme_ue_s1ap_id,



                        "eNB-UE-S1AP-ID": enb_ue_s1ap_id,



                    },



                ),



            )



        else:



            ue_s1ap_ids = ("UE-S1AP-IDs", ("mME-UE-S1AP-ID", mme_ue_s1ap_id))







        val = (



            "initiatingMessage",



            {



                "procedureCode": PROC_UE_CONTEXT_RELEASE,



                "criticality": "reject",



                "value": (



                    "UEContextReleaseCommand",



                    {



                        "protocolIEs": [



                            {"id": ID_UE_S1AP_IDS, "criticality": "reject", "value": ue_s1ap_ids},



                            {"id": ID_CAUSE, "criticality": "ignore", "value": ("Cause", (cause_group, cause_value))},



                        ]



                    },



                ),



            },



        )



        PDU.set_val(val)



        return PDU.to_aper()











def build_ue_context_release_complete(



    mme_ue_s1ap_id: int,



    enb_ue_s1ap_id: int,



) -> bytes:



    """Encode S1AP UEContextReleaseComplete per TS 36.413 §9.1.4.17."""



    with _ASN1_LOCK:



        val = (



            "successfulOutcome",



            {



                "procedureCode": PROC_UE_CONTEXT_RELEASE,



                "criticality": "ignore",



                "value": (



                    "UEContextReleaseComplete",



                    {



                        "protocolIEs": [



                            {"id": ID_MME_UE_S1AP_ID, "criticality": "ignore", "value": ("MME-UE-S1AP-ID", mme_ue_s1ap_id)},



                            {"id": ID_ENB_UE_S1AP_ID, "criticality": "ignore", "value": ("ENB-UE-S1AP-ID", enb_ue_s1ap_id)},



                        ]



                    },



                ),



            },



        )



        PDU.set_val(val)



        return PDU.to_aper()











def build_paging(



    ue_identity_index: int = 123,



    mmec: int = 1,



    m_tmsi: int = 1,



    mcc: str = "001",



    mnc: str = "01",



    tac: int = 1,



) -> bytes:



    """Encode S1AP Paging per TS 36.413 §9.1.6."""



    with _ASN1_LOCK:



        plmn_b = plmn_to_bytes(mcc, mnc)



        val = (



            "initiatingMessage",



            {



                "procedureCode": PROC_PAGING,



                "criticality": "ignore",



                "value": (



                    "Paging",



                    {



                        "protocolIEs": [



                            {"id": ID_UE_IDENTITY_INDEX_VALUE, "criticality": "ignore", "value": ("UEIdentityIndexValue", (ue_identity_index, 10))},



                            {"id": ID_UE_PAGING_ID, "criticality": "ignore", "value": ("UEPagingID", ("s-TMSI", {"mMEC": bytes([mmec & 0xFF]), "m-TMSI": m_tmsi.to_bytes(4, "big")}))},



                            {"id": ID_CN_DOMAIN, "criticality": "ignore", "value": ("CNDomain", "ps")},



                            {"id": ID_TAI_LIST, "criticality": "ignore", "value": ("TAIList", [{"id": ID_TAI_ITEM, "criticality": "ignore", "value": ("TAIItem", {"tAI": {"pLMNidentity": plmn_b, "tAC": tac.to_bytes(2, "big")}})}])},



                        ]



                    },



                ),



            },



        )



        PDU.set_val(val)



        return PDU.to_aper()











def build_source_to_target_container(



    rrc_container: bytes = b"\x22\x08\x00",



    target_cell_id: int = 2,



    mcc: str = "001",



    mnc: str = "01",



) -> bytes:



    """Encode SourceeNB-ToTargeteNB-TransparentContainer (TS 36.413 §9.2.1.56)."""



    plmn_b = plmn_to_bytes(mcc, mnc)



    with _ASN1_LOCK:



        c = s1ap.S1AP_IEs.SourceeNB_ToTargeteNB_TransparentContainer



        val_c = {



            "rRC-Container": rrc_container,



            "targetCell-ID": {"pLMNidentity": plmn_b, "cell-ID": (target_cell_id & 0x0FFFFFFF, 28)},



            "uE-HistoryInformation": [



                ("e-UTRAN-Cell", {"global-Cell-ID": {"pLMNidentity": plmn_b, "cell-ID": (1, 28)}, "cellType": {"cell-Size": "verysmall"}, "time-UE-StayedInCell": 100})



            ],



        }



        c.set_val(val_c)



        return c.to_aper()











def build_handover_required(



    mme_ue_s1ap_id: int,



    enb_ue_s1ap_id: int,



    target_cell_id: int = 2,



    mcc: str = "001",



    mnc: str = "01",



    tac: int = 1,



    source_to_target_container: Optional[bytes] = None,



) -> bytes:



    """Encode S1AP HandoverRequired (TS 36.413 §9.1.5.1)."""



    plmn_b = plmn_to_bytes(mcc, mnc)



    container = source_to_target_container or build_source_to_target_container(target_cell_id=target_cell_id, mcc=mcc, mnc=mnc)



    with _ASN1_LOCK:



        val = (



            "initiatingMessage",



            {



                "procedureCode": PROC_HANDOVER_PREPARATION,



                "criticality": "reject",



                "value": (



                    "HandoverRequired",



                    {



                        "protocolIEs": [



                            {"id": ID_MME_UE_S1AP_ID, "criticality": "reject", "value": ("MME-UE-S1AP-ID", mme_ue_s1ap_id)},



                            {"id": ID_ENB_UE_S1AP_ID, "criticality": "reject", "value": ("ENB-UE-S1AP-ID", enb_ue_s1ap_id)},



                            {"id": ID_HANDOVER_TYPE, "criticality": "reject", "value": ("HandoverType", "intralte")},



                            {"id": ID_CAUSE, "criticality": "ignore", "value": ("Cause", ("radioNetwork", "handover-desirable-for-radio-reason"))},



                            {"id": ID_TARGET_ID, "criticality": "reject", "value": ("TargetID", ("targeteNB-ID", {"global-ENB-ID": {"pLMNidentity": plmn_b, "eNB-ID": ("macroENB-ID", (target_cell_id, 20))}, "selected-TAI": {"pLMNidentity": plmn_b, "tAC": tac.to_bytes(2, "big")}}))},



                            {"id": ID_SOURCE_TO_TARGET_CONTAINER, "criticality": "reject", "value": ("Source-ToTarget-TransparentContainer", container)},



                        ]



                    }



                ),



            },



        )



        PDU.set_val(val)



        return PDU.to_aper()











def build_target_to_source_container(rrc_container: bytes = b"\x22\x08\x00") -> bytes:



    """Encode TargeteNB-ToSourceeNB-TransparentContainer (TS 36.413 §9.2.1.57)."""



    with _ASN1_LOCK:



        c = s1ap.S1AP_IEs.TargeteNB_ToSourceeNB_TransparentContainer



        c.set_val({"rRC-Container": rrc_container})



        return c.to_aper()











def build_handover_command(



    mme_ue_s1ap_id: int,



    enb_ue_s1ap_id: int,



    target_to_source_container: Optional[bytes] = None,



) -> bytes:



    """Encode S1AP HandoverCommand (TS 36.413 §9.1.5.2)."""



    container = target_to_source_container or build_target_to_source_container()



    with _ASN1_LOCK:



        val = (



            "successfulOutcome",



            {



                "procedureCode": PROC_HANDOVER_PREPARATION,



                "criticality": "reject",



                "value": (



                    "HandoverCommand",



                    {



                        "protocolIEs": [



                            {"id": ID_MME_UE_S1AP_ID, "criticality": "reject", "value": ("MME-UE-S1AP-ID", mme_ue_s1ap_id)},



                            {"id": ID_ENB_UE_S1AP_ID, "criticality": "reject", "value": ("ENB-UE-S1AP-ID", enb_ue_s1ap_id)},



                            {"id": ID_HANDOVER_TYPE, "criticality": "reject", "value": ("HandoverType", "intralte")},



                            {"id": ID_TARGET_TO_SOURCE_CONTAINER, "criticality": "reject", "value": ("Target-ToSource-TransparentContainer", container)},



                        ]



                    }



                ),



            },



        )



        PDU.set_val(val)



        return PDU.to_aper()











def build_handover_request(



    mme_ue_s1ap_id: int,



    erab_id: int = 5,



    qci: int = 9,



    sgw_ip: str = "127.0.0.22",



    sgw_teid: int = 1001,



    source_to_target_container: Optional[bytes] = None,



    dl_ambr: int = 100000000,



    ul_ambr: int = 50000000,



    k_enb_star: bytes = b"\xaa" * 32,



) -> bytes:



    """Encode S1AP HandoverRequest (TS 36.413 §9.1.5.3)."""



    sgw_ip_int = int.from_bytes(bytes([int(x) for x in sgw_ip.split(".")]), "big")



    container = source_to_target_container or build_source_to_target_container()



    with _ASN1_LOCK:



        val = (



            "initiatingMessage",



            {



                "procedureCode": PROC_HANDOVER_RESOURCE_ALLOCATION,



                "criticality": "reject",



                "value": (



                    "HandoverRequest",



                    {



                        "protocolIEs": [



                            {"id": ID_MME_UE_S1AP_ID, "criticality": "reject", "value": ("MME-UE-S1AP-ID", mme_ue_s1ap_id)},



                            {"id": ID_HANDOVER_TYPE, "criticality": "reject", "value": ("HandoverType", "intralte")},



                            {"id": ID_CAUSE, "criticality": "ignore", "value": ("Cause", ("radioNetwork", "handover-desirable-for-radio-reason"))},



                            {"id": ID_UE_AGGREGATE_MAX_BITRATE, "criticality": "reject", "value": ("UEAggregateMaximumBitrate", {"uEaggregateMaximumBitRateDL": dl_ambr, "uEaggregateMaximumBitRateUL": ul_ambr})},



                            {"id": ID_E_RAB_TO_BE_SETUP_LIST_HO_REQ, "criticality": "reject", "value": ("E-RABToBeSetupListHOReq", [



                                {"id": 27, "criticality": "reject", "value": ("E-RABToBeSetupItemHOReq", {



                                    "e-RAB-ID": erab_id,



                                    "transportLayerAddress": (sgw_ip_int, 32),



                                    "gTP-TEID": sgw_teid.to_bytes(4, "big"),



                                    "e-RABlevelQosParameters": {"qCI": qci, "allocationRetentionPriority": {"priorityLevel": 1, "pre-emptionCapability": "shall-not-trigger-pre-emption", "pre-emptionVulnerability": "not-pre-emptable"}},



                                })}



                            ])},



                            {"id": ID_SOURCE_TO_TARGET_CONTAINER, "criticality": "reject", "value": ("Source-ToTarget-TransparentContainer", container)},



                            {"id": ID_UE_SECURITY_CAPABILITIES, "criticality": "reject", "value": ("UESecurityCapabilities", {"encryptionAlgorithms": (0, 16), "integrityProtectionAlgorithms": (0x4000, 16)})},



                            {"id": ID_SECURITY_CONTEXT, "criticality": "reject", "value": ("SecurityContext", {"nextHopChainingCount": 0, "nextHopParameter": (int.from_bytes(k_enb_star, "big"), 256)})},



                        ]



                    }



                ),



            },



        )



        PDU.set_val(val)



        return PDU.to_aper()











def build_handover_request_ack(



    mme_ue_s1ap_id: int,



    enb_ue_s1ap_id: int,



    erab_id: int = 5,



    enb_ip: str = "127.0.0.30",



    enb_teid: int = 2001,



    target_to_source_container: Optional[bytes] = None,



) -> bytes:



    """Encode S1AP HandoverRequestAcknowledge (TS 36.413 §9.1.5.4)."""



    enb_ip_int = int.from_bytes(bytes([int(x) for x in enb_ip.split(".")]), "big")



    container = target_to_source_container or build_target_to_source_container()



    with _ASN1_LOCK:



        val = (



            "successfulOutcome",



            {



                "procedureCode": PROC_HANDOVER_RESOURCE_ALLOCATION,



                "criticality": "reject",



                "value": (



                    "HandoverRequestAcknowledge",



                    {



                        "protocolIEs": [



                            {"id": ID_MME_UE_S1AP_ID, "criticality": "ignore", "value": ("MME-UE-S1AP-ID", mme_ue_s1ap_id)},



                            {"id": ID_ENB_UE_S1AP_ID, "criticality": "ignore", "value": ("ENB-UE-S1AP-ID", enb_ue_s1ap_id)},



                            {"id": ID_E_RAB_ADMITTED_LIST, "criticality": "ignore", "value": ("E-RABAdmittedList", [



                                {"id": 20, "criticality": "ignore", "value": ("E-RABAdmittedItem", {



                                    "e-RAB-ID": erab_id,



                                    "transportLayerAddress": (enb_ip_int, 32),



                                    "gTP-TEID": enb_teid.to_bytes(4, "big"),



                                })}



                            ])},



                            {"id": ID_TARGET_TO_SOURCE_CONTAINER, "criticality": "reject", "value": ("Target-ToSource-TransparentContainer", container)},



                        ]



                    }



                ),



            },



        )



        PDU.set_val(val)



        return PDU.to_aper()











def build_enb_status_transfer(



    mme_ue_s1ap_id: int,



    enb_ue_s1ap_id: int,



    erab_id: int = 5,



    ul_pdcp_sn: int = 0,



    dl_pdcp_sn: int = 0,



) -> bytes:



    """Encode S1AP eNBStatusTransfer (TS 36.413 §9.1.5.7)."""



    with _ASN1_LOCK:



        container_val = {



            "bearers-SubjectToStatusTransferList": [



                {"id": 89, "criticality": "ignore", "value": ("Bearers-SubjectToStatusTransfer-Item", {



                    "e-RAB-ID": erab_id,



                    "uL-COUNTvalue": {"pDCP-SN": ul_pdcp_sn, "hFN": 0},



                    "dL-COUNTvalue": {"pDCP-SN": dl_pdcp_sn, "hFN": 0},



                })}



            ]



        }



        val = (



            "initiatingMessage",



            {



                "procedureCode": PROC_ENB_STATUS_TRANSFER,



                "criticality": "ignore",



                "value": (



                    "ENBStatusTransfer",



                    {



                        "protocolIEs": [



                            {"id": ID_MME_UE_S1AP_ID, "criticality": "reject", "value": ("MME-UE-S1AP-ID", mme_ue_s1ap_id)},



                            {"id": ID_ENB_UE_S1AP_ID, "criticality": "reject", "value": ("ENB-UE-S1AP-ID", enb_ue_s1ap_id)},



                            {"id": ID_ENB_STATUS_TRANSFER_CONTAINER, "criticality": "reject", "value": ("ENB-StatusTransfer-TransparentContainer", container_val)},



                        ]



                    }



                ),



            },



        )



        PDU.set_val(val)



        return PDU.to_aper()











def build_mme_status_transfer(



    mme_ue_s1ap_id: int,



    enb_ue_s1ap_id: int,



    erab_id: int = 5,



    ul_pdcp_sn: int = 0,



    dl_pdcp_sn: int = 0,



) -> bytes:



    """Encode S1AP MMEStatusTransfer (TS 36.413 §9.1.5.8)."""



    with _ASN1_LOCK:



        container_val = {



            "bearers-SubjectToStatusTransferList": [



                {"id": 89, "criticality": "ignore", "value": ("Bearers-SubjectToStatusTransfer-Item", {



                    "e-RAB-ID": erab_id,



                    "uL-COUNTvalue": {"pDCP-SN": ul_pdcp_sn, "hFN": 0},



                    "dL-COUNTvalue": {"pDCP-SN": dl_pdcp_sn, "hFN": 0},



                })}



            ]



        }



        val = (



            "initiatingMessage",



            {



                "procedureCode": PROC_MME_STATUS_TRANSFER,



                "criticality": "ignore",



                "value": (



                    "MMEStatusTransfer",



                    {



                        "protocolIEs": [



                            {"id": ID_MME_UE_S1AP_ID, "criticality": "reject", "value": ("MME-UE-S1AP-ID", mme_ue_s1ap_id)},



                            {"id": ID_ENB_UE_S1AP_ID, "criticality": "reject", "value": ("ENB-UE-S1AP-ID", enb_ue_s1ap_id)},



                            {"id": ID_ENB_STATUS_TRANSFER_CONTAINER, "criticality": "reject", "value": ("ENB-StatusTransfer-TransparentContainer", container_val)},



                        ]



                    }



                ),



            },



        )



        PDU.set_val(val)



        return PDU.to_aper()











def build_handover_notify(



    mme_ue_s1ap_id: int,



    enb_ue_s1ap_id: int,



    cell_id: int = 2,



    mcc: str = "001",



    mnc: str = "01",



    tac: int = 1,



) -> bytes:



    """Encode S1AP HandoverNotify (TS 36.413 §9.1.5.9)."""



    plmn_b = plmn_to_bytes(mcc, mnc)



    with _ASN1_LOCK:



        val = (



            "initiatingMessage",



            {



                "procedureCode": PROC_HANDOVER_NOTIFICATION,



                "criticality": "ignore",



                "value": (



                    "HandoverNotify",



                    {



                        "protocolIEs": [



                            {"id": ID_MME_UE_S1AP_ID, "criticality": "reject", "value": ("MME-UE-S1AP-ID", mme_ue_s1ap_id)},



                            {"id": ID_ENB_UE_S1AP_ID, "criticality": "reject", "value": ("ENB-UE-S1AP-ID", enb_ue_s1ap_id)},



                            {"id": ID_EUTRAN_CGI, "criticality": "ignore", "value": ("EUTRAN-CGI", {"pLMNidentity": plmn_b, "cell-ID": (cell_id & 0x0FFFFFFF, 28)})},



                            {"id": ID_TAI, "criticality": "ignore", "value": ("TAI", {"pLMNidentity": plmn_b, "tAC": tac.to_bytes(2, "big")})},



                        ]



                    }



                ),



            },



        )



        PDU.set_val(val)



        return PDU.to_aper()











def build_path_switch_request(



    enb_ue_s1ap_id: int,



    source_mme_ue_s1ap_id: int,



    erab_id: int = 5,



    enb_ip: str = "127.0.0.30",



    enb_teid: int = 2001,



    cell_id: int = 2,



    mcc: str = "001",



    mnc: str = "01",



    tac: int = 1,



) -> bytes:



    """Encode S1AP PathSwitchRequest (TS 36.413 §9.1.5.11)."""



    plmn_b = plmn_to_bytes(mcc, mnc)



    enb_ip_int = int.from_bytes(bytes([int(x) for x in enb_ip.split(".")]), "big")



    with _ASN1_LOCK:



        val = (



            "initiatingMessage",



            {



                "procedureCode": PROC_PATH_SWITCH_REQUEST,



                "criticality": "reject",



                "value": (



                    "PathSwitchRequest",



                    {



                        "protocolIEs": [



                            {"id": ID_ENB_UE_S1AP_ID, "criticality": "reject", "value": ("ENB-UE-S1AP-ID", enb_ue_s1ap_id)},



                            {"id": ID_E_RAB_TO_BE_SWITCHED_DL_LIST, "criticality": "reject", "value": ("E-RABToBeSwitchedDLList", [



                                {"id": ID_E_RAB_TO_BE_SWITCHED_DL_ITEM, "criticality": "reject", "value": ("E-RABToBeSwitchedDLItem", {



                                    "e-RAB-ID": erab_id,



                                    "transportLayerAddress": (enb_ip_int, 32),



                                    "gTP-TEID": enb_teid.to_bytes(4, "big"),



                                })}



                            ])},



                            {"id": ID_SOURCE_MME_UE_S1AP_ID, "criticality": "reject", "value": ("MME-UE-S1AP-ID", source_mme_ue_s1ap_id)},



                            {"id": ID_EUTRAN_CGI, "criticality": "ignore", "value": ("EUTRAN-CGI", {"pLMNidentity": plmn_b, "cell-ID": (cell_id & 0x0FFFFFFF, 28)})},



                            {"id": ID_TAI, "criticality": "ignore", "value": ("TAI", {"pLMNidentity": plmn_b, "tAC": tac.to_bytes(2, "big")})},



                            {"id": ID_UE_SECURITY_CAPABILITIES, "criticality": "ignore", "value": ("UESecurityCapabilities", {"encryptionAlgorithms": (0, 16), "integrityProtectionAlgorithms": (0x4000, 16)})},



                        ]



                    }



                ),



            },



        )



        PDU.set_val(val)



        return PDU.to_aper()











def build_path_switch_request_ack(



    mme_ue_s1ap_id: int,



    enb_ue_s1ap_id: int,



    k_enb_star: bytes = b"\xaa" * 32,
    erab_id: int = 5,
    **kwargs: Any,



) -> bytes:



    """Encode S1AP PathSwitchRequestAcknowledge (TS 36.413 §9.1.5.12)."""



    with _ASN1_LOCK:



        val = (



            "successfulOutcome",



            {



                "procedureCode": PROC_PATH_SWITCH_REQUEST,



                "criticality": "reject",



                "value": (



                    "PathSwitchRequestAcknowledge",



                    {



                        "protocolIEs": [



                            {"id": ID_MME_UE_S1AP_ID, "criticality": "ignore", "value": ("MME-UE-S1AP-ID", mme_ue_s1ap_id)},



                            {"id": ID_ENB_UE_S1AP_ID, "criticality": "ignore", "value": ("ENB-UE-S1AP-ID", enb_ue_s1ap_id)},



                            {"id": ID_SECURITY_CONTEXT, "criticality": "reject", "value": ("SecurityContext", {"nextHopChainingCount": 0, "nextHopParameter": (int.from_bytes(k_enb_star, "big"), 256)})},



                        ]



                    }



                ),



            },



        )



        PDU.set_val(val)



        return PDU.to_aper()







def build_e_rab_setup_request(

    mme_ue_s1ap_id: int,

    enb_ue_s1ap_id: int,

    erab_id: int = 6,

    qci: int = 1,

    sgw_ip: str = "127.0.0.22",

    sgw_teid: int = 1002,

    nas_pdu: Optional[bytes] = None,

) -> bytes:

    """Encode S1AP E-RABSetupRequest (TS 36.413 §9.1.3.1)."""

    sgw_ip_int = int.from_bytes(bytes([int(x) for x in sgw_ip.split(".")]), "big")

    if nas_pdu is None:

        from emu5g.epc.nas import build_activate_dedicated_eps_bearer_context_request, build_dl_nas_transport

        esm_bytes = build_activate_dedicated_eps_bearer_context_request(ebi=erab_id, qci=qci)

        nas_pdu = build_dl_nas_transport(esm_bytes)



    with _ASN1_LOCK:

        val = (

            "initiatingMessage",

            {

                "procedureCode": PROC_E_RAB_SETUP,

                "criticality": "reject",

                "value": (

                    "E-RABSetupRequest",

                    {

                        "protocolIEs": [

                            {"id": ID_MME_UE_S1AP_ID, "criticality": "reject", "value": ("MME-UE-S1AP-ID", mme_ue_s1ap_id)},

                            {"id": ID_ENB_UE_S1AP_ID, "criticality": "reject", "value": ("ENB-UE-S1AP-ID", enb_ue_s1ap_id)},

                            {

                                "id": ID_E_RAB_TO_BE_SETUP_LIST_BEARER_SU_REQ,

                                "criticality": "reject",

                                "value": (

                                    "E-RABToBeSetupListBearerSUReq",

                                    [

                                        {

                                            "id": ID_E_RAB_TO_BE_SETUP_ITEM_BEARER_SU_REQ,

                                            "criticality": "reject",

                                            "value": (

                                                "E-RABToBeSetupItemBearerSUReq",

                                                {

                                                    "e-RAB-ID": erab_id,

                                                    "e-RABlevelQoSParameters": {

                                                        "qCI": qci,

                                                        "allocationRetentionPriority": {

                                                            "priorityLevel": 1,

                                                            "pre-emptionCapability": "shall-not-trigger-pre-emption",

                                                            "pre-emptionVulnerability": "not-pre-emptable",

                                                        },

                                                    },

                                                    "transportLayerAddress": (sgw_ip_int, 32),

                                                    "gTP-TEID": sgw_teid.to_bytes(4, "big"),

                                                    "nAS-PDU": nas_pdu,

                                                },

                                            ),

                                        }

                                    ],

                                ),

                            },

                        ]

                    },

                ),

            },

        )

        PDU.set_val(val)

        return PDU.to_aper()





def build_e_rab_setup_response(

    mme_ue_s1ap_id: int,

    enb_ue_s1ap_id: int,

    erab_id: int = 6,

    enb_ip: str = "127.0.0.20",

    enb_teid: int = 2002,

) -> bytes:

    """Encode S1AP E-RABSetupResponse (TS 36.413 §9.1.3.2)."""

    enb_ip_int = int.from_bytes(bytes([int(x) for x in enb_ip.split(".")]), "big")

    with _ASN1_LOCK:

        val = (

            "successfulOutcome",

            {

                "procedureCode": PROC_E_RAB_SETUP,

                "criticality": "reject",

                "value": (

                    "E-RABSetupResponse",

                    {

                        "protocolIEs": [

                            {"id": ID_MME_UE_S1AP_ID, "criticality": "ignore", "value": ("MME-UE-S1AP-ID", mme_ue_s1ap_id)},

                            {"id": ID_ENB_UE_S1AP_ID, "criticality": "ignore", "value": ("ENB-UE-S1AP-ID", enb_ue_s1ap_id)},

                            {

                                "id": ID_E_RAB_SETUP_LIST_BEARER_SU_RES,

                                "criticality": "ignore",

                                "value": (

                                    "E-RABSetupListBearerSURes",

                                    [

                                        {

                                            "id": ID_E_RAB_SETUP_ITEM_BEARER_SU_RES,

                                            "criticality": "ignore",

                                            "value": (

                                                "E-RABSetupItemBearerSURes",

                                                {

                                                    "e-RAB-ID": erab_id,

                                                    "transportLayerAddress": (enb_ip_int, 32),

                                                    "gTP-TEID": enb_teid.to_bytes(4, "big"),

                                                },

                                            ),

                                        }

                                    ],

                                ),

                            },

                        ]

                    },

                ),

            },

        )

        PDU.set_val(val)

        return PDU.to_aper()





def build_e_rab_release_command(

    mme_ue_s1ap_id: int,

    enb_ue_s1ap_id: int,

    erab_id: int = 6,

    cause_group: str = "radioNetwork",

    cause_value: str = "user-inactivity",

) -> bytes:

    """Encode S1AP E-RABReleaseCommand (TS 36.413 §9.1.3.4)."""

    with _ASN1_LOCK:

        val = (

            "initiatingMessage",

            {

                "procedureCode": PROC_E_RAB_RELEASE,

                "criticality": "reject",

                "value": (

                    "E-RABReleaseCommand",

                    {

                        "protocolIEs": [

                            {"id": ID_MME_UE_S1AP_ID, "criticality": "reject", "value": ("MME-UE-S1AP-ID", mme_ue_s1ap_id)},

                            {"id": ID_ENB_UE_S1AP_ID, "criticality": "reject", "value": ("ENB-UE-S1AP-ID", enb_ue_s1ap_id)},

                            {

                                "id": ID_E_RAB_TO_BE_RELEASED_LIST,

                                "criticality": "ignore",

                                "value": (

                                    "E-RABList",

                                    [

                                        {

                                            "id": ID_E_RAB_ITEM,

                                            "criticality": "ignore",

                                            "value": (

                                                "E-RABItem",

                                                {

                                                    "e-RAB-ID": erab_id,

                                                    "cause": (cause_group, cause_value),

                                                },

                                            ),

                                        }

                                    ],

                                ),

                            },

                        ]

                    },

                ),

            },

        )

        PDU.set_val(val)

        return PDU.to_aper()





def build_e_rab_release_response(

    mme_ue_s1ap_id: int,

    enb_ue_s1ap_id: int,

    erab_id: int = 6,

) -> bytes:

    """Encode S1AP E-RABReleaseResponse (TS 36.413 §9.1.3.5)."""

    with _ASN1_LOCK:

        val = (

            "successfulOutcome",

            {

                "procedureCode": PROC_E_RAB_RELEASE,

                "criticality": "reject",

                "value": (

                    "E-RABReleaseResponse",

                    {

                        "protocolIEs": [

                            {"id": ID_MME_UE_S1AP_ID, "criticality": "ignore", "value": ("MME-UE-S1AP-ID", mme_ue_s1ap_id)},

                            {"id": ID_ENB_UE_S1AP_ID, "criticality": "ignore", "value": ("ENB-UE-S1AP-ID", enb_ue_s1ap_id)},

                            {

                                "id": ID_E_RAB_RELEASE_LIST_BEARER_REL_COMP,

                                "criticality": "ignore",

                                "value": (

                                    "E-RABReleaseListBearerRelComp",

                                    [

                                        {

                                            "id": ID_E_RAB_RELEASE_ITEM_BEARER_REL_COMP,

                                            "criticality": "ignore",

                                            "value": (

                                                "E-RABReleaseItemBearerRelComp",

                                                {

                                                    "e-RAB-ID": erab_id,

                                                },

                                            ),

                                        }

                                    ],

                                ),

                            },

                        ]

                    },

                ),

            },

        )

        PDU.set_val(val)

        return PDU.to_aper()




def build_e_rab_modification_indication(
    mme_ue_s1ap_id: int,
    enb_ue_s1ap_id: int,
    erab_id: int = 5,
    sgnb_ip: str = "127.0.0.2",
    sgnb_teid: int = 5001,
) -> bytes:
    """Encode S1AP E-RABModificationIndication (TS 36.413 section 9.1.3.16)."""
    with _ASN1_LOCK:
        ip_parts = [int(p) for p in sgnb_ip.split(".")]
        ip_int = (ip_parts[0] << 24) | (ip_parts[1] << 16) | (ip_parts[2] << 8) | ip_parts[3]

        val = (
            "initiatingMessage",
            {
                "procedureCode": PROC_E_RAB_MODIFICATION_INDICATION,
                "criticality": "reject",
                "value": (
                    "E-RABModificationIndication",
                    {
                        "protocolIEs": [
                            {"id": ID_MME_UE_S1AP_ID, "criticality": "reject", "value": ("MME-UE-S1AP-ID", mme_ue_s1ap_id)},
                            {"id": ID_ENB_UE_S1AP_ID, "criticality": "reject", "value": ("ENB-UE-S1AP-ID", enb_ue_s1ap_id)},
                            {"id": ID_E_RAB_TO_BE_MODIFIED_LIST_BEARER_MOD_IND, "criticality": "reject", "value": ("E-RABToBeModifiedListBearerModInd", [
                                {"id": ID_E_RAB_TO_BE_MODIFIED_ITEM_BEARER_MOD_IND, "criticality": "reject", "value": ("E-RABToBeModifiedItemBearerModInd", {
                                    "e-RAB-ID": erab_id,
                                    "transportLayerAddress": (ip_int, 32),
                                    "dL-GTP-TEID": sgnb_teid.to_bytes(4, "big")
                                })}
                            ])}
                        ]
                    }
                ),
            },
        )
        PDU.set_val(val)
        return PDU.to_aper()


def build_e_rab_modification_confirm(
    mme_ue_s1ap_id: int,
    enb_ue_s1ap_id: int,
    erab_id: int = 5,
) -> bytes:
    """Encode S1AP E-RABModificationConfirm (TS 36.413 section 9.1.3.17)."""
    with _ASN1_LOCK:
        val = (
            "successfulOutcome",
            {
                "procedureCode": PROC_E_RAB_MODIFICATION_INDICATION,
                "criticality": "ignore",
                "value": (
                    "E-RABModificationConfirm",
                    {
                        "protocolIEs": [
                            {"id": ID_MME_UE_S1AP_ID, "criticality": "ignore", "value": ("MME-UE-S1AP-ID", mme_ue_s1ap_id)},
                            {"id": ID_ENB_UE_S1AP_ID, "criticality": "ignore", "value": ("ENB-UE-S1AP-ID", enb_ue_s1ap_id)},
                            {"id": ID_E_RAB_MODIFY_LIST_BEARER_MOD_CONF, "criticality": "ignore", "value": ("E-RABModifyListBearerModConf", [
                                {"id": ID_E_RAB_MODIFY_ITEM_BEARER_MOD_CONF, "criticality": "ignore", "value": ("E-RABModifyItemBearerModConf", {
                                    "e-RAB-ID": erab_id
                                })}
                            ])}
                        ]
                    }
                ),
            },
        )
        PDU.set_val(val)
        return PDU.to_aper()
