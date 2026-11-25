"""Diameter Protocol Implementation for EPC S6a/Cx Interface (RFC 6733 / 3GPP TS 29.272).



Provides full support for:

- Diameter Generic Header & AVPs (standard 20-byte header, 3GPP vendor-specific AVPs)

- S6a Authentication-Information-Request (AIR, Command-Code 318, Request)

- S6a Authentication-Information-Answer (AIA, Command-Code 318, Answer)

- Vector serialization: RAND (1447), XRES (1448), AUTN (1449), KASME (1450)

"""



from __future__ import annotations



import logging

import struct

from typing import Any, Dict, List, Optional, Tuple



import pycrate_diameter.Diameter as diam



logger = logging.getLogger(__name__)



# Standard Constants

DIAMETER_VERSION = 1

VENDOR_3GPP = 10415



# Applications

APP_S6A = 16777251  # 3GPP S6a/S6d Application-Id



# Commands

CMD_AUTHENTICATION_INFORMATION = 318

CMD_UPDATE_LOCATION = 316



# Diameter Rx / Gx Applications & Commands (TS 29.214 / TS 29.212)

APP_RX = 16777236  # 3GPP Rx

APP_GX = 16777238  # 3GPP Gx



CMD_AA = 265  # AA-Request / AA-Answer (RFC 4006 / TS 29.214)

CMD_RE_AUTH = 258  # Re-Auth-Request / Re-Auth-Answer (RFC 6733 / TS 29.212)

CMD_SESSION_TERMINATION = 275  # Session-Termination-Request / Answer (RFC 6733 / TS 29.214)



# Rx / Gx AVPs (Vendor 10415)

AVP_TERMINATION_CAUSE = 295

AVP_RE_AUTH_REQUEST_TYPE = 285

AVP_MEDIA_COMPONENT_DESCRIPTION = 517

AVP_MAX_REQUESTED_BANDWIDTH_DL = 515

AVP_MAX_REQUESTED_BANDWIDTH_UL = 516

AVP_MEDIA_TYPE = 520

AVP_CHARGING_RULE_INSTALL = 1001

AVP_CHARGING_RULE_REMOVE = 1002

AVP_CHARGING_RULE_NAME = 1005

AVP_QOS_INFORMATION = 1016

AVP_QOS_CLASS_IDENTIFIER = 1028

AVP_ALLOCATION_RETENTION_PRIORITY = 1034

AVP_PRIORITY_LEVEL = 1046



# Result Codes (RFC 6733 §7.1)

DIAMETER_SUCCESS = 2001

DIAMETER_AUTHENTICATION_DATA_UNAVAILABLE = 4181

DIAMETER_ERROR_USER_UNKNOWN = 5001



# AVP Codes

AVP_USER_NAME = 1

AVP_RESULT_CODE = 268

AVP_SESSION_ID = 263

AVP_ORIGIN_HOST = 264

AVP_ORIGIN_REALM = 296

AVP_FRAMED_IP_ADDRESS = 8
AVP_DESTINATION_REALM = 283

AVP_AUTH_SESSION_STATE = 277

AVP_EXPERIMENTAL_RESULT = 297



# 3GPP Specific AVPs (Vendor 10415)

AVP_VISITED_PLMN_ID = 1407

AVP_REQUESTED_EUTRAN_AUTHENTICATION_INFO = 1408

AVP_NUMBER_OF_REQUESTED_VECTORS = 1410

AVP_IMMEDIATE_RESPONSE_PREFERRED = 1412

AVP_AUTHENTICATION_INFO = 1413

AVP_E_UTRAN_VECTOR = 1414

AVP_RAND = 1447

AVP_XRES = 1448

AVP_AUTN = 1449

AVP_KASME = 1450





def make_avp(

    code: int,

    data: bytes,

    vendor_id: int = 0,

    mandatory: bool = True,

) -> bytes:

    """Serialize a Diameter AVP with 4-byte padding."""

    flags = (0x80 if vendor_id else 0) | (0x40 if mandatory else 0)

    hdr_len = 12 if vendor_id else 8

    length = hdr_len + len(data)

    hdr_bytes = struct.pack(">IB", code, flags) + length.to_bytes(3, "big")

    if vendor_id:

        hdr_bytes += struct.pack(">I", vendor_id)

    pad_len = (4 - (len(data) % 4)) % 4

    return hdr_bytes + data + (b"\x00" * pad_len)





