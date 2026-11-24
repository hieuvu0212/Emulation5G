"""4G LTE Non-Access Stratum (NAS) Protocol Implementation per 3GPP TS 24.301.



Provides codecs and security protection for EMM and ESM:

- EMM Messages:

  - Attach Request (Type 0x41) with embedded ESM PDN Connectivity Request

  - Authentication Request (Type 0x52)

  - Authentication Response (Type 0x53)

  - Authentication Failure (Type 0x5c with optional AUTS)

  - Authentication Reject (Type 0x54)

  - Security Mode Command (Type 0x5d)

  - Security Mode Complete (Type 0x5e)

  - Security Mode Reject (Type 0x5f)

  - Identity Request (Type 0x55)

  - Identity Response (Type 0x56)

- ESM Messages:

  - PDN Connectivity Request (Type 0xd0)

- NAS Security Layer (TS 24.301 §9):

  - Integrity protection via 128-EIA2 (AES-CMAC)

  - Ciphering via 128-EEA2 (AES-CTR)

"""



from __future__ import annotations



import logging

import socket
import struct

from typing import Any, Dict, List, Optional, Tuple



import pycrate_mobile.TS24301_EMM as emm

import pycrate_mobile.TS24301_ESM as esm

from emu5g.crypto.nea2 import compute_nea2

from emu5g.crypto.nia2 import compute_nia2



logger = logging.getLogger(__name__)



# Protocol Discriminators (TS 24.007 §11.2.3.1.1)

PROT_DISC_ESM = 2  # EPS session management

PROT_DISC_EMM = 7  # EPS mobility management



# Security Header Types (TS 24.301 §9.3.1)

SEC_HDR_PLAIN = 0

SEC_HDR_INTEGRITY = 1

SEC_HDR_INTEGRITY_CIPHERED = 2

SEC_HDR_INTEGRITY_NEW_SECURITY_CONTEXT = 3

SEC_HDR_INTEGRITY_CIPHERED_NEW_SECURITY_CONTEXT = 4

SEC_HDR_SERVICE_REQUEST = 12



# EMM Message Types

MSG_ATTACH_REQUEST = 0x41

MSG_ATTACH_ACCEPT = 0x42

MSG_ATTACH_COMPLETE = 0x43

MSG_ATTACH_REJECT = 0x44

MSG_DETACH_REQUEST = 0x45

MSG_DETACH_ACCEPT = 0x46

MSG_TRACKING_AREA_UPDATE_REQUEST = 0x48

MSG_TRACKING_AREA_UPDATE_ACCEPT = 0x49

MSG_TRACKING_AREA_UPDATE_COMPLETE = 0x4A

MSG_TRACKING_AREA_UPDATE_REJECT = 0x4B

MSG_AUTHENTICATION_REQUEST = 0x52

MSG_AUTHENTICATION_RESPONSE = 0x53

MSG_AUTHENTICATION_REJECT = 0x54

MSG_AUTHENTICATION_FAILURE = 0x5C

MSG_IDENTITY_REQUEST = 0x55

MSG_IDENTITY_RESPONSE = 0x56

MSG_SECURITY_MODE_COMMAND = 0x5D

MSG_SECURITY_MODE_COMPLETE = 0x5E

MSG_SECURITY_MODE_REJECT = 0x5F



# ESM Message Types

MSG_PDN_CONNECTIVITY_REQUEST = 0xD0

MSG_ACTIVATE_DEFAULT_EPS_BEARER_CONTEXT_REQUEST = 0xC1

MSG_ACTIVATE_DEFAULT_EPS_BEARER_CONTEXT_ACCEPT = 0xC2



MSG_ACTIVATE_DEDICATED_EPS_BEARER_CONTEXT_REQUEST = 0xC5

MSG_ACTIVATE_DEDICATED_EPS_BEARER_CONTEXT_ACCEPT = 0xC6

MSG_ACTIVATE_DEDICATED_EPS_BEARER_CONTEXT_REJECT = 0xC7

MSG_ESM_INFORMATION_REQUEST = 0xD9

MSG_ESM_INFORMATION_RESPONSE = 0xDA



# EMM Causes (TS 24.301 §Annex A)

CAUSE_ILLEGAL_UE = 3

CAUSE_ILLEGAL_ME = 6

CAUSE_EPS_SERVICES_NOT_ALLOWED = 15

CAUSE_MAC_FAILURE = 20

CAUSE_SYNCH_FAILURE = 21

CAUSE_SECURITY_MODE_REJECTED = 24





def build_pdn_connectivity_request(

    apn: str = "internet",

    request_type: int = 1,

    pdn_type: int = 1,  # 1 = IPv4, 2 = IPv6, 3 = IPv4v6

    pti: int = 1,

) -> bytes:

    """Encode ESM PDN Connectivity Request (TS 24.301 §8.3.20)."""

    req = esm.ESMPDNConnectivityRequest()

    req["ESMHeader"]["EPSBearerId"].set_val(0)

    req["ESMHeader"]["ProtDisc"].set_val(PROT_DISC_ESM)

    req["ESMHeader"]["PTI"].set_val(pti)

    req["ESMHeader"]["Type"].set_val(MSG_PDN_CONNECTIVITY_REQUEST)

    req["PDNType"]["V"].set_val(pdn_type)

    req["RequestType"]["V"].set_val(request_type)

    return req.to_bytes()





def decode_pdn_connectivity_request(raw: bytes) -> Dict[str, Any]:

    """Decode ESM PDN Connectivity Request."""

    req = esm.ESMPDNConnectivityRequest()

    req.from_bytes(raw)

    return {

        "pti": req["ESMHeader"]["PTI"].get_val(),

        "type": req["ESMHeader"]["Type"].get_val(),

        "pdn_type": req["PDNType"]["V"].get_val(),

        "request_type": req["RequestType"]["V"].get_val(),

    }





