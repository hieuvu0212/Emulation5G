"""PCF SBI HTTP Server implementing Npcf_SMPolicyControl (3GPP TS 29.512)."""

import asyncio
import logging
from typing import Any, Dict, Optional
import uuid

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
    ) -> None:
        self.host = host
        self.port = port
        self.app = web.Application()
        self.runner: Optional[web.AppRunner] = None
        self.site: Optional[web.TCPSite] = None
        self.policies: Dict[str, Dict[str, Any]] = {}

        self.app.router.add_post(
            "/npcf-smpolicycontrol/v1/sm-policies",
            self._handle_create_sm_policy,
        )

    async def _handle_create_sm_policy(self, request: web.Request) -> web.Response:
        """Handle POST /npcf-smpolicycontrol/v1/sm-policies."""
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)

        supi = data.get("supi", "")
        pdu_session_id = data.get("pduSessionId", 1)
        dnn = data.get("dnn", "internet")

        policy_id = str(uuid.uuid4())
        decision = make_sm_policy_decision(supi=supi, pdu_session_id=pdu_session_id, dnn=dnn)
        self.policies[policy_id] = decision

        headers = {"Location": f"/npcf-smpolicycontrol/v1/sm-policies/{policy_id}"}
        return web.json_response(decision, status=201, headers=headers)

    async def start(self) -> None:
        """Start the PCF HTTP server."""
        self.runner = web.AppRunner(self.app)
        await self.runner.setup()
        self.site = web.TCPSite(self.runner, self.host, self.port)
        await self.site.start()
        logger.info("PCF SBI listening on http://%s:%d", self.host, self.port)

    async def stop(self) -> None:
        """Stop the PCF HTTP server."""
        if self.runner:
            await self.runner.cleanup()
            self.runner = None
            self.site = None
