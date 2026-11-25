"""AMF PDU Session Management (3GPP TS 23.502 §4.3.2.2 / TS 29.502 / TS 38.413).

Coordinates N1/N2 signalling for PDU Session Establishment:
- Relays UL NAS Transport from UE to SMF (Nsmf_PDUSession_CreateSMContext)
- Handles Namf_Communication_N1N2MessageTransfer from SMF
- Triggers NGAP PDUSessionResourceSetupRequest to gNodeB
- Forwards NGAP PDUSessionResourceSetupResponse to SMF (Nsmf_PDUSession_UpdateSMContext)
"""

import asyncio
import json
import logging
from typing import Any, Callable, Dict, Optional, Tuple
import uuid

import aiohttp
from aiohttp import web

from emu5g.common.multipart import build_multipart_related, parse_multipart_related
from emu5g.common.sbi import make_problem_details
from emu5g.common.trace import make_trace_event
from emu5g.nas.fgsm import (
    build_dl_nas_transport,
    decode_ul_nas_transport,
)
from emu5g.ngap.codec import (
    decode_pdu_session_resource_modify_response,
    decode_pdu_session_resource_release_response,
    decode_pdu_session_resource_setup_response,
    encode_downlink_nas_transport,
    encode_pdu_session_resource_modify_request,
    encode_pdu_session_resource_release_command,
    encode_pdu_session_resource_setup_request,
)

logger = logging.getLogger(__name__)

AMF_SBI_DEFAULT_PORT = 80