def build_attach_request(

    imsi: str = "001010000000001",

    eksi: int = 7,  # 7 = no key is available

    esm_pdu: Optional[bytes] = None,

    attach_type: int = 1,  # 1 = EPS attach

) -> bytes:

    """Encode EMM Attach Request (TS 24.301 §8.2.4) with embedded ESMContainer."""

    if esm_pdu is None:

        esm_pdu = build_pdn_connectivity_request()



    req = emm.EMMAttachRequest()

    req["EMMHeader"]["SecHdr"].set_val(SEC_HDR_PLAIN)

    req["EMMHeader"]["ProtDisc"].set_val(PROT_DISC_EMM)

    req["EMMHeader"]["Type"].set_val(MSG_ATTACH_REQUEST)

    req["NAS_KSI"]["V"].set_val(eksi)

    req["EPSAttachType"]["V"].set_val(attach_type)



    eps = emm.EPSID()

    eps.encode(emm.IDTYPE_IMSI, imsi)

    req["EPSID"]["V"].set_val(eps.to_bytes())

    # Standard UE Network Capability: EEA0, EEA1, EEA2, EIA1, EIA2 supported

    req["UENetCap"]["V"].set_val(b"\xf0\x70\x00\x00")

    req["ESMContainer"]["V"].set_val(esm_pdu)



    return req.to_bytes()





def decode_attach_request(raw: bytes) -> Dict[str, Any]:

    """Decode EMM Attach Request and extract embedded ESM container."""

    req = emm.EMMAttachRequest()

    req.from_bytes(raw)

    eps = emm.EPSID()

    eps.from_bytes(req["EPSID"]["EPSID"].to_bytes())

    id_type, imsi = eps.decode()

    esm_bytes = req["ESMContainer"]["V"].get_val()

    ksi_val = req["NAS_KSI"].get_val()

    eksi = ksi_val[0][1] if isinstance(ksi_val, list) and len(ksi_val) > 0 else 7



    return {

        "imsi": imsi,

        "id_type": id_type,

        "eksi": eksi,

        "attach_type": req["EPSAttachType"]["V"].get_val(),

        "esm_pdu": esm_bytes,

    }





def build_auth_request(

    rand: bytes,

    autn: bytes,

    eksi: int = 1,

) -> bytes:

    """Encode EMM Authentication Request (TS 24.301 §8.2.7)."""

    if len(rand) != 16 or len(autn) != 16:

        raise ValueError("RAND and AUTN must be 16 bytes each")



    req = emm.EMMAuthenticationRequest()

    req["EMMHeader"]["SecHdr"].set_val(SEC_HDR_PLAIN)

    req["EMMHeader"]["ProtDisc"].set_val(PROT_DISC_EMM)

    req["EMMHeader"]["Type"].set_val(MSG_AUTHENTICATION_REQUEST)

    req["spare"].set_val(0)

    req["NAS_KSI"]["V"].set_val(eksi & 0x07)

    req["RAND"]["V"].set_val(rand)

    req["AUTN"]["V"].set_val(autn)

    return req.to_bytes()





def decode_auth_request(raw: bytes) -> Dict[str, Any]:

    """Decode EMM Authentication Request."""

    req = emm.EMMAuthenticationRequest()

    req.from_bytes(raw)

    ksi_val = req["NAS_KSI"].get_val()

    eksi = ksi_val[0][1] if isinstance(ksi_val, list) and len(ksi_val) > 0 else 0

    autn_bytes = req["AUTN"]["AUTN"].to_bytes() if "AUTN" in req["AUTN"]._by_name else req["AUTN"]["V"].get_val()

    return {

        "eksi": eksi,

        "rand": req["RAND"]["V"].get_val(),

        "autn": autn_bytes,

    }





def build_auth_response(res: bytes) -> bytes:

    """Encode EMM Authentication Response (TS 24.301 §8.2.8)."""

    resp = emm.EMMAuthenticationResponse()

    resp["EMMHeader"]["SecHdr"].set_val(SEC_HDR_PLAIN)

    resp["EMMHeader"]["ProtDisc"].set_val(PROT_DISC_EMM)

    resp["EMMHeader"]["Type"].set_val(MSG_AUTHENTICATION_RESPONSE)

    resp["RES"]["V"].set_val(res)

    return resp.to_bytes()





def decode_auth_response(raw: bytes) -> Dict[str, Any]:

    """Decode EMM Authentication Response."""

    resp = emm.EMMAuthenticationResponse()

    resp.from_bytes(raw)

    return {

        "res": resp["RES"]["V"].get_val(),

    }





def build_auth_failure(

    cause: int = CAUSE_MAC_FAILURE,

    auts: Optional[bytes] = None,

) -> bytes:

    """Encode EMM Authentication Failure (TS 24.301 §8.2.5).



    Args:

        cause: 20 for MAC failure, 21 for Synch failure.

        auts: 14-byte AUTS parameter (mandatory if cause is Synch failure).

    """

    fail = emm.EMMAuthenticationFailure()

    fail["EMMHeader"]["SecHdr"].set_val(SEC_HDR_PLAIN)

    fail["EMMHeader"]["ProtDisc"].set_val(PROT_DISC_EMM)

    fail["EMMHeader"]["Type"].set_val(MSG_AUTHENTICATION_FAILURE)

    fail["EMMCause"]["V"].set_val(bytes([cause]))

    if auts:

        fail["AUTS"]["V"].set_val(auts)

        fail["AUTS"].set_trans(False)

    return fail.to_bytes()





