"""gNodeB PDU Session Resource Management (3GPP TS 38.413 §8.2.1 / TS 38.331 §5.3.5).

Coordinates DRB1 radio bearer establishment with UE and N3 GTP tunnel with UPF:
- Handles NGAP PDUSessionResourceSetupRequest from AMF
- Configures DRB1 (SDAP, PDCP) via RRCReconfiguration to UE
- On RRCReconfigurationComplete, allocates DL TEID and returns NGAP PDUSessionResourceSetupResponse
"""

import asyncio
import logging
from typing import Any, Callable, Dict, List, Optional, Tuple
import uuid

from emu5g.common.ids import IdAllocator
from emu5g.crypto.kdf import derive_k_up_enc, derive_k_up_int
from emu5g.ngap.codec import (
    decode_pdu_session_resource_modify_request_transfer,
    decode_pdu_session_resource_setup_request_transfer,
    encode_pdu_session_resource_modify_response,
    encode_pdu_session_resource_modify_response_transfer,
    encode_pdu_session_resource_release_response,
    encode_pdu_session_resource_setup_response,
    encode_pdu_session_resource_setup_response_transfer,
)
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.protocols.sdap import SdapEntity

logger = logging.getLogger(__name__)


class GnbPduController:
    """gNodeB controller for PDU Session Resources and DRB1 setup."""

    def __init__(
        self,
        n2_client: Any,
        rrc_conn: Any,
        gnb_ip: str = "127.0.0.2",
        dl_teid_start: int = 0x01000001,
        clock: Optional[Any] = None,
        run_id: Optional[str] = None,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> None:
        self.n2_client = n2_client
        self.rrc_conn = rrc_conn
        self.gnb_ip = gnb_ip
        self.clock = clock
        self.run_id = run_id or str(uuid.uuid4())
        self.trace_callback = trace_callback

        self.teid_allocator = IdAllocator("GnbDlTeid", dl_teid_start, 0xFFFFFFFF)
        # Map c_rnti -> Dict of active PDU sessions: pdu_session_id -> session data
        self.tunnels: Dict[int, Dict[int, Dict[str, Any]]] = {}
        # Pending setups waiting for RRCReconfigurationComplete: c_rnti -> List of pending sessions
        self.pending_setups: Dict[int, List[Dict[str, Any]]] = {}
        self.pending_modifies: Dict[int, List[Dict[str, Any]]] = {}
        self.pending_releases: Dict[int, List[Dict[str, Any]]] = {}

        if self.n2_client:
            self.n2_client.pdu_session_resource_setup_callback = self.handle_pdu_session_resource_setup_request
            self.n2_client.pdu_session_resource_modify_callback = self.handle_pdu_session_resource_modify_request
            self.n2_client.pdu_session_resource_release_callback = self.handle_pdu_session_resource_release_command

    def handle_pdu_session_resource_setup_request(
        self,
        c_rnti: int,
        ngap_msg: Dict[str, Any],
    ) -> None:
        """Process NGAP PDUSessionResourceSetupRequest from AMF."""
        named_ies = ngap_msg.get("named_ies", {})
        amf_ue_id = named_ies.get("amf_ue_ngap_id")
        ran_ue_id = named_ies.get("ran_ue_ngap_id")
        sessions = named_ies.get("sessions", [])

        if not sessions:
            logger.warning(f"gNB: PDUSessionResourceSetupRequest contains no sessions for C-RNTI 0x{c_rnti:04x}")
            return

        if c_rnti not in self.tunnels:
            self.tunnels[c_rnti] = {}
        if c_rnti not in self.pending_setups:
            self.pending_setups[c_rnti] = []

        nas_list = []
        for sess in sessions:
            pdu_id = sess.get("pdu_session_id", 1)
            nas_pdu = sess.get("nas_pdu", b"")
            transfer = sess.get("transfer")

            ul_teid = 0
            upf_ip = "127.0.0.7"
            qfi = 1

            if transfer is not None:
                try:
                    dec = decode_pdu_session_resource_setup_request_transfer(transfer)
                    ul_teid = dec.get("ul_teid", 0)
                    upf_ip = dec.get("upf_ip", upf_ip)
                    qfi = dec.get("qfi", 1)
                except Exception as e:
                    logger.warning(f"gNB: Error decoding RequestTransfer bytes: {e}")

            dl_teid = self.teid_allocator.allocate()
            pdcp = PdcpEntity(rb_id=3, is_srb=False, entity_side="gnb")
            k_gnb = None
            if self.rrc_conn:
                ue_ctx = getattr(self.rrc_conn, "ue_contexts", {}).get(c_rnti, {})
                if ue_ctx and amf_ue_id is not None:
                    ue_ctx["amf_ue_ngap_id"] = amf_ue_id
                k_gnb = ue_ctx.get("k_gnb") or getattr(self.rrc_conn, "k_gnb", None)
            if k_gnb:
                k_up_enc = derive_k_up_enc(k_gnb)
                k_up_int = derive_k_up_int(k_gnb)
                pdcp.set_security(key_int=k_up_int, key_enc=k_up_enc)
            sdap = SdapEntity(pdu_session_id=pdu_id, drb_id=1, has_ul_header=True, has_dl_header=False)
            sess_entry = {
                "pdu_session_id": pdu_id,
                "drb_id": 1,
                "dl_teid": dl_teid,
                "ul_teid": ul_teid,
                "upf_ip": upf_ip,
                "qfi": qfi,
                "amf_ue_id": amf_ue_id,
                "ran_ue_id": ran_ue_id,
                "pdcp_entity": pdcp,
                "sdap_entity": sdap,
            }
            self.pending_setups[c_rnti].append(sess_entry)
            self.tunnels[c_rnti][pdu_id] = sess_entry

            if nas_pdu:
                nas_list.append(nas_pdu)

        logger.info(
            f"gNB: Setup DRB1 and N3 tunnel for C-RNTI=0x{c_rnti:04x}: DL_TEID=0x{dl_teid:08x}, UL_TEID=0x{ul_teid:08x}"
        )

        # Send RRCReconfiguration with DRB1 configuration and NAS messages
        if self.rrc_conn:
            self.rrc_conn.send_rrc_reconfiguration(
                c_rnti=c_rnti,
                tx_id=1,
                srb_id=2,
                dedicated_nas_list=nas_list,
                drb_id=1,
                pdu_session_id=sessions[0].get("pdu_session_id", 1),
                qfi_list=[1],
            )

    def handle_pdu_session_resource_modify_request(
        self,
        c_rnti: int,
        ngap_msg: Dict[str, Any],
    ) -> None:
        """Process NGAP PDUSessionResourceModifyRequest from AMF."""
        if self.rrc_conn and getattr(self.rrc_conn, "eps_fallback_mode", None) in ("redirection", "handover"):
            named_ies = ngap_msg.get("named_ies", {})
            amf_ue_id = named_ies.get("amf_ue_ngap_id")
            ran_ue_id = named_ies.get("ran_ue_ngap_id")
            sessions = named_ies.get("sessions", [])
            pdu_id = sessions[0].get("pdu_session_id", 1) if sessions else 1
            failed_qfis = [2]
            if sessions and sessions[0].get("transfer"):
                try:
                    t_raw = sessions[0]["transfer"]
                    t_dec = decode_pdu_session_resource_modify_request_transfer(
                        bytes(t_raw) if isinstance(t_raw, (bytes, bytearray)) else t_raw
                    )
                    q_list = [f.get("qfi") for f in t_dec.get("add_or_modify_flows", []) if f.get("qfi") is not None]
                    if q_list:
                        failed_qfis = q_list
                except Exception:
                    pass
            if self.n2_client:
                r_id = self.n2_client.c_rnti_to_ran_id.get(c_rnti, ran_ue_id or 1)
                a_id = self.n2_client.ran_id_to_amf_id.get(r_id, amf_ue_id or 1)
                fail_tr = encode_pdu_session_resource_modify_response_transfer(
                    failed_flows=[
                        {"qfi": q, "cause": ("radioNetwork", "ims-voice-eps-fallback-or-rat-fallback-triggered")}
                        for q in failed_qfis
                    ]
                )
                rsp_pdu = encode_pdu_session_resource_modify_response(
                    amf_ue_ngap_id=a_id,
                    ran_ue_ngap_id=r_id,
                    pdu_session_id=pdu_id,
                    transfer_bytes=fail_tr,
                )
                async def _send_rsp_then_fallback() -> None:
                    await self.n2_client._send_pdu(rsp_pdu, "PDUSessionResourceModifyResponse")
                    self.rrc_conn.trigger_eps_fallback(c_rnti)

                loop = getattr(self.n2_client, "_loop", None)
                if loop and loop.is_running():
                    try:
                        cur = asyncio.get_running_loop()
                    except RuntimeError:
                        cur = None
                    if cur is loop:
                        asyncio.create_task(_send_rsp_then_fallback())
                    else:
                        asyncio.run_coroutine_threadsafe(_send_rsp_then_fallback(), loop)
                else:
                    self.rrc_conn.trigger_eps_fallback(c_rnti)
            else:
                self.rrc_conn.trigger_eps_fallback(c_rnti)
            return
        named_ies = ngap_msg.get("named_ies", {})
        amf_ue_id = named_ies.get("amf_ue_ngap_id")
        ran_ue_id = named_ies.get("ran_ue_ngap_id")
        sessions = named_ies.get("sessions", [])

        if c_rnti not in self.pending_modifies:
            self.pending_modifies[c_rnti] = []

        nas_list = []
        dedicated_qfis: List[int] = []
        release_drb_ids: List[int] = []
        released_qfis: List[int] = []
        for sess in sessions:
            pdu_id = sess.get("pdu_session_id", 1)
            nas_pdu = sess.get("nas_pdu")
            if nas_pdu:
                nas_list.append(nas_pdu)
            transfer_bytes = sess.get("transfer")
            sess_added: List[int] = []
            sess_released: List[int] = []
            if transfer_bytes:
                try:
                    t_dec = decode_pdu_session_resource_modify_request_transfer(bytes(transfer_bytes) if isinstance(transfer_bytes, (bytes, bytearray)) else transfer_bytes)
                    for flow in t_dec.get("add_or_modify_flows", []):
                        fqfi = flow.get("qfi")
                        f5qi = flow.get("five_qi")
                        if fqfi is not None and (f5qi == 1 or fqfi >= 2):
                            sess_added.append(fqfi)
                            if fqfi not in dedicated_qfis:
                                dedicated_qfis.append(fqfi)
                    for rflow in t_dec.get("release_flows", []):
                        rqfi = rflow.get("qfi")
                        if rqfi is not None:
                            sess_released.append(rqfi)
                            if rqfi not in released_qfis:
                                released_qfis.append(rqfi)
                            if rqfi >= 2 and 2 not in release_drb_ids:
                                release_drb_ids.append(2)
                except Exception as exc:
                    logger.warning(f"gNB: Failed to decode PDUSessionResourceModifyRequestTransfer: {exc}")

            self.pending_modifies[c_rnti].append({
                "pdu_session_id": pdu_id,
                "amf_ue_id": amf_ue_id,
                "ran_ue_id": ran_ue_id,
                "added_qfis": sess_added,
                "released_qfis": sess_released,
            })

        if self.rrc_conn:
            pdu_id = sessions[0].get("pdu_session_id", 1) if sessions else 1
            self.rrc_conn.send_rrc_reconfiguration(
                c_rnti=c_rnti,
                tx_id=1,
                srb_id=2,
                dedicated_nas_list=nas_list,
                drb_id=2 if dedicated_qfis else None,
                pdu_session_id=pdu_id if dedicated_qfis else None,
                qfi_list=dedicated_qfis or None,
                drb_to_release_list=release_drb_ids or None,
            )

    def handle_pdu_session_resource_release_command(
        self,
        c_rnti: int,
        ngap_msg: Dict[str, Any],
    ) -> None:
        """Process NGAP PDUSessionResourceReleaseCommand from AMF."""
        named_ies = ngap_msg.get("named_ies", {})
        amf_ue_id = named_ies.get("amf_ue_ngap_id")
        ran_ue_id = named_ies.get("ran_ue_ngap_id")
        sessions = named_ies.get("sessions", [])
        nas_pdu = named_ies.get("nas_pdu")

        if c_rnti not in self.pending_releases:
            self.pending_releases[c_rnti] = []

        nas_list = [nas_pdu] if nas_pdu else []
        for sess in sessions:
            pdu_id = sess.get("pdu_session_id", 1)
            self.pending_releases[c_rnti].append({
                "pdu_session_id": pdu_id,
                "amf_ue_id": amf_ue_id,
                "ran_ue_id": ran_ue_id,
            })

        if self.rrc_conn:
            self.rrc_conn.send_rrc_reconfiguration(
                c_rnti=c_rnti,
                tx_id=1,
                srb_id=2,
                dedicated_nas_list=nas_list,
                drb_to_release_list=[1],
            )

    async def handle_rrc_reconfiguration_complete(self, c_rnti: int) -> None:
        """Handle RRCReconfigurationComplete from UE, send Response to AMF."""
        # 1. Check pending setups
        pending_setups = self.pending_setups.pop(c_rnti, [])
        for sess in pending_setups:
            pdu_id = sess["pdu_session_id"]
            dl_teid = sess["dl_teid"]
            qfi = sess["qfi"]

            resp_transfer = encode_pdu_session_resource_setup_response_transfer(
                dl_teid=dl_teid,
                gnb_ip=self.gnb_ip,
                qfi=qfi,
            )

            if self.n2_client:
                ran_ue_id = self.n2_client.c_rnti_to_ran_id.get(c_rnti, sess["ran_ue_id"])
                amf_ue_id = self.n2_client.ran_id_to_amf_id.get(ran_ue_id, sess["amf_ue_id"])

                pdu = encode_pdu_session_resource_setup_response(
                    amf_ue_ngap_id=amf_ue_id,
                    ran_ue_ngap_id=ran_ue_id,
                    pdu_session_id=pdu_id,
                    transfer_bytes=resp_transfer,
                )
                await self.n2_client._send_pdu(pdu, "PDUSessionResourceSetupResponse")
                logger.info(
                    f"gNB: Sent NGAP PDUSessionResourceSetupResponse for C-RNTI=0x{c_rnti:04x}, PDU-ID={pdu_id}, DL_TEID=0x{dl_teid:08x}"
                )

        # 2. Check pending releases
        pending_releases = self.pending_releases.pop(c_rnti, [])
        for sess in pending_releases:
            pdu_id = sess["pdu_session_id"]
            if c_rnti in self.tunnels and pdu_id in self.tunnels[c_rnti]:
                tun = self.tunnels[c_rnti].pop(pdu_id)
                dl_teid = tun.get("dl_teid")
                if dl_teid:
                    self.teid_allocator.release(dl_teid)
            if c_rnti in self.tunnels and not self.tunnels[c_rnti]:
                self.tunnels.pop(c_rnti, None)
            if self.n2_client:
                ran_ue_id = self.n2_client.c_rnti_to_ran_id.get(c_rnti, sess["ran_ue_id"])
                amf_ue_id = self.n2_client.ran_id_to_amf_id.get(ran_ue_id, sess["amf_ue_id"])
                from emu5g.ngap.codec import encode_pdu_session_resource_release_response
                pdu = encode_pdu_session_resource_release_response(
                    amf_ue_ngap_id=amf_ue_id,
                    ran_ue_ngap_id=ran_ue_id,
                    pdu_session_id=pdu_id,
                )
                await self.n2_client._send_pdu(pdu, "PDUSessionResourceReleaseResponse")
                logger.info(
                    f"gNB: Sent NGAP PDUSessionResourceReleaseResponse for C-RNTI=0x{c_rnti:04x}, PDU-ID={pdu_id}"
                )

        # 3. Check pending modifies
        pending_modifies = self.pending_modifies.pop(c_rnti, [])
        for sess in pending_modifies:
            pdu_id = sess["pdu_session_id"]
            if self.n2_client:
                ran_ue_id = self.n2_client.c_rnti_to_ran_id.get(c_rnti, sess["ran_ue_id"])
                amf_ue_id = self.n2_client.ran_id_to_amf_id.get(ran_ue_id, sess["amf_ue_id"])

                mod_transfer = encode_pdu_session_resource_modify_response_transfer(
                    added_qfis=sess.get("added_qfis") or None,
                )
                pdu = encode_pdu_session_resource_modify_response(
                    amf_ue_ngap_id=amf_ue_id,
                    ran_ue_ngap_id=ran_ue_id,
                    pdu_session_id=pdu_id,
                    transfer_bytes=mod_transfer,
                )
                await self.n2_client._send_pdu(pdu, "PDUSessionResourceModifyResponse")
                logger.info(
                    f"gNB: Sent NGAP PDUSessionResourceModifyResponse for C-RNTI=0x{c_rnti:04x}, PDU-ID={pdu_id}"
                )

    def handle_ul_drb_packet(self, c_rnti: int, pdu_session_id: int, drb_pdu: bytes) -> Tuple[int, bytes]:
        """Decapsulate an uplink DRB1 packet through gNB PDCP and SDAP layers."""
        tun = self.tunnels.get(c_rnti, {}).get(pdu_session_id)
        if not tun:
            raise KeyError(f"No tunnel found for C-RNTI 0x{c_rnti:04x}, PDU ID {pdu_session_id}")
        pdcp = tun.get("pdcp_entity")
        if pdcp is None:
            pdcp = PdcpEntity(rb_id=3, is_srb=False, entity_side="gnb")
            tun["pdcp_entity"] = pdcp
        sdap = tun.get("sdap_entity")
        if sdap is None:
            sdap = SdapEntity(pdu_session_id=pdu_session_id, drb_id=1, has_ul_header=True, has_dl_header=False)
            tun["sdap_entity"] = sdap
        sdap_pdu = pdcp.receive(drb_pdu)
        qfi, ip_packet = sdap.process_ul_rx(sdap_pdu)
        return qfi, ip_packet

    def build_dl_drb_packet(self, c_rnti: int, pdu_session_id: int, ip_packet: bytes, qfi: int = 1) -> bytes:
        """Encapsulate a downlink packet through gNB SDAP and PDCP for DRB1 transmission."""
        tun = self.tunnels.get(c_rnti, {}).get(pdu_session_id)
        if not tun:
            raise KeyError(f"No tunnel found for C-RNTI 0x{c_rnti:04x}, PDU ID {pdu_session_id}")
        pdcp = tun.get("pdcp_entity")
        if pdcp is None:
            pdcp = PdcpEntity(rb_id=3, is_srb=False, entity_side="gnb")
            tun["pdcp_entity"] = pdcp
        sdap = tun.get("sdap_entity")
        if sdap is None:
            sdap = SdapEntity(pdu_session_id=pdu_session_id, drb_id=1, has_ul_header=True, has_dl_header=False)
            tun["sdap_entity"] = sdap
        sdu = sdap.process_dl_tx(ip_packet, qfi=qfi)
        return pdcp.send(sdu)

    def handle_ul_drb_air_message(self, msg: Dict[str, Any]) -> None:
        """Handle incoming UL_DRB_MESSAGE from AirProcess, decode PDCP/SDAP and forward via N3 GTP-U."""
        c_rnti = msg.get("c_rnti", 0)
        pdu_id = msg.get("pdu_session_id", 1)
        raw_pdu = msg.get("pdu", b"")
        if isinstance(raw_pdu, str):
            raw_pdu = bytes.fromhex(raw_pdu)
        try:
            qfi, ip_payload = self.handle_ul_drb_packet(c_rnti, pdu_id, raw_pdu)
            n3 = getattr(self, "n3_client", None)
            if n3 and ip_payload:
                n3.send_ul_data(c_rnti, pdu_id, ip_payload, qfi=qfi)
        except Exception as e:
            logger.warning(f"gNB PDU: Error handling UL DRB air message for C-RNTI=0x{c_rnti:04x}: {e}")
