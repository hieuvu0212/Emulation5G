"""SMF SBI HTTP Server implementing Nsmf_PDUSession (3GPP TS 29.502 / TS 23.502).

Manages PDU Session contexts:
- POST /nsmf-pdusession/v1/sm-contexts: PDU Session Establishment
- POST /nsmf-pdusession/v1/sm-contexts/{ref}/modify: PDU Session Modification (gNB DL TEID update)
- POST /nsmf-pdusession/v1/sm-contexts/{ref}/release: PDU Session Release
"""

import asyncio
import json
import logging
from typing import Any, Callable, Dict, Optional, Set, Tuple
import uuid

import aiohttp
from aiohttp import web

from emu5g.common.multipart import build_multipart_related, parse_multipart_related
from emu5g.common.sbi import make_problem_details
from emu5g.common.trace import make_trace_event
from emu5g.nas.fgsm import (
    CAUSE_INSUFFICIENT_RESOURCES,
    CAUSE_INVALID_PDU_SESSION_IDENTITY,
    CAUSE_MISSING_OR_UNKNOWN_DNN,
    CAUSE_REGULAR_DEACTIVATION,
    build_pdu_session_establishment_accept,
    build_pdu_session_establishment_reject,
    build_pdu_session_modification_command,
    build_pdu_session_release_command,
    build_pdu_session_release_reject,
    decode_pdu_session_establishment_request,
)
from emu5g.ngap.codec import (
    decode_pdu_session_resource_modify_response_transfer,
    decode_pdu_session_resource_setup_response_transfer,
    encode_pdu_session_resource_modify_request_transfer,
    encode_pdu_session_resource_release_command_transfer,
    encode_pdu_session_resource_setup_request_transfer,
)
from emu5g.pcf.policy import make_sm_policy_decision
from emu5g.smf.ip_pool import IpPool
from emu5g.smf.n4 import SmfN4Client
from emu5g.smf.session import SmSessionContext

logger = logging.getLogger(__name__)

SMF_DEFAULT_IP = "127.0.0.4"
SMF_DEFAULT_PORT = 80
MAX_MULTIPART_PARTS = 5
MAX_PART_SIZE = 1024 * 1024  # 1 MiB