def decode_auth_failure(raw: bytes) -> Dict[str, Any]:

    """Decode EMM Authentication Failure."""

    fail = emm.EMMAuthenticationFailure()

    fail.from_bytes(raw)

    cause = fail["EMMCause"].get_val()[0]

    auts = None

    if fail["AUTS"].get_len() > 0:

        auts = fail["AUTS"]["V"].get_val()

    return {

        "cause": cause,

        "auts": auts,

    }





def build_auth_reject() -> bytes:

    """Encode EMM Authentication Reject (TS 24.301 §8.2.6)."""

    rej = emm.EMMAuthenticationReject()

    rej["EMMHeader"]["SecHdr"].set_val(SEC_HDR_PLAIN)

    rej["EMMHeader"]["ProtDisc"].set_val(PROT_DISC_EMM)

    rej["EMMHeader"]["Type"].set_val(MSG_AUTHENTICATION_REJECT)

    return rej.to_bytes()





def decode_auth_reject(raw: bytes) -> Dict[str, Any]:

    """Decode EMM Authentication Reject."""

    rej = emm.EMMAuthenticationReject()

    rej.from_bytes(raw)

    return {

        "type": rej["EMMHeader"]["Type"].get_val(),

    }





def build_security_mode_command(

    cipher_alg: int = 0,  # 0 = EEA0, 1 = 128-EEA1, 2 = 128-EEA2

    integ_alg: int = 2,  # 1 = 128-EIA1, 2 = 128-EIA2

    eksi: int = 1,

    ue_sec_cap: bytes = b"\xf0\x70",

) -> bytes:

    """Encode plain EMM Security Mode Command (TS 24.301 §8.2.20)."""

    cmd = emm.EMMSecurityModeCommand()

    cmd["EMMHeader"]["SecHdr"].set_val(SEC_HDR_PLAIN)

    cmd["EMMHeader"]["ProtDisc"].set_val(PROT_DISC_EMM)

    cmd["EMMHeader"]["Type"].set_val(MSG_SECURITY_MODE_COMMAND)

    sec_algo_byte = ((cipher_alg & 0x07) << 4) | (integ_alg & 0x07)

    cmd["NASSecAlgo"]["V"].set_val(bytes([sec_algo_byte]))

    cmd["spare"].set_val(0)

    cmd["NAS_KSI"]["V"].set_val(eksi & 0x07)

    cmd["UESecCap"]["V"].set_val(ue_sec_cap)

    return cmd.to_bytes()





def decode_security_mode_command(raw: bytes) -> Dict[str, Any]:

    """Decode plain EMM Security Mode Command."""

    cmd = emm.EMMSecurityModeCommand()

    cmd.from_bytes(raw)

    algo_val = cmd["NASSecAlgo"].get_val()

    if isinstance(algo_val, list) and len(algo_val) > 0 and len(algo_val[0]) >= 4:

        cipher_alg = algo_val[0][1]

        integ_alg = algo_val[0][3]

    else:

        cipher_alg = 0

        integ_alg = 2



    ksi_val = cmd["NAS_KSI"].get_val()

    eksi = ksi_val[0][1] if isinstance(ksi_val, list) and len(ksi_val) > 0 else 0

    ue_sec_cap = cmd["UESecCap"]["UESecCap"].to_bytes() if "UESecCap" in cmd["UESecCap"]._by_name else b""

    return {

        "cipher_alg": cipher_alg,

        "integ_alg": integ_alg,

        "eksi": eksi,

        "ue_sec_cap": ue_sec_cap,

    }





def build_security_mode_complete() -> bytes:

    """Encode plain EMM Security Mode Complete (TS 24.301 §8.2.21)."""

    cmp_msg = emm.EMMSecurityModeComplete()

    cmp_msg["EMMHeader"]["SecHdr"].set_val(SEC_HDR_PLAIN)

    cmp_msg["EMMHeader"]["ProtDisc"].set_val(PROT_DISC_EMM)

    cmp_msg["EMMHeader"]["Type"].set_val(MSG_SECURITY_MODE_COMPLETE)

    return cmp_msg.to_bytes()





def decode_security_mode_complete(raw: bytes) -> Dict[str, Any]:

    """Decode plain EMM Security Mode Complete."""

    cmp_msg = emm.EMMSecurityModeComplete()

    cmp_msg.from_bytes(raw)

    return {

        "type": cmp_msg["EMMHeader"]["Type"].get_val(),

    }





def build_security_mode_reject(cause: int = CAUSE_SECURITY_MODE_REJECTED) -> bytes:

    """Encode plain EMM Security Mode Reject (TS 24.301 §8.2.22)."""

    rej = emm.EMMSecurityModeReject()

    rej["EMMHeader"]["SecHdr"].set_val(SEC_HDR_PLAIN)

    rej["EMMHeader"]["ProtDisc"].set_val(PROT_DISC_EMM)

    rej["EMMHeader"]["Type"].set_val(MSG_SECURITY_MODE_REJECT)

    rej["EMMCause"]["V"].set_val(bytes([cause]))

    return rej.to_bytes()





def decode_security_mode_reject(raw: bytes) -> Dict[str, Any]:

    """Decode plain EMM Security Mode Reject."""

    rej = emm.EMMSecurityModeReject()

    rej.from_bytes(raw)

    return {

        "cause": rej["EMMCause"].get_val()[0],

    }





def build_identity_request(id_type: int = 1) -> bytes:

    """Encode EMM Identity Request (TS 24.301 §8.2.18). 1 = IMSI."""

    req = emm.EMMIdentityRequest()

    req["EMMHeader"]["SecHdr"].set_val(SEC_HDR_PLAIN)

    req["EMMHeader"]["ProtDisc"].set_val(PROT_DISC_EMM)

    req["EMMHeader"]["Type"].set_val(MSG_IDENTITY_REQUEST)

    req["spare"].set_val(0)

    req["IDType"]["V"].set_val(id_type & 0x07)

    return req.to_bytes()





