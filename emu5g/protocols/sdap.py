"""Service Data Adaptation Protocol (SDAP) Entity (3GPP TS 37.324).

Implements SDAP Data PDU encapsulation and decapsulation for mapping
QoS flows (QFI) to Data Radio Bearers (DRB).
"""

from dataclasses import dataclass
import logging
from typing import Optional, Tuple

logger = logging.getLogger(__name__)

# TS 37.324 §6.2.2.2 SDAP header for DL Data PDU
# TS 37.324 §6.2.2.3 SDAP header for UL Data PDU
SDAP_DC_DATA = 0x80  # D/C bit = 1 for Data PDU
SDAP_QFI_MASK = 0x3F  # 6-bit QFI (0..63)


@dataclass
class SdapEntity:
    """SDAP protocol entity configured per PDU Session (TS 37.324 §4.2)."""

    pdu_session_id: int
    drb_id: int = 1
    has_ul_header: bool = True
    has_dl_header: bool = False
    default_drb: bool = True

    def process_ul(self, sdu: bytes, qfi: int = 1) -> bytes:
        """Encapsulate UL SDU with 1-octet SDAP header if configured (TS 37.324 §6.2.2.3)."""
        if not self.has_ul_header:
            return sdu
        # 1-octet header: D/C (bit 7) = 1, R (bits 6,5) = 0, QFI (bits 0..5)
        hdr = bytes([SDAP_DC_DATA | (qfi & SDAP_QFI_MASK)])
        return hdr + sdu

    def process_dl(self, pdu: bytes) -> Tuple[int, bytes]:
        """Decapsulate DL PDU, extracting QFI and SDU (TS 37.324 §6.2.2.2)."""
        if not self.has_dl_header or len(pdu) == 0:
            return 1, pdu
        hdr = pdu[0]
        qfi = hdr & SDAP_QFI_MASK
        return qfi, pdu[1:]

    def process_ul_rx(self, pdu: bytes) -> Tuple[int, bytes]:
        """Decapsulate UL PDU at gNB receiver, extracting QFI and SDU (TS 37.324 §6.2.2.3)."""
        if not self.has_ul_header or len(pdu) == 0:
            return 1, pdu
        hdr = pdu[0]
        qfi = hdr & SDAP_QFI_MASK
        return qfi, pdu[1:]

    def process_dl_tx(self, sdu: bytes, qfi: int = 1) -> bytes:
        """Encapsulate DL SDU at gNB transmitter with DL header if configured (TS 37.324 §6.2.2.2)."""
        if not self.has_dl_header:
            return sdu
        hdr = bytes([SDAP_DC_DATA | (qfi & SDAP_QFI_MASK)])
        return hdr + sdu
