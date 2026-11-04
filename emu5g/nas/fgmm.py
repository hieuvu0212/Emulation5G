"""5GS Mobility Management (5GMM) message builder and dissector (Task T1.2 per TS 24.501 §8.2.6).

Builds and decodes:
- Registration Request (Initial registration, FOR=1, ngKSI=7, SUCI null-scheme, UE security capabilities).
Uses pycrate_mobile.TS24501_FGMM and pycrate_mobile.TS24501_IE.
"""

import logging
from typing import Any, Dict, Optional, Tuple

from pycrate_mobile import TS24501_FGMM as FGMM
from pycrate_mobile import TS24501_IE as IE

from emu5g.nas.suci import build_suci, build_suci_null, build_suci_profile_a, parse_suci

logger = logging.getLogger(__name__)


def build_registration_request(
    mcc: str = "001",
    mnc: str = "01",
    msin: str = "0000000001",
    routing_ind: str = "0000",
    ngksi: int = 7,
    follow_on_req: bool = True,
    suci_bytes_override: Optional[bytes] = None,
    suci_protection: str = "null",
    hn_pub_bytes: Optional[bytes] = None,
    hnpk_id: int = 1,
    ephemeral_priv_override: Optional[bytes] = None,
) -> bytes:
    """Build raw NAS-PDU Registration Request (TS 24.501 §8.2.6, Table 8.2.6.1.1).
    
    Security header type 0 (plain NAS message, no security context).
    Mandatory IEs:
    - 5GS registration type: initial registration (1), FOR bit = 1 if follow_on_req else 0.
    - ngKSI: TSC 0, Value 7 (no key available).
    - 5GS mobile identity: SUCI (null scheme with clear-text MSIN or Profile A or override).
    - UE security capability (IEI 0x2E): 5G-EA0, 128-5G-EA2, 128-5G-IA2 (and 5G-IA0).
    """
    req = FGMM.FGMMRegistrationRequest()
    req["5GMMHeader"]["SecHdr"].set_val(0)  # Plain NAS
    req["NAS_KSI"]["V"].set_val(ngksi & 0x07)

    reg_val = 1  # 1 = initial registration
    if follow_on_req:
        reg_val |= (1 << 3)  # bit 4 = FOR
    req["5GSRegType"]["V"].set_val(reg_val)

    # 5GS Mobile Identity (SUCI)
    if suci_bytes_override is not None:
        suci_data = suci_bytes_override
    else:
        suci_data = build_suci(
            mcc=mcc,
            mnc=mnc,
            msin=msin,
            routing_ind=routing_ind,
            protection_scheme=suci_protection,
            hn_pub_bytes=hn_pub_bytes,
            hnpk_id=hnpk_id,
            ephemeral_priv_override=ephemeral_priv_override,
        )
    req["5GSID"]["V"].set_val(suci_data)

    # UE security capability (IEI 0x2E)
    req["UESecCap"].set_trans(False)
    sec_cap = IE.UESecCap()
    sec_cap["5G-EA0"].set_val(1)
    sec_cap["5G-EA2_128"].set_val(1)
    sec_cap["5G-IA0"].set_val(1)
    sec_cap["5G-IA2_128"].set_val(1)
    req["UESecCap"]["V"].set_val(sec_cap.to_bytes())

    return req.to_bytes()


