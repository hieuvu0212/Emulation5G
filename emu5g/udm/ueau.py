"""UDM UE Authentication (Nudm_UEAU) SBI service (Task T2.2a, T2.2b per TS 29.503 §5.2.2.2).

Binds HTTP/1.1 on 127.0.0.9:80.
Generates 5G_HE_AKA authentication vectors using Milenage and 3GPP KDF:
- Resource: POST /nudm-ueau/v1/{supiOrSuci}/security-information/generate-auth-data
- Supports SUPI / SUCI identification.
- Milenage f1..f5 with 5G separation bit AMF=0x8000.
- XRES* and K_AUSF generation.
- Increments SQN.
- Handles synch failure resynchronization (T2.2b).
"""

import hmac
import json
import logging
import re
import secrets
from binascii import hexlify, unhexlify
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

import yaml
from aiohttp import web

from emu5g.common.sbi import SbiServer, make_problem_details
from emu5g.crypto.kdf import derive_k_ausf, derive_res_star
from emu5g.crypto.milenage import f1, f1star, f2345, f5star
from emu5g.nas.suci import parse_suci
from emu5g.udm.sidf import SubscriptionIdentifierDeconcealingFunction

logger = logging.getLogger(__name__)

UDM_DEFAULT_IP = "127.0.0.9"
UDM_DEFAULT_PORT = 80
SUPI_OR_SUCI_REGEX = re.compile(r"^(suci-.*|imsi-\d{5,15}|[0-9a-fA-F]{16,})$")


def mask_supi(supi: Optional[str]) -> str:
    """Mask last 6 characters of SUPI to prevent leaking IMSI/SUPI in logs and errors."""
    if not supi:
        return "******"
    if len(supi) <= 6:
        return "******"
    return supi[:-6] + "******"


