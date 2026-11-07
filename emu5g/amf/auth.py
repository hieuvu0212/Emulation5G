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
    decode_authentication_failure,
    decode_authentication_response,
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
        t3560_ms: int = 6000,  # 6 s virtual time per TS 24.501 §10.2
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        self.clock = clock
        self.run_id = run_id or str(uuid.uuid4())
        self.ausf_url = ausf_url
        self.t3560_ms = t3560_ms
        self.trace_callback = trace_callback
        self._t3560_handle: Optional[Any] = None
        self._active_ue_auth: Dict[int, AmfUeContext] = {}
        self._send_nas_callbacks: Dict[int, Callable[[bytes], Any]] = {}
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
        suci_str = suci_or_supi_override
        if not suci_str:
            if ctx.suci:
                suci_str = suci_to_nai(ctx.suci)
            elif ctx.supi:
                suci_str = ctx.supi
            else:
                suci_str = "imsi-001010000000001"

        req_body: Dict[str, Any] = {
            "supiOrSuci": suci_str,
            "servingNetworkName": snn,
        }
        if resync_info:
            req_body["resynchronizationInfo"] = resync_info

        body_bytes = json.dumps(req_body).encode("utf-8")
        conn = TracedConnector(
            local_addr=("127.0.0.5", 0),
            on_connect=lambda ep: self._emit_trace(
                wire_req=format_http_request_bytes("POST", "/nausf-auth/v1/ue-authentications", "127.0.0.8:80", body_bytes),
                name="POST ue-authentications",
                src_ep=ep,
                dst_ep=("127.0.0.8", 80),
            ) if self.trace_callback else None
        )

        async with aiohttp.ClientSession(connector=conn) as session:
            async with session.post(f"{self.ausf_url}/nausf-auth/v1/ue-authentications", json=req_body) as resp:
                if resp.status != 201:
                    logger.error(f"AMF: AUSF returned status {resp.status} on ue-authentications")
                    return False
                auth_data = await resp.json()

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
        for target in targets:
            target.t3560_handle = None
            target.t3560_count += 1
            if target.t3560_count < 5:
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
        self._cancel_t3560(ctx)

        resp_decoded = decode_authentication_response(nas_pdu)
        res_star = resp_decoded.get("res_star", b"")
        if len(res_star) != 16:
            logger.warning(f"AMF: Invalid RES* length in Auth Response: {len(res_star)}")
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
        conn = TracedConnector(
            local_addr=("127.0.0.5", 0),
            on_connect=lambda ep: self._emit_trace(
                wire_req=format_http_request_bytes("PUT", ctx.confirmation_url, "127.0.0.8:80", confirm_body_bytes),
                name="PUT 5g-aka-confirmation",
                src_ep=ep,
                dst_ep=("127.0.0.8", 80),
            ) if self.trace_callback else None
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
        self._cancel_t3560(ctx)

        fail_dec = decode_authentication_failure(nas_pdu)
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
