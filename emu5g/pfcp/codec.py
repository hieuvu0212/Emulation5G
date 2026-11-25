"""PFCP protocol codec wrapping pycrate TS29244_PFCP.

Handles encoding and decoding of PFCP messages over N4 (UDP port 8805)
according to 3GPP TS 29.244. All pycrate operations are guarded by
GLOBAL_ASN1_LOCK for thread safety.
"""

import logging
import socket
from typing import Any, Dict, List, Optional, Tuple, Union
import pycrate_mobile.TS29244_PFCP as pfcp
from emu5g.common.asn1_lock import GLOBAL_ASN1_LOCK

logger = logging.getLogger(__name__)

PFCP_UDP_PORT = 8805

# 3GPP TS 29.244 §7.2.2.2 Message Types
PFCP_HEARTBEAT_REQ = 1
PFCP_HEARTBEAT_RESP = 2
PFCP_ASSOCIATION_SETUP_REQ = 5
PFCP_ASSOCIATION_SETUP_RESP = 6
PFCP_SESSION_ESTABLISHMENT_REQ = 50
PFCP_SESSION_ESTABLISHMENT_RESP = 51
PFCP_SESSION_MODIFICATION_REQ = 52
PFCP_SESSION_MODIFICATION_RESP = 53
PFCP_SESSION_DELETION_REQ = 54
PFCP_SESSION_DELETION_RESP = 55

# 3GPP TS 29.244 §8.2.1 Cause values
CAUSE_REQUEST_ACCEPTED = 1
CAUSE_REQUEST_REJECTED = 64
CAUSE_SESSION_CONTEXT_NOT_FOUND = 65
CAUSE_MANDATORY_IE_MISSING = 66
CAUSE_NO_ESTABLISHED_PFCP_ASSOCIATION = 72
CAUSE_RULE_CREATION_MODIFICATION_FAILURE = 73
CAUSE_NO_RESOURCES_AVAILABLE = 75

# 3GPP TS 29.244 §8.1.2 IE Types
IE_CREATE_PDR = 1
IE_PDI = 2
IE_CREATE_FAR = 3
IE_FORWARDING_PARAMETERS = 4
IE_CREATE_QER = 7
IE_CREATED_PDR = 8
IE_UPDATE_FAR = 10
IE_UPDATE_FORWARDING_PARAMETERS = 11
IE_UPDATE_QER = 14
IE_REMOVE_PDR = 15
IE_REMOVE_FAR = 16
IE_REMOVE_QER = 18
IE_CAUSE = 19
IE_SOURCE_INTERFACE = 20
IE_FTEID = 21
IE_NETWORK_INSTANCE = 22
IE_GATE_STATUS = 25
IE_MBR = 26
IE_GBR = 27
IE_REPORT_TYPE = 39
IE_PRECEDENCE = 29
IE_OFFENDING_IE = 40
IE_DESTINATION_INTERFACE = 42
IE_UP_FUNCTION_FEATURES = 43
IE_APPLY_ACTION = 44
IE_PDR_ID = 56
IE_FSEID = 57
IE_NODE_ID = 60
IE_DOWNLINK_DATA_REPORT = 83
IE_OUTER_HEADER_CREATION = 84
IE_UE_IP_ADDRESS = 93
IE_OUTER_HEADER_REMOVAL = 95
OUTER_HEADER_REMOVAL_GTPU_UDP_IPV4 = 0
IE_RECOVERY_TIME_STAMP = 96
IE_FAR_ID = 108
IE_QER_ID = 109
IE_QFI = 124

# NTP timestamp conversion (TS 29.244 §8.2.27, seconds since Jan 1, 1900)
NTP_OFFSET = 2208988800


def unix_to_ntp(t: float) -> int:
    """Convert Unix timestamp (seconds since 1970) to NTP timestamp (since 1900)."""
    return int(t) + NTP_OFFSET


def ntp_to_unix(t: int) -> float:
    """Convert NTP timestamp (seconds since 1900) to Unix timestamp (since 1970)."""
    return float(t - NTP_OFFSET)


