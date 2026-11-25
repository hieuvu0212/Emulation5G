"""4G LTE / EPC GTPv2-C Protocol Codec per 3GPP TS 29.274.







Provides binary encoding and decoding for control plane messages on S11, S5, and S10 interfaces:



- Messages:



  - Echo Request (Type 1) / Echo Response (Type 2)



  - Create Session Request (Type 32) / Create Session Response (Type 33)



  - Modify Bearer Request (Type 34) / Modify Bearer Response (Type 35)



  - Delete Session Request (Type 36) / Delete Session Response (Type 37)



  - Change Notification Request (Type 38) / Change Notification Response (Type 39)



  - Release Access Bearers Request (Type 170) / Release Access Bearers Response (Type 171)



  - Downlink Data Notification (Type 176) / Downlink Data Notification Acknowledge (Type 177)



  - Identification Request (Type 128) / Identification Response (Type 129)



  - Context Request (Type 130) / Context Response (Type 131) / Context Acknowledge (Type 132)



- Information Elements (IEs):



  - IMSI (Type 1)



  - Cause (Type 2)



  - Recovery / Restart Counter (Type 3)



  - APN (Type 71)



  - Aggregate Maximum Bit Rate (AMBR, Type 72)



  - EPS Bearer ID (EBI, Type 73)



  - IP Address (Type 74)



  - Fully Qualified TEID (F-TEID, Type 87)



  - Bearer Context (Type 93 - Grouped)



  - PDN Address Allocation (PAA, Type 79)



  - Bearer Level QoS (Type 80)



  - RAT Type (Type 82)



  - Serving Network (Type 83)



"""







from __future__ import annotations







import ipaddress



import struct



from typing import Any, Dict, List, Optional, Tuple, Union







# GTPv2-C Message Types (TS 29.274 §6.1)



MSG_ECHO_REQUEST = 1



MSG_ECHO_RESPONSE = 2



MSG_CREATE_SESSION_REQUEST = 32



MSG_CREATE_SESSION_RESPONSE = 33



MSG_MODIFY_BEARER_REQUEST = 34



MSG_MODIFY_BEARER_RESPONSE = 35



MSG_DELETE_SESSION_REQUEST = 36



MSG_DELETE_SESSION_RESPONSE = 37



MSG_CREATE_BEARER_REQUEST = 95



MSG_CREATE_BEARER_RESPONSE = 96



MSG_UPDATE_BEARER_REQUEST = 97



MSG_UPDATE_BEARER_RESPONSE = 98



MSG_DELETE_BEARER_REQUEST = 99



MSG_DELETE_BEARER_RESPONSE = 100



MSG_RELEASE_ACCESS_BEARERS_REQUEST = 170



MSG_RELEASE_ACCESS_BEARERS_RESPONSE = 171



MSG_DOWNLINK_DATA_NOTIFICATION = 176



MSG_DOWNLINK_DATA_NOTIFICATION_ACK = 177



MSG_CONTEXT_REQUEST = 130



MSG_CONTEXT_RESPONSE = 131



MSG_CONTEXT_ACKNOWLEDGE = 132







# GTPv2-C IE Types (TS 29.274 §7 & §8)



IE_IMSI = 1



IE_CAUSE = 2



IE_RECOVERY = 3



IE_APN = 71



IE_AMBR = 72



IE_EBI = 73



IE_PAA = 79



IE_BEARER_QOS = 80



IE_RAT_TYPE = 82



IE_SERVING_NETWORK = 83



IE_F_TEID = 87



IE_BEARER_CONTEXT = 93



IE_CHARGING_ID = 94



IE_BEARER_FLAGS = 97







# GTPv2 Cause Values



CAUSE_REQUEST_ACCEPTED = 16



CAUSE_REQUEST_REJECTED = 64



CAUSE_MANDATORY_IE_MISSING = 70



CAUSE_CONTEXT_NOT_FOUND = 65







# RAT Types



RAT_TYPE_EUTRAN = 6







# Interface Types for F-TEID



IFACE_S1_U_ENB_GTP_U = 0



IFACE_S1_U_SGW_GTP_U = 1



IFACE_S12_RNC_GTP_U = 2



