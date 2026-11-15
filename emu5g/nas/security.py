"""5GS NAS Security Context, NAS COUNT, and Message Protection (Task T2.3).

Implements 3GPP TS 24.501 §4.4, §5.4.2 and TS 33.501 §6.7.2, Annex A.7, A.8, D.3.1:
- Key derivation: K_AMF (Annex A.7), K_NASenc (Annex A.8, P0=0x01), K_NASint (Annex A.8, P0=0x02).
- 24-bit NAS COUNT = NAS overflow (16-bit) || NAS SQN (8-bit), independent for UL (0) and DL (1).
- Receiver overflow estimation on SQN wraparound (255 -> 0) and anti-replay tracking.
- 128-NEA2 ciphering over inner NAS message only (SQN is never ciphered).
- 128-NIA2 (AES-CMAC) integrity over (SQN || ciphered_or_plain_nas_message), BEARER = 0.
- Constant-time MAC verification via hmac.compare_digest before decryption.
"""

import hmac
import logging
from typing import Dict, Optional, Set, Tuple

from emu5g.crypto.kdf import derive_k_amf, derive_k_nas_enc, derive_k_nas_int
from emu5g.crypto.nea2 import compute_nea2
from emu5g.crypto.nia2 import compute_nia2, verify_nia2

logger = logging.getLogger(__name__)

# 5GS NAS Security Header Types (TS 24.501 §9.3)
SEC_HDR_PLAIN = 0
SEC_HDR_INTEGRITY = 1
SEC_HDR_INTEGRITY_CIPHERED = 2
SEC_HDR_INTEGRITY_NEW_CTX = 3
SEC_HDR_INTEGRITY_CIPHERED_NEW_CTX = 4

# NAS Security Algorithm Identifiers (TS 33.501 §5.11.1.1 / TS 24.501 §9.11.3.34)
NAS_ALG_NEA0 = 0
NAS_ALG_128_NEA1 = 1
NAS_ALG_128_NEA2 = 2
NAS_ALG_128_NEA3 = 3

NAS_ALG_NIA0 = 0
NAS_ALG_128_NIA1 = 1
NAS_ALG_128_NIA2 = 2
NAS_ALG_128_NIA3 = 3

# NAS 3GPP access bearer and direction constants (TS 33.501 §D.3.1)
NAS_BEARER_3GPP = 0
NAS_DIR_UPLINK = 0
NAS_DIR_DOWNLINK = 1

# 5GMM Message Types exempt from integrity protection before security activation (TS 24.501 §4.4.4.2)
EXEMPT_UL_MSG_TYPES = {
    0x41,  # Registration request
    0x45,  # Deregistration request (UE originating)
    0x4C,  # Service request
    0x57,  # Authentication response
    0x59,  # Authentication failure
    0x5C,  # Identity response
    0x5F,  # Security mode reject
}

EXEMPT_DL_MSG_TYPES = {
    0x44,  # Registration reject
    0x46,  # Deregistration accept (UE originating)
    0x47,  # Deregistration request (UE-terminated)
    0x4E,  # Service reject
    0x56,  # Authentication request
    0x58,  # Authentication reject
    0x5B,  # Identity request
}


def is_plain_nas_allowed(
    msg_type: int,
    direction: int,
    security_active: bool,
) -> bool:
    """Return whether an unprotected (security header type 0) 5GMM message may be processed.

    Per 3GPP TS 24.501 §4.4.4.2 (UE, downlink) and §4.4.4.3 (AMF, uplink):
    - Once secure exchange of NAS messages has been established (security_active=True),
      no unprotected 5GMM message shall be processed by the receiving NAS entity.
    - Before secure exchange is established (security_active=False), only message types
      in the exempt list for the given direction are accepted unprotected.
    """
    if security_active:
        return False
    if direction == NAS_DIR_UPLINK:
        return msg_type in EXEMPT_UL_MSG_TYPES
    if direction == NAS_DIR_DOWNLINK:
        return msg_type in EXEMPT_DL_MSG_TYPES
    return False



class NasSecurityError(ValueError):
    """Exception raised when NAS security verification or unpacking fails."""

    def __init__(self, message: str, reason: str = "MAC_FAILURE", cause: int = 24):
        super().__init__(message)
        self.reason = reason
        self.cause = cause