class SmfServer:
    """SMF SBI HTTP Server implementing Nsmf_PDUSession services."""

    def __init__(
        self,
        host: str = SMF_DEFAULT_IP,
        port: int = SMF_DEFAULT_PORT,
        ip_pool: Optional[IpPool] = None,
        n4_client: Optional[SmfN4Client] = None,
        amf_url: str = "http://127.0.0.5:80",
        pcf_url: Optional[str] = None,
        clock: Optional[Any] = None,
        run_id: Optional[str] = None,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        assoc_wait_timeout_s: float = 5.0,
    ) -> None:
        self.host = host
        self.port = port
        self.url: str = f"http://{host}:{port}"
        self.ip_pool = ip_pool or IpPool()
        self.n4_client = n4_client
        if self.n4_client is not None:
            self.n4_client.session_report_callback = self._handle_session_report
            if self.n4_client.trace_callback is None and trace_callback is not None:
                self.n4_client.trace_callback = trace_callback
        self.amf_url = amf_url
        self.pcf_url = pcf_url
        self.clock = clock
        self.run_id = run_id or str(uuid.uuid4())
        self.trace_callback = trace_callback

        self.allowed_dnns: Set[str] = {"internet", "ims"}
        self.supported_s_nssais: Set[int] = {1}
        self.sessions: Dict[str, SmSessionContext] = {}

        self.t3591_timers: Dict[Tuple[str, int], Any] = {}
        self.t3592_timers: Dict[Tuple[str, int], Any] = {}
        self.t3592_retrans_count: Dict[Tuple[str, int], int] = {}

        self.app = web.Application()
        self.runner: Optional[web.AppRunner] = None
        self.site: Optional[web.TCPSite] = None
        self._http_client: Optional[aiohttp.ClientSession] = None
        self.assoc_wait_timeout_s = assoc_wait_timeout_s
        self._running = False
        self._assoc_task: Optional[asyncio.Task[Any]] = None
        self._associated_event = asyncio.Event()
        if self.n4_client is not None and getattr(self.n4_client, "associated", False):
            self._associated_event.set()

        self.app.router.add_post("/nsmf-pdusession/v1/sm-contexts", self._handle_create_sm_context)
        self.app.router.add_post("/nsmf-pdusession/v1/sm-contexts/{sm_context_ref}/modify", self._handle_modify_sm_context)
        self.app.router.add_post("/nsmf-pdusession/v1/sm-contexts/{sm_context_ref}/release", self._handle_release_sm_context)
        self.app.router.add_post("/nsmf-pdusession/v1/sm-contexts/{sm_context_ref}/sm-policy-notify", self._handle_sm_policy_notify)

    def find_session(self, supi: str, pdu_session_id: int) -> Optional[SmSessionContext]:
        """Find session context matching supi and pdu_session_id."""
        for s in self.sessions.values():
            if getattr(s, "supi", None) == supi and getattr(s, "pdu_session_id", None) == pdu_session_id:
                return s
        return None

    async def initiate_modification(
        self,
        supi: str,
        pdu_session_id: int,
        dl_mbps: int = 200,
        ul_mbps: int = 100,
        qfi: int = 1,
        five_qi: int = 9,
        rule_id: Optional[int] = None,
        delete_rule: bool = False,
        gbr_kbps: Optional[int] = None,
    ) -> bool:
        """SMF-initiated PDU Session Modification (TS 23.502 ?4.3.3.2)."""
        session = self.find_session(supi, pdu_session_id)
        if not session:
            logger.warning("SMF: Cannot modify non-existent session SUPI=%s, PDU_ID=%d", supi, pdu_session_id)
            return False

        session.pending_dl_mbps = dl_mbps
        session.pending_ul_mbps = ul_mbps

        session.pending_dedicated_flow = bool(delete_rule or five_qi == 1 or qfi >= 2)
        session.qfi = 1 if delete_rule else qfi
        session.five_qi = 9 if delete_rule else five_qi
        if self.n4_client and session.cp_seid and session.up_seid:
            try:
                if delete_rule:
                    await self.n4_client.remove_qos_flow_rules(
                        cp_seid=session.cp_seid,
                        up_seid=session.up_seid,
                        qer_ids=[qfi],
                    )
                elif five_qi == 1 or qfi >= 2:
                    gbr_val = (gbr_kbps or 64) * 1000
                    await self.n4_client.add_qos_flow_rules(
                        cp_seid=session.cp_seid,
                        up_seid=session.up_seid,
                        qfi=qfi,
                        qer_id=qfi,
                        gbr_bps=(gbr_val, gbr_val),
                        gnb_teid_dl=session.gnb_teid_dl,
                        gnb_ip=session.gnb_ip,
                        ue_ip=session.ue_ip,
                        upf_teid_ul=session.upf_teid_ul,
                        upf_ip=session.upf_ip,
                    )
                else:
                    await self.n4_client.modify_session_qer(
                        cp_seid=session.cp_seid,
                        up_seid=session.up_seid,
                        dl_mbps=dl_mbps,
                        ul_mbps=ul_mbps,
                    )
            except Exception as e:
                logger.warning("SMF failed PFCP modification on initiate_modification: %s", e)

        mod_cmd = build_pdu_session_modification_command(
            pdu_session_id=pdu_session_id,
            pti=1,
            dl_mbps=dl_mbps,
            ul_mbps=ul_mbps,
            qfi=qfi,
            five_qi=five_qi,
            rule_id=rule_id,
            delete_rule=delete_rule,
            gbr_kbps=gbr_kbps,
        )

        if delete_rule:
            n2_transfer = encode_pdu_session_resource_modify_request_transfer(
                dl_mbps=dl_mbps,
                ul_mbps=ul_mbps,
                release_flows=[{"qfi": qfi, "cause": ("nas", "normal-release")}],
            )
        else:
            flow_spec: Dict[str, Any] = {"qfi": qfi, "five_qi": five_qi}
            if five_qi == 1 or gbr_kbps is not None:
                gbr_val = (gbr_kbps or 64) * 1000
                flow_spec["gbr_dl_bps"] = gbr_val
                flow_spec["gbr_ul_bps"] = gbr_val
            n2_transfer = encode_pdu_session_resource_modify_request_transfer(
                dl_mbps=dl_mbps,
                ul_mbps=ul_mbps,
                add_or_modify_flows=[flow_spec],
            )

        def _on_t3591_timeout():
            logger.warning("SMF: T3591 expired for SUPI=%s, PDU_ID=%d", supi, pdu_session_id)

        if self.clock and hasattr(self.clock, "call_at"):
            self.t3591_timers[(supi, pdu_session_id)] = self.clock.call_at(
                self._now_ms() + 5000, _on_t3591_timeout
            )

        return await self._send_n1_n2_transfer(
            supi=supi,
            pdu_session_id=pdu_session_id,
            n1_msg=mod_cmd,
            n2_transfer=n2_transfer,
        )

    async def handle_pdu_session_modification_complete(
        self,
        supi: str,
        pdu_session_id: int,
    ) -> bool:
        """Handle PDU Session Modification Complete from UE, update UPF QER."""
        timer = self.t3591_timers.pop((supi, pdu_session_id), None)
        if timer and hasattr(timer, "cancel"):
            timer.cancel()

        session = self.find_session(supi, pdu_session_id)
        if not session:
            return False

        if hasattr(session, "pending_dl_mbps"):
            session.dl_mbps = session.pending_dl_mbps
            session.ul_mbps = session.pending_ul_mbps

        if self.n4_client and session.cp_seid and session.up_seid and not getattr(session, 'pending_dedicated_flow', False):
            try:
                await self.n4_client.modify_session_qer(
                    cp_seid=session.cp_seid,
                    up_seid=session.up_seid,
                    dl_mbps=session.dl_mbps,
                    ul_mbps=session.ul_mbps,
                )
            except Exception as e:
                logger.warning("SMF failed to update UPF QER on modification: %s", e)

        session.state = "ACTIVE"
        logger.info("SMF: PDU Session modified successfully for SUPI=%s, PDU_ID=%d", supi, pdu_session_id)
        return True

    async def handle_ue_pdu_session_release_request(
        self,
        supi: str,
        pdu_session_id: int,
        cause: int = CAUSE_REGULAR_DEACTIVATION,
    ) -> bool:
        """Handle UE-initiated PDU Session Release (TS 23.502 §4.3.4.2)."""
        session = self.find_session(supi, pdu_session_id)
        if not session or getattr(session, "supi", None) != supi:
            logger.warning("SMF: Release requested for unknown PDU Session ID %d -> Reject #43", pdu_session_id)
            rej_nas = build_pdu_session_release_reject(
                pdu_session_id=pdu_session_id,
                pti=1,
                cause=CAUSE_INVALID_PDU_SESSION_IDENTITY,
            )
            await self._send_n1_n2_transfer(
                supi=supi,
                pdu_session_id=pdu_session_id,
                n1_msg=rej_nas,
                n2_transfer=None,
            )
            return False

        # Step 1: PFCP Session Deletion on UPF (TS 23.502 §4.3.4.2 step 3)
        if self.n4_client and session.cp_seid and session.up_seid:
            try:
                await self.n4_client.delete_session(session.cp_seid, session.up_seid)
            except Exception as e:
                logger.warning("SMF failed to delete PFCP session on UPF: %s", e)

        # Step 2: N1 Release Command + N2 PDUSessionResourceReleaseCommandTransfer (TS 23.502 §4.3.4.2 step 4)
        rel_cmd = build_pdu_session_release_command(
            pdu_session_id=pdu_session_id,
            pti=1,
            cause=cause,
        )
        n2_transfer = encode_pdu_session_resource_release_command_transfer()

        # Step 3: Start T3592 (5000 ms) with up to 4 retransmissions (TS 24.501 §10.3)
        self.t3592_retrans_count[(supi, pdu_session_id)] = 0

        async def _retrans_t3592():
            count = self.t3592_retrans_count.get((supi, pdu_session_id), 0)
            if count < 4:
                self.t3592_retrans_count[(supi, pdu_session_id)] = count + 1
                logger.info("SMF: Retransmitting Release Command (attempt %d/4)", count + 1)
                if self.clock and hasattr(self.clock, "call_at"):
                    self.t3592_timers[(supi, pdu_session_id)] = self.clock.call_at(
                        self._now_ms() + 5000, lambda: asyncio.create_task(_retrans_t3592())
                    )
                await self._send_n1_n2_transfer(supi, pdu_session_id, rel_cmd, n2_transfer)
            else:
                logger.warning("SMF: T3592 expired 4 times, releasing locally")
                self.handle_pdu_session_release_complete(supi, pdu_session_id)

        if self.clock and hasattr(self.clock, "call_at"):
            self.t3592_timers[(supi, pdu_session_id)] = self.clock.call_at(
                self._now_ms() + 5000, lambda: asyncio.create_task(_retrans_t3592())
            )

        await self._send_n1_n2_transfer(
            supi=supi,
            pdu_session_id=pdu_session_id,
            n1_msg=rel_cmd,
            n2_transfer=n2_transfer,
        )
        return True

    def handle_pdu_session_release_complete(
        self,
        supi: str,
        pdu_session_id: int,
    ) -> bool:
        """Handle PDU Session Release Complete from UE, release IP and remove context."""
        timer = self.t3592_timers.pop((supi, pdu_session_id), None)
        if timer and hasattr(timer, "cancel"):
            timer.cancel()
        self.t3592_retrans_count.pop((supi, pdu_session_id), None)

        session = self.find_session(supi, pdu_session_id)
        if not session:
            return False

        # Release IP back to pool
        if session.ue_ip:
            self.ip_pool.release(session.ue_ip)

        session.state = "RELEASED"
        # Remove from active sessions
        for ref, s in list(self.sessions.items()):
            if s is session:
                del self.sessions[ref]

        logger.info("SMF: PDU Session released completely for SUPI=%s, PDU_ID=%d", supi, pdu_session_id)
        return True

    async def _get_http_client(self) -> aiohttp.ClientSession:
        if self._http_client is None or self._http_client.closed:
            self._http_client = aiohttp.ClientSession(connector=aiohttp.TCPConnector(force_close=True))
        return self._http_client

    def _now_ms(self) -> int:
        if self.clock:
            return self.clock.now_ms()
        import time
        return int(time.time() * 1000)

    def _emit_trace(self, name: str, raw_bytes: bytes, dst: str, proto: str = "http") -> None:
        if not self.trace_callback:
            return
        ev = make_trace_event(
            run_id=self.run_id,
            ts_sim_ms=self._now_ms(),
            src="SMF",
            dst=dst,
            kind="msg",
            name=name,
            proto=proto,
            iface="SBI",
            raw_hex=raw_bytes.hex(),
            plain_hex=raw_bytes.hex(),
        )
        try:
            self.trace_callback(ev)
        except Exception as exc:
            logger.warning("SMF trace error: %s", exc)

    async def _send_n1_n2_transfer(
        self,
        supi: str,
        pdu_session_id: int,
        n1_msg: bytes,
        n2_transfer: Optional[bytes] = None,
    ) -> bool:
        """Forward N1/N2 message transfer to AMF via Namf_Communication HTTP SBI (TS 29.518 ?5.2.2.3)."""
        req_json: Dict[str, Any] = {
            "pduSessionId": pdu_session_id,
            "n1MessageContainer": {
                "n1MessageClass": "SM",
                "n1MessageContent": {"contentId": "n1msg"},
            },
        }
        sm_type = n1_msg[3] if len(n1_msg) >= 4 else 0
        ngap_type = "PDU_RES_MOD_REQ" if sm_type == 0xCB else ("PDU_RES_REL_CMD" if sm_type == 0xD3 else "PDU_RES_SETUP_REQ")
        if n2_transfer is not None:
            req_json["n2InfoContainer"] = {
                "n2InformationClass": "SM",
                "smInfo": {
                    "pduSessionId": pdu_session_id,
                    "n2InfoContent": {
                        "ngapIeType": ngap_type,
                        "ngapData": {"contentId": "n2msg"},
                    },
                },
            }

        parts = [
            {"content_type": "application/json", "headers": {"Content-ID": "json"}, "body": json.dumps(req_json).encode("utf-8")},
            {"content_type": "application/vnd.3gpp.5gnas", "headers": {"Content-ID": "n1msg"}, "body": n1_msg},
        ]
        if n2_transfer is not None:
            parts.append(
                {"content_type": "application/vnd.3gpp.ngap", "headers": {"Content-ID": "n2msg"}, "body": n2_transfer}
            )

        body, content_type_hdr = build_multipart_related(parts)
        url = f"{self.amf_url}/namf-comm/v1/ue-contexts/{supi}/n1-n2-messages"
        headers = {"Content-Type": content_type_hdr}

        try:
            client = await self._get_http_client()
            async with client.post(url, data=body, headers=headers, timeout=aiohttp.ClientTimeout(total=5.0)) as resp:
                return resp.status in (200, 202, 204)
        except Exception as e:
            logger.warning(f"SMF failed to call AMF N1N2MessageTransfer at {url}: {e}")
            return False

    async def _handle_create_sm_context(self, request: web.Request) -> web.Response:
        """Handle POST /nsmf-pdusession/v1/sm-contexts per TS 29.502 §5.2.2.2."""
        content_type = request.headers.get("Content-Type", "")
        raw_body = await request.read()

        if "multipart/related" not in content_type:
            prob = make_problem_details(400, "INVALID_CONTENT_TYPE", "Expected multipart/related")
            return web.json_response(prob, status=400)

        try:
            parts = parse_multipart_related(content_type, raw_body)
        except Exception as e:
            prob = make_problem_details(400, "MALFORMED_MULTIPART", str(e))
            return web.json_response(prob, status=400)

        if len(parts) > MAX_MULTIPART_PARTS:
            prob = make_problem_details(400, "TOO_MANY_PARTS", f"Exceeds max parts {MAX_MULTIPART_PARTS}")
            return web.json_response(prob, status=400)

        for p in parts:
            if len(p["body"]) > MAX_PART_SIZE:
                prob = make_problem_details(400, "PART_TOO_LARGE", f"Part size {len(p['body'])} exceeds {MAX_PART_SIZE}")
                return web.json_response(prob, status=400)

        # Extract JSON metadata
        json_part = next((p for p in parts if "application/json" in p["content_type"]), None)
        if not json_part:
            prob = make_problem_details(400, "MANDATORY_IE_MISSING", "Missing JSON metadata part")
            return web.json_response(prob, status=400)

        try:
            sm_data = json.loads(json_part["body"].decode("utf-8"))
        except Exception:
            prob = make_problem_details(400, "INVALID_JSON", "Malformed JSON body")
            return web.json_response(prob, status=400)

        supi = sm_data.get("supi", "")
        pdu_session_id = sm_data.get("pduSessionId")
        dnn = sm_data.get("dnn", "internet")
        s_nssai_data = sm_data.get("sNssai", {})
        s_nssai = s_nssai_data.get("sst", 1) if isinstance(s_nssai_data, dict) else 1

        # Validation: PDU Session ID in range 1..15 (TS 24.501 §9.11.4.10)
        if pdu_session_id is None or pdu_session_id < 1 or pdu_session_id > 15:
            prob = make_problem_details(400, "INVALID_PDU_SESSION_ID", "pduSessionId must be in range 1..15")
            return web.json_response(prob, status=400)

        # Extract N1 SM message
        n1_part = next((p for p in parts if p.get("content_id") == "n1msg" or "5gnas" in p["content_type"]), None)
        if not n1_part:
            prob = make_problem_details(400, "MANDATORY_IE_MISSING", "Missing N1 SM message part with content-id 'n1msg'")
            return web.json_response(prob, status=400)

        n1_msg = n1_part["body"]
        try:
            req_sm = decode_pdu_session_establishment_request(n1_msg)
            pti = req_sm.get("pti", 1)
        except Exception:
            pti = 1

        sm_context_ref = str(uuid.uuid4())

        # Check DNN
        if dnn not in self.allowed_dnns:
            logger.warning(f"SMF: Rejecting unknown DNN '{dnn}' for SUPI {supi} (#27)")
            rej_pdu = build_pdu_session_establishment_reject(
                pdu_session_id=pdu_session_id,
                pti=pti,
                cause_value=CAUSE_MISSING_OR_UNKNOWN_DNN,
            )
            await self._send_n1_n2_transfer(supi=supi, pdu_session_id=pdu_session_id, n1_msg=rej_pdu, n2_transfer=None)
            headers = {"Location": f"/nsmf-pdusession/v1/sm-contexts/{sm_context_ref}"}
            return web.json_response({"cause": "DNN_NOT_SUPPORTED", "smContextRef": sm_context_ref}, status=201, headers=headers)

        # Allocate UE IPv4
        try:
            ue_ip = self.ip_pool.allocate(supi)
        except Exception as exc:
            logger.warning(f"SMF: IP pool exhausted for SUPI {supi}: {exc} (#26)")
            rej_pdu = build_pdu_session_establishment_reject(
                pdu_session_id=pdu_session_id,
                pti=pti,
                cause_value=CAUSE_INSUFFICIENT_RESOURCES,
            )
            await self._send_n1_n2_transfer(supi=supi, pdu_session_id=pdu_session_id, n1_msg=rej_pdu, n2_transfer=None)
            headers = {"Location": f"/nsmf-pdusession/v1/sm-contexts/{sm_context_ref}"}
            return web.json_response({"cause": "INSUFFICIENT_RESOURCES", "smContextRef": sm_context_ref}, status=201, headers=headers)

        # Get PCF Policy Decision (via HTTP N7 when pcf_url configured, else local policy helper)
        if self.pcf_url:
            try:
                client = await self._get_http_client()
                async with client.post(
                    f"{self.pcf_url}/npcf-smpolicycontrol/v1/sm-policies",
                    json={
                        "supi": supi,
                        "pduSessionId": pdu_session_id,
                        "dnn": dnn,
                        "ueIp": ue_ip,
                        "smContextRef": sm_context_ref,
                        "smfUrl": self.url,
                    },
                    timeout=aiohttp.ClientTimeout(total=5.0),
                ) as pcf_resp:
                    if pcf_resp.status == 201:
                        _ = await pcf_resp.json()
            except Exception as e:
                logger.warning("SMF failed to register SM policy on PCF (%s): %s", self.pcf_url, e)
        pcf_decision = make_sm_policy_decision(supi=supi, pdu_session_id=pdu_session_id, dnn=dnn)
        five_qi = 9
        dl_mbps = 100
        ul_mbps = 50

        # PFCP Session Establishment on UPF
        up_seid = 0
        cp_seid = 0
        allocated_teid = 0
        upf_ip = "127.0.0.7"
        if self.n4_client:
            if not getattr(self.n4_client, "associated", False):
                try:
                    await asyncio.wait_for(self._associated_event.wait(), timeout=self.assoc_wait_timeout_s)
                except asyncio.TimeoutError:
                    logger.error("SMF: PFCP Association not established before timeout (503)")
                    self.ip_pool.release(ue_ip)
                    prob = make_problem_details(
                        503,
                        "UPF_NOT_ASSOCIATED",
                        "PFCP Association with UPF not established",
                    )
                    return web.json_response(prob, status=503)
            try:
                pfcp_res = await self.n4_client.establish_session(ue_ip=ue_ip, dnn=dnn, qfi=1)
                up_seid = pfcp_res["up_seid"]
                cp_seid = pfcp_res["cp_seid"]
                allocated_teid = pfcp_res["allocated_teid"]
                upf_ip = pfcp_res.get("upf_ip", upf_ip)
            except Exception as e:
                logger.error(f"SMF failed to establish PFCP session with UPF: {e}")
                self.ip_pool.release(ue_ip)
                prob = make_problem_details(500, "UPF_SESSION_FAILED", str(e))
                return web.json_response(prob, status=500)

        # Encode N1 PDU Session Establishment Accept (5GSM)
        accept_nas = build_pdu_session_establishment_accept(
            pdu_session_id=pdu_session_id,
            pti=pti,
            pdu_address_ipv4=ue_ip,
            dnn=dnn,
            s_nssai=s_nssai,
            session_ambr_dl_kbps=dl_mbps * 1000,
            session_ambr_ul_kbps=ul_mbps * 1000,
            qfi=1,
        )

        # Encode N2 PDUSessionResourceSetupRequestTransfer (APER)
        n2_transfer = encode_pdu_session_resource_setup_request_transfer(
            ul_teid=allocated_teid,
            upf_ip=upf_ip,
            dl_mbps=dl_mbps,
            ul_mbps=ul_mbps,
            five_qi=five_qi,
            qfi=1,
        )

        # Save session context
        session = SmSessionContext(
            sm_context_ref=sm_context_ref,
            supi=supi,
            pdu_session_id=pdu_session_id,
            dnn=dnn,
            s_nssai=s_nssai,
            ue_ip=ue_ip,
            upf_teid_ul=allocated_teid,
            upf_ip=upf_ip,
            up_seid=up_seid,
            cp_seid=cp_seid,
            qfi=1,
            five_qi=five_qi,
            dl_mbps=dl_mbps,
            ul_mbps=ul_mbps,
            state="ESTABLISHED",
        )
        self.sessions[sm_context_ref] = session

        # Forward N1/N2 to AMF
        await self._send_n1_n2_transfer(
            supi=supi,
            pdu_session_id=pdu_session_id,
            n1_msg=accept_nas,
            n2_transfer=n2_transfer,
        )

        headers = {"Location": f"/nsmf-pdusession/v1/sm-contexts/{sm_context_ref}"}
        resp_data = {
            "pduSessionId": pdu_session_id,
            "smContextRef": sm_context_ref,
            "ueIp": ue_ip,
        }
        return web.json_response(resp_data, status=201, headers=headers)


    async def _handle_sm_policy_notify(self, request: web.Request) -> web.Response:
        """Handle POST /nsmf-pdusession/v1/sm-contexts/{sm_context_ref}/sm-policy-notify from PCF."""
        sm_context_ref = request.match_info.get("sm_context_ref", "")
        try:
            data = await request.json()
        except Exception:
            data = {}

        session = self.sessions.get(sm_context_ref)
        supi = data.get("supi")
        pdu_id = int(data.get("pduSessionId", data.get("pdu_session_id", 1)))
        if session is not None:
            supi = session.supi
            pdu_id = session.pdu_session_id
        elif not supi and self.sessions:
            first_sess = next(iter(self.sessions.values()))
            supi = first_sess.supi
            pdu_id = first_sess.pdu_session_id

        if not supi:
            return web.json_response({"error": "No active SM session"}, status=404)

        delete_rule = bool(data.get("deleteRule", False) or data.get("action") == "REMOVE_QOS_FLOW")
        qfi = int(data.get("qfi", 2))
        five_qi = int(data.get("fiveQi", data.get("five_qi", 1)))
        dl_mbps = int(data.get("dlMbps", data.get("dl_mbps", 64)))
        ul_mbps = int(data.get("ulMbps", data.get("ul_mbps", 64)))
        gbr_kbps = int(data.get("gbrKbps", 64))

        ok = await self.initiate_modification(
            supi=supi,
            pdu_session_id=pdu_id,
            dl_mbps=dl_mbps,
            ul_mbps=ul_mbps,
            qfi=qfi,
            five_qi=five_qi,
            delete_rule=delete_rule,
            gbr_kbps=gbr_kbps,
        )
        return web.json_response({"ok": ok, "qfi": qfi, "five_qi": five_qi, "delete_rule": delete_rule}, status=200 if ok else 404)

    async def _handle_modify_sm_context(self, request: web.Request) -> web.Response:
        """Handle POST /nsmf-pdusession/v1/sm-contexts/{sm_context_ref}/modify."""
        sm_context_ref = request.match_info.get("sm_context_ref", "")
        session = self.sessions.get(sm_context_ref)
        if not session:
            prob = make_problem_details(404, "CONTEXT_NOT_FOUND", f"SM Context {sm_context_ref} not found")
            return web.json_response(prob, status=404)

        content_type = request.headers.get("Content-Type", "")
        raw_body = await request.read()

        json_data = {}
        if "application/json" in content_type:
            try:
                json_data = json.loads(raw_body.decode("utf-8"))
            except Exception:
                pass

        if "multipart/related" in content_type:
            parts = parse_multipart_related(content_type, raw_body)
            json_part = next((p for p in parts if "json" in p["content_type"] or p.get("content_id") == "json"), None)
            if json_part:
                try:
                    json_data = json.loads(json_part["body"].decode("utf-8"))
                except Exception:
                    pass

        if json_data.get("modComplete"):
            supi_val = json_data.get("supi") or session.supi
            pdu_id_val = json_data.get("pduSessionId") or session.pdu_session_id
            await self.handle_pdu_session_modification_complete(supi_val, pdu_id_val)
            return web.Response(status=204)

        if json_data.get("upCnxState") == "DEACTIVATED":
            session.up_cnx_state = "DEACTIVATED"
            session.state = "DEACTIVATED"

            if self.n4_client and session.cp_seid and session.up_seid:
                await self.n4_client.modify_session_dl_far(
                    cp_seid=session.cp_seid,
                    up_seid=session.up_seid,
                    gnb_teid_dl=0,
                    apply_action_forw=False,
                )
            return web.Response(status=204)

        if json_data.get("upCnxState") == "ACTIVATED" or json_data.get("gnb_teid_dl") is not None or json_data.get("gnb_ip") is not None:
            session.up_cnx_state = "ACTIVATED"
            session.state = "ACTIVE"
            gnb_teid = json_data.get("gnb_teid_dl")
            gnb_ip = json_data.get("gnb_ip", session.gnb_ip)
            if gnb_teid is not None:
                session.gnb_teid_dl = gnb_teid
            else:
                return web.Response(status=204)
            session.gnb_ip = gnb_ip
            if self.n4_client and session.cp_seid and session.up_seid:
                await self.n4_client.modify_session_dl_far(
                    cp_seid=session.cp_seid,
                    up_seid=session.up_seid,
                    gnb_teid_dl=gnb_teid,
                    gnb_ip=gnb_ip,
                    apply_action_forw=True,
                )
            return web.Response(status=204)

        n2_transfer_bytes = None
        if "multipart/related" in content_type:
            parts = parse_multipart_related(content_type, raw_body)
            n2_part = next((p for p in parts if "ngap" in p["content_type"] or p.get("content_id") == "n2msg"), None)
            if n2_part:
                n2_transfer_bytes = n2_part["body"]
        else:
            try:
                data = json.loads(raw_body.decode("utf-8"))
                hex_str = data.get("n2SmInfoHex")
                if hex_str:
                    n2_transfer_bytes = bytes.fromhex(hex_str)
            except Exception:
                pass

        if not n2_transfer_bytes:
            # Check if raw body is binary transfer
            if len(raw_body) > 0 and not raw_body.startswith(b"{"):
                n2_transfer_bytes = raw_body

        if n2_transfer_bytes and json_data.get("n2SmInfoType") == "PDU_RES_MOD_RSP":
            try:
                dec_mod = decode_pdu_session_resource_modify_response_transfer(n2_transfer_bytes)
                session.added_qfis = dec_mod.get("added_qfis", [])
                session.failed_flows = dec_mod.get("failed_flows", [])
                session.qos_flow_modified = True
                logger.info(
                    "SMF: Updated SM context %s from PDUSessionResourceModifyResponseTransfer (added_qfis=%s, failed=%s)",
                    sm_context_ref,
                    session.added_qfis,
                    session.failed_flows,
                )
            except Exception as e:
                logger.warning("SMF failed to decode PDUSessionResourceModifyResponseTransfer: %s", e)
            return web.Response(status=204)

        if n2_transfer_bytes:
            try:
                decoded_resp = decode_pdu_session_resource_setup_response_transfer(n2_transfer_bytes)
                gnb_teid = decoded_resp.get("dl_teid", 0)
                gnb_ip = decoded_resp.get("gnb_ip", "127.0.0.2")

                session.gnb_teid_dl = gnb_teid
                session.gnb_ip = gnb_ip
                session.state = "ACTIVE"

                if self.n4_client and session.cp_seid and session.up_seid:
                    await self.n4_client.modify_session_dl_far(
                        cp_seid=session.cp_seid,
                        up_seid=session.up_seid,
                        gnb_teid_dl=gnb_teid,
                        gnb_ip=gnb_ip,
                        apply_action_forw=True,
                    )
            except Exception as e:
                logger.warning(f"SMF failed to parse N2 ResponseTransfer: {e}")

        return web.Response(status=204)

    async def _handle_release_sm_context(self, request: web.Request) -> web.Response:
        """Handle POST /nsmf-pdusession/v1/sm-contexts/{sm_context_ref}/release."""
        sm_context_ref = request.match_info.get("sm_context_ref", "")
        session = self.sessions.get(sm_context_ref)
        if not session:
            prob = make_problem_details(404, "CONTEXT_NOT_FOUND", f"SM Context {sm_context_ref} not found")
            return web.json_response(prob, status=404)

        if self.n4_client and session.cp_seid and session.up_seid:
            try:
                await self.n4_client.delete_session(session.cp_seid, session.up_seid)
            except Exception as e:
                logger.warning(f"SMF failed to delete PFCP session on UPF: {e}")

        if session.ue_ip:
            self.ip_pool.release(session.ue_ip)

        session.state = "RELEASED"
        return web.Response(status=204)

    async def _association_loop(self) -> None:
        """Maintain PFCP Association Setup in background using real T1/N1."""
        while self._running and self.n4_client is not None:
            if getattr(self.n4_client, "associated", False):
                self._associated_event.set()
                return
            try:
                ok = await self.n4_client.setup_association()
                if ok or getattr(self.n4_client, "associated", False):
                    self._associated_event.set()
                    return
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.debug("SMF background PFCP association attempt failed: %s", e)
            await asyncio.sleep(1.0)

    async def start(self) -> None:
        """Start the SMF HTTP SBI server."""
        self._running = True
        self.runner = web.AppRunner(self.app)
        await self.runner.setup()
        self.site = web.TCPSite(self.runner, self.host, self.port)
        await self.site.start()
        if self.port == 0 and self.site._server and self.site._server.sockets:
            self.port = self.site._server.sockets[0].getsockname()[1]
        self.url = f"http://{self.host}:{self.port}"
        logger.info("SMF SBI server listening on %s", self.url)
        if self.n4_client:
            if getattr(self.n4_client, "associated", False):
                self._associated_event.set()
            elif self._assoc_task is None or self._assoc_task.done():
                self._assoc_task = asyncio.create_task(self._association_loop())

    async def stop(self) -> None:
        """Stop the SMF HTTP SBI server."""
        self._running = False
        if self._assoc_task is not None:
            if not self._assoc_task.done():
                self._assoc_task.cancel()
            try:
                await self._assoc_task
            except asyncio.CancelledError:
                pass
            except Exception:
                pass
            self._assoc_task = None
        if self._http_client and not self._http_client.closed:
            await self._http_client.close()
            self._http_client = None
        if self.runner:
            try:
                await asyncio.wait_for(self.runner.cleanup(), timeout=1.0)
            except Exception:
                pass
            self.runner = None
            self.site = None

    async def _handle_session_report(self, seid: int, msg: Any) -> None:
        """Handle PFCP Session Report Request from UPF (TS 23.502 §4.2.3.3 step 3b)."""
        sess = None
        for s in self.sessions.values():
            if getattr(s, "up_seid", None) == seid or getattr(s, "cp_seid", None) == seid:
                sess = s
                break
        if not sess and self.sessions:
            sess = list(self.sessions.values())[0]

        if not sess:
            logger.warning(f"SMF: Session Report for unknown SEID 0x{seid:x}")
            return

        if getattr(sess, "up_cnx_state", None) != "DEACTIVATED":
            logger.debug(
                "SMF: Ignoring DLDR because up_cnx_state=%s != DEACTIVATED (SUPI=%s, PDU=%d)",
                getattr(sess, "up_cnx_state", None),
                sess.supi,
                sess.pdu_session_id,
            )
            return

        from emu5g.ngap.codec import encode_pdu_session_resource_setup_request_transfer
        n2_transfer = encode_pdu_session_resource_setup_request_transfer(
            ul_teid=getattr(sess, 'upf_teid_ul', 0),
            upf_ip=sess.upf_ip or "127.0.0.7",
            qfi=1,
            five_qi=9,
        )
        logger.info(f"SMF: Forwarding DL data notification (N1N2MessageTransfer) for SUPI={sess.supi}, PDU={sess.pdu_session_id}")
        await self._send_n1_n2_transfer(
            supi=sess.supi,
            pdu_session_id=sess.pdu_session_id,
            n1_msg=b"",
            n2_transfer=n2_transfer,
        )
