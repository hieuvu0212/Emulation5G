"""AMF UE Context data model (Task T2.1, T2.2 per TS 23.501, TS 23.502, TS 38.413)."""

from dataclasses import dataclass, field
from typing import Any, Dict, Optional


@dataclass
class AmfUeContext:
    """Represents a UE context within the AMF."""
    amf_ue_ngap_id: int
    ran_ue_ngap_id: int
    gnb_id: int = 1
    state: str = "5GMM-DEREGISTERED"
    suci: Optional[Dict[str, Any]] = None
    supi: Optional[str] = None
    fiveg_guti: Optional[Dict[str, Any]] = None
    fiveg_s_tmsi: Optional[int] = None
    cm_state: str = "CM-CONNECTED"
    ngksi: int = 7
    security_capabilities: Dict[str, Any] = field(default_factory=dict)
    user_location: Dict[str, Any] = field(default_factory=dict)
    establishment_cause: str = "mo-Signalling"
    k_seaf: Optional[bytes] = None
    k_amf: Optional[bytes] = None
    nas_ul_count: int = 0
    nas_dl_count: int = 0
    nas_messages_received: list = field(default_factory=list)
    t3560_handle: Optional[Any] = None
    t3560_count: int = 0
    t3560_deadline_ms: int = 0
    resync_count: int = 0
    last_auth_request_nas: Optional[bytes] = None
    send_nas_callback: Optional[Any] = None
    auth_ctx_id: Optional[str] = None
    rand: Optional[bytes] = None
    autn: Optional[bytes] = None
    hxres_star: Optional[bytes] = None
    confirmation_url: Optional[str] = None
    abba: bytes = b"\x00\x00"
    selected_ciph_algo: int = 2
    selected_integ_algo: int = 2
    k_nas_enc: Optional[bytes] = None
    k_nas_int: Optional[bytes] = None
    nas_sec_ctx: Optional[Any] = None
    pending_nas_sec_ctx: Optional[Any] = None
    nas_security_active: bool = False
    imeisv: Optional[str] = None
    reg_request_raw: Optional[bytes] = None
    last_smc_nas: Optional[bytes] = None
    last_smc_plain: Optional[bytes] = None
    smc_pending: bool = False
    sec_ctx_by_key: Dict[Any, Any] = field(default_factory=dict)
    smc_reject_cause: Optional[int] = None
    last_rx_ul_count: int = 0
    k_gnb: Optional[bytes] = None
    ue_radio_capability: Optional[bytes] = None
    t3550_handle: Optional[Any] = None
    ics_response_received: bool = False