def parse_avps(raw: bytes) -> List[Dict[str, Any]]:

    """Parse raw bytes into a list of parsed AVP dictionaries."""

    offset = 0

    avps: List[Dict[str, Any]] = []

    while offset + 8 <= len(raw):

        code, flags = struct.unpack_from(">IB", raw, offset)

        length = int.from_bytes(raw[offset + 5 : offset + 8], "big")

        if length < 8:

            break

        has_vendor = bool(flags & 0x80)

        hdr_len = 12 if has_vendor else 8

        vendor_id = 0

        if has_vendor:

            if offset + 12 > len(raw):

                break

            vendor_id = struct.unpack_from(">I", raw, offset + 8)[0]

        data_len = length - hdr_len

        data = raw[offset + hdr_len : offset + length]

        pad_len = (4 - (data_len % 4)) % 4

        total_len = length + pad_len

        avps.append(

            {

                "code": code,

                "flags": flags,

                "vendor_id": vendor_id,

                "data": data,

            }

        )

        offset += total_len

    return avps





def build_diameter_msg(

    cmd_code: int,

    app_id: int,

    avps: List[bytes],

    is_request: bool = True,

    hbid: int = 1,

    eeid: int = 1,

    is_error: bool = False,

) -> bytes:

    """Build raw Diameter packet bytes with 20-byte header."""

    hdr = diam.DiameterHdr()

    hdr["Cmd"].set_val(cmd_code)

    hdr["AppID"].set_val(app_id)

    hdr["R"].set_val(1 if is_request else 0)

    hdr["P"].set_val(1)  # Proxiable

    hdr["E"].set_val(1 if is_error else 0)

    hdr["HHID"].set_val(hbid)

    hdr["EEID"].set_val(eeid)

    avp_payload = b"".join(avps)

    hdr["Len"].set_val(20 + len(avp_payload))

    return hdr.to_bytes() + avp_payload





def decode_diameter_msg(raw: bytes) -> Dict[str, Any]:

    """Decode Diameter packet from raw bytes into header and AVPs."""

    if len(raw) < 20:

        raise ValueError(f"Diameter message too short: {len(raw)} bytes")



    hdr = diam.DiameterHdr()

    hdr.from_bytes(raw[:20])

    version = hdr["Vers"].get_val()

    msg_len = hdr["Len"].get_val()

    is_request = bool(hdr["R"].get_val())

    is_error = bool(hdr["E"].get_val())

    cmd_code = hdr["Cmd"].get_val()

    app_id = hdr["AppID"].get_val()

    hbid = hdr["HHID"].get_val()

    eeid = hdr["EEID"].get_val()



    avp_bytes = raw[20:msg_len] if len(raw) >= msg_len else raw[20:]

    avp_list = parse_avps(avp_bytes)



    return {

        "version": version,

        "length": msg_len,

        "is_request": is_request,

        "is_error": is_error,

        "command_code": cmd_code,

        "application_id": app_id,

        "hop_by_hop_id": hbid,

        "end_to_end_id": eeid,

        "avps": avp_list,

    }





def build_s6a_air(

    imsi: str,

    plmn_id: bytes = b"\x00\xf1\x10",

    hbid: int = 1,

    eeid: int = 1,

    origin_host: str = "mme.epc.mnc001.mcc001.3gppnetwork.org",

    origin_realm: str = "epc.mnc001.mcc001.3gppnetwork.org",

    dest_realm: str = "epc.mnc001.mcc001.3gppnetwork.org",

) -> bytes:

    """Build S6a Authentication-Information-Request (AIR) per TS 29.272 §5.2.1.1."""

    session_id = f"{origin_host};12345678;{eeid}".encode("utf-8")

    req_vectors_avp = make_avp(AVP_NUMBER_OF_REQUESTED_VECTORS, struct.pack(">I", 1), vendor_id=VENDOR_3GPP)

    imm_resp_avp = make_avp(AVP_IMMEDIATE_RESPONSE_PREFERRED, struct.pack(">I", 1), vendor_id=VENDOR_3GPP)

    req_eutran_info = make_avp(

        AVP_REQUESTED_EUTRAN_AUTHENTICATION_INFO,

        req_vectors_avp + imm_resp_avp,

        vendor_id=VENDOR_3GPP,

    )



    avps = [

        make_avp(AVP_SESSION_ID, session_id, mandatory=True),

        make_avp(AVP_AUTH_SESSION_STATE, struct.pack(">I", 1), mandatory=True),  # NO_STATE_MAINTAINED

        make_avp(AVP_ORIGIN_HOST, origin_host.encode("utf-8"), mandatory=True),

        make_avp(AVP_ORIGIN_REALM, origin_realm.encode("utf-8"), mandatory=True),

        make_avp(AVP_DESTINATION_REALM, dest_realm.encode("utf-8"), mandatory=True),

        make_avp(AVP_USER_NAME, imsi.encode("utf-8"), mandatory=True),

        make_avp(AVP_VISITED_PLMN_ID, plmn_id, vendor_id=VENDOR_3GPP, mandatory=True),

        req_eutran_info,

    ]

    return build_diameter_msg(

        cmd_code=CMD_AUTHENTICATION_INFORMATION,

        app_id=APP_S6A,

        avps=avps,

        is_request=True,

        hbid=hbid,

        eeid=eeid,

    )