def decode_identity_request(raw: bytes) -> Dict[str, Any]:

    """Decode EMM Identity Request."""

    req = emm.EMMIdentityRequest()

    req.from_bytes(raw)

    return {

        "id_type": req["IDType"]["V"].get_val(),

    }





def build_identity_response(imsi: str = "001010000000001") -> bytes:

    """Encode EMM Identity Response (TS 24.301 §8.2.19)."""

    resp = emm.EMMIdentityResponse()

    resp["EMMHeader"]["SecHdr"].set_val(SEC_HDR_PLAIN)

    resp["EMMHeader"]["ProtDisc"].set_val(PROT_DISC_EMM)

    resp["EMMHeader"]["Type"].set_val(MSG_IDENTITY_RESPONSE)

    eps = emm.EPSID()

    eps.encode(emm.IDTYPE_IMSI, imsi)

    resp["ID"]["V"].set_val(eps.to_bytes())

    return resp.to_bytes()





def decode_identity_response(raw: bytes) -> Dict[str, Any]:

    """Decode EMM Identity Response."""

    resp = emm.EMMIdentityResponse()

    resp.from_bytes(raw)

    if "ID" in resp["ID"]._by_name:

        id_type, imsi = resp["ID"]["ID"].decode()

    else:

        eps = emm.EPSID()

        eps.from_bytes(resp["ID"]["V"].get_val())

        id_type, imsi = eps.decode()

    return {

        "id_type": id_type,

        "imsi": imsi,

    }





# --- NAS Security Layer ---



def wrap_nas_security(

    plain_nas: bytes,

    k_nas_int: bytes,

    k_nas_enc: Optional[bytes] = None,

    count: int = 0,

    bearer: int = 0,

    direction: int = 0,  # 0 = Uplink, 1 = Downlink

    sec_hdr_type: int = SEC_HDR_INTEGRITY_NEW_SECURITY_CONTEXT,

    cipher_alg: int = 0,  # 0 = None, 2 = 128-EEA2

    integ_alg: int = 2,  # 2 = 128-EIA2

) -> bytes:

    """Protect NAS message with integrity and optional ciphering per TS 24.301 §9.



    Format:

        Octet 1: Security header type (4b) | Protocol discriminator (4b: 0x07)

        Octets 2-5: MAC (4B)

        Octet 6: Sequence Number (SQN) (1B)

        Octets 7..n: Plaintext or Ciphertext payload

    """

    sqn = count & 0xFF



    # Cipher if requested

    if k_nas_enc and cipher_alg == 2 and sec_hdr_type in (SEC_HDR_INTEGRITY_CIPHERED, SEC_HDR_INTEGRITY_CIPHERED_NEW_SECURITY_CONTEXT):

        payload = compute_nea2(k_nas_enc, count, bearer, direction, plain_nas)

    else:

        payload = plain_nas



    # Calculate MAC over SQN + payload

    m = bytes([sqn]) + payload

    mac_i = compute_nia2(k_nas_int, count, bearer, direction, m)



    hdr_byte = ((sec_hdr_type & 0x0F) << 4) | PROT_DISC_EMM

    return bytes([hdr_byte]) + mac_i + bytes([sqn]) + payload





def unwrap_nas_security(

    protected_nas: bytes,

    k_nas_int: bytes,

    k_nas_enc: Optional[bytes] = None,

    count: int = 0,

    bearer: int = 0,

    direction: int = 0,

    cipher_alg: int = 0,

    integ_alg: int = 2,

) -> Tuple[bool, bytes, int]:

    """Unwrap protected NAS message and verify integrity.



    Returns:

        (is_valid_mac, plain_nas_bytes, sec_hdr_type)

    """

    if len(protected_nas) < 6:

        raise ValueError(f"Protected NAS message too short: {len(protected_nas)} bytes")



    sec_hdr_type = (protected_nas[0] >> 4) & 0x0F

    rx_mac = protected_nas[1:5]

    rx_sqn = protected_nas[5]

    payload = protected_nas[6:]



    # Verify MAC

    m = bytes([rx_sqn]) + payload

    expected_mac = compute_nia2(k_nas_int, count, bearer, direction, m)

    is_valid = (rx_mac == expected_mac)



    # Decipher if ciphered

    if k_nas_enc and cipher_alg == 2 and sec_hdr_type in (SEC_HDR_INTEGRITY_CIPHERED, SEC_HDR_INTEGRITY_CIPHERED_NEW_SECURITY_CONTEXT):

        plain_nas = compute_nea2(k_nas_enc, count, bearer, direction, payload)

    else:

        plain_nas = payload



    return is_valid, plain_nas, sec_hdr_type





# --- Task T7.2b Codecs: ESM Information, Attach Accept & Default Bearer ---



def build_esm_information_request(ebi: int = 5, pti: int = 1) -> bytes:

    """Encode ESM Information Request (TS 24.301 §8.3.13)."""

    req = esm.ESMInformationRequest()

    req["ESMHeader"]["EPSBearerId"].set_val(ebi & 0x0F)

    req["ESMHeader"]["ProtDisc"].set_val(PROT_DISC_ESM)

    req["ESMHeader"]["PTI"].set_val(pti & 0xFF)

    req["ESMHeader"]["Type"].set_val(MSG_ESM_INFORMATION_REQUEST)

    return req.to_bytes()





def decode_esm_information_request(raw: bytes) -> Dict[str, Any]:

    """Decode ESM Information Request."""

    req = esm.ESMInformationRequest()

    req.from_bytes(raw)

    return {

        "ebi": req["ESMHeader"]["EPSBearerId"].get_val(),

        "pti": req["ESMHeader"]["PTI"].get_val(),

        "type": req["ESMHeader"]["Type"].get_val(),

    }





