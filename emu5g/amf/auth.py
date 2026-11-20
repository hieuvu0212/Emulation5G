"""AMF 5G-AKA Authentication procedure controller (Task T2.2a, T2.2b per TS 33.501, TS 24.501 §5.4.1).

Manages:
- Interaction with AUSF (Nausf_UEAuthentication).
- Transmission of NAS Authentication Request (TS 24.501 §8.2.1).
- T3560 virtual timer (6 s per TS 24.501 §10.2).
- Verification of HRES* against HXRES*.
- Confirmation with AUSF (PUT 5g-aka-confirmation).
- Extraction of K_SEAF and derivation of K_AMF.
- Error handling: MAC failure (#20), Synch failure (#21), Authentication Reject (#8.2.5).
"""

import asyncio
import hashlib
import hmac
import json
import logging
import urllib.parse
from binascii import hexlify, unhexlify
from typing import Any, Callable, Dict, Optional, Tuple
import uuid

import aiohttp

from emu5g.amf.ue_ctx import AmfUeContext
from emu5g.common.sbi import format_http_request_bytes, TracedConnector
from emu5g.common.simclock import LocalClock
from emu5g.common.trace import make_trace_event
from emu5g.crypto.kdf import derive_k_amf
from emu5g.nas.fgmm import (
    build_authentication_reject,
    build_authentication_request,
    build_authentication_response,
    build_identity_request,
    build_registration_reject,
    build_security_mode_command,
    decode_authentication_failure,
    decode_authentication_response,
    decode_security_mode_complete,
    decode_security_mode_reject,
)
from emu5g.nas.security import (
    EXEMPT_UL_MSG_TYPES,
    NAS_ALG_128_NEA2,
    NAS_ALG_128_NIA2,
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
from emu5g.nas.suci import suci_to_nai

logger = logging.getLogger(__name__)

AUSF_BASE_URL = "http://127.0.0.8:80"


def format_serving_network_name(mcc: str = "001", mnc: str = "01") -> str:
    """Format standard 5GS Serving Network Name (TS 24.501 §9.12.1).
    
    Format: '5G:mnc<MNC-3-digits>.mcc<MCC-3-digits>.3gppnetwork.org'
    """
    mnc_3 = str(mnc).zfill(3)
    mcc_3 = str(mcc).zfill(3)
    return f"5G:mnc{mnc_3}.mcc{mcc_3}.3gppnetwork.org"


class AmfAuthController:
    """Controls 5G-AKA authentication procedure in AMF."""

    def __init__(
        self,
        clock: Optional[LocalClock] = None,
        run_id: Optional[str] = None,
        ausf_url: str = AUSF_BASE_URL,
        secondary_ausf_url: Optional[str] = None,
        t3560_ms: int = 6000,  # 6 s virtual time per TS 24.501 §10.2
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        ciph_algo: int = NAS_ALG_128_NEA2,
        integ_algo: int = NAS_ALG_128_NIA2,
        allow_nea0: bool = True,
        sbi_real_timeout_s: float = 30.0,
    ):
        self.clock = clock
        self.run_id = run_id or str(uuid.uuid4())
        self.ausf_url = ausf_url
        self.secondary_ausf_url = secondary_ausf_url
        self.t3560_ms = t3560_ms
        self.trace_callback = trace_callback
        self.ciph_algo = ciph_algo
        self.integ_algo = integ_algo
        self.allow_nea0 = allow_nea0
        self.sbi_real_timeout_s = sbi_real_timeout_s
        self._t3560_handle: Optional[Any] = None
        self._active_ue_auth: Dict[int, AmfUeContext] = {}
        self._send_nas_callbacks: Dict[int, Callable[[bytes], Any]] = {}
        self.reject_cause: Optional[int] = None
        self.reject_rules: Dict[str, int] = {}
        self.total_t3560_retransmissions: int = 0
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def _emit_trace(self, wire_req: bytes, name: str, src_ep: Tuple[str, int], dst_ep: Tuple[str, int]) -> None:
        if not self.trace_callback:
            return
        ev = make_trace_event(
            run_id=self.run_id,
            ts_sim_ms=self.clock.now_ms() if self.clock else 0,
            src="AMF",
            dst="AUSF",
            iface="SBI",
            proto="http",
            name=name,
            kind="msg",
            raw_hex=wire_req.hex(),
            plain_hex=wire_req.hex(),
            l4={"proto": "tcp", "src": f"{src_ep[0]}:{src_ep[1]}", "dst": f"{dst_ep[0]}:{dst_ep[1]}"},
        )
        self.trace_callback(ev)

    async def initiate_aka(
        self,
        ctx: AmfUeContext,
        send_nas_callback: Callable[[bytes], Any],
        mcc: str = "001",
        mnc: str = "01",
        suci_or_supi_override: Optional[str] = None,
        resync_info: Optional[Dict[str, str]] = None,
    ) -> bool:
        """Initiate 5G-AKA authentication procedure for the UE context.
        
        1. Formulates SNN.
        2. Calls AUSF POST /nausf-auth/v1/ue-authentications.
        3. Parses 5G HE AKA vector (RAND, AUTN, HXRES*).
        4. Sends NAS Authentication Request.
        5. Starts T3560 virtual timer.
        """
        snn = format_serving_network_name(mcc, mnc)
        if self._loop is None:
            try:
                self._loop = asyncio.get_running_loop()
            except RuntimeError:
                pass

        # Check reject rules / default reject cause (Task T6.1b)
        sim_reject_cause = None
        if self.reject_cause is not None:
            sim_reject_cause = self.reject_cause
        elif self.reject_rules:
            supi_cand = ctx.supi or suci_or_supi_override
            if supi_cand and supi_cand in self.reject_rules:
                sim_reject_cause = self.reject_rules[supi_cand]
            elif f"{mcc}{mnc}" in self.reject_rules:
                sim_reject_cause = self.reject_rules[f"{mcc}{mnc}"]

        if sim_reject_cause is not None:
            logger.warning(f"AMF: Rejecting registration for UE {ctx.amf_ue_ngap_id} with cause #{sim_reject_cause}")
            await self.send_registration_reject(ctx, sim_reject_cause, send_nas_callback)
            return False

        suci_str = suci_or_supi_override
        if not suci_str:
            if ctx.suci:
                suci_str = suci_to_nai(ctx.suci)
            elif ctx.supi:
                suci_str = ctx.supi
            else:
                raise ValueError("Cannot initiate AKA without SUCI or SUPI")

        req_body: Dict[str, Any] = {
            "supiOrSuci": suci_str,
            "servingNetworkName": snn,
        }
        if resync_info:
            req_body["resynchronizationInfo"] = resync_info

        body_bytes = json.dumps(req_body).encode("utf-8")
        candidate_urls = [self.ausf_url]
        if getattr(self, "secondary_ausf_url", None):
            candidate_urls.append(self.secondary_ausf_url)

        auth_data = None
        user_not_found = False

        for url in candidate_urls:
            parsed = urllib.parse.urlparse(url)
            dst_host = parsed.hostname or "127.0.0.8"
            dst_port = parsed.port or (443 if parsed.scheme == "https" else 80)
            dst_auth = f"{dst_host}:{dst_port}"
            dst_ep = (dst_host, dst_port)

            conn = TracedConnector(
                local_addr=("127.0.0.5", 0),
                on_connect=(lambda ep, d_ep=dst_ep, d_auth=dst_auth: self._emit_trace(
                    wire_req=format_http_request_bytes("POST", "/nausf-auth/v1/ue-authentications", d_auth, body_bytes),
                    name="POST ue-authentications",
                    src_ep=ep,
                    dst_ep=d_ep,
                )) if self.trace_callback else None
            )

            try:
                timeout_val = getattr(self, "sbi_real_timeout_s", 30.0)
                if timeout_val is None:
                    timeout_val = 30.0
                timeout_client = aiohttp.ClientTimeout(total=timeout_val)

                async def _do_post(c=conn, target_url=url, to=timeout_client):
                    async with aiohttp.ClientSession(connector=c) as session:
                        async with session.post(
                            f"{target_url}/nausf-auth/v1/ue-authentications",
                            json=req_body,
                            timeout=to,
                        ) as resp:
                            if resp.status == 201:
                                return await resp.json(), False
                            elif resp.status == 404:
                                return None, True
                            else:
                                logger.error(f"AMF: AUSF at {target_url} returned status {resp.status} on ue-authentications")
                                return None, False

                post_task = asyncio.create_task(_do_post())
                timer_handle = None
                if self.clock:
                    loop = asyncio.get_running_loop()

                    def _on_virtual_timeout():
                        if getattr(self.clock, "is_fallback_mode", lambda: False)():
                            return
                        loop.call_soon_threadsafe(post_task.cancel)

                    timer_handle = self.clock.call_at(
                        self.clock.now_ms() + 5000,
                        _on_virtual_timeout,
                    )

                try:
                    data, not_found = await post_task
                    if data:
                        auth_data = data
                        break
                    if not_found:
                        user_not_found = True
                        logger.warning("AMF: AUSF/UDM returned 404 USER_NOT_FOUND for subscriber")
                        break
                finally:
                    if timer_handle and self.clock:
                        try:
                            self.clock.cancel(timer_handle)
                        except Exception:
                            pass
            except asyncio.CancelledError:
                cur = asyncio.current_task()
                if cur and hasattr(cur, "cancelling") and cur.cancelling() > 0:
                    raise
                logger.warning(f"AMF: SBI request to {url} timed out in virtual time at {self.clock.now_ms() if self.clock else 0} ms")
                continue
            except Exception as e:
                logger.warning(f"AMF: Failed to contact AUSF at {url}: {e}")
                continue

        if user_not_found:
            # TS 24.501 §5.5.1.2.5: Unknown subscriber -> Registration Reject cause #3 (Illegal UE)
            # Sent as plaintext NAS within <= 5s virtual time without leaking SUPI
            ctx.state = "5GMM-DEREGISTERED"
            rej_nas = build_registration_reject(cause=3)
            if self.trace_callback:
                ev_rej = make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=self.clock.now_ms() if self.clock else 0,
                    src="AMF",
                    dst=f"UE#{ctx.amf_ue_ngap_id}",
                    iface="N1",
                    proto="nas-5gs",
                    name="Registration reject",
                    kind="msg",
                    raw_hex=rej_nas.hex(),
                    plain_hex=rej_nas.hex(),
                )
                self.trace_callback(ev_rej)
            res = send_nas_callback(rej_nas)
            if asyncio.iscoroutine(res):
                await res
            return False

        if auth_data is None:
            # TS 24.501 §9.11.3.2 / Review 35 §5.2: NF failure / timeout -> Registration Reject cause #111
            # "Protocol error, unspecified"
            logger.error("AMF: All AUSF instances unreachable or timed out; rejecting with cause #111")
            ctx.state = "5GMM-DEREGISTERED"
            rej_nas = build_registration_reject(cause=111)
            if self.trace_callback:
                ev_rej = make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=self.clock.now_ms() if self.clock else 0,
                    src="AMF",
                    dst=f"UE#{ctx.amf_ue_ngap_id}",
                    iface="N1",
                    proto="nas-5gs",
                    name="Registration reject",
                    kind="msg",
                    raw_hex=rej_nas.hex(),
                    plain_hex=rej_nas.hex(),
                )
                self.trace_callback(ev_rej)
            res = send_nas_callback(rej_nas)
            if asyncio.iscoroutine(res):
                await res
            return False

        v5g = auth_data.get("5gAuthData", {})
        rand_hex = v5g.get("rand")
        autn_hex = v5g.get("autn")
        hxres_hex = v5g.get("hxresStar")
        confirmation_url = auth_data.get("_links", {}).get("5g-aka", {}).get("href", "")

        ctx.rand = unhexlify(rand_hex)
        ctx.autn = unhexlify(autn_hex)
        ctx.hxres_star = unhexlify(hxres_hex)
        ctx.confirmation_url = confirmation_url
        ctx.ngksi = (ctx.ngksi + 1) % 7 if ctx.ngksi < 7 else 0

        # Build NAS Authentication Request (TS 24.501 §8.2.1)
        auth_req_nas = build_authentication_request(
            ngksi=ctx.ngksi,
            rand=ctx.rand,
            autn=ctx.autn,
            abba=b"\x00\x00",
        )

        ctx.send_nas_callback = send_nas_callback
        self._send_nas_callbacks[ctx.amf_ue_ngap_id] = send_nas_callback
        ctx.smc_pending = False
        ctx.last_smc_plain = None
        ctx.last_auth_request_nas = auth_req_nas

        # Start T3560 virtual timer
        if self.clock:
            self._start_t3560(ctx)

        # Send NAS
        res = send_nas_callback(auth_req_nas)
        if asyncio.iscoroutine(res):
            await res
        return True

    def _start_t3560(self, ctx: Optional[AmfUeContext] = None) -> None:
        if ctx is not None:
            self._cancel_t3560(ctx)
            if self.clock:
                now = self.clock.now_ms()
                ctx.t3560_deadline_ms = now + self.t3560_ms
                self._active_ue_auth[ctx.amf_ue_ngap_id] = ctx
                ctx.t3560_handle = self.clock.call_at(ctx.t3560_deadline_ms, self._on_t3560_expired)
                if self.trace_callback:
                    ev = make_trace_event(
                        run_id=self.run_id,
                        ts_sim_ms=now,
                        src="AMF",
                        dst=f"UE#{ctx.ran_ue_ngap_id}",
                        iface="N1",
                        name="T3560 started",
                        kind="timer",
                    )
                    self.trace_callback(ev)
        else:
            self._cancel_t3560()
            if self.clock:
                now = self.clock.now_ms()
                self._t3560_handle = self.clock.call_at(now + self.t3560_ms, self._on_t3560_expired)
                if self.trace_callback:
                    ev = make_trace_event(
                        run_id=self.run_id,
                        ts_sim_ms=now,
                        src="AMF",
                        dst="UE",
                        iface="N1",
                        name="T3560 started",
                        kind="timer",
                    )
                    self.trace_callback(ev)

    def _cancel_t3560(self, ctx: Optional[AmfUeContext] = None) -> None:
        if ctx is not None:
            if ctx.t3560_handle is not None and self.clock:
                try:
                    self.clock.cancel(ctx.t3560_handle)
                except Exception:
                    pass
                ctx.t3560_handle = None
            self._active_ue_auth.pop(ctx.amf_ue_ngap_id, None)
        else:
            if self._t3560_handle is not None and self.clock:
                try:
                    self.clock.cancel(self._t3560_handle)
                except Exception:
                    pass
                self._t3560_handle = None

    def _on_t3560_expired(self, ctx: Optional[AmfUeContext] = None) -> None:
        logger.warning("AMF: T3560 expired (6 s virtual time)")
        self._t3560_handle = None
        now = self.clock.now_ms() if self.clock else 0
        if ctx is not None:
            targets = [ctx]
        else:
            targets = [c for c in list(self._active_ue_auth.values()) if c.t3560_deadline_ms <= now]
        self.total_t3560_retransmissions += 1
        for target in targets:
            target.t3560_handle = None
            target.t3560_count += 1
            target.t3560_total_retransmissions = getattr(target, "t3560_total_retransmissions", 0) + 1
            if target.t3560_count < 5:
                if (
                    getattr(target, "smc_pending", False)
                    and target.last_smc_plain is not None
                    and target.pending_nas_sec_ctx is not None
                ):
                    smc_wire = target.pending_nas_sec_ctx.protect_nas_pdu(
                        plain_pdu=target.last_smc_plain,
                        sec_hdr_type=SEC_HDR_INTEGRITY_NEW_CTX,
                        direction=NAS_DIR_DOWNLINK,
                    )
                    target.last_smc_nas = smc_wire
                    target.last_auth_request_nas = smc_wire
                cb = getattr(target, "send_nas_callback", None) or self._send_nas_callbacks.get(target.amf_ue_ngap_id)
                if cb and target.last_auth_request_nas:
                    res = cb(target.last_auth_request_nas)
                    if asyncio.iscoroutine(res):
                        loop = getattr(self, "_loop", None)
                        if loop is not None and loop.is_running():
                            asyncio.run_coroutine_threadsafe(res, loop)
                        else:
                            try:
                                running_loop = asyncio.get_running_loop()
                                running_loop.create_task(res)
                            except RuntimeError:
                                logger.error("AMF: no running event loop for T3560 retransmission coroutine")
                                res.close()
                if self.clock:
                    target.t3560_deadline_ms = now + self.t3560_ms
                    target.t3560_handle = self.clock.call_at(target.t3560_deadline_ms, self._on_t3560_expired)
            else:
                logger.warning(f"AMF: T3560 expired 5th time for UE {target.supi or target.amf_ue_ngap_id}; aborting")
                target.t3560_aborted = True
                target.state = "5GMM-DEREGISTERED"
                target.smc_pending = False
                target.last_smc_plain = None
                if target.pending_nas_sec_ctx is not None:
                    target.pending_nas_sec_ctx.unlink_shared_context()
                target.pending_nas_sec_ctx = None
                if not target.nas_security_active or target.nas_sec_ctx is None:
                    target.k_nas_enc = None
                    target.k_nas_int = None
                else:
                    target.k_nas_enc = target.nas_sec_ctx.k_nas_enc
                    target.k_nas_int = target.nas_sec_ctx.k_nas_int
                    target.selected_ciph_algo = target.nas_sec_ctx.ciph_algo
                    target.selected_integ_algo = target.nas_sec_ctx.integ_algo
                target.state = "5GMM-DEREGISTERED"
                self._active_ue_auth.pop(target.amf_ue_ngap_id, None)
                if self.trace_callback:
                    ev = make_trace_event(
                        run_id=self.run_id,
                        ts_sim_ms=now,
                        src="AMF",
                        dst=f"UE#{target.ran_ue_ngap_id}",
                        iface="N1",
                        name="T3560 expired 5th time",
                        kind="timer",
                    )
                    self.trace_callback(ev)

    async def handle_authentication_response(
        self,
        ctx: AmfUeContext,
        nas_pdu: bytes,
        send_nas_callback: Optional[Callable[[bytes], Any]] = None,
    ) -> bool:
        """Process incoming NAS Authentication Response (TS 24.501 §8.2.2).
        
        1. Cancels T3560.
        2. Decodes RES*.
        3. Computes HRES* = SHA256(RAND || RES*)[-16:] and compares with HXRES*.
        4. Calls AUSF PUT 5g-aka-confirmation.
        5. Saves K_SEAF and derives K_AMF.
        """
        plain_pdu = self.unprotect_ul_nas(ctx, nas_pdu)
        if plain_pdu is None:
            return False

        self._cancel_t3560(ctx)

        resp_decoded = decode_authentication_response(plain_pdu)
        res_star = resp_decoded.get("res_star", b"")
        if len(res_star) != 16:
            logger.warning(f"AMF: Invalid RES* length in Auth Response: {len(res_star)}")
            return False
        if not ctx.rand or not ctx.hxres_star:
            logger.warning("AMF: Missing RAND or HXRES* in UE context for Auth Response")
            return False

        # Compute HRES*
        hres_star = hashlib.sha256(ctx.rand + res_star).digest()[-16:]
        if not hmac.compare_digest(hres_star, ctx.hxres_star):
            logger.warning("AMF: HRES* does not match HXRES*! Rejecting authentication")
            ctx.state = "5GMM-DEREGISTERED"
            cb = send_nas_callback or getattr(ctx, "send_nas_callback", None) or self._send_nas_callbacks.get(ctx.amf_ue_ngap_id)
            if cb:
                rej = build_authentication_reject()
                res = cb(rej)
                if asyncio.iscoroutine(res):
                    await res
            return False

        # Confirm with AUSF
        confirm_body = {"resStar": res_star.hex()}
        confirm_body_bytes = json.dumps(confirm_body).encode("utf-8")
        parsed_conf = urllib.parse.urlparse(self.ausf_url)
        c_host = parsed_conf.hostname or "127.0.0.8"
        c_port = parsed_conf.port or (443 if parsed_conf.scheme == "https" else 80)
        c_auth = f"{c_host}:{c_port}"
        c_ep = (c_host, c_port)

        conn = TracedConnector(
            local_addr=("127.0.0.5", 0),
            on_connect=(lambda ep, d_ep=c_ep, d_auth=c_auth: self._emit_trace(
                wire_req=format_http_request_bytes("PUT", ctx.confirmation_url, d_auth, confirm_body_bytes),
                name="PUT 5g-aka-confirmation",
                src_ep=ep,
                dst_ep=d_ep,
            )) if self.trace_callback else None
        )

        async with aiohttp.ClientSession(connector=conn) as session:
            url = f"{self.ausf_url}{ctx.confirmation_url}"
            async with session.put(url, json=confirm_body) as resp:
                if resp.status != 200:
                    logger.error(f"AMF: AUSF confirmation failed with status {resp.status}")
                    return False
                confirm_res = await resp.json()

        if confirm_res.get("authResult") != "AUTHENTICATION_SUCCESS":
            logger.warning(f"AMF: AUSF returned authResult: {confirm_res.get('authResult')}")
            return False

        ctx.supi = confirm_res.get("supi")
        ctx.k_seaf = unhexlify(confirm_res.get("kseaf", ""))
        ctx.k_amf = derive_k_amf(ctx.k_seaf, ctx.supi, abba=b"\x00\x00")
        ctx.sec_ctx_by_key.pop((ctx.ngksi & 0x07, ctx.k_amf), None)
        ctx.state = "5GMM-COMMON-PROCEDURE-INITIATED"
        ctx.resync_count = 0

        logger.info(f"AMF: 5G-AKA authentication SUCCESS for {ctx.supi}, derived K_SEAF and K_AMF")
        return True

    async def handle_authentication_failure(
        self,
        ctx: AmfUeContext,
        nas_pdu: bytes,
        send_nas_callback: Callable[[bytes], Any],
        mcc: str = "001",
        mnc: str = "01",
    ) -> Dict[str, Any]:
        """Process incoming NAS Authentication Failure (TS 24.501 §5.4.1.3.7).
        
        Handles:
        - Cause #20 (MAC failure):
            - If identified by 5G-GUTI: starts Identification (Identity Request SUCI).
            - If identified by SUCI: ends with Authentication Reject.
        - Cause #21 (Synch failure):
            - Extracts AUTS and RAND.
            - Calls AUSF with resynchronizationInfo -> UDM resynchronizes SQN.
            - Retries authentication procedure with new vector.
        """
        plain_pdu = self.unprotect_ul_nas(ctx, nas_pdu)
        if plain_pdu is None:
            return {"action": "DISCARDED", "cause": None}

        self._cancel_t3560(ctx)

        fail_dec = decode_authentication_failure(plain_pdu)
        cause = fail_dec.get("cause")
        auts = fail_dec.get("auts")

        if cause is None:
            logger.warning("AMF: Corrupted Authentication Failure (missing cause); rejecting")
            rej_nas = build_authentication_reject()
            ctx.state = "5GMM-DEREGISTERED"
            res = send_nas_callback(rej_nas)
            if asyncio.iscoroutine(res):
                await res
            return {"action": "AUTHENTICATION_REJECT", "cause": None}

        if cause == 20:  # MAC failure
            logger.warning(f"AMF: Received Authentication Failure cause #20 (MAC failure) for {ctx.supi or 'UE'}")
            if ctx.fiveg_guti is not None:
                # 5G-GUTI identified: run Identification procedure (§5.4.3)
                logger.info("AMF: UE identified by 5G-GUTI; sending Identity Request (SUCI)")
                id_req = build_identity_request(id_type=1)
                res = send_nas_callback(id_req)
                if asyncio.iscoroutine(res):
                    await res
                return {"action": "IDENTITY_REQUEST", "cause": 20}
            else:
                # SUCI identified: terminate with Authentication Reject
                logger.info("AMF: UE identified by SUCI; sending Authentication Reject")
                rej_nas = build_authentication_reject()
                ctx.state = "5GMM-DEREGISTERED"
                res = send_nas_callback(rej_nas)
                if asyncio.iscoroutine(res):
                    await res
                return {"action": "AUTHENTICATION_REJECT", "cause": 20}

        elif cause == 21:  # Synch failure
            logger.warning(f"AMF: Received Authentication Failure cause #21 (Synch failure) for {ctx.supi or 'UE'}")
            ctx.resync_count += 1
            if ctx.resync_count > 2:
                logger.warning(f"AMF: Exceeded max consecutive synch failures ({ctx.resync_count}); sending Authentication Reject")
                ctx.state = "5GMM-DEREGISTERED"
                return {"action": "AUTHENTICATION_REJECT", "cause": 21}

            if not auts or len(auts) != 14 or not ctx.rand:
                logger.error("AMF: Missing or invalid AUTS/RAND for synch failure")
                rej_nas = build_authentication_reject()
                ctx.state = "5GMM-DEREGISTERED"
                res = send_nas_callback(rej_nas)
                if asyncio.iscoroutine(res):
                    await res
                return {"action": "AUTHENTICATION_REJECT", "cause": 21}

            # Resynchronization with AUSF / UDM
            resync_info = {
                "rand": ctx.rand.hex(),
                "auts": auts.hex(),
            }
            logger.info("AMF: Resynchronizing SQN with AUSF/UDM")
            success = await self.initiate_aka(
                ctx=ctx,
                send_nas_callback=send_nas_callback,
                mcc=mcc,
                mnc=mnc,
                resync_info=resync_info,
            )
            return {"action": "RESYNCH_INITIATED", "success": success}

        # Unknown cause
        rej_nas = build_authentication_reject()
        ctx.state = "5GMM-DEREGISTERED"
        res = send_nas_callback(rej_nas)
        if asyncio.iscoroutine(res):
            await res
        return {"action": "AUTHENTICATION_REJECT", "cause": cause}

    async def initiate_smc(
        self,
        ctx: AmfUeContext,
        send_nas_callback: Optional[Callable[[bytes], Any]] = None,
        ciph_algo: Optional[int] = None,
        integ_algo: Optional[int] = None,
        imeisv_req: int = 1,
        rinmr: int = 1,
        replayed_ue_sec_cap_override: Optional[Any] = None,
    ) -> bytes:
        """Initiate 5GMM NAS Security Mode Command procedure (Task T2.3, TS 24.501 §5.4.2.2).

        1. Derives K_NASenc and K_NASint from K_AMF in a new candidate NasSecurityContext.
        2. Builds inner plain Security Mode Command (0x5D) with selected algorithms, ngKSI,
           replayed UE security capabilities, IMEISV request=1, and RINMR=1.
        3. Wraps SMC in security header type 3 (integrity protected with new context, not ciphered).
        4. Starts T3560 virtual timer (6 s, up to 4 retransmissions).
        5. Sends wrapped SMC via send_nas_callback.
        """
        if self._loop is None:
            try:
                self._loop = asyncio.get_running_loop()
            except RuntimeError:
                pass

        if ctx.k_amf is None:
            if ctx.k_seaf is None:
                raise ValueError("Cannot initiate SMC without K_AMF or K_SEAF")
            if not ctx.supi:
                raise ValueError("Cannot derive K_AMF without SUPI")
            ctx.k_amf = derive_k_amf(ctx.k_seaf, ctx.supi, abba=ctx.abba)

        sel_ciph = ciph_algo if ciph_algo is not None else self.ciph_algo
        sel_integ = integ_algo if integ_algo is not None else self.integ_algo
        if sel_integ == NAS_ALG_NIA0:
            raise NasSecurityError(
                "5G-IA0 (null integrity) is forbidden for non-emergency NAS security",
                reason="UNSUPPORTED_ALGORITHM",
                cause=24,
            )

        ngksi = ctx.ngksi if 0 <= ctx.ngksi < 7 else 0
        ctx.ngksi = ngksi
        if ctx.nas_sec_ctx is None:
            ctx.selected_ciph_algo = sel_ciph
            ctx.selected_integ_algo = sel_integ

        ctx_key = (ngksi & 0x07, ctx.k_amf)
        existing_ctx = ctx.sec_ctx_by_key.get(ctx_key)
        if existing_ctx is None and ctx.nas_sec_ctx is not None:
            if ctx.nas_sec_ctx.ngksi == (ngksi & 0x07) and ctx.nas_sec_ctx.k_amf == ctx.k_amf:
                existing_ctx = ctx.nas_sec_ctx

        if existing_ctx is not None:
            pending_ctx = existing_ctx.create_pending_context(
                ciph_algo=sel_ciph,
                integ_algo=sel_integ,
                allow_nea0=self.allow_nea0,
            )
        else:
            pending_ctx = NasSecurityContext(
                k_amf=ctx.k_amf,
                ciph_algo=sel_ciph,
                integ_algo=sel_integ,
                ngksi=ngksi,
                abba=ctx.abba,
                allow_nea0=self.allow_nea0,
            )
            ctx.sec_ctx_by_key[ctx_key] = pending_ctx
        ctx.pending_nas_sec_ctx = pending_ctx
        if ctx.nas_sec_ctx is None:
            ctx.k_nas_enc = pending_ctx.k_nas_enc
            ctx.k_nas_int = pending_ctx.k_nas_int

        replayed_cap = (
            replayed_ue_sec_cap_override
            if replayed_ue_sec_cap_override is not None
            else (ctx.security_capabilities or None)
        )
        smc_plain = build_security_mode_command(
            ngksi=ngksi,
            ciph_algo=sel_ciph,
            integ_algo=sel_integ,
            replayed_ue_sec_cap=replayed_cap,
            imeisv_req=imeisv_req,
            rinmr=rinmr,
        )
        smc_wire = pending_ctx.protect_nas_pdu(
            plain_pdu=smc_plain,
            sec_hdr_type=SEC_HDR_INTEGRITY_NEW_CTX,
            direction=NAS_DIR_DOWNLINK,
        )

        if send_nas_callback is not None:
            ctx.send_nas_callback = send_nas_callback
            self._send_nas_callbacks[ctx.amf_ue_ngap_id] = send_nas_callback

        ctx.last_smc_plain = smc_plain
        ctx.smc_pending = True
        ctx.last_smc_nas = smc_wire
        ctx.last_auth_request_nas = smc_wire
        ctx.t3560_count = 0

        if self.clock:
            self._start_t3560(ctx)

        cb = send_nas_callback or getattr(ctx, "send_nas_callback", None) or self._send_nas_callbacks.get(ctx.amf_ue_ngap_id)
        if cb:
            res = cb(smc_wire)
            if asyncio.iscoroutine(res):
                await res
        return smc_wire

    async def handle_security_mode_complete(
        self,
        ctx: AmfUeContext,
        nas_pdu: bytes,
    ) -> bool:
        """Process incoming NAS Security Mode Complete (0x5E, TS 24.501 §5.4.2.4).

        1. Verifies security header type 4, MAC (hmac.compare_digest), and anti-replay.
        2. Decrypts inner Security Mode Complete using 128-NEA2.
        3. Cancels T3560.
        4. Activates the new NAS security context on AMF.
        5. Extracts IMEISV and full Registration Request from NAS message container (if RINMR=1).
        """
        sec_ctx = ctx.pending_nas_sec_ctx or ctx.nas_sec_ctx
        if sec_ctx is None:
            logger.warning("AMF: Received Security Mode Complete without pending/active security context; discarding")
            return False

        try:
            plain_pdu, rx_count, _ = sec_ctx.unprotect_nas_pdu(
                protected_pdu=nas_pdu,
                direction=NAS_DIR_UPLINK,
                expected_sec_hdr=SEC_HDR_INTEGRITY_CIPHERED_NEW_CTX,
            )
            decoded = decode_security_mode_complete(plain_pdu)
        except Exception as e:
            logger.warning(f"AMF: Failed to verify or decode Security Mode Complete: {e}; discarding")
            return False

        ctx.last_rx_ul_count = rx_count
        self._cancel_t3560(ctx)
        ctx.smc_pending = False
        ctx.last_smc_plain = None
        if ctx.pending_nas_sec_ctx is not None:
            ctx.pending_nas_sec_ctx.unlink_shared_context()
        ctx.nas_sec_ctx = sec_ctx
        ctx.sec_ctx_by_key[(sec_ctx.ngksi & 0x07, sec_ctx.k_amf)] = sec_ctx
        ctx.pending_nas_sec_ctx = None
        ctx.nas_security_active = True
        ctx.k_nas_enc = sec_ctx.k_nas_enc
        ctx.k_nas_int = sec_ctx.k_nas_int
        ctx.selected_ciph_algo = sec_ctx.ciph_algo
        ctx.selected_integ_algo = sec_ctx.integ_algo

        if decoded.get("imeisv"):
            ctx.imeisv = decoded["imeisv"]
        if decoded.get("nas_container"):
            ctx.reg_request_raw = decoded["nas_container"]

        logger.info(
            "AMF: NAS Security Mode Complete verified for %s (IMEISV=%s)",
            ctx.supi or ctx.amf_ue_ngap_id,
            ctx.imeisv,
        )
        return True

    def _apply_verified_security_mode_reject(
        self,
        ctx: AmfUeContext,
        plain_pdu: bytes,
    ) -> Dict[str, Any]:
        """Decode and apply an already-unprotected Security Mode Reject PDU."""
        try:
            decoded = decode_security_mode_reject(plain_pdu)
        except Exception as e:
            logger.warning(f"AMF: Failed to decode Security Mode Reject: {e}; discarding")
            return {"status": "DISCARDED", "cause": None}

        self._cancel_t3560(ctx)
        ctx.smc_pending = False
        ctx.last_smc_plain = None
        cause = decoded.get("cause", 24)
        ctx.smc_reject_cause = cause
        if ctx.pending_nas_sec_ctx is not None:
            ctx.pending_nas_sec_ctx.unlink_shared_context()
        ctx.pending_nas_sec_ctx = None
        if not ctx.nas_security_active or ctx.nas_sec_ctx is None:
            ctx.k_nas_enc = None
            ctx.k_nas_int = None
        else:
            ctx.k_nas_enc = ctx.nas_sec_ctx.k_nas_enc
            ctx.k_nas_int = ctx.nas_sec_ctx.k_nas_int
            ctx.selected_ciph_algo = ctx.nas_sec_ctx.ciph_algo
            ctx.selected_integ_algo = ctx.nas_sec_ctx.integ_algo

        logger.warning(f"AMF: UE rejected NAS Security Mode Command with cause #{cause}")
        return {"status": "REJECTED", "cause": cause}

    async def handle_security_mode_reject(
        self,
        ctx: AmfUeContext,
        nas_pdu: bytes,
    ) -> Dict[str, Any]:
        """Process incoming NAS Security Mode Reject (0x5F, TS 24.501 §5.4.2.5 / TS 33.501 §6.7.2).

        - If an old NAS security context was active, verifies protection using the old context.
        - If no prior NAS security context existed (initial registration), accepts plain Reject.
        - Stops T3560, discards pending security context, and keeps old context (if any).
        """
        if not nas_pdu or len(nas_pdu) < 4 or nas_pdu[0] != 0x7E:
            logger.warning("AMF: Malformed Security Mode Reject PDU; discarding")
            return {"status": "DISCARDED", "cause": None}

        plain_pdu = self.unprotect_ul_nas(ctx, nas_pdu)
        if plain_pdu is None:
            return {"status": "DISCARDED", "cause": None}

        return self._apply_verified_security_mode_reject(ctx, plain_pdu)

    def protect_dl_nas(
        self,
        ctx: AmfUeContext,
        plain_pdu: bytes,
        sec_hdr_type: int = SEC_HDR_INTEGRITY_CIPHERED,
    ) -> bytes:
        """Protect an outgoing DL NAS PDU using the active NAS security context (header type 2)."""
        if not ctx.nas_security_active or ctx.nas_sec_ctx is None:
            raise ValueError("NAS security context is not active for UE")
        return ctx.nas_sec_ctx.protect_nas_pdu(
            plain_pdu=plain_pdu,
            sec_hdr_type=sec_hdr_type,
            direction=NAS_DIR_DOWNLINK,
        )

    def unprotect_ul_nas(
        self,
        ctx: AmfUeContext,
        nas_pdu: bytes,
    ) -> Optional[bytes]:
        """Verify and decrypt an incoming UL NAS PDU.

        Returns inner plain NAS bytes on success, or None (with WARNING) on MAC failure,
        replay, or disallowed plain NAS message.
        """
        if not nas_pdu or len(nas_pdu) < 3 or nas_pdu[0] != 0x7E:
            logger.warning("AMF: Malformed UL NAS PDU; discarding")
            return None

        sec_hdr = nas_pdu[1] & 0x0F
        if sec_hdr == 0:
            msg_type = nas_pdu[2]
            if not is_plain_nas_allowed(
                msg_type=msg_type,
                direction=NAS_DIR_UPLINK,
                security_active=ctx.nas_security_active,
            ):
                logger.warning(
                    "AMF: Discarding unprotected UL NAS message 0x%02x (security_active=%s)",
                    msg_type,
                    ctx.nas_security_active,
                )
                return None
            return nas_pdu

        if sec_hdr not in (SEC_HDR_INTEGRITY, SEC_HDR_INTEGRITY_CIPHERED):
            logger.warning("AMF: Unexpected security header %d in unprotect_ul_nas; discarding", sec_hdr)
            return None

        if not ctx.nas_security_active or ctx.nas_sec_ctx is None:
            logger.warning("AMF: Discarding protected UL NAS message when NAS security is not active")
            return None

        try:
            plain_pdu, rx_cnt, _ = ctx.nas_sec_ctx.unprotect_nas_pdu(
                protected_pdu=nas_pdu,
                direction=NAS_DIR_UPLINK,
            )
            ctx.last_rx_ul_count = rx_cnt
            return plain_pdu
        except NasSecurityError as e:
            logger.warning(f"AMF: Discarding UL NAS PDU due to security error ({e.reason}): {e}")
            return None


    async def send_registration_reject(
        self,
        ctx: AmfUeContext,
        cause: int,
        send_nas_callback: Callable[[bytes], Any],
    ) -> bytes:
        """Explicitly send 5GMM Registration Reject with specified cause (Task T6.1b)."""
        ctx.state = "5GMM-DEREGISTERED"
        rej_nas = build_registration_reject(cause=cause)
        if self.trace_callback:
            ev_rej = make_trace_event(
                run_id=self.run_id,
                ts_sim_ms=self.clock.now_ms() if self.clock else 0,
                src="AMF",
                dst=f"UE#{ctx.amf_ue_ngap_id}",
                iface="N1",
                proto="nas-5gs",
                name="Registration reject",
                kind="msg",
                raw_hex=rej_nas.hex(),
                plain_hex=rej_nas.hex(),
            )
            self.trace_callback(ev_rej)
        res = send_nas_callback(rej_nas)
        if asyncio.iscoroutine(res):
            await res
        return rej_nas
