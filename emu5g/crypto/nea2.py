"""3GPP 128-NEA2 Encryption Algorithm (3GPP TS 33.501 Annex D.1 / TS 33.401 Annex B.1.2).

128-NEA2 is an AES-128 cipher operating in Counter (CTR) mode.
The initial 128-bit counter block T1 is defined as:
    T1[0..31]   = COUNT[0..31]
    T1[32..36]  = BEARER[0..4]
    T1[37]      = DIRECTION[0]
    T1[38..63]  = 0^26
    T1[64..127] = 0^64 (64-bit zero block)

For subsequent keystream blocks Ti (i >= 1), the least significant 64 bits of T1
are treated as a 64-bit unsigned integer and incremented modulo 2^64.
The keystream block is XORed with the plaintext/ciphertext.
For bit lengths not an exact multiple of 8, unused trailing bits in the last octet
are masked to zero.
"""

from __future__ import annotations

import struct
from typing import Optional

from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


def compute_nea2(
    key: bytes,
    count: int,
    bearer: int,
    direction: int,
    data: bytes,
    bit_length: Optional[int] = None,
) -> bytes:
    """Encrypt or Decrypt data using 128-NEA2 (AES-128 CTR mode).

    Since AES-CTR is symmetric, this function performs both encryption and decryption.

    Args:
        key: 16-byte (128-bit) encryption key (K_RRCenc, K_NASenc, or K_UPenc).
        count: 32-bit unsigned integer COUNT (0 <= count < 2^32).
        bearer: 5-bit unsigned integer BEARER (0 <= bearer < 32).
        direction: 1-bit direction (0 for Uplink, 1 for Downlink).
        data: Plaintext or Ciphertext bytes.
        bit_length: Optional bit length. Defaults to len(data) * 8.

    Returns:
        Ciphertext or Plaintext bytes.
    """
    if not isinstance(key, (bytes, bytearray)):
        raise TypeError(f"Key must be bytes, got {type(key).__name__}")
    if len(key) != 16:
        raise ValueError(f"128-NEA2 key must be exactly 16 bytes, got {len(key)}")
    if not (0 <= count <= 0xFFFFFFFF):
        raise ValueError(f"COUNT must be 32-bit unsigned int (0..4294967295), got {count}")
    if not (0 <= bearer <= 31):
        raise ValueError(f"BEARER must be 5-bit unsigned int (0..31), got {bearer}")
    if direction not in (0, 1):
        raise ValueError(f"DIRECTION must be 0 (UL) or 1 (DL), got {direction}")
    if not isinstance(data, (bytes, bytearray)):
        raise TypeError(f"Data must be bytes, got {type(data).__name__}")

    raw_data = bytes(data)
    if bit_length is None:
        bit_length = len(raw_data) * 8
    else:
        if bit_length < 0:
            raise ValueError(f"bit_length cannot be negative, got {bit_length}")
        max_possible_bits = len(raw_data) * 8
        if bit_length > max_possible_bits:
            raise ValueError(
                f"bit_length ({bit_length}) exceeds available bytes length ({max_possible_bits})"
            )

    if bit_length == 0 or len(raw_data) == 0:
        return b""

    # Truncate input data to required byte count
    needed_bytes = (bit_length + 7) // 8
    in_bytes = raw_data[:needed_bytes]

    # Construct Initial Counter Block (16 bytes):
    # Word 0 (32 bits): COUNT
    # Word 1 (32 bits): (BEARER << 27) | (DIRECTION << 26)
    # Word 2 & 3 (64 bits): 0
    w0 = count & 0xFFFFFFFF
    w1 = ((bearer & 0x1F) << 27) | ((direction & 1) << 26)
    iv = struct.pack(">IIQ", w0, w1, 0)

    cipher = Cipher(algorithms.AES(bytes(key)), modes.CTR(iv), backend=default_backend())
    enc = cipher.encryptor()
    out = enc.update(in_bytes) + enc.finalize()

    # Mask trailing bits in the last byte if bit_length is not a multiple of 8
    rem_bits = bit_length % 8
    if rem_bits != 0:
        mask = (0xFF << (8 - rem_bits)) & 0xFF
        out = out[:-1] + bytes([out[-1] & mask])

    return out
