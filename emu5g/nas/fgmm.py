"""5GS Mobility Management (5GMM) message builder and dissector (Task T1.2 per TS 24.501 §8.2.6).

Builds and decodes:
- Registration Request (Initial registration, FOR=1, ngKSI=7, SUCI null-scheme, UE security capabilities).
Uses pycrate_mobile.TS24501_FGMM and pycrate_mobile.TS24501_IE.
"""

import logging
from typing import Any, Dict, Optional, Tuple

from pycrate_mobile import TS24501_FGMM as FGMM
from pycrate_mobile import TS24501_IE as IE

from emu5g.nas.suci import build_suci_null, parse_suci

logger = logging.getLogger(__name__)


def build_registration_request(
    mcc: str = "001",
    mnc: str = "01",
    msin: str = "0000000001",
    routing_ind: str = "0000",
    ngksi: int = 7,
    follow_on_req: bool = True,
    suci_bytes_override: Optional[bytes] = None,
) -> bytes:
    """Build raw NAS-PDU Registration Request (TS 24.501 §8.2.6, Table 8.2.6.1.1).
    
    Security header type 0 (plain NAS message, no security context).
    Mandatory IEs:
    - 5GS registration type: initial registration (1), FOR bit = 1 if follow_on_req else 0.
    - ngKSI: TSC 0, Value 7 (no key available).
    - 5GS mobile identity: SUCI (null scheme with clear-text MSIN or override).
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
        suci_data = build_suci_null(mcc=mcc, mnc=mnc, msin=msin, routing_ind=routing_ind)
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
