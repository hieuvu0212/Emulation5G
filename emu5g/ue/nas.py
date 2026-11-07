"""UE 5GMM NAS layer (Task T2.2 per TS 24.501 §5.4.1).

Handles:
- Processing of DL NAS messages received over DLInformationTransfer:
    - 0x56 Authentication Request (TS 24.501 §8.2.1) -> validates via USIM -> sends Authentication Response or Failure.
    - 0x58 Authentication Reject (TS 24.501 §8.2.5) -> marks USIM invalid, moves to 5GMM-DEREGISTERED.
- Virtual timer T3520 (15 s per TS 24.501 §10.2).
- Transmission of UL NAS messages (0x57 Auth Response, 0x59 Auth Failure) via ULInformationTransfer.
"""

import asyncio
import logging
from typing import Any, Callable, Dict, Optional
import uuid

from emu5g.amf.auth import format_serving_network_name
from emu5g.common.simclock import LocalClock
from emu5g.common.trace import make_trace_event
from emu5g.nas.fgmm import (
    build_authentication_failure,
    build_authentication_response,
    decode_authentication_request,
)
from emu5g.ue.usim import Usim

logger = logging.getLogger(__name__)


class UeNas:
    """UE Non-Access Stratum (5GMM) protocol entity."""

    def __init__(
        self,
        usim: Usim,
        clock: Optional[LocalClock] = None,
        ue_id: int = 1,
        pci: int = 1,
        mcc: str = "001",
        mnc: str = "01",
        run_id: Optional[str] = None,
        send_ul_nas: Optional[Callable[[bytes], Any]] = None,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        t3520_ms: int = 15000,  # 15 s per TS 24.501 §10.2
        loop: Optional[asyncio.AbstractEventLoop] = None,
    ):
        self.usim = usim
        self.clock = clock
        self.ue_id = ue_id
        self.pci = pci
        self.mcc = mcc
        self.mnc = mnc
        self.run_id = run_id or str(uuid.uuid4())
        self.send_ul_nas = send_ul_nas
        self.trace_callback = trace_callback
        self.t3520_ms = t3520_ms
        self.state: str = "5GMM-DEREGISTERED"
        self.t3520_handle: Optional[Any] = None
        self.k_seaf: Optional[bytes] = None
        self.last_rx_nas: Optional[bytes] = None
        if loop is None:
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                pass
        self._loop = loop

    @property
    def serving_network_name(self) -> str:
        return format_serving_network_name(self.mcc, self.mnc)

    def _start_t3520(self) -> None:
        self._cancel_t3520()
        if self.clock:
            now = self.clock.now_ms()
            self.t3520_handle = self.clock.call_at(now + self.t3520_ms, self._on_t3520_expired)
            if self.trace_callback:
                ev = make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now,
                    src=f"UE#{self.ue_id}",
                    dst=f"AMF",
                    iface="N1",
                    name="T3520 started",
                    kind="timer",
                )
                self.trace_callback(ev)

    def _cancel_t3520(self) -> None:
        if self.t3520_handle is not None and self.clock:
            try:
                self.clock.cancel(self.t3520_handle)
            except Exception:
                pass
            self.t3520_handle = None

    def _on_t3520_expired(self) -> None:
        logger.warning(f"UE {self.ue_id}: T3520 expired (15 s virtual time)")
        self.t3520_handle = None
        self.state = "5GMM-DEREGISTERED"
        if self.trace_callback:
            ev = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=self.clock.now_ms() if self.clock else 0,
                src=f"UE#{self.ue_id}",
                dst=f"AMF",
                iface="N1",
                name="T3520 expired",
                kind="timer",
            )
            self.trace_callback(ev)

    def _dispatch_ul_nas(self, pdu: bytes) -> None:
        if self.send_ul_nas:
            res = self.send_ul_nas(pdu)
            if asyncio.iscoroutine(res):
                loop = getattr(self, "_loop", None)
                if loop is None:
                    try:
                        loop = asyncio.get_running_loop()
                    except RuntimeError:
                        pass
                if loop is not None and loop.is_running():
                    asyncio.run_coroutine_threadsafe(res, loop)
                else:
                    logger.error(f"UE {self.ue_id}: no running event loop for UL NAS coroutine")
                    res.close()

    def handle_dl_nas(self, raw_bytes: bytes) -> Optional[bytes]:
        """Process incoming downlink NAS message from DLInformationTransfer.
        
        Defensive handling:
        - Drops malformed packets with WARNING, does not crash thread.
        - Dispatches based on 5GMM message type:
            - 0x56: Authentication Request
            - 0x58: Authentication Reject
        """
        if not raw_bytes or len(raw_bytes) < 3:
            logger.warning(f"UE {self.ue_id}: Discarding runt DL NAS PDU ({len(raw_bytes) if raw_bytes else 0} bytes)")
            return None

        # Check Extended Protocol Discriminator (0x7E = 5GS mobility management)
        if raw_bytes[0] != 0x7E:
            logger.warning(f"UE {self.ue_id}: Non-5GS EPD: 0x{raw_bytes[0]:02x}; discarding")
            return None

        self.last_rx_nas = raw_bytes
        msg_type = raw_bytes[2]
        now_ms = self.clock.now_ms() if self.clock else 0

        # -------------------------------------------------------------
        # 1. Authentication Request (0x56)
        # -------------------------------------------------------------
        if msg_type == 0x56:
            try:
                decoded = decode_authentication_request(raw_bytes)
            except Exception as e:
                logger.warning(f"UE {self.ue_id}: Failed to decode Authentication Request: {e}; discarding")
                return None

            rand = decoded.get("rand", b"")
            autn = decoded.get("autn", b"")
            if len(rand) != 16 or len(autn) != 16:
                logger.warning(f"UE {self.ue_id}: Invalid RAND ({len(rand)}) or AUTN ({len(autn)}) length; discarding")
                return None

            logger.info(f"UE {self.ue_id}: Received Authentication Request (ngKSI={decoded.get('ngksi')})")

            # Authenticate with USIM
            auth_res = self.usim.authenticate(rand, autn, self.serving_network_name)
            status = auth_res.get("status")

            if status == "SUCCESS":
                self._cancel_t3520()
                res_star = auth_res["res_star"]
                self.k_seaf = auth_res.get("k_seaf")
                resp_pdu = build_authentication_response(res_star)

                if self.trace_callback:
                    ev = make_trace_event(
                        run_id=self.run_id,
                        ts_sim_ms=now_ms,
                        src=f"UE#{self.ue_id}",
                        dst="AMF",
                        iface="N1",
                        proto="nas-5gs",
                        name="Authentication response",
                        kind="msg",
                        raw_hex=resp_pdu.hex(),
                        plain_hex=resp_pdu.hex(),
                    )
                    self.trace_callback(ev)

                self._dispatch_ul_nas(resp_pdu)
                return resp_pdu

            else:
                # Failure: MAC failure, synch failure, or non-5G auth unacceptable
                cause = auth_res.get("cause", 20)
                auts = auth_res.get("auts")
                logger.warning(f"UE {self.ue_id}: Authentication failed ({status}, cause={cause})")

                fail_pdu = build_authentication_failure(cause=cause, auts=auts)

                # Start T3520 virtual timer (TS 24.501 §10.2)
                self._start_t3520()

                if self.trace_callback:
                    ev = make_trace_event(
                        run_id=self.run_id,
                        ts_sim_ms=now_ms,
                        src=f"UE#{self.ue_id}",
                        dst="AMF",
                        iface="N1",
                        proto="nas-5gs",
                        name="Authentication failure",
                        kind="msg",
                        raw_hex=fail_pdu.hex(),
                        plain_hex=fail_pdu.hex(),
                    )
                    self.trace_callback(ev)

                self._dispatch_ul_nas(fail_pdu)
                return fail_pdu

        # -------------------------------------------------------------
        # 2. Authentication Reject (0x58)
        # -------------------------------------------------------------
        elif msg_type == 0x58:
            logger.warning(f"UE {self.ue_id}: Received Authentication Reject! Setting state=5GMM-DEREGISTERED, USIM invalid")
            self._cancel_t3520()
            self.state = "5GMM-DEREGISTERED"
            # TS 24.501 §5.4.1.3.5: UICC/USIM is considered invalid until UE restart
            self.usim.is_valid = False
            return None

        else:
            logger.info(f"UE {self.ue_id}: Received unhandled DL NAS message type: 0x{msg_type:02x}")
            return None
