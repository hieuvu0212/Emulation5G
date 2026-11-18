"""AMF 5GMM Registration Controller (TS 23.502 §4.2.2.2.2, TS 24.501 §8.2.7, §8.2.8).

Manages:
- 5G-GUTI allocation with random 32-bit 5G-TMSI (via secrets module per TS 33.501 §6.12.3).
- Registration Accept construction and NAS security protection (header type 2).
- T3550 timer lifecycle (6 s virtual time).
- Handling Registration Complete and transitioning to 5GMM-REGISTERED.
"""

import logging
import secrets
from typing import Any, Callable, Dict, Optional, Set

from emu5g.amf.ue_ctx import AmfUeContext
from emu5g.common.simclock import LocalClock
from emu5g.common.trace import make_trace_event
from emu5g.nas.fgmm import (
    build_registration_accept,
    decode_registration_complete,
)
from emu5g.nas.security import SEC_HDR_INTEGRITY_CIPHERED

logger = logging.getLogger(__name__)


class AmfRegistrationController:
    """Manages 5GS registration procedure on AMF."""

    def __init__(
        self,
        clock: Optional[LocalClock] = None,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        t3550_ms: int = 6000,
    ):
        self.clock = clock
        self.trace_callback = trace_callback
        self.t3550_ms = t3550_ms
        self.allocated_tmsis: Set[int] = set()

    def allocate_5g_tmsi(self) -> int:
        """Generate a cryptographically random, non-sequential 32-bit 5G-TMSI (TS 33.501 §6.12.3)."""
        while True:
            # 32-bit random integer; reject reserved values 0 and 0xFFFFFFFF
            val = secrets.randbits(32)
            if val != 0 and val != 0xFFFFFFFF and val not in self.allocated_tmsis:
                self.allocated_tmsis.add(val)
                return val

    def build_protected_registration_accept(
        self,
        ctx: AmfUeContext,
        auth_controller: Any,
        mcc: str = "001",
        mnc: str = "01",
        region_id: int = 1,
        set_id: int = 1,
        pointer: int = 0,
        tac: bytes = b"\x00\x00\x01",
        sst: int = 1,
        t3512_value: int = 5,
        run_id: Optional[str] = None,
    ) -> bytes:
        """Construct Registration Accept and protect with active NAS security context (TS 24.501 §8.2.7)."""
        fiveg_tmsi = self.allocate_5g_tmsi()
        ctx.fiveg_guti = {
            "guami": {
                "mcc": mcc,
                "mnc": mnc,
                "region_id": region_id,
                "set_id": set_id,
                "pointer": pointer,
            },
            "5g_s_tmsi": fiveg_tmsi,
            "5g_tmsi": fiveg_tmsi,
        }
        ctx.fiveg_s_tmsi = fiveg_tmsi

        plain_accept = build_registration_accept(
            mcc=mcc,
            mnc=mnc,
            region_id=region_id,
            set_id=set_id,
            pointer=pointer,
            fiveg_tmsi=fiveg_tmsi,
            tac=tac,
            sst=sst,
            t3512_value=t3512_value,
        )

        # Protect with active NAS security context (header type 2)
        protected_accept = auth_controller.protect_dl_nas(
            ctx=ctx,
            plain_pdu=plain_accept,
            sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
        )

        # Store for retransmission (TS 24.501 §5.5.1.2.8 a)
        ctx.last_registration_accept = protected_accept
        ctx.last_plain_accept = plain_accept
        ctx.t3550_retransmission_count = 0

        # Start T3550 timer (TS 24.501 §10.2: 6 seconds)
        self.start_t3550(ctx)

        now_ms = self.clock.now_ms() if self.clock else 0
        if self.trace_callback:
            ev = make_trace_event(
                run_id=run_id or "registration",
                ts_sim_ms=now_ms,
                src="AMF",
                dst=f"gNB#{ctx.gnb_id}",
                iface="N2",
                proto="nas-5gs",
                name="Registration accept",
                kind="msg",
                raw_hex=protected_accept.hex(),
                plain_hex=plain_accept.hex(),
            )
            self.trace_callback(ev)

        logger.info(
            f"AMF: Constructed Registration Accept for AMF-UE-NGAP-ID={ctx.amf_ue_ngap_id} "
            f"(5G-TMSI=0x{fiveg_tmsi:08x}, T3512=50 min, SST={sst}). Started T3550."
        )
        return protected_accept

    def handle_registration_complete(
        self,
        ctx: AmfUeContext,
        run_id: Optional[str] = None,
    ) -> None:
        """Process verified Registration Complete (TS 24.501 §8.2.8)."""
        # Review 36 §5.4 / P212: Only accept Registration Complete when waiting for it (T3550 is active)
        if ctx.t3550_handle is None:
            logger.warning(
                f"AMF: Received unexpected Registration Complete for AMF-UE-NGAP-ID={ctx.amf_ue_ngap_id} "
                f"(T3550 not running); discarding"
            )
            return

        now_ms = self.clock.now_ms() if self.clock else 0

        # Stop T3550 timer
        if ctx.t3550_handle is not None:
            if self.clock:
                try:
                    self.clock.cancel(ctx.t3550_handle)
                except Exception:
                    pass
            ctx.t3550_handle = None

        ctx.state = "5GMM-REGISTERED"
        logger.info(
            f"AMF: Successfully processed Registration Complete for AMF-UE-NGAP-ID={ctx.amf_ue_ngap_id}. "
            f"State is now 5GMM-REGISTERED."
        )

        if self.trace_callback:
            ev = make_trace_event(
                run_id=run_id or "registration",
                ts_sim_ms=now_ms,
                src="AMF",
                dst="AMF",
                iface="internal",
                name="5GMM-REGISTERED",
                kind="state",
                state="5GMM-REGISTERED",
            )
            self.trace_callback(ev)

    def _on_t3550_expired(self, ctx: AmfUeContext) -> None:
        """Callback when T3550 timer expires without receiving Registration Complete (TS 24.501 §5.5.1.2.8 a)."""
        count = getattr(ctx, "t3550_retransmission_count", 0) + 1
        ctx.t3550_retransmission_count = count
        ctx.t3550_handle = None

        now_ms = self.clock.now_ms() if self.clock else 0

        if count <= 4:
            logger.warning(
                f"AMF: T3550 expired for AMF-UE-NGAP-ID={ctx.amf_ue_ngap_id} (attempt {count}/4). "
                f"Retransmitting Registration Accept and restarting T3550."
            )
            if self.clock:
                ctx.t3550_handle = self.clock.call_at(
                    now_ms + self.t3550_ms,
                    lambda: self._on_t3550_expired(ctx),
                )

            # TS 33.501 §6.4.3.1: NAS COUNT increments for each transmitted message
            auth_ctrl = getattr(self, "auth_controller", None)
            if auth_ctrl and getattr(ctx, "last_plain_accept", None):
                ctx.last_registration_accept = auth_ctrl.protect_dl_nas(
                    ctx=ctx,
                    plain_pdu=ctx.last_plain_accept,
                    sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
                )

            # Emit trace event for retransmitted Registration accept
            if self.trace_callback and getattr(ctx, "last_registration_accept", None):
                ev = make_trace_event(
                    run_id="registration",
                    ts_sim_ms=now_ms,
                    src="AMF",
                    dst=f"gNB#{getattr(ctx, 'gnb_id', 1)}",
                    iface="N2",
                    proto="nas-5gs",
                    name="Registration accept",
                    kind="msg",
                    raw_hex=ctx.last_registration_accept.hex(),
                    plain_hex=getattr(ctx, "last_plain_accept", b"").hex(),
                )
                self.trace_callback(ev)

            # Retransmit protected Registration Accept via N2 DownlinkNASTransport
            if getattr(self, "retransmit_callback", None) and getattr(ctx, "last_registration_accept", None):
                self.retransmit_callback(ctx, ctx.last_registration_accept)
        else:
            logger.warning(
                f"AMF: T3550 expired 5 times for AMF-UE-NGAP-ID={ctx.amf_ue_ngap_id}; aborting registration procedure"
            )
            ctx.state = "5GMM-DEREGISTERED"
            ctx.t3550_aborted = True

    def start_t3550(self, ctx: AmfUeContext) -> None:
        """Start or restart T3550 timer (TS 24.501 §10.2: 6 seconds)."""
        self.cancel_t3550(ctx)
        now_ms = self.clock.now_ms() if self.clock else 0
        if self.clock:
            ctx.t3550_handle = self.clock.call_at(
                now_ms + self.t3550_ms,
                lambda: self._on_t3550_expired(ctx),
            )

    def cancel_t3550(self, ctx: AmfUeContext) -> None:
        """Cancel T3550 timer."""
        if ctx.t3550_handle is not None and self.clock:
            try:
                self.clock.cancel(ctx.t3550_handle)
            except Exception:
                pass
            ctx.t3550_handle = None