def decode_registration_request(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode raw NAS 5GMM Registration Request bytes.
    
    Returns:
        Dict containing decoded fields: epd, sec_hdr, msg_type, ngksi, reg_type, for_bit, suci, sec_cap.
    """
    if len(raw_bytes) < 4:
        raise ValueError(f"Registration Request too short: {len(raw_bytes)} bytes")

    req = FGMM.FGMMRegistrationRequest()
    req.from_bytes(raw_bytes)

    sec_hdr = req["5GMMHeader"]["SecHdr"].get_val()
    msg_type = req["5GMMHeader"]["Type"].get_val()
    epd = req["5GMMHeader"]["EPD"].get_val()

    # KSI
    ksi_elt = req["NAS_KSI"]
    try:
        ngksi = ksi_elt[0]["Value"].get_val()
    except Exception:
        val = ksi_elt.get_val()
        ngksi = val[0][1] if isinstance(val, (list, tuple)) and len(val) > 0 and isinstance(val[0], (list, tuple)) else 7

    # RegType
    reg_elt = req["5GSRegType"]
    try:
        for_bit = bool(reg_elt[0]["FOR"].get_val())
        reg_type = int(reg_elt[0]["Value"].get_val())
    except Exception:
        rval = reg_elt.get_val()
        for_bit = bool(rval[0][0]) if isinstance(rval, (list, tuple)) and len(rval) > 0 and isinstance(rval[0], (list, tuple)) else True
        reg_type = int(rval[0][1]) if isinstance(rval, (list, tuple)) and len(rval) > 0 and isinstance(rval[0], (list, tuple)) else 1

    # 5GS Mobile Identity
    try:
        if "5GSID" in req["5GSID"]._by_name:
            fgsid_raw = req["5GSID"]["5GSID"].to_bytes()
        elif "V" in req["5GSID"]._by_name:
            fgsid_raw = req["5GSID"]["V"].to_bytes()
        else:
            fgsid_raw = req["5GSID"].to_bytes()[1:]  # skip length byte
    except Exception:
        fgsid_raw = req["5GSID"].to_bytes()[1:]

    suci_dict = {}
    try:
        suci_dict = parse_suci(bytes(fgsid_raw))
    except Exception as e:
        logger.warning(f"Failed to parse SUCI from 5GSID: {e}")

    # UE Security Capability
    has_sec_cap = not req["UESecCap"].get_trans()
    sec_cap_dict = {}
    if has_sec_cap:
        try:
            sec_cap_obj = req["UESecCap"]["UESecCap"]
            sec_cap_dict = {
                "5G-EA0": bool(sec_cap_obj["5G-EA0"].get_val()),
                "5G-EA1_128": bool(sec_cap_obj["5G-EA1_128"].get_val()),
                "5G-EA2_128": bool(sec_cap_obj["5G-EA2_128"].get_val()),
                "5G-IA0": bool(sec_cap_obj["5G-IA0"].get_val()),
                "5G-IA1_128": bool(sec_cap_obj["5G-IA1_128"].get_val()),
                "5G-IA2_128": bool(sec_cap_obj["5G-IA2_128"].get_val()),
            }
        except Exception as e:
            logger.warning(f"Failed to parse UESecCap: {e}")

    return {
        "epd": epd,
        "sec_hdr": sec_hdr,
        "msg_type": msg_type,
        "ngksi": ngksi,
        "reg_type": reg_type,
        "for_bit": for_bit,
        "suci": suci_dict,
        "ue_sec_cap": sec_cap_dict,
        "raw_hex": raw_bytes.hex(),
    }


def build_authentication_request(
    ngksi: int,
    rand: bytes,
    autn: bytes,
    abba: bytes = b"\x00\x00",
) -> bytes:
    """Build NAS Authentication Request message (TS 24.501 §8.2.1).
    
    Security header type 0 (plain NAS message).
    Mandatory:
    - ngKSI (0..6)
    - ABBA (default 0x0000)
    - RAND (IEI 0x21, 16 octets)
    - AUTN (IEI 0x20, 16 octets)
    """
    if len(rand) != 16:
        raise ValueError(f"RAND must be 16 bytes, got {len(rand)}")
    if len(autn) != 16:
        raise ValueError(f"AUTN must be 16 bytes, got {len(autn)}")

    req = FGMM.FGMMAuthenticationRequest()
    req["5GMMHeader"]["SecHdr"].set_val(0)
    req["NAS_KSI"]["V"].set_val(ngksi & 0x07)
    req["ABBA"]["V"].set_val(abba)
    req["RAND"]["V"].set_val(rand)
    req["RAND"].set_trans(False)
    req["AUTN"]["V"].set_val(autn)
    req["AUTN"].set_trans(False)
    return req.to_bytes()


def decode_authentication_request(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode NAS Authentication Request bytes."""
    req = FGMM.FGMMAuthenticationRequest()
    req.from_bytes(raw_bytes)

    sec_hdr = req["5GMMHeader"]["SecHdr"].get_val()
    msg_type = req["5GMMHeader"]["Type"].get_val()
    epd = req["5GMMHeader"]["EPD"].get_val()

    ksi_val = req["NAS_KSI"].get_val()
    ngksi = ksi_val[0][1] if isinstance(ksi_val, (list, tuple)) and len(ksi_val) > 0 and isinstance(ksi_val[0], (list, tuple)) else 0

    abba_val = req["ABBA"]["V"].to_bytes() if "V" in req["ABBA"]._by_name else req["ABBA"].to_bytes()[1:]
    rand_val = req["RAND"]["V"].to_bytes() if not req["RAND"].get_trans() else b""

    autn_val = b""
    if not req["AUTN"].get_trans():
        if "AUTN" in req["AUTN"]._by_name:
            autn_val = req["AUTN"]["AUTN"].to_bytes()
        elif "V" in req["AUTN"]._by_name:
            autn_val = req["AUTN"]["V"].to_bytes()
        else:
            autn_val = req["AUTN"].to_bytes()[2:]

    return {
        "epd": epd,
        "sec_hdr": sec_hdr,
        "msg_type": msg_type,
        "ngksi": ngksi,
        "abba": abba_val,
        "rand": rand_val,
        "autn": autn_val,
    }


def build_authentication_response(res_star: bytes) -> bytes:
    """Build NAS Authentication Response message (TS 24.501 §8.2.2).
    
    Security header type 0 (plain NAS message).
    Authentication response parameter (IEI 0x2D): RES* (16 octets).
    """
    if len(res_star) != 16:
        raise ValueError(f"RES* must be 16 bytes, got {len(res_star)}")

    resp = FGMM.FGMMAuthenticationResponse()
    resp["5GMMHeader"]["SecHdr"].set_val(0)
    resp["RES"]["V"].set_val(res_star)
    resp["RES"].set_trans(False)
    return resp.to_bytes()


def decode_authentication_response(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode NAS Authentication Response bytes."""
    resp = FGMM.FGMMAuthenticationResponse()
    resp.from_bytes(raw_bytes)

    sec_hdr = resp["5GMMHeader"]["SecHdr"].get_val()
    msg_type = resp["5GMMHeader"]["Type"].get_val()
    epd = resp["5GMMHeader"]["EPD"].get_val()

    res_star = b""
    if not resp["RES"].get_trans():
        if "V" in resp["RES"]._by_name:
            res_star = resp["RES"]["V"].to_bytes()
        elif "RES" in resp["RES"]._by_name:
            res_star = resp["RES"]["RES"].to_bytes()
        else:
            res_star = resp["RES"].to_bytes()[2:]

    return {
        "epd": epd,
        "sec_hdr": sec_hdr,
        "msg_type": msg_type,
        "res_star": res_star,
    }


def build_authentication_failure(cause: int = 20, auts: Optional[bytes] = None) -> bytes:
    """Build NAS Authentication Failure message (TS 24.501 §8.2.4).
    
    Security header type 0 (plain NAS message).
    Mandatory:
    - 5GMMCause (1 octet, #20 MAC failure, #21 Synch failure)
    Optional:
    - AUTS (IEI 0x30, 14 octets, only for cause #21 Synch failure)
    """
    fail = FGMM.FGMMAuthenticationFailure()
    fail["5GMMHeader"]["SecHdr"].set_val(0)
    fail["5GMMCause"]["V"].set_val(bytes([cause & 0xFF]))
    if auts is not None and len(auts) == 14:
        fail["AUTS"]["V"].set_val(auts)
        fail["AUTS"].set_trans(False)
    else:
        fail["AUTS"].set_trans(True)
    return fail.to_bytes()


def decode_authentication_failure(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode NAS Authentication Failure bytes."""
    fail = FGMM.FGMMAuthenticationFailure()
    fail.from_bytes(raw_bytes)

    sec_hdr = fail["5GMMHeader"]["SecHdr"].get_val()
    msg_type = fail["5GMMHeader"]["Type"].get_val()
    cause_val = fail["5GMMCause"].get_val()
    cause = cause_val[0] if isinstance(cause_val, (list, tuple)) and len(cause_val) > 0 else 20

    auts = None
    if not fail["AUTS"].get_trans():
        if "V" in fail["AUTS"]._by_name:
            auts = fail["AUTS"]["V"].to_bytes()
        else:
            auts = fail["AUTS"].to_bytes()[2:]

    return {
        "sec_hdr": sec_hdr,
        "msg_type": msg_type,
        "cause": cause,
        "auts": auts,
    }


def build_authentication_reject() -> bytes:
    """Build NAS Authentication Reject message (TS 24.501 §8.2.5)."""
    rej = FGMM.FGMMAuthenticationReject()
    rej["5GMMHeader"]["SecHdr"].set_val(0)
    return rej.to_bytes()


def decode_authentication_reject(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode NAS Authentication Reject bytes."""
    rej = FGMM.FGMMAuthenticationReject()
    rej.from_bytes(raw_bytes)
    return {
        "sec_hdr": rej["5GMMHeader"]["SecHdr"].get_val(),
        "msg_type": rej["5GMMHeader"]["Type"].get_val(),
    }


def build_identity_request(id_type: int = 1) -> bytes:
    """Build NAS Identity Request message (TS 24.501 §8.2.10).
    
    id_type: 1 = SUCI, 2 = 5G-GUTI, 3 = 5G-S-TMSI, 4 = IMEI.
    """
    id_req = FGMM.FGMMIdentityRequest()
    id_req["5GMMHeader"]["SecHdr"].set_val(0)
    id_req["5GSIDType"]["V"].set_val(id_type & 0x07)
    return id_req.to_bytes()


def decode_identity_request(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode NAS Identity Request bytes."""
    id_req = FGMM.FGMMIdentityRequest()
    id_req.from_bytes(raw_bytes)
    id_type_val = id_req["5GSIDType"].get_val()
    if isinstance(id_type_val, (list, tuple)) and len(id_type_val) > 0:
        first = id_type_val[0]
        id_type = first[1] if isinstance(first, (list, tuple)) and len(first) > 1 else int(first)
    else:
        id_type = int(id_type_val)
    return {
        "sec_hdr": id_req["5GMMHeader"]["SecHdr"].get_val(),
        "msg_type": id_req["5GMMHeader"]["Type"].get_val(),
        "id_type": id_type,
    }
