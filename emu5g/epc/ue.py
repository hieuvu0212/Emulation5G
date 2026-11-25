"""4G LTE User Equipment (UE) entity for EPS-AKA authentication & full attach over AirProcess.

Task T7.2a & T7.2b:
- Standalone 4G UE entity communicating with eNB through AirProcess medium.
- 4-step RACH: PRACH (Msg1) -> RAR (Msg2) -> RRCConnectionRequest (Msg3) -> RRCConnectionSetup (Msg4).
- RRCConnectionSetupComplete (Msg5) carrying NAS Attach Request.
- EMM Authentication: receives Auth Request (RAND/AUTN), validates AUTN via Milenage,
  derives K_ASME, K_NASenc, K_NASint, and replies Auth Response (RES).
- EMM Security: verifies Security Mode Command MAC, sends Security Mode Complete.
- Full Attach (T7.2b): ESM Information Response (APN), LTE RRC SecurityModeComplete,
  UECapabilityInformation, RRCConnectionReconfigurationComplete (DRB1 + Attach Accept),
  ULInformationTransfer carrying Attach Complete + Activate Default EPS Bearer Context Accept.
"""

from __future__ import annotations

from emu5g.epc.sip import (
    build_sip_ack,
    build_sip_bye,
    build_sip_invite,
    build_sip_prack,
    build_sip_register,
    build_sip_update,
    decode_sip_msg,
)

import asyncio
from emu5g.ue.ip import IP_PROTO_UDP, build_ipv4_packet, build_udp_datagram, parse_ipv4_packet, parse_udp_datagram
import logging
import time
from typing import Any, Callable, Dict, List, Optional

from emu5g.crypto.kdf import (
    derive_k_asme,
    derive_k_enb,
    derive_k_nas_enc_eps,
    derive_k_nas_int_eps,
    derive_s_kgnb,
)
from emu5g.rrc.nr_rrc_dcch import decode_nr_scg_config_pci
from emu5g.crypto.milenage import milenage_generate_vector
from emu5g.crypto.nia2 import compute_nia2
from emu5g.epc.nas import (
    MSG_ATTACH_ACCEPT,
    MSG_AUTHENTICATION_REQUEST,
    MSG_DETACH_ACCEPT,
    MSG_DETACH_REQUEST,
    MSG_ESM_INFORMATION_REQUEST,
    MSG_SECURITY_MODE_COMMAND,
    MSG_TRACKING_AREA_UPDATE_ACCEPT,
    PROT_DISC_ESM,
    SEC_HDR_INTEGRITY_CIPHERED,
    SEC_HDR_INTEGRITY_NEW_SECURITY_CONTEXT,
    build_activate_default_eps_bearer_context_accept,
    build_activate_dedicated_eps_bearer_context_accept,
    build_attach_complete,
    build_attach_request,
    build_auth_response,
    build_detach_accept,
    build_detach_request_mo,
    build_esm_information_response,
    build_security_mode_complete,
    build_service_request,
    build_tracking_area_update_complete,
    build_tracking_area_update_request,
    decode_activate_default_eps_bearer_context_request,
    decode_attach_accept,
    decode_auth_request,
    decode_detach_request_mt,
    decode_security_mode_command,
    decode_tracking_area_update_accept,
    unwrap_nas_security,
    wrap_nas_security,
)
from emu5g.epc.rrc import (
    build_measurement_report,
    build_measurement_report_nr,
    build_rrc_connection_reconfiguration_complete,
    build_rrc_connection_request,
    build_rrc_connection_setup_complete,
    build_rrc_security_mode_complete,
    build_ue_capability_information,
    build_ul_information_transfer,
    decode_rrc_connection_release,
    decode_rrc_connection_setup,
    decode_rrc_dl_dcch,
    decode_rrc_paging,
    decode_sib1,
)
from emu5g.epc.s1ap import plmn_to_bytes

logger = logging.getLogger(__name__)


class _UeSipUdpProtocol(asyncio.DatagramProtocol):
    def __init__(self, node: "Ue4gNode") -> None:
        self.node = node

    def datagram_received(self, data: bytes, addr: Tuple[str, int]) -> None:
        self.node.on_sip_datagram(data, addr)