def build_esm_information_response(

    ebi: int = 5,

    pti: int = 1,

    apn: str = "internet",

) -> bytes:

    """Encode ESM Information Response (TS 24.301 §8.3.14)."""

    resp = esm.ESMInformationResponse()

    resp["ESMHeader"]["EPSBearerId"].set_val(ebi & 0x0F)

    resp["ESMHeader"]["ProtDisc"].set_val(PROT_DISC_ESM)

    resp["ESMHeader"]["PTI"].set_val(pti & 0xFF)

    resp["ESMHeader"]["Type"].set_val(MSG_ESM_INFORMATION_RESPONSE)

    if apn:

        resp["APN"].set_trans(False)

        apn_obj = esm.APN()

        apn_obj.encode(apn)

        resp["APN"]["V"].set_val(apn_obj.to_bytes())

    return resp.to_bytes()





def decode_esm_information_response(raw: bytes) -> Dict[str, Any]:

    """Decode ESM Information Response."""

    resp = esm.ESMInformationResponse()

    resp.from_bytes(raw)

    apn = None

    if not resp["APN"].get_trans():

        apn = resp["APN"]["APN"].decode()

    return {

        "ebi": resp["ESMHeader"]["EPSBearerId"].get_val(),

        "pti": resp["ESMHeader"]["PTI"].get_val(),

        "apn": apn,

    }





def build_activate_default_eps_bearer_context_request(

    ebi: int = 5,

    pti: int = 1,

    qci: int = 9,

    apn: str = "internet",

    ipv4_addr: str = "10.45.0.2",

) -> bytes:

    """Encode Activate Default EPS Bearer Context Request (TS 24.301 §8.3.6)."""

    msg = esm.ESMActDefaultEPSBearerCtxtRequest()

    msg["ESMHeader"]["EPSBearerId"].set_val(ebi & 0x0F)

    msg["ESMHeader"]["ProtDisc"].set_val(PROT_DISC_ESM)

    msg["ESMHeader"]["PTI"].set_val(pti & 0xFF)

    msg["ESMHeader"]["Type"].set_val(MSG_ACTIVATE_DEFAULT_EPS_BEARER_CONTEXT_REQUEST)

    msg["EPSQoS"]["V"].set_val(bytes([qci & 0xFF]))



    apn_obj = esm.APN()

    apn_obj.encode(apn)

    msg["APN"]["V"].set_val(apn_obj.to_bytes())



    addr = esm.PDNAddr()

    addr["Type"].set_val(1)  # IPv4

    addr["Addr"].set_val(bytes([int(x) for x in ipv4_addr.split(".")]))

    msg["PDNAddr"]["V"].set_val(addr.to_bytes())



    return msg.to_bytes()





def decode_activate_default_eps_bearer_context_request(raw: bytes) -> Dict[str, Any]:

    """Decode Activate Default EPS Bearer Context Request."""

    msg = esm.ESMActDefaultEPSBearerCtxtRequest()

    msg.from_bytes(raw)

    if "EPSQoS" in msg["EPSQoS"]._by_name:

        qci = msg["EPSQoS"]["EPSQoS"]["QCI"].get_val()

    else:

        qci = msg["EPSQoS"]["V"].get_val()[0]



    apn = msg["APN"]["APN"].decode() if "APN" in msg["APN"]._by_name else ""



    ip_str = None

    if "PDNAddr" in msg["PDNAddr"]._by_name:

        addr_bytes = msg["PDNAddr"]["PDNAddr"]["Addr"].to_bytes()

        if len(addr_bytes) == 4:

            ip_str = socket.inet_ntoa(addr_bytes)

    return {

        "ebi": msg["ESMHeader"]["EPSBearerId"].get_val(),

        "pti": msg["ESMHeader"]["PTI"].get_val(),

        "qci": qci,

        "apn": apn,

        "ip_addr": ip_str,

    }





def build_attach_accept(

    mcc: str = "001",

    mnc: str = "01",

    tac: int = 1,

    attach_result: int = 1,  # 1 = EPS only

    t3412_val: bytes = b"\x1e",
    m_tmsi: Optional[int] = None,
    mmec: int = 1,
    mme_group_id: int = 1,

    esm_pdu: Optional[bytes] = None,

) -> bytes:

    """Encode EMM Attach Accept (TS 24.301 §8.2.1)."""

    acc = emm.EMMAttachAccept()

    acc["EMMHeader"]["SecHdr"].set_val(SEC_HDR_PLAIN)

    acc["EMMHeader"]["ProtDisc"].set_val(PROT_DISC_EMM)

    acc["EMMHeader"]["Type"].set_val(MSG_ATTACH_ACCEPT)

    acc["EPSAttachResult"]["V"].set_val(attach_result & 0x07)

    acc["T3412"]["V"].set_val(t3412_val)



    # Encode TAI

    t = emm.TAI()

    plmn_digits = [int(d) for d in str(mcc)] + [int(d) for d in str(mnc)]

    if len(str(mnc)) == 2:

        b1 = (plmn_digits[1] << 4) | plmn_digits[0]

        b2 = (0x0F << 4) | plmn_digits[2]

        b3 = (plmn_digits[4] << 4) | plmn_digits[3]

    else:

        b1 = (plmn_digits[1] << 4) | plmn_digits[0]

        b2 = (plmn_digits[5] << 4) | plmn_digits[2]

        b3 = (plmn_digits[4] << 4) | plmn_digits[3]

    t["PLMN"].set_val(bytes([b1, b2, b3]))

    t["TAC"].set_val(tac & 0xFFFF)

    acc["TAIList"]["V"].set_val(bytes([0x00]) + t.to_bytes())



    if esm_pdu:

        acc["ESMContainer"]["V"].set_val(esm_pdu)
    if m_tmsi is not None:
        acc["GUTI"].set_trans(False)
        guti_val = bytes([0xF6, b1, b2, b3]) + struct.pack(">HBI", mme_group_id & 0xFFFF, mmec & 0xFF, m_tmsi & 0xFFFFFFFF)
        acc["GUTI"]["V"].set_val(guti_val)



    return acc.to_bytes()





