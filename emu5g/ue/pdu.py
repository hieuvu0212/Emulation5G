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

from emu5g.common.trace import make_trace_event
from emu5g.crypto.kdf import derive_k_up_enc, derive_k_up_int
from emu5g.nas.fgsm import (
    build_pdu_session_establishment_request,
    build_pdu_session_modification_complete,
    build_pdu_session_release_complete,
    build_pdu_session_release_request,
    build_ul_nas_transport,
    decode_dl_nas_transport,
    decode_pdu_session_establishment_accept,
    decode_pdu_session_establishment_reject,
    decode_pdu_session_modification_command,
    decode_pdu_session_release_command,
    decode_pdu_session_release_reject,
)
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.protocols.sdap import SdapEntity
from emu5g.ue.ip import (
    IP_PROTO_ICMP,
    IP_PROTO_UDP,
    build_udp_datagram,
    parse_udp_datagram,
    build_icmp_echo_request,
    build_ipv4_packet,
)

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
    five_qi: int = 9
    qos_flow_descriptions: list = field(default_factory=list)
    drb_id: Optional[int] = None
    pdcp_entity: Optional[PdcpEntity] = None
    sdap_entity: Optional[SdapEntity] = None
    last_reject_cause: Optional[int] = None
    session_ambr: Optional[Tuple[int, int]] = None
    drb2_active: bool = False
    drbs: Dict[int, Dict[str, Any]] = field(default_factory=dict)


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
        self.received_pings: list[Dict[str, Any]] = []
        self.on_dl_udp: Optional[Callable[..., None]] = None
        if self.ue_rrc:
            self.ue_rrc.pdu_manager = self
        if self.ue_nas:
            self.ue_nas.pdu_manager = self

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

        # Protect and dispatch with active NAS security context
        protected_nas = self.ue_nas.send_protected_ul_nas(
            plain_pdu=ul_nas,
            sec_hdr_type=2,  # Integrity and ciphered
        )
        if self.ue_rrc and not getattr(self.ue_nas, "send_ul_nas", None):
            self.ue_rrc.send_ul_information_transfer(protected_nas)

        logger.info(
            f"UE: Initiated PDU Session Establishment for ID={pdu_session_id}, DNN='{dnn}', S-NSSAI={s_nssai}"
        )
        if self.trace_callback:
            now_ms = self.clock.now_ms() if self.clock else 0
            ev = make_trace_event(
                run_id=getattr(self.ue_rrc, "run_id", "pdu"),
                ts_sim_ms=now_ms,
                src="UE",
                dst="AMF",
                iface="Uu",
                proto="nas-5gs",
                name="PduSessionEstablishmentRequest",
                kind="msg",
                raw_hex=protected_nas.hex(),
                plain_hex=ul_nas.hex(),
            )
            self.trace_callback(ev)
        return protected_nas

    def initiate_release(
        self,
        pdu_session_id: int = 1,
        cause: int = 36,
        pti: int = 1,
    ) -> bytes:
        """Initiate UE-requested PDU Session Release (TS 24.501 §6.4.3 / §8.3.12)."""
        session = self.sessions.get(pdu_session_id)
        dnn = session.dnn if session else "internet"
        s_nssai = session.s_nssai if session else 1

        rel_req = build_pdu_session_release_request(
            pdu_session_id=pdu_session_id,
            pti=pti,
            cause=cause,
        )

        ul_nas = build_ul_nas_transport(
            pdu_session_id=pdu_session_id,
            payload_container=rel_req,
            request_type=1,
            dnn=dnn,
            s_nssai=s_nssai,
        )

        protected_nas = self.ue_nas.send_protected_ul_nas(
            plain_pdu=ul_nas,
            sec_hdr_type=2,
        )
        if self.ue_rrc and not getattr(self.ue_nas, "send_ul_nas", None):
            self.ue_rrc.send_ul_information_transfer(protected_nas)

        logger.info(
            f"UE: Initiated PDU Session Release for ID={pdu_session_id}, cause={cause}"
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

        if not sm_pdu or len(sm_pdu) < 4:
            return session

        msg_type = sm_pdu[3]
        # PDU Session Establishment Accept (0xC2)
        if msg_type == 0xC2:
            try:
                acc = decode_pdu_session_establishment_accept(sm_pdu)
                session.ue_ip = acc.get("ue_ip") or acc.get("pdu_address_ipv4")
                session.state = "ACTIVE"
                session.qfi = 1
                session.session_ambr = acc.get("session_ambr")
                logger.info(
                    f"UE: PDU Session {pdu_session_id} established! Allocated IP: {session.ue_ip}"
                )
            except Exception as e:
                logger.warning(f"UE: Failed to decode PDU Session Establishment Accept: {e}")
            if self.trace_callback:
                now_ms = self.clock.now_ms() if self.clock else 0
                ev = make_trace_event(
                    run_id=getattr(self.ue_rrc, "run_id", "pdu"),
                    ts_sim_ms=now_ms,
                    src="AMF",
                    dst="UE",
                    iface="Uu",
                    proto="nas-5gs",
                    name="PduSessionEstablishmentAccept",
                    kind="msg",
                    raw_hex=raw_nas_bytes.hex(),
                    plain_hex=raw_nas_bytes.hex(),
                )
                self.trace_callback(ev)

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

        # PDU Session Modification Command (0xCB)
        elif msg_type == 0xCB:
            try:
                mod_cmd = decode_pdu_session_modification_command(sm_pdu)
                session.session_ambr = mod_cmd.get("session_ambr")
                if mod_cmd.get("qos_flow_descriptions"):
                    session.qos_flow_descriptions = mod_cmd["qos_flow_descriptions"]
                if mod_cmd.get("delete_rule"):
                    session.qfi = 1
                    session.five_qi = 9
                    session.drbs.pop(2, None)
                    session.drb2_active = False
                else:
                    if mod_cmd.get("qfi") is not None:
                        session.qfi = mod_cmd["qfi"]
                    if mod_cmd.get("five_qi") is not None:
                        session.five_qi = mod_cmd["five_qi"]
                session.state = "ACTIVE"
                logger.info(
                    f"UE: PDU Session {pdu_session_id} modified QoS: {session.session_ambr}"
                )
                pti = mod_cmd.get("pti", 1)
                cpl_pdu = build_pdu_session_modification_complete(pdu_session_id=pdu_session_id, pti=pti)
                ul_nas = build_ul_nas_transport(
                    pdu_session_id=pdu_session_id,
                    payload_container=cpl_pdu,
                    dnn=session.dnn,
                    s_nssai=session.s_nssai,
                )
                prot_nas = self.ue_nas.send_protected_ul_nas(ul_nas)
                if self.ue_rrc and not getattr(self.ue_nas, "send_ul_nas", None):
                    self.ue_rrc.send_ul_information_transfer(prot_nas)
            except Exception as e:
                logger.warning(f"UE: Failed to process PDU Session Modification Command: {e}")

        # PDU Session Release Command (0xD3)
        elif msg_type == 0xD3:
            try:
                rel_cmd = decode_pdu_session_release_command(sm_pdu)
                session.state = "RELEASED"
                session.drb_id = None
                session.pdcp_entity = None
                session.sdap_entity = None
                logger.info(
                    f"UE: PDU Session {pdu_session_id} released! Cause: {rel_cmd.get('cause')}"
                )
                pti = rel_cmd.get("pti", 1)
                cpl_pdu = build_pdu_session_release_complete(pdu_session_id=pdu_session_id, pti=pti)
                ul_nas = build_ul_nas_transport(
                    pdu_session_id=pdu_session_id,
                    payload_container=cpl_pdu,
                    dnn=session.dnn,
                    s_nssai=session.s_nssai,
                )
                prot_nas = self.ue_nas.send_protected_ul_nas(ul_nas)
                if self.ue_rrc and not getattr(self.ue_nas, "send_ul_nas", None):
                    self.ue_rrc.send_ul_information_transfer(prot_nas)
            except Exception as e:
                logger.warning(f"UE: Failed to process PDU Session Release Command: {e}")

        # PDU Session Release Reject (0xD2)
        elif msg_type == 0xD2:
            try:
                rej = decode_pdu_session_release_reject(sm_pdu)
                session.state = "RELEASE_REJECTED"
                session.last_reject_cause = rej.get("cause")
                logger.warning(
                    f"UE: PDU Session {pdu_session_id} release rejected with cause: {session.last_reject_cause}"
                )
            except Exception as e:
                logger.warning(f"UE: Failed to decode PDU Session Release Reject: {e}")

        return session

    def configure_drb2(
        self,
        pdu_session_id: int = 1,
        drb_id: int = 2,
        k_gnb: Optional[bytes] = None,
        qfi: int = 2,
    ) -> None:
        """Configure dedicated DRB (e.g. DRB2 for VoNR 5QI=1) PDCP and SDAP entities."""
        session = self.sessions.get(pdu_session_id)
        if not session:
            session = UePduSession(pdu_session_id=pdu_session_id)
            self.sessions[pdu_session_id] = session
        pdcp = PdcpEntity(rb_id=drb_id + 2, is_srb=False, entity_side="ue")
        if k_gnb:
            pdcp.set_security(key_int=derive_k_up_int(k_gnb), key_enc=derive_k_up_enc(k_gnb))
        sdap = SdapEntity(pdu_session_id=pdu_session_id, drb_id=drb_id, has_ul_header=True, has_dl_header=False)
        session.drbs[drb_id] = {"pdcp": pdcp, "sdap": sdap, "qfi": qfi}
        if drb_id == 2:
            session.drb2_active = True
        logger.info(f"UE: Configured dedicated DRB{drb_id} (QFI={qfi}) for PDU Session {pdu_session_id}")

    def release_drb2(
        self,
        pdu_session_id: Optional[int] = None,
        drb_id: int = 2,
    ) -> None:
        """Release dedicated DRB (e.g. DRB2 on SIP BYE) from UE PDU session."""
        targets = [self.sessions[pdu_session_id]] if (pdu_session_id and pdu_session_id in self.sessions) else list(self.sessions.values())
        for sess in targets:
            sess.drbs.pop(drb_id, None)
            if drb_id == 2:
                sess.drb2_active = False
        logger.info(f"UE: Released dedicated DRB{drb_id}")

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
            pdcp.set_security(key_int=k_up_int, key_enc=k_up_enc)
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

    def send_ip_packet(
        self,
        pdu_session_id: int,
        ip_bytes: bytes,
        qfi: int = 1,
    ) -> bytes:
        """Transmit an IP packet over DRB1 via SDAP and PDCP layers."""
        session = self.sessions.get(pdu_session_id)
        if not session or not session.sdap_entity or not session.pdcp_entity:
            raise RuntimeError(f"PDU Session {pdu_session_id} DRB1 not configured")

        # 1. SDAP Encapsulation (UL header with QFI)
        sdap_pdu = session.sdap_entity.process_ul(ip_bytes, qfi=qfi)
        # 2. PDCP Encapsulation (SN, integrity, ciphering)
        pdcp_pdu = session.pdcp_entity.send(sdap_pdu)
        return pdcp_pdu

    def receive_drb_packet(
        self,
        pdu_session_id: int,
        drb_pdu: bytes,
    ) -> Tuple[int, bytes]:
        """Receive and decapsulate a packet from DRB1 through PDCP and SDAP layers."""
        session = self.sessions.get(pdu_session_id)
        if not session or not session.sdap_entity or not session.pdcp_entity:
            raise RuntimeError(f"PDU Session {pdu_session_id} DRB1 not configured")

        # 1. PDCP Decapsulation
        sdap_pdu = session.pdcp_entity.receive(drb_pdu)
        # 2. SDAP Decapsulation
        qfi, ip_packet = session.sdap_entity.process_dl(sdap_pdu)
        return qfi, ip_packet

    def send_udp_over_drb(
        self,
        pdu_session_id: int = 1,
        dst_ip: str = "127.0.0.26",
        src_port: int = 5060,
        dst_port: int = 5060,
        udp_payload: bytes = b"",
        qfi: Optional[int] = None,
    ) -> bytes:
        """Encapsulate UDP datagram in IPv4/SDAP/PDCP and send over Air UL_DRB_MESSAGE."""
        session = self.sessions.get(pdu_session_id)
        if not session or not session.ue_ip:
            raise RuntimeError(f"PDU Session {pdu_session_id} does not have an allocated IP")
        udp_pkt = build_udp_datagram(
            src_port=src_port,
            dst_port=dst_port,
            payload=udp_payload,
            src_ip=session.ue_ip,
            dst_ip=dst_ip,
        )
        ip_pkt = build_ipv4_packet(
            src_ip=session.ue_ip,
            dst_ip=dst_ip,
            proto=IP_PROTO_UDP,
            payload=udp_pkt,
        )
        actual_qfi = qfi if qfi is not None else session.qfi
        drb_pdu = self.send_ip_packet(pdu_session_id=pdu_session_id, ip_bytes=ip_pkt, qfi=actual_qfi)
        if self.ue_rrc and getattr(self.ue_rrc, "air_client", None):
            self.ue_rrc.air_client.send_ul_drb(
                drb_id=session.drb_id or 1,
                pdu_session_id=pdu_session_id,
                pdu_bytes=drb_pdu,
                c_rnti=getattr(self.ue_rrc, "c_rnti", 1) or 1,
            )
        return ip_pkt

    def send_ping(
        self,
        pdu_session_id: int = 1,
        dst_ip: str = "8.8.8.8",
        ident: int = 1,
        seq: int = 1,
        payload: bytes = b"Emu5GPingTest",
    ) -> Tuple[bytes, bytes]:
        """Build and transmit an ICMP Echo Request over DRB1."""
        session = self.sessions.get(pdu_session_id)
        if not session or not session.ue_ip:
            raise RuntimeError(f"PDU Session {pdu_session_id} does not have an allocated IP")

        icmp_req = build_icmp_echo_request(ident=ident, seq=seq, payload=payload)
        ip_pkt = build_ipv4_packet(
            src_ip=session.ue_ip,
            dst_ip=dst_ip,
            proto=IP_PROTO_ICMP,
            payload=icmp_req,
            ident=ident,
        )
        drb_pdu = self.send_ip_packet(pdu_session_id=pdu_session_id, ip_bytes=ip_pkt, qfi=session.qfi)
        if self.ue_rrc and getattr(self.ue_rrc, "air_client", None):
            self.ue_rrc.air_client.send_ul_drb(
                drb_id=session.drb_id or 1,
                pdu_session_id=pdu_session_id,
                pdu_bytes=drb_pdu,
                c_rnti=getattr(self.ue_rrc, "c_rnti", 1) or 1,
            )
        return ip_pkt, drb_pdu

    def handle_dl_drb_air_message(self, msg: Dict[str, Any]) -> None:
        """Handle incoming DL_DRB_MESSAGE from AirProcess, decode PDCP/SDAP and extract IP/ICMP."""
        from emu5g.ue.ip import parse_icmp_packet, parse_ipv4_packet
        pdu_id = msg.get("pdu_session_id", 1)
        raw_pdu = msg.get("pdu", b"")
        if isinstance(raw_pdu, str):
            raw_pdu = bytes.fromhex(raw_pdu)
        try:
            qfi, ip_packet = self.receive_drb_packet(pdu_id, raw_pdu)
            ip_info = parse_ipv4_packet(ip_packet)
            if ip_info.get("proto") == IP_PROTO_UDP:
                udp_info = parse_udp_datagram(ip_info["payload"])
                if self.on_dl_udp:
                    self.on_dl_udp(pdu_id, qfi, ip_info, udp_info)
            else:
                icmp_info = parse_icmp_packet(ip_info["payload"])
                entry = {"ip": ip_info, "icmp": icmp_info, "qfi": qfi, "raw": ip_packet}
                self.received_pings.append(entry)
            if getattr(self, "on_dl_packet", None):
                self.on_dl_packet(pdu_id, qfi, ip_packet)
        except Exception as e:
            logger.warning(f"UE PDU: Error handling DL DRB packet: {e}")