def find_sub_ie(seq: Any, ie_type: int) -> Optional[Any]:
    """Find the Data part of a sub-IE by IE type inside a sequence or list of IEs."""
    if seq is None:
        return None
    try:
        for elt in seq:
            if isinstance(elt, dict):
                if elt.get("type") == ie_type:
                    return elt["data"]
            elif hasattr(elt, "__getitem__"):
                try:
                    if elt["Type"].get_val() == ie_type:
                        return elt["Data"]
                except Exception:
                    pass
    except Exception:
        pass
    return None


def find_all_sub_ies(seq: Any, ie_type: int) -> List[Any]:
    """Find all Data parts of sub-IEs by IE type inside a sequence or list of IEs."""
    results = []
    if seq is None:
        return results
    try:
        for elt in seq:
            if isinstance(elt, dict):
                if elt.get("type") == ie_type:
                    results.append(elt["data"])
            elif hasattr(elt, "__getitem__"):
                try:
                    if elt["Type"].get_val() == ie_type:
                        results.append(elt["Data"])
                except Exception:
                    pass
    except Exception:
        pass
    return results


def decode_pfcp(data: bytes) -> Tuple[Optional[Any], Optional[str]]:
    """Decode a PFCP UDP packet according to 3GPP TS 29.244.

    Validates packet length against header specifications to guard against
    buffer truncation or corrupt datagrams.

    Returns:
        (msg, error_str): Decoded pycrate PFCP message or None with error reason.
    """
    if len(data) < 4:
        return None, f"Packet too short for PFCP header ({len(data)} bytes < 4)"

    flags = data[0]
    version = (flags >> 5) & 0x07
    if version != 1:
        return None, f"Unsupported PFCP version: {version}"

    s_flag = bool(flags & 0x01)
    min_hdr_len = 16 if s_flag else 8
    if len(data) < min_hdr_len:
        return None, f"Packet too short for PFCP header (needs {min_hdr_len} bytes, got {len(data)})"

    msg_len = (data[2] << 8) | data[3]
    expected_len = msg_len + 4
    if len(data) != expected_len:
        return None, f"Packet length mismatch: header specifies {expected_len} bytes, datagram has {len(data)} bytes"

    parse_data = data[:expected_len]
    with GLOBAL_ASN1_LOCK:
        try:
            msg, err = pfcp.parse_PFCP(parse_data)
            if msg is not None and err in (0, 4):
                return msg, None
            if err != 0 or msg is None:
                return None, f"PFCP ASN.1/TLV decode error code {err}"
            return msg, None
        except Exception as exc:
            return None, f"PFCP decode exception: {exc}"


def get_header_info(msg: Any) -> Dict[str, Any]:
    """Extract standard PFCP header fields."""
    hdr = msg[0]
    return {
        "version": hdr["Version"].get_val(),
        "s_flag": bool(hdr["S"].get_val()),
        "msg_type": hdr["Type"].get_val(),
        "length": hdr["Len"].get_val(),
        "seid": hdr["SEID"].get_val() if hdr["S"].get_val() else 0,
        "seq_num": hdr["SeqNum"].get_val(),
    }


def get_ies(msg: Any) -> List[Dict[str, Any]]:
    """Extract the list of top-level IEs from a decoded PFCP message."""
    result = []
    content = getattr(msg, "_content", None)
    if content and len(content) > 1 and content[1] is not None:
        for ie in content[1]:
            ie_type = ie["Type"].get_val()
            data = ie["Data"]
            result.append({"type": ie_type, "raw": ie, "data": data})
    return result


def encode_association_setup_request(
    seq_num: int,
    node_id: str,
    recovery_time_stamp: int,
) -> bytes:
    """Build and encode a PFCP Association Setup Request (TS 29.244 §7.4.4.1)."""
    with GLOBAL_ASN1_LOCK:
        req = pfcp.PFCPAssociationSetupReq()
        req["Hdr"]["SeqNum"].set_val(seq_num & 0xFFFFFF)
        ies = req["PFCPAssociationSetupReqIEs"]
        ies.clear()
        # Recovery Time Stamp (type 96)
        ies.add_ie(IE_RECOVERY_TIME_STAMP, {"Val": recovery_time_stamp})
        # Node ID (type 60): IPv4 address
        ies.add_ie(IE_NODE_ID, {"Type": 0, "Val": socket.inet_aton(node_id)})
        return req.to_bytes()