IFACE_S11_MME_GTP_C = 10



IFACE_S11_SGW_GTP_C = 11



IFACE_S5_S8_SGW_GTP_C = 4



IFACE_S5_S8_PGW_GTP_C = 5



IFACE_S5_S8_SGW_GTP_U = 6



IFACE_S5_S8_PGW_GTP_U = 7



IFACE_S10_MME_GTP_C = 12











def make_gtpv2_ie(ie_type: int, value: bytes, instance: int = 0) -> bytes:



    """Build a standard GTPv2 Type-Length-Instance TLV IE."""



    length = len(value)



    # Header: Type (1B) | Length (2B, big-endian) | Spare (4b: 0) & Instance (4b)



    hdr = struct.pack(">HBB", (ie_type << 8) | ((length >> 8) & 0xFF), length & 0xFF, instance & 0x0F)



    # Actually standard is: Type (1B), Length (2B), Instance (1B)



    return bytes([ie_type]) + struct.pack(">H", length) + bytes([instance & 0x0F]) + value











def make_imsi_ie(imsi: str, instance: int = 0) -> bytes:



    """Encode IMSI IE (Type 1) in 3GPP BCD format."""



    digits = [int(c) for c in str(imsi)]



    if len(digits) % 2 != 0:



        digits.append(0x0F)



    bcd_bytes = bytearray()



    for i in range(0, len(digits), 2):



        d1 = digits[i]



        d2 = digits[i + 1]



        bcd_bytes.append((d2 << 4) | d1)



    return make_gtpv2_ie(IE_IMSI, bytes(bcd_bytes), instance)











def decode_imsi_ie(val: bytes) -> str:



    """Decode IMSI from BCD bytes."""



    digits = []



    for b in val:



        d1 = b & 0x0F



        d2 = (b >> 4) & 0x0F



        digits.append(str(d1))



        if d2 != 0x0F:



            digits.append(str(d2))



    return "".join(digits)











def make_cause_ie(cause_value: int = CAUSE_REQUEST_ACCEPTED, instance: int = 0) -> bytes:



    """Encode Cause IE (Type 2). Length is 2 bytes: CauseValue (1B), Flags (1B)."""



    return make_gtpv2_ie(IE_CAUSE, bytes([cause_value & 0xFF, 0x00]), instance)











def make_recovery_ie(restart_counter: int = 1, instance: int = 0) -> bytes:



    """Encode Recovery IE (Type 3)."""



    return make_gtpv2_ie(IE_RECOVERY, bytes([restart_counter & 0xFF]), instance)











def make_apn_ie(apn: str, instance: int = 0) -> bytes:



    """Encode APN IE (Type 71) in DNS label format."""



    labels = apn.strip().split(".")



    data = bytearray()



    for label in labels:



        b_label = label.encode("utf-8")



        data.append(len(b_label))



        data.extend(b_label)



    return make_gtpv2_ie(IE_APN, bytes(data), instance)











def decode_apn_ie(val: bytes) -> str:



    """Decode APN from DNS label bytes."""



    labels = []



    idx = 0



    while idx < len(val):



        length = val[idx]



        idx += 1



        if length == 0:



            break



        labels.append(val[idx : idx + length].decode("utf-8", errors="ignore"))



        idx += length



    return ".".join(labels)











def make_ebi_ie(ebi: int = 5, instance: int = 0) -> bytes:



    """Encode EPS Bearer ID (EBI, Type 73)."""



    return make_gtpv2_ie(IE_EBI, bytes([ebi & 0x0F]), instance)











def make_f_teid_ie(



    interface_type: int,



    teid: int,



    ipv4_addr: str,



    ipv6_addr: Optional[str] = None,



    instance: int = 0,



) -> bytes:



    """Encode Fully Qualified TEID (F-TEID, Type 87)."""



    flags = 0



    val = bytearray()



    has_ipv4 = ipv4_addr is not None



    has_ipv6 = ipv6_addr is not None







    flags = ((1 if has_ipv4 else 0) << 7) | ((1 if has_ipv6 else 0) << 6) | (interface_type & 0x3F)



    val.append(flags)



    val.extend(struct.pack(">I", teid))







    if has_ipv4:



        val.extend(ipaddress.IPv4Address(ipv4_addr).packed)



    if has_ipv6:



        val.extend(ipaddress.IPv6Address(ipv6_addr).packed)







    return make_gtpv2_ie(IE_F_TEID, bytes(val), instance)