def decode_s6a_air(raw: bytes) -> Dict[str, Any]:

    """Decode S6a AIR message and extract key parameters."""

    msg = decode_diameter_msg(raw)

    imsi = None

    plmn_id = None

    session_id = None



    for a in msg["avps"]:

        code = a["code"]

        data = a["data"]

        if code == AVP_USER_NAME:

            imsi = data.decode("utf-8")

        elif code == AVP_VISITED_PLMN_ID and a["vendor_id"] == VENDOR_3GPP:

            plmn_id = data

        elif code == AVP_SESSION_ID:

            session_id = data.decode("utf-8", errors="ignore")



    return {

        "imsi": imsi,

        "plmn_id": plmn_id,

        "session_id": session_id,

        "hop_by_hop_id": msg["hop_by_hop_id"],

        "end_to_end_id": msg["end_to_end_id"],

    }





def build_s6a_aia(

    imsi: str,

    rand: bytes,

    autn: bytes,

    xres: bytes,

    kasme: bytes,

    result_code: int = DIAMETER_SUCCESS,

    hbid: int = 1,

    eeid: int = 1,

    origin_host: str = "hss.epc.mnc001.mcc001.3gppnetwork.org",

    origin_realm: str = "epc.mnc001.mcc001.3gppnetwork.org",

) -> bytes:

    """Build S6a Authentication-Information-Answer (AIA) per TS 29.272 §5.2.1.2."""

    session_id = f"mme.epc;12345678;{eeid}".encode("utf-8")



    avps = [

        make_avp(AVP_SESSION_ID, session_id, mandatory=True),

        make_avp(AVP_AUTH_SESSION_STATE, struct.pack(">I", 1), mandatory=True),

        make_avp(AVP_ORIGIN_HOST, origin_host.encode("utf-8"), mandatory=True),

        make_avp(AVP_ORIGIN_REALM, origin_realm.encode("utf-8"), mandatory=True),

        make_avp(AVP_RESULT_CODE, struct.pack(">I", result_code), mandatory=True),

    ]



    if result_code == DIAMETER_SUCCESS:

        v_rand = make_avp(AVP_RAND, rand, vendor_id=VENDOR_3GPP)

        v_xres = make_avp(AVP_XRES, xres, vendor_id=VENDOR_3GPP)

        v_autn = make_avp(AVP_AUTN, autn, vendor_id=VENDOR_3GPP)

        v_kasme = make_avp(AVP_KASME, kasme, vendor_id=VENDOR_3GPP)

        eutran_vector = make_avp(AVP_E_UTRAN_VECTOR, v_rand + v_xres + v_autn + v_kasme, vendor_id=VENDOR_3GPP)

        auth_info = make_avp(AVP_AUTHENTICATION_INFO, eutran_vector, vendor_id=VENDOR_3GPP)

        avps.append(auth_info)



    return build_diameter_msg(

        cmd_code=CMD_AUTHENTICATION_INFORMATION,

        app_id=APP_S6A,

        avps=avps,

        is_request=False,

        hbid=hbid,

        eeid=eeid,

    )





