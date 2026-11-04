"""SUCI (Subscription Concealed Identifier) builder and parser (TS 23.003 §2.2 / TS 24.501 §9.11.3.4 / TS 33.501 Annex C).

Supports:
- Null protection scheme (scheme_id = 0) with clear-text MSIN in BCD format.
- ECIES Profile A protection scheme (scheme_id = 1, Curve25519 / AES-128-CTR / HMAC-SHA-256).
- Formatting for 5GS Mobile Identity (5GSID type 1: SUPI format 0: IMSI).
- Parsing raw 5GSID bytes, hex strings, and NAI format (suci-0-...).
"""

from binascii import hexlify, unhexlify
import hashlib
import hmac
import re
import secrets
from typing import Any, Dict, Optional, Tuple, Union

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from pycrate_mobile import TS24501_IE as IE

# Normative Home Network Public Key for Profile A from 3GPP TS 33.501 Annex C.4.3.1
DEFAULT_HN_PUB_KEY_HEX = "5a8d38864820197c3394b92613b20b91633cbd897119273bf8e4a6f4eec0a650"


def ansi_x963_kdf(shared_secret: bytes, shared_info: bytes, key_data_len: int = 64) -> bytes:
    """ANSI-X9.63-KDF using SHA-256 (TS 33.501 Annex C.3.4.1 / SEC 1 §5.6.1).
    
    KDF(shared_secret, shared_info) = SHA-256(shared_secret || counter || shared_info)
    where counter is 4-byte big-endian integer starting at 1.
    """
    key_data = bytearray()
    counter = 1
    while len(key_data) < key_data_len:
        c_bytes = counter.to_bytes(4, "big")
        key_data.extend(hashlib.sha256(shared_secret + c_bytes + shared_info).digest())
        counter += 1
    return bytes(key_data[:key_data_len])


def msin_to_bcd(msin: str) -> bytes:
    """Encode decimal MSIN digits to packed BCD per TS 33.501 Annex C.3.1.
    
    Pairs of digits are swapped within each byte (low nibble = digit 2k, high nibble = digit 2k+1).
    If odd length, the trailing high nibble is padded with 0x0F (filler).
    """
    clean_msin = "".join(c for c in str(msin) if c.isdigit())
    b = bytearray()
    for i in range(0, len(clean_msin), 2):
        d1 = int(clean_msin[i], 16)
        d2 = int(clean_msin[i + 1], 16) if i + 1 < len(clean_msin) else 0x0F
        b.append((d2 << 4) | d1)
    return bytes(b)


def bcd_to_msin(bcd: bytes) -> str:
    """Decode packed BCD bytes back to MSIN string per TS 33.501 Annex C.3.1."""
    digits = []
    for byte in bcd:
        d1 = byte & 0x0F
        d2 = (byte >> 4) & 0x0F
        digits.append(f"{d1:x}")
        if d2 != 0x0F:
            digits.append(f"{d2:x}")
    return "".join(digits)


def encrypt_suci_profile_a(
    msin: str,
    hn_pub_bytes: bytes,
    ephemeral_priv_override: Optional[bytes] = None,
) -> Tuple[bytes, bytes]:
    """Encrypt MSIN using ECIES Profile A (TS 33.501 Annex C.3.4.1).
    
    Returns:
        (scheme_output, eph_pub_bytes)
        where scheme_output = eph_pub (32) || ciphertext (len(msin_bcd)) || mac_tag (8).
    """
    if ephemeral_priv_override is not None:
        eph_priv = X25519PrivateKey.from_private_bytes(ephemeral_priv_override)
    else:
        eph_priv = X25519PrivateKey.generate()

    eph_pub = eph_priv.public_key()
    eph_pub_bytes = eph_pub.public_bytes_raw()

    hn_pub = X25519PublicKey.from_public_bytes(hn_pub_bytes)
    shared_secret = eph_priv.exchange(hn_pub)

    # ANSI-X9.63-KDF with SharedInfo1 = eph_pub_bytes (32 bytes raw)
    kdf_out = ansi_x963_kdf(shared_secret, eph_pub_bytes, 64)
    enc_key = kdf_out[:16]
    icb = kdf_out[16:32]
    mac_key = kdf_out[32:64]

    # Plaintext = packed BCD MSIN
    scheme_input = msin_to_bcd(msin)

    # AES-128-CTR encryption with ICB as initial counter
    cipher = Cipher(algorithms.AES(enc_key), modes.CTR(icb))
    encryptor = cipher.encryptor()
    ciphertext = encryptor.update(scheme_input) + encryptor.finalize()

    # HMAC-SHA-256 over ciphertext, truncate to 8 bytes
    mac_tag = hmac.new(mac_key, ciphertext, hashlib.sha256).digest()[:8]

    scheme_output = eph_pub_bytes + ciphertext + mac_tag
    return scheme_output, eph_pub_bytes


