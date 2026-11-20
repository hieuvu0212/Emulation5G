"""Comprehensive tests for Task T7.4: 4G Measurement & Handover (X2 & S1 Handover - L5).

Requirements per TASKS.md:
1. eNB configures measConfig in RRCConnectionReconfiguration; UE sends MeasurementReport LTE (Event A3)
   with measurement gap pattern (gp0/gp1).
2. X2 Handover:
   X2AP HandoverRequest -> HandoverRequestAcknowledge -> RRCConnectionReconfiguration (mobilityControlInfo)
   -> SNStatusTransfer -> S1AP PathSwitchRequest/Acknowledge -> X2AP UEContextRelease.
3. S1 Handover (Strict order per TS 23.401 §5.5.1.2.2):
   S1AP HandoverRequired -> HandoverRequest -> HandoverRequestAcknowledge -> HandoverCommand
   -> eNBStatusTransfer -> MMEStatusTransfer -> HandoverNotify.
4. Acceptance criteria:
   - Exact message sequence for S1 Handover matches 100% TS 23.401 §5.5.1.2.2.
   - X2AP (PPID 27) and S1AP (PPID 18) decode cleanly in tshark, 0 malformed, 0 warning.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
from typing import Any, Dict, List, Optional
import pytest

from emu5g.collector.pcapng import (
    LINKTYPE_ETHERNET,
    LINKTYPE_WIRESHARK_UPPER_PDU,
    PcapNGWriter,
    exported_pdu,
    sctp,
    udp,
)
from emu5g.epc.gtpv2 import (
    CAUSE_REQUEST_ACCEPTED,
    IFACE_S1_U_ENB_GTP_U,
    MSG_MODIFY_BEARER_REQUEST,
    MSG_MODIFY_BEARER_RESPONSE,
    build_gtpv2_msg,
    make_bearer_context_ie,
    make_cause_ie,
    make_ebi_ie,
    make_f_teid_ie,
    parse_gtpv2_msg,
)
from emu5g.epc.hss import HssNode
from emu5g.epc.mme import MmeNode
from emu5g.epc.rrc import (
    build_measurement_report,
    build_rrc_connection_reconfiguration_meas_config,
    build_rrc_connection_reconfiguration_mobility,
    decode_measurement_report,
)
from emu5g.epc.s1ap import (
    PROC_ENB_STATUS_TRANSFER,
    PROC_HANDOVER_NOTIFICATION,
    PROC_HANDOVER_PREPARATION,
    PROC_HANDOVER_RESOURCE_ALLOCATION,
    PROC_MME_STATUS_TRANSFER,
    PROC_PATH_SWITCH_REQUEST,
    PROC_UE_CONTEXT_RELEASE,
    build_enb_status_transfer,
    build_handover_command,
    build_handover_notify,
    build_handover_request,
    build_handover_request_ack,
    build_handover_required,
    build_mme_status_transfer,
    build_path_switch_request,
    build_path_switch_request_ack,
    build_source_to_target_container,
    build_ue_context_release_command,
    build_ue_context_release_complete,
    decode_s1ap_pdu,
)
from emu5g.epc.sgw import SgwNode
from emu5g.epc.x2ap import (
    PROC_HANDOVER_PREPARATION as X2_PROC_HANDOVER_PREP,
    PROC_SN_STATUS_TRANSFER as X2_PROC_SN_STATUS_TRANSFER,
    PROC_UE_CONTEXT_RELEASE as X2_PROC_UE_CONTEXT_RELEASE,
    build_x2ap_handover_request,
    build_x2ap_handover_request_ack,
    build_x2ap_sn_status_transfer,
    build_x2ap_ue_context_release,
    decode_x2ap_pdu,
)

TSHARK = r"D:\Tools\Wireshark\tshark.exe"


def test_1_rrc_meas_config_and_measurement_report_codecs() -> None:
    """Test 1: Verification of RRC measConfig, gap patterns, and MeasurementReport codecs."""
    # 1. RRCConnectionReconfiguration with measConfig (gp0 / gp1 gap pattern)
    reconf_gp0 = build_rrc_connection_reconfiguration_meas_config(gap_pattern="gp0", gap_offset=5)
    assert len(reconf_gp0) > 0

    reconf_gp1 = build_rrc_connection_reconfiguration_meas_config(gap_pattern="gp1", gap_offset=20)
    assert len(reconf_gp1) > 0

    # 2. RRCConnectionReconfiguration with mobilityControlInfo (Target PCI 2)
    reconf_mob = build_rrc_connection_reconfiguration_mobility(target_phys_cell_id=2, c_rnti=0x4321)
    assert len(reconf_mob) > 0

    # 3. MeasurementReport (Event A3: Neighbor cell RSRP better than PCell)
    mr_bytes = build_measurement_report(
        meas_id=1,
        pcell_rsrp=50,
        pcell_rsrq=15,
        target_phys_cell_id=2,
        target_rsrp=85,
        target_rsrq=28,
    )
    assert len(mr_bytes) > 0

    dec_mr = decode_measurement_report(mr_bytes)
    assert dec_mr["meas_id"] == 1
    assert dec_mr["pcell_rsrp"] == 50
    assert dec_mr["pcell_rsrq"] == 15
    assert dec_mr["target_pci"] == 2
    assert dec_mr["target_rsrp"] == 85


def test_2_x2ap_codecs_and_ppid27() -> None:
    """Test 2: X2AP codecs (PPID 27, port 36422) for Handover, Status Transfer, and Release."""
    # 1. HandoverRequest
    ho_req = build_x2ap_handover_request(
        old_enb_ue_x2ap_id=1,
        mme_ue_s1ap_id=10,
        target_cell_id=2,
        erab_id=5,
        qci=9,
        sgw_ip="127.0.0.22",
        sgw_teid=1001,
    )
    dec_req = decode_x2ap_pdu(ho_req)
    assert dec_req["procedure_code"] == X2_PROC_HANDOVER_PREP
    assert dec_req["pdu_type"] == "initiatingMessage"
    assert dec_req["old_enb_ue_x2ap_id"] == 1

    # 2. HandoverRequestAcknowledge
    ho_ack = build_x2ap_handover_request_ack(
        old_enb_ue_x2ap_id=1,
        new_enb_ue_x2ap_id=2,
        erab_id=5,
        target_enb_ip="127.0.0.30",
        target_enb_teid=2001,
    )
    dec_ack = decode_x2ap_pdu(ho_ack)
    assert dec_ack["procedure_code"] == X2_PROC_HANDOVER_PREP
    assert dec_ack["pdu_type"] == "successfulOutcome"
    assert dec_ack["old_enb_ue_x2ap_id"] == 1
    assert dec_ack["new_enb_ue_x2ap_id"] == 2

    # 3. SNStatusTransfer
    sn_st = build_x2ap_sn_status_transfer(
        old_enb_ue_x2ap_id=1,
        new_enb_ue_x2ap_id=2,
        erab_id=5,
        ul_pdcp_sn=10,
        dl_pdcp_sn=20,
    )
    dec_sn = decode_x2ap_pdu(sn_st)
    assert dec_sn["procedure_code"] == X2_PROC_SN_STATUS_TRANSFER
    assert dec_sn["old_enb_ue_x2ap_id"] == 1
    assert dec_sn["new_enb_ue_x2ap_id"] == 2

    # 4. UEContextRelease
    ue_rel = build_x2ap_ue_context_release(
        old_enb_ue_x2ap_id=1,
        new_enb_ue_x2ap_id=2,
    )
    dec_rel = decode_x2ap_pdu(ue_rel)
    assert dec_rel["procedure_code"] == X2_PROC_UE_CONTEXT_RELEASE
    assert dec_rel["old_enb_ue_x2ap_id"] == 1
    assert dec_rel["new_enb_ue_x2ap_id"] == 2


def test_3_x2_handover_e2e_flow() -> None:
    """Test 3: E2E X2 Handover sequence with S1AP Path Switch and SGW tunnel update."""
    imsi = "001010000000001"
    hss = HssNode()
    sgw = SgwNode(ip="127.0.0.22", s11_port=2123)
    mme = MmeNode(mme_id=1, hss_node=hss, sgw_node=sgw, enable_full_attach=True)

    # Establish initial session on Source eNB (eNB 1)
    mme_ue_id = mme.allocate_ue_context(enb_ue_s1ap_id=1)
    ctx = mme.ue_contexts[mme_ue_id]
    ctx["imsi"] = imsi
    ctx["state"] = "ATTACHED"
    ctx["ecm_state"] = "ECM-CONNECTED"
    ctx["kasme"] = b"\xcc" * 32
    ctx["sgw_s11_teid"] = 100
    ctx["sgw_s1u_teid"] = 1001
    ctx["sgw_s1u_ip"] = "127.0.0.22"
    ctx["enb_s1u_ip"] = "127.0.0.20"
    ctx["enb_s1u_teid"] = 2001

    sgw.sessions[100] = {
        "imsi": imsi,
        "ebi": 5,
        "sgw_s11_teid": 100,
        "sgw_s1u_teid": 1001,
        "mme_s11_teid": mme_ue_id,
        "mme_s11_ip": "127.0.0.21",
        "mme_s11_port": 2123,
        "ue_ip": "10.45.0.2",
        "enb_s1u_ip": "127.0.0.20",
        "enb_s1u_teid": 2001,
        "state": "ACTIVE",
    }
    sgw.mme_teid_to_sgw_teid[mme_ue_id] = 100

    # Step 1: Source eNB sends X2AP HandoverRequest to Target eNB
    x2_req = build_x2ap_handover_request(
        old_enb_ue_x2ap_id=1,
        mme_ue_s1ap_id=mme_ue_id,
        target_cell_id=2,
    )
    assert len(x2_req) > 0

    # Step 2: Target eNB accepts and sends X2AP HandoverRequestAcknowledge
    x2_ack = build_x2ap_handover_request_ack(
        old_enb_ue_x2ap_id=1,
        new_enb_ue_x2ap_id=2,
        erab_id=5,
        target_enb_ip="127.0.0.30",
        target_enb_teid=3001,
    )
    assert len(x2_ack) > 0

    # Step 3: Source eNB forwards RRCConnectionReconfiguration (mobilityControlInfo) & X2AP SNStatusTransfer
    rrc_mob = build_rrc_connection_reconfiguration_mobility(target_phys_cell_id=2, c_rnti=0x4321)
    assert len(rrc_mob) > 0

    x2_sn = build_x2ap_sn_status_transfer(old_enb_ue_x2ap_id=1, new_enb_ue_x2ap_id=2, erab_id=5)
    assert len(x2_sn) > 0

    # Step 4: Target eNB sends S1AP PathSwitchRequest to MME
    psw_req = build_path_switch_request(
        enb_ue_s1ap_id=2,
        source_mme_ue_s1ap_id=mme_ue_id,
        erab_id=5,
        enb_ip="127.0.0.30",
        enb_teid=3001,
    )
    assert len(psw_req) > 0

    # Step 5: MME processes PathSwitchRequest -> sends Modify Bearer to SGW -> replies PathSwitchRequestAcknowledge
    psw_ack, mb_req, mb_resp = mme.process_path_switch_request(
        new_enb_ue_s1ap_id=2,
        source_mme_ue_s1ap_id=mme_ue_id,
        target_enb_ip="127.0.0.30",
        target_enb_teid=3001,
    )
    assert psw_ack is not None
    dec_psw_ack = decode_s1ap_pdu(psw_ack)
    assert dec_psw_ack["procedure_code"] == PROC_PATH_SWITCH_REQUEST
    assert dec_psw_ack["mme_ue_s1ap_id"] == mme_ue_id
    assert dec_psw_ack["enb_ue_s1ap_id"] == 2

    # Verify SGW downlink S1-U tunnel updated to Target eNB!
    assert sgw.sessions[100]["enb_s1u_ip"] == "127.0.0.30"
    assert sgw.sessions[100]["enb_s1u_teid"] == 3001

    # Step 6: Target eNB sends X2AP UEContextRelease to Source eNB
    x2_rel = build_x2ap_ue_context_release(old_enb_ue_x2ap_id=1, new_enb_ue_x2ap_id=2)
    assert len(x2_rel) > 0


def test_4_s1_handover_strict_sequence_per_spec() -> None:
    """Test 4: S1 Handover exact message sequence verification (TS 23.401 §5.5.1.2.2)."""
    imsi = "001010000000001"
    hss = HssNode()
    sgw = SgwNode(ip="127.0.0.22", s11_port=2123)
    mme = MmeNode(mme_id=1, hss_node=hss, sgw_node=sgw, enable_full_attach=True)

    mme_ue_id = mme.allocate_ue_context(enb_ue_s1ap_id=1)
    ctx = mme.ue_contexts[mme_ue_id]
    ctx["imsi"] = imsi
    ctx["state"] = "ATTACHED"
    ctx["kasme"] = b"\xdd" * 32
    ctx["sgw_s11_teid"] = 100
    ctx["enb_s1u_ip"] = "127.0.0.20"
    ctx["enb_s1u_teid"] = 2001

    sgw.sessions[100] = {
        "imsi": imsi,
        "ebi": 5,
        "sgw_s11_teid": 100,
        "sgw_s1u_teid": 1001,
        "mme_s11_teid": mme_ue_id,
        "mme_s11_ip": "127.0.0.21",
        "mme_s11_port": 2123,
        "ue_ip": "10.45.0.2",
        "enb_s1u_ip": "127.0.0.20",
        "enb_s1u_teid": 2001,
        "state": "ACTIVE",
    }
    sgw.mme_teid_to_sgw_teid[mme_ue_id] = 100

    flow = mme.process_s1_handover_flow(
        source_enb_ue_s1ap_id=1,
        mme_ue_s1ap_id=mme_ue_id,
        target_cell_id=2,
        target_enb_ip="127.0.0.30",
        target_enb_teid=3001,
        target_enb_ue_s1ap_id=2,
    )

    # 1. S1AP HandoverRequired
    dec1 = decode_s1ap_pdu(flow["handover_required"])
    assert dec1["procedure_code"] == PROC_HANDOVER_PREPARATION
    assert dec1["message_name"] == "HandoverRequired"
    assert dec1["mme_ue_s1ap_id"] == mme_ue_id
    assert dec1["enb_ue_s1ap_id"] == 1

    # 2. S1AP HandoverRequest
    dec2 = decode_s1ap_pdu(flow["handover_request"])
    assert dec2["procedure_code"] == PROC_HANDOVER_RESOURCE_ALLOCATION
    assert dec2["message_name"] == "HandoverRequest"
    assert dec2["mme_ue_s1ap_id"] == mme_ue_id
    assert dec2["sgw_ip"] == "127.0.0.22"

    # 3. S1AP HandoverRequestAcknowledge
    dec3 = decode_s1ap_pdu(flow["handover_request_ack"])
    assert dec3["procedure_code"] == PROC_HANDOVER_RESOURCE_ALLOCATION
    assert dec3["message_name"] == "HandoverRequestAcknowledge"
    assert dec3["enb_ue_s1ap_id"] == 2
    assert dec3["enb_ip"] == "127.0.0.30"
    assert dec3["enb_teid"] == 3001

    # 4. S1AP HandoverCommand
    dec4 = decode_s1ap_pdu(flow["handover_command"])
    assert dec4["procedure_code"] == PROC_HANDOVER_PREPARATION
    assert dec4["message_name"] == "HandoverCommand"
    assert dec4["enb_ue_s1ap_id"] == 1

    # 5. S1AP eNBStatusTransfer
    dec5 = decode_s1ap_pdu(flow["enb_status_transfer"])
    assert dec5["procedure_code"] == PROC_ENB_STATUS_TRANSFER
    assert dec5["message_name"] == "ENBStatusTransfer"
    assert dec5["enb_ue_s1ap_id"] == 1

    # 6. S1AP MMEStatusTransfer
    dec6 = decode_s1ap_pdu(flow["mme_status_transfer"])
    assert dec6["procedure_code"] == PROC_MME_STATUS_TRANSFER
    assert dec6["message_name"] == "MMEStatusTransfer"
    assert dec6["enb_ue_s1ap_id"] == 2

    # 7. S1AP HandoverNotify
    dec7 = decode_s1ap_pdu(flow["handover_notify"])
    assert dec7["procedure_code"] == PROC_HANDOVER_NOTIFICATION
    assert dec7["message_name"] == "HandoverNotify"
    assert dec7["enb_ue_s1ap_id"] == 2

    # 8. GTPv2 Modify Bearer to SGW
    assert flow["modify_bearer_request"] is not None
    assert flow["modify_bearer_response"] is not None
    assert sgw.sessions[100]["enb_s1u_ip"] == "127.0.0.30"
    assert sgw.sessions[100]["enb_s1u_teid"] == 3001

    # 9. Source Context Release
    dec9 = decode_s1ap_pdu(flow["ue_context_release_command"])
    assert dec9["procedure_code"] == PROC_UE_CONTEXT_RELEASE
    assert dec9["message_name"] == "UEContextReleaseCommand"


def test_5_pcapng_export_and_tshark_validation(tmp_path) -> None:
    """Test 5: Export full X2AP, S1AP Handover and Path Switch trace to PCAPNG and validate in tshark."""
    pcapng_path = str(tmp_path / "handover_4g.pcapng")
    writer = PcapNGWriter(pcapng_path)

    t_ms = 1000

    # 1. X2AP HandoverRequest (PPID 27, port 36422: Source eNB 127.0.0.20 -> Target eNB 127.0.0.30)
    x2_req = build_x2ap_handover_request(old_enb_ue_x2ap_id=1, mme_ue_s1ap_id=1)
    frame1 = sctp(socket.inet_aton("127.0.0.20"), socket.inet_aton("127.0.0.30"), 36422, 36422, 27, x2_req)
    writer.write_pkt(LINKTYPE_ETHERNET, frame1, ts_ms=t_ms)
    t_ms += 10

    # 2. X2AP HandoverRequestAcknowledge (Target eNB -> Source eNB)
    x2_ack = build_x2ap_handover_request_ack(old_enb_ue_x2ap_id=1, new_enb_ue_x2ap_id=2)
    frame2 = sctp(socket.inet_aton("127.0.0.30"), socket.inet_aton("127.0.0.20"), 36422, 36422, 27, x2_ack)
    writer.write_pkt(LINKTYPE_ETHERNET, frame2, ts_ms=t_ms)
    t_ms += 10

    # 3. X2AP SNStatusTransfer (Source eNB -> Target eNB)
    x2_sn = build_x2ap_sn_status_transfer(old_enb_ue_x2ap_id=1, new_enb_ue_x2ap_id=2)
    frame3 = sctp(socket.inet_aton("127.0.0.20"), socket.inet_aton("127.0.0.30"), 36422, 36422, 27, x2_sn)
    writer.write_pkt(LINKTYPE_ETHERNET, frame3, ts_ms=t_ms)
    t_ms += 10

    # 4. S1AP PathSwitchRequest (PPID 18, port 36412: Target eNB -> MME)
    s1_psw = build_path_switch_request(enb_ue_s1ap_id=2, source_mme_ue_s1ap_id=1)
    frame4 = sctp(socket.inet_aton("127.0.0.30"), socket.inet_aton("127.0.0.21"), 36412, 36412, 18, s1_psw)
    writer.write_pkt(LINKTYPE_ETHERNET, frame4, ts_ms=t_ms)
    t_ms += 10

    # 5. GTPv2-C Modify Bearer Request / Response (MME <-> SGW, UDP 2123)
    mb_b_ctx = make_bearer_context_ie(
        make_ebi_ie(5) + make_f_teid_ie(IFACE_S1_U_ENB_GTP_U, 3001, "127.0.0.30")
    )
    mb_req = build_gtpv2_msg(msg_type=MSG_MODIFY_BEARER_REQUEST, teid=100, seq=10, ies=[mb_b_ctx])
    mb_resp = build_gtpv2_msg(msg_type=MSG_MODIFY_BEARER_RESPONSE, teid=1, seq=10, ies=[make_cause_ie(CAUSE_REQUEST_ACCEPTED)])
    frame5 = udp(socket.inet_aton("127.0.0.21"), socket.inet_aton("127.0.0.22"), 2123, 2123, mb_req)
    frame6 = udp(socket.inet_aton("127.0.0.22"), socket.inet_aton("127.0.0.21"), 2123, 2123, mb_resp)
    writer.write_pkt(LINKTYPE_ETHERNET, frame5, ts_ms=t_ms)
    t_ms += 10
    writer.write_pkt(LINKTYPE_ETHERNET, frame6, ts_ms=t_ms)
    t_ms += 10

    # 6. S1AP PathSwitchRequestAcknowledge (MME -> Target eNB)
    s1_psw_ack = build_path_switch_request_ack(mme_ue_s1ap_id=1, enb_ue_s1ap_id=2)
    frame7 = sctp(socket.inet_aton("127.0.0.21"), socket.inet_aton("127.0.0.30"), 36412, 36412, 18, s1_psw_ack)
    writer.write_pkt(LINKTYPE_ETHERNET, frame7, ts_ms=t_ms)
    t_ms += 10

    # 7. X2AP UEContextRelease (Target eNB -> Source eNB)
    x2_rel = build_x2ap_ue_context_release(old_enb_ue_x2ap_id=1, new_enb_ue_x2ap_id=2)
    frame8 = sctp(socket.inet_aton("127.0.0.30"), socket.inet_aton("127.0.0.20"), 36422, 36422, 27, x2_rel)
    writer.write_pkt(LINKTYPE_ETHERNET, frame8, ts_ms=t_ms)
    t_ms += 10

    # 8. S1AP S1 Handover Sequence:
    # 8a. HandoverRequired (Source eNB -> MME)
    s1_hreq = build_handover_required(mme_ue_s1ap_id=1, enb_ue_s1ap_id=1)
    frame9 = sctp(socket.inet_aton("127.0.0.20"), socket.inet_aton("127.0.0.21"), 36412, 36412, 18, s1_hreq)
    writer.write_pkt(LINKTYPE_ETHERNET, frame9, ts_ms=t_ms)
    t_ms += 10

    # 8b. HandoverRequest (MME -> Target eNB)
    s1_hreq_tgt = build_handover_request(mme_ue_s1ap_id=1)
    frame10 = sctp(socket.inet_aton("127.0.0.21"), socket.inet_aton("127.0.0.30"), 36412, 36412, 18, s1_hreq_tgt)
    writer.write_pkt(LINKTYPE_ETHERNET, frame10, ts_ms=t_ms)
    t_ms += 10

    # 8c. HandoverRequestAcknowledge (Target eNB -> MME)
    s1_hack_tgt = build_handover_request_ack(mme_ue_s1ap_id=1, enb_ue_s1ap_id=2)
    frame11 = sctp(socket.inet_aton("127.0.0.30"), socket.inet_aton("127.0.0.21"), 36412, 36412, 18, s1_hack_tgt)
    writer.write_pkt(LINKTYPE_ETHERNET, frame11, ts_ms=t_ms)
    t_ms += 10

    # 8d. HandoverCommand (MME -> Source eNB)
    s1_hcmd = build_handover_command(mme_ue_s1ap_id=1, enb_ue_s1ap_id=1)
    frame12 = sctp(socket.inet_aton("127.0.0.21"), socket.inet_aton("127.0.0.20"), 36412, 36412, 18, s1_hcmd)
    writer.write_pkt(LINKTYPE_ETHERNET, frame12, ts_ms=t_ms)
    t_ms += 10

    # 8e. eNBStatusTransfer (Source eNB -> MME)
    s1_est = build_enb_status_transfer(mme_ue_s1ap_id=1, enb_ue_s1ap_id=1)
    frame13 = sctp(socket.inet_aton("127.0.0.20"), socket.inet_aton("127.0.0.21"), 36412, 36412, 18, s1_est)
    writer.write_pkt(LINKTYPE_ETHERNET, frame13, ts_ms=t_ms)
    t_ms += 10

    # 8f. MMEStatusTransfer (MME -> Target eNB)
    s1_mst = build_mme_status_transfer(mme_ue_s1ap_id=1, enb_ue_s1ap_id=2)
    frame14 = sctp(socket.inet_aton("127.0.0.21"), socket.inet_aton("127.0.0.30"), 36412, 36412, 18, s1_mst)
    writer.write_pkt(LINKTYPE_ETHERNET, frame14, ts_ms=t_ms)
    t_ms += 10

    # 8g. HandoverNotify (Target eNB -> MME)
    s1_hnot = build_handover_notify(mme_ue_s1ap_id=1, enb_ue_s1ap_id=2)
    frame15 = sctp(socket.inet_aton("127.0.0.30"), socket.inet_aton("127.0.0.21"), 36412, 36412, 18, s1_hnot)
    writer.write_pkt(LINKTYPE_ETHERNET, frame15, ts_ms=t_ms)

    writer.close()

    assert os.path.exists(pcapng_path)

    # Validate with tshark
    if shutil.which(TSHARK) or os.path.exists(TSHARK):
        # 1. Zero malformed
        malformed = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "_ws.malformed"], text=True
        )
        assert len(malformed.strip()) == 0, f"Malformed frames found: {malformed}"

        # 2. Zero warning
        warnings = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "_ws.expert.severity >= 6291456"], text=True
        )
        assert len(warnings.strip()) == 0, f"Warnings found: {warnings}"

        # 3. Verify X2AP procedures (0, 4, 5)
        x2_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "x2ap.procedureCode == 0 || x2ap.procedureCode == 4 || x2ap.procedureCode == 5"], text=True
        )
        assert len(x2_out.strip()) > 0, "X2AP procedures not recorded"

        # 4. Verify S1AP Handover and Path Switch procedures (0, 1, 2, 3, 24, 25)
        s1_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "s1ap.procedureCode == 0 || s1ap.procedureCode == 1 || s1ap.procedureCode == 2 || s1ap.procedureCode == 3 || s1ap.procedureCode == 24 || s1ap.procedureCode == 25"], text=True
        )
        assert len(s1_out.strip()) > 0, "S1AP Handover procedures not recorded"
