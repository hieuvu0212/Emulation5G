"""Milenage Algorithm Set Implementation (3GPP TS 35.205, TS 35.206, TS 35.208).

This module provides standard-compliant implementations of the MILENAGE algorithm set:
- compute_opc: derives OPc from K and OP
- f1: computes network authentication code (MAC-A)
- f1star: computes resynchronisation authentication code (MAC-S)
- f2: computes expected response (RES)
- f3: computes confidentiality key (CK)
- f4: computes integrity key (IK)
- f5: computes anonymity key (AK)
- f5star: computes resynchronisation anonymity key (AK*)
- f2345: computes f2, f3, f4, f5 in one pass
- milenage_generate_vector: generates full authentication vector (RAND, AUTN, XRES, CK, IK)

Strictly uses Python's cryptography library (AES-128 ECB mode).
"""

from __future__ import annotations
from typing import Tuple, Dict
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

# 3GPP TS 35.206 Section 4.1 Constants
# Additive constants c1..c5 (128-bit blocks)
_C_CONST: list[bytes] = [bytes(16)] + [bytes(15) + bytes([val]) for val in (1, 2, 4, 8)]

# Rotation constants r1..r5 (in bits)
_R_CONST: list[int] = [64, 0, 32, 64, 96]


def _aes_128_encrypt_block(k: bytes, block: bytes) -> bytes:
    """Encrypt a single 16-byte block with AES-128 ECB."""
    encryptor = Cipher(algorithms.AES(k), modes.ECB()).encryptor()
    return encryptor.update(block) + encryptor.finalize()


def _xor(a: bytes, b: bytes) -> bytes:
    """Byte-wise XOR of two byte strings."""
    return bytes(x ^ y for x, y in zip(a, b))


