"""Data structures and lookup rules for UPF Packet Detection Rules (PDR),

Forwarding Action Rules (FAR), and QoS Enforcement Rules (QER)
according to 3GPP TS 29.244 §5.2.
"""

from dataclasses import dataclass, field
import logging
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Apply Action bitmask values (TS 29.244 §8.2.26)
APPLY_ACTION_DROP = 0x01
APPLY_ACTION_FORW = 0x02
APPLY_ACTION_BUFF = 0x04
APPLY_ACTION_NOCP = 0x08
APPLY_ACTION_DUPL = 0x10

# Interface types (TS 29.244 §8.2.23, §8.2.24)
INTERFACE_ACCESS = 0
INTERFACE_CORE = 1
INTERFACE_SGI_LAN = 2
INTERFACE_CP_FUNCTION = 3

# Outer Header Removal descriptions (TS 29.244 §8.2.64)
OUTER_HEADER_REMOVAL_GTPU_UDP_IPV4 = 0

# Security limit: maximum number of PDRs per session to prevent resource exhaustion
MAX_PDRS_PER_SESSION = 16


@dataclass
class PDI:
    """Packet Detection Information (TS 29.244 §8.2.62)."""

    source_interface: int = INTERFACE_ACCESS
    local_fteid_teid: Optional[int] = None
    local_fteid_ip: Optional[str] = None
    choose_fteid: bool = False
    network_instance: Optional[str] = None
    ue_ip: Optional[str] = None
    sd: int = 0  # 0: Source UE IP, 1: Destination UE IP


@dataclass
class PDR:
    """Packet Detection Rule (TS 29.244 §7.5.2.2)."""

    pdr_id: int
    precedence: int
    pdi: PDI
    outer_header_removal: Optional[int] = None
    far_id: int = 0
    qer_id: Optional[int] = None


@dataclass
class ForwardingParameters:
    """Forwarding Parameters inside FAR (TS 29.244 §8.2.3)."""

    destination_interface: int = INTERFACE_CORE
    outer_header_creation: Optional[Dict[str, Any]] = None


@dataclass
class FAR:
    """Forwarding Action Rule (TS 29.244 §7.5.2.3)."""

    far_id: int
    apply_action: int = APPLY_ACTION_FORW
    forwarding_parameters: Optional[ForwardingParameters] = None


@dataclass
class QER:
    """QoS Enforcement Rule (TS 29.244 §7.5.2.5)."""

    qer_id: int
    gate_status: Tuple[int, int] = (0, 0)  # (ULGate, DLGate): 0=Open, 1=Closed
    mbr: Optional[Tuple[int, int]] = None  # (UL_bps, DL_bps)
    gbr: Optional[Tuple[int, int]] = None  # (UL_bps, DL_bps)
    qfi: Optional[int] = None


@dataclass
class SessionContext:
    """PFCP Session Context maintained by UPF (TS 29.244 §5.2.1)."""

    up_seid: int
    cp_seid: int
    cp_node_id: str
    pdrs: Dict[int, PDR] = field(default_factory=dict)
    fars: Dict[int, FAR] = field(default_factory=dict)
    qers: Dict[int, QER] = field(default_factory=dict)
    allocated_teid: Optional[int] = None
    ue_ip: Optional[str] = None

    def add_pdr(self, pdr: PDR) -> None:
        """Add or update a PDR in the session context, enforcing max PDR security limit."""
        if len(self.pdrs) >= MAX_PDRS_PER_SESSION and pdr.pdr_id not in self.pdrs:
            raise ValueError(
                f"Maximum PDR limit ({MAX_PDRS_PER_SESSION}) exceeded for UP SEID 0x{self.up_seid:016x}"
            )
        self.pdrs[pdr.pdr_id] = pdr

    def add_far(self, far: FAR) -> None:
        """Add or update a FAR in the session context."""
        self.fars[far.far_id] = far

    def add_qer(self, qer: QER) -> None:
        """Add or update a QER in the session context."""
        self.qers[qer.qer_id] = qer

    def remove_pdr(self, pdr_id: int) -> Optional[PDR]:
        """Remove a PDR by ID."""
        return self.pdrs.pop(pdr_id, None)

    def remove_far(self, far_id: int) -> Optional[FAR]:
        """Remove a FAR by ID."""
        return self.fars.pop(far_id, None)

    def remove_qer(self, qer_id: int) -> Optional[QER]:
        """Remove a QER by ID."""
        return self.qers.pop(qer_id, None)

    def match_pdr(
        self,
        source_interface: int,
        teid: Optional[int] = None,
        ip_src: Optional[str] = None,
        ip_dst: Optional[str] = None,
    ) -> Optional[PDR]:
        """Match an incoming packet against active PDRs by precedence ascending."""
        sorted_pdrs = sorted(self.pdrs.values(), key=lambda p: p.precedence)
        for pdr in sorted_pdrs:
            pdi = pdr.pdi
            if pdi.source_interface != source_interface:
                continue

            # Access interface (Uplink): check TEID and optionally UE IP as source
            if source_interface == INTERFACE_ACCESS:
                if teid is not None and pdi.local_fteid_teid is not None:
                    if pdi.local_fteid_teid != teid:
                        continue
                if pdi.ue_ip and ip_src:
                    if pdi.sd == 0 and pdi.ue_ip != ip_src:
                        continue
                return pdr

            # Core interface (Downlink): check UE IP as destination
            elif source_interface == INTERFACE_CORE:
                if pdi.ue_ip and ip_dst:
                    if pdi.sd == 1 and pdi.ue_ip != ip_dst:
                        continue
                return pdr

        return None