def decode_attach_accept(raw: bytes) -> Dict[str, Any]:

    """Decode EMM Attach Accept."""

    acc = emm.EMMAttachAccept()

    acc.from_bytes(raw)

    attach_result = acc["EPSAttachResult"]["V"].get_val()

    esm_pdu = acc["ESMContainer"]["V"].get_val() if not acc["ESMContainer"].get_trans() else None
    m_tmsi = None
    mmec = None
    if not acc["GUTI"].get_trans():
        guti_bytes = acc["GUTI"][2].to_bytes()
        if isinstance(guti_bytes, (bytes, bytearray)) and len(guti_bytes) >= 11:
            mmec = guti_bytes[6]
            m_tmsi = int.from_bytes(guti_bytes[7:11], "big")

    return {

        "attach_result": attach_result,
        "m_tmsi": m_tmsi,
        "mmec": mmec,

        "esm_pdu": esm_pdu,

    }





def build_activate_default_eps_bearer_context_accept(ebi: int = 5, pti: int = 1) -> bytes:

    """Encode Activate Default EPS Bearer Context Accept (TS 24.301 §8.3.7)."""

    esm_acc = esm.ESMActDefaultEPSBearerCtxtAccept()

    esm_acc["ESMHeader"]["EPSBearerId"].set_val(ebi & 0x0F)

    esm_acc["ESMHeader"]["ProtDisc"].set_val(PROT_DISC_ESM)

    esm_acc["ESMHeader"]["PTI"].set_val(pti & 0xFF)

    esm_acc["ESMHeader"]["Type"].set_val(MSG_ACTIVATE_DEFAULT_EPS_BEARER_CONTEXT_ACCEPT)

    return esm_acc.to_bytes()





def decode_activate_default_eps_bearer_context_accept(raw: bytes) -> Dict[str, Any]:

    """Decode Activate Default EPS Bearer Context Accept."""

    esm_acc = esm.ESMActDefaultEPSBearerCtxtAccept()

    esm_acc.from_bytes(raw)

    return {

        "ebi": esm_acc["ESMHeader"]["EPSBearerId"].get_val(),

        "pti": esm_acc["ESMHeader"]["PTI"].get_val(),

        "type": esm_acc["ESMHeader"]["Type"].get_val(),

    }





def build_attach_complete(esm_pdu: Optional[bytes] = None) -> bytes:

    """Encode EMM Attach Complete (TS 24.301 §8.2.2)."""

    cmp_msg = emm.EMMAttachComplete()

    cmp_msg["EMMHeader"]["SecHdr"].set_val(SEC_HDR_PLAIN)

    cmp_msg["EMMHeader"]["ProtDisc"].set_val(PROT_DISC_EMM)

    cmp_msg["EMMHeader"]["Type"].set_val(MSG_ATTACH_COMPLETE)

    if esm_pdu:

        cmp_msg["ESMContainer"]["V"].set_val(esm_pdu)

    return cmp_msg.to_bytes()





def decode_attach_complete(raw: bytes) -> Dict[str, Any]:

    """Decode EMM Attach Complete."""

    cmp_msg = emm.EMMAttachComplete()

    cmp_msg.from_bytes(raw)

    esm_pdu = cmp_msg["ESMContainer"]["V"].get_val() if not cmp_msg["ESMContainer"].get_trans() else None

    return {

        "type": cmp_msg["EMMHeader"]["Type"].get_val(),

        "esm_pdu": esm_pdu,

    }





def build_service_request(

    ksi: int = 1,

    seq_short: int = 0,

    mac_short: bytes = b"\x00\x00",

) -> bytes:

    """Encode compact 4-byte EMM Service Request per 3GPP TS 24.301 §8.2.25."""

    sr = emm.EMMServiceRequest()

    sr["KSI"].set_val(ksi & 0x07)

    sr["SeqnShort"].set_val(seq_short & 0x0F)

    if isinstance(mac_short, int):

        mac_short = mac_short.to_bytes(2, "big")

    elif len(mac_short) < 2:

        mac_short = mac_short.rjust(2, b"\x00")

    sr["MACShort"].set_val(mac_short[:2])

    return sr.to_bytes()





def decode_service_request(raw: bytes) -> Dict[str, Any]:

    """Decode compact 4-byte EMM Service Request per 3GPP TS 24.301 §8.2.25."""

    if len(raw) < 4:

        raise ValueError(f"Service Request must be at least 4 bytes, got {len(raw)}")

    sr = emm.EMMServiceRequest()

    sr.from_bytes(raw[:4])

    return {

        "sec_hdr": sr["EMMHeaderServ"]["SecHdr"].get_val(),

        "prot_disc": sr["EMMHeaderServ"]["ProtDisc"].get_val(),

        "ksi": sr["KSI"].get_val(),

        "seq_short": sr["SeqnShort"].get_val(),

        "mac_short": sr["MACShort"].get_val(),

    }





def build_tracking_area_update_request(

    imsi: str = "001010000000001",

    ksi: int = 1,

    update_type: int = 0,  # 0 = TA updating

) -> bytes:

    """Encode EMM Tracking Area Update Request per TS 24.301 §8.2.29."""

    tau = emm.EMMTrackingAreaUpdateRequest()

    tau["EMMHeader"]["SecHdr"].set_val(SEC_HDR_PLAIN)

    tau["EMMHeader"]["ProtDisc"].set_val(PROT_DISC_EMM)

    tau["EMMHeader"]["Type"].set_val(MSG_TRACKING_AREA_UPDATE_REQUEST)

    tau["NAS_KSI"]["V"].set_val(ksi & 0x07)

    tau["EPSUpdateType"]["V"].set_val(update_type & 0x07)



    eps = emm.EPSID()

    eps.encode(emm.IDTYPE_IMSI, imsi)

    tau["OldGUTI"]["V"].set_val(eps.to_bytes())

    return tau.to_bytes()