def decode_s6a_aia(raw: bytes) -> Dict[str, Any]:

    """Decode S6a AIA message and extract vector items."""

    msg = decode_diameter_msg(raw)

    result_code = None

    rand = None

    autn = None

    xres = None

    kasme = None



    for a in msg["avps"]:

        code = a["code"]

        data = a["data"]

        if code == AVP_RESULT_CODE:

            result_code = struct.unpack(">I", data)[0]

        elif code == AVP_AUTHENTICATION_INFO and a["vendor_id"] == VENDOR_3GPP:

            # Grouped AVP

            inner_avps = parse_avps(data)

            for inner in inner_avps:

                if inner["code"] == AVP_E_UTRAN_VECTOR and inner["vendor_id"] == VENDOR_3GPP:

                    vector_avps = parse_avps(inner["data"])

                    for item in vector_avps:

                        if item["code"] == AVP_RAND:

                            rand = item["data"]

                        elif item["code"] == AVP_XRES:

                            xres = item["data"]

                        elif item["code"] == AVP_AUTN:

                            autn = item["data"]

                        elif item["code"] == AVP_KASME:

                            kasme = item["data"]



    return {

        "result_code": result_code,

        "rand": rand,

        "autn": autn,

        "xres": xres,

        "kasme": kasme,

        "hop_by_hop_id": msg["hop_by_hop_id"],

        "end_to_end_id": msg["end_to_end_id"],

    }





def build_s6a_ulr(

    imsi: str,

    plmn_id: bytes = b"\x00\xf1\x10",

    hbid: int = 1,

    eeid: int = 1,

    origin_host: str = "mme.epc.mnc001.mcc001.3gppnetwork.org",

    origin_realm: str = "epc.mnc001.mcc001.3gppnetwork.org",

    dest_realm: str = "epc.mnc001.mcc001.3gppnetwork.org",

) -> bytes:

    """Build S6a Update-Location-Request (ULR) per TS 29.272 §5.2.1.1."""

    session_id = f"{origin_host};98765432;{eeid}".encode("utf-8")

    avps = [

        make_avp(AVP_SESSION_ID, session_id, mandatory=True),

        make_avp(AVP_AUTH_SESSION_STATE, struct.pack(">I", 1), mandatory=True),

        make_avp(AVP_ORIGIN_HOST, origin_host.encode("utf-8"), mandatory=True),

        make_avp(AVP_ORIGIN_REALM, origin_realm.encode("utf-8"), mandatory=True),

        make_avp(AVP_DESTINATION_REALM, dest_realm.encode("utf-8"), mandatory=True),

        make_avp(AVP_USER_NAME, imsi.encode("utf-8"), mandatory=True),

        make_avp(AVP_VISITED_PLMN_ID, plmn_id, vendor_id=VENDOR_3GPP, mandatory=True),

        make_avp(1032, struct.pack(">I", 1004), vendor_id=VENDOR_3GPP, mandatory=True),  # RAT-Type: EUTRAN

        make_avp(1405, struct.pack(">I", 1), vendor_id=VENDOR_3GPP, mandatory=True),     # ULR-Flags

    ]

    return build_diameter_msg(

        cmd_code=CMD_UPDATE_LOCATION,

        app_id=APP_S6A,

        avps=avps,

        is_request=True,

        hbid=hbid,

        eeid=eeid,

    )





def decode_s6a_ulr(raw: bytes) -> Dict[str, Any]:

    """Decode S6a ULR message."""

    msg = decode_diameter_msg(raw)

    imsi = None

    plmn_id = None

    session_id = None



    for a in msg["avps"]:

        code = a["code"]

        data = a["data"]

        if code == AVP_USER_NAME:

            imsi = data.decode("utf-8")

        elif code == AVP_VISITED_PLMN_ID and a["vendor_id"] == VENDOR_3GPP:

            plmn_id = data

        elif code == AVP_SESSION_ID:

            session_id = data.decode("utf-8", errors="ignore")



    return {

        "imsi": imsi,

        "plmn_id": plmn_id,

        "session_id": session_id,

        "hop_by_hop_id": msg["hop_by_hop_id"],

        "end_to_end_id": msg["end_to_end_id"],

    }





