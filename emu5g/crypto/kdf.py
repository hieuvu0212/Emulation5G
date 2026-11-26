"""3GPP Key Derivation Function (KDF) Implementation.

References:
- 3GPP TS 33.220 Annex B: Generic Key Derivation Function (HMAC-SHA-256)
- 3GPP TS 33.501 Annex A: Key derivation hierarchy for 5G System (5GS)
  - A.2: K_AUSF derivation
  - A.4: RES* and HRES* derivation
  - A.6: K_SEAF derivation
  - A.7: K_AMF derivation
  - A.8: Algorithm key derivation (K_NASenc, K_NASint, K_RRCenc, K_RRCint, K_UPenc, K_UPint)
  - A.9: K_gNB and K_N3IWF derivation

Strictly implemented using Python's cryptography library (HMAC-SHA256).
"""

from __future__ import annotations
from typing import Union
from cryptography.hazmat.primitives import hashes, hmac


def kdf(key: bytes, fc: int, *params: Union[bytes, str]) -> bytes:
    """Generic 3GPP KDF defined in TS 33.220 Annex B.2.

    Formula:
        S = FC || P0 || L0 || P1 || L1 || ... || Pn || Ln
        where:
            FC = 1 octet function code
            Pi = parameter i
            Li = 2-octet length of parameter i in big-endian order
        DerivedKey = HMAC-SHA-256(Key, S)

    Args:
        key: Input key (e.g. CK || IK, K_AUSF, K_SEAF, K_AMF, or K_gNB).
        fc: Function Code (integer 0..255, 1 byte).
        *params: Variable number of input parameters (bytes or str).

    Returns:
        32-byte (256-bit) derived key.
    """
    if not isinstance(key, (bytes, bytearray)):
        raise TypeError(f"Key must be bytes (got {type(key).__name__})")
    if not (0 <= fc <= 255):
        raise ValueError(f"FC must be between 0 and 255 (got {fc})")

    encoded_params = []
    for p in params:
        if isinstance(p, str):
            p_bytes = p.encode("utf-8")
        elif isinstance(p, (bytes, bytearray)):
            p_bytes = bytes(p)
        else:
            raise TypeError(f"Parameter must be bytes or str (got {type(p).__name__})")
        encoded_params.append(p_bytes)

    # Build input string S
    s_parts = [bytes([fc])]
    for p_bytes in encoded_params:
        s_parts.append(p_bytes)
        s_parts.append(len(p_bytes).to_bytes(2, "big"))
    s = b"".join(s_parts)

    # HMAC-SHA-256 using cryptography library
    h = hmac.HMAC(key, hashes.SHA256())
    h.update(s)
    return h.finalize()


def derive_k_ausf(
    ck: bytes,
    ik: bytes,
    serving_network_name: Union[bytes, str],
    sqn_xor_ak: bytes,
) -> bytes:
    """Derive K_AUSF per 3GPP TS 33.501 Annex A.2.

    FC = 0x6A
    P0 = Serving network name (e.g. b"5G:mnc001.mcc001.3gppnetwork.org")
    L0 = length of P0
    P1 = SQN ^ AK
    L1 = length of P1 (6 octets)
    Key = CK || IK (32 octets)

    Returns:
        32-byte K_AUSF.
    """
    key = ck + ik
    return kdf(key, 0x6A, serving_network_name, sqn_xor_ak)


def derive_res_star(
    ck: bytes,
    ik: bytes,
    serving_network_name: Union[bytes, str],
    rand: bytes,
    res: bytes,
) -> bytes:
    """Derive RES* per 3GPP TS 33.501 Annex A.4.

    FC = 0x6B
    P0 = Serving network name
    P1 = RAND
    P2 = RES
    Key = CK || IK
    Returns the least significant 128 bits (16 octets).
    """
    key = ck + ik
    out = kdf(key, 0x6B, serving_network_name, rand, res)
    return out[-16:]


def derive_k_seaf(k_ausf: bytes, serving_network_name: Union[bytes, str]) -> bytes:
    """Derive K_SEAF per 3GPP TS 33.501 Annex A.6.

    FC = 0x6C
    P0 = Serving network name
    Key = K_AUSF (32 octets)

    Returns:
        32-byte K_SEAF.
    """
    return kdf(k_ausf, 0x6C, serving_network_name)


