"""AUSF UE Authentication (Nausf_UEAuthentication) SBI service (Task T2.2a, T2.2b per TS 29.509).

Binds HTTP/1.1 on 127.0.0.8:80.
Handles:
- POST /nausf-auth/v1/ue-authentications (Initiate authentication with UDM)
- PUT /nausf-auth/v1/ue-authentications/{authCtxId}/5g-aka-confirmation (Confirm RES*)
"""

import hashlib
import hmac
import json
import logging
import uuid
from binascii import unhexlify
from typing import Any, Callable, Dict, Optional

import aiohttp
from aiohttp import web

from emu5g.common.sbi import (
    SbiServer,
    format_http_request_bytes,
    make_problem_details,
    TracedConnector,
)
from emu5g.common.trace import make_trace_event
from emu5g.crypto.kdf import derive_k_seaf

logger = logging.getLogger(__name__)

AUSF_DEFAULT_IP = "127.0.0.8"
AUSF_DEFAULT_PORT = 80
UDM_BASE_URL = "http://127.0.0.9:80"


class AusfServer(SbiServer):
    """AUSF microservice providing Nausf_UEAuthentication API."""

    def __init__(
        self,
        host: str = AUSF_DEFAULT_IP,
        port: int = AUSF_DEFAULT_PORT,
        udm_url: str = UDM_BASE_URL,
        clock: Optional[Any] = None,
        run_id: Optional[str] = None,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        super().__init__("AUSF", host, port, clock=clock, run_id=run_id, trace_callback=trace_callback)
        self.udm_url = udm_url
        self.auth_contexts: Dict[str, Dict[str, Any]] = {}

        # Routes
        self.app.router.add_post(
            "/nausf-auth/v1/ue-authentications",
            self.initiate_authentication,
        )
        self.app.router.add_put(
            "/nausf-auth/v1/ue-authentications/{authCtxId}/5g-aka-confirmation",
            self.confirm_authentication,
        )

    async def initiate_authentication(self, request: web.Request) -> web.Response:
        """Handle POST /nausf-auth/v1/ue-authentications (TS 29.509 §5.2.2.2.2)."""
        try:
            req_json = await request.json()
        except Exception:
            prob = make_problem_details(400, "MALFORMED_JSON", "Request body is not valid JSON")
            self.trace_http_response(request, None, 400, "Bad Request", prob)
            return web.json_response(prob, status=400)

        supi_or_suci = req_json.get("supiOrSuci", "")
        snn = req_json.get("servingNetworkName", "")
        if not supi_or_suci or not snn:
            prob = make_problem_details(400, "MANDATORY_IE_MISSING", "supiOrSuci and servingNetworkName are required")
            self.trace_http_response(request, None, 400, "Bad Request", prob)
            return web.json_response(prob, status=400)

        # Call UDM
        udm_endpoint = f"{self.udm_url}/nudm-ueau/v1/{supi_or_suci}/security-information/generate-auth-data"
        udm_req_body = {
            "servingNetworkName": snn,
            "ausfInstanceId": str(uuid.uuid4()),
        }
        if "resynchronizationInfo" in req_json:
            udm_req_body["resynchronizationInfo"] = req_json["resynchronizationInfo"]

        udm_body_bytes = json.dumps(udm_req_body).encode("utf-8")
        wire_req = format_http_request_bytes("POST", f"/nudm-ueau/v1/{supi_or_suci}/security-information/generate-auth-data", "127.0.0.9:80", udm_body_bytes)

        conn = TracedConnector(
            local_addr=("127.0.0.8", 0),
            on_connect=lambda ep: self.trace_callback(
                make_trace_event(
                    run_id=self.run_id,
                    ts_sim_ms=self.clock.now_ms() if self.clock else 0,
                    src="AUSF",
                    dst="UDM",
                    iface="SBI",
                    proto="http",
                    name="POST generate-auth-data",
                    kind="msg",
                    raw_hex=wire_req.hex(),
                    plain_hex=wire_req.hex(),
                    l4={"proto": "tcp", "src": f"{ep[0]}:{ep[1]}", "dst": "127.0.0.9:80"},
                )
            ) if self.trace_callback else None
        )

        try:
            async with aiohttp.ClientSession(connector=conn) as session:
                async with session.post(udm_endpoint, json=udm_req_body, timeout=aiohttp.ClientTimeout(total=5.0)) as resp:
                    resp_json = await resp.json()
                    if resp.status != 200:
                        self.trace_http_response(request, None, resp.status, resp.reason or "Error", resp_json)
                        return web.json_response(resp_json, status=resp.status)
        except Exception as e:
            logger.error(f"AUSF: Failed to contact UDM: {e}")
            prob = make_problem_details(504, "UDM_GATEWAY_TIMEOUT", str(e))
            self.trace_http_response(request, None, 504, "Gateway Timeout", prob)
            return web.json_response(prob, status=504)

        # Process vector from UDM
        av = resp_json.get("authenticationVector", {})
        rand_hex = av.get("rand", "")
        autn_hex = av.get("autn", "")
        xres_star_hex = av.get("xresStar", "")
        kausf_hex = av.get("kausf", "")
        supi = resp_json.get("supi", "")

        rand_bytes = unhexlify(rand_hex)
        xres_star_bytes = unhexlify(xres_star_hex)
        kausf_bytes = unhexlify(kausf_hex)

        # Compute HXRES* (TS 33.501 Annex A.5) = SHA256(RAND || XRES*)[-16:]
        hxres_star = hashlib.sha256(rand_bytes + xres_star_bytes).digest()[-16:]

        # Compute K_SEAF (TS 33.501 Annex A.6)
        k_seaf = derive_k_seaf(kausf_bytes, snn)

        # Store context
        auth_ctx_id = str(uuid.uuid4())
        self.auth_contexts[auth_ctx_id] = {
            "authCtxId": auth_ctx_id,
            "supi": supi,
            "snn": snn,
            "rand": rand_bytes,
            "autn": autn_hex,
            "xresStar": xres_star_bytes,
            "kausf": kausf_bytes,
            "k_seaf": k_seaf,
            "hxres_star": hxres_star,
        }

        location = f"/nausf-auth/v1/ue-authentications/{auth_ctx_id}"
        resp_data = {
            "authType": "5G_AKA",
            "5gAuthData": {
                "rand": rand_hex,
                "autn": autn_hex,
                "hxresStar": hxres_star.hex(),
            },
            "_links": {
                "5g-aka": {
                    "href": f"{location}/5g-aka-confirmation"
                }
            },
        }

        headers = {"Location": location}
        self.trace_http_response(request, None, 201, "Created", resp_data, headers=headers)
        return web.json_response(resp_data, status=201, headers=headers)

    async def confirm_authentication(self, request: web.Request) -> web.Response:
        """Handle PUT /nausf-auth/v1/ue-authentications/{authCtxId}/5g-aka-confirmation (TS 29.509 §5.2.2.2.3)."""
        auth_ctx_id = request.match_info.get("authCtxId", "")
        # Single-use authentication context (TS 29.509)
        ctx = self.auth_contexts.pop(auth_ctx_id, None)
        if ctx is None:
            prob = make_problem_details(404, "CONTEXT_NOT_FOUND", f"Auth context {auth_ctx_id} not found")
            self.trace_http_response(request, None, 404, "Not Found", prob)
            return web.json_response(prob, status=404)

        try:
            req_json = await request.json()
        except Exception:
            prob = make_problem_details(400, "MALFORMED_JSON", "Request body is not valid JSON")
            self.trace_http_response(request, None, 400, "Bad Request", prob)
            return web.json_response(prob, status=400)

        res_star_hex = req_json.get("resStar", "")
        try:
            res_star_bytes = unhexlify(res_star_hex)
        except Exception:
            prob = make_problem_details(400, "INVALID_RES_STAR", "resStar must be hex string")
            self.trace_http_response(request, None, 400, "Bad Request", prob)
            return web.json_response(prob, status=400)

        xres_star_bytes = ctx["xresStar"]

        # Constant-time comparison
        if not hmac.compare_digest(res_star_bytes, xres_star_bytes):
            resp_data = {
                "authResult": "AUTHENTICATION_FAILURE",
                "supi": ctx["supi"],
            }
            self.trace_http_response(request, None, 200, "OK", resp_data)
            return web.json_response(resp_data, status=200)

        resp_data = {
            "authResult": "AUTHENTICATION_SUCCESS",
            "supi": ctx["supi"],
            "kseaf": ctx["k_seaf"].hex(),
        }

        self.trace_http_response(request, None, 200, "OK", resp_data)
        return web.json_response(resp_data, status=200)