class AmfPduController:
    """AMF controller for PDU session signaling over SBI and N2."""

    def __init__(
        self,
        n2_server: Any,
        auth_controller: Optional[Any] = None,
        smf_url: str = "http://127.0.0.4:80",
        smf_callback: Optional[Callable[..., Any]] = None,
        clock: Optional[Any] = None,
        run_id: Optional[str] = None,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        host: str = "127.0.0.5",
        port: int = 0,
    ) -> None:
        self.n2_server = n2_server
        self.auth_controller = auth_controller
        self.smf_url = smf_url
        self.smf_callback = smf_callback
        self.clock = clock if clock is not None else getattr(n2_server, "clock", None)
        self.run_id = run_id or str(uuid.uuid4())
        self.trace_callback = trace_callback
        self.host = host
        self.port = port
        self.url: str = f"http://{host}:{port}"

        # Map (supi, pdu_session_id) -> session info dict
        self.sessions: Dict[Tuple[str, int], Dict[str, Any]] = {}
        self._http_client: Optional[aiohttp.ClientSession] = None
        self.app = web.Application()
        self.app.router.add_post(
            "/namf-comm/v1/ue-contexts/{supi}/n1-n2-messages",
            self._handle_n1_n2_http,
        )
        self.runner: Optional[web.AppRunner] = None
        self.site: Optional[web.TCPSite] = None

    async def start(self) -> None:
        """Start Namf_Communication HTTP SBI endpoint on host:port."""
        if self.runner is not None:
            return
        self.runner = web.AppRunner(self.app)
        await self.runner.setup()
        self.site = web.TCPSite(self.runner, self.host, self.port)
        await self.site.start()
        if self.port == 0 and self.site._server and self.site._server.sockets:
            self.port = self.site._server.sockets[0].getsockname()[1]
        self.url = f"http://{self.host}:{self.port}"
        logger.info(f"AMF Namf_Communication listening on {self.url}")

    async def _handle_n1_n2_http(self, request: web.Request) -> web.Response:
        """Handle POST /namf-comm/v1/ue-contexts/{supi}/n1-n2-messages."""
        supi = request.match_info.get("supi", "")
        content_type = request.headers.get("Content-Type", "")
        raw_body = await request.read()

        n1_msg = b""
        n2_transfer: Optional[bytes] = None
        pdu_session_id = 1
        json_data: Dict[str, Any] = {}

        if "multipart/related" in content_type:
            parts = parse_multipart_related(content_type, raw_body)
            json_part = next((p for p in parts if "json" in p["content_type"] or p.get("content_id") == "json"), None)
            if json_part:
                try:
                    json_data = json.loads(json_part["body"].decode("utf-8"))
                except Exception:
                    pass
            n1_part = next((p for p in parts if p.get("content_id") == "n1msg" or "5gnas" in p["content_type"]), None)
            if n1_part:
                n1_msg = n1_part["body"]
            n2_part = next((p for p in parts if p.get("content_id") == "n2msg" or "ngap" in p["content_type"]), None)
            if n2_part:
                n2_transfer = n2_part["body"]
            sm_info = (json_data.get("n2InfoContainer") or {}).get("smInfo") or {}
            if sm_info.get("pduSessionId") is not None:
                pdu_session_id = int(sm_info["pduSessionId"])
            elif json_data.get("pduSessionId") is not None:
                pdu_session_id = int(json_data["pduSessionId"])
        else:
            try:
                json_data = json.loads(raw_body.decode("utf-8"))
                if json_data.get("n1MsgHex"):
                    n1_msg = bytes.fromhex(json_data["n1MsgHex"])
                if json_data.get("n2TransferHex"):
                    n2_transfer = bytes.fromhex(json_data["n2TransferHex"])
                if json_data.get("pduSessionId") is not None:
                    pdu_session_id = int(json_data["pduSessionId"])
            except Exception:
                return web.json_response(make_problem_details(400, "INVALID_REQUEST", "Invalid N1N2 body"), status=400)

        if len(n1_msg) >= 4 and "pduSessionId" not in json_data and not (json_data.get("n2InfoContainer") or {}).get("smInfo"):
            pdu_session_id = n1_msg[1] & 0x0F or 1

        ok = await self.handle_n1_n2_message_transfer(
            supi=supi,
            n1_msg=n1_msg,
            n2_transfer=n2_transfer,
            pdu_session_id=pdu_session_id,
        )
        return web.json_response({"cause": "N1_N2_TRANSFER_INITIATED" if ok else "UE_NOT_FOUND"}, status=200 if ok else 404)

    async def _get_http_client(self) -> aiohttp.ClientSession:
        if self._http_client is None or self._http_client.closed:
            self._http_client = aiohttp.ClientSession(connector=aiohttp.TCPConnector(force_close=True))
        return self._http_client

    def _now_ms(self) -> int:
        if self.clock is None:
            raise RuntimeError("AmfPduController requires a virtual clock for deterministic trace timestamps")
        return self.clock.now_ms()

    async def handle_ul_nas_transport(self, ctx: Any, plain_pdu: bytes) -> None:
        """Handle plain UL NAS Transport (0x67) from UE per TS 24.501 §8.2.10."""
        try:
            decoded = decode_ul_nas_transport(plain_pdu)
        except Exception as e:
            logger.warning(f"AMF: Failed to decode UL NAS Transport: {e}")
            return

        pdu_session_id = decoded.get("pdu_session_id", 1)
        req_type = decoded.get("request_type", 1)
        dnn = decoded.get("dnn", "internet")
        s_nssai = decoded.get("s_nssai", 1)
        n1_msg = decoded.get("payload_container", b"")

        supi = getattr(ctx, "supi", "") or f"imsi-{getattr(ctx, 'amf_ue_ngap_id', 1)}"

        logger.info(
            f"AMF: Processing UL NAS Transport for SUPI={supi}, PDU_SESSION_ID={pdu_session_id}, DNN={dnn}"
        )

        # Store session mapping without overwriting prior keys (e.g. sm_context_ref)
        if (supi, pdu_session_id) not in self.sessions:
            self.sessions[(supi, pdu_session_id)] = {}
        self.sessions[(supi, pdu_session_id)].update({
            "amf_ue_ngap_id": ctx.amf_ue_ngap_id,
            "ran_ue_ngap_id": ctx.ran_ue_ngap_id,
            "gnb_id": getattr(ctx, "gnb_id", 1) or 1,
            "dnn": dnn,
            "s_nssai": s_nssai,
        })

        # Check if direct SMF callback is available
        if self.smf_callback:
            try:
                res = self.smf_callback(supi, pdu_session_id, dnn, s_nssai, n1_msg)
                if asyncio.iscoroutine(res) or isinstance(res, asyncio.Future):
                    await res
                return
            except Exception as e:
                logger.warning(f"AMF direct SMF callback failed: {e}")

        # Check if Modification Complete (0xCC)
        if len(n1_msg) >= 4 and n1_msg[3] == 0xCC:
            sess_entry = self.sessions.get((supi, pdu_session_id), {})
            ref = sess_entry.get("sm_context_ref", "default")
            url = f"{self.smf_url}/nsmf-pdusession/v1/sm-contexts/{ref}/modify"
            try:
                client = await self._get_http_client()
                async with client.post(
                    url,
                    json={"modComplete": True, "supi": supi, "pduSessionId": pdu_session_id},
                    timeout=aiohttp.ClientTimeout(total=5.0),
                ) as resp:
                    logger.info(f"AMF: Forwarded PDU Session Modification Complete to SMF, status {resp.status}")
            except Exception as e:
                logger.warning(f"AMF: Failed to forward Modification Complete to SMF: {e}")
            return

        # Check if Release Request (0xD1)
        if len(n1_msg) >= 4 and n1_msg[3] == 0xD1:
            sess_entry = self.sessions.get((supi, pdu_session_id), {})
            ref = sess_entry.get("sm_context_ref", "default")
            url = f"{self.smf_url}/nsmf-pdusession/v1/sm-contexts/{ref}/release"
            try:
                client = await self._get_http_client()
                async with client.post(url, timeout=aiohttp.ClientTimeout(total=5.0)) as resp:
                    logger.info(f"AMF: Released SM context on SMF for {supi} PDU {pdu_session_id}, status {resp.status}")
                gnb_id = getattr(ctx, "gnb_id", 1) or 1
                writer = self.n2_server.gnb_sessions.get(gnb_id)
                if not writer and self.n2_server.active_connections:
                    writer = self.n2_server.active_connections[0]
                if writer:
                    peername = writer.get_extra_info("peername") if hasattr(writer, "get_extra_info") else None
                    dst_ip = peername[0] if peername else "127.0.0.2"
                    from emu5g.nas.fgsm import build_pdu_session_release_command
                    rel_nas = build_pdu_session_release_command(pdu_session_id=pdu_session_id, cause=36)
                    dl_nas_pdu = build_dl_nas_transport(pdu_session_id=pdu_session_id, payload_container=rel_nas)
                    if ctx.nas_sec_ctx and ctx.nas_security_active:
                        prot_rel = ctx.nas_sec_ctx.protect_nas_pdu(dl_nas_pdu, sec_hdr_type=2, direction=1)
                        ctx.nas_dl_count += 1
                    else:
                        prot_rel = dl_nas_pdu
                    cmd_pdu = encode_pdu_session_resource_release_command(
                        amf_ue_ngap_id=ctx.amf_ue_ngap_id,
                        ran_ue_ngap_id=ctx.ran_ue_ngap_id,
                        pdu_session_id=pdu_session_id,
                        nas_pdu=prot_rel,
                    )
                    await self.n2_server._send_pdu(writer, cmd_pdu, dst_ip, "PDUSessionResourceReleaseCommand", gnb_id=gnb_id)
            except Exception as e:
                logger.warning(f"AMF: Failed to release SM context: {e}")
            return

        # Send multipart/related to SMF POST /nsmf-pdusession/v1/sm-contexts
        req_json = {
            "supi": supi,
            "pduSessionId": pdu_session_id,
            "dnn": dnn,
            "sNssai": {"sst": s_nssai},
            "servingNfId": "amf-1",
            "anType": "3GPP_ACCESS",
            "n1SmMsg": {"contentId": "n1msg"},
        }
        parts = [
            {
                "content_type": "application/json",
                "headers": {"Content-ID": "json"},
                "body": json.dumps(req_json).encode("utf-8"),
            },
            {
                "content_type": "application/vnd.3gpp.5gnas",
                "headers": {"Content-ID": "n1msg"},
                "body": n1_msg,
            },
        ]
        body, content_type_hdr = build_multipart_related(parts)
        url = f"{self.smf_url}/nsmf-pdusession/v1/sm-contexts"
        headers = {"Content-Type": content_type_hdr}

        try:
            client = await self._get_http_client()
            async with client.post(url, data=body, headers=headers, timeout=aiohttp.ClientTimeout(total=5.0)) as resp:
                if resp.status == 201:
                    location = resp.headers.get("Location", "")
                    if location:
                        self.sessions[(supi, pdu_session_id)]["sm_context_ref"] = location.rstrip("/").split("/")[-1]
                else:
                    logger.warning(f"AMF: SMF returned status {resp.status} on CreateSMContext")
        except Exception as e:
            logger.warning(f"AMF failed to call SMF CreateSMContext at {url}: {e}")

    async def handle_n1_n2_message_transfer(
        self,
        supi: str,
        n1_msg: bytes,
        n2_transfer: Optional[bytes] = None,
        pdu_session_id: int = 1,
    ) -> bool:
        """Handle N1/N2 message transfer from SMF (TS 29.518 §5.2.2.3)."""
        # Find UE context by supi
        ctx = None
        for ue_ctx in self.n2_server.ue_contexts.values():
            if getattr(ue_ctx, "supi", None) == supi:
                ctx = ue_ctx
                break

        if ctx is None:
            # Fallback: take latest UE context
            if self.n2_server.ue_contexts:
                ctx = list(self.n2_server.ue_contexts.values())[-1]

        if ctx is None:
            logger.warning(f"AMF: Cannot handle N1N2 transfer: no active UE context for SUPI={supi}")
            return False

        if getattr(ctx, "cm_state", "CM-CONNECTED") == "CM-IDLE":
            logger.info(f"AMF: UE SUPI={supi} is CM-IDLE; queuing N2 SM info and triggering Paging")
            ctx.pending_n2_sm_info = (pdu_session_id, n2_transfer)
            self.trigger_paging(ctx)
            return True

        # Protect DL NAS Transport
        dl_nas_pdu = build_dl_nas_transport(pdu_session_id=pdu_session_id, payload_container=n1_msg)
        if ctx.nas_sec_ctx and ctx.nas_security_active:
            protected_nas = ctx.nas_sec_ctx.protect_nas_pdu(
                plain_pdu=dl_nas_pdu,
                sec_hdr_type=2,  # Integrity and ciphered
                direction=1,  # Downlink
            )
            ctx.nas_dl_count += 1
        else:
            protected_nas = dl_nas_pdu

        if n2_transfer is not None:
            try:
                from emu5g.ngap.codec import decode_pdu_session_resource_setup_request_transfer
                dec_tr = decode_pdu_session_resource_setup_request_transfer(n2_transfer)
                ctx.upf_ip = dec_tr.get("upf_ip", "127.0.0.7")
                u_teid = dec_tr.get("ul_teid", 1)
                ctx.upf_teid = u_teid.to_bytes(4, "big") if isinstance(u_teid, int) else u_teid
                if self.n2_server:
                    self.n2_server.upf_ip = ctx.upf_ip
                    self.n2_server.upf_teid = ctx.upf_teid
            except Exception:
                pass
            # Send NGAP message to gNodeB based on 5GSM message type
            gnb_id = getattr(ctx, "gnb_id", 1) or 1
            writer = self.n2_server.gnb_sessions.get(gnb_id)
            if not writer and self.n2_server.active_connections:
                writer = self.n2_server.active_connections[0]

            if not writer:
                logger.warning(f"AMF: No active gNB connection for gnb_id={gnb_id}")
                return False

            peername = writer.get_extra_info("peername") if hasattr(writer, "get_extra_info") else None
            dst_ip = peername[0] if peername else "127.0.0.2"

            sm_type = n1_msg[3] if len(n1_msg) >= 4 else 0
            if sm_type == 0xCB:  # Modification Command
                pdu = encode_pdu_session_resource_modify_request(
                    amf_ue_ngap_id=ctx.amf_ue_ngap_id,
                    ran_ue_ngap_id=ctx.ran_ue_ngap_id,
                    pdu_session_id=pdu_session_id,
                    transfer_bytes=n2_transfer,
                    nas_pdu=protected_nas,
                )
                pdu_name = "PDUSessionResourceModifyRequest"
            elif sm_type == 0xD3:  # Release Command
                pdu = encode_pdu_session_resource_release_command(
                    amf_ue_ngap_id=ctx.amf_ue_ngap_id,
                    ran_ue_ngap_id=ctx.ran_ue_ngap_id,
                    pdu_session_id=pdu_session_id,
                    transfer_bytes=n2_transfer,
                    nas_pdu=protected_nas,
                )
                pdu_name = "PDUSessionResourceReleaseCommand"
            else:  # Establishment Accept
                pdu = encode_pdu_session_resource_setup_request(
                    amf_ue_ngap_id=ctx.amf_ue_ngap_id,
                    ran_ue_ngap_id=ctx.ran_ue_ngap_id,
                    pdu_session_id=pdu_session_id,
                    nas_pdu=protected_nas,
                    transfer_bytes=n2_transfer,
                    sst=1,
                )
                pdu_name = "PDUSessionResourceSetupRequest"

            await self.n2_server._send_pdu(
                writer, pdu, dst_ip, pdu_name, gnb_id=gnb_id
            )
            if sm_type == 0xCB and self.trace_callback:
                self.trace_callback(make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=self._now_ms(),
                    src="AMF",
                    dst=f"UE#{ctx.amf_ue_ngap_id}",
                    iface="N1",
                    proto="nas-5gs",
                    name="PduSessionModificationCommand",
                    kind="msg",
                    raw_hex=protected_nas.hex(),
                    plain_hex=dl_nas_pdu.hex(),
                ))
            logger.info(
                f"AMF: Sent NGAP {pdu_name} to gNB for AMF-UE-ID={ctx.amf_ue_ngap_id}, PDU-ID={pdu_session_id}"
            )
        else:
            # If no N2 transfer (e.g. Reject), send via DownlinkNASTransport
            await self.n2_server.send_downlink_nas_transport(
                amf_ue_id=ctx.amf_ue_ngap_id,
                nas_pdu=protected_nas,
                gnb_id=getattr(ctx, "gnb_id", 1) or 1,
            )

        return True

    async def handle_pdu_session_resource_setup_response(
        self,
        ctx: Any,
        msg: Dict[str, Any],
    ) -> None:
        """Handle NGAP PDUSessionResourceSetupResponse from gNodeB."""
        named_ies = msg.get("named_ies", {})
        sessions = named_ies.get("sessions", [])

        supi = getattr(ctx, "supi", "") or f"imsi-{ctx.amf_ue_ngap_id}"
        for sess in sessions:
            pdu_id = sess.get("pdu_session_id", 1)
            transfer_bytes = sess.get("transfer_bytes") or sess.get("transfer")
            if isinstance(transfer_bytes, tuple):
                try:
                    from emu5g.ngap.codec import decode_pdu_session_resource_setup_response_transfer, encode_pdu_session_resource_setup_response_transfer
                    t_info = decode_pdu_session_resource_setup_response_transfer(transfer_bytes)
                    transfer_bytes = encode_pdu_session_resource_setup_response_transfer(
                        dl_teid=t_info["dl_teid"],
                        gnb_ip=t_info["gnb_ip"],
                        qfi=t_info["qfi"],
                    )
                except Exception as e:
                    logger.warning(f"AMF: Re-encoding response transfer failed: {e}")
                    transfer_bytes = b""

            await self._post_sm_context_n2(
                supi=supi,
                pdu_id=pdu_id,
                n2_sm_info_type="PDU_RES_SETUP_RSP",
                transfer_bytes=transfer_bytes if isinstance(transfer_bytes, (bytes, bytearray)) else b"",
            )

    async def _post_sm_context_n2(
        self,
        supi: str,
        pdu_id: int,
        n2_sm_info_type: str,
        transfer_bytes: bytes,
    ) -> None:
        """Forward N2 SM response transfer bytes to SMF sm-contexts/{ref}/modify."""
        sess_info = self.sessions.get((supi, pdu_id), {})
        sm_context_ref = sess_info.get("sm_context_ref")
        if not sm_context_ref:
            logger.warning(f"AMF: No sm_context_ref stored for ({supi}, {pdu_id}); using fallback")
            sm_context_ref = "default"

        parts = [
            {
                "content_type": "application/json",
                "headers": {"Content-ID": "json"},
                "body": json.dumps({"n2SmInfoType": n2_sm_info_type}).encode("utf-8"),
            },
            {
                "content_type": "application/vnd.3gpp.ngap",
                "headers": {"Content-ID": "n2msg"},
                "body": transfer_bytes,
            },
        ]
        body, content_type_hdr = build_multipart_related(parts)
        url = f"{self.smf_url}/nsmf-pdusession/v1/sm-contexts/{sm_context_ref}/modify"
        headers = {"Content-Type": content_type_hdr}
        try:
            client = await self._get_http_client()
            async with client.post(url, data=body, headers=headers, timeout=aiohttp.ClientTimeout(total=5.0)) as resp:
                logger.info(f"AMF: SMF modify context ({n2_sm_info_type}) returned status {resp.status}")
        except Exception as e:
            logger.warning(f"AMF failed to call SMF modify context at {url}: {e}")

    async def handle_pdu_session_resource_modify_response(
        self,
        ctx: Any,
        msg: Dict[str, Any],
    ) -> None:
        """Handle NGAP PDUSessionResourceModifyResponse from gNodeB."""
        named_ies = msg.get("named_ies", {})
        sessions = named_ies.get("sessions", [])
        supi = getattr(ctx, "supi", "") or f"imsi-{ctx.amf_ue_ngap_id}"
        for sess in sessions:
            pdu_id = sess.get("pdu_session_id", 1)
            transfer_bytes = sess.get("transfer_bytes") or sess.get("transfer") or b""
            if isinstance(transfer_bytes, tuple):
                from emu5g.ngap.codec import decode_pdu_session_resource_modify_response_transfer, encode_pdu_session_resource_modify_response_transfer
                dec_tr = decode_pdu_session_resource_modify_response_transfer(transfer_bytes)
                transfer_bytes = encode_pdu_session_resource_modify_response_transfer(
                    added_qfis=dec_tr.get("added_qfis") or None,
                    failed_flows=dec_tr.get("failed_flows") or None,
                )
            if isinstance(transfer_bytes, (bytes, bytearray)) and transfer_bytes:
                await self._post_sm_context_n2(
                    supi=supi,
                    pdu_id=pdu_id,
                    n2_sm_info_type="PDU_RES_MOD_RSP",
                    transfer_bytes=bytes(transfer_bytes),
                )

    async def handle_path_switch_sm_update(
        self,
        ctx: Any,
        pdu_id: int,
        gnb_teid_dl: int,
        gnb_ip: str,
    ) -> bool:
        """Inform SMF of new downlink TEID and gNB IP following Path Switch Request."""
        supi = getattr(ctx, "supi", "") or f"imsi-{ctx.amf_ue_ngap_id}"
        sess_info = self.sessions.get((supi, pdu_id), {})
        sm_context_ref = sess_info.get("sm_context_ref")

        if not sm_context_ref:
            if self.sessions:
                sm_context_ref = list(self.sessions.values())[0].get("sm_context_ref", "default")
            else:
                sm_context_ref = "default"

        payload = {
            "gnb_teid_dl": gnb_teid_dl,
            "gnb_ip": gnb_ip,
            "upCnxState": "ACTIVATED",
        }
        url = f"{self.smf_url}/nsmf-pdusession/v1/sm-contexts/{sm_context_ref}/modify"
        client = await self._get_http_client()
        try:
            async with client.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=2.0)) as resp:
                logger.info(f"AMF: Path switch SMF modify returned status {resp.status}")
                return resp.status in (200, 204)
        except Exception as e:
            logger.warning(f"AMF: Failed to notify SMF of path switch: {e}")
            return False

    async def deactivate_up_connection(self, supi: str, pdu_session_id: Optional[int] = None) -> None:
        """Deactivate UP connection for PDU session(s) of supi by sending modify request with upCnxState: DEACTIVATED."""
        matching_sessions = []
        for (s_supi, p_id), s_info in self.sessions.items():
            if s_supi == supi and (pdu_session_id is None or p_id == pdu_session_id):
                matching_sessions.append((p_id, s_info))

        if not matching_sessions and self.sessions:
            matching_sessions = list(self.sessions.items())
        elif not matching_sessions:
            matching_sessions = [(1, {"sm_context_ref": "default"})]

        client = await self._get_http_client()
        for p_id, s_info in matching_sessions:
            sm_context_ref = s_info.get("sm_context_ref", "default")
            url = f"{self.smf_url}/nsmf-pdusession/v1/sm-contexts/{sm_context_ref}/modify"
            payload = json.dumps({"upCnxState": "DEACTIVATED"}).encode("utf-8")
            headers = {"Content-Type": "application/json"}
            try:
                async with client.post(url, data=payload, headers=headers, timeout=aiohttp.ClientTimeout(total=5.0)) as resp:
                    logger.info(f"AMF: Deactivated UP connection for {supi} PDU {p_id}, SMF status {resp.status}")
            except Exception as e:
                logger.warning(f"AMF: Failed to deactivate UP connection on SMF: {e}")

    async def stop(self) -> None:
        """Close HTTP client and SBI server."""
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

    def trigger_paging(self, ctx: Any) -> None:
        """Initiate NGAP Paging for UE in CM-IDLE (TS 38.413 §8.5.1, TS 23.502 §4.2.3.3)."""
        fiveg_s_tmsi = getattr(ctx, "fiveg_s_tmsi", None)
        if fiveg_s_tmsi is None and getattr(ctx, "fiveg_guti", None):
            set_id = ctx.fiveg_guti.get("amf_set_id", 1)
            pointer = ctx.fiveg_guti.get("amf_pointer", 0)
            tmsi = ctx.fiveg_guti.get("tmsi", 1)
            fiveg_s_tmsi = (set_id << 38) | (pointer << 32) | tmsi
            ctx.fiveg_s_tmsi = fiveg_s_tmsi
        if fiveg_s_tmsi is None:
            amf_ue_id = getattr(ctx, "amf_ue_ngap_id", 1) or 1
            fiveg_s_tmsi = (1 << 38) | (0 << 32) | (amf_ue_id & 0xFFFFFFFF)
            ctx.fiveg_s_tmsi = fiveg_s_tmsi

        from emu5g.ngap.codec import encode_paging
        paging_pdu = encode_paging(
            ue_paging_identity=fiveg_s_tmsi,
            tai_list=[{"plmn": "00101", "tac": 1}],
        )

        for gnb_id, writer in self.n2_server.gnb_sessions.items():
            peername = writer.get_extra_info("peername") if hasattr(writer, "get_extra_info") else None
            dst_ip = peername[0] if peername else "127.0.0.2"
            asyncio.create_task(self.n2_server._send_pdu(writer, paging_pdu, dst_ip, "Paging", gnb_id=gnb_id))

        clock = getattr(self.n2_server, "clock", None)
        if clock and hasattr(clock, "call_later"):
            ctx.paging_timer_handle = clock.call_later(6000, lambda: self._on_t3513_expired(ctx))
        logger.info(f"AMF: Triggered NGAP Paging for 5G-S-TMSI 0x{fiveg_s_tmsi:012x}")

    def _on_t3513_expired(self, ctx: Any) -> None:
        """Paging timer T3513 expired without receiving Service Request."""
        logger.warning(f"AMF: Paging timer T3513 expired for UE SUPI={getattr(ctx, 'supi', '')}")
        ctx.paging_timed_out = True

    async def activate_up_connection(
        self,
        supi: str,
        pdu_session_id: int = 1,
        gnb_teid_dl: Optional[int] = None,
        gnb_ip: str = "127.0.0.2",
    ) -> None:
        """Activate UP connection for PDU session by sending modify request with upCnxState: ACTIVATED."""
        sess_dict = self.sessions.get((supi, pdu_session_id), {})
        ref = sess_dict.get("sm_context_ref") if isinstance(sess_dict, dict) else sess_dict
        if not ref:
            for (s, p), r in self.sessions.items():
                if s == supi:
                    ref = r.get("sm_context_ref") if isinstance(r, dict) else r
                    break
        if not ref:
            ref = "default"

        url = f"{self.smf_url}/nsmf-pdusession/v1/sm-contexts/{ref}/modify"
        client = await self._get_http_client()
        update_data: Dict[str, Any] = {"upCnxState": "ACTIVATED"}
        if gnb_teid_dl:
            update_data["gnb_teid_dl"] = gnb_teid_dl
            update_data["gnb_ip"] = gnb_ip
        try:
            async with client.post(
                url,
                json=update_data,
                headers={"Content-Type": "application/json"},
            ) as resp:
                if resp.status not in (200, 204):
                    logger.warning(f"AMF: SMF returned status {resp.status} on activate UP connection")
        except Exception as e:
            logger.warning(f"AMF failed to call SMF modify at {url}: {e}")