def derive_k_amf(
    k_seaf: bytes,
    supi: Union[bytes, str],
    abba: bytes = b"\x00\x00",
) -> bytes:
    """Derive K_AMF per 3GPP TS 33.501 Annex A.7.

    FC = 0x6D
    P0 = SUPI
    P1 = ABBA parameter (default 2 octets 0x0000)
    Key = K_SEAF (32 octets)

    Diễn giải theo 3GPP TS 33.501 Annex A.7:
    Khi SUPI là một IMSI, loại SUPI không được bao gồm và chỉ các chữ số
    thập phân của IMSI được dùng dưới dạng chuỗi ASCII.
    Nếu SUPI được truyền kèm tiền tố 'imsi-' (ví dụ 'imsi-001010000000001' từ SBI TS 29.571),
    tiền tố sẽ tự động được loại bỏ để tuân thủ TS 33.501 Annex A.7.

    Returns:
        32-byte K_AMF.
    """
    if isinstance(supi, str):
        if supi.startswith("imsi-"):
            supi = supi[5:]
    elif isinstance(supi, (bytes, bytearray)):
        if supi.startswith(b"imsi-"):
            supi = supi[5:]
    return kdf(k_seaf, 0x6D, supi, abba)


def derive_k_nas_enc(k_amf: bytes, algorithm_id: int = 2) -> bytes:
    """Derive K_NASenc per 3GPP TS 33.501 Annex A.8.

    FC = 0x69
    P0 = 0x01 (N-NAS-enc-alg)
    P1 = algorithm_id (0x00: NEA0, 0x01: 128-NEA1, 0x02: 128-NEA2, 0x03: 128-NEA3)
    Key = K_AMF
    Returns least significant 128 bits (16 octets).
    """
    p0 = bytes([0x01])
    p1 = bytes([algorithm_id])
    out = kdf(k_amf, 0x69, p0, p1)
    return out[-16:]


def derive_k_nas_int(k_amf: bytes, algorithm_id: int = 2) -> bytes:
    """Derive K_NASint per 3GPP TS 33.501 Annex A.8.

    FC = 0x69
    P0 = 0x02 (N-NAS-int-alg)
    P1 = algorithm_id (0x01: 128-NIA1, 0x02: 128-NIA2, 0x03: 128-NIA3)
    Key = K_AMF
    Returns least significant 128 bits (16 octets).
    """
    p0 = bytes([0x02])
    p1 = bytes([algorithm_id])
    out = kdf(k_amf, 0x69, p0, p1)
    return out[-16:]


def derive_k_gnb(k_amf: bytes, count: int = 0, access_type: int = 1) -> bytes:
    """Derive K_gNB per 3GPP TS 33.501 Annex A.9.

    FC = 0x6E
    P0 = Uplink NAS COUNT (4 octets, big-endian)
    P1 = Access type distinguisher (0x01 for 3GPP access, 0x02 for non-3GPP)
    Key = K_AMF

    Returns:
        32-byte K_gNB.
    """
    p0 = count.to_bytes(4, "big")
    p1 = bytes([access_type])
    return kdf(k_amf, 0x6E, p0, p1)


def derive_k_rrc_enc(k_gnb: bytes, algorithm_id: int = 2) -> bytes:
    """Derive K_RRCenc per 3GPP TS 33.501 Annex A.8.

    FC = 0x69
    P0 = 0x03 (N-RRC-enc-alg)
    P1 = algorithm_id
    Key = K_gNB
    Returns least significant 128 bits (16 octets).
    """
    p0 = bytes([0x03])
    p1 = bytes([algorithm_id])
    out = kdf(k_gnb, 0x69, p0, p1)
    return out[-16:]


def derive_k_rrc_int(k_gnb: bytes, algorithm_id: int = 2) -> bytes:
    """Derive K_RRCint per 3GPP TS 33.501 Annex A.8.

    FC = 0x69
    P0 = 0x04 (N-RRC-int-alg)
    P1 = algorithm_id
    Key = K_gNB
    Returns least significant 128 bits (16 octets).
    """
    p0 = bytes([0x04])
    p1 = bytes([algorithm_id])
    out = kdf(k_gnb, 0x69, p0, p1)
    return out[-16:]


