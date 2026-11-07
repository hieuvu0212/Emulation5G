"""Subscription Identifier De-concealing Function (SIDF) in UDM (TS 33.501 §6.12 / Annex C.3).

De-conceals SUCI to restore SUPI (IMSI) for 5G Core:
- Loads Home Network Private Keys securely from data/hn_keys/.
- Supports Null scheme (scheme_id = 0) and ECIES Profile A (scheme_id = 1).
- Profile A security safeguards:
  * Strict MAC verification with constant-time hmac.compare_digest before any decryption.
  * Rejects corrupted MAC or ciphertext immediately without decrypting (padding oracle resistance).
  * Validates Home Network Public Key ID against provisioned keys.
"""

from binascii import hexlify, unhexlify
import hashlib
import hmac
import json
import logging
from pathlib import Path
from typing import Any, Dict, Optional, Union

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
import yaml

from emu5g.nas.suci import ansi_x963_kdf, bcd_to_msin, parse_suci

logger = logging.getLogger(__name__)


class SubscriptionIdentifierDeconcealingFunction:
    """SIDF component of UDM responsible for SUCI de-concealment."""

    def __init__(self, keys_dir: str = "data/hn_keys"):
        self.keys_dir = Path(keys_dir)
        self.keys: Dict[int, Dict[str, Any]] = {}
        self._load_keys()

    def _load_keys(self) -> None:
        """Load Home Network private keys from configuration."""
        # 1. Try keys.yaml
        yaml_path = self.keys_dir / "keys.yaml"
        if yaml_path.exists():
            try:
                with open(yaml_path, "r", encoding="utf-8") as f:
                    data = yaml.safe_load(f)
                for k in data.get("keys", []):
                    kid = int(k["id"])
                    self.keys[kid] = {
                        "scheme": int(k.get("scheme", 1)),
                        "priv_bytes": unhexlify(k["private_key"]),
                        "pub_bytes": unhexlify(k["public_key"]) if "public_key" in k else None,
                    }
            except Exception as e:
                logger.warning(f"SIDF: Failed loading keys from {yaml_path}: {e}")

        # 2. Try individual json files (e.g. 1.json)
        if self.keys_dir.exists():
            for json_path in self.keys_dir.glob("*.json"):
                try:
                    with open(json_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    kid = int(data.get("id", json_path.stem))
                    if kid not in self.keys and "private_key" in data:
                        self.keys[kid] = {
                            "scheme": int(data.get("scheme", 1)),
                            "priv_bytes": unhexlify(data["private_key"]),
                            "pub_bytes": unhexlify(data["public_key"]) if "public_key" in data else None,
                        }
                except Exception as e:
                    logger.warning(f"SIDF: Failed loading key file {json_path}: {e}")

        logger.info(f"SIDF: Loaded {len(self.keys)} Home Network keys")

    def add_key(
        self,
        key_id: int,
        priv_bytes: bytes,
        scheme: int = 1,
        pub_bytes: Optional[bytes] = None,
    ) -> None:
        """Add or override a Home Network key pair in-memory (useful for unit tests)."""
        self.keys[int(key_id)] = {
            "scheme": scheme,
            "priv_bytes": priv_bytes,
            "pub_bytes": pub_bytes,
        }

    def deconceal(
        self,
        scheme_output: bytes,
        hnpk_id: int,
        mcc: str,
        mnc: str,
        scheme_id: int = 1,
    ) -> str:
        """De-conceal scheme_output to permanent SUPI string (imsi-MCCMNCMSIN).
        
        Args:
            scheme_output: Ephemeral public key (32) || ciphertext (N) || MAC (8)
            hnpk_id: Home Network Public Key ID
            mcc: Mobile Country Code (3 digits)
            mnc: Mobile Network Code (2 or 3 digits)
            scheme_id: 1 for Profile A
        """
        if scheme_id == 0:
            msin_hex = scheme_output.hex()
            if msin_hex.endswith("f") or msin_hex.endswith("F"):
                msin_hex = msin_hex[:-1]
            return f"imsi-{mcc}{mnc}{msin_hex}"

        if scheme_id == 1:
            if hnpk_id not in self.keys:
                raise ValueError(f"Unknown Home Network Public Key Identifier: {hnpk_id}")

            key_data = self.keys[hnpk_id]
            if key_data.get("scheme") and key_data["scheme"] not in ("ProfileA", "profileA", 1):
                raise ValueError(f"Home network key {hnpk_id} scheme mismatch: {key_data.get('scheme')}")
            priv_bytes = key_data["priv_bytes"]

            # Validate minimum length: 32 bytes eph_pub + at least 1 byte ciphertext + 8 bytes MAC = 41 bytes
            if len(scheme_output) < 41:
                raise ValueError(f"Profile A scheme output too short: {len(scheme_output)} bytes (min 41)")

            eph_pub_bytes = scheme_output[:32]
            mac_tag = scheme_output[-8:]
            ciphertext = scheme_output[32:-8]

            # Compute shared secret Z = X25519(hn_priv, eph_pub)
            hn_priv = X25519PrivateKey.from_private_bytes(priv_bytes)
            try:
                eph_pub = X25519PublicKey.from_public_bytes(eph_pub_bytes)
                shared_secret = hn_priv.exchange(eph_pub)
            except Exception as e:
                raise ValueError(f"X25519 key exchange failed: {e}")

            # KDF: ANSI-X9.63-KDF with SHA-256 and SharedInfo1 = eph_pub_bytes
            kdf_out = ansi_x963_kdf(shared_secret, eph_pub_bytes, 64)
            enc_key = kdf_out[:16]
            icb = kdf_out[16:32]
            mac_key = kdf_out[32:64]

            # Verify MAC tag first using constant-time comparison (anti-oracle)
            expected_mac = hmac.new(mac_key, ciphertext, hashlib.sha256).digest()[:8]
            if not hmac.compare_digest(mac_tag, expected_mac):
                raise ValueError("SUCI MAC verification failed: integrity compromised")

            # Decrypt ciphertext using AES-128-CTR with ICB as initial counter
            cipher = Cipher(algorithms.AES(enc_key), modes.CTR(icb))
            decryptor = cipher.decryptor()
            plaintext_bcd = decryptor.update(ciphertext) + decryptor.finalize()

            # Unpack BCD MSIN
            msin = bcd_to_msin(plaintext_bcd)
            return f"imsi-{mcc}{mnc}{msin}"

        raise ValueError(f"Unsupported SUCI protection scheme ID: {scheme_id}")

    def deconceal_suci(self, suci_data: Union[bytes, str, Dict[str, Any]]) -> str:
        """De-conceal SUCI from raw bytes, NAI string, or parsed dict."""
        if isinstance(suci_data, dict):
            d = suci_data
        else:
            d = parse_suci(suci_data)

        scheme_id = d["scheme_id"]
        if scheme_id == 0:
            if d.get("supi"):
                return d["supi"]
            return f"imsi-{d['mcc']}{d['mnc']}{d.get('msin', '')}"

        if scheme_id == 1:
            scheme_out_hex = d.get("scheme_output_hex")
            if not scheme_out_hex:
                raise ValueError("Missing scheme_output in Profile A SUCI")
            scheme_output = unhexlify(scheme_out_hex)
            return self.deconceal(
                scheme_output=scheme_output,
                hnpk_id=d["hnpkid"],
                mcc=d["mcc"],
                mnc=d["mnc"],
                scheme_id=1,
            )

        raise ValueError(f"Unsupported protection scheme ID: {scheme_id}")