def build_suci_null(
    mcc: str = "001",
    mnc: str = "01",
    msin: str = "0000000001",
    routing_ind: str = "0000",
) -> bytes:
    """Build raw bytes of a 5GS Mobile Identity containing null-scheme SUCI."""
    mcc = str(mcc).zfill(3)
    mnc = str(mnc).zfill(2) if len(str(mnc)) <= 2 else str(mnc)
    plmn_str = mcc + mnc
    routing_ind = str(routing_ind).zfill(4)
    msin = str(msin)

    suci_imsi = IE._SUCI_IMSI()
    suci_imsi[0].encode(plmn_str)
    suci_imsi[1].encode(routing_ind)
    suci_imsi[3].set_val(0)  # ProtSchemeID: Null scheme
    suci_imsi[4].set_val(0)  # HNPKID: 0
    suci_imsi[5].get_alt().encode(msin)

    # Prepend 5GS Mobile Identity header: Fmt=0 (IMSI), Type=1 (SUPI)
    fgsid_hdr = bytes([0x01])
    return fgsid_hdr + suci_imsi.to_bytes()


def build_suci_profile_a(
    mcc: str = "001",
    mnc: str = "01",
    msin: str = "0000000001",
    routing_ind: str = "0000",
    hn_pub_bytes: Optional[bytes] = None,
    hnpk_id: int = 1,
    ephemeral_priv_override: Optional[bytes] = None,
) -> bytes:
    """Build raw bytes of a 5GS Mobile Identity containing ECIES Profile A SUCI."""
    mcc = str(mcc).zfill(3)
    mnc = str(mnc).zfill(2) if len(str(mnc)) <= 2 else str(mnc)
    plmn_str = mcc + mnc
    routing_ind = str(routing_ind).zfill(4)

    if hn_pub_bytes is None:
        hn_pub_bytes = unhexlify(DEFAULT_HN_PUB_KEY_HEX)

    scheme_output, eph_pub_bytes = encrypt_suci_profile_a(
        msin=msin,
        hn_pub_bytes=hn_pub_bytes,
        ephemeral_priv_override=ephemeral_priv_override,
    )

    ciphertext = scheme_output[32:-8]
    mac_tag = scheme_output[-8:]

    suci_imsi = IE._SUCI_IMSI()
    suci_imsi[0].encode(plmn_str)
    suci_imsi[1].encode(routing_ind)
    suci_imsi[3].set_val(1)  # ProtSchemeID: 1 (ECIES Profile A)
    suci_imsi[4].set_val(hnpk_id)

    alt = suci_imsi[5].get_alt()
    alt["ECCEphemPK"].set_val(eph_pub_bytes)
    alt["CipherText"].set_val(ciphertext)
    alt["MAC"].set_val(mac_tag)

    fgsid_hdr = bytes([0x01])
    return fgsid_hdr + suci_imsi.to_bytes()


def build_suci(
    mcc: str = "001",
    mnc: str = "01",
    msin: str = "0000000001",
    routing_ind: str = "0000",
    protection_scheme: str = "null",
    hn_pub_bytes: Optional[bytes] = None,
    hnpk_id: int = 1,
    ephemeral_priv_override: Optional[bytes] = None,
) -> bytes:
    """General SUCI builder supporting 'null' and 'profileA'."""
    scheme_str = str(protection_scheme).lower()
    if scheme_str in ("profilea", "profile_a", "1"):
        return build_suci_profile_a(
            mcc=mcc,
            mnc=mnc,
            msin=msin,
            routing_ind=routing_ind,
            hn_pub_bytes=hn_pub_bytes,
            hnpk_id=hnpk_id,
            ephemeral_priv_override=ephemeral_priv_override,
        )
    return build_suci_null(
        mcc=mcc,
        mnc=mnc,
        msin=msin,
        routing_ind=routing_ind,
    )


