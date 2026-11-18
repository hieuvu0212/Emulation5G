"""USIM (Universal Subscriber Identity Module) implementation (Task T2.2a, T2.2b per TS 33.102, TS 33.501).

Implements 5G-AKA authentication on the UE:
- Verifies AUTN MAC-A (f1). On mismatch -> MAC failure (cause #20).
- Verifies SQN freshness. On replay/out-of-order -> Synch failure (cause #21) and computes AUTS (14 bytes).
- Calculates RES* (Annex A.4), K_AUSF (Annex A.2), K_SEAF (Annex A.6).
- Maintains internal state: SQN_MS, invalid flag.
"""

import hmac
import logging
from binascii import unhexlify
from pathlib import Path
from typing import Any, Dict, Optional, Union

import yaml

from emu5g.crypto.kdf import derive_k_ausf, derive_k_seaf, derive_res_star
from emu5g.crypto.milenage import f1, f1star, f2345, f5star

logger = logging.getLogger(__name__)


class Usim:
    """Simulated USIM card for 5G UE."""

    def __init__(
        self,
        supi: str = "imsi-001010000000001",
        k: Optional[bytes] = None,
        opc: Optional[bytes] = None,
        sqn_ms: int = 0,
        delta: int = 1 << 28,
        subscribers_path: str = "data/subscribers.yaml",
        imeisv: Optional[str] = None,
    ):
        if not supi:
            raise ValueError("USIM requires a non-empty SUPI")
        self.supi = supi
        self.is_valid = True
        self.sqn_ms = sqn_ms
        self.delta = delta
        self.imeisv: Optional[str] = imeisv

        if k is not None and opc is not None:
            self.k = k
            self.opc = opc
        else:
            self._load_from_yaml(subscribers_path)
            if imeisv is not None:
                self.imeisv = imeisv

    def _load_from_yaml(self, path: str) -> None:
        """Load K, OPc, SQN, and IMEISV for supi from subscribers YAML file."""
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"Subscribers file {path} not found")
        with open(p, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        for s in data.get("subscribers", []):
            if s.get("supi") == self.supi:
                if not s.get("k") or not s.get("opc"):
                    raise ValueError(f"Subscriber {self.supi} in {path} is missing required 'k' or 'opc'")
                self.k = unhexlify(s["k"])
                self.opc = unhexlify(s["opc"])
                self.sqn_ms = int(s.get("sqn", "000000000000"), 16)
                if s.get("imeisv"):
                    self.imeisv = str(s["imeisv"])
                elif self.imeisv is None:
                    raise ValueError(f"Subscriber {self.supi} in {path} is missing required 'imeisv' field")
                return
        raise KeyError(f"Subscriber {self.supi} not found in {path}")

    def authenticate(
        self,
        rand: bytes,
        autn: bytes,
        serving_network_name: Union[bytes, str],
    ) -> Dict[str, Any]:
        """Perform 5G-AKA authentication vector verification.
        
        Args:
            rand: 16-byte RAND from Authentication Request.
            autn: 16-byte AUTN from Authentication Request.
            serving_network_name: SNN string (e.g. '5G:mnc001.mcc001.3gppnetwork.org').
            
        Returns:
            Dict containing:
            - status: 'SUCCESS' | 'MAC_FAILURE' | 'SYNCH_FAILURE'
            - cause: int (20 for MAC failure, 21 for Synch failure)
            - res_star: 16-byte bytes (on SUCCESS)
            - auts: 14-byte bytes (on SYNCH_FAILURE)
            - k_seaf: 32-byte bytes (on SUCCESS)
        """
        if not self.is_valid:
            logger.warning(f"USIM for {self.supi} is marked invalid; rejecting authentication")
            return {"status": "INVALID_USIM", "cause": 20}

        # TS 24.501 §5.4.1.3.2: If network retransmits Authentication Request with same RAND,
        # reuse cached response instead of failing freshness check on already-updated SQN_MS.
        if (
            getattr(self, "_last_rand", None) == rand
            and getattr(self, "_last_auth_res", None) is not None
            and self._last_auth_res.get("status") == "SUCCESS"
        ):
            logger.info(f"USIM {self.supi}: Retransmitted RAND received, returning cached authentication response")
            return dict(self._last_auth_res)

        if len(rand) != 16:
            raise ValueError(f"RAND length must be 16 bytes, got {len(rand)}")
        if len(autn) != 16:
            raise ValueError(f"AUTN length must be 16 bytes, got {len(autn)}")

        # AUTN = (SQN ^ AK) [6] || AMF [2] || MAC-A [8]
        sqn_xor_ak = autn[:6]
        amf = autn[6:8]
        mac_a = autn[8:16]

        # 1. Compute Milenage
        res, ck, ik, ak = f2345(self.k, self.opc, rand)
        sqn = bytes(x ^ y for x, y in zip(sqn_xor_ak, ak))
        xmac = f1(self.k, self.opc, rand, sqn, amf)

        # 2. Check MAC-A
        if not hmac.compare_digest(xmac, mac_a):
            logger.warning(f"USIM {self.supi}: MAC failure! xmac={xmac.hex()} != mac_a={mac_a.hex()}")
            return {
                "status": "MAC_FAILURE",
                "cause": 20,
            }

        # Check separation bit (bit 0 of AMF, TS 33.501 §6.1.3.2)
        if not (amf[0] & 0x80):
            logger.warning(f"USIM {self.supi}: Non-5G authentication unacceptable! AMF separation bit 0 is 0: {amf.hex()}")
            return {
                "status": "NON_5G_AUTH_UNACCEPTABLE",
                "cause": 26,
            }

        # 3. Check SQN freshness
        sqn_int = int.from_bytes(sqn, "big")
        # TS 33.102 Annex C: SQN is fresh if SQN > SQN_MS (within wrap-around range)
        is_synch_failure = False
        if sqn_int <= self.sqn_ms:
            is_synch_failure = True
        elif (sqn_int - self.sqn_ms) > self.delta:
            is_synch_failure = True

        if is_synch_failure:
            logger.warning(
                f"USIM {self.supi}: Synch failure! Network SQN={sqn_int} <= USIM SQN_MS={self.sqn_ms} or diff > delta"
            )
            # Compute AUTS = (SQN_MS ^ AK*) || MAC-S
            ak_star = f5star(self.k, self.opc, rand)
            sqn_ms_bytes = self.sqn_ms.to_bytes(6, "big")
            conc_sqn_ms = bytes(x ^ y for x, y in zip(sqn_ms_bytes, ak_star))
            amf_star = b"\x00\x00"  # Dummy AMF* = 0x0000 per TS 33.102 §6.3.3
            mac_s = f1star(self.k, self.opc, rand, sqn_ms_bytes, amf_star)
            auts = conc_sqn_ms + mac_s

            return {
                "status": "SYNCH_FAILURE",
                "cause": 21,
                "auts": auts,
            }

        # Update SQN_MS on success
        self.sqn_ms = sqn_int

        # 4. Derive keys and RES*
        res_star = derive_res_star(ck, ik, serving_network_name, rand, res)
        k_ausf = derive_k_ausf(ck, ik, serving_network_name, sqn_xor_ak)
        k_seaf = derive_k_seaf(k_ausf, serving_network_name)

        logger.info(f"USIM {self.supi}: Authentication successful, derived RES*={res_star.hex()}")
        res_dict = {
            "status": "SUCCESS",
            "res_star": res_star,
            "k_ausf": k_ausf,
            "k_seaf": k_seaf,
            "sqn": sqn,
        }
        self._last_rand = rand
        self._last_auth_res = dict(res_dict)
        return res_dict
