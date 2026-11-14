"""UE PDU Session Management (3GPP TS 24.501 §6.4.1 / TS 38.331 §5.3.5 / TS 37.324).

Implements UE-side PDU session lifecycle:
- Builds PDU Session Establishment Request in UL NAS Transport
- Configures DRB1 PDCP entity and SDAP entity upon RRCReconfiguration
- Extracts allocated UE IPv4 address from PDU Session Establishment Accept
- Tracks PDU Session state (ACTIVE, REJECTED, RELEASED)
"""

from dataclasses import dataclass, field
import logging
from typing import Any, Callable, Dict, Optional, Tuple
import uuid

from emu5g.crypto.kdf import derive_k_up_enc, derive_k_up_int
from emu5g.nas.fgsm import (
    build_pdu_session_establishment_request,
    build_ul_nas_transport,
    decode_dl_nas_transport,
    decode_pdu_session_establishment_accept,
    decode_pdu_session_establishment_reject,
)
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.protocols.sdap import SdapEntity

logger = logging.getLogger(__name__)


@dataclass
class UePduSession:
    """UE PDU Session entity maintaining IP address and DRB/SDAP protocol stack."""

    pdu_session_id: int
    dnn: str = "internet"
    s_nssai: int = 1
    state: str = "ESTABLISHING"  # ESTABLISHING, ACTIVE, REJECTED, RELEASED
    ue_ip: Optional[str] = None
    qfi: int = 1
    drb_id: Optional[int] = None
    pdcp_entity: Optional[PdcpEntity] = None
    sdap_entity: Optional[SdapEntity] = None
    last_reject_cause: Optional[int] = None
    session_ambr: Optional[Tuple[int, int]] = None


class UePduManager:
    """Manages active PDU sessions on the UE."""

    def __init__(
        self,
        ue_rrc: Any,
        ue_nas: Any,
        clock: Optional[Any] = None,
        run_id: Optional[str] = None,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> None:
        self.ue_rrc = ue_rrc
        self.ue_nas = ue_nas
        self.clock = clock
        self.run_id = run_id or str(uuid.uuid4())
        self.trace_callback = trace_callback

        self.sessions: Dict[int, UePduSession] = {}

    def initiate_establishment(
        self,
        pdu_session_id: int = 1,
        dnn: str = "internet",
        s_nssai: int = 1,
        pti: int = 1,
    ) -> bytes:
        """Construct and transmit UL NAS Transport carrying PDU Session Establishment Request."""
        session = UePduSession(
            pdu_session_id=pdu_session_id,
            dnn=dnn,
            s_nssai=s_nssai,
            state="ESTABLISHING",
        )
        self.sessions[pdu_session_id] = session

        req_pdu = build_pdu_session_establishment_request(
            pdu_session_id=pdu_session_id,
            pti=pti,
        )

        ul_nas = build_ul_nas_transport(
            pdu_session_id=pdu_session_id,
            payload_container=req_pdu,
            request_type=1,  # initial request
            dnn=dnn,
            s_nssai=s_nssai,
        )

        # Protect with active NAS security context
        protected_nas = self.ue_nas.send_protected_ul_nas(
            plain_pdu=ul_nas,
            sec_hdr_type=2,  # Integrity and ciphered
        )

        # Transmit via RRC SRB1/SRB2
        if self.ue_rrc:
            self.ue_rrc.send_ul_information_transfer(protected_nas)

        logger.info(
            f"UE: Initiated PDU Session Establishment for ID={pdu_session_id}, DNN='{dnn}', S-NSSAI={s_nssai}"
        )
        return protected_nas

    def handle_dl_nas_sm(self, raw_nas_bytes: bytes) -> Optional[UePduSession]:
        """Handle incoming DL NAS Transport message carrying 5GSM Accept or Reject."""
        try:
            decoded_transport = decode_dl_nas_transport(raw_nas_bytes)
        except Exception as e:
            logger.warning(f"UE: Failed to decode DL NAS Transport: {e}")
            return None

        pdu_session_id = decoded_transport.get("pdu_session_id", 1)
        sm_pdu = decoded_transport.get("payload_container", b"")

        session = self.sessions.get(pdu_session_id)
        if not session:
            session = UePduSession(pdu_session_id=pdu_session_id)
            self.sessions[pdu_session_id] = session

        if not sm_pdu or len(sm_pdu) < 3:
            return session

        msg_type = sm_pdu[2]
        # PDU Session Establishment Accept (0xC2)
        if msg_type == 0xC2:
            try:
                acc = decode_pdu_session_establishment_accept(sm_pdu)
                session.ue_ip = acc.get("pdu_address_ipv4")
                session.state = "ACTIVE"
                session.qfi = 1
                session.session_ambr = acc.get("session_ambr")
                logger.info(
                    f"UE: PDU Session {pdu_session_id} established! Allocated IP: {session.ue_ip}"
                )
            except Exception as e:
                logger.warning(f"UE: Failed to decode PDU Session Establishment Accept: {e}")

        # PDU Session Establishment Reject (0xC3)
        elif msg_type == 0xC3:
            try:
                rej = decode_pdu_session_establishment_reject(sm_pdu)
                session.state = "REJECTED"
                session.last_reject_cause = rej.get("cause")
                logger.warning(
                    f"UE: PDU Session {pdu_session_id} rejected with cause: {session.last_reject_cause}"
                )
            except Exception as e:
                logger.warning(f"UE: Failed to decode PDU Session Establishment Reject: {e}")

        return session

    def configure_drb1(
        self,
        pdu_session_id: int = 1,
        drb_id: int = 1,
        k_gnb: Optional[bytes] = None,
    ) -> None:
        """Configure DRB1 PDCP entity and SDAP entity upon RRCReconfiguration."""
        session = self.sessions.get(pdu_session_id)
        if not session:
            session = UePduSession(pdu_session_id=pdu_session_id)
            self.sessions[pdu_session_id] = session

        session.drb_id = drb_id

        # Setup PDCP entity for DRB1 (rb_id=3, BEARER = rb_id - 1 = 2)
        # TS 38.323 §5.9 / TS 33.501 §A.8
        pdcp = PdcpEntity(rb_id=3, is_srb=False, entity_side="ue")
        if k_gnb:
            k_up_enc = derive_k_up_enc(k_gnb)
            k_up_int = derive_k_up_int(k_gnb)
            pdcp.configure_keys(k_enc=k_up_enc, k_int=k_up_int, cipher_algo=2, integ_algo=2)
        session.pdcp_entity = pdcp

        # Setup SDAP entity
        session.sdap_entity = SdapEntity(
            pdu_session_id=pdu_session_id,
            drb_id=drb_id,
            has_ul_header=True,
            has_dl_header=False,
            default_drb=True,
        )
        logger.info(f"UE: Configured DRB{drb_id} (PDCP & SDAP) for PDU Session {pdu_session_id}")