def parse_suci(data: Union[bytes, str]) -> Dict[str, Any]:
    """Parse SUCI from raw 5GS Mobile Identity bytes, hex string, or NAI format string.
    
    Returns:
        Dict with keys: fmt, identity_type, mcc, mnc, routing_ind, scheme_id, hnpkid,
                        msin (if scheme 0), supi (if scheme 0),
                        scheme_output_hex (if scheme 1), eph_pub_hex, ciphertext_hex, mac_tag_hex,
                        raw_hex.
    """
    if isinstance(data, str):
        # Check for NAI format: suci-0-mcc-mnc-routingInd-protectionScheme-hnpkId-schemeOutput
        if data.startswith("suci-"):
            parts = data.split("-")
            if len(parts) >= 8:
                fmt = int(parts[1])
                mcc = parts[2]
                mnc = parts[3]
                routing_ind = parts[4]
                scheme_id = int(parts[5])
                hnpkid = int(parts[6])
                scheme_out = parts[7]
                msin = scheme_out if scheme_id == 0 else None
                supi = f"imsi-{mcc}{mnc}{msin}" if scheme_id == 0 else None
                return {
                    "fmt": fmt,
                    "identity_type": 1,
                    "mcc": mcc,
                    "mnc": mnc,
                    "routing_ind": routing_ind,
                    "scheme_id": scheme_id,
                    "hnpkid": hnpkid,
                    "msin": msin,
                    "supi": supi,
                    "scheme_output_hex": scheme_out if scheme_id != 0 else None,
                    "raw_hex": "",
                }
        try:
            data = unhexlify(data)
        except Exception:
            raise ValueError(f"Invalid SUCI string representation: {data}")

    if len(data) < 8:
        raise ValueError(f"SUCI data too short: {len(data)} bytes")

    hdr = data[0]
    fmt = (hdr >> 4) & 0x07
    id_type = hdr & 0x07

    suci_body = data[1:]
    suci_imsi = IE._SUCI_IMSI()
    suci_imsi.from_bytes(suci_body)

    plmn = suci_imsi[0].decode()
    mcc = plmn[:3]
    mnc = plmn[3:]
    routing_ind = suci_imsi[1].decode()
    scheme_id = suci_imsi[3].get_val()
    hnpkid = suci_imsi[4].get_val()

    outp = ""
    eph_pub_hex = None
    ciphertext_hex = None
    mac_tag_hex = None
    scheme_out_hex = None
    msin = None
    supi = None

    if scheme_id == 0:
        outp = suci_imsi[5].get_alt().decode()
        msin = outp
        supi = f"imsi-{mcc}{mnc}{msin}"
    elif scheme_id == 1:
        alt = suci_imsi[5].get_alt()
        eph_pub_bytes = alt["ECCEphemPK"].to_bytes()
        ciphertext_bytes = alt["CipherText"].to_bytes()
        mac_tag_bytes = alt["MAC"].to_bytes()
        scheme_out_bytes = eph_pub_bytes + ciphertext_bytes + mac_tag_bytes

        eph_pub_hex = eph_pub_bytes.hex()
        ciphertext_hex = ciphertext_bytes.hex()
        mac_tag_hex = mac_tag_bytes.hex()
        scheme_out_hex = scheme_out_bytes.hex()
    else:
        outp = suci_imsi[5].get_alt().to_bytes().hex()
        scheme_out_hex = outp

    return {
        "fmt": fmt,
        "identity_type": id_type,
        "mcc": mcc,
        "mnc": mnc,
        "routing_ind": routing_ind,
        "scheme_id": scheme_id,
        "hnpkid": hnpkid,
        "msin": msin,
        "supi": supi,
        "eph_pub_hex": eph_pub_hex,
        "ciphertext_hex": ciphertext_hex,
        "mac_tag_hex": mac_tag_hex,
        "scheme_output_hex": scheme_out_hex,
        "raw_hex": data.hex(),
    }


def suci_to_nai(suci_data: Union[bytes, Dict[str, Any]]) -> str:
    """Format SUCI dictionary or bytes as 3GPP TS 23.003 §2.2 NAI string."""
    if isinstance(suci_data, bytes):
        d = parse_suci(suci_data)
    else:
        d = suci_data
    out_val = d.get("msin") if d["scheme_id"] == 0 else d.get("scheme_output_hex", "")
    return f"suci-{d['fmt']}-{d['mcc']}-{d['mnc']}-{d['routing_ind']}-{d['scheme_id']}-{d['hnpkid']}-{out_val}"