def derive_k_up_enc(k_gnb: bytes, algorithm_id: int = 2) -> bytes:
    """Derive K_UPenc per 3GPP TS 33.501 Annex A.8.

    FC = 0x69
    P0 = 0x05 (N-UP-enc-alg)
    P1 = algorithm_id
    Key = K_gNB
    Returns least significant 128 bits (16 octets).
    """
    p0 = bytes([0x05])
    p1 = bytes([algorithm_id])
    out = kdf(k_gnb, 0x69, p0, p1)
    return out[-16:]


def derive_k_up_int(k_gnb: bytes, algorithm_id: int = 2) -> bytes:
    """Derive K_UPint per 3GPP TS 33.501 Annex A.8.

    FC = 0x69
    P0 = 0x06 (N-UP-int-alg)
    P1 = algorithm_id
    Key = K_gNB
    Returns least significant 128 bits (16 octets).
    """
    p0 = bytes([0x06])
    p1 = bytes([algorithm_id])
    out = kdf(k_gnb, 0x69, p0, p1)
    return out[-16:]


def derive_k_gnb_star(k_gnb: bytes, pci: int, arfcn_dl: int) -> bytes:
    """Derive K_gNB* per 3GPP TS 33.501 Annex A.11 (horizontal key derivation).

    FC = 0x70
    P0 = PCI (2 octets)
    L0 = 2 octets
    P1 = ARFCN-DL (3 octets)
    L1 = 3 octets
    Key = K_gNB
    Returns 32-byte (256-bit) K_gNB*.
    """
    p0 = pci.to_bytes(2, "big")
    p1 = arfcn_dl.to_bytes(3, "big")
    return kdf(k_gnb, 0x70, p0, p1)




def derive_nh(k_amf: bytes, sync_input: bytes) -> bytes:
    """Derive Next Hop (NH) parameter per 3GPP TS 33.501 Annex A.10.

    FC = 0x6E
    P0 = SYNC-input (32 octets)
    L0 = 32 octets (0x00, 0x20)
    Key = K_AMF
    Returns 32-byte (256-bit) NH parameter.
    """
    if len(sync_input) != 32:
        raise ValueError(f"SYNC-input must be 32 bytes, got {len(sync_input)}")
    return kdf(k_amf, 0x6E, sync_input)


# --- 4G EPS (TS 33.401 Annex A) Derivations ---

def derive_k_asme(ck: bytes, ik: bytes, plmn_id: bytes, sqn_xor_ak: bytes) -> bytes:
    """Derive K_ASME per 3GPP TS 33.401 Annex A.2.

    FC = 0x10
    P0 = PLMN ID (3 octets)
    L0 = 3
    P1 = SQN ^ AK (6 octets)
    L1 = 6
    Key = CK || IK (32 octets)
    Returns 32-byte (256-bit) K_ASME.
    """
    if len(ck) != 16 or len(ik) != 16:
        raise ValueError(f"CK and IK must be 16 bytes each, got CK={len(ck)}, IK={len(ik)}")
    if len(plmn_id) != 3:
        raise ValueError(f"PLMN ID must be 3 octets, got {len(plmn_id)}")
    if len(sqn_xor_ak) != 6:
        raise ValueError(f"SQN ^ AK must be 6 octets, got {len(sqn_xor_ak)}")
    return kdf(ck + ik, 0x10, plmn_id, sqn_xor_ak)


def derive_k_nas_enc_eps(k_asme: bytes, algorithm_id: int = 2) -> bytes:
    """Derive K_NASenc for EPS per 3GPP TS 33.401 Annex A.7.

    FC = 0x15
    P0 = 0x01 (NAS-enc-alg)
    P1 = algorithm_id (0x01: 128-EEA1, 0x02: 128-EEA2, 0x03: 128-EEA3)
    Key = K_ASME
    Returns least significant 128 bits (16 octets).
    """
    p0 = bytes([0x01])
    p1 = bytes([algorithm_id])
    out = kdf(k_asme, 0x15, p0, p1)
    return out[-16:]


