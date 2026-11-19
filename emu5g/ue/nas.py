"""UE 5GMM NAS layer (Task T2.2, T2.3 per TS 24.501 §5.4.1, §5.4.2 and TS 33.501 §6.7.2).

Handles:
- Processing of DL NAS messages received over DLInformationTransfer:
    - 0x56 Authentication Request (TS 24.501 §8.2.1) -> validates via USIM -> sends Authentication Response or Failure.
    - 0x58 Authentication Reject (TS 24.501 §8.2.5) -> marks USIM invalid, moves to 5GMM-DEREGISTERED.
    - 0x5D Security Mode Command (TS 24.501 §8.2.25, outer security header type 3) -> validates replayed
      UE security capabilities, selected algorithms, and 128-NIA2 MAC -> sends Security Mode Complete
      (0x5E, header type 4) or Security Mode Reject (0x5F, cause #23 or #24).
    - Protected DL NAS messages (header types 1, 2) -> verifies MAC and anti-replay before decrypting.
- Virtual timer T3520 (15 s per TS 24.501 §10.2).
- Transmission of UL NAS messages via ULInformationTransfer.
"""

import asyncio
import logging
from typing import Any, Callable, Dict, List, Optional, Tuple
import uuid

from emu5g.amf.auth import format_serving_network_name
from emu5g.common.simclock import LocalClock
from emu5g.common.trace import make_trace_event
from emu5g.crypto.kdf import derive_k_amf
from emu5g.nas.fgmm import (
    build_authentication_failure,
    build_authentication_response,
    build_registration_request,
    build_registration_complete,
    build_security_mode_complete,
    build_security_mode_reject,
    decode_registration_accept,
    decode_registration_reject,
    decode_authentication_request,
    decode_registration_request,
    decode_security_mode_command,
    encode_ue_sec_cap,
    encode_deregistration_request_ue_originating,
    decode_deregistration_accept_ue_originating,
    decode_deregistration_request_ue_terminated,
    encode_deregistration_accept_ue_terminated,
)
from emu5g.nas.security import (
    EXEMPT_DL_MSG_TYPES,
    NAS_ALG_128_NEA2,
    NAS_ALG_128_NIA2,
    NAS_ALG_NEA0,
    NAS_ALG_NIA0,
    NAS_DIR_DOWNLINK,
    NAS_DIR_UPLINK,
    NasSecurityContext,
    NasSecurityError,
    SEC_HDR_INTEGRITY,
    SEC_HDR_INTEGRITY_CIPHERED,
    SEC_HDR_INTEGRITY_CIPHERED_NEW_CTX,
    SEC_HDR_INTEGRITY_NEW_CTX,
    is_plain_nas_allowed,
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
        imeisv: Optional[str] = None,
        allow_nea0: bool = True,
        t3512_ms: int = 54 * 60 * 1000,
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
        self.k_amf: Optional[bytes] = None
        self.k_nas_enc: Optional[bytes] = None
        self.k_nas_int: Optional[bytes] = None
        self.nas_sec_ctx: Optional[NasSecurityContext] = None
        self.nas_security_active: bool = False
        self._sec_ctx_by_key: Dict[Tuple[int, bytes], NasSecurityContext] = {}
        self.ngksi: int = 7
        self.abba: bytes = b"\x00\x00"
        self.imeisv: Optional[str] = imeisv or getattr(usim, "imeisv", None)
        self.allow_nea0: bool = allow_nea0
        self.sent_ue_sec_cap: Dict[str, bool] = {
            "5G-EA0": True,
            "5G-EA1_128": False,
            "5G-EA2_128": True,
            "5G-IA0": True,
            "5G-IA1_128": False,
            "5G-IA2_128": True,
        }
        self.sent_ue_sec_cap_raw: bytes = encode_ue_sec_cap(self.sent_ue_sec_cap)
        self.last_reg_request_pdu: Optional[bytes] = None
        self.last_rx_nas: Optional[bytes] = None
        self.last_smc_reject_cause: Optional[int] = None
        self.last_tx_ul_count: int = 0
        self.dl_nas_received: List[bytes] = []
        self.on_registered_callback: Optional[Callable[[], None]] = None
        self.fiveg_guti: Optional[Dict[str, Any]] = None
        self.tai_list: Optional[List[Dict[str, Any]]] = None
        self.allowed_nssai: Optional[List[Dict[str, Any]]] = None
        self.t3512_minutes: Optional[int] = None
        self.t3512_ms = t3512_ms
        self.t3512_handle: Optional[Any] = None
        self.last_registration_reject_cause: Optional[int] = None
        self.substate: Optional[str] = None
        self.forbidden_plmns: set = set()
        self.t3521_ms: int = 15000
        self.t3521_handle: Optional[Any] = None
        self.last_deregistration_cause: Optional[int] = None
        self.on_deregistered_callback: Optional[Callable[[], None]] = None
        self.fivegs_allowed: bool = True
        self.n1_mode_disabled: bool = False
        self.on_dl_sm_callback: Optional[Callable[[bytes], None]] = None
        if loop is None:
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                pass
        self._loop = loop

    @property
    def serving_network_name(self) -> str:
        return format_serving_network_name(self.mcc, self.mnc)

    def record_registration_request(self, reg_pdu: bytes) -> None:
        """Record the Registration Request PDU and UE security capabilities sent by the UE."""
        self.last_reg_request_pdu = bytes(reg_pdu)
        try:
            decoded = decode_registration_request(reg_pdu)
            if decoded.get("ue_sec_cap"):
                self.sent_ue_sec_cap = dict(decoded["ue_sec_cap"])
                self.sent_ue_sec_cap_raw = encode_ue_sec_cap(self.sent_ue_sec_cap)
        except Exception as e:
            logger.warning(f"UE {self.ue_id}: Failed to decode own Registration Request: {e}")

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

    def _start_t3521(self) -> None:
        self._cancel_t3521()
        if self.clock:
            now = self.clock.now_ms()
            self.t3521_handle = self.clock.call_at(now + self.t3521_ms, self._on_t3521_expired)
            if self.trace_callback:
                ev = make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now,
                    src=f"UE#{self.ue_id}",
                    dst="AMF",
                    iface="N1",
                    name="T3521 started",
                    kind="timer",
                )
                self.trace_callback(ev)

    def _cancel_t3521(self) -> None:
        if self.t3521_handle is not None and self.clock:
            try:
                self.clock.cancel(self.t3521_handle)
            except Exception:
                pass
            self.t3521_handle = None

    def _on_t3521_expired(self) -> None:
        logger.warning(f"UE {self.ue_id}: T3521 expired (15 s virtual time)")
        self.t3521_handle = None
        self.state = "5GMM-DEREGISTERED"
        if self.trace_callback:
            ev = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=self.clock.now_ms() if self.clock else 0,
                src=f"UE#{self.ue_id}",
                dst="AMF",
                iface="N1",
                name="T3521 expired",
                kind="timer",
            )
            self.trace_callback(ev)

    def initiate_deregistration(self, switch_off: bool = False) -> bytes:
        now_ms = self.clock.now_ms() if self.clock else 0
        s_tmsi = self.fiveg_guti.get("5g_s_tmsi") if self.fiveg_guti else None
        plain_req = encode_deregistration_request_ue_originating(
            switch_off=switch_off,
            ng_ksi=self.ngksi if self.ngksi is not None else 7,
            access_type=1,
            s_tmsi=s_tmsi,
        )
        if self.nas_security_active and self.nas_sec_ctx:
            wire_req = self.nas_sec_ctx.protect_nas_pdu(
                plain_pdu=plain_req,
                sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
                direction=NAS_DIR_UPLINK,
            )
            self.last_tx_ul_count = self.nas_sec_ctx.ul_count - 1
        else:
            wire_req = plain_req

        msg_name = "Deregistration request (Switch off)" if switch_off else "Deregistration request (Normal)"
        if self.trace_callback:
            self.trace_callback(make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"UE#{self.ue_id}",
                dst="AMF",
                iface="N1",
                proto="nas-5gs",
                name=msg_name,
                kind="msg",
                raw_hex=wire_req.hex(),
                plain_hex=plain_req.hex(),
            ))

        self._cancel_t3512()
        self._cancel_t3520()
        if switch_off:
            self.state = "5GMM-DEREGISTERED"
            self._cancel_t3521()
        else:
            self.state = "5GMM-DEREGISTERED-INITIATED"
            self._start_t3521()

        self._dispatch_ul_nas(wire_req)
        return wire_req

    def cancel_all_timers(self) -> None:
        """Cancel all active 5GMM / 5GSM timers (TS 24.501)."""
        self._cancel_t3512()
        self._cancel_t3520()
        self._cancel_t3521()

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

    def send_protected_ul_nas(
        self,
        plain_pdu: bytes,
        sec_hdr_type: int = SEC_HDR_INTEGRITY_CIPHERED,
    ) -> bytes:
        """Protect and dispatch an uplink NAS message using the active NAS security context."""
        if not self.nas_security_active or self.nas_sec_ctx is None:
            raise ValueError(f"UE {self.ue_id}: NAS security context is not active")
        wire_pdu = self.nas_sec_ctx.protect_nas_pdu(
            plain_pdu=plain_pdu,
            sec_hdr_type=sec_hdr_type,
            direction=NAS_DIR_UPLINK,
        )
        self.last_tx_ul_count = self.nas_sec_ctx.ul_count - 1
        self._dispatch_ul_nas(wire_pdu)
        return wire_pdu

    def _send_security_mode_reject(self, cause: int, now_ms: int = 0) -> bytes:
        """Build and transmit NAS Security Mode Reject (0x5F, TS 24.501 §8.2.27 / TS 33.501 §6.7.2).

        - If UE has an existing active 5G NAS security context, protect Reject with the old context.
        - If UE has no prior security context (initial registration), send Reject unprotected (header type 0).
        - Never activates the rejected candidate security context.
        """
        self.last_smc_reject_cause = cause
        rej_plain = build_security_mode_reject(cause=cause)

        if self.nas_security_active and self.nas_sec_ctx is not None:
            rej_wire = self.nas_sec_ctx.protect_nas_pdu(
                plain_pdu=rej_plain,
                sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
                direction=NAS_DIR_UPLINK,
            )
            self.last_tx_ul_count = self.nas_sec_ctx.ul_count - 1
        else:
            rej_wire = rej_plain

        if self.trace_callback:
            ev = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"UE#{self.ue_id}",
                dst="AMF",
                iface="N1",
                proto="nas-5gs",
                name="Security mode reject",
                kind="msg",
                raw_hex=rej_wire.hex(),
                plain_hex=rej_plain.hex(),
            )
            self.trace_callback(ev)

        self._dispatch_ul_nas(rej_wire)
        return rej_wire

    def _handle_security_mode_command(self, raw_bytes: bytes, now_ms: int) -> Optional[bytes]:
        """Process incoming NAS Security Mode Command (outer security header type 3, inner 0x5D)."""
        if len(raw_bytes) < 14:
            logger.warning(f"UE {self.ue_id}: Runt Security Mode Command ({len(raw_bytes)} bytes); rejecting (#24)")
            return self._send_security_mode_reject(cause=24, now_ms=now_ms)

        inner_bytes = bytes(raw_bytes[7:])
        if inner_bytes[0] != 0x7E or (inner_bytes[1] & 0x0F) != 0 or inner_bytes[2] != 0x5D:
            logger.warning(f"UE {self.ue_id}: Invalid inner header in Security Mode Command; rejecting (#24)")
            return self._send_security_mode_reject(cause=24, now_ms=now_ms)

        try:
            decoded = decode_security_mode_command(inner_bytes)
        except Exception as e:
            logger.warning(f"UE {self.ue_id}: Malformed Security Mode Command: {e}; rejecting (#24)")
            return self._send_security_mode_reject(cause=24, now_ms=now_ms)

        if self.trace_callback:
            ev_smc = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src="AMF",
                dst=f"UE#{self.ue_id}",
                iface="N1",
                proto="nas-5gs",
                name="Security mode command",
                kind="msg",
                raw_hex=raw_bytes.hex(),
                plain_hex=raw_bytes.hex(),
            )
            self.trace_callback(ev_smc)

        # 1. Verify replayed UE security capabilities match what UE sent in Registration Request
        expected_cap_raw = encode_ue_sec_cap(self.sent_ue_sec_cap)
        if (
            decoded.get("replayed_ue_sec_cap") != self.sent_ue_sec_cap
            or decoded.get("replayed_ue_sec_cap_raw") != expected_cap_raw
        ):
            logger.warning(
                "UE %s: Replayed UE security capabilities mismatch; sending Security Mode Reject (#23)",
                self.ue_id,
            )
            return self._send_security_mode_reject(cause=23, now_ms=now_ms)

        # 2. Verify selected NAS security algorithms are supported and allowed
        ciph_algo = decoded.get("ciph_algo")
        integ_algo = decoded.get("integ_algo")

        if integ_algo == NAS_ALG_NIA0 or integ_algo != NAS_ALG_128_NIA2 or not self.sent_ue_sec_cap.get("5G-IA2_128", True):
            logger.warning(
                "UE %s: Unsupported or forbidden NAS integrity algorithm (%s); sending Security Mode Reject (#24)",
                self.ue_id,
                integ_algo,
            )
            return self._send_security_mode_reject(cause=24, now_ms=now_ms)

        if ciph_algo == NAS_ALG_NEA0 and (not self.allow_nea0 or not self.sent_ue_sec_cap.get("5G-EA0", True)):
            logger.warning(
                "UE %s: 5G-EA0 ciphering not allowed by configuration; sending Security Mode Reject (#24)",
                self.ue_id,
            )
            return self._send_security_mode_reject(cause=24, now_ms=now_ms)

        if ciph_algo == NAS_ALG_128_NEA2 and not self.sent_ue_sec_cap.get("5G-EA2_128", True):
            logger.warning(
                "UE %s: 128-5G-EA2 not supported by UE capabilities; sending Security Mode Reject (#24)",
                self.ue_id,
            )
            return self._send_security_mode_reject(cause=24, now_ms=now_ms)

        if ciph_algo not in (NAS_ALG_NEA0, NAS_ALG_128_NEA2) or self.k_seaf is None:
            logger.warning(
                "UE %s: Invalid ciphering algorithm (%s) or missing K_SEAF; sending Security Mode Reject (#24)",
                self.ue_id,
                ciph_algo,
            )
            return self._send_security_mode_reject(cause=24, now_ms=now_ms)

        # 3. Derive or reuse NAS security context by (ngKSI, K_AMF) and verify 4-byte MAC via hmac.compare_digest
        smc_ngksi = decoded.get("ngksi", 0) & 0x07
        try:
            k_amf = derive_k_amf(k_seaf=self.k_seaf, supi=self.usim.supi, abba=self.abba)
        except Exception as e:
            logger.warning(f"UE {self.ue_id}: Failed to derive K_AMF ({e}); sending Security Mode Reject (#24)")
            return self._send_security_mode_reject(cause=24, now_ms=now_ms)

        ctx_key = (smc_ngksi, k_amf)
        existing_ctx = self._sec_ctx_by_key.get(ctx_key)
        if existing_ctx is None and self.nas_sec_ctx is not None:
            if self.nas_sec_ctx.ngksi == smc_ngksi and self.nas_sec_ctx.k_amf == k_amf:
                existing_ctx = self.nas_sec_ctx

        if existing_ctx is not None:
            old_ciph = existing_ctx.ciph_algo
            old_integ = existing_ctx.integ_algo
            old_allow = existing_ctx.allow_nea0
            try:
                existing_ctx.update_algorithms(
                    ciph_algo=ciph_algo,
                    integ_algo=integ_algo,
                    allow_nea0=self.allow_nea0,
                )
                existing_ctx.unprotect_nas_pdu(
                    protected_pdu=raw_bytes,
                    direction=NAS_DIR_DOWNLINK,
                    expected_sec_hdr=SEC_HDR_INTEGRITY_NEW_CTX,
                )
                candidate_ctx = existing_ctx
            except NasSecurityError as e:
                existing_ctx.update_algorithms(old_ciph, old_integ, old_allow)
                if e.reason == "REPLAY":
                    logger.warning(
                        f"UE {self.ue_id}: Discarding replayed Security Mode Command ({e})"
                    )
                    return None
                logger.warning(f"UE {self.ue_id}: SMC MAC verification failed ({e}); sending Security Mode Reject (#24)")
                return self._send_security_mode_reject(cause=24, now_ms=now_ms)
            except Exception as e:
                existing_ctx.update_algorithms(old_ciph, old_integ, old_allow)
                logger.warning(f"UE {self.ue_id}: SMC MAC verification failed ({e}); sending Security Mode Reject (#24)")
                return self._send_security_mode_reject(cause=24, now_ms=now_ms)
        else:
            try:
                candidate_ctx = NasSecurityContext(
                    k_amf=k_amf,
                    ciph_algo=ciph_algo,
                    integ_algo=integ_algo,
                    ngksi=smc_ngksi,
                    abba=self.abba,
                    allow_nea0=self.allow_nea0,
                )
                candidate_ctx.unprotect_nas_pdu(
                    protected_pdu=raw_bytes,
                    direction=NAS_DIR_DOWNLINK,
                    expected_sec_hdr=SEC_HDR_INTEGRITY_NEW_CTX,
                )
            except Exception as e:
                logger.warning(f"UE {self.ue_id}: SMC MAC verification failed ({e}); sending Security Mode Reject (#24)")
                return self._send_security_mode_reject(cause=24, now_ms=now_ms)

        nas_container = None
        if decoded.get("rinmr", 1) == 1:
            if self.last_reg_request_pdu is None:
                logger.error(
                    "UE %s: SMC requested RINMR=1 but no Registration Request has been recorded; sending Security Mode Reject (#24)",
                    self.ue_id,
                )
                return self._send_security_mode_reject(cause=24, now_ms=now_ms)
            nas_container = self.last_reg_request_pdu

        if decoded.get("imeisv_req", 1) == 1 and not self.imeisv:
            raise ValueError(f"UE {self.ue_id}: Missing IMEISV required by Security Mode Command")
        imeisv_val = self.imeisv if decoded.get("imeisv_req", 1) == 1 else None

        # 4. Activate new 5G NAS security context and send Security Mode Complete (header type 4)
        self._sec_ctx_by_key[ctx_key] = candidate_ctx
        self.nas_sec_ctx = candidate_ctx
        self.nas_security_active = True
        self.k_amf = candidate_ctx.k_amf
        self.k_nas_enc = candidate_ctx.k_nas_enc
        self.k_nas_int = candidate_ctx.k_nas_int
        self.ngksi = decoded.get("ngksi", 0)
        self.dl_nas_received.append(inner_bytes)

        smcp_plain = build_security_mode_complete(
            imeisv=imeisv_val,
            nas_container=nas_container,
        )
        smcp_wire = self.nas_sec_ctx.protect_nas_pdu(
            plain_pdu=smcp_plain,
            sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED_NEW_CTX,
            direction=NAS_DIR_UPLINK,
        )
        self.last_tx_ul_count = self.nas_sec_ctx.ul_count - 1

        if self.trace_callback:
            ev_cp = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"UE#{self.ue_id}",
                dst="AMF",
                iface="N1",
                proto="nas-5gs",
                name="Security mode complete",
                kind="msg",
                raw_hex=smcp_wire.hex(),
                plain_hex=smcp_plain.hex(),
            )
            self.trace_callback(ev_cp)

        self._dispatch_ul_nas(smcp_wire)
        return smcp_wire

    def handle_dl_nas(self, raw_bytes: bytes) -> Optional[bytes]:
        """Process incoming downlink NAS message from DLInformationTransfer.
        
        Defensive handling:
        - Drops malformed packets with WARNING, does not crash thread.
        - Dispatches based on security header type and 5GMM message type:
            - sec_hdr == 3: Security Mode Command (0x5D)
            - sec_hdr in (1, 2): Protected DL NAS message
            - sec_hdr == 0: Plain NAS (0x56 Auth Request, 0x58 Auth Reject)
        """
        if not raw_bytes or len(raw_bytes) < 3:
            logger.warning(f"UE {self.ue_id}: Discarding runt DL NAS PDU ({len(raw_bytes) if raw_bytes else 0} bytes)")
            return None

        # Check Extended Protocol Discriminator (0x7E = 5GS mobility management)
        if raw_bytes[0] != 0x7E:
            logger.warning(f"UE {self.ue_id}: Non-5GS EPD: 0x{raw_bytes[0]:02x}; discarding")
            return None

        self.last_rx_nas = raw_bytes
        sec_hdr = raw_bytes[1] & 0x0F
        now_ms = self.clock.now_ms() if self.clock else 0

        # -------------------------------------------------------------
        # A. Security Mode Command (outer security header type 3)
        # -------------------------------------------------------------
        if sec_hdr == SEC_HDR_INTEGRITY_NEW_CTX:
            return self._handle_security_mode_command(raw_bytes, now_ms)

        # -------------------------------------------------------------
        # B. Protected DL NAS Message (outer security header type 1 or 2)
        # -------------------------------------------------------------
        if sec_hdr in (SEC_HDR_INTEGRITY, SEC_HDR_INTEGRITY_CIPHERED):
            if not self.nas_security_active or self.nas_sec_ctx is None:
                logger.warning(f"UE {self.ue_id}: Discarding protected DL NAS when security is not active")
                return None
            try:
                plain_pdu, _, _ = self.nas_sec_ctx.unprotect_nas_pdu(
                    protected_pdu=raw_bytes,
                    direction=NAS_DIR_DOWNLINK,
                )
            except NasSecurityError as e:
                logger.warning(f"UE {self.ue_id}: Discarding DL NAS PDU due to security error ({e.reason}): {e}")
                return None

            self.dl_nas_received.append(plain_pdu)
            raw_bytes = plain_pdu
            if len(raw_bytes) < 3 or raw_bytes[0] != 0x7E:
                return None
        elif sec_hdr != 0:
            logger.warning(f"UE {self.ue_id}: Unsupported DL NAS security header type {sec_hdr}; discarding")
            return None
        else:
            # Plain NAS message (sec_hdr == 0)
            msg_type_plain = raw_bytes[2]
            if msg_type_plain == 0x5D:
                logger.warning(f"UE {self.ue_id}: Unprotected Security Mode Command rejected (#24)")
                return self._send_security_mode_reject(cause=24, now_ms=now_ms)
            if not is_plain_nas_allowed(
                msg_type=msg_type_plain,
                direction=NAS_DIR_DOWNLINK,
                security_active=self.nas_security_active,
            ):
                logger.warning(
                    f"UE {self.ue_id}: Discarding unprotected DL NAS message 0x{msg_type_plain:02x} (security_active={self.nas_security_active})"
                )
                return None

        msg_type = raw_bytes[2]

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
                self.ngksi = decoded.get("ngksi", 0)
                self.abba = decoded.get("abba", b"\x00\x00")
                if self.k_seaf is not None and getattr(self.usim, "supi", None):
                    try:
                        fresh_k_amf = derive_k_amf(self.k_seaf, self.usim.supi, abba=self.abba)
                        self._sec_ctx_by_key.pop((self.ngksi & 0x07, fresh_k_amf), None)
                    except Exception:
                        pass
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

        # -------------------------------------------------------------
        # 3. Registration Accept (0x42)
        # -------------------------------------------------------------
        elif msg_type == 0x42:
            try:
                decoded = decode_registration_accept(raw_bytes)
            except Exception as e:
                logger.warning(f"UE {self.ue_id}: Failed to decode Registration Accept: {e}; discarding")
                return None

            logger.info(
                f"UE {self.ue_id}: Received Registration Accept! "
                f"Result={decoded.get('registration_result')}, T3512={decoded.get('t3512_minutes')} min"
            )
            self._cancel_t3520()
            self.fiveg_guti = decoded.get("fiveg_guti")
            self.tai_list = decoded.get("tai_list")
            self.allowed_nssai = decoded.get("allowed_nssai")
            self.t3512_minutes = decoded.get("t3512_minutes")
            self.state = "5GMM-REGISTERED"
            self._start_t3512()

            if self.on_registered_callback:
                try:
                    self.on_registered_callback()
                except Exception as e:
                    logger.warning(f"UE {self.ue_id}: on_registered_callback error: {e}")

            # TS 24.501 §8.2.8: Build and send Registration Complete protected with active NAS security context
            comp_plain = build_registration_complete()
            comp_wire = self.nas_sec_ctx.protect_nas_pdu(
                plain_pdu=comp_plain,
                sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
                direction=NAS_DIR_UPLINK,
            )
            self.last_tx_ul_count = self.nas_sec_ctx.ul_count - 1

            if self.trace_callback:
                ev_comp = make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src=f"UE#{self.ue_id}",
                    dst="AMF",
                    iface="N1",
                    proto="nas-5gs",
                    name="Registration complete",
                    kind="msg",
                    raw_hex=comp_wire.hex(),
                    plain_hex=comp_plain.hex(),
                )
                self.trace_callback(ev_comp)

            self._dispatch_ul_nas(comp_wire)
            return comp_wire

        # -------------------------------------------------------------
        # 4. Registration Reject (0x44)
        # -------------------------------------------------------------
        elif msg_type == 0x44:
            try:
                decoded = decode_registration_reject(raw_bytes)
                cause = decoded.get("cause", 3)
            except Exception as e:
                logger.warning(f"UE {self.ue_id}: Failed to decode Registration Reject: {e}")
                cause = 3

            logger.warning(f"UE {self.ue_id}: Received Registration Reject (cause={cause})! Setting state=5GMM-DEREGISTERED")
            self._cancel_t3520()
            self._cancel_t3512()
            self.state = "5GMM-DEREGISTERED"
            self.last_registration_reject_cause = cause

            # TS 24.501 §5.5.1.2.5: Detailed cause actions
            if cause == 3:  # Illegal UE
                self.substate = "NO-SUPI-OR-USIM"
                if self.usim is not None:
                    self.usim.is_valid = False
            elif cause == 7:  # 5GS services not allowed
                self.substate = "NO-SUPI-OR-USIM"
                self.fivegs_allowed = False
                if self.usim is not None:
                    self.usim.is_valid = False
            elif cause == 11:  # PLMN not allowed
                self.substate = "PLMN-SEARCH"
                plmn_str = f"{self.mcc}{self.mnc}"
                self.forbidden_plmns.add(plmn_str)
            elif cause == 27:  # N1 mode not allowed
                self.substate = "N1-MODE-DISABLED"
                self.n1_mode_disabled = True
            else:
                self.substate = "ATTEMPTING-REGISTRATION"

            return None

        # -------------------------------------------------------------
        # -------------------------------------------------------------
        # 6. Deregistration Accept (UE originating, 0x46, TS 24.501 §8.2.12)
        # -------------------------------------------------------------
        elif msg_type == 0x46:
            logger.info(f"UE {self.ue_id}: Received Deregistration Accept (UE originating)")
            self._cancel_t3521()
            self._cancel_t3512()
            self.state = "5GMM-DEREGISTERED"
            self.substate = "NORMAL-SERVICE"
            if self.trace_callback:
                self.trace_callback(make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src="AMF",
                    dst=f"UE#{self.ue_id}",
                    iface="N1",
                    proto="nas-5gs",
                    name="Deregistration accept",
                    kind="msg",
                    raw_hex=raw_bytes.hex(),
                    plain_hex=raw_bytes.hex(),
                ))
            if getattr(self, "on_deregistered_callback", None):
                try:
                    self.on_deregistered_callback()
                except Exception as e:
                    logger.warning(f"UE {self.ue_id}: on_deregistered_callback error: {e}")
            return None

        # -------------------------------------------------------------
        # 7. Deregistration Request (UE terminated, 0x47, TS 24.501 §8.2.13)
        # -------------------------------------------------------------
        elif msg_type == 0x47:
            try:
                decoded = decode_deregistration_request_ue_terminated(raw_bytes)
                cause = decoded.get("cause")
                re_reg = decoded.get("re_registration_required", False)
            except Exception as e:
                logger.warning(f"UE {self.ue_id}: Failed to decode Deregistration Request: {e}")
                cause = None
                re_reg = False

            logger.info(f"UE {self.ue_id}: Received Deregistration Request (UE terminated, cause={cause}, re_reg={re_reg})")
            self._cancel_t3512()
            self._cancel_t3520()
            self._cancel_t3521()
            self.state = "5GMM-DEREGISTERED"
            self.last_deregistration_cause = cause

            if cause == 3 or cause == 7:
                self.substate = "NO-SUPI-OR-USIM"
                if self.usim is not None:
                    self.usim.is_valid = False
            elif cause == 11:
                self.substate = "PLMN-SEARCH"
                plmn_str = f"{self.mcc}{self.mnc}"
                self.forbidden_plmns.add(plmn_str)
            elif cause == 27:
                self.substate = "N1-MODE-DISABLED"
                self.n1_mode_disabled = True
            elif re_reg:
                self.substate = "ATTEMPTING-REGISTRATION"
            else:
                self.substate = "NORMAL-SERVICE"

            plain_acc = encode_deregistration_accept_ue_terminated()
            if self.nas_security_active and self.nas_sec_ctx:
                wire_acc = self.nas_sec_ctx.protect_nas_pdu(
                    plain_pdu=plain_acc,
                    sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
                    direction=NAS_DIR_UPLINK,
                )
                self.last_tx_ul_count = self.nas_sec_ctx.ul_count - 1
            else:
                wire_acc = plain_acc

            if self.trace_callback:
                self.trace_callback(make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=now_ms,
                    src=f"UE#{self.ue_id}",
                    dst="AMF",
                    iface="N1",
                    proto="nas-5gs",
                    name="Deregistration accept",
                    kind="msg",
                    raw_hex=wire_acc.hex(),
                    plain_hex=plain_acc.hex(),
                ))

            self._dispatch_ul_nas(wire_acc)
            if getattr(self, "on_deregistered_callback", None):
                try:
                    self.on_deregistered_callback()
                except Exception as e:
                    logger.warning(f"UE {self.ue_id}: on_deregistered_callback error: {e}")
            return wire_acc

        # 5. DL NAS Transport (0x68) (TS 24.501 §8.2.11)
        # -------------------------------------------------------------
        elif msg_type == 0x68:
            logger.info(f"UE {self.ue_id}: Received DL NAS Transport ({len(raw_bytes)} bytes)")
            if getattr(self, "pdu_manager", None):
                self.pdu_manager.handle_dl_nas_sm(raw_bytes)
            if getattr(self, "on_dl_sm_callback", None):
                try:
                    self.on_dl_sm_callback(raw_bytes)
                except Exception as e:
                    logger.warning(f"UE {self.ue_id}: on_dl_sm_callback error: {e}")
            return None

        else:
            logger.info(f"UE {self.ue_id}: Received unhandled DL NAS message type: 0x{msg_type:02x}")
            return None

    def _start_t3512(self) -> None:
        """Schedule T3512 periodic registration timer using virtual clock."""
        if self.clock and self.t3512_ms:
            self._cancel_t3512()
            if hasattr(self.clock, "call_later"):
                self.t3512_handle = self.clock.call_later(self.t3512_ms, self._on_t3512_expired)
            elif hasattr(self.clock, "schedule"):
                self.t3512_handle = self.clock.schedule(self._on_t3512_expired, self.t3512_ms)

    def _cancel_t3512(self) -> None:
        """Cancel running T3512 timer."""
        if self.clock and self.t3512_handle:
            try:
                self.clock.cancel(self.t3512_handle)
            except Exception:
                pass
            self.t3512_handle = None

    def _on_t3512_expired(self) -> None:
        """Handle T3512 expiry: trigger Periodic Registration Updating (TS 24.501 §5.5.1.2)."""
        self.t3512_handle = None
        logger.info(f"UE {self.ue_id}: Timer T3512 expired ({self.t3512_ms} ms), triggering Periodic Registration")
        self.initiate_periodic_registration()

    def initiate_periodic_registration(self) -> bytes:
        """Construct, protect, and transmit Periodic Registration Request (TS 24.501 §5.5.1.2)."""
        msin = getattr(self.usim, "msin", "0000000001")
        plain_req = build_registration_request(
            mcc=self.mcc,
            mnc=self.mnc,
            msin=msin,
            registration_type=3,  # 3 = Periodic registration updating
            ngksi=self.ngksi & 0x07,
            follow_on_req=True,
        )
        if self.nas_security_active and self.nas_sec_ctx:
            wire_req = self.nas_sec_ctx.protect_nas_pdu(
                plain_pdu=plain_req,
                sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
                direction=NAS_DIR_UPLINK,
            )
            self.last_tx_ul_count = self.nas_sec_ctx.ul_count - 1
        else:
            wire_req = plain_req

        self.last_reg_request_pdu = wire_req
        now_ms = self.clock.now_ms() if self.clock else 0
        if self.trace_callback:
            ev = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"UE#{self.ue_id}",
                dst="AMF",
                iface="N1",
                proto="nas-5gs",
                name="Registration request (Periodic)",
                kind="msg",
                raw_hex=wire_req.hex(),
                plain_hex=plain_req.hex(),
            )
            self.trace_callback(ev)

        self._dispatch_ul_nas(wire_req)
        return wire_req

    def initiate_pdu_session_establishment(
        self,
        pdu_session_id: int = 1,
        dnn: str = "internet",
        sst: int = 1,
        pti: int = 1,
    ) -> bytes:
        """Initiate PDU Session Establishment Request via NAS UL NAS Transport."""
        if getattr(self, "pdu_manager", None):
            return self.pdu_manager.initiate_establishment(pdu_session_id=pdu_session_id, dnn=dnn, s_nssai=sst, pti=pti)
        from emu5g.nas.fgsm import build_pdu_session_establishment_request, build_ul_nas_transport
        req = build_pdu_session_establishment_request(pdu_session_id=pdu_session_id, pti=pti)
        ul_nas = build_ul_nas_transport(payload_container=req, pdu_session_id=pdu_session_id, dnn=dnn, sst=sst)
        prot = self.send_protected_ul_nas(ul_nas)
        return prot

    def initiate_pdu_session_release(
        self,
        pdu_session_id: int = 1,
        cause: int = 36,
        pti: int = 1,
    ) -> bytes:
        """Initiate PDU Session Release Request via NAS UL NAS Transport."""
        if getattr(self, "pdu_manager", None):
            return self.pdu_manager.initiate_release(pdu_session_id=pdu_session_id, cause=cause, pti=pti)
        from emu5g.nas.fgsm import build_pdu_session_release_request, build_ul_nas_transport
        req = build_pdu_session_release_request(pdu_session_id=pdu_session_id, pti=pti, cause=cause)
        ul_nas = build_ul_nas_transport(payload_container=req, pdu_session_id=pdu_session_id)
        prot = self.send_protected_ul_nas(ul_nas)
        return prot

    def initiate_mobility_registration(self, new_tac: Optional[bytes] = None) -> bytes:
        """Construct, protect, and transmit Mobility Registration Request (TS 24.501 §5.5.1.2)."""
        msin = getattr(self.usim, "msin", "0000000001")
        plain_req = build_registration_request(
            mcc=self.mcc,
            mnc=self.mnc,
            msin=msin,
            registration_type=2,  # 2 = Mobility registration updating
            ngksi=self.ngksi & 0x07,
            follow_on_req=True,
        )
        if self.nas_security_active and self.nas_sec_ctx:
            wire_req = self.nas_sec_ctx.protect_nas_pdu(
                plain_pdu=plain_req,
                sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
                direction=NAS_DIR_UPLINK,
            )
            self.last_tx_ul_count = self.nas_sec_ctx.ul_count - 1
        else:
            wire_req = plain_req

        self.last_reg_request_pdu = wire_req
        now_ms = self.clock.now_ms() if self.clock else 0
        if self.trace_callback:
            ev = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=now_ms,
                src=f"UE#{self.ue_id}",
                dst="AMF",
                iface="N1",
                proto="nas-5gs",
                name="Registration request (Mobility)",
                kind="msg",
                raw_hex=wire_req.hex(),
                plain_hex=plain_req.hex(),
            )
            self.trace_callback(ev)

        self._dispatch_ul_nas(wire_req)
        return wire_req
