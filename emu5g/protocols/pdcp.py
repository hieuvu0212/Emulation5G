"""3GPP 5G NR / LTE Packet Data Convergence Protocol (PDCP) Entity.

References:
- 3GPP TS 38.323: NR Packet Data Convergence Protocol (PDCP) specification (Release 17).
  - §5.8 Ciphering and deciphering
  - §5.9 Integrity protection and verification
  - §6.2.2.1 Data PDU for SRBs (12-bit SN, 4-byte MAC-I)
  - §6.2.2.2 Data PDU for DRBs (12-bit SN, D/C bit)
  - §6.3.4 MAC-I field (set to 0x00000000 if integrity is not configured)
- 3GPP TS 33.501: Security architecture and procedures for 5G System.
  - Annex A.8 Algorithm key derivation
  - Annex D.1 / D.2 Algorithms 128-NEA2 / 128-NIA2
"""

from __future__ import annotations

import hmac
import logging
import struct
import threading
from typing import Optional, Set

from emu5g.crypto.nea2 import compute_nea2
from emu5g.crypto.nia2 import compute_nia2

logger = logging.getLogger("emu5g.protocols.pdcp")

MAX_COUNT = 0xFFFFFFFF
SN_MODULO_12BIT = 4096
WINDOW_HALF_12BIT = 2048


class PdcpError(Exception):
    """Base class for PDCP protocol errors."""


class PdcpIntegrityError(PdcpError):
    """Raised when PDCP integrity check fails (MAC-I mismatch)."""


class PdcpDuplicateError(PdcpError):
    """Raised when a duplicated or replayed PDCP PDU is received."""