def decode_tracking_area_update_request(raw: bytes) -> Dict[str, Any]:

    """Decode EMM Tracking Area Update Request."""

    tau = emm.EMMTrackingAreaUpdateRequest()

    tau.from_bytes(raw)

    imsi = None

    if "EPSID" in tau["OldGUTI"]._by_name:

        imsi = tau["OldGUTI"]["EPSID"].decode()[1]



    ksi = tau["NAS_KSI"]["NAS_KSI"]["Value"].get_val() if "NAS_KSI" in tau["NAS_KSI"]._by_name else tau["NAS_KSI"]["V"].get_val()

    upd_type = tau["EPSUpdateType"]["EPSUpdateType"]["Value"].get_val() if "EPSUpdateType" in tau["EPSUpdateType"]._by_name else tau["EPSUpdateType"]["V"].get_val()



    return {

        "type": tau["EMMHeader"]["Type"].get_val(),

        "ksi": ksi,

        "update_type": upd_type,

        "imsi": imsi,

    }





def build_tracking_area_update_accept(

    update_result: int = 0,  # 0 = TA updated

    t3412_val: bytes = b"\x1e",
    m_tmsi: Optional[int] = None,
    mmec: int = 1,
    mme_group_id: int = 1,

) -> bytes:

    """Encode EMM Tracking Area Update Accept per TS 24.301 §8.2.26."""

    acc = emm.EMMTrackingAreaUpdateAccept()

    acc["EMMHeader"]["SecHdr"].set_val(SEC_HDR_PLAIN)

    acc["EMMHeader"]["ProtDisc"].set_val(PROT_DISC_EMM)

    acc["EMMHeader"]["Type"].set_val(MSG_TRACKING_AREA_UPDATE_ACCEPT)

    acc["EPSUpdateResult"]["V"].set_val(update_result & 0x07)

    acc["T3412"]["V"].set_val(t3412_val)

    return acc.to_bytes()





def decode_tracking_area_update_accept(raw: bytes) -> Dict[str, Any]:

    """Decode EMM Tracking Area Update Accept."""

    acc = emm.EMMTrackingAreaUpdateAccept()

    acc.from_bytes(raw)

    return {

        "type": acc["EMMHeader"]["Type"].get_val(),

        "update_result": acc["EPSUpdateResult"]["V"].get_val(),

    }





def build_tracking_area_update_complete() -> bytes:

    """Encode EMM Tracking Area Update Complete per TS 24.301 §8.2.27."""

    cmp_msg = emm.EMMTrackingAreaUpdateComplete()

    cmp_msg["EMMHeader"]["SecHdr"].set_val(SEC_HDR_PLAIN)

    cmp_msg["EMMHeader"]["ProtDisc"].set_val(PROT_DISC_EMM)

    cmp_msg["EMMHeader"]["Type"].set_val(MSG_TRACKING_AREA_UPDATE_COMPLETE)

    return cmp_msg.to_bytes()





def decode_tracking_area_update_complete(raw: bytes) -> Dict[str, Any]:

    """Decode EMM Tracking Area Update Complete."""

    cmp_msg = emm.EMMTrackingAreaUpdateComplete()

    cmp_msg.from_bytes(raw)

    return {

        "type": cmp_msg["EMMHeader"]["Type"].get_val(),

    }





def build_detach_request_mo(

    imsi: str = "001010000000001",

    ksi: int = 1,

    switch_off: int = 0,

    detach_type: int = 1,

) -> bytes:

    """Encode UE-initiated EMM Detach Request (TS 24.301 §8.2.11)."""

    det = emm.EMMDetachRequestMO()

    det["EMMHeader"]["SecHdr"].set_val(SEC_HDR_PLAIN)

    det["EMMHeader"]["ProtDisc"].set_val(PROT_DISC_EMM)

    det["EMMHeader"]["Type"].set_val(MSG_DETACH_REQUEST)

    det["NAS_KSI"]["V"].set_val(ksi & 0x07)



    # Bit 4: SwitchOff (1 bit), Bits 3-1: EPSDetachType (3 bits)

    det_val = ((switch_off & 0x01) << 3) | (detach_type & 0x07)

    det["EPSDetachType"]["V"].set_val(det_val)



    eps = emm.EPSID()

    eps.encode(emm.IDTYPE_IMSI, imsi)

    det["EPSID"]["V"].set_val(eps.to_bytes())

    return det.to_bytes()





def decode_detach_request_mo(raw: bytes) -> Dict[str, Any]:

    """Decode UE-initiated EMM Detach Request."""

    det = emm.EMMDetachRequestMO()

    det.from_bytes(raw)

    if "EPSDetachTypeMO" in det["EPSDetachType"]._by_name:

        switch_off = det["EPSDetachType"]["EPSDetachTypeMO"]["SwitchOff"].get_val()

        detach_type = det["EPSDetachType"]["EPSDetachTypeMO"]["Type"].get_val()

    else:

        val = det["EPSDetachType"]["V"].get_val()

        switch_off = (val >> 3) & 0x01

        detach_type = val & 0x07



    imsi = None

    if "EPSID" in det["EPSID"]._by_name:

        imsi = det["EPSID"]["EPSID"].decode()[1]

    return {

        "type": det["EMMHeader"]["Type"].get_val(),

        "switch_off": switch_off,

        "detach_type": detach_type,

        "imsi": imsi,

    }





