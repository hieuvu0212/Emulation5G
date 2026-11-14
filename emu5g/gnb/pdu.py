"""gNodeB PDU Session Resource Management (3GPP TS 38.413 §8.2.1 / TS 38.331 §5.3.5).

Coordinates DRB1 radio bearer establishment with UE and N3 GTP tunnel with UPF:
- Handles NGAP PDUSessionResourceSetupRequest from AMF
- Configures DRB1 (SDAP, PDCP) via RRCReconfiguration to UE
- On RRCReconfigurationComplete, allocates DL TEID and returns NGAP PDUSessionResourceSetupResponse
"""

import asyncio
import logging
from typing import Any, Callable, Dict, Optional, Tuple
import uuid

from emu5g.common.ids import IdAllocator
from emu5g.ngap.codec import (
    decode_pdu_session_resource_setup_request_transfer,
    encode_pdu_session_resource_setup_response,
    encode_pdu_session_resource_setup_response_transfer,
)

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

            if isinstance(transfer, (bytes, bytearray)):
                try:
                    dec = decode_pdu_session_resource_setup_request_transfer(transfer)
                    ul_teid = dec.get("ul_teid", 0)
                    upf_ip = dec.get("upf_ip", upf_ip)
                    qfi = dec.get("qfi", 1)
                except Exception as e:
                    logger.warning(f"gNB: Error decoding RequestTransfer bytes: {e}")

            dl_teid = self.teid_allocator.allocate()
            sess_entry = {
                "pdu_session_id": pdu_id,
                "drb_id": 1,
                "dl_teid": dl_teid,
                "ul_teid": ul_teid,
                "upf_ip": upf_ip,
                "qfi": qfi,
                "amf_ue_id": amf_ue_id,
                "ran_ue_id": ran_ue_id,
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

    async def handle_rrc_reconfiguration_complete(self, c_rnti: int) -> None:
        """Handle RRCReconfigurationComplete from UE, send PDUSessionResourceSetupResponse to AMF."""
        pending = self.pending_setups.pop(c_rnti, [])
        if not pending:
            return

        for sess in pending:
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