def _rot(x: bytes, r_bits: int) -> bytes:
    """Cyclic rotation of a 16-byte block by r_bits to the left."""
    r_bytes = (r_bits // 8) % 16
    return x[r_bytes:] + x[:r_bytes]


def compute_opc(k: bytes, op: bytes) -> bytes:
    """Derive Operator Variant Algorithm Configuration Field (OPc).

    Formula (TS 35.206 §4.1):
        OPc = OP ^ AES_K(OP)

    Args:
        k: 128-bit subscriber key K (16 bytes).
        op: 128-bit operator variant key OP (16 bytes).

    Returns:
        16-byte OPc.
    """
    if len(k) != 16:
        raise ValueError(f"Key K must be 16 bytes (got {len(k)})")
    if len(op) != 16:
        raise ValueError(f"OP must be 16 bytes (got {len(op)})")
    return _xor(op, _aes_128_encrypt_block(k, op))


def _compute_temp(k: bytes, opc: bytes, rand: bytes) -> bytes:
    """Intermediate value TEMP = AES_K(RAND ^ OPc)."""
    return _aes_128_encrypt_block(k, _xor(rand, opc))


def f1(k: bytes, opc: bytes, rand: bytes, sqn: bytes, amf: bytes) -> bytes:
    """Compute MAC-A (Message Authentication Code for Network Authentication).

    Formula (TS 35.206 §4.1):
        IN1 = SQN || AMF || SQN || AMF
        OUT1 = AES_K(TEMP ^ rot(IN1 ^ OPc, r1) ^ c1) ^ OPc
        f1 = OUT1[0:8] (MAC-A, 64 bits)

    Args:
        k: 16-byte subscriber key K.
        opc: 16-byte derived operator configuration OPc.
        rand: 16-byte random challenge RAND.
        sqn: 6-byte sequence number SQN.
        amf: 2-byte authentication management field AMF.

    Returns:
        8-byte MAC-A.
    """
    if len(k) != 16 or len(opc) != 16 or len(rand) != 16:
        raise ValueError("k, opc, and rand must be exactly 16 bytes each")
    if len(sqn) != 6:
        raise ValueError(f"SQN must be exactly 6 bytes (got {len(sqn)})")
    if len(amf) != 2:
        raise ValueError(f"AMF must be exactly 2 bytes (got {len(amf)})")

    temp = _compute_temp(k, opc, rand)
    in1 = sqn + amf + sqn + amf  # 16 bytes
    val = _xor(_xor(temp, _rot(_xor(in1, opc), _R_CONST[0])), _C_CONST[0])
    out1 = _xor(_aes_128_encrypt_block(k, val), opc)
    return out1[:8]


def f1star(k: bytes, opc: bytes, rand: bytes, sqn: bytes, amf: bytes) -> bytes:
    """Compute MAC-S (Message Authentication Code for Resynchronisation).

    Formula (TS 35.206 §4.1):
        IN1 = SQN || AMF || SQN || AMF
        OUT1 = AES_K(TEMP ^ rot(IN1 ^ OPc, r1) ^ c1) ^ OPc
        f1* = OUT1[8:16] (MAC-S, 64 bits)

    Args:
        k: 16-byte subscriber key K.
        opc: 16-byte derived operator configuration OPc.
        rand: 16-byte random challenge RAND.
        sqn: 6-byte sequence number SQN.
        amf: 2-byte authentication management field AMF.

    Returns:
        8-byte MAC-S.
    """
    if len(k) != 16 or len(opc) != 16 or len(rand) != 16:
        raise ValueError("k, opc, and rand must be exactly 16 bytes each")
    if len(sqn) != 6:
        raise ValueError(f"SQN must be exactly 6 bytes (got {len(sqn)})")
    if len(amf) != 2:
        raise ValueError(f"AMF must be exactly 2 bytes (got {len(amf)})")

    temp = _compute_temp(k, opc, rand)
    in1 = sqn + amf + sqn + amf  # 16 bytes
    val = _xor(_xor(temp, _rot(_xor(in1, opc), _R_CONST[0])), _C_CONST[0])
    out1 = _xor(_aes_128_encrypt_block(k, val), opc)
    return out1[8:16]


def f2345(k: bytes, opc: bytes, rand: bytes) -> Tuple[bytes, bytes, bytes, bytes]:
    """Compute f2 (RES), f3 (CK), f4 (IK), f5 (AK) in a single pass.

    Formulas (TS 35.206 §4.1):
        OUT2 = AES_K(rot(TEMP ^ OPc, r2) ^ c2) ^ OPc  -> RES = OUT2[8:16], AK = OUT2[0:6]
        OUT3 = AES_K(rot(TEMP ^ OPc, r3) ^ c3) ^ OPc  -> CK = OUT3[0:16]
        OUT4 = AES_K(rot(TEMP ^ OPc, r4) ^ c4) ^ OPc  -> IK = OUT4[0:16]

    Args:
        k: 16-byte subscriber key K.
        opc: 16-byte derived operator configuration OPc.
        rand: 16-byte random challenge RAND.

    Returns:
        tuple (res, ck, ik, ak):
            res: 8-byte response RES
            ck: 16-byte confidentiality key CK
            ik: 16-byte integrity key IK
            ak: 6-byte anonymity key AK
    """
    if len(k) != 16 or len(opc) != 16 or len(rand) != 16:
        raise ValueError("k, opc, and rand must be exactly 16 bytes each")

    temp = _compute_temp(k, opc, rand)
    diff = _xor(temp, opc)

    # OUT2: r2=0, c2
    out2 = _xor(_aes_128_encrypt_block(k, _xor(_rot(diff, _R_CONST[1]), _C_CONST[1])), opc)
    res = out2[8:16]  # 64 bits
    ak = out2[:6]     # 48 bits

    # OUT3: r3=32, c3
    out3 = _xor(_aes_128_encrypt_block(k, _xor(_rot(diff, _R_CONST[2]), _C_CONST[2])), opc)
    ck = out3         # 128 bits

    # OUT4: r4=64, c4
    out4 = _xor(_aes_128_encrypt_block(k, _xor(_rot(diff, _R_CONST[3]), _C_CONST[3])), opc)
    ik = out4         # 128 bits

    return res, ck, ik, ak


def f2(k: bytes, opc: bytes, rand: bytes) -> bytes:
    """Compute f2: expected user response RES (8 bytes)."""
    res, _, _, _ = f2345(k, opc, rand)
    return res


def f3(k: bytes, opc: bytes, rand: bytes) -> bytes:
    """Compute f3: confidentiality key CK (16 bytes)."""
    _, ck, _, _ = f2345(k, opc, rand)
    return ck


def f4(k: bytes, opc: bytes, rand: bytes) -> bytes:
    """Compute f4: integrity key IK (16 bytes)."""
    _, _, ik, _ = f2345(k, opc, rand)
    return ik


def f5(k: bytes, opc: bytes, rand: bytes) -> bytes:
    """Compute f5: anonymity key AK (6 bytes)."""
    _, _, _, ak = f2345(k, opc, rand)
    return ak


def f5star(k: bytes, opc: bytes, rand: bytes) -> bytes:
    """Compute f5*: resynchronisation anonymity key AK* (6 bytes).

    Formula (TS 35.206 §4.1):
        OUT5 = AES_K(rot(TEMP ^ OPc, r5) ^ c5) ^ OPc
        f5* = OUT5[0:6] (48 bits)
    """
    if len(k) != 16 or len(opc) != 16 or len(rand) != 16:
        raise ValueError("k, opc, and rand must be exactly 16 bytes each")

    temp = _compute_temp(k, opc, rand)
    diff = _xor(temp, opc)
    out5 = _xor(_aes_128_encrypt_block(k, _xor(_rot(diff, _R_CONST[4]), _C_CONST[4])), opc)
    return out5[:6]


def milenage_generate_vector(
    k: bytes,
    opc: bytes,
    rand: bytes,
    sqn: bytes,
    amf: bytes,
) -> Dict[str, bytes]:
    """Generate complete authentication vector data.

    Calculates:
        - OPc (if not already known, caller passes opc)
        - f1 (MAC-A)
        - f1star (MAC-S)
        - f2 (RES)
        - f3 (CK)
        - f4 (IK)
        - f5 (AK)
        - f5star (AK*)
        - AUTN = (SQN ^ AK) || AMF || MAC-A (16 bytes, TS 33.102 §6.3.3)

    Returns:
        Dict mapping string names to bytes.
    """
    mac_a = f1(k, opc, rand, sqn, amf)
    mac_s = f1star(k, opc, rand, sqn, amf)
    res, ck, ik, ak = f2345(k, opc, rand)
    ak_star = f5star(k, opc, rand)

    # AUTN = (SQN ^ AK) || AMF || MAC-A (16 bytes = 6 + 2 + 8)
    sqn_xor_ak = _xor(sqn, ak)
    autn = sqn_xor_ak + amf + mac_a

    return {
        "OPc": opc,
        "f1": mac_a,
        "f1star": mac_s,
        "f2": res,
        "f3": ck,
        "f4": ik,
        "f5": ak,
        "f5star": ak_star,
        "autn": autn,
        "sqn_xor_ak": sqn_xor_ak,
    }