def decode_f_teid_ie(val: bytes) -> Dict[str, Any]:



    """Decode F-TEID IE."""



    if len(val) < 5:



        return {}



    flags = val[0]



    has_ipv4 = bool(flags & 0x80)



    has_ipv6 = bool(flags & 0x40)



    iface_type = flags & 0x3F



    teid = struct.unpack(">I", val[1:5])[0]



    idx = 5



    ipv4 = None



    ipv6 = None



    if has_ipv4 and len(val) >= idx + 4:



        ipv4 = str(ipaddress.IPv4Address(val[idx : idx + 4]))



        idx += 4



    if has_ipv6 and len(val) >= idx + 16:



        ipv6 = str(ipaddress.IPv6Address(val[idx : idx + 16]))



    return {



        "interface_type": iface_type,



        "teid": teid,



        "ipv4": ipv4,



        "ipv6": ipv6,



    }











def make_paa_ie(ipv4_addr: str = "10.45.0.2", instance: int = 0) -> bytes:



    """Encode PDN Address Allocation (PAA, Type 79) for IPv4."""



    # PDN Type: 1 = IPv4 (1B) + 4-byte IPv4 address



    val = bytes([0x01]) + ipaddress.IPv4Address(ipv4_addr).packed



    return make_gtpv2_ie(IE_PAA, val, instance)











def decode_paa_ie(val: bytes) -> Optional[str]:



    """Decode PAA IE."""



    if len(val) >= 5 and val[0] == 1:



        return str(ipaddress.IPv4Address(val[1:5]))



    return None











def make_bearer_qos_ie(



    qci: int = 9,



    priority_level: int = 1,



    pre_emption_cap: bool = False,



    pre_emption_vuln: bool = False,



    instance: int = 0,



) -> bytes:



    """Encode Bearer Level QoS (Type 80)."""



    # Octet 5: ARP (flags)



    arp = ((1 if pre_emption_cap else 0) << 6) | ((priority_level & 0x0F) << 2) | (1 if pre_emption_vuln else 0)



    # Octet 6: QCI



    # Octets 7-11: MBR UL, 12-16: MBR DL, 17-21: GBR UL, 22-26: GBR DL (5 bytes each)



    val = bytes([arp, qci & 0xFF]) + (b"\x00" * 20)



    return make_gtpv2_ie(IE_BEARER_QOS, val, instance)











def make_rat_type_ie(rat_type: int = RAT_TYPE_EUTRAN, instance: int = 0) -> bytes:



    """Encode RAT Type (Type 82)."""



    return make_gtpv2_ie(IE_RAT_TYPE, bytes([rat_type & 0xFF]), instance)











def make_serving_network_ie(mcc: str = "001", mnc: str = "01", instance: int = 0) -> bytes:



    """Encode Serving Network (Type 83) in 3-byte BCD."""



    mcc_digits = [int(d) for d in str(mcc)]



    mnc_digits = [int(d) for d in str(mnc)]



    d1, d2, d3 = mcc_digits[0], mcc_digits[1], mcc_digits[2]



    if len(mnc_digits) == 2:



        m1, m2 = mnc_digits[0], mnc_digits[1]



        m3 = 0x0F



    else:



        m1, m2, m3 = mnc_digits[0], mnc_digits[1], mnc_digits[2]



    b1 = (d2 << 4) | d1



    b2 = (m3 << 4) | d3



    b3 = (m2 << 4) | m1



    return make_gtpv2_ie(IE_SERVING_NETWORK, bytes([b1, b2, b3]), instance)











def make_bearer_context_ie(sub_ies: Union[bytes, List[bytes]], instance: int = 0) -> bytes:



    """Encode Grouped Bearer Context IE (Type 93)."""



    if isinstance(sub_ies, list):



        sub_ies = b"".join(sub_ies)



    return make_gtpv2_ie(IE_BEARER_CONTEXT, sub_ies, instance)











