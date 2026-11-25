"""SMF PDU Session Context Management (3GPP TS 29.502 / TS 23.502)."""

from dataclasses import dataclass, field
import time
from typing import Any, Dict, List, Optional


@dataclass
class SmSessionContext:
    """Session Management context for an active PDU Session."""

    sm_context_ref: str
    supi: str
    pdu_session_id: int
    dnn: str = "internet"
    s_nssai: int = 1
    ue_ip: Optional[str] = None
    upf_teid_ul: int = 0
    upf_ip: str = "127.0.0.7"
    up_seid: int = 0
    cp_seid: int = 0
    gnb_teid_dl: Optional[int] = None
    gnb_ip: Optional[str] = None
    qfi: int = 1
    five_qi: int = 9
    dl_mbps: int = 100
    ul_mbps: int = 50
    state: str = "INITIAL"
    added_qfis: List[int] = field(default_factory=list)
    failed_flows: List[Dict[str, Any]] = field(default_factory=list)
    qos_flow_modified: bool = False
    created_at: float = field(default_factory=time.time)

    @property
    def teid_ul(self) -> int:
        return self.upf_teid_ul

    @teid_ul.setter
    def teid_ul(self, val: int) -> None:
        self.upf_teid_ul = val

    def to_dict(self) -> Dict[str, Any]:
        """Convert context to dictionary representation."""
        return {
            "sm_context_ref": self.sm_context_ref,
            "supi": self.supi,
            "pdu_session_id": self.pdu_session_id,
            "dnn": self.dnn,
            "s_nssai": self.s_nssai,
            "ue_ip": self.ue_ip,
            "upf_teid_ul": self.upf_teid_ul,
            "upf_ip": self.upf_ip,
            "up_seid": self.up_seid,
            "cp_seid": self.cp_seid,
            "gnb_teid_dl": self.gnb_teid_dl,
            "gnb_ip": self.gnb_ip,
            "qfi": self.qfi,
            "five_qi": self.five_qi,
            "state": self.state,
        }