def encode_association_setup_response(
    seq_num: int,
    node_id: str,
    cause: int,
    recovery_time_stamp: int,
    up_features: Optional[bytes] = None,
) -> bytes:
    """Build and encode a PFCP Association Setup Response (TS 29.244 §7.4.4.2)."""
    with GLOBAL_ASN1_LOCK:
        resp = pfcp.PFCPAssociationSetupResp()
        resp["Hdr"]["SeqNum"].set_val(seq_num & 0xFFFFFF)
        ies = resp["PFCPAssociationSetupRespIEs"]
        ies.clear()
        # Node ID (type 60)
        ies.add_ie(IE_NODE_ID, {"Type": 0, "Val": socket.inet_aton(node_id)})
        # Cause (type 19)
        ies.add_ie(IE_CAUSE, cause)
        # Recovery Time Stamp (type 96)
        ies.add_ie(IE_RECOVERY_TIME_STAMP, {"Val": recovery_time_stamp})
        # UP Function Features (type 43, optional)
        if up_features:
            ies.add_ie(IE_UP_FUNCTION_FEATURES, up_features)
        return resp.to_bytes()


def encode_session_establishment_request(
    seq_num: int,
    seid: int,
    node_id: str,
    cp_fseid: Tuple[int, str],
    pdr_list: List[Dict[str, Any]],
    far_list: List[Dict[str, Any]],
    qer_list: List[Dict[str, Any]],
) -> bytes:
    """Build and encode a PFCP Session Establishment Request (TS 29.244 §7.5.2.1).

    In Session Establishment Request, the SEID in the header is 0 per TS 29.244 §7.2.2.4.2.
    """
    with GLOBAL_ASN1_LOCK:
        req = pfcp.PFCPSessionEstablishmentReq()
        req["Hdr"]["S"].set_val(1)
        req["Hdr"]["SEID"].set_val(seid)
        req["Hdr"]["SeqNum"].set_val(seq_num & 0xFFFFFF)

        ies = req["PFCPSessionEstablishmentReqIEs"]
        ies.clear()

        # Node ID (type 60)
        ies.add_ie(IE_NODE_ID, {"Type": 0, "Val": socket.inet_aton(node_id)})

        # CP F-SEID (type 57)
        cp_seid_val, cp_ip = cp_fseid
        ies.add_ie(
            IE_FSEID,
            {"V4": 1, "SEID": cp_seid_val, "IPv4Addr": socket.inet_aton(cp_ip)},
        )

        # Create PDRs, FARs, QERs
        for pdr in pdr_list:
            ies.add_ie(IE_CREATE_PDR, _build_pdr_sub_ies(pdr))
        for far in far_list:
            ies.add_ie(IE_CREATE_FAR, _build_far_sub_ies(far))
        for qer in qer_list:
            ies.add_ie(IE_CREATE_QER, _build_qer_sub_ies(qer))

        return req.to_bytes()


def _encode_apply_action(action: Any) -> Any:
    """Normalize PFCP Apply Action bitmask or dict to Octet1 dict."""
    if isinstance(action, int):
        return {
            "DROP": 1 if (action & 0x01) else 0,
            "FORW": 1 if (action & 0x02) else 0,
            "BUFF": 1 if (action & 0x04) else 0,
            "NOCP": 1 if (action & 0x08) else 0,
            "DUPL": 1 if (action & 0x10) else 0,
        }
    return action


def _encode_ohc_dict(ohc_val: Any) -> Dict[str, Any]:
    """Encode Outer Header Creation dictionary from teid/ipv4 or raw pycrate dict."""
    if isinstance(ohc_val, dict) and "teid" in ohc_val:
        return {
            "GTPU_UDP_IPv4": 1,
            "TEID": ohc_val["teid"],
            "IPv4Addr": socket.inet_aton(ohc_val.get("ipv4", "127.0.0.2")),
        }
    return ohc_val


