"""5GS Mobility Management (5GMM) message builder and dissector (Task T1.2 per TS 24.501 §8.2.6).

Builds and decodes:
- Registration Request (Initial registration, FOR=1, ngKSI=7, SUCI null-scheme, UE security capabilities).
Uses pycrate_mobile.TS24501_FGMM and pycrate_mobile.TS24501_IE.
"""

import logging
from typing import Any, Dict, Optional, Tuple, Union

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


def encode_ue_sec_cap(cap: Optional[Union[bytes, Dict[str, Any]]] = None) -> bytes:
    """Encode UE security capability dictionary or raw bytes into UESecCap V bytes."""
    if isinstance(cap, (bytes, bytearray)):
        return bytes(cap)
    sec_cap = IE.UESecCap()
    if isinstance(cap, dict):
        for k, v in cap.items():
            if k in sec_cap._by_name:
                sec_cap[k].set_val(1 if v else 0)
    else:
        sec_cap["5G-EA0"].set_val(1)
        sec_cap["5G-EA2_128"].set_val(1)
        sec_cap["5G-IA0"].set_val(1)
        sec_cap["5G-IA2_128"].set_val(1)
    return sec_cap.to_bytes()


def decode_ue_sec_cap(sec_cap_obj: Any) -> Dict[str, bool]:
    """Extract standard 5G UE security capability flags from a pycrate UESecCap element."""
    return {
        "5G-EA0": bool(sec_cap_obj["5G-EA0"].get_val()),
        "5G-EA1_128": bool(sec_cap_obj["5G-EA1_128"].get_val()),
        "5G-EA2_128": bool(sec_cap_obj["5G-EA2_128"].get_val()),
        "5G-IA0": bool(sec_cap_obj["5G-IA0"].get_val()),
        "5G-IA1_128": bool(sec_cap_obj["5G-IA1_128"].get_val()),
        "5G-IA2_128": bool(sec_cap_obj["5G-IA2_128"].get_val()),
    }


def build_security_mode_command(
    ngksi: int = 0,
    ciph_algo: int = 2,
    integ_algo: int = 2,
    replayed_ue_sec_cap: Optional[Union[bytes, Dict[str, Any]]] = None,
    imeisv_req: int = 1,
    rinmr: int = 1,
    hdp: int = 0,
    tsc: int = 0,
) -> bytes:
    """Build inner plain NAS Security Mode Command message (0x5D, TS 24.501 §8.2.25).

    Mandatory IEs:
    - Selected NAS security algorithms (ciph_algo: 2=128-5G-EA2 or 0=5G-EA0; integ_algo: 2=128-5G-IA2).
    - ngKSI (matches Authentication Request).
    - Replayed UE security capabilities (copied from Registration Request).
    Optional IEs:
    - IMEISV request (IEI 0xE-, value 1 = "IMEISV requested").
    - Additional 5G security information (IEI 0x36, RINMR=1 if full Registration Request requested).
    """
    smc = FGMM.FGMMSecurityModeCommand()
    smc["5GMMHeader"]["SecHdr"].set_val(0)

    algo = IE.NASSecAlgo(val={"CiphAlgo": ciph_algo & 0x07, "IntegAlgo": integ_algo & 0x07})
    smc["NASSecAlgo"]["V"].set_val(algo.to_bytes())

    ksi_val = ((tsc & 0x01) << 3) | (ngksi & 0x07)
    smc["NAS_KSI"]["V"].set_val(ksi_val)

    cap_bytes = encode_ue_sec_cap(replayed_ue_sec_cap)
    smc["UESecCap"]["V"].set_val(cap_bytes)

    if imeisv_req is not None:
        smc["IMEISVReq"].set_trans(False)
        smc["IMEISVReq"]["V"].set_val(imeisv_req & 0x07)
    else:
        smc["IMEISVReq"].set_trans(True)

    if rinmr is not None:
        add5g = IE.Add5GSecInfo(val={"spare": 0, "RINMR": rinmr & 0x01, "HDP": hdp & 0x01})
        smc["Add5GSecInfo"].set_trans(False)
        smc["Add5GSecInfo"]["V"].set_val(add5g.to_bytes())
    else:
        smc["Add5GSecInfo"].set_trans(True)

    return smc.to_bytes()