def build_s6a_ula(

    result_code: int = DIAMETER_SUCCESS,

    hbid: int = 1,

    eeid: int = 1,

    origin_host: str = "hss.epc.mnc001.mcc001.3gppnetwork.org",

    origin_realm: str = "epc.mnc001.mcc001.3gppnetwork.org",

    session_id: Optional[str] = None,

) -> bytes:

    """Build S6a Update-Location-Answer (ULA) per TS 29.272 §5.2.1.2."""

    sess = (session_id or f"{origin_host};98765432;{eeid}").encode("utf-8")

    avps = [

        make_avp(AVP_SESSION_ID, sess, mandatory=True),

        make_avp(AVP_AUTH_SESSION_STATE, struct.pack(">I", 1), mandatory=True),

        make_avp(AVP_ORIGIN_HOST, origin_host.encode("utf-8"), mandatory=True),

        make_avp(AVP_ORIGIN_REALM, origin_realm.encode("utf-8"), mandatory=True),

        make_avp(AVP_RESULT_CODE, struct.pack(">I", result_code), mandatory=True),

    ]

    return build_diameter_msg(

        cmd_code=CMD_UPDATE_LOCATION,

        app_id=APP_S6A,

        avps=avps,

        is_request=False,

        hbid=hbid,

        eeid=eeid,

    )





def decode_s6a_ula(raw: bytes) -> Dict[str, Any]:

    """Decode S6a ULA message."""

    msg = decode_diameter_msg(raw)

    result_code = None

    session_id = None



    for a in msg["avps"]:

        code = a["code"]

        data = a["data"]

        if code == AVP_RESULT_CODE:

            result_code = struct.unpack(">I", data)[0]

        elif code == AVP_SESSION_ID:

            session_id = data.decode("utf-8", errors="ignore")



    return {

        "result_code": result_code,

        "session_id": session_id,

        "hop_by_hop_id": msg["hop_by_hop_id"],

        "end_to_end_id": msg["end_to_end_id"],

    }





# --- Diameter Rx Interface (TS 29.214) ---



def build_rx_aar(

    session_id: str = "pcscf.ims.mnc001.mcc001.3gppnetwork.org;1234;5678",

    origin_host: str = "pcscf.ims.mnc001.mcc001.3gppnetwork.org",

    origin_realm: str = "ims.mnc001.mcc001.3gppnetwork.org",

    dest_realm: str = "epc.mnc001.mcc001.3gppnetwork.org",

    media_type: int = 0,  # 0 = audio

    bandwidth_kbps: int = 64,

    hbid: int = 1,

    eeid: int = 1,

    ue_ip: Optional[str] = None,

) -> bytes:

    """Build Diameter Rx AA-Request (AAR) for VoLTE QoS authorization."""

    media_comp = (

        make_avp(AVP_MEDIA_TYPE, struct.pack(">I", media_type), vendor_id=VENDOR_3GPP)

        + make_avp(AVP_MAX_REQUESTED_BANDWIDTH_DL, struct.pack(">I", bandwidth_kbps * 1000), vendor_id=VENDOR_3GPP)

        + make_avp(AVP_MAX_REQUESTED_BANDWIDTH_UL, struct.pack(">I", bandwidth_kbps * 1000), vendor_id=VENDOR_3GPP)

    )

    avps = [

        make_avp(AVP_SESSION_ID, session_id.encode("utf-8")),

        make_avp(AVP_ORIGIN_HOST, origin_host.encode("utf-8")),

        make_avp(AVP_ORIGIN_REALM, origin_realm.encode("utf-8")),

        make_avp(AVP_DESTINATION_REALM, dest_realm.encode("utf-8")),

        make_avp(AVP_AUTH_SESSION_STATE, struct.pack(">I", 1)),

        make_avp(AVP_MEDIA_COMPONENT_DESCRIPTION, media_comp, vendor_id=VENDOR_3GPP),

    ]

    if ue_ip:

        import socket as _sock

        avps.append(make_avp(AVP_FRAMED_IP_ADDRESS, _sock.inet_aton(ue_ip)))

    return build_diameter_msg(

        cmd_code=CMD_AA,

        app_id=APP_RX,

        avps=avps,

        is_request=True,

        hbid=hbid,

        eeid=eeid,

    )





