"""gNB RRC Connection and Contention Resolution Controller (Task T1.1 per TS 38.331 and TS 38.321).

Handles:
- PRACH Msg1 reception and RAR Msg2 transmission with TC-RNTI allocation.
- Msg3 RRCSetupRequest reception, defensive validation, and decoding.
- Contention resolution MAC CE generation (48-bit CCCH SDU prefix).
- Msg4 RRCSetup or RRCReject encoding and transmission.
- Allocation and storage of UE context indexed by C-RNTI.
- Initializing gNB PDCP SRB1 entity.
- TraceEvent emission for collector and pcapng generation.
"""

from binascii import unhexlify
import logging
from typing import Any, Callable, Dict, Optional, Tuple
import uuid

from emu5g.common.simclock import LocalClock
from emu5g.common.trace import make_trace_event
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.rrc.nr_rrc_ccch import (
    build_contention_resolution_ce,
    decode_rrc_setup_request,
    encode_rrc_reject,
    encode_rrc_setup,
)

logger = logging.getLogger(__name__)


class GnbRrcConnController:
    """Manages gNodeB RRC setup, contention resolution, and UE context storage."""

    def __init__(
        self,
        cell_id: str = "gnb1",
        clock: Optional[LocalClock] = None,
        pci: int = 1,
        reject_mode: bool = False,
        reject_wait_time_s: int = 2,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        run_id: Optional[str] = None,
    ):
        self.cell_id = cell_id
        self.clock = clock
        self.pci = pci
        self.reject_mode = reject_mode
        self.reject_wait_time_s = reject_wait_time_s
        self.trace_callback = trace_callback
        self.run_id = run_id or str(uuid.uuid4())

        self._next_rnti: int = 10
        self.ue_contexts: Dict[int, Dict[str, Any]] = {}

    def _allocate_rnti(self) -> int:
        rnti = self._next_rnti
        self._next_rnti = (self._next_rnti % 65534) + 1
        return rnti

    def handle_msg1(self, msg: Dict[str, Any]) -> Dict[str, Any]:
        """Handle incoming PRACH Msg1 from UE and return RAR Msg2.
        
        Assigns a new TC-RNTI.
        """
        tc_rnti = self._allocate_rnti()
        preamble = msg.get("preamble_index", 23)
        return {
            "msg_type": "RAR_MSG2",
            "source_id": self.cell_id,
            "cell_id": self.cell_id,
            "pci": self.pci,
            "tc_rnti": tc_rnti,
            "rapid": preamble,
            "timing_advance": 0,
            "bi": 0,
        }

    def handle_msg3(self, msg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Handle incoming Msg3 (RRCSetupRequest).
        
        Validates untrusted input, decodes PDU, and returns Msg4 (RRCSetup or RRCReject).
        """
        raw_hex = msg.get("raw_hex")
        if not raw_hex or not isinstance(raw_hex, str):
            logger.warning(f"gNB {self.cell_id}: Missing raw_hex in Msg3; discarding")
            return None

        try:
            msg3_bytes = unhexlify(raw_hex)
        except Exception as e:
            logger.warning(f"gNB {self.cell_id}: Malformed hex in Msg3: {e}; discarding")
            return None

        try:
            decoded = decode_rrc_setup_request(msg3_bytes)
        except Exception as e:
            logger.warning(f"gNB {self.cell_id}: Failed to decode RRCSetupRequest UPER: {e}; discarding")
            return None

        now_ms = self.clock.now_ms() if self.clock else 0
        tc_rnti = msg.get("tc_rnti")
        if tc_rnti is None:
            tc_rnti = self._allocate_rnti()

        ue_id = msg.get("ue_id", f"ue_{tc_rnti}")

        # If gNB is in reject mode, respond with RRCReject
        if self.reject_mode:
            rej_bytes = encode_rrc_reject(wait_time_s=self.reject_wait_time_s)
            logger.info(
                f"gNB {self.cell_id}: Rejecting RRCSetupRequest from {ue_id} (waitTime={self.reject_wait_time_s}s)"
            )
            if self.trace_callback:
                ev_rej = make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src=f"gNB#{self.pci}",
                    dst=f"UE#{ue_id}",
                    iface="Uu",
                    proto="nr-rrc",
                    channel="nr-rrc.dl.ccch",
                    name="RRCReject",
                    kind="msg",
                    raw_hex=rej_bytes.hex(),
                )
                self.trace_callback(ev_rej)

            return {
                "msg_type": "MSG4_RRC_REJECT",
                "source_id": self.cell_id,
                "cell_id": self.cell_id,
                "pci": self.pci,
                "tc_rnti": tc_rnti,
                "raw_hex": rej_bytes.hex(),
                "wait_time_s": self.reject_wait_time_s,
            }

        # Successful RRC Setup path:
        # Extract 48-bit MAC CE Contention Resolution Identity
        ce_bytes = build_contention_resolution_ce(msg3_bytes)
        setup_bytes = encode_rrc_setup(tx_id=1, srb_id=1, cell_group_id=0)

        # Allocate and store UE context
        c_rnti = tc_rnti
        srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
        self.ue_contexts[c_rnti] = {
            "c_rnti": c_rnti,
            "tc_rnti": tc_rnti,
            "random_value": decoded.get("random_value"),
            "establishment_cause": decoded.get("establishment_cause"),
            "srb1_pdcp": srb1_pdcp,
            "state": "RRC_CONNECTED",
            "created_sim_ms": now_ms,
        }

        logger.info(
            f"gNB {self.cell_id}: RRCSetup granted to {ue_id} (C-RNTI=0x{c_rnti:04x}, rand={decoded.get('random_value')})"
        )

        if self.trace_callback:
            # Emit RRCSetup event
            ev_setup = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"gNB#{self.pci}",
                dst=f"UE#{ue_id}",
                iface="Uu",
                proto="nr-rrc",
                channel="nr-rrc.dl.ccch",
                name="RRCSetup",
                kind="msg",
                raw_hex=setup_bytes.hex(),
            )
            self.trace_callback(ev_setup)

            # Emit MAC CE event with DL-SCH subheader LCID 62
            ce_mac_pdu = bytes([0x3E]) + ce_bytes
            ev_ce = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"gNB#{self.pci}",
                dst=f"UE#{ue_id}",
                iface="Uu",
                proto="mac-nr",
                name="UE Contention Resolution Identity",
                kind="msg",
                raw_hex=ce_mac_pdu.hex(),
                rnti_type=3,
                tc_rnti=tc_rnti,
            )
            self.trace_callback(ev_ce)

        return {
            "msg_type": "MSG4_RRC_SETUP",
            "source_id": self.cell_id,
            "cell_id": self.cell_id,
            "pci": self.pci,
            "tc_rnti": tc_rnti,
            "raw_hex": setup_bytes.hex(),
            "mac_ce": {
                "type": "UE_CONTENTION_RESOLUTION_IDENTITY",
                "raw_hex": ce_bytes.hex(),
            },
            "contention_resolution_id": ce_bytes.hex(),
        }