def build_detach_request_mt(

    detach_type: int = 1,  # 1 = re-attach required

    cause: int = 36,

) -> bytes:

    """Encode Network-initiated EMM Detach Request (TS 24.301 §8.2.12)."""

    det = emm.EMMDetachRequestMT()

    det["EMMHeader"]["SecHdr"].set_val(SEC_HDR_PLAIN)

    det["EMMHeader"]["ProtDisc"].set_val(PROT_DISC_EMM)

    det["EMMHeader"]["Type"].set_val(MSG_DETACH_REQUEST)

    det["EPSDetachType"]["V"].set_val(detach_type & 0x07)

    return det.to_bytes()





def decode_detach_request_mt(raw: bytes) -> Dict[str, Any]:

    """Decode Network-initiated EMM Detach Request."""

    det = emm.EMMDetachRequestMT()

    det.from_bytes(raw)

    if "EPSDetachTypeMT" in det["EPSDetachType"]._by_name:

        detach_type = det["EPSDetachType"]["EPSDetachTypeMT"]["Type"].get_val()

    else:

        detach_type = det["EPSDetachType"]["V"].get_val() & 0x07

    return {

        "type": det["EMMHeader"]["Type"].get_val(),

        "detach_type": detach_type,

    }





def build_detach_accept() -> bytes:

    """Encode EMM Detach Accept (TS 24.301 §8.2.10)."""

    acc = emm.EMMDetachAccept()

    acc["EMMHeader"]["SecHdr"].set_val(SEC_HDR_PLAIN)

    acc["EMMHeader"]["ProtDisc"].set_val(PROT_DISC_EMM)

    acc["EMMHeader"]["Type"].set_val(MSG_DETACH_ACCEPT)

    return acc.to_bytes()





def decode_detach_accept(raw: bytes) -> Dict[str, Any]:

    """Decode EMM Detach Accept."""

    acc = emm.EMMDetachAccept()

    acc.from_bytes(raw)

    return {

        "type": acc["EMMHeader"]["Type"].get_val(),

    }





def build_activate_dedicated_eps_bearer_context_request(

    ebi: int = 6,

    pti: int = 1,

    linked_ebi: int = 5,

    qci: int = 1,

) -> bytes:

    """Encode Activate Dedicated EPS Bearer Context Request (TS 24.301 §8.3.3)."""

    msg = esm.ESMActDediEPSBearerCtxtRequest()

    msg["ESMHeader"]["EPSBearerId"].set_val(ebi & 0x0F)

    msg["ESMHeader"]["ProtDisc"].set_val(PROT_DISC_ESM)

    msg["ESMHeader"]["PTI"].set_val(pti & 0xFF)

    msg["ESMHeader"]["Type"].set_val(MSG_ACTIVATE_DEDICATED_EPS_BEARER_CONTEXT_REQUEST)

    msg["LinkedEPSBearerId"].set_val({"V": linked_ebi & 0x0F})

    msg["EPSQoS"].set_val({"V": bytes([qci & 0xFF])})

    # TFT: 1 filter matching bidirectional voice

    msg["TFT"].set_val({"V": b"\x21\x31\x01\x00"})

    return msg.to_bytes()





def decode_activate_dedicated_eps_bearer_context_request(raw: bytes) -> Dict[str, Any]:

    """Decode Activate Dedicated EPS Bearer Context Request."""

    msg = esm.ESMActDediEPSBearerCtxtRequest()

    msg.from_bytes(raw)

    ebi = msg["ESMHeader"]["EPSBearerId"].get_val()

    pti = msg["ESMHeader"]["PTI"].get_val()

    linked_ebi = msg["LinkedEPSBearerId"]["V"].get_val()

    try:
        qci = msg["EPSQoS"][1][0].get_val()
    except Exception:
        qci = 1


    return {

        "ebi": ebi,

        "pti": pti,

        "linked_ebi": linked_ebi,

        "qci": qci,

    }





def build_activate_dedicated_eps_bearer_context_accept(

    ebi: int = 6,

    pti: int = 1,

) -> bytes:

    """Encode Activate Dedicated EPS Bearer Context Accept (TS 24.301 §8.3.1)."""

    msg = esm.ESMActDediEPSBearerCtxtAccept()

    msg["ESMHeader"]["EPSBearerId"].set_val(ebi & 0x0F)

    msg["ESMHeader"]["ProtDisc"].set_val(PROT_DISC_ESM)

    msg["ESMHeader"]["PTI"].set_val(pti & 0xFF)

    msg["ESMHeader"]["Type"].set_val(MSG_ACTIVATE_DEDICATED_EPS_BEARER_CONTEXT_ACCEPT)

    return msg.to_bytes()





def decode_activate_dedicated_eps_bearer_context_accept(raw: bytes) -> Dict[str, Any]:

    """Decode Activate Dedicated EPS Bearer Context Accept."""

    msg = esm.ESMActDediEPSBearerCtxtAccept()

    msg.from_bytes(raw)

    return {

        "ebi": msg["ESMHeader"]["EPSBearerId"].get_val(),

        "pti": msg["ESMHeader"]["PTI"].get_val(),

        "type": msg["ESMHeader"]["Type"].get_val(),

    }





def build_dl_nas_transport(esm_pdu: bytes, sec_hdr: int = 0) -> bytes:

    """Encode EMM Downlink NAS Transport (TS 24.301 §8.2.10) wrapping an ESM container."""

    from pycrate_mobile import TS24301_EMM

    dl = TS24301_EMM.EMMDLNASTransport()

    dl["EMMHeader"]["SecHdr"].set_val(sec_hdr)

    dl["EMMHeader"]["ProtDisc"].set_val(7)  # EMM

    dl["EMMHeader"]["Type"].set_val(0x62)  # DL NAS Transport

    dl["NASContainer"].set_val({"V": esm_pdu})

    return dl.to_bytes()