def derive_k_nas_int_eps(k_asme: bytes, algorithm_id: int = 2) -> bytes:
    """Derive K_NASint for EPS per 3GPP TS 33.401 Annex A.7.

    FC = 0x15
    P0 = 0x02 (NAS-int-alg)
    P1 = algorithm_id (0x01: 128-EIA1, 0x02: 128-EIA2, 0x03: 128-EIA3)
    Key = K_ASME
    Returns least significant 128 bits (16 octets).
    """
    p0 = bytes([0x02])
    p1 = bytes([algorithm_id])
    out = kdf(k_asme, 0x15, p0, p1)
    return out[-16:]


def derive_k_enb(k_asme: bytes, nas_count: int = 0) -> bytes:
    """Derive K_eNB per 3GPP TS 33.401 Annex A.3.

    FC = 0x11
    P0 = NAS COUNT (4 octets, big-endian)
    L0 = 4
    Key = K_ASME
    Returns 32-byte (256-bit) K_eNB.
    """
    p0 = nas_count.to_bytes(4, "big")
    return kdf(k_asme, 0x11, p0)


def derive_nh_eps(k_asme: bytes, sync_input: bytes) -> bytes:
    """Derive Next Hop (NH) for EPS per 3GPP TS 33.401 Annex A.4.

    FC = 0x12
    P0 = SYNC-input (32 octets)
    L0 = 32
    Key = K_ASME
    Returns 32-byte (256-bit) NH.
    """
    if len(sync_input) != 32:
        raise ValueError(f"SYNC-input must be 32 bytes, got {len(sync_input)}")
    return kdf(k_asme, 0x12, sync_input)


def derive_k_enb_star(k_enb_or_nh: bytes, pci: int, earfcn_dl: int) -> bytes:
    """Derive K_eNB* per 3GPP TS 33.401 Annex A.5 (target eNB key for handover).

    FC = 0x13
    P0 = PCI (2 octets)
    L0 = 2
    P1 = EARFCN-DL (2 octets)
    L1 = 2
    Key = K_eNB or NH
    Returns 32-byte (256-bit) K_eNB*.
    """
    p0 = pci.to_bytes(2, "big")
    p1 = earfcn_dl.to_bytes(2, "big")
    return kdf(k_enb_or_nh, 0x13, p0, p1)


def derive_k_asme_prime(k_amf: bytes, dl_nas_count: int = 0, is_handover: bool = True) -> bytes:
    """Derive mapped K_ASME' from 5G K_AMF per 3GPP TS 33.501 Annex A.14.

    - Handover 5GS->EPS over N26 (TS 33.501 Annex A.14.2, default is_handover=True):
      FC = 0x74, P0 = DL NAS COUNT (4 octets, big-endian), L0 = 4.
    - Idle mode mobility 5GS->EPS (TS 33.501 Annex A.14.1, is_handover=False):
      FC = 0x73, P0 = UL NAS COUNT (4 octets, big-endian), L0 = 4.
    Key = K_AMF (32 octets)
    Returns 32-byte (256-bit) K_ASME'.
    """
    if len(k_amf) != 32:
        raise ValueError(f"K_AMF must be 32 bytes, got {len(k_amf)}")
    fc = 0x74 if is_handover else 0x73
    return kdf(k_amf, fc, dl_nas_count.to_bytes(4, "big"))


def derive_s_kgnb(k_enb: bytes, scg_counter: int = 0) -> bytes:
    """Derive EN-DC Secondary Node key S-KgNB per 3GPP TS 33.401 Annex A.15.

    FC = 0x1C
    P0 = SCG Counter (2 octets, big-endian)
    L0 = 2
    Key = K_eNB (32 octets)
    Returns 32-byte (256-bit) S-KgNB.
    """
    if len(k_enb) != 32:
        raise ValueError(f"K_eNB must be 32 bytes, got {len(k_enb)}")
    return kdf(k_enb, 0x1C, (scg_counter & 0xFFFF).to_bytes(2, "big"))