def _build_pdr_sub_ies(pdr: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Build PFCP Create PDR sub-IE list."""
    pdr_sub_ies: List[Dict[str, Any]] = [
        {"Type": IE_PDR_ID, "Data": {"Val": pdr["pdr_id"]}},
        {"Type": IE_PRECEDENCE, "Data": {"Val": pdr["precedence"]}},
    ]
    pdi = pdr["pdi"]
    pdi_sub_ies: List[Dict[str, Any]] = [
        {"Type": IE_SOURCE_INTERFACE, "Data": {"If": pdi["source_interface"]}}
    ]
    if pdi.get("choose_fteid"):
        pdi_sub_ies.append({"Type": IE_FTEID, "Data": {"CH": 1}})
    elif pdi.get("fteid"):
        teid_val, fteid_ip = pdi["fteid"]
        pdi_sub_ies.append(
            {"Type": IE_FTEID, "Data": {"V4": 1, "TEID": teid_val, "IPv4Addr": socket.inet_aton(fteid_ip)}}
        )
    if pdi.get("network_instance"):
        ni_raw = pdi["network_instance"]
        if isinstance(ni_raw, str):
            ni_bytes = b"".join(bytes([len(part)]) + part.encode("ascii") for part in ni_raw.split("."))
        else:
            ni_bytes = bytes(ni_raw)
        pdi_sub_ies.append({"Type": IE_NETWORK_INSTANCE, "Data": ni_bytes})
    if pdi.get("ue_ip"):
        ue_ip_str = pdi["ue_ip"]
        sd_val = pdi.get("sd", 0)
        pdi_sub_ies.append(
            {"Type": IE_UE_IP_ADDRESS, "Data": {"V4": 1, "SD": sd_val, "IPv4Addr": socket.inet_aton(ue_ip_str)}}
        )
    pdr_sub_ies.append({"Type": IE_PDI, "Data": pdi_sub_ies})

    if pdr.get("outer_header_removal") is not None:
        pdr_sub_ies.append({"Type": IE_OUTER_HEADER_REMOVAL, "Data": {"Desc": pdr["outer_header_removal"]}})
    if pdr.get("far_id") is not None:
        pdr_sub_ies.append({"Type": IE_FAR_ID, "Data": {"Val": pdr["far_id"]}})
    if pdr.get("qer_id") is not None:
        pdr_sub_ies.append({"Type": IE_QER_ID, "Data": {"Val": pdr["qer_id"]}})
    return pdr_sub_ies


def _build_far_sub_ies(far: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Build PFCP Create FAR sub-IE list."""
    far_sub_ies: List[Dict[str, Any]] = [
        {"Type": IE_FAR_ID, "Data": {"Val": far["far_id"]}},
        {"Type": IE_APPLY_ACTION, "Data": {"Octet1": _encode_apply_action(far["apply_action"])}},
    ]
    if far.get("forwarding_parameters"):
        fp = far["forwarding_parameters"]
        fp_sub_ies: List[Dict[str, Any]] = [
            {"Type": IE_DESTINATION_INTERFACE, "Data": {"Val": fp["destination_interface"]}}
        ]
        if fp.get("outer_header_creation"):
            fp_sub_ies.append(
                {"Type": IE_OUTER_HEADER_CREATION, "Data": _encode_ohc_dict(fp["outer_header_creation"])}
            )
        far_sub_ies.append({"Type": IE_FORWARDING_PARAMETERS, "Data": fp_sub_ies})
    return far_sub_ies


def _build_qer_sub_ies(qer: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Build PFCP Create QER sub-IE list."""
    gate = qer.get("gate_status")
    if gate is not None:
        ul_gate, dl_gate = gate
    else:
        ul_gate, dl_gate = qer.get("ul_gate", 0), qer.get("dl_gate", 0)
    qer_sub_ies: List[Dict[str, Any]] = [
        {"Type": IE_QER_ID, "Data": {"Val": qer["qer_id"]}},
        {"Type": IE_GATE_STATUS, "Data": {"ULGate": ul_gate, "DLGate": dl_gate}},
    ]
    if qer.get("mbr"):
        ul_mbr, dl_mbr = qer["mbr"]
        qer_sub_ies.append({"Type": IE_MBR, "Data": {"UL": ul_mbr, "DL": dl_mbr}})
    if qer.get("gbr"):
        ul_gbr, dl_gbr = qer["gbr"]
        qer_sub_ies.append({"Type": IE_GBR, "Data": {"UL": ul_gbr, "DL": dl_gbr}})
    if qer.get("qfi") is not None:
        qer_sub_ies.append({"Type": IE_QFI, "Data": {"QFI": qer["qfi"]}})
    return qer_sub_ies


def encode_session_establishment_response(
    seq_num: int,
    seid: int,
    node_id: str,
    cause: int,
    up_fseid: Optional[Tuple[int, str]] = None,
    created_pdrs: Optional[List[Dict[str, Any]]] = None,
    offending_ie: Optional[int] = None,
) -> bytes:
    """Build and encode a PFCP Session Establishment Response (TS 29.244 §7.5.3.1).

    The SEID in the header is set to the CP SEID.
    """
    with GLOBAL_ASN1_LOCK:
        resp = pfcp.PFCPSessionEstablishmentResp()
        resp["Hdr"]["S"].set_val(1)
        resp["Hdr"]["SEID"].set_val(seid)
        resp["Hdr"]["SeqNum"].set_val(seq_num & 0xFFFFFF)

        ies = resp["PFCPSessionEstablishmentRespIEs"]
        ies.clear()

        # Node ID (type 60)
        ies.add_ie(IE_NODE_ID, {"Type": 0, "Val": socket.inet_aton(node_id)})

        # Cause (type 19)
        ies.add_ie(IE_CAUSE, cause)

        # Offending IE (type 40)
        if offending_ie is not None:
            ies.add_ie(IE_OFFENDING_IE, offending_ie)

        # If accepted, include UP F-SEID and Created PDRs
        if cause == CAUSE_REQUEST_ACCEPTED:
            if up_fseid:
                up_seid_val, up_ip = up_fseid
                ies.add_ie(
                    IE_FSEID,
                    {"V4": 1, "SEID": up_seid_val, "IPv4Addr": socket.inet_aton(up_ip)},
                )
            if created_pdrs:
                for cpdr in created_pdrs:
                    cpdr_sub: List[Dict[str, Any]] = [
                        {"Type": IE_PDR_ID, "Data": {"Val": cpdr["pdr_id"]}}
                    ]
                    if cpdr.get("fteid"):
                        teid_val, fteid_ip = cpdr["fteid"]
                        cpdr_sub.append(
                            {"Type": IE_FTEID, "Data": {"V4": 1, "TEID": teid_val, "IPv4Addr": socket.inet_aton(fteid_ip)}}
                        )
                    ies.add_ie(IE_CREATED_PDR, cpdr_sub)

        return resp.to_bytes()


def encode_session_modification_response(
    seq_num: int,
    seid: int,
    node_id: str,
    cause: int,
    offending_ie: Optional[int] = None,
) -> bytes:
    """Build and encode a PFCP Session Modification Response (TS 29.244 §7.5.5.1)."""
    with GLOBAL_ASN1_LOCK:
        resp = pfcp.PFCPSessionModificationResp()
        resp["Hdr"]["S"].set_val(1)
        resp["Hdr"]["SEID"].set_val(seid)
        resp["Hdr"]["SeqNum"].set_val(seq_num & 0xFFFFFF)

        ies = resp["PFCPSessionModificationRespIEs"]
        ies.clear()
        ies.add_ie(IE_NODE_ID, {"Type": 0, "Val": socket.inet_aton(node_id)})
        ies.add_ie(IE_CAUSE, cause)
        if offending_ie is not None:
            ies.add_ie(IE_OFFENDING_IE, offending_ie)
        return resp.to_bytes()


def encode_session_deletion_response(
    seq_num: int,
    seid: int,
    node_id: str,
    cause: int,
    offending_ie: Optional[int] = None,
) -> bytes:
    """Build and encode a PFCP Session Deletion Response (TS 29.244 §7.5.7.1)."""
    with GLOBAL_ASN1_LOCK:
        resp = pfcp.PFCPSessionDeletionResp()
        resp["Hdr"]["S"].set_val(1)
        resp["Hdr"]["SEID"].set_val(seid)
        resp["Hdr"]["SeqNum"].set_val(seq_num & 0xFFFFFF)

        ies = resp["PFCPSessionDeletionRespIEs"]
        ies.clear()
        ies.add_ie(IE_NODE_ID, {"Type": 0, "Val": socket.inet_aton(node_id)})
        ies.add_ie(IE_CAUSE, cause)
        if offending_ie is not None:
            ies.add_ie(IE_OFFENDING_IE, offending_ie)
        return resp.to_bytes()


def encode_session_modification_request(
    seq_num: int,
    seid: int,
    node_id: str,
    update_far_list: Optional[List[Dict[str, Any]]] = None,
    update_qer_list: Optional[List[Dict[str, Any]]] = None,
    create_pdr_list: Optional[List[Dict[str, Any]]] = None,
    create_far_list: Optional[List[Dict[str, Any]]] = None,
    create_qer_list: Optional[List[Dict[str, Any]]] = None,
    remove_pdr_list: Optional[List[Union[int, Dict[str, int]]]] = None,
    remove_far_list: Optional[List[Union[int, Dict[str, int]]]] = None,
    remove_qer_list: Optional[List[Union[int, Dict[str, int]]]] = None,
) -> bytes:
    """Build and encode a PFCP Session Modification Request (TS 29.244 ?7.5.4.1)."""
    with GLOBAL_ASN1_LOCK:
        req = pfcp.PFCPSessionModificationReq()
        req["Hdr"]["S"].set_val(1)
        req["Hdr"]["SEID"].set_val(seid)
        req["Hdr"]["SeqNum"].set_val(seq_num & 0xFFFFFF)

        ies = req["PFCPSessionModificationReqIEs"]
        ies.clear()

        # Node ID (type 60)
        ies.add_ie(IE_NODE_ID, {"Type": 0, "Val": socket.inet_aton(node_id)})

        # Create PDRs / FARs / QERs
        for pdr in create_pdr_list or ():
            ies.add_ie(IE_CREATE_PDR, _build_pdr_sub_ies(pdr))
        for far in create_far_list or ():
            ies.add_ie(IE_CREATE_FAR, _build_far_sub_ies(far))
        for qer in create_qer_list or ():
            ies.add_ie(IE_CREATE_QER, _build_qer_sub_ies(qer))

        # Remove PDRs / FARs / QERs
        for item in remove_pdr_list or ():
            pid = item["pdr_id"] if isinstance(item, dict) else int(item)
            ies.add_ie(IE_REMOVE_PDR, [{"Type": IE_PDR_ID, "Data": {"Val": pid}}])
        for item in remove_far_list or ():
            fid = item["far_id"] if isinstance(item, dict) else int(item)
            ies.add_ie(IE_REMOVE_FAR, [{"Type": IE_FAR_ID, "Data": {"Val": fid}}])
        for item in remove_qer_list or ():
            qid = item["qer_id"] if isinstance(item, dict) else int(item)
            ies.add_ie(IE_REMOVE_QER, [{"Type": IE_QER_ID, "Data": {"Val": qid}}])

        # Update FARs
        if update_far_list:
            for ufar in update_far_list:
                ufar_sub_ies: List[Dict[str, Any]] = [
                    {"Type": IE_FAR_ID, "Data": {"Val": ufar["far_id"]}},
                ]
                if "apply_action" in ufar:
                    ufar_sub_ies.append({"Type": IE_APPLY_ACTION, "Data": {"Octet1": _encode_apply_action(ufar["apply_action"])}})
                if "update_forwarding_parameters" in ufar:
                    ufp = ufar["update_forwarding_parameters"]
                    ufp_sub_ies: List[Dict[str, Any]] = []
                    if "destination_interface" in ufp:
                        ufp_sub_ies.append({"Type": IE_DESTINATION_INTERFACE, "Data": {"Val": ufp["destination_interface"]}})
                    if "outer_header_creation" in ufp:
                        ufp_sub_ies.append(
                            {"Type": IE_OUTER_HEADER_CREATION, "Data": _encode_ohc_dict(ufp["outer_header_creation"])}
                        )
                    ufar_sub_ies.append({"Type": IE_UPDATE_FORWARDING_PARAMETERS, "Data": ufp_sub_ies})
                ies.add_ie(IE_UPDATE_FAR, ufar_sub_ies)

        # Update QERs
        if update_qer_list:
            for uqer in update_qer_list:
                uqer_sub_ies: List[Dict[str, Any]] = [
                    {"Type": IE_QER_ID, "Data": {"Val": uqer["qer_id"]}},
                ]
                if "gate_status" in uqer:
                    uqer_sub_ies.append({"Type": IE_GATE_STATUS, "Data": {"ULGate": uqer["gate_status"][0], "DLGate": uqer["gate_status"][1]}})
                if "mbr" in uqer:
                    uqer_sub_ies.append({"Type": IE_MBR, "Data": {"UL": uqer["mbr"][0], "DL": uqer["mbr"][1]}})
                if "gbr" in uqer:
                    uqer_sub_ies.append({"Type": IE_GBR, "Data": {"UL": uqer["gbr"][0], "DL": uqer["gbr"][1]}})
                if "qfi" in uqer:
                    uqer_sub_ies.append({"Type": IE_QFI, "Data": {"QFI": uqer["qfi"]}})
                ies.add_ie(IE_UPDATE_QER, uqer_sub_ies)

        return req.to_bytes()


def encode_session_deletion_request(
    seq_num: int,
    seid: int,
    node_id: str,
) -> bytes:
    """Build and encode a PFCP Session Deletion Request (TS 29.244 §7.5.6.1)."""
    with GLOBAL_ASN1_LOCK:
        req = pfcp.PFCPSessionDeletionReq()
        req["Hdr"]["S"].set_val(1)
        req["Hdr"]["SEID"].set_val(seid)
        req["Hdr"]["SeqNum"].set_val(seq_num & 0xFFFFFF)

        ies = req["PFCPSessionDeletionReqIEs"]
        ies.clear()
        ies.add_ie(IE_NODE_ID, {"Type": 0, "Val": socket.inet_aton(node_id)})
        return req.to_bytes()


def encode_heartbeat_request(seq_num: int, recovery_time_stamp: int) -> bytes:
    """Build and encode a PFCP Heartbeat Request (TS 29.244 §7.4.2.1)."""
    with GLOBAL_ASN1_LOCK:
        hreq = pfcp.PFCPHeartbeatReq()
        hreq["Hdr"]["SeqNum"].set_val(seq_num & 0xFFFFFF)
        ies = hreq["PFCPHeartbeatReqIEs"]
        ies.clear()
        ies.add_ie(IE_RECOVERY_TIME_STAMP, {"Val": recovery_time_stamp})
        return hreq.to_bytes()


def encode_heartbeat_response(seq_num: int, recovery_time_stamp: int) -> bytes:
    """Build and encode a PFCP Heartbeat Response (TS 29.244 §7.4.2.2)."""
    with GLOBAL_ASN1_LOCK:
        hresp = pfcp.PFCPHeartbeatResp()
        hresp["Hdr"]["SeqNum"].set_val(seq_num & 0xFFFFFF)
        ies = hresp["PFCPHeartbeatRespIEs"]
        ies.clear()
        ies.add_ie(IE_RECOVERY_TIME_STAMP, {"Val": recovery_time_stamp})
        return hresp.to_bytes()



def encode_session_report_request(
    seid: int,
    seq_num: int,
    report_type_dldr: bool = True,
    pdr_id: int = 2,
) -> bytes:
    """Build and encode a PFCP Session Report Request (TS 29.244 §7.5.8.1)."""
    with GLOBAL_ASN1_LOCK:
        req = pfcp.PFCPSessionReportReq()
        req["Hdr"]["S"].set_val(1)
        req["Hdr"]["SEID"].set_val(seid)
        req["Hdr"]["SeqNum"].set_val(seq_num & 0xFFFFFF)

        ies = req["PFCPSessionReportReqIEs"]
        ies.clear()

        # Report Type (type 39)
        dldr_val = 1 if report_type_dldr else 0
        ies.add_ie(IE_REPORT_TYPE, {"DLDR": dldr_val})

        # Downlink Data Report (type 83) containing PDR ID (type 56)
        ies.add_ie(IE_DOWNLINK_DATA_REPORT, [{"Type": IE_PDR_ID, "Data": {"Val": pdr_id}}])

        return req.to_bytes()


def encode_session_report_response(
    seid: int,
    seq_num: int,
    cause: int = CAUSE_REQUEST_ACCEPTED,
) -> bytes:
    """Build and encode a PFCP Session Report Response (TS 29.244 §7.5.8.2)."""
    with GLOBAL_ASN1_LOCK:
        resp = pfcp.PFCPSessionReportResp()
        resp["Hdr"]["S"].set_val(1)
        resp["Hdr"]["SEID"].set_val(seid)
        resp["Hdr"]["SeqNum"].set_val(seq_num & 0xFFFFFF)

        ies = resp["PFCPSessionReportRespIEs"]
        ies.clear()
        ies.add_ie(IE_CAUSE, cause)

        return resp.to_bytes()