class UdmServer(SbiServer):
    """UDM microservice providing Nudm_UEAU API."""

    def __init__(
        self,
        host: str = UDM_DEFAULT_IP,
        port: int = UDM_DEFAULT_PORT,
        subscribers_path: str = "data/subscribers.yaml",
        keys_dir: str = "data/hn_keys",
        clock: Optional[Any] = None,
        run_id: Optional[str] = None,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        super().__init__("UDM", host, port, clock=clock, run_id=run_id, trace_callback=trace_callback)
        self.subscribers_path = subscribers_path
        self.keys_dir = keys_dir
        self.sidf = SubscriptionIdentifierDeconcealingFunction(keys_dir=keys_dir)
        self.subscribers: Dict[str, Dict[str, Any]] = {}
        self.injected_rand: Optional[bytes] = None
        self._load_subscribers()

        # Routes
        self.app.router.add_post(
            "/nudm-ueau/v1/{supiOrSuci}/security-information/generate-auth-data",
            self.generate_auth_data,
        )

    def _load_subscribers(self) -> None:
        """Load subscriber database from YAML."""
        p = Path(self.subscribers_path)
        if not p.exists():
            logger.warning(f"UDM: Subscribers file {self.subscribers_path} not found")
            return
        with open(p, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        subs = data.get("subscribers", [])
        for s in subs:
            supi = s.get("supi")
            if supi:
                self.subscribers[supi] = dict(s)
        logger.info(f"UDM: Loaded {len(self.subscribers)} subscribers")

    async def generate_auth_data(self, request: web.Request) -> web.Response:
        """Handle POST generate-auth-data (TS 29.503 §5.2.2.2.2)."""
        supi_or_suci = request.match_info.get("supiOrSuci", "")

        # Defensive validation
        if not SUPI_OR_SUCI_REGEX.match(supi_or_suci):
            prob = make_problem_details(400, "INVALID_SUPI_OR_SUCI", f"Malformed identifier: {supi_or_suci}")
            self.trace_http_response(request, None, 400, "Bad Request", prob)
            return web.json_response(prob, status=400)

        try:
            req_json = await request.json()
        except Exception:
            prob = make_problem_details(400, "MALFORMED_JSON", "Request body is not valid JSON")
            self.trace_http_response(request, None, 400, "Bad Request", prob)
            return web.json_response(prob, status=400)

        snn = req_json.get("servingNetworkName", "")
        if not snn:
            prob = make_problem_details(400, "MANDATORY_IE_MISSING", "servingNetworkName is required")
            self.trace_http_response(request, None, 400, "Bad Request", prob)
            return web.json_response(prob, status=400)

        # Resolve SUPI
        supi: Optional[str] = None
        if supi_or_suci.startswith("suci-") or (len(supi_or_suci) > 15 and not supi_or_suci.startswith("imsi-")):
            try:
                supi = self.sidf.deconceal_suci(supi_or_suci)
            except Exception as e:
                prob = make_problem_details(400, "SUCI_DECONCEAL_ERROR", str(e))
                self.trace_http_response(request, None, 400, "Bad Request", prob)
                return web.json_response(prob, status=400)
        else:
            supi = supi_or_suci

        if not supi or supi not in self.subscribers:
            masked = mask_supi(supi)
            logger.info(f"UDM: Subscriber {masked} not found")
            prob = make_problem_details(404, "USER_NOT_FOUND", f"Subscriber {masked} not found in UDM")
            self.trace_http_response(request, None, 404, "Not Found", prob)
            return web.json_response(prob, status=404)

        sub = self.subscribers[supi]
        k = unhexlify(sub["k"])
        opc = unhexlify(sub["opc"])
        amf_bytes = unhexlify(sub.get("amf", "8000"))

        # Check for resynchronization info (T2.2b Synch Failure)
        resync_info = req_json.get("resynchronizationInfo")
        if resync_info:
            try:
                resync_rand = unhexlify(resync_info["rand"])
                auts = unhexlify(resync_info["auts"])
                if len(auts) != 14:
                    raise ValueError(f"AUTS length must be 14, got {len(auts)}")

                # AUTS = (SQN_MS ^ AK*) || MAC-S
                conc_sqn_ms = auts[:6]
                mac_s = auts[6:14]

                ak_star = f5star(k, opc, resync_rand)
                sqn_ms = bytes(x ^ y for x, y in zip(conc_sqn_ms, ak_star))

                # Dummy AMF* = 0x0000 per TS 33.102 §6.3.3
                amf_star = b"\x00\x00"
                xmac_s = f1star(k, opc, resync_rand, sqn_ms, amf_star)

                if not hmac.compare_digest(mac_s, xmac_s):
                    prob = make_problem_details(403, "SYNCH_FAILURE_REJECT", "MAC-S verification failed")
                    self.trace_http_response(request, None, 403, "Forbidden", prob)
                    return web.json_response(prob, status=403)

                # Resynchronization success: update SQN to SQN_MS
                sub["sqn"] = sqn_ms.hex()
                logger.info(f"UDM: Resynchronized SQN for {mask_supi(supi)} to {sub['sqn']}")
            except Exception as e:
                prob = make_problem_details(403, "SYNCH_FAILURE_REJECT", str(e))
                self.trace_http_response(request, None, 403, "Forbidden", prob)
                return web.json_response(prob, status=403)

        # Generate RAND
        rand = self.injected_rand or secrets.token_bytes(16)

        # Retrieve and increment SQN
        sqn_int = int(sub.get("sqn", "000000000001"), 16)
        sqn_int += 1
        sub["sqn"] = f"{sqn_int:012x}"
        sqn_bytes = unhexlify(sub["sqn"])

        # Compute Milenage vector
        res, ck, ik, ak = f2345(k, opc, rand)
        mac_a = f1(k, opc, rand, sqn_bytes, amf_bytes)

        sqn_xor_ak = bytes(x ^ y for x, y in zip(sqn_bytes, ak))
        autn = sqn_xor_ak + amf_bytes + mac_a

        # 5G KDF
        xres_star = derive_res_star(ck, ik, snn, rand, res)
        kausf = derive_k_ausf(ck, ik, snn, sqn_xor_ak)

        resp_data = {
            "authType": "5G_AKA",
            "authenticationVector": {
                "avType": "5G_HE_AKA",
                "rand": rand.hex(),
                "autn": autn.hex(),
                "xresStar": xres_star.hex(),
                "kausf": kausf.hex(),
            },
            "supi": supi,
        }

        self.trace_http_response(request, None, 200, "OK", resp_data)
        return web.json_response(resp_data, status=200)
