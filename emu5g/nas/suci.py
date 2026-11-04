"""SUCI (Subscription Concealed Identifier) builder and parser (TS 23.003 §2.2 / TS 24.501 §9.11.3.4).

Supports:
- Null protection scheme (scheme_id = 0) with clear-text MSIN in BCD format.
- Formatting for 5GS Mobile Identity (5GSID type 1: SUPI format 0: IMSI).
"""

from binascii import hexlify, unhexlify
import re
from typing import Any, Dict, Optional, Tuple

from pycrate_mobile import TS24501_IE as IE


def build_suci_null(
    mcc: str = "001",
    mnc: str = "01",
    msin: str = "0000000001",
    routing_ind: str = "0000",
) -> bytes:
    """Build raw bytes of a 5GS Mobile Identity containing null-scheme SUCI.
    
    Structure of 5GSID (TS 24.501 §9.11.3.4):
    Byte 0: [spare 1b | Fmt=0 (IMSI) 3b | spare 1b | Type=1 (SUPI) 3b] -> 0x01
    Byte 1..N: _SUCI_IMSI:
        - PLMN (3 bytes BCD: MCC + MNC)
        - Routing Indicator (2 bytes BCD)
        - spare (4 bits: 0) + Protection Scheme ID (4 bits: 0 = Null-scheme)
        - Home Network Public Key ID (1 byte: 0)
        - Scheme Output (BCD MSIN for null-scheme)
    """
    mcc = str(mcc).zfill(3)
    mnc = str(mnc).zfill(2) if len(str(mnc)) <= 2 else str(mnc)
    plmn_str = mcc + mnc
    routing_ind = str(routing_ind).zfill(4)
    msin = str(msin)

    suci_imsi = IE._SUCI_IMSI()
    suci_imsi[0].encode(plmn_str)
    suci_imsi[1].encode(routing_ind)
    suci_imsi[3].set_val(0)  # ProtSchemeID: Null scheme
    suci_imsi[4].set_val(0)  # HNPKID: 0
    suci_imsi[5].get_alt().encode(msin)

    # Prepend 5GS Mobile Identity header: Fmt=0 (IMSI), Type=1 (SUPI)
    fgsid_hdr = bytes([0x01])
    return fgsid_hdr + suci_imsi.to_bytes()


def parse_suci(data: bytes) -> Dict[str, Any]:
    """Parse 5GS Mobile Identity bytes containing SUCI.
    
    Returns:
        Dict with keys: fmt, identity_type, mcc, mnc, routing_ind, scheme_id, hnpkid, msin, raw_hex
    """
    if len(data) < 8:
        raise ValueError(f"SUCI data too short: {len(data)} bytes")

    hdr = data[0]
    fmt = (hdr >> 4) & 0x07
    id_type = hdr & 0x07

    suci_body = data[1:]
    suci_imsi = IE._SUCI_IMSI()
    suci_imsi.from_bytes(suci_body)

    plmn = suci_imsi[0].decode()
    mcc = plmn[:3]
    mnc = plmn[3:]
    routing_ind = suci_imsi[1].decode()
    scheme_id = suci_imsi[3].get_val()
    hnpkid = suci_imsi[4].get_val()

    outp = ""
    if scheme_id == 0:
        outp = suci_imsi[5].get_alt().decode()
    else:
        outp = suci_imsi[5].get_alt().to_bytes().hex()

    return {
        "fmt": fmt,
        "identity_type": id_type,
        "mcc": mcc,
        "mnc": mnc,
        "routing_ind": routing_ind,
        "scheme_id": scheme_id,
        "hnpkid": hnpkid,
        "msin": outp,
        "supi": f"imsi-{mcc}{mnc}{outp}" if scheme_id == 0 else None,
        "raw_hex": data.hex(),
    }
