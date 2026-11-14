"""Codec for NR RRC PCCH (Paging Channel) messages (TS 38.331 §5.3.2, §6.2.2).

Wraps pycrate PCCH-Message ASN.1 definitions for Paging.
"""

from typing import Any, Dict, List, Optional, Union
import threading

from pycrate_asn1dir import RRCNR

_ASN1_LOCK = threading.RLock()
_PCCH = RRCNR.NR_RRC_Definitions.PCCH_Message


def encode_rrc_paging(
    s_tmsi_list: Union[int, List[int]],
    access_type: Optional[str] = None,
) -> bytes:
    """Encode RRC Paging message into PCCH-Message UPER bytes (TS 38.331 §6.2.2).

    Args:
        s_tmsi_list: Single 48-bit 5G-S-TMSI integer or list of integers to page.
        access_type: Optional access type ("non3GPP" or None). Default is 3GPP access.

    Returns:
        UPER encoded bytes of PCCH-Message.
    """
    if isinstance(s_tmsi_list, int):
        s_tmsi_list = [s_tmsi_list]
    records = []
    for stmsi in s_tmsi_list:
        rec: Dict[str, Any] = {
            "ue-Identity": ("ng-5G-S-TMSI", (stmsi & 0xFFFFFFFFFFFF, 48)),
        }
        if access_type is not None:
            rec["accessType"] = access_type
        records.append(rec)

    val = {
        "message": (
            "c1",
            (
                "paging",
                {
                    "pagingRecordList": records,
                },
            ),
        )
    }

    with _ASN1_LOCK:
        _PCCH.set_val(val)
        return _PCCH.to_uper()


def decode_rrc_paging(raw_bytes: bytes) -> Dict[str, Any]:
    """Decode PCCH-Message UPER bytes into a structured dictionary.

    Args:
        raw_bytes: UPER encoded bytes of PCCH-Message.

    Returns:
        Dictionary containing paging records with list of 5G-S-TMSI integers.
    """
    with _ASN1_LOCK:
        _PCCH.from_uper(raw_bytes)
        val = _PCCH.get_val()

    msg_choice = val.get("message", ())
    if not msg_choice or msg_choice[0] != "c1":
        return {"records": []}

    c1_choice = msg_choice[1]
    if not c1_choice or c1_choice[0] != "paging":
        return {"records": []}

    paging_dict = c1_choice[1]
    rec_list = paging_dict.get("pagingRecordList", [])

    extracted = []
    for r in rec_list:
        ue_id_choice = r.get("ue-Identity", ())
        if ue_id_choice and ue_id_choice[0] == "ng-5G-S-TMSI":
            stmsi_val = ue_id_choice[1][0] if isinstance(ue_id_choice[1], tuple) else ue_id_choice[1]
            extracted.append({
                "type": "ng-5G-S-TMSI",
                "s_tmsi": int(stmsi_val),
            })
        elif ue_id_choice and ue_id_choice[0] == "fullI-RNTI":
            irnti_val = ue_id_choice[1][0] if isinstance(ue_id_choice[1], tuple) else ue_id_choice[1]
            extracted.append({
                "type": "fullI-RNTI",
                "full_i_rnti": int(irnti_val),
            })

    return {
        "records": extracted,
        "paging_records": [r["s_tmsi"] for r in extracted if "s_tmsi" in r],
        "s_tmsi_list": [r["s_tmsi"] for r in extracted if "s_tmsi" in r],
        "raw_val": val,
    }