# --- GTPv2-C Message Construction & Parsing ---







def build_gtpv2_msg(



    msg_type: int,



    teid: Optional[int] = None,



    seq: int = 1,



    ies: Optional[List[bytes]] = None,



) -> bytes:



    """Build a complete GTPv2-C datagram.







    Header format (TS 29.274 §5):



    If TEID is present (T=1):



        Flags (0x48: v2, T=1) | MsgType (1B) | MsgLength (2B)



        TEID (4B) | Seq (3B) | Spare (1B)



    If TEID is None (T=0):



        Flags (0x40: v2, T=0) | MsgType (1B) | MsgLength (2B)



        Seq (3B) | Spare (1B)



    """



    body = b"".join(ies or [])



    seq_bytes = bytes([(seq >> 16) & 0xFF, (seq >> 8) & 0xFF, seq & 0xFF, 0x00])







    if teid is not None:



        flags = 0x48  # Version 2, T=1



        header_tail = struct.pack(">I", teid) + seq_bytes



    else:



        flags = 0x40  # Version 2, T=0



        header_tail = seq_bytes







    msg_len = len(header_tail) + len(body) - 4



    header = bytes([flags, msg_type & 0xFF]) + struct.pack(">H", msg_len) + header_tail



    return header + body











def parse_gtpv2_msg(raw: bytes) -> Dict[str, Any]:



    """Parse GTPv2-C message header and extract top-level IEs."""



    if len(raw) < 8:



        raise ValueError(f"GTPv2 message too short: {len(raw)} bytes")







    flags = raw[0]



    version = (flags >> 5) & 0x07



    has_teid = bool(flags & 0x08)



    msg_type = raw[1]



    msg_len = struct.unpack(">H", raw[2:4])[0]







    teid = None



    if has_teid:



        if len(raw) < 12:



            raise ValueError(f"GTPv2 message with TEID too short: {len(raw)} bytes")



        teid = struct.unpack(">I", raw[4:8])[0]



        seq = (raw[8] << 16) | (raw[9] << 8) | raw[10]



        payload = raw[12:]



    else:



        seq = (raw[4] << 16) | (raw[5] << 8) | raw[6]



        payload = raw[8:]







    # Parse IEs



    ies: List[Dict[str, Any]] = []



    idx = 0



    while idx + 4 <= len(payload):



        ie_type = payload[idx]



        ie_len = struct.unpack(">H", payload[idx + 1 : idx + 3])[0]



        instance = payload[idx + 3] & 0x0F



        val = payload[idx + 4 : idx + 4 + ie_len]



        ies.append({



            "type": ie_type,



            "len": ie_len,



            "instance": instance,



            "val": val,



        })



        idx += 4 + ie_len







    return {



        "version": version,



        "has_teid": has_teid,



        "msg_type": msg_type,



        "teid": teid,



        "seq": seq,



        "ies": ies,



    }







def build_create_bearer_request(

    mme_s11_teid: int,

    seq: int = 1,

    ebi: int = 6,

    qci: int = 1,

    sgw_s1u_ip: str = "127.0.0.22",

    sgw_s1u_teid: int = 1002,

    charging_id: int = 1234,

    linked_ebi: int = 5,

) -> bytes:

    """Build GTPv2 Create Bearer Request (TS 29.274 §7.2.3)."""

    bearer_ies = [

        make_ebi_ie(ebi),

        make_bearer_qos_ie(qci=qci, priority_level=1),

        make_f_teid_ie(IFACE_S1_U_SGW_GTP_U, sgw_s1u_teid, sgw_s1u_ip),

        make_gtpv2_ie(IE_CHARGING_ID, struct.pack(">I", charging_id)),

    ]

    ies = [

        make_ebi_ie(linked_ebi),

        make_bearer_context_ie(bearer_ies),

    ]

    return build_gtpv2_msg(msg_type=MSG_CREATE_BEARER_REQUEST, teid=mme_s11_teid, seq=seq, ies=ies)