def derive_nas_keys(
    k_amf: bytes,
    ciph_algo: int = NAS_ALG_128_NEA2,
    integ_algo: int = NAS_ALG_128_NIA2,
    allow_nea0: bool = True,
) -> Tuple[bytes, bytes]:
    """Derive K_NASenc and K_NASint from K_AMF per 3GPP TS 33.501 Annex A.8.

    Args:
        k_amf: 32-byte K_AMF key.
        ciph_algo: Selected ciphering algorithm ID (0x00 for NEA0, 0x02 for 128-NEA2).
        integ_algo: Selected integrity algorithm ID (0x02 for 128-NIA2; NIA0=0x00 is forbidden).
        allow_nea0: Whether 5G-EA0 (null ciphering) is permitted by configuration.

    Returns:
        Tuple (k_nas_enc, k_nas_int), each 16 bytes.
    """
    if len(k_amf) != 32:
        raise NasSecurityError(
            f"K_AMF must be 32 bytes, got {len(k_amf)}",
            reason="INVALID_KEY",
            cause=24,
        )
    if integ_algo == NAS_ALG_NIA0:
        raise NasSecurityError(
            "5G-IA0 (null integrity) is forbidden for non-emergency NAS security",
            reason="UNSUPPORTED_ALGORITHM",
            cause=24,
        )
    if integ_algo != NAS_ALG_128_NIA2:
        raise NasSecurityError(
            f"Unsupported NAS integrity algorithm ID: {integ_algo}",
            reason="UNSUPPORTED_ALGORITHM",
            cause=24,
        )
    if ciph_algo == NAS_ALG_NEA0 and not allow_nea0:
        raise NasSecurityError(
            "5G-EA0 (null ciphering) is forbidden by configuration",
            reason="UNSUPPORTED_ALGORITHM",
            cause=24,
        )
    if ciph_algo not in (NAS_ALG_NEA0, NAS_ALG_128_NEA2):
        raise NasSecurityError(
            f"Unsupported NAS ciphering algorithm ID: {ciph_algo}",
            reason="UNSUPPORTED_ALGORITHM",
            cause=24,
        )

    k_nas_enc = derive_k_nas_enc(k_amf, algorithm_id=ciph_algo)
    k_nas_int = derive_k_nas_int(k_amf, algorithm_id=integ_algo)
    return k_nas_enc, k_nas_int