class Ue4gNode:
    """Standalone 4G LTE User Equipment (UE)."""

    def __init__(
        self,
        imsi: str = "001010000000001",
        k: bytes = bytes.fromhex("00112233445566778899aabbccddeeff"),
        opc: bytes = bytes.fromhex("000102030405060708090a0b0c0d0e0f"),
        sqn: int = 32,
        pci: int = 1,
        air_port: int = 36000,
        enable_full_attach: bool = False,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        local_clock: Optional[Any] = None,
        position: Tuple[float, float] = (0.0, 0.0),
    ) -> None:
        self.imsi = imsi
        self.k = k
        self.opc = opc
        self.sqn = sqn
        self.pci = pci
        self.air_port = air_port
        self.enable_full_attach = enable_full_attach
        self.trace_callback = trace_callback
        self.local_clock = local_clock

        self.ue_id = f"ue4g_{self.imsi}"
        self.air_client: Optional[Any] = None
        self.sip_registered: bool = False
        self.call_connected: bool = False
        self.call_closed: bool = False
        self.dedicated_bearer_active: bool = False
        self.drb2_active: bool = False
        self._sip_udp_transport: Optional[Any] = None
        self._sip_over_up: bool = False
        self._sip_pcscf_addr: Optional[Tuple[str, int]] = None
        self.sip_port: int = 5060
        self.call_id: str = "call-001@10.45.0.2"
        self.state: str = "IDLE"
        self.rrc_state: str = "RRC_IDLE"
        self.ecm_state: str = "ECM-IDLE"
        self.security_active: bool = False
        self.as_security_active: bool = False
        self.drb_active: bool = False
        self.bearer_active: bool = False
        self.allocated_ip: Optional[str] = None
        self.default_bearer_id: Optional[int] = None
        self.ebi: Optional[int] = None
        self.ksi: int = 1
        self.m_tmsi: Optional[int] = None
        self.mmec: int = 1
        self.received_dl_packets: List[bytes] = []
        self.endc_active: bool = False
        self.endc_dl_received: bool = False
        self._pending_initial_nas: Optional[bytes] = None
        self.current_tac: int = 1
        self.registered_tacs: set[int] = {1}
        self.tau_completed: bool = False
        self.detach_accept_received: bool = False
        self._tau_in_progress: bool = False
        self._pending_tac: Optional[int] = None
        self.kasme: Optional[bytes] = None
        self.k_enb: Optional[bytes] = None
        self.s_kgnb: Optional[bytes] = None
        self.secondary_pci: Optional[int] = None
        self.k_nas_enc: Optional[bytes] = None
        self.k_nas_int: Optional[bytes] = None
        self.ul_nas_count: int = 0
        self.dl_nas_count: int = 0
        self.selected_cipher_alg: int = 2
        self.selected_integ_alg: int = 2
        self.tc_rnti: Optional[int] = None
        self.last_error: Optional[str] = None
        self.position: Tuple[float, float] = position
        self.meas_config_active: bool = False
        self.b1_meas_config_active: bool = False
        self.b1_meas_id: int = 2
        self.b1_threshold_rsrp: int = 70
        self.latest_cell_rsrp: Dict[int, float] = {}
        self.nr_cell_rsrp: Dict[int, float] = {}
        self._meas_reported_pcis: set[int] = set()
        self._b1_reported_pcis: set[int] = set()

    def _emit_rrc_trace(self, channel: str, src: str, dst: str, name: str, raw: bytes) -> None:
        if not self.trace_callback:
            return
        ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
        self.trace_callback({
            "proto": "lte-rrc",
            "channel": channel,
            "src": src,
            "dst": dst,
            "raw_hex": raw.hex(),
            "ts_sim_ms": ts,
            "name": name,
        })

    def _send_rrc_ul_dcch(self, raw: bytes, name: str) -> None:
        self._emit_rrc_trace("lte-rrc.ul.dcch", self.ue_id, f"enb{self.pci}", name, raw)
        if self.air_client:
            self.air_client.send({
                "msg_type": "UL_DCCH_MESSAGE",
                "rrc_type": "LTE_RRC_UL_DCCH",
                "ue_id": self.ue_id,
                "pci": self.pci,
                "sdu_hex": raw.hex(),
            })

    def connect_air(self) -> None:
        """Connect to AirProcess medium."""
        from emu5g.radio.air import AirClient
        self.air_client = AirClient(
            entity_id=self.ue_id,
            entity_type="ue",
            air_port=self.air_port,
            pci=self.pci,
            position=self.position,
            local_clock=self.local_clock,
        )
        self.air_client.on_message_callback = self._handle_air_message
        self.air_client.connect()

    async def start_attach(self) -> None:
        """Send PRACH Preamble (Msg1) to initiate Attach."""
        if not self.air_client:
            self.connect_air()
        self.state = "WAIT_RAR"
        prach = {
            "msg_type": "PRACH_MSG1",
            "ue_id": self.ue_id,
            "pci": self.pci,
            "preamble_index": 5,
            "slot": 0,
        }
        self.air_client.send(prach)


    def apply_interrat_handover(
        self,
        lte_rrc_bytes: bytes,
        k_asme: bytes,
        allocated_ip: Optional[str] = None,
    ) -> None:
        """Apply LTE RRCConnectionReconfiguration (mobilityControlInfo) from MobilityFromNRCommand and derive EPS keys."""
        dec = decode_rrc_dl_dcch(lte_rrc_bytes)
        mob = dec.get("mobility_control_info") or {}
        target_pci = mob.get("target_phys_cell_id")
        if target_pci is None:
            raise ValueError("LTE RRC container missing mobilityControlInfo.targetPhysCellId")
        tx_id = dec.get("rrc_transaction_identifier", 1)
        self.k_nas_enc = derive_k_nas_enc_eps(k_asme, 2)
        self.k_nas_int = derive_k_nas_int_eps(k_asme, 2)
        self.move_to_cell(int(target_pci))
        if allocated_ip:
            self.allocated_ip = allocated_ip
        self.state = "ATTACHED"
        self.rrc_state = "RRC_CONNECTED"
        self.ecm_state = "ECM-CONNECTED"
        self.bearer_active = True
        self.drb_active = True
        self.default_bearer_id = 5
        self.security_active = True
        cmp_bytes = build_rrc_connection_reconfiguration_complete(rrc_transaction_identifier=tx_id)
        self._send_rrc_ul_dcch(cmp_bytes, "RRCConnectionReconfigurationComplete")

    def update_position(self, x: float, y: float) -> None:
        """Update UE position locally and via AirProcess."""
        self.position = (float(x), float(y))
        if self.air_client:
            self.air_client.update_position(float(x), float(y))

    def move_to_cell(self, new_pci: int) -> None:
        """Move UE radio serving cell to new_pci over AirProcess (UPDATE_PCI)."""
        self.pci = new_pci
        self._meas_reported_pcis.clear()
        self._b1_reported_pcis.clear()
        if self.air_client:
            self.air_client.update_pci(new_pci)

    def _maybe_send_b1_nr_report(self) -> None:
        if (
            not self.b1_meas_config_active
            or self.state != "ATTACHED"
            or self.rrc_state != "RRC_CONNECTED"
            or not self.nr_cell_rsrp
        ):
            return
        serv_rsrp = self.latest_cell_rsrp.get(self.pci, -90.0)
        pcell_q = max(0, min(97, int(round(serv_rsrp + 140.0))))
        for nr_pci, nr_rsrp in list(self.nr_cell_rsrp.items()):
            nr_q = max(0, min(127, int(round(nr_rsrp + 156.0))))
            if nr_pci not in self._b1_reported_pcis and nr_q > self.b1_threshold_rsrp:
                self._b1_reported_pcis.add(nr_pci)
                mr_bytes = build_measurement_report_nr(
                    meas_id=self.b1_meas_id,
                    pcell_rsrp=pcell_q,
                    pcell_rsrq=15,
                    nr_pci=nr_pci,
                    nr_rsrp=nr_q,
                    nr_rsrq=28,
                )
                self._send_rrc_ul_dcch(mr_bytes, "MeasurementReport")

    def send_measurement_report(
        self,
        target_pci: int = 2,
        target_rsrp: int = 85,
        pcell_rsrp: int = 50,
    ) -> bytes:
        """Send LTE MeasurementReport (Event A3) over AirProcess to current serving eNB."""
        mr_bytes = build_measurement_report(
            meas_id=1,
            pcell_rsrp=pcell_rsrp,
            pcell_rsrq=15,
            target_phys_cell_id=target_pci,
            target_rsrp=target_rsrp,
            target_rsrq=28,
        )
        self._send_rrc_ul_dcch(mr_bytes, "MeasurementReport")
        return mr_bytes

    async def start_detach(self, switch_off: int = 0) -> None:
        """Initiate UE-originated (MO) Detach over real AirProcess -> eNB -> MME -> SGW."""
        det_plain = build_detach_request_mo(
            imsi=self.imsi,
            ksi=self.ksi,
            switch_off=switch_off,
            detach_type=1,
        )
        if self.security_active and self.k_nas_int:
            det_wire = wrap_nas_security(
                plain_nas=det_plain,
                k_nas_int=self.k_nas_int,
                k_nas_enc=self.k_nas_enc,
                count=self.ul_nas_count,
                bearer=0,
                direction=0,
                sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
                cipher_alg=self.selected_cipher_alg,
                integ_alg=self.selected_integ_alg,
            )
            self.ul_nas_count += 1
        else:
            det_wire = det_plain

        if switch_off == 1:
            self.state = "DETACHED"
            self.rrc_state = "RRC_IDLE"
            self.ecm_state = "ECM-IDLE"
            self.bearer_active = False
            self.drb_active = False
        else:
            self.state = "WAIT_DETACH_ACCEPT"

        ul_info_rrc = build_ul_information_transfer(det_wire)
        self._send_rrc_ul_dcch(ul_info_rrc, "ULInformationTransfer")

    def _handle_dl_nas(self, nas_pdu: bytes, via_ul_info_transfer: bool = False) -> None:
        """Unwrap security (if needed) and handle downlink EPS NAS PDU."""
        sec_hdr = (nas_pdu[0] >> 4) & 0x0F
        plain_nas = nas_pdu
        if sec_hdr != 0 and self.k_nas_int:
            is_valid, plain_nas, _ = unwrap_nas_security(
                protected_nas=nas_pdu,
                k_nas_int=self.k_nas_int,
                k_nas_enc=self.k_nas_enc,
                count=self.dl_nas_count,
                bearer=0,
                direction=1,
                cipher_alg=self.selected_cipher_alg if self.security_active else 0,
            )
            if not is_valid:
                logger.error(f"{self.ue_id}: Security verification failed")
                self.last_error = "MAC_VERIFICATION_FAILED"
                return
            self.dl_nas_count += 1

        pd = plain_nas[0] & 0x0F
        if pd == PROT_DISC_ESM and len(plain_nas) >= 3:
            msg_type_id = plain_nas[2]
        elif len(plain_nas) > 1:
            msg_type_id = plain_nas[1]
        else:
            msg_type_id = plain_nas[0]

        if msg_type_id == MSG_AUTHENTICATION_REQUEST:
            auth_req_info = decode_auth_request(plain_nas)
            rand = auth_req_info["rand"]
            autn = auth_req_info["autn"]

            sqn_bytes = self.sqn.to_bytes(6, "big") if isinstance(self.sqn, int) else self.sqn
            vec = milenage_generate_vector(
                k=self.k,
                opc=self.opc,
                rand=rand,
                sqn=sqn_bytes,
                amf=b"\x80\x00",
            )
            if autn != vec["autn"]:
                logger.error(f"{self.ue_id}: AUTN mismatch in EPS-AKA")
                self.last_error = "AUTN_MISMATCH"
                return

            ue_res = vec["f2"]
            ck = vec["f3"]
            ik = vec["f4"]

            sqn_xor_ak = autn[:6]
            plmn = plmn_to_bytes("001", "01")
            kasme = derive_k_asme(ck, ik, plmn, sqn_xor_ak)
            self.kasme = kasme
            self.k_nas_enc = derive_k_nas_enc_eps(kasme, algorithm_id=self.selected_cipher_alg)
            self.k_nas_int = derive_k_nas_int_eps(kasme, algorithm_id=self.selected_integ_alg)

            auth_resp = build_auth_response(res=ue_res)
            self.state = "WAIT_SMC"
            self.air_client.send({
                "msg_type": "UL_DCCH_MESSAGE",
                "ue_id": self.ue_id,
                "pci": self.pci,
                "sdu_hex": auth_resp.hex(),
            })

        elif msg_type_id == MSG_SECURITY_MODE_COMMAND:
            smc_cmp = build_security_mode_complete()
            smc_wire = wrap_nas_security(
                plain_nas=smc_cmp,
                k_nas_int=self.k_nas_int,
                count=self.ul_nas_count,
                bearer=0,
                direction=0,
                sec_hdr_type=SEC_HDR_INTEGRITY_NEW_SECURITY_CONTEXT,
            )
            self.ul_nas_count += 1
            self.security_active = True
            self.state = "ATTACHED" if not self.enable_full_attach else "SECURITY_ACTIVE"
            self.air_client.send({
                "msg_type": "UL_DCCH_MESSAGE",
                "ue_id": self.ue_id,
                "pci": self.pci,
                "sdu_hex": smc_wire.hex(),
            })

        elif msg_type_id == MSG_ESM_INFORMATION_REQUEST:
            esm_resp = build_esm_information_response(ebi=0, pti=1, apn="internet")
            esm_wire = wrap_nas_security(
                plain_nas=esm_resp,
                k_nas_int=self.k_nas_int,
                k_nas_enc=self.k_nas_enc,
                count=self.ul_nas_count,
                bearer=0,
                direction=0,
                sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
                cipher_alg=self.selected_cipher_alg,
                integ_alg=self.selected_integ_alg,
            )
            self.ul_nas_count += 1
            self.state = "WAIT_ATTACH_ACCEPT"
            self.air_client.send({
                "msg_type": "UL_DCCH_MESSAGE",
                "ue_id": self.ue_id,
                "pci": self.pci,
                "sdu_hex": esm_wire.hex(),
            })

        elif msg_type_id == MSG_ATTACH_ACCEPT:
            acc_info = decode_attach_accept(plain_nas)
            if acc_info.get("m_tmsi") is not None:
                self.m_tmsi = acc_info["m_tmsi"]
            if acc_info.get("mmec") is not None:
                self.mmec = acc_info["mmec"]
            esm_pdu = acc_info.get("esm_pdu")
            ebi = 5
            if esm_pdu:
                esm_req_info = decode_activate_default_eps_bearer_context_request(esm_pdu)
                self.allocated_ip = esm_req_info.get("ip_addr")
                ebi = esm_req_info.get("ebi", 5)
            self.ebi = ebi
            self.default_bearer_id = ebi

            if self.kasme is not None:
                self.k_enb = derive_k_enb(self.kasme, self.ul_nas_count)
            esm_acc = build_activate_default_eps_bearer_context_accept(ebi=ebi, pti=1)
            cmp_msg = build_attach_complete(esm_pdu=esm_acc)
            cmp_wire = wrap_nas_security(
                plain_nas=cmp_msg,
                k_nas_int=self.k_nas_int,
                k_nas_enc=self.k_nas_enc,
                count=self.ul_nas_count,
                bearer=0,
                direction=0,
                sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
                cipher_alg=self.selected_cipher_alg,
                integ_alg=self.selected_integ_alg,
            )
            self.ul_nas_count += 1
            self.state = "ATTACHED"
            self.rrc_state = "RRC_CONNECTED"
            self.ecm_state = "ECM-CONNECTED"
            self.bearer_active = True

            if via_ul_info_transfer:
                ul_info_rrc = build_ul_information_transfer(cmp_wire)
                self._send_rrc_ul_dcch(ul_info_rrc, "ULInformationTransfer")
            else:
                self.air_client.send({
                    "msg_type": "UL_DCCH_MESSAGE",
                    "ue_id": self.ue_id,
                    "pci": self.pci,
                    "sdu_hex": cmp_wire.hex(),
                })

        elif msg_type_id == MSG_TRACKING_AREA_UPDATE_ACCEPT:
            decode_tracking_area_update_accept(plain_nas)
            if self._pending_tac is not None:
                self.registered_tacs.add(self._pending_tac)
                self.current_tac = self._pending_tac
                self._pending_tac = None
            tau_cmp_plain = build_tracking_area_update_complete()
            if self.security_active and self.k_nas_int:
                tau_cmp_wire = wrap_nas_security(
                    plain_nas=tau_cmp_plain,
                    k_nas_int=self.k_nas_int,
                    k_nas_enc=self.k_nas_enc,
                    count=self.ul_nas_count,
                    bearer=0,
                    direction=0,
                    sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
                    cipher_alg=self.selected_cipher_alg,
                    integ_alg=self.selected_integ_alg,
                )
                self.ul_nas_count += 1
            else:
                tau_cmp_wire = tau_cmp_plain
            self.tau_completed = True
            self._tau_in_progress = False
            self.state = "ATTACHED"
            self.rrc_state = "RRC_CONNECTED"
            self.ecm_state = "ECM-CONNECTED"
            if via_ul_info_transfer:
                ul_info_rrc = build_ul_information_transfer(tau_cmp_wire)
                self._send_rrc_ul_dcch(ul_info_rrc, "ULInformationTransfer")
            else:
                self.air_client.send({
                    "msg_type": "UL_DCCH_MESSAGE",
                    "ue_id": self.ue_id,
                    "pci": self.pci,
                    "sdu_hex": tau_cmp_wire.hex(),
                })

        elif msg_type_id == MSG_DETACH_ACCEPT:
            self.detach_accept_received = True
            self.state = "DETACHED"
            self.rrc_state = "RRC_IDLE"
            self.ecm_state = "ECM-IDLE"
            self.bearer_active = False
            self.drb_active = False

        elif msg_type_id == MSG_DETACH_REQUEST:
            decode_detach_request_mt(plain_nas)
            det_acc_plain = build_detach_accept()
            if self.security_active and self.k_nas_int:
                det_acc_wire = wrap_nas_security(
                    plain_nas=det_acc_plain,
                    k_nas_int=self.k_nas_int,
                    k_nas_enc=self.k_nas_enc,
                    count=self.ul_nas_count,
                    bearer=0,
                    direction=0,
                    sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
                    cipher_alg=self.selected_cipher_alg,
                    integ_alg=self.selected_integ_alg,
                )
                self.ul_nas_count += 1
            else:
                det_acc_wire = det_acc_plain
            self.state = "DETACHED"
            self.rrc_state = "RRC_IDLE"
            self.ecm_state = "ECM-IDLE"
            self.bearer_active = False
            self.drb_active = False
            ul_info_rrc = build_ul_information_transfer(det_acc_wire)
            self._send_rrc_ul_dcch(ul_info_rrc, "ULInformationTransfer")

    def _handle_air_message(self, msg: Dict[str, Any]) -> None:
        msg_type = msg.get("msg_type")

        if msg_type == "RAR_MSG2" and self.state == "WAIT_RAR":
            preambles = msg.get("preambles")
            rapid = msg.get("rapid")
            match = False
            tc_rnti = msg.get("tc_rnti", 10)
            if rapid == 5:
                match = True
            elif preambles:
                for p in preambles:
                    if p.get("preamble_index") == 5:
                        match = True
                        tc_rnti = p.get("tc_rnti", tc_rnti)
                        break
            if not match:
                return

            self.tc_rnti = tc_rnti
            self.state = "WAIT_MSG4"

            # Msg3: RRCConnectionRequest
            msg3_raw = build_rrc_connection_request(ue_identity=0x1122334455)
            self._emit_rrc_trace("lte-rrc.ul.ccch", self.ue_id, f"enb{self.pci}", "RRCConnectionRequest", msg3_raw)
            self.air_client.send({
                "msg_type": "MSG3_RRC_SETUP_REQ",
                "ue_id": self.ue_id,
                "pci": self.pci,
                "tc_rnti": self.tc_rnti,
                "sdu_hex": msg3_raw.hex(),
            })

        elif msg_type == "MSG4_RRC_SETUP" and self.state == "WAIT_MSG4":
            sdu_hex = msg.get("sdu_hex", "")
            msg4_raw = bytes.fromhex(sdu_hex) if sdu_hex else b""
            if msg4_raw:
                self._emit_rrc_trace("lte-rrc.dl.ccch", f"enb{self.pci}", self.ue_id, "RRCConnectionSetup", msg4_raw)

            self.rrc_state = "RRC_CONNECTED"
            self.ecm_state = "ECM-CONNECTED"

            # Msg5: RRCConnectionSetupComplete carrying pending initial NAS (Service Request / TAU) or Attach Request
            if self._pending_initial_nas is not None:
                initial_nas = self._pending_initial_nas
                self._pending_initial_nas = None
                next_state = "WAIT_RECFG"
            else:
                initial_nas = build_attach_request(imsi=self.imsi, eksi=7)
                next_state = "WAIT_AUTH_REQ"
            msg5_raw = build_rrc_connection_setup_complete(
                rrc_transaction_identifier=1,
                nas_pdu=initial_nas,
                selected_plmn_identity=1,
            )
            self._emit_rrc_trace("lte-rrc.ul.dcch", self.ue_id, f"enb{self.pci}", "RRCConnectionSetupComplete", msg5_raw)
            self.state = next_state
            self.air_client.send({
                "msg_type": "UL_DCCH_MESSAGE",
                "ue_id": self.ue_id,
                "pci": self.pci,
                "sdu_hex": msg5_raw.hex(),
            })

        elif msg_type in ("DL_DCCH", "DL_DCCH_MESSAGE"):
            sdu_hex = msg.get("sdu_hex", "")
            if not sdu_hex:
                return
            sdu_bytes = bytes.fromhex(sdu_hex)

            if msg.get("rrc_type") == "LTE_RRC_DL_DCCH":
                try:
                    dl_info = decode_rrc_dl_dcch(sdu_bytes)
                except Exception as e:
                    logger.warning(f"{self.ue_id}: Failed to decode LTE RRC DL-DCCH: {e}")
                    return

                rrc_mtype = dl_info.get("msg_type")
                tx_id = dl_info.get("rrc_transaction_identifier", 0)
                if rrc_mtype == "securityModeCommand":
                    self.as_security_active = True
                    smc_cmp = build_rrc_security_mode_complete(rrc_transaction_identifier=tx_id)
                    self._send_rrc_ul_dcch(smc_cmp, "SecurityModeComplete")
                    return

                elif rrc_mtype == "ueCapabilityEnquiry":
                    cap_info = build_ue_capability_information(rrc_transaction_identifier=tx_id)
                    self._send_rrc_ul_dcch(cap_info, "UECapabilityInformation")
                    return

                elif rrc_mtype == "rrcConnectionReconfiguration":
                    b1_cfg = dl_info.get("b1_nr_meas_config")
                    if b1_cfg:
                        self.b1_meas_config_active = True
                        self.b1_meas_id = int(b1_cfg.get("meas_id", 2))
                        self.b1_threshold_rsrp = int(b1_cfg.get("b1_threshold_rsrp", 70))
                    elif "meas_config" in dl_info:
                        self.meas_config_active = True
                    nr_cfg = dl_info.get("nr_config")
                    if nr_cfg:
                        sk_cnt = int(nr_cfg.get("sk_counter", 1))
                        if self.k_enb is not None:
                            self.s_kgnb = derive_s_kgnb(self.k_enb, sk_cnt)
                        scg_pci = decode_nr_scg_config_pci(nr_cfg.get("nr_scg_config", b""))
                        if scg_pci is not None:
                            self.secondary_pci = int(scg_pci)
                            if self.air_client:
                                self.air_client.update_secondary_pci(self.secondary_pci)
                                self.air_client.send({
                                    "msg_type": "PRACH_MSG1",
                                    "ue_id": self.ue_id,
                                    "pci": self.secondary_pci,
                                    "preamble_index": 5,
                                    "slot": 0,
                                })
                        self.endc_active = True
                        self.drb2_active = True
                    mob_info = dl_info.get("mobility_control_info")
                    if mob_info:
                        target_pci = mob_info.get("target_phys_cell_id")
                        if target_pci is not None:
                            self.move_to_cell(target_pci)
                    drb_ids = dl_info.get("drb_ids", [])
                    if drb_ids:
                        self.drb_active = True
                        if 2 in drb_ids:
                            self.drb2_active = True
                            if dl_info.get("eps_bearer_id") == 6 or 6 in dl_info.get("eps_bearer_ids", []):
                                self.dedicated_bearer_active = True
                            else:
                                self.endc_active = True
                    drb_rel_list = dl_info.get("drb_to_release_list", [])
                    if 2 in drb_rel_list:
                        self.dedicated_bearer_active = False
                        self.drb2_active = False
                    recfg_cmp = build_rrc_connection_reconfiguration_complete(rrc_transaction_identifier=tx_id)
                    self._send_rrc_ul_dcch(recfg_cmp, "RRCConnectionReconfigurationComplete")
                    if b1_cfg:
                        self._maybe_send_b1_nr_report()
                    if 2 in drb_ids and (dl_info.get("eps_bearer_id") == 6 or 6 in dl_info.get("eps_bearer_ids", [])):
                        acc = build_activate_dedicated_eps_bearer_context_accept(ebi=6)
                        sec_acc = wrap_nas_security(
                            plain_nas=acc,
                            k_nas_int=self.k_nas_int,
                            k_nas_enc=self.k_nas_enc,
                            count=self.ul_nas_count,
                            bearer=0,
                            direction=0,
                            sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
                            cipher_alg=self.selected_cipher_alg,
                            integ_alg=self.selected_integ_alg,
                        )
                        self.ul_nas_count += 1
                        ul_info = build_ul_information_transfer(nas_pdu=sec_acc)
                        self._send_rrc_ul_dcch(ul_info, "ULInformationTransfer")
                    nas_list = dl_info.get("nas_pdu_list", [])
                    if nas_list:
                        for inner_nas in nas_list:
                            self._handle_dl_nas(inner_nas, via_ul_info_transfer=True)
                    elif dl_info.get("drb_ids") or mob_info:
                        self.rrc_state = "RRC_CONNECTED"
                        self.ecm_state = "ECM-CONNECTED"
                        self.state = "ATTACHED"
                        self.bearer_active = True
                    return

                elif rrc_mtype == "dlInformationTransfer":
                    inner_nas = dl_info.get("nas_pdu")
                    if inner_nas:
                        self._handle_dl_nas(inner_nas, via_ul_info_transfer=True)
                    return

                elif rrc_mtype == "rrcConnectionRelease":
                    self.handle_rrc_connection_release(sdu_bytes)
                    return

            self._handle_dl_nas(sdu_bytes, via_ul_info_transfer=False)

        elif msg_type in ("DL_DRB_MESSAGE", "DL_DATA"):
            pdu_hex = msg.get("pdu") or msg.get("sdu_hex", "")
            if pdu_hex:
                payload = bytes.fromhex(pdu_hex) if isinstance(pdu_hex, str) else pdu_hex
                self.received_dl_packets.append(payload)
                self.endc_dl_received = True
                if self._sip_over_up and len(payload) >= 20:
                    try:
                        ip_info = parse_ipv4_packet(payload)
                        if ip_info.get("proto") == IP_PROTO_UDP:
                            udp_info = parse_udp_datagram(ip_info["payload"])
                            self.on_sip_datagram(udp_info["payload"], (ip_info["src_ip"], udp_info["src_port"]))
                    except Exception:
                        pass
            return

        elif msg_type == "PCCH_PAGING":
            sdu_hex = msg.get("sdu_hex", "")
            if not sdu_hex:
                return
            info = decode_rrc_paging(bytes.fromhex(sdu_hex))
            records = info.get("paging_record_list", [])
            matched = self.m_tmsi is None or any(
                r.get("m_tmsi") == self.m_tmsi for r in records
            )
            if not matched:
                return
            if self.rrc_state == "RRC_IDLE" or self.ecm_state == "ECM-IDLE":
                sr_tmp = build_service_request(
                    ksi=self.ksi,
                    seq_short=(self.ul_nas_count & 0x0F),
                    mac_short=b"\x00\x00",
                )
                if self.k_nas_int:
                    mac_short = compute_nia2(
                        self.k_nas_int,
                        self.ul_nas_count,
                        bearer=0,
                        direction=0,
                        message=sr_tmp[:2],
                    )[:2]
                else:
                    mac_short = b"\x12\x34"
                sr_bytes = build_service_request(
                    ksi=self.ksi,
                    seq_short=(self.ul_nas_count & 0x0F),
                    mac_short=mac_short,
                )
                self.ul_nas_count += 1
                self._pending_initial_nas = sr_bytes
                self.state = "WAIT_RAR"
                if self.air_client:
                    self.air_client.send({
                        "msg_type": "PRACH_MSG1",
                        "ue_id": self.ue_id,
                        "pci": self.pci,
                        "preamble_index": 5,
                        "slot": 0,
                    })

        elif msg_type in ("DL_DRB_MESSAGE", "DL_DATA"):
            pdu_hex = msg.get("pdu", "")
            if pdu_hex:
                self.received_dl_packets.append(bytes.fromhex(pdu_hex))

        elif msg_type == "BROADCAST":
            msg_pci = msg.get("pci")
            rsrp_val = msg.get("rsrp_dbm")
            if msg_pci is not None and rsrp_val is not None:
                if msg.get("rat") == "NR":
                    self.nr_cell_rsrp[int(msg_pci)] = float(rsrp_val)
                    self._maybe_send_b1_nr_report()
                    return
                self.latest_cell_rsrp[int(msg_pci)] = float(rsrp_val)
                if (
                    self.meas_config_active
                    and self.state == "ATTACHED"
                    and self.rrc_state == "RRC_CONNECTED"
                    and self.pci in self.latest_cell_rsrp
                ):
                    serv_rsrp = self.latest_cell_rsrp[self.pci]
                    for n_pci, n_rsrp in list(self.latest_cell_rsrp.items()):
                        if n_pci != self.pci and n_pci not in self._meas_reported_pcis and n_rsrp > serv_rsrp + 2.0:
                            self._meas_reported_pcis.add(n_pci)
                            serv_q = max(0, min(97, int(round(serv_rsrp + 140.0))))
                            neigh_q = max(0, min(97, int(round(n_rsrp + 140.0))))
                            self.send_measurement_report(
                                target_pci=n_pci,
                                target_rsrp=neigh_q,
                                pcell_rsrp=serv_q,
                            )
            sib1_hex = msg.get("sib1_hex", "")
            if not sib1_hex or msg_pci != self.pci:
                return
            try:
                sib1_info = decode_sib1(bytes.fromhex(sib1_hex))
            except Exception as e:
                logger.debug(f"{self.ue_id}: Failed to decode SIB1: {e}")
                return
            sib1_tac = sib1_info.get("tac")
            if (
                sib1_tac is not None
                and sib1_tac not in self.registered_tacs
                and self.state == "ATTACHED"
                and not self._tau_in_progress
            ):
                self._tau_in_progress = True
                self._pending_tac = sib1_tac
                tau_req = build_tracking_area_update_request(
                    imsi=self.imsi,
                    ksi=self.ksi,
                    update_type=0,
                )
                self._pending_initial_nas = tau_req
                self.state = "WAIT_RAR"
                if self.air_client:
                    self.air_client.send({
                        "msg_type": "PRACH_MSG1",
                        "ue_id": self.ue_id,
                        "pci": self.pci,
                        "preamble_index": 5,
                        "slot": 0,
                    })

    def handle_rrc_connection_release(self, raw: bytes) -> None:
        """Handle RRCConnectionRelease and transition to ECM-IDLE."""
        info = decode_rrc_connection_release(raw)
        self.rrc_state = "RRC_IDLE"
        self.ecm_state = "ECM-IDLE"
        self.state = "ECM-IDLE"
        self.drb_active = False
        logger.info(f"UE {self.imsi}: Transitioned to ECM-IDLE (cause: {info.get('release_cause')})")

    def handle_rrc_paging(self, raw: bytes) -> bytes:
        """Handle LTE RRC Paging on PCCH and generate compact 4-byte NAS Service Request."""
        info = decode_rrc_paging(raw)
        logger.info(f"UE {self.imsi}: Received Paging on PCCH: {info}")
        self.rrc_state = "RRC_CONNECTED"
        self.ecm_state = "ECM-CONNECTED"
        sr_bytes = build_service_request(
            ksi=self.ksi if hasattr(self, "ksi") else 1,
            seq_short=(self.ul_nas_count & 0x0F),
            mac_short=b"\x12\x34",
        )
        self.ul_nas_count += 1
        return sr_bytes

    def handle_tracking_area_update_accept(self, raw: bytes) -> bytes:
        """Handle Tracking Area Update Accept and return Tracking Area Update Complete."""
        info = decode_tracking_area_update_accept(raw)
        logger.info(f"UE {self.imsi}: Received TAU Accept (result={info.get('update_result')})")
        self.state = "ATTACHED"
        return build_tracking_area_update_complete()

    def trigger_detach_mo(self, switch_off: int = 0) -> bytes:
        """Trigger UE-initiated Detach Request (TS 24.301 §8.2.11)."""
        det_nas = build_detach_request_mo(
            imsi=self.imsi,
            ksi=self.ksi if hasattr(self, "ksi") else 1,
            switch_off=switch_off,
            detach_type=1,
        )
        self.state = "DETACHED"
        return det_nas

    def handle_detach_request_mt(self, raw: bytes) -> bytes:
        """Handle Network-initiated Detach Request and return Detach Accept."""
        info = decode_detach_request_mt(raw)
        logger.info(f"UE {self.imsi}: Received Network Detach Request (type={info.get('detach_type')})")
        self.state = "DETACHED"
        return build_detach_accept()

    def _emit_sip_trace(self, src: str, dst: str, name: str, raw: bytes) -> None:
        if not self.trace_callback:
            return
        ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
        self.trace_callback({
            "proto": "sip",
            "src": src,
            "dst": dst,
            "raw_hex": raw.hex(),
            "ts_sim_ms": ts,
            "name": name,
        })

    async def start_sip_client(self, pcscf_ip: str, pcscf_port: int, use_user_plane: Optional[bool] = None) -> None:
        """Start SIP client over LTE DRB1/S1-U/S5-U User Plane (default when attached) or direct UDP fallback."""
        self._sip_pcscf_addr = (pcscf_ip, pcscf_port)
        up_mode = use_user_plane if use_user_plane is not None else bool(self.air_client is not None and self.allocated_ip)
        if up_mode:
            self._sip_over_up = True
            self.sip_port = 5060
            logger.info(f"UE {self.imsi} SIP client attached over User Plane (UE IP={self.allocated_ip}, P-CSCF={pcscf_ip}:{pcscf_port})")
            return
        self._sip_over_up = False
        loop = asyncio.get_running_loop()
        t, _ = await loop.create_datagram_endpoint(
            lambda: _UeSipUdpProtocol(self),
            local_addr=("127.0.0.11", 0),
        )
        self._sip_udp_transport = t
        self.sip_port = t.get_extra_info("sockname")[1]
        logger.info(f"UE {self.imsi} SIP client started on 127.0.0.11:{self.sip_port}")

    def _send_sip_pdu(self, data: bytes, addr: Tuple[str, int], name: str) -> None:
        if self._sip_over_up and self.air_client is not None:
            src_ip = self.allocated_ip or "10.45.0.2"
            udp_pkt = build_udp_datagram(
                src_port=self.sip_port,
                dst_port=addr[1],
                payload=data,
                src_ip=src_ip,
                dst_ip=addr[0],
            )
            ip_pkt = build_ipv4_packet(
                src_ip=src_ip,
                dst_ip=addr[0],
                proto=IP_PROTO_UDP,
                payload=udp_pkt,
            )
            self.air_client.send({
                "msg_type": "UL_DRB_MESSAGE",
                "ue_id": self.ue_id,
                "pci": self.pci,
                "drb_id": 1,
                "pdu": ip_pkt.hex(),
            })
            return
        self._emit_sip_trace("UE", "P-CSCF", name, data)
        if self._sip_udp_transport:
            self._sip_udp_transport.sendto(data, addr)

    def start_sip_registration(self, pcscf_ip: Optional[str] = None, pcscf_port: Optional[int] = None) -> None:
        """Send SIP REGISTER without auth to P-CSCF."""
        if pcscf_ip and pcscf_port:
            self._sip_pcscf_addr = (pcscf_ip, pcscf_port)
        assert self._sip_pcscf_addr is not None and (self._sip_over_up or self._sip_udp_transport is not None)
        reg = build_sip_register(
            user_uri=self.imsi,
            domain="ims.mnc001.mcc001.3gppnetwork.org",
            call_id=f"reg-001@{self.allocated_ip or '10.45.0.2'}",
            cseq=1,
            contact_ip=self.allocated_ip or "10.45.0.2",
            contact_port=self.sip_port,
        )
        self._send_sip_pdu(reg, self._sip_pcscf_addr, "REGISTER")

    def on_sip_datagram(self, data: bytes, addr: Tuple[str, int]) -> None:
        """Handle incoming SIP message from P-CSCF."""
        try:
            dec = decode_sip_msg(data)
        except Exception as e:
            logger.warning(f"UE {self.imsi}: Failed to decode SIP message: {e}")
            return

        status = dec.get("status_code")
        cseq_method = dec.get("cseq_method", "")

        if status == 401:
            reg2 = build_sip_register(
                user_uri=self.imsi,
                domain="ims.mnc001.mcc001.3gppnetwork.org",
                call_id=dec.get("call_id", f"reg-001@{self.allocated_ip or '10.45.0.2'}"),
                cseq=2,
                auth_header='Digest response="6629fae49393a05397450978507c4ef1"',
                contact_ip=self.allocated_ip or "10.45.0.2",
                contact_port=self.sip_port,
            )
            self._send_sip_pdu(reg2, addr, "REGISTER")

        elif status == 200 and cseq_method == "REGISTER":
            self.sip_registered = True
            logger.info(f"UE {self.imsi}: SIP registration succeeded")

        elif status == 183:
            prack = build_sip_prack(
                req_uri=f"sip:001010000000002@{addr[0]}:{addr[1]}",
                via_ip=self.allocated_ip or "10.45.0.2",
                via_port=self.sip_port,
                from_hdr=f"<sip:{self.imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
                to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
                call_id=self.call_id,
            )
            self._send_sip_pdu(prack, addr, "PRACK")

        elif status == 200 and cseq_method == "PRACK":
            update = build_sip_update(
                req_uri=f"sip:001010000000002@{addr[0]}:{addr[1]}",
                via_ip=self.allocated_ip or "10.45.0.2",
                via_port=self.sip_port,
                from_hdr=f"<sip:{self.imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
                to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
                call_id=self.call_id,
            )
            self._send_sip_pdu(update, addr, "UPDATE")

        elif status == 180:
            logger.info(f"UE {self.imsi}: Received 180 Ringing")

        elif status == 200 and cseq_method == "INVITE":
            ack = build_sip_ack(
                req_uri=f"sip:001010000000002@{addr[0]}:{addr[1]}",
                via_ip=self.allocated_ip or "10.45.0.2",
                via_port=self.sip_port,
                from_hdr=f"<sip:{self.imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
                to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
                call_id=self.call_id,
            )
            self._send_sip_pdu(ack, addr, "ACK")
            self.call_connected = True
            logger.info(f"UE {self.imsi}: VoLTE call established")

        elif status == 200 and cseq_method == "BYE":
            self.call_closed = True
            self.call_connected = False
            logger.info(f"UE {self.imsi}: VoLTE call closed")

    def start_volte_call(self, called_user: str = "001010000000002") -> None:
        """Initiate VoLTE call with SIP INVITE containing SDP offer."""
        assert self._sip_pcscf_addr is not None and (self._sip_over_up or self._sip_udp_transport is not None)
        invite = build_sip_invite(
            calling_user=self.imsi,
            called_user=called_user,
            cseq=101,
            call_id=self.call_id,
            contact_ip=self.allocated_ip or "10.45.0.2",
            contact_port=self.sip_port,
        )
        self._send_sip_pdu(invite, self._sip_pcscf_addr, "INVITE")

    def end_volte_call(self, called_user: str = "001010000000002") -> None:
        """Terminate active VoLTE call with SIP BYE."""
        assert self._sip_pcscf_addr is not None and (self._sip_over_up or self._sip_udp_transport is not None)
        bye = build_sip_bye(
            req_uri=f"sip:{called_user}@{self._sip_pcscf_addr[0]}:{self._sip_pcscf_addr[1]}",
            via_ip=self.allocated_ip or "10.45.0.2",
            via_port=self.sip_port,
            from_hdr=f"<sip:{self.imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
            to_hdr=f"<sip:{called_user}@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
            call_id=self.call_id,
            cseq=104,
        )
        self._send_sip_pdu(bye, self._sip_pcscf_addr, "BYE")

    def stop(self) -> None:
        """Close AirClient connection."""
        if self._sip_udp_transport:
            self._sip_udp_transport.close()
            self._sip_udp_transport = None
        if self.air_client:
            self.air_client.close()
            self.air_client = None