def build_rx_aaa(

    session_id: str = "pcscf.ims.mnc001.mcc001.3gppnetwork.org;1234;5678",

    result_code: int = DIAMETER_SUCCESS,

    origin_host: str = "pcrf.epc.mnc001.mcc001.3gppnetwork.org",

    origin_realm: str = "epc.mnc001.mcc001.3gppnetwork.org",

    hbid: int = 1,

    eeid: int = 1,

) -> bytes:

    """Build Diameter Rx AA-Answer (AAA)."""

    avps = [

        make_avp(AVP_SESSION_ID, session_id.encode("utf-8")),

        make_avp(AVP_RESULT_CODE, struct.pack(">I", result_code)),

        make_avp(AVP_ORIGIN_HOST, origin_host.encode("utf-8")),

        make_avp(AVP_ORIGIN_REALM, origin_realm.encode("utf-8")),

        make_avp(AVP_AUTH_SESSION_STATE, struct.pack(">I", 1)),

    ]

    return build_diameter_msg(

        cmd_code=CMD_AA,

        app_id=APP_RX,

        avps=avps,

        is_request=False,

        hbid=hbid,

        eeid=eeid,

    )





def decode_rx_aar(raw: bytes) -> Dict[str, Any]:

    """Decode Diameter Rx AAR message."""

    msg = decode_diameter_msg(raw)

    session_id = None

    media_type = None

    bw_dl = None

    bw_ul = None

    framed_ip = None



    for a in msg["avps"]:

        if a["code"] == AVP_SESSION_ID:

            session_id = a["data"].decode("utf-8", errors="ignore")

        elif a["code"] == AVP_FRAMED_IP_ADDRESS and len(a["data"]) == 4:

            import socket as _sock

            framed_ip = _sock.inet_ntoa(a["data"])

        elif a["code"] == AVP_MEDIA_COMPONENT_DESCRIPTION and a["vendor_id"] == VENDOR_3GPP:

            sub_avps = parse_avps(a["data"])

            for sub in sub_avps:

                if sub["code"] == AVP_MEDIA_TYPE and sub["vendor_id"] == VENDOR_3GPP:

                    media_type = struct.unpack(">I", sub["data"])[0]

                elif sub["code"] == AVP_MAX_REQUESTED_BANDWIDTH_DL and sub["vendor_id"] == VENDOR_3GPP:

                    bw_dl = struct.unpack(">I", sub["data"])[0]

                elif sub["code"] == AVP_MAX_REQUESTED_BANDWIDTH_UL and sub["vendor_id"] == VENDOR_3GPP:

                    bw_ul = struct.unpack(">I", sub["data"])[0]



    return {

        "command_code": msg["command_code"],

        "is_request": msg["is_request"],

        "session_id": session_id,

        "media_type": media_type,

        "bandwidth_dl": bw_dl,

        "bandwidth_ul": bw_ul,

        "framed_ip": framed_ip,

        "hop_by_hop_id": msg["hop_by_hop_id"],

        "end_to_end_id": msg["end_to_end_id"],

    }









def build_rx_str(

    session_id: str = "pcscf.ims.mnc001.mcc001.3gppnetwork.org;1234;5678",

    origin_host: str = "pcscf.ims.mnc001.mcc001.3gppnetwork.org",

    origin_realm: str = "ims.mnc001.mcc001.3gppnetwork.org",

    dest_realm: str = "epc.mnc001.mcc001.3gppnetwork.org",

    termination_cause: int = 1,

    hbid: int = 2,

    eeid: int = 2,

    ue_ip: Optional[str] = None,

) -> bytes:

    """Build Diameter Rx Session-Termination-Request (STR) per TS 29.214."""

    avps = [

        make_avp(AVP_SESSION_ID, session_id.encode("utf-8")),

        make_avp(AVP_ORIGIN_HOST, origin_host.encode("utf-8")),

        make_avp(AVP_ORIGIN_REALM, origin_realm.encode("utf-8")),

        make_avp(AVP_DESTINATION_REALM, dest_realm.encode("utf-8")),

        make_avp(AVP_AUTH_SESSION_STATE, struct.pack(">I", 1)),

        make_avp(AVP_TERMINATION_CAUSE, struct.pack(">I", termination_cause)),

    ]

    if ue_ip:

        import socket as _sock

        avps.append(make_avp(AVP_FRAMED_IP_ADDRESS, _sock.inet_aton(ue_ip)))

    return build_diameter_msg(

        cmd_code=CMD_SESSION_TERMINATION,

        app_id=APP_RX,

        avps=avps,

        is_request=True,

        hbid=hbid,

        eeid=eeid,

    )