class NasSecurityContext:
    """5G NAS Security Context managing keys, 24-bit UL/DL NAS COUNTs, and anti-replay."""

    def __init__(
        self,
        k_amf: bytes,
        ciph_algo: int = NAS_ALG_128_NEA2,
        integ_algo: int = NAS_ALG_128_NIA2,
        ngksi: int = 0,
        abba: bytes = b"\x00\x00",
        allow_nea0: bool = True,
    ):
        self.k_amf = k_amf
        self.ciph_algo = ciph_algo
        self.integ_algo = integ_algo
        self.ngksi = ngksi & 0x07
        self.abba = abba
        self.allow_nea0 = allow_nea0

        self.k_nas_enc, self.k_nas_int = derive_nas_keys(
            k_amf=k_amf,
            ciph_algo=ciph_algo,
            integ_algo=integ_algo,
            allow_nea0=allow_nea0,
        )

        # Transmit NAS COUNT state: 24-bit = overflow (16-bit) || sqn (8-bit)
        self.ul_overflow: int = 0
        self.ul_sqn: int = 0
        self.dl_overflow: int = 0
        self.dl_sqn: int = 0

        # Receive NAS COUNT estimation and anti-replay state per direction
        self._rx_overflow: Dict[int, int] = {
            NAS_DIR_UPLINK: 0,
            NAS_DIR_DOWNLINK: 0,
        }
        self._rx_last_sqn: Dict[int, Optional[int]] = {
            NAS_DIR_UPLINK: None,
            NAS_DIR_DOWNLINK: None,
        }
        self._seen_counts: Dict[int, Set[int]] = {
            NAS_DIR_UPLINK: set(),
            NAS_DIR_DOWNLINK: set(),
        }
        self._linked_ctx: Optional["NasSecurityContext"] = None

    @classmethod
    def from_k_seaf(
        cls,
        k_seaf: bytes,
        supi: str,
        abba: bytes = b"\x00\x00",
        ciph_algo: int = NAS_ALG_128_NEA2,
        integ_algo: int = NAS_ALG_128_NIA2,
        ngksi: int = 0,
        allow_nea0: bool = True,
    ) -> "NasSecurityContext":
        """Create a NasSecurityContext by deriving K_AMF from K_SEAF, SUPI, and ABBA (Annex A.7)."""
        k_amf = derive_k_amf(k_seaf=k_seaf, supi=supi, abba=abba)
        return cls(
            k_amf=k_amf,
            ciph_algo=ciph_algo,
            integ_algo=integ_algo,
            ngksi=ngksi,
            abba=abba,
            allow_nea0=allow_nea0,
        )

    def update_algorithms(
        self,
        ciph_algo: int,
        integ_algo: int,
        allow_nea0: Optional[bool] = None,
    ) -> None:
        """Update selected NAS algorithms and re-derive K_NASenc/K_NASint without resetting NAS COUNT."""
        allow = self.allow_nea0 if allow_nea0 is None else allow_nea0
        k_nas_enc, k_nas_int = derive_nas_keys(
            k_amf=self.k_amf,
            ciph_algo=ciph_algo,
            integ_algo=integ_algo,
            allow_nea0=allow,
        )
        self.allow_nea0 = allow
        self.ciph_algo = ciph_algo
        self.integ_algo = integ_algo
        self.k_nas_enc = k_nas_enc
        self.k_nas_int = k_nas_int

    def create_pending_context(
        self,
        ciph_algo: int,
        integ_algo: int,
        allow_nea0: Optional[bool] = None,
    ) -> "NasSecurityContext":
        """Create a pending security context sharing COUNT counters with this context."""
        allow = self.allow_nea0 if allow_nea0 is None else allow_nea0
        pending = NasSecurityContext(
            k_amf=self.k_amf,
            ciph_algo=ciph_algo,
            integ_algo=integ_algo,
            ngksi=self.ngksi,
            abba=self.abba,
            allow_nea0=allow,
        )
        pending.ul_overflow = self.ul_overflow
        pending.ul_sqn = self.ul_sqn
        pending.dl_overflow = self.dl_overflow
        pending.dl_sqn = self.dl_sqn
        pending._rx_overflow = self._rx_overflow
        pending._rx_last_sqn = self._rx_last_sqn
        pending._seen_counts = self._seen_counts

        pending._linked_ctx = self
        self._linked_ctx = pending
        return pending

    def unlink_shared_context(self) -> None:
        """Unlink any shared context."""
        if self._linked_ctx is not None:
            other = self._linked_ctx
            self._linked_ctx = None
            if other._linked_ctx is self:
                other._linked_ctx = None

    @property
    def ul_count(self) -> int:
        """Current 24-bit Uplink NAS COUNT: (ul_overflow << 8) | ul_sqn."""
        return ((self.ul_overflow & 0xFFFF) << 8) | (self.ul_sqn & 0xFF)

    @ul_count.setter
    def ul_count(self, value: int) -> None:
        if not (0 <= value <= 0xFFFFFF):
            raise ValueError(f"NAS COUNT must fit in 24 bits, got {value}")
        self.ul_overflow = (value >> 8) & 0xFFFF
        self.ul_sqn = value & 0xFF
        if self._linked_ctx is not None:
            self._linked_ctx.ul_overflow = self.ul_overflow
            self._linked_ctx.ul_sqn = self.ul_sqn

    @property
    def dl_count(self) -> int:
        """Current 24-bit Downlink NAS COUNT: (dl_overflow << 8) | dl_sqn."""
        return ((self.dl_overflow & 0xFFFF) << 8) | (self.dl_sqn & 0xFF)

    @dl_count.setter
    def dl_count(self, value: int) -> None:
        if not (0 <= value <= 0xFFFFFF):
            raise ValueError(f"NAS COUNT must fit in 24 bits, got {value}")
        self.dl_overflow = (value >> 8) & 0xFFFF
        self.dl_sqn = value & 0xFF
        if self._linked_ctx is not None:
            self._linked_ctx.dl_overflow = self.dl_overflow
            self._linked_ctx.dl_sqn = self.dl_sqn

    def get_rx_count(self, direction: int) -> int:
        """Return latest accepted 24-bit NAS COUNT for the given receive direction."""
        last_sqn = self._rx_last_sqn.get(direction)
        if last_sqn is None:
            return 0
        return ((self._rx_overflow[direction] & 0xFFFF) << 8) | (last_sqn & 0xFF)

    def _increment_tx_count(self, direction: int) -> None:
        """Increment transmit SQN and roll over 16-bit overflow on 255 -> 0."""
        if direction == NAS_DIR_UPLINK:
            self.ul_sqn = (self.ul_sqn + 1) & 0xFF
            if self.ul_sqn == 0:
                self.ul_overflow = (self.ul_overflow + 1) & 0xFFFF
        elif direction == NAS_DIR_DOWNLINK:
            self.dl_sqn = (self.dl_sqn + 1) & 0xFF
            if self.dl_sqn == 0:
                self.dl_overflow = (self.dl_overflow + 1) & 0xFFFF
        else:
            raise ValueError(f"Invalid direction: {direction}")
        if self._linked_ctx is not None:
            self._linked_ctx.ul_sqn = self.ul_sqn
            self._linked_ctx.ul_overflow = self.ul_overflow
            self._linked_ctx.dl_sqn = self.dl_sqn
            self._linked_ctx.dl_overflow = self.dl_overflow

    def protect_nas_pdu(
        self,
        plain_pdu: bytes,
        sec_hdr_type: int = SEC_HDR_INTEGRITY_CIPHERED,
        direction: int = NAS_DIR_UPLINK,
        count_override: Optional[int] = None,
    ) -> bytes:
        """Wrap a plain 5GS NAS message in a security-protected 5GMM NAS header (TS 24.501 §4.4.3).

        Order of operations (Encrypt-then-MAC):
        1. If sec_hdr_type in (2, 4) and ciph_algo == 2 (128-NEA2), encrypt plain_pdu
           (SQN is NOT encrypted). Note: sec_hdr_type == 3 (SMC) is NEVER encrypted.
        2. Compute 4-byte 128-NIA2 MAC over (bytes([sqn]) + ciphered_or_plain_pdu) with BEARER=0.
        3. Prepend outer header: 0x7E || sec_hdr_type || MAC (4B) || SQN (1B).
        """
        if not plain_pdu:
            raise ValueError("Cannot protect empty NAS PDU")
        if sec_hdr_type not in (
            SEC_HDR_INTEGRITY,
            SEC_HDR_INTEGRITY_CIPHERED,
            SEC_HDR_INTEGRITY_NEW_CTX,
            SEC_HDR_INTEGRITY_CIPHERED_NEW_CTX,
        ):
            raise ValueError(f"Invalid security header type for protection: {sec_hdr_type}")
        if direction not in (NAS_DIR_UPLINK, NAS_DIR_DOWNLINK):
            raise ValueError(f"Invalid NAS direction: {direction}")

        if count_override is not None:
            count = count_override & 0xFFFFFF
        else:
            count = self.ul_count if direction == NAS_DIR_UPLINK else self.dl_count

        sqn_byte = count & 0xFF

        # 1. Ciphering (only for header types 2 and 4; header type 3 SMC is never ciphered)
        should_cipher = sec_hdr_type in (
            SEC_HDR_INTEGRITY_CIPHERED,
            SEC_HDR_INTEGRITY_CIPHERED_NEW_CTX,
        )
        if should_cipher and self.ciph_algo == NAS_ALG_128_NEA2:
            payload = compute_nea2(
                key=self.k_nas_enc,
                count=count,
                bearer=NAS_BEARER_3GPP,
                direction=direction,
                data=plain_pdu,
            )
        else:
            payload = bytes(plain_pdu)

        # 2. Integrity protection (MAC computed over SQN || ciphered_or_plain_payload)
        mac_input = bytes([sqn_byte]) + payload
        mac = compute_nia2(
            key=self.k_nas_int,
            count=count,
            bearer=NAS_BEARER_3GPP,
            direction=direction,
            message=mac_input,
        )

        if count_override is None:
            self._increment_tx_count(direction)

        return bytes([0x7E, sec_hdr_type & 0x0F]) + mac + bytes([sqn_byte]) + payload

    def unprotect_nas_pdu(
        self,
        protected_pdu: bytes,
        direction: int,
        expected_sec_hdr: Optional[int] = None,
    ) -> Tuple[bytes, int, int]:
        """Verify MAC, check anti-replay, and decrypt a security-protected 5GS NAS message.

        Args:
            protected_pdu: Wire NAS PDU starting with 0x7E and security header type 1..4.
            direction: NAS_DIR_UPLINK (0) or NAS_DIR_DOWNLINK (1).
            expected_sec_hdr: Optional expected security header type (e.g., 3 for SMC, 4 for SMC Complete).

        Returns:
            Tuple (plain_pdu, rx_count_24bit, sec_hdr_type).

        Raises:
            NasSecurityError: On malformed header, wrong security header type, replay, or MAC mismatch.
        """
        if not isinstance(protected_pdu, (bytes, bytearray)) or len(protected_pdu) < 8:
            raise NasSecurityError(
                f"Protected NAS PDU too short: {len(protected_pdu) if isinstance(protected_pdu, (bytes, bytearray)) else 0} bytes",
                reason="MALFORMED",
                cause=24,
            )
        if protected_pdu[0] != 0x7E:
            raise NasSecurityError(
                f"Invalid EPD in protected NAS PDU: 0x{protected_pdu[0]:02x}",
                reason="MALFORMED",
                cause=24,
            )

        sec_hdr_type = protected_pdu[1] & 0x0F
        if sec_hdr_type not in (
            SEC_HDR_INTEGRITY,
            SEC_HDR_INTEGRITY_CIPHERED,
            SEC_HDR_INTEGRITY_NEW_CTX,
            SEC_HDR_INTEGRITY_CIPHERED_NEW_CTX,
        ):
            raise NasSecurityError(
                f"Not a security-protected NAS header type: {sec_hdr_type}",
                reason="UNPROTECTED",
                cause=24,
            )
        if expected_sec_hdr is not None and sec_hdr_type != expected_sec_hdr:
            raise NasSecurityError(
                f"Expected security header type {expected_sec_hdr}, got {sec_hdr_type}",
                reason="WRONG_SEC_HDR",
                cause=24,
            )

        rx_mac = bytes(protected_pdu[2:6])
        rx_sqn = protected_pdu[6]
        payload = bytes(protected_pdu[7:])
        mac_input = bytes(protected_pdu[6:])  # SQN (1B) || payload

        curr_overflow = self._rx_overflow[direction]
        last_sqn = self._rx_last_sqn[direction]
        seen = self._seen_counts[direction]

        # Estimate 24-bit NAS COUNT per TS 24.501 §4.4.3.1
        if last_sqn is not None and rx_sqn < last_sqn:
            cnt_same = ((curr_overflow & 0xFFFF) << 8) | rx_sqn
            ov_wrap = (curr_overflow + 1) & 0xFFFF
            cnt_wrap = (ov_wrap << 8) | rx_sqn

            # Distinguish SQN rollover (255 -> 0) from replay of an earlier SQN in the same overflow epoch
            if cnt_same in seen and not verify_nia2(
                key=self.k_nas_int,
                count=cnt_wrap,
                bearer=NAS_BEARER_3GPP,
                direction=direction,
                message=mac_input,
                expected_mac=rx_mac,
            ):
                logger.warning(
                    "NAS Security: Replayed NAS COUNT=%d (sqn=%d) detected on direction=%d; discarding",
                    cnt_same,
                    rx_sqn,
                    direction,
                )
                raise NasSecurityError(
                    f"Replayed NAS message with COUNT={cnt_same}",
                    reason="REPLAY",
                    cause=24,
                )
            est_overflow = ov_wrap
            est_count = cnt_wrap
        else:
            est_overflow = curr_overflow
            est_count = ((est_overflow & 0xFFFF) << 8) | rx_sqn

        if est_count in seen:
            logger.warning(
                "NAS Security: Replayed NAS COUNT=%d (sqn=%d) detected on direction=%d; discarding",
                est_count,
                rx_sqn,
                direction,
            )
            raise NasSecurityError(
                f"Replayed NAS message with COUNT={est_count}",
                reason="REPLAY",
                cause=24,
            )

        # Constant-time MAC verification BEFORE decryption (Encrypt-then-MAC)
        computed_mac = compute_nia2(
            key=self.k_nas_int,
            count=est_count,
            bearer=NAS_BEARER_3GPP,
            direction=direction,
            message=mac_input,
        )
        if not hmac.compare_digest(computed_mac, rx_mac):
            logger.warning(
                "NAS Security: MAC verification failed on direction=%d, est_count=%d",
                direction,
                est_count,
            )
            raise NasSecurityError(
                "NAS MAC verification failed",
                reason="MAC_FAILURE",
                cause=24,
            )

        # Commit anti-replay and sequence state only after MAC succeeds
        self._rx_overflow[direction] = est_overflow
        self._rx_last_sqn[direction] = rx_sqn
        seen.add(est_count)

        # Decrypt payload if ciphered (header types 2 and 4 with 128-NEA2)
        is_ciphered = sec_hdr_type in (
            SEC_HDR_INTEGRITY_CIPHERED,
            SEC_HDR_INTEGRITY_CIPHERED_NEW_CTX,
        )
        if is_ciphered and self.ciph_algo == NAS_ALG_128_NEA2:
            plain_pdu = compute_nea2(
                key=self.k_nas_enc,
                count=est_count,
                bearer=NAS_BEARER_3GPP,
                direction=direction,
                data=payload,
            )
        else:
            plain_pdu = payload

        return plain_pdu, est_count, sec_hdr_type