class PdcpEntity:
    """Minimal 3GPP PDCP Entity supporting SRB1, SRB2, and DRB with 12-bit SN.

    Maintains sequence numbers, COUNT calculation, integrity protection (128-NIA2),
    and ciphering (128-NEA2).
    """

    def __init__(
        self,
        rb_id: int,
        is_srb: Optional[bool] = None,
        entity_side: str = "ue",
        tx_direction: Optional[int] = None,
        rx_direction: Optional[int] = None,
    ) -> None:
        """Initialize PDCP Entity.

        Args:
            rb_id: Radio Bearer ID (SRB1=1, SRB2=2, DRB1=3, DRB2=4, ...).
            is_srb: True if SRB, False if DRB. Default: True if rb_id in (1, 2) else False.
            entity_side: "ue" or "gnb".
                - "ue": default Tx is Uplink (0), Rx is Downlink (1).
                - "gnb": default Tx is Downlink (1), Rx is Uplink (0).
            tx_direction: Explicit override for Tx direction (0=UL, 1=DL).
            rx_direction: Explicit override for Rx direction (0=UL, 1=DL).
        """
        if rb_id < 1 or rb_id > 32:
            raise ValueError(f"Radio Bearer ID must be between 1 and 32, got {rb_id}")

        self.rb_id = rb_id
        self.bearer = rb_id - 1  # TS 38.323 §5.9 / TS 33.401 §B.2.2: BEARER = rb_id - 1

        if is_srb is None:
            self.is_srb = rb_id in (1, 2)
        else:
            self.is_srb = bool(is_srb)

        side = entity_side.lower()
        if side not in ("ue", "gnb"):
            raise ValueError(f"entity_side must be 'ue' or 'gnb', got {entity_side}")
        self.entity_side = side

        if tx_direction is not None:
            self.tx_direction = tx_direction
        else:
            self.tx_direction = 0 if self.entity_side == "ue" else 1

        if rx_direction is not None:
            self.rx_direction = rx_direction
        else:
            self.rx_direction = 1 if self.entity_side == "ue" else 0

        # Security configuration
        self.integrity_enabled: bool = False
        self._ciphering_enabled: bool = False
        self.tx_ciphering_enabled: bool = False
        self.rx_ciphering_enabled: bool = False
        self._key_int: Optional[bytes] = None
        self._key_enc: Optional[bytes] = None

        # Transmitter state
        self.tx_sn: int = 0
        self.tx_hfn: int = 0

        # Receiver state
        self.last_rx_count: int = -1
        self._received_counts: Set[int] = set()

        # Thread safety lock (TS 38.323 multi-threaded / concurrent access)
        self._lock = threading.RLock()

    @property
    def ciphering_enabled(self) -> bool:
        """General ciphering status."""
        with self._lock:
            return self._ciphering_enabled

    @ciphering_enabled.setter
    def ciphering_enabled(self, val: bool) -> None:
        with self._lock:
            b = bool(val and self._key_enc is not None)
            self._ciphering_enabled = b
            self.tx_ciphering_enabled = b
            self.rx_ciphering_enabled = b

    def set_security(
        self,
        key_int: Optional[bytes] = None,
        key_enc: Optional[bytes] = None,
        enable_integrity: bool = True,
        enable_ciphering: bool = True,
        enable_tx_ciphering: Optional[bool] = None,
        enable_rx_ciphering: Optional[bool] = None,
    ) -> None:
        """Configure and activate AS security (128-NIA2 / 128-NEA2).

        Args:
            key_int: 16-byte integrity key (K_RRCint or K_UPint).
            key_enc: 16-byte ciphering key (K_RRCenc or K_UPenc).
            enable_integrity: Whether to activate integrity protection.
            enable_ciphering: Whether to activate ciphering (both directions).
            enable_tx_ciphering: Optional explicit override for Tx ciphering.
            enable_rx_ciphering: Optional explicit override for Rx ciphering.
        """
        with self._lock:
            if key_int is not None:
                if not isinstance(key_int, (bytes, bytearray)) or len(key_int) != 16:
                    raise ValueError("Integrity key must be exactly 16 bytes")
                self._key_int = bytes(key_int)
            if key_enc is not None:
                if not isinstance(key_enc, (bytes, bytearray)) or len(key_enc) != 16:
                    raise ValueError("Ciphering key must be exactly 16 bytes")
                self._key_enc = bytes(key_enc)

            self.integrity_enabled = bool(enable_integrity and self._key_int is not None)
            self._ciphering_enabled = bool(enable_ciphering and self._key_enc is not None)
            if enable_tx_ciphering is not None:
                self.tx_ciphering_enabled = bool(enable_tx_ciphering and self._key_enc is not None)
            else:
                self.tx_ciphering_enabled = self._ciphering_enabled

            if enable_rx_ciphering is not None:
                self.rx_ciphering_enabled = bool(enable_rx_ciphering and self._key_enc is not None)
            else:
                self.rx_ciphering_enabled = self._ciphering_enabled

    @property
    def current_tx_count(self) -> int:
        """Current Tx COUNT value: (HFN << 12) | SN."""
        with self._lock:
            return (self.tx_hfn << 12) | self.tx_sn

    def send(self, sdu: bytes) -> bytes:
        """Process an outgoing SDU into a PDCP PDU.

        Applies sequence numbering, integrity protection, and ciphering.

        Args:
            sdu: Payload bytes to transmit.

        Returns:
            Encoded PDCP PDU bytes.
        """
        if not isinstance(sdu, (bytes, bytearray)):
            raise TypeError(f"SDU must be bytes, got {type(sdu).__name__}")

        sdu_bytes = bytes(sdu)
        with self._lock:
            count = (self.tx_hfn << 12) | self.tx_sn
            if count >= MAX_COUNT:
                raise RuntimeError("PDCP Tx COUNT exhausted (2^32 - 1); transmission rejected.")

            sn = self.tx_sn

            if self.is_srb:
                # 3GPP TS 38.323 §6.2.2.1: SRB Data PDU Header (2 octets)
                # 4 bits R (0) + 12 bits SN
                header = struct.pack(">H", sn & 0x0FFF)

                # Integrity calculation (TS 38.323 §5.9):
                # Computed over Header + SDU
                if self.integrity_enabled:
                    if self._key_int is None:
                        raise RuntimeError("Integrity enabled but no key_int configured")
                    mac_i = compute_nia2(
                        self._key_int,
                        count,
                        self.bearer,
                        self.tx_direction,
                        header + sdu_bytes,
                    )
                else:
                    # TS 38.323 §6.3.4: MAC-I field set to 0x00000000 if not enabled
                    mac_i = b"\x00\x00\x00\x00"

                # Ciphering (TS 38.323 §5.8):
                # Ciphering applies to Data + MAC-I (Header is NOT ciphered)
                payload_to_cipher = sdu_bytes + mac_i
                if self.tx_ciphering_enabled:
                    if self._key_enc is None:
                        raise RuntimeError("Ciphering enabled but no key_enc configured")
                    ciphered_payload = compute_nea2(
                        self._key_enc,
                        count,
                        self.bearer,
                        self.tx_direction,
                        payload_to_cipher,
                    )
                else:
                    ciphered_payload = payload_to_cipher

                pdu = header + ciphered_payload

            else:
                # 3GPP TS 38.323 §6.2.2.2: DRB Data PDU Header (2 octets)
                # Bit 15: D/C (1 = Data PDU)
                # Bits 14..12: R (0)
                # Bits 11..0: SN (12 bits)
                w = (1 << 15) | (sn & 0x0FFF)
                header = struct.pack(">H", w)

                # DRBs: ciphering applies to SDU directly
                if self.tx_ciphering_enabled:
                    if self._key_enc is None:
                        raise RuntimeError("Ciphering enabled but no key_enc configured")
                    ciphered_sdu = compute_nea2(
                        self._key_enc,
                        count,
                        self.bearer,
                        self.tx_direction,
                        sdu_bytes,
                    )
                else:
                    ciphered_sdu = sdu_bytes

                pdu = header + ciphered_sdu

            # Monotonically advance transmitter state for next transmission
            self.tx_sn = (self.tx_sn + 1) % SN_MODULO_12BIT
            if self.tx_sn == 0:
                self.tx_hfn += 1

            return pdu

    def receive(self, pdu: bytes) -> bytes:
        """Process an incoming PDCP PDU and return the deciphered, verified SDU.

        Args:
            pdu: Raw received PDU bytes.

        Returns:
            Deciphered and verified SDU bytes.

        Raises:
            PdcpIntegrityError: If integrity verification fails (MAC-I mismatch).
            PdcpDuplicateError: If a replayed or duplicate COUNT is detected.
            PdcpError: If PDU format is malformed or invalid.
        """
        if not isinstance(pdu, (bytes, bytearray)):
            raise TypeError(f"PDU must be bytes, got {type(pdu).__name__}")

        pdu_bytes = bytes(pdu)
        with self._lock:
            if self.is_srb:
                # SRB PDU minimum size: 2 bytes header + 4 bytes MAC-I = 6 bytes
                if len(pdu_bytes) < 6:
                    raise PdcpError(f"SRB PDU too short ({len(pdu_bytes)} bytes < 6)")

                header = pdu_bytes[:2]
                sn = struct.unpack(">H", header)[0] & 0x0FFF

                # Calculate Rx COUNT with HFN rollover handling (TS 38.323 §5.2.2.2)
                rx_count = self._compute_rx_count(sn)

                # Replay / duplicate detection
                if rx_count in self._received_counts or rx_count <= self.last_rx_count:
                    raise PdcpDuplicateError(
                        f"Duplicate / replayed PDU detected (COUNT={rx_count}, last={self.last_rx_count})"
                    )

                # Deciphering: Decipher Data + MAC-I (header is not ciphered)
                raw_payload = pdu_bytes[2:]
                if self.rx_ciphering_enabled:
                    if self._key_enc is None:
                        raise RuntimeError("Ciphering enabled but no key_enc configured")
                    deciphered = compute_nea2(
                        self._key_enc,
                        rx_count,
                        self.bearer,
                        self.rx_direction,
                        raw_payload,
                    )
                else:
                    deciphered = raw_payload

                sdu = deciphered[:-4]
                rx_mac_i = deciphered[-4:]

                # Integrity verification
                if self.integrity_enabled:
                    if self._key_int is None:
                        raise RuntimeError("Integrity enabled but no key_int configured")
                    calc_mac_i = compute_nia2(
                        self._key_int,
                        rx_count,
                        self.bearer,
                        self.rx_direction,
                        header + sdu,
                    )
                    if not hmac.compare_digest(calc_mac_i, rx_mac_i):
                        # Discard PDU and signal integrity failure
                        raise PdcpIntegrityError(
                            f"PDCP integrity verification failed on SRB{self.rb_id} (COUNT={rx_count})"
                        )

                # Accept PDU
                self.last_rx_count = rx_count
                self._received_counts.add(rx_count)
                if len(self._received_counts) > 2048:
                    self._received_counts.clear()
                return sdu

            else:
                # DRB PDU minimum size: 2 bytes header
                if len(pdu_bytes) < 2:
                    raise PdcpError(f"DRB PDU too short ({len(pdu_bytes)} bytes < 2)")

                header = pdu_bytes[:2]
                hdr_val = struct.unpack(">H", header)[0]
                # 3GPP TS 38.323 §6.2.2.2 / §6.3.7: Bit 15 is D/C (1 = Data PDU, 0 = Control PDU)
                if not (hdr_val & 0x8000):
                    raise PdcpError(f"Control PDU not supported (D/C=0, header={hdr_val:#06x})")
                sn = hdr_val & 0x0FFF

                rx_count = self._compute_rx_count(sn)
                if rx_count in self._received_counts or rx_count <= self.last_rx_count:
                    raise PdcpDuplicateError(
                        f"Duplicate / replayed PDU detected (COUNT={rx_count}, last={self.last_rx_count})"
                    )

                raw_sdu = pdu_bytes[2:]
                if self.rx_ciphering_enabled:
                    if self._key_enc is None:
                        raise RuntimeError("Ciphering enabled but no key_enc configured")
                    sdu = compute_nea2(
                        self._key_enc,
                        rx_count,
                        self.bearer,
                        self.rx_direction,
                        raw_sdu,
                    )
                else:
                    sdu = raw_sdu

                self.last_rx_count = rx_count
                self._received_counts.add(rx_count)
                if len(self._received_counts) > 2048:
                    self._received_counts.clear()
                return sdu

    def _compute_rx_count(self, sn: int) -> int:
        """Derive Rx COUNT taking into account 12-bit SN rollover window."""
        if self.last_rx_count == -1:
            return sn

        last_sn = self.last_rx_count & 0x0FFF
        last_hfn = self.last_rx_count >> 12

        if sn < last_sn and (last_sn - sn) >= WINDOW_HALF_12BIT:
            # SN wrapped around (e.g. 4095 -> 0)
            rx_hfn = last_hfn + 1
        elif sn > last_sn and (sn - last_sn) >= WINDOW_HALF_12BIT:
            # Out-of-order previous cycle
            rx_hfn = max(0, last_hfn - 1)
        else:
            rx_hfn = last_hfn

        return (rx_hfn << 12) | sn