def build_rx_sta(

    session_id: str = "pcscf.ims.mnc001.mcc001.3gppnetwork.org;1234;5678",

    result_code: int = DIAMETER_SUCCESS,

    origin_host: str = "pcrf.epc.mnc001.mcc001.3gppnetwork.org",

    origin_realm: str = "epc.mnc001.mcc001.3gppnetwork.org",

    hbid: int = 2,

    eeid: int = 2,

) -> bytes:

    """Build Diameter Rx Session-Termination-Answer (STA)."""

    avps = [

        make_avp(AVP_SESSION_ID, session_id.encode("utf-8")),

        make_avp(AVP_RESULT_CODE, struct.pack(">I", result_code)),

        make_avp(AVP_ORIGIN_HOST, origin_host.encode("utf-8")),

        make_avp(AVP_ORIGIN_REALM, origin_realm.encode("utf-8")),

        make_avp(AVP_AUTH_SESSION_STATE, struct.pack(">I", 1)),

    ]

    return build_diameter_msg(

        cmd_code=CMD_SESSION_TERMINATION,

        app_id=APP_RX,

        avps=avps,

        is_request=False,

        hbid=hbid,

        eeid=eeid,

    )



# --- Diameter Gx Interface (TS 29.212) ---



def build_gx_rar(

    session_id: str = "pgw.epc.mnc001.mcc001.3gppnetwork.org;9999;1111",

    origin_host: str = "pcrf.epc.mnc001.mcc001.3gppnetwork.org",

    origin_realm: str = "epc.mnc001.mcc001.3gppnetwork.org",

    dest_realm: str = "epc.mnc001.mcc001.3gppnetwork.org",

    qci: int = 1,

    rule_name: str = "volte-voice",

    hbid: int = 1,

    eeid: int = 1,

    ue_ip: Optional[str] = None,

) -> bytes:

    """Build Diameter Gx Re-Auth-Request (RAR) installing VoLTE QCI 1 charging rule."""

    qos_info = make_avp(AVP_QOS_CLASS_IDENTIFIER, struct.pack(">I", qci), vendor_id=VENDOR_3GPP)

    rule_def = make_avp(AVP_CHARGING_RULE_NAME, rule_name.encode("utf-8"), vendor_id=VENDOR_3GPP) + qos_info

    rule_install = make_avp(AVP_CHARGING_RULE_INSTALL, rule_def, vendor_id=VENDOR_3GPP)



    avps = [

        make_avp(AVP_SESSION_ID, session_id.encode("utf-8")),

        make_avp(AVP_ORIGIN_HOST, origin_host.encode("utf-8")),

        make_avp(AVP_ORIGIN_REALM, origin_realm.encode("utf-8")),

        make_avp(AVP_DESTINATION_REALM, dest_realm.encode("utf-8")),

        make_avp(AVP_AUTH_SESSION_STATE, struct.pack(">I", 1)),

        make_avp(AVP_RE_AUTH_REQUEST_TYPE, struct.pack(">I", 0)),  # AUTHORIZE_ONLY

        rule_install,

    ]

    if ue_ip:

        import socket as _sock

        avps.append(make_avp(AVP_FRAMED_IP_ADDRESS, _sock.inet_aton(ue_ip)))

    return build_diameter_msg(

        cmd_code=CMD_RE_AUTH,

        app_id=APP_GX,

        avps=avps,

        is_request=True,

        hbid=hbid,

        eeid=eeid,

    )





def build_gx_raa(

    session_id: str = "pgw.epc.mnc001.mcc001.3gppnetwork.org;9999;1111",

    result_code: int = DIAMETER_SUCCESS,

    origin_host: str = "pgw.epc.mnc001.mcc001.3gppnetwork.org",

    origin_realm: str = "epc.mnc001.mcc001.3gppnetwork.org",

    hbid: int = 1,

    eeid: int = 1,

) -> bytes:

    """Build Diameter Gx Re-Auth-Answer (RAA)."""

    avps = [

        make_avp(AVP_SESSION_ID, session_id.encode("utf-8")),

        make_avp(AVP_RESULT_CODE, struct.pack(">I", result_code)),

        make_avp(AVP_ORIGIN_HOST, origin_host.encode("utf-8")),

        make_avp(AVP_ORIGIN_REALM, origin_realm.encode("utf-8")),

        make_avp(AVP_AUTH_SESSION_STATE, struct.pack(">I", 1)),

    ]

    return build_diameter_msg(

        cmd_code=CMD_RE_AUTH,

        app_id=APP_GX,

        avps=avps,

        is_request=False,

        hbid=hbid,

        eeid=eeid,

    )