def build_create_bearer_response(

    sgw_s11_teid: int,

    seq: int = 1,

    ebi: int = 6,

    enb_s1u_ip: str = "127.0.0.20",

    enb_s1u_teid: int = 2002,

    cause: int = CAUSE_REQUEST_ACCEPTED,

) -> bytes:

    """Build GTPv2 Create Bearer Response (TS 29.274 §7.2.4)."""

    bearer_ies = [

        make_ebi_ie(ebi),

        make_cause_ie(cause),

        make_f_teid_ie(IFACE_S1_U_ENB_GTP_U, enb_s1u_teid, enb_s1u_ip),

    ]

    ies = [

        make_cause_ie(cause),

        make_bearer_context_ie(bearer_ies),

    ]

    return build_gtpv2_msg(msg_type=MSG_CREATE_BEARER_RESPONSE, teid=sgw_s11_teid, seq=seq, ies=ies)





def build_delete_bearer_request(

    mme_s11_teid: int,

    seq: int = 1,

    ebi: int = 6,

) -> bytes:

    """Build GTPv2 Delete Bearer Request (TS 29.274 §7.2.9)."""

    ies = [

        make_ebi_ie(ebi),

    ]

    return build_gtpv2_msg(msg_type=MSG_DELETE_BEARER_REQUEST, teid=mme_s11_teid, seq=seq, ies=ies)





def build_delete_bearer_response(

    sgw_s11_teid: int,

    seq: int = 1,

    ebi: int = 6,

    cause: int = CAUSE_REQUEST_ACCEPTED,

) -> bytes:

    """Build GTPv2 Delete Bearer Response (TS 29.274 §7.2.10)."""

    ies = [

        make_cause_ie(cause),

        make_ebi_ie(ebi),

    ]

    return build_gtpv2_msg(msg_type=MSG_DELETE_BEARER_RESPONSE, teid=sgw_s11_teid, seq=seq, ies=ies)





def decode_create_bearer_request(raw: bytes) -> Dict[str, Any]:

    """Decode GTPv2 Create Bearer Request."""

    parsed = parse_gtpv2_msg(raw)

    result: Dict[str, Any] = {

        "msg_type": parsed["msg_type"],

        "teid": parsed["teid"],

        "seq": parsed["seq"],

        "linked_ebi": None,

        "ebi": None,

        "qci": None,

        "sgw_s1u_ip": None,

        "sgw_s1u_teid": None,

        "charging_id": None,

    }

    for ie in parsed["ies"]:

        if ie["type"] == IE_EBI and result["linked_ebi"] is None:

            result["linked_ebi"] = ie["val"][0] & 0x0F

        elif ie["type"] == IE_BEARER_CONTEXT:

            # Parse inner IEs

            sub_payload = ie["val"]

            idx = 0

            while idx + 4 <= len(sub_payload):

                stype = sub_payload[idx]

                slen = struct.unpack(">H", sub_payload[idx + 1 : idx + 3])[0]

                sval = sub_payload[idx + 4 : idx + 4 + slen]

                if stype == IE_EBI:

                    result["ebi"] = sval[0] & 0x0F

                elif stype == IE_BEARER_QOS and len(sval) >= 1:

                    result["qci"] = sval[1] if len(sval) > 1 else sval[0]

                elif stype == IE_F_TEID:

                    fteid = decode_f_teid_ie(sval)

                    result["sgw_s1u_ip"] = fteid.get("ipv4")

                    result["sgw_s1u_teid"] = fteid["teid"]

                elif stype == IE_CHARGING_ID and len(sval) >= 4:

                    result["charging_id"] = struct.unpack(">I", sval[:4])[0]

                idx += 4 + slen

    return result





