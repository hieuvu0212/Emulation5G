"""3GPP 128-NIA2 Integrity Protection Algorithm (3GPP TS 33.501 Annex D.2 / TS 33.401 Annex B.2.2).

128-NIA2 is based on AES-CMAC (NIST SP 800-38B, RFC 4493) with 128-bit key.
The input bitstream M is formed by:
    COUNT[0..31] || BEARER[0..4] || DIRECTION[0] || 0^26 || MESSAGE[0..length-1]
Total length in bits: 64 + bit_length.

If total length is a non-zero multiple of 128 bits, subkey K1 is XORed into the last block.
Otherwise, bit-level padding (a single '1' bit followed by the minimum number of '0' bits
to reach a 128-bit block boundary) is appended, and subkey K2 is XORed into the last block.

The 32 most significant bits (4 bytes) of the final CBC-MAC state represent MAC-I / NAS-MAC.
"""

from __future__ import annotations

import hmac
import struct
from typing import Optional, Tuple

from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

# Constant R128 for 128-bit block size AES-CMAC (NIST SP 800-38B)
_R128 = 0x87


def generate_subkeys(key: bytes) -> Tuple[bytes, bytes]:
    """Generate subkeys K1 and K2 for AES-CMAC per NIST SP 800-38B Section 6.1."""
    if not isinstance(key, (bytes, bytearray)):
        raise TypeError(f"Key must be bytes, got {type(key).__name__}")
    if len(key) != 16:
        raise ValueError(f"AES-128 key must be 16 bytes (128 bits), got {len(key)}")

    cipher = Cipher(algorithms.AES(bytes(key)), modes.ECB(), backend=default_backend())
    enc = cipher.encryptor()
    L = enc.update(b"\x00" * 16) + enc.finalize()
    L_int = int.from_bytes(L, "big")

    # K1 = L << 1 if MSB(L) == 0 else (L << 1) ^ R128
    if (L_int >> 127) == 0:
        k1_int = (L_int << 1) & ((1 << 128) - 1)
    else:
        k1_int = ((L_int << 1) & ((1 << 128) - 1)) ^ _R128

    # K2 = K1 << 1 if MSB(K1) == 0 else (K1 << 1) ^ R128
    if (k1_int >> 127) == 0:
        k2_int = (k1_int << 1) & ((1 << 128) - 1)
    else:
        k2_int = ((k1_int << 1) & ((1 << 128) - 1)) ^ _R128

    return k1_int.to_bytes(16, "big"), k2_int.to_bytes(16, "big")


def compute_nia2(
    key: bytes,
    count: int,
    bearer: int,
    direction: int,
    message: bytes,
    bit_length: Optional[int] = None,
) -> bytes:
    """Compute 4-byte 128-NIA2 MAC-I / NAS-MAC.

    Args:
        key: 16-byte (128-bit) integrity key (K_RRCint, K_NASint, or K_UPint).
        count: 32-bit unsigned integer COUNT (0 <= count < 2^32).
        bearer: 5-bit unsigned integer BEARER (0 <= bearer < 32).
        direction: 1-bit direction (0 for Uplink, 1 for Downlink).
        message: Input message bytes.
        bit_length: Optional message bit length. Defaults to len(message) * 8.

    Returns:
        4-byte (32-bit) MAC tag.
    """
    if not isinstance(key, (bytes, bytearray)):
        raise TypeError(f"Key must be bytes, got {type(key).__name__}")
    if len(key) != 16:
        raise ValueError(f"128-NIA2 key must be exactly 16 bytes, got {len(key)}")
    if not (0 <= count <= 0xFFFFFFFF):
        raise ValueError(f"COUNT must be 32-bit unsigned int (0..4294967295), got {count}")
    if not (0 <= bearer <= 31):
        raise ValueError(f"BEARER must be 5-bit unsigned int (0..31), got {bearer}")
    if direction not in (0, 1):
        raise ValueError(f"DIRECTION must be 0 (UL) or 1 (DL), got {direction}")
    if not isinstance(message, (bytes, bytearray)):
        raise TypeError(f"Message must be bytes, got {type(message).__name__}")

    msg_bytes = bytes(message)
    if bit_length is None:
        bit_length = len(msg_bytes) * 8
    else:
        if bit_length < 0:
            raise ValueError(f"bit_length cannot be negative, got {bit_length}")
        max_possible_bits = len(msg_bytes) * 8
        if bit_length > max_possible_bits:
            raise ValueError(
                f"bit_length ({bit_length}) exceeds available bytes length ({max_possible_bits})"
            )

    k1, k2 = generate_subkeys(key)

    # Prefix: COUNT (32 bits) || BEARER (5 bits) || DIRECTION (1 bit) || 0^26
    # Word 0: COUNT
    # Word 1: (BEARER << 27) | (DIRECTION << 26)
    w0 = count & 0xFFFFFFFF
    w1 = ((bearer & 0x1F) << 27) | ((direction & 1) << 26)
    prefix = struct.pack(">II", w0, w1)

    total_bits = 64 + bit_length
    n_blocks = (total_bits + 127) // 128
    if n_blocks == 0:
        n_blocks = 1

    # Format full bit stream
    prefix_bits = "".join(f"{b:08b}" for b in prefix)
    if bit_length > 0:
        msg_bits = "".join(f"{b:08b}" for b in msg_bytes)[:bit_length]
    else:
        msg_bits = ""
    full_bits = prefix_bits + msg_bits

    is_complete = (len(full_bits) > 0) and (len(full_bits) % 128 == 0)
    if not is_complete:
        pad_len = (n_blocks * 128) - len(full_bits)
        full_bits = full_bits + "1" + "0" * (pad_len - 1)
        sub_k = k2
    else:
        sub_k = k1

    raw_blocks = [
        bytes(int(full_bits[i : i + 8], 2) for i in range(b * 128, (b + 1) * 128, 8))
        for b in range(n_blocks)
    ]
    raw_blocks[-1] = bytes(a ^ b for a, b in zip(raw_blocks[-1], sub_k))

    cipher = Cipher(algorithms.AES(bytes(key)), modes.ECB(), backend=default_backend())
    c = b"\x00" * 16
    for block in raw_blocks:
        xored = bytes(a ^ b for a, b in zip(c, block))
        enc = cipher.encryptor()
        c = enc.update(xored) + enc.finalize()

    return c[:4]


def verify_nia2(
    key: bytes,
    count: int,
    bearer: int,
    direction: int,
    message: bytes,
    expected_mac: bytes,
    bit_length: Optional[int] = None,
) -> bool:
    """Verify 4-byte 128-NIA2 MAC using constant-time comparison."""
    if not isinstance(expected_mac, (bytes, bytearray)) or len(expected_mac) != 4:
        return False
    calc_mac = compute_nia2(key, count, bearer, direction, message, bit_length=bit_length)
    return hmac.compare_digest(calc_mac, bytes(expected_mac))