def build_gx_rar_remove(

    session_id: str = "pgw.epc.mnc001.mcc001.3gppnetwork.org;9999;1111",

    origin_host: str = "pcrf.epc.mnc001.mcc001.3gppnetwork.org",

    origin_realm: str = "epc.mnc001.mcc001.3gppnetwork.org",

    dest_realm: str = "epc.mnc001.mcc001.3gppnetwork.org",

    rule_name: str = "volte-voice",

    hbid: int = 1,

    eeid: int = 1,

    ue_ip: Optional[str] = None,

) -> bytes:

    """Build Diameter Gx Re-Auth-Request (RAR) removing charging rule."""

    rule_def = make_avp(AVP_CHARGING_RULE_NAME, rule_name.encode("utf-8"), vendor_id=VENDOR_3GPP)

    rule_remove = make_avp(AVP_CHARGING_RULE_REMOVE, rule_def, vendor_id=VENDOR_3GPP)

    avps = [

        make_avp(AVP_SESSION_ID, session_id.encode("utf-8")),

        make_avp(AVP_ORIGIN_HOST, origin_host.encode("utf-8")),

        make_avp(AVP_ORIGIN_REALM, origin_realm.encode("utf-8")),

        make_avp(AVP_DESTINATION_REALM, dest_realm.encode("utf-8")),

        make_avp(AVP_AUTH_SESSION_STATE, struct.pack(">I", 1)),

        make_avp(AVP_RE_AUTH_REQUEST_TYPE, struct.pack(">I", 0)),

        rule_remove,

    ]

    if ue_ip:

        import socket as _sock

        avps.append(make_avp(AVP_FRAMED_IP_ADDRESS, _sock.inet_aton(ue_ip)))

    return build_diameter_msg(

        cmd_code=CMD_RE_AUTH,

        app_id=APP_GX,

        avps=avps,

        is_request=True,

        hbid=hbid,

        eeid=eeid,

    )





def decode_gx_rar(raw: bytes) -> Dict[str, Any]:

    """Decode Diameter Gx RAR message."""

    msg = decode_diameter_msg(raw)

    session_id = None

    qci = None

    rule_name = None

    rule_remove = None

    framed_ip = None



    for a in msg["avps"]:

        if a["code"] == AVP_SESSION_ID:

            session_id = a["data"].decode("utf-8", errors="ignore")

        elif a["code"] == AVP_FRAMED_IP_ADDRESS and len(a["data"]) == 4:

            import socket as _sock

            framed_ip = _sock.inet_ntoa(a["data"])

        elif a["code"] == AVP_CHARGING_RULE_INSTALL and a["vendor_id"] == VENDOR_3GPP:

            sub_avps = parse_avps(a["data"])

            for sub in sub_avps:

                if sub["code"] == AVP_CHARGING_RULE_NAME and sub["vendor_id"] == VENDOR_3GPP:

                    rule_name = sub["data"].decode("utf-8", errors="ignore")

                elif sub["code"] == AVP_QOS_CLASS_IDENTIFIER and sub["vendor_id"] == VENDOR_3GPP:

                    qci = struct.unpack(">I", sub["data"])[0]

        elif a["code"] == AVP_CHARGING_RULE_REMOVE and a["vendor_id"] == VENDOR_3GPP:

            sub_avps = parse_avps(a["data"])

            for sub in sub_avps:

                if sub["code"] == AVP_CHARGING_RULE_NAME and sub["vendor_id"] == VENDOR_3GPP:

                    rule_remove = sub["data"].decode("utf-8", errors="ignore")



    return {

        "command_code": msg["command_code"],

        "is_request": msg["is_request"],

        "session_id": session_id,

        "rule_name": rule_name,

        "rule_remove": rule_remove,

        "qci": qci,

        "framed_ip": framed_ip,

        "hop_by_hop_id": msg["hop_by_hop_id"],

        "end_to_end_id": msg["end_to_end_id"],

    }

