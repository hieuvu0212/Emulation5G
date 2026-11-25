"""PCF SBI HTTP Server implementing Npcf_SMPolicyControl (TS 29.512) and Npcf_PolicyAuthorization (TS 29.514)."""

import logging
from typing import Any, Callable, Dict, Optional, Tuple
import uuid

import aiohttp
from aiohttp import web

from emu5g.pcf.policy import make_sm_policy_decision

logger = logging.getLogger(__name__)

PCF_DEFAULT_IP = "127.0.0.9"
PCF_DEFAULT_PORT = 80


class PcfServer:
    """PCF SBI HTTP Server."""

    def __init__(
        self,
        host: str = PCF_DEFAULT_IP,
        port: int = PCF_DEFAULT_PORT,
        smf_url: Optional[str] = None,
        clock: Optional[Any] = None,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> None:
        self.host = host
        self.port = port
        self.url: str = f"http://{host}:{port}"
        self.smf_url = smf_url
        self.clock = clock
        self.trace_callback = trace_callback

        self.app = web.Application()
        self.runner: Optional[web.AppRunner] = None
        self.site: Optional[web.TCPSite] = None
        self._http_client: Optional[aiohttp.ClientSession] = None

        self.policies: Dict[str, Dict[str, Any]] = {}
        self.sm_policy_by_session: Dict[Tuple[str, int], Dict[str, Any]] = {}
        self.sm_policy_by_ip: Dict[str, Dict[str, Any]] = {}
        self.app_sessions: Dict[str, Dict[str, Any]] = {}

        self.app.router.add_post(
            "/npcf-smpolicycontrol/v1/sm-policies",
            self._handle_create_sm_policy,
        )
        self.app.router.add_post(
            "/npcf-policyauthorization/v1/app-sessions",
            self._handle_create_app_session,
        )
        self.app.router.add_post(
            "/npcf-policyauthorization/v1/app-sessions/{app_session_id}/delete",
            self._handle_delete_app_session,
        )
        self.app.router.add_delete(
            "/npcf-policyauthorization/v1/app-sessions/{app_session_id}",
            self._handle_delete_app_session,
        )

    async def _get_http_client(self) -> aiohttp.ClientSession:
        if self._http_client is None or self._http_client.closed:
            self._http_client = aiohttp.ClientSession(connector=aiohttp.TCPConnector(force_close=True))
        return self._http_client

    async def _handle_create_sm_policy(self, request: web.Request) -> web.Response:
        """Handle POST /npcf-smpolicycontrol/v1/sm-policies."""
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)

        supi = data.get("supi", "")
        pdu_session_id = int(data.get("pduSessionId", 1))
        dnn = data.get("dnn", "internet")
        ue_ip = data.get("ueIp")
        sm_context_ref = data.get("smContextRef")
        smf_url = data.get("smfUrl") or data.get("notificationUri") or self.smf_url

        policy_id = str(uuid.uuid4())
        decision = make_sm_policy_decision(supi=supi, pdu_session_id=pdu_session_id, dnn=dnn)
        rec = {
            "policy_id": policy_id,
            "supi": supi,
            "pdu_session_id": pdu_session_id,
            "ue_ip": ue_ip,
            "sm_context_ref": sm_context_ref,
            "smf_url": smf_url,
            "decision": decision,
        }
        self.policies[policy_id] = decision
        if supi:
            self.sm_policy_by_session[(supi, pdu_session_id)] = rec
        if ue_ip:
            self.sm_policy_by_ip[ue_ip] = rec

        headers = {"Location": f"/npcf-smpolicycontrol/v1/sm-policies/{policy_id}"}
        return web.json_response(decision, status=201, headers=headers)

    def _resolve_sm_binding(self, data: Dict[str, Any]) -> Tuple[Optional[str], Optional[str], str, int]:
        supi = data.get("supi")
        pdu_id = int(data.get("pduSessionId", 1))
        ue_ip = data.get("ueIp") or data.get("framedIp") or data.get("ip")

        rec: Optional[Dict[str, Any]] = None
        if supi and (supi, pdu_id) in self.sm_policy_by_session:
            rec = self.sm_policy_by_session[(supi, pdu_id)]
        elif ue_ip and ue_ip in self.sm_policy_by_ip:
            rec = self.sm_policy_by_ip[ue_ip]
        elif supi:
            for (s_supi, _), r in self.sm_policy_by_session.items():
                if s_supi == supi:
                    rec = r
                    break
        elif self.sm_policy_by_session:
            rec = list(self.sm_policy_by_session.values())[-1]

        smf_url = data.get("smfUrl") or (rec.get("smf_url") if rec else None) or self.smf_url
        sm_ref = data.get("smContextRef") or (rec.get("sm_context_ref") if rec else None) or "by-supi"
        resolved_supi = supi or (rec.get("supi") if rec else "") or ""
        resolved_pdu = int(data.get("pduSessionId", rec.get("pdu_session_id", 1) if rec else 1))
        return smf_url, sm_ref, resolved_supi, resolved_pdu

    async def _notify_smf(self, smf_url: str, sm_ref: str, payload: Dict[str, Any]) -> bool:
        url = f"{smf_url}/nsmf-pdusession/v1/sm-contexts/{sm_ref}/sm-policy-notify"
        client = await self._get_http_client()
        try:
            async with client.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=5.0)) as resp:
                logger.info("PCF: Notified SMF %s -> HTTP %d", url, resp.status)
                return resp.status in (200, 204)
        except Exception as exc:
            logger.warning("PCF: Failed to notify SMF at %s: %s", url, exc)
            return False

    async def _handle_create_app_session(self, request: web.Request) -> web.Response:
        """Handle POST /npcf-policyauthorization/v1/app-sessions (TS 29.514 N5)."""
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)

        app_session_id = str(uuid.uuid4())
        five_qi = int(data.get("fiveQi", 1))
        qfi = int(data.get("qfi", 2))
        gbr_kbps = int(data.get("gbrKbps", 64))
        dl_mbps = int(data.get("dlMbps", 64))
        ul_mbps = int(data.get("ulMbps", 64))

        smf_url, sm_ref, supi, pdu_id = self._resolve_sm_binding(data)
        self.app_sessions[app_session_id] = {
            "app_session_id": app_session_id,
            "supi": supi,
            "pdu_session_id": pdu_id,
            "sm_context_ref": sm_ref,
            "smf_url": smf_url,
            "five_qi": five_qi,
            "qfi": qfi,
            "gbr_kbps": gbr_kbps,
        }

        if smf_url and sm_ref:
            await self._notify_smf(
                smf_url,
                sm_ref,
                {
                    "action": "ADD_QOS_FLOW",
                    "supi": supi,
                    "pduSessionId": pdu_id,
                    "fiveQi": five_qi,
                    "qfi": qfi,
                    "gbrKbps": gbr_kbps,
                    "dlMbps": dl_mbps,
                    "ulMbps": ul_mbps,
                    "deleteRule": False,
                },
            )

        headers = {"Location": f"/npcf-policyauthorization/v1/app-sessions/{app_session_id}"}
        return web.json_response(
            {"appSessionId": app_session_id, "fiveQi": five_qi, "qfi": qfi},
            status=201,
            headers=headers,
        )

    async def _handle_delete_app_session(self, request: web.Request) -> web.Response:
        """Handle POST .../delete or DELETE /npcf-policyauthorization/v1/app-sessions/{id}."""
        app_session_id = request.match_info.get("app_session_id", "")
        sess = self.app_sessions.pop(app_session_id, None)
        if not sess:
            return web.json_response({"error": "AppSession not found"}, status=404)

        smf_url = sess.get("smf_url") or self.smf_url
        sm_ref = sess.get("sm_context_ref") or "by-supi"
        if smf_url and sm_ref:
            await self._notify_smf(
                smf_url,
                sm_ref,
                {
                    "action": "REMOVE_QOS_FLOW",
                    "supi": sess.get("supi", ""),
                    "pduSessionId": sess.get("pdu_session_id", 1),
                    "fiveQi": sess.get("five_qi", 1),
                    "qfi": sess.get("qfi", 2),
                    "deleteRule": True,
                },
            )
        return web.Response(status=204)

    async def start(self) -> None:
        """Start the PCF HTTP server."""
        self.runner = web.AppRunner(self.app)
        await self.runner.setup()
        self.site = web.TCPSite(self.runner, self.host, self.port)
        await self.site.start()
        if self.port == 0 and self.site._server and self.site._server.sockets:
            self.port = self.site._server.sockets[0].getsockname()[1]
        self.url = f"http://{self.host}:{self.port}"
        logger.info("PCF SBI listening on %s", self.url)

    async def stop(self) -> None:
        """Stop the PCF HTTP server."""
        if self._http_client and not self._http_client.closed:
            await self._http_client.close()
            self._http_client = None
        if self.runner:
            await self.runner.cleanup()
            self.runner = None
            self.site = None