def decode_create_bearer_response(raw: bytes) -> Dict[str, Any]:

    """Decode GTPv2 Create Bearer Response."""

    parsed = parse_gtpv2_msg(raw)

    result: Dict[str, Any] = {

        "msg_type": parsed["msg_type"],

        "teid": parsed["teid"],

        "seq": parsed["seq"],

        "cause": None,

        "ebi": None,

        "enb_s1u_ip": None,

        "enb_s1u_teid": None,

    }

    for ie in parsed["ies"]:

        if ie["type"] == IE_CAUSE and result["cause"] is None:

            result["cause"] = ie["val"][0] if len(ie["val"]) >= 1 else None

        elif ie["type"] == IE_BEARER_CONTEXT:

            sub_payload = ie["val"]

            idx = 0

            while idx + 4 <= len(sub_payload):

                stype = sub_payload[idx]

                slen = struct.unpack(">H", sub_payload[idx + 1 : idx + 3])[0]

                sval = sub_payload[idx + 4 : idx + 4 + slen]

                if stype == IE_EBI:

                    result["ebi"] = sval[0] & 0x0F

                elif stype == IE_F_TEID:

                    fteid = decode_f_teid_ie(sval)

                    result["enb_s1u_ip"] = fteid.get("ipv4")

                    result["enb_s1u_teid"] = fteid["teid"]

                idx += 4 + slen

    return result



IE_MM_CONTEXT = 107


def make_mm_context_eps_ie(
    kasme: bytes,
    dl_nas_count: int = 0,
    ul_nas_count: int = 0,
    ksi_asme: int = 1,
    cipher_alg: int = 2,
    integ_alg: int = 2,
    ue_net_cap: bytes = b"\xf0\x70",
    instance: int = 0,
) -> bytes:
    """Encode GTPv2-C MM Context (EPS Security Context, Type 107) per TS 29.274 §8.38."""
    oct5 = (4 << 5) | (ksi_asme & 0x07)  # Security Mode = 4 (EPS)
    oct6 = 0x00  # 0 quintuplets, 0 quadruplets, UAMB RI=0, OSCI=0
    oct7 = ((integ_alg & 0x07) << 4) | (cipher_alg & 0x07)
    val = (
        bytes([oct5, oct6, oct7])
        + (dl_nas_count & 0xFFFFFF).to_bytes(3, "big")
        + (ul_nas_count & 0xFFFFFF).to_bytes(3, "big")
        + kasme[:32].ljust(32, b"\x00")
        + bytes([len(ue_net_cap)])
        + ue_net_cap
        + b"\x00\x00"  # MS Net Cap len=0, MEI len=0
    )
    return make_gtpv2_ie(IE_MM_CONTEXT, val, instance)


def decode_mm_context_eps_ie(val: bytes) -> Dict[str, Any]:
    """Decode GTPv2-C MM Context (EPS Security Context, Type 107) value bytes."""
    if len(val) < 41:
        raise ValueError(f"MM Context EPS IE too short: {len(val)} bytes")
    ksi_asme = val[0] & 0x07
    integ_alg = (val[2] >> 4) & 0x07
    cipher_alg = val[2] & 0x07
    dl_nas_count = int.from_bytes(val[3:6], "big")
    ul_nas_count = int.from_bytes(val[6:9], "big")
    kasme = bytes(val[9:41])
    return {
        "ksi_asme": ksi_asme,
        "integ_alg": integ_alg,
        "cipher_alg": cipher_alg,
        "dl_nas_count": dl_nas_count,
        "ul_nas_count": ul_nas_count,
        "kasme": kasme,
    }


# N26 / S10 Inter-RAT Handover Message Types (TS 29.274 §6.1, §7.3)
MSG_FORWARD_RELOCATION_REQUEST = 133
MSG_FORWARD_RELOCATION_RESPONSE = 134
MSG_FORWARD_RELOCATION_COMPLETE_NOTIFICATION = 135
MSG_FORWARD_RELOCATION_COMPLETE_ACK = 136
IFACE_S10_S3_N26 = 12
IE_F_CONTAINER = 118


def make_f_container_ie(container_type: int, data: bytes, instance: int = 0) -> bytes:
    """Encode GTPv2-C F-Container IE (Type 118) per TS 29.274 §8.53."""
    val = bytes([container_type & 0x0F]) + bytes(data)
    return make_gtpv2_ie(IE_F_CONTAINER, val, instance)


def decode_f_container_ie(val: bytes) -> Dict[str, Any]:
    """Decode GTPv2-C F-Container IE (Type 118) value bytes."""
    if not val:
        return {"container_type": 0, "data": b""}
    return {"container_type": val[0] & 0x0F, "data": bytes(val[1:])}