def decode_security_mode_command(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode inner plain NAS Security Mode Command (0x5D, TS 24.501 §8.2.25)."""
    if len(raw_bytes) < 7:
        raise ValueError(f"Security Mode Command too short: {len(raw_bytes)} bytes")

    smc = FGMM.FGMMSecurityModeCommand()
    smc.from_bytes(raw_bytes)

    epd = smc["5GMMHeader"]["EPD"].get_val()
    sec_hdr = smc["5GMMHeader"]["SecHdr"].get_val()
    msg_type = smc["5GMMHeader"]["Type"].get_val()
    if msg_type != 0x5D:
        raise ValueError(f"Expected Security Mode Command (0x5D), got 0x{msg_type:02x}")

    algo_ie = smc["NASSecAlgo"]["NASSecAlgo"]
    ciph_algo = int(algo_ie["CiphAlgo"].get_val())
    integ_algo = int(algo_ie["IntegAlgo"].get_val())

    ksi_ie = smc["NAS_KSI"]["NAS_KSI"]
    tsc = int(ksi_ie["TSC"].get_val())
    ngksi = int(ksi_ie["Value"].get_val())

    sec_cap_obj = smc["UESecCap"]["UESecCap"]
    replayed_cap_raw = sec_cap_obj.to_bytes()
    replayed_cap_dict = decode_ue_sec_cap(sec_cap_obj)

    imeisv_req = 0
    if not smc["IMEISVReq"].get_trans():
        imeisv_req = int(smc["IMEISVReq"]["IMEISVReq"]["Value"].get_val())

    rinmr = 0
    hdp = 0
    if not smc["Add5GSecInfo"].get_trans():
        add_ie = smc["Add5GSecInfo"]["Add5GSecInfo"]
        rinmr = int(add_ie["RINMR"].get_val())
        hdp = int(add_ie["HDP"].get_val())

    return {
        "epd": epd,
        "sec_hdr": sec_hdr,
        "msg_type": msg_type,
        "ciph_algo": ciph_algo,
        "integ_algo": integ_algo,
        "tsc": tsc,
        "ngksi": ngksi,
        "replayed_ue_sec_cap": replayed_cap_dict,
        "replayed_ue_sec_cap_raw": replayed_cap_raw,
        "imeisv_req": imeisv_req,
        "rinmr": rinmr,
        "hdp": hdp,
    }


def build_security_mode_complete(
    imeisv: Optional[str] = "1122334455667701",
    nas_container: Optional[bytes] = None,
) -> bytes:
    """Build inner plain NAS Security Mode Complete message (0x5E, TS 24.501 §8.2.26).

    Optional IEs:
    - IMEISV (IEI 0x77, 5GS mobile identity type IMEISV = 5, 16 BCD digits).
    - NAS message container (IEI 0x71, full plain Registration Request when RINMR=1).
    """
    smcp = FGMM.FGMMSecurityModeComplete()
    smcp["5GMMHeader"]["SecHdr"].set_val(0)

    if imeisv:
        digits = "".join(ch for ch in str(imeisv) if ch.isdigit())
        if len(digits) != 16:
            raise ValueError(f"IMEISV must be 16 digits, got '{imeisv}'")
        fgsid = IE.FGSID()
        fgsid.encode(IE.FGSIDTYPE.IMEISV, digits)
        smcp["IMEISV"].set_trans(False)
        smcp["IMEISV"]["V"].set_val(fgsid.to_bytes())
    else:
        smcp["IMEISV"].set_trans(True)

    if nas_container is not None:
        smcp["NASContainer"].set_trans(False)
        smcp["NASContainer"]["V"].set_val(bytes(nas_container))
    else:
        smcp["NASContainer"].set_trans(True)

    return smcp.to_bytes()


def decode_security_mode_complete(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode inner plain NAS Security Mode Complete (0x5E, TS 24.501 §8.2.26)."""
    if len(raw_bytes) < 3:
        raise ValueError(f"Security Mode Complete too short: {len(raw_bytes)} bytes")

    smcp = FGMM.FGMMSecurityModeComplete()
    smcp.from_bytes(raw_bytes)

    epd = smcp["5GMMHeader"]["EPD"].get_val()
    sec_hdr = smcp["5GMMHeader"]["SecHdr"].get_val()
    msg_type = smcp["5GMMHeader"]["Type"].get_val()
    if msg_type != 0x5E:
        raise ValueError(f"Expected Security Mode Complete (0x5E), got 0x{msg_type:02x}")

    imeisv = None
    if not smcp["IMEISV"].get_trans():
        if "5GSID" in smcp["IMEISV"]._by_name:
            id_type, id_val = smcp["IMEISV"]["5GSID"].decode()
            if id_type == IE.FGSIDTYPE.IMEISV:
                imeisv = id_val
        elif "V" in smcp["IMEISV"]._by_name:
            fgsid = IE.FGSID()
            fgsid.from_bytes(smcp["IMEISV"]["V"].to_bytes())
            _, imeisv = fgsid.decode()

    nas_container = None
    if not smcp["NASContainer"].get_trans():
        if "V" in smcp["NASContainer"]._by_name:
            nas_container = smcp["NASContainer"]["V"].to_bytes()
        else:
            nas_container = smcp["NASContainer"].to_bytes()[3:]

    return {
        "epd": epd,
        "sec_hdr": sec_hdr,
        "msg_type": msg_type,
        "imeisv": imeisv,
        "nas_container": nas_container,
    }


def build_security_mode_reject(cause: int = 24) -> bytes:
    """Build inner plain NAS Security Mode Reject message (0x5F, TS 24.501 §8.2.27).

    Mandatory IE:
    - 5GMM cause (#23 UE security capabilities mismatch, #24 Security mode rejected, unspecified).
    """
    smr = FGMM.FGMMSecurityModeReject()
    smr["5GMMHeader"]["SecHdr"].set_val(0)
    smr["5GMMCause"]["V"].set_val(bytes([cause & 0xFF]))
    return smr.to_bytes()


def decode_security_mode_reject(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode inner plain NAS Security Mode Reject (0x5F, TS 24.501 §8.2.27)."""
    if len(raw_bytes) < 4:
        raise ValueError(f"Security Mode Reject too short: {len(raw_bytes)} bytes")

    smr = FGMM.FGMMSecurityModeReject()
    smr.from_bytes(raw_bytes)

    epd = smr["5GMMHeader"]["EPD"].get_val()
    sec_hdr = smr["5GMMHeader"]["SecHdr"].get_val()
    msg_type = smr["5GMMHeader"]["Type"].get_val()
    if msg_type != 0x5F:
        raise ValueError(f"Expected Security Mode Reject (0x5F), got 0x{msg_type:02x}")

    if "5GMMCause" in smr["5GMMCause"]._by_name:
        cause = int(smr["5GMMCause"]["5GMMCause"].get_val())
    else:
        cval = smr["5GMMCause"].get_val()
        cause = int(cval[0]) if isinstance(cval, (list, tuple)) and len(cval) > 0 else 24

    return {
        "epd": epd,
        "sec_hdr": sec_hdr,
        "msg_type": msg_type,
        "cause": cause,
    }

