"""Comprehensive tests for Task T7.3a: 4G ECM-IDLE, Paging & Service Request (L3).

Requirements per TASKS.md:
1. eNB sends S1AP UEContextReleaseRequest -> MME sends GTPv2-C Release Access Bearers Request/Response to SGW
   -> MME sends S1AP UEContextReleaseCommand -> eNB sends RRCConnectionRelease transitioning UE to ECM-IDLE.
2. When DL data arrives: SGW sends GTPv2-C Downlink Data Notification (DDN) -> MME sends S1AP Paging
   -> eNB broadcasts LTE RRC Paging -> UE sends compact 4-byte NAS Service Request to restore connection.
3. 4-byte Service Request decoded properly per TS 24.301 §8.2.25 in tshark.
4. S1-U GTP-U bearer re-activated, 0 malformed, 0 warning in tshark.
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
from emu5g.epc.enb import EnbNode
from emu5g.epc.gtpv2 import (
    CAUSE_REQUEST_ACCEPTED,
    IFACE_S11_MME_GTP_C,
    IFACE_S11_SGW_GTP_C,
    IFACE_S1_U_ENB_GTP_U,
    IFACE_S1_U_SGW_GTP_U,
    MSG_CREATE_SESSION_REQUEST,
    MSG_CREATE_SESSION_RESPONSE,
    MSG_DOWNLINK_DATA_NOTIFICATION,
    MSG_DOWNLINK_DATA_NOTIFICATION_ACK,
    MSG_MODIFY_BEARER_REQUEST,
    MSG_MODIFY_BEARER_RESPONSE,
    MSG_RELEASE_ACCESS_BEARERS_REQUEST,
    MSG_RELEASE_ACCESS_BEARERS_RESPONSE,
    build_gtpv2_msg,
    make_bearer_context_ie,
    make_bearer_qos_ie,
    make_cause_ie,
    make_ebi_ie,
    make_f_teid_ie,
    make_imsi_ie,
    make_paa_ie,
    make_rat_type_ie,
    make_serving_network_ie,
    parse_gtpv2_msg,
)
from emu5g.epc.hss import HssNode
from emu5g.epc.mme import MmeNode
from emu5g.epc.nas import (
    SEC_HDR_SERVICE_REQUEST,
    build_service_request,
    decode_service_request,
)
from emu5g.epc.rrc import (
    build_rrc_connection_release,
    build_rrc_paging,
    decode_rrc_connection_release,
    decode_rrc_paging,
)
from emu5g.epc.s1ap import (
    PROC_INITIAL_CONTEXT_SETUP,
    PROC_PAGING,
    PROC_UE_CONTEXT_RELEASE,
    PROC_UE_CONTEXT_RELEASE_REQUEST,
    build_initial_context_setup_request,
    build_initial_context_setup_response,
    build_initial_ue_message,
    build_paging,
    build_ue_context_release_command,
    build_ue_context_release_complete,
    build_ue_context_release_request,
    decode_s1ap_pdu,
)
from emu5g.epc.sgw import SgwNode
from emu5g.epc.ue import Ue4gNode

TSHARK = r"D:\Tools\Wireshark\tshark.exe"


def test_1_s1ap_and_rrc_idle_codecs() -> None:
    """Test 1: Codec verification for S1AP Context Release, Paging, and RRC equivalents."""
    # 1. S1AP UEContextReleaseRequest
    rel_req = build_ue_context_release_request(mme_ue_s1ap_id=1, enb_ue_s1ap_id=2, cause_value="user-inactivity")
    dec_req = decode_s1ap_pdu(rel_req)
    assert dec_req["procedure_code"] == PROC_UE_CONTEXT_RELEASE_REQUEST
    assert dec_req["mme_ue_s1ap_id"] == 1
    assert dec_req["enb_ue_s1ap_id"] == 2
    assert dec_req["cause_value"] == "user-inactivity"

    # 2. S1AP UEContextReleaseCommand
    rel_cmd = build_ue_context_release_command(mme_ue_s1ap_id=1, enb_ue_s1ap_id=2, cause_value="normal-release")
    dec_cmd = decode_s1ap_pdu(rel_cmd)
    assert dec_cmd["procedure_code"] == PROC_UE_CONTEXT_RELEASE
    assert dec_cmd["mme_ue_s1ap_id"] == 1
    assert dec_cmd["enb_ue_s1ap_id"] == 2
    assert dec_cmd["cause_value"] == "normal-release"

    # 3. S1AP UEContextReleaseComplete
    rel_cmp = build_ue_context_release_complete(mme_ue_s1ap_id=1, enb_ue_s1ap_id=2)
    dec_cmp = decode_s1ap_pdu(rel_cmp)
    assert dec_cmp["procedure_code"] == PROC_UE_CONTEXT_RELEASE
    assert dec_cmp["mme_ue_s1ap_id"] == 1
    assert dec_cmp["enb_ue_s1ap_id"] == 2

    # 4. S1AP Paging
    pag = build_paging(ue_identity_index=123, mmec=1, m_tmsi=0x12345678, mcc="001", mnc="01", tac=1)
    dec_pag = decode_s1ap_pdu(pag)
    assert dec_pag["procedure_code"] == PROC_PAGING
    assert dec_pag["mmec"] == 1
    assert dec_pag["m_tmsi"] == 0x12345678

    # 5. LTE RRCConnectionRelease on DL-DCCH
    rrc_rel = build_rrc_connection_release(rrc_transaction_identifier=0, release_cause="other")
    assert rrc_rel.hex() == "2802"
    dec_rrc_rel = decode_rrc_connection_release(rrc_rel)
    assert dec_rrc_rel["rrc_transaction_identifier"] == 0
    assert dec_rrc_rel["release_cause"] == "other"

    # 6. LTE RRC Paging on PCCH
    rrc_pag = build_rrc_paging(mmec=1, m_tmsi=0x12345678, cn_domain="ps")
    dec_rrc_pag = decode_rrc_paging(rrc_pag)
    records = dec_rrc_pag["paging_record_list"]
    assert len(records) == 1
    assert records[0]["ue_identity_type"] == "s-TMSI"
    assert records[0]["mmec"] == 1
    assert records[0]["m_tmsi"] == 0x12345678
    assert records[0]["cn_domain"] == "ps"


def test_2_lte_compact_4byte_service_request_codec() -> None:
    """Test 2: Codec verification for compact 4-byte NAS Service Request (TS 24.301 §8.2.25)."""
    # TS 24.301 §8.2.25:
    # Octet 1: SecHdr=12 (0xc), ProtDisc=7 -> 0xc7
    # Octet 2: KSI (3 bits), SeqnShort (4 bits)
    # Octet 3-4: MACShort (2 bytes)
    sr_bytes = build_service_request(ksi=1, seq_short=2, mac_short=b"\x12\x34")
    assert len(sr_bytes) == 4
    assert sr_bytes.hex() == "c7221234"

    dec_sr = decode_service_request(sr_bytes)
    assert dec_sr["sec_hdr"] == SEC_HDR_SERVICE_REQUEST
    assert dec_sr["prot_disc"] == 7
    assert dec_sr["ksi"] == 1
    assert dec_sr["seq_short"] == 2
    assert dec_sr["mac_short"] == b"\x12\x34"

    # Also test error handling for short buffer
    with pytest.raises(ValueError):
        decode_service_request(b"\xc7\x12")


def test_3_e2e_ecm_idle_release_and_paging_service_request_flow() -> None:
    """Test 3: E2E transition to ECM-IDLE and subsequent Paging & Service Request connection restoration."""
    imsi = "001010000000001"
    hss = HssNode()
    sgw = SgwNode(ip="127.0.0.22", s11_port=2123)
    mme = MmeNode(hss_node=hss, sgw_node=sgw, enable_full_attach=True)
    enb = EnbNode(mcc="001", mnc="01", tac=1, cell_id=1)
    ue = Ue4gNode(imsi=imsi, enable_full_attach=True)

    # 1. Establish initial attached session in MME & SGW
    mme_ue_id = mme.allocate_ue_context(enb_ue_s1ap_id=1)
    ctx = mme.ue_contexts[mme_ue_id]
    ctx["imsi"] = imsi
    ctx["state"] = "ATTACHED"
    ctx["ecm_state"] = "ECM-CONNECTED"
    ctx["kasme"] = b"\xcc" * 32
    ctx["sgw_s11_teid"] = 100
    ctx["sgw_s1u_teid"] = 1001
    ctx["sgw_s1u_ip"] = "127.0.0.22"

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

    # 2. Inactivity detected at eNodeB:
    # eNB sends S1AP UEContextReleaseRequest
    s1ap_rel_req = enb.handle_ue_inactivity(mme_ue_s1ap_id=mme_ue_id, enb_ue_s1ap_id=1)
    assert s1ap_rel_req is not None

    # MME processes UEContextReleaseRequest:
    # Sends GTPv2-C ReleaseAccessBearersRequest to SGW
    s1ap_cmd, gtp_rel = mme.process_ue_context_release_request(mme_ue_id, 1)
    assert s1ap_cmd is not None
    assert gtp_rel is not None
    assert ctx["ecm_state"] == "ECM-IDLE"
    assert sgw.sessions[100]["state"] == "IDLE"
    assert sgw.sessions[100]["enb_s1u_ip"] is None

    # eNB processes UEContextReleaseCommand:
    # Sends RRCConnectionRelease to UE and S1AP UEContextReleaseComplete to MME
    rrc_rel, s1ap_cmp = enb.handle_ue_context_release_command(s1ap_cmd)
    assert rrc_rel is not None
    assert s1ap_cmp is not None

    # UE processes RRCConnectionRelease and transitions to ECM-IDLE
    ue.handle_rrc_connection_release(rrc_rel)
    assert ue.ecm_state == "ECM-IDLE"
    assert ue.rrc_state == "RRC_IDLE"

    mme.process_ue_context_release_complete(mme_ue_id, 1)

    # 3. DL data arrives at SGW for IDLE UE:
    # SGW triggers Downlink Data Notification (DDN) to MME
    ddn_bytes = sgw.trigger_downlink_data_notification(imsi=imsi, ebi=5)
    assert ddn_bytes is not None

    # MME receives DDN: sends DDN Ack to SGW and S1AP Paging to eNB
    ddn_ack, s1ap_paging = mme.handle_downlink_data_notification(ddn_bytes)
    assert ddn_ack is not None
    assert s1ap_paging is not None

    # eNB broadcasts LTE RRC Paging on PCCH
    rrc_paging = enb.handle_s1ap_paging(s1ap_paging)
    assert rrc_paging is not None

    # UE receives Paging, transitions to ECM-CONNECTED, and generates compact 4-byte Service Request
    sr_nas = ue.handle_rrc_paging(rrc_paging)
    assert len(sr_nas) == 4
    assert ue.ecm_state == "ECM-CONNECTED"

    # 4. UE sends Service Request inside S1AP InitialUEMessage (new enb_ue_s1ap_id = 2)
    new_enb_ue_id = 2
    proc_ue_id, s1ap_init_ctxt = mme.process_initial_ue_message(
        enb_ue_s1ap_id=new_enb_ue_id,
        nas_pdu=sr_nas,
    )
    assert proc_ue_id == mme_ue_id
    assert s1ap_init_ctxt is not None
    assert ctx["ecm_state"] == "ECM-CONNECTED"

    # Verify InitialContextSetupRequest re-arms bearer
    dec_init_ctxt = decode_s1ap_pdu(s1ap_init_ctxt)
    assert dec_init_ctxt["procedure_code"] == PROC_INITIAL_CONTEXT_SETUP
    assert dec_init_ctxt["sgw_ip"] == "127.0.0.22"
    assert dec_init_ctxt["sgw_teid"] == 1001

    # eNB replies InitialContextSetupResponse
    mme.process_initial_context_setup_response(
        mme_ue_s1ap_id=mme_ue_id,
        enb_ue_s1ap_id=new_enb_ue_id,
        enb_ip="127.0.0.20",
        enb_teid=2002,
    )
    assert sgw.sessions[100]["enb_s1u_ip"] == "127.0.0.20"
    assert sgw.sessions[100]["enb_s1u_teid"] == 2002


def test_4_pcapng_export_and_tshark_validation(tmp_path) -> None:
    """Test 4: Export complete ECM-IDLE, Paging & Service Request flow to PCAPNG and validate 0 malformed with tshark."""
    pcapng_path = str(tmp_path / "4g_idle_paging_service_request.pcapng")
    writer = PcapNGWriter(pcapng_path)
    t_ms = 100

    # 1. S1AP UEContextReleaseRequest (eNB -> MME)
    rel_req = build_ue_context_release_request(mme_ue_s1ap_id=1, enb_ue_s1ap_id=1, cause_value="user-inactivity")
    frame1 = sctp(socket.inet_aton("127.0.0.20"), socket.inet_aton("127.0.0.21"), 36412, 36412, 18, rel_req)
    writer.write_pkt(LINKTYPE_ETHERNET, frame1, ts_ms=t_ms)
    t_ms += 10

    # 2. GTPv2-C Release Access Bearers Request / Response (MME <-> SGW)
    gtp_rel_req = build_gtpv2_msg(
        msg_type=MSG_RELEASE_ACCESS_BEARERS_REQUEST,
        teid=200,
        seq=1,
    )
    gtp_rel_resp = build_gtpv2_msg(
        msg_type=MSG_RELEASE_ACCESS_BEARERS_RESPONSE,
        teid=100,
        seq=1,
        ies=[make_cause_ie(CAUSE_REQUEST_ACCEPTED)],
    )
    frame2 = udp(socket.inet_aton("127.0.0.21"), socket.inet_aton("127.0.0.22"), 2123, 2123, gtp_rel_req)
    frame3 = udp(socket.inet_aton("127.0.0.22"), socket.inet_aton("127.0.0.21"), 2123, 2123, gtp_rel_resp)
    writer.write_pkt(LINKTYPE_ETHERNET, frame2, ts_ms=t_ms)
    t_ms += 10
    writer.write_pkt(LINKTYPE_ETHERNET, frame3, ts_ms=t_ms)
    t_ms += 10

    # 3. S1AP UEContextReleaseCommand (MME -> eNB)
    rel_cmd = build_ue_context_release_command(mme_ue_s1ap_id=1, enb_ue_s1ap_id=1)
    frame4 = sctp(socket.inet_aton("127.0.0.21"), socket.inet_aton("127.0.0.20"), 36412, 36412, 18, rel_cmd)
    writer.write_pkt(LINKTYPE_ETHERNET, frame4, ts_ms=t_ms)
    t_ms += 10

    # 4. LTE RRC RRCConnectionRelease on DL-DCCH (eNB -> UE)
    rrc_rel = build_rrc_connection_release(rrc_transaction_identifier=0, release_cause="other")
    frame5 = exported_pdu("lte-rrc.dl.dcch", rrc_rel)
    writer.write_pkt(LINKTYPE_WIRESHARK_UPPER_PDU, frame5, ts_ms=t_ms)
    t_ms += 10

    # 5. S1AP UEContextReleaseComplete (eNB -> MME)
    rel_cmp = build_ue_context_release_complete(mme_ue_s1ap_id=1, enb_ue_s1ap_id=1)
    frame6 = sctp(socket.inet_aton("127.0.0.20"), socket.inet_aton("127.0.0.21"), 36412, 36412, 18, rel_cmp)
    writer.write_pkt(LINKTYPE_ETHERNET, frame6, ts_ms=t_ms)
    t_ms += 10

    # 6. GTPv2-C Downlink Data Notification / Ack (SGW <-> MME)
    ddn_req = build_gtpv2_msg(
        msg_type=MSG_DOWNLINK_DATA_NOTIFICATION,
        teid=100,
        seq=2,
        ies=[make_ebi_ie(5)],
    )
    ddn_ack = build_gtpv2_msg(
        msg_type=MSG_DOWNLINK_DATA_NOTIFICATION_ACK,
        teid=200,
        seq=2,
        ies=[make_cause_ie(CAUSE_REQUEST_ACCEPTED)],
    )
    frame7 = udp(socket.inet_aton("127.0.0.22"), socket.inet_aton("127.0.0.21"), 2123, 2123, ddn_req)
    frame8 = udp(socket.inet_aton("127.0.0.21"), socket.inet_aton("127.0.0.22"), 2123, 2123, ddn_ack)
    writer.write_pkt(LINKTYPE_ETHERNET, frame7, ts_ms=t_ms)
    t_ms += 10
    writer.write_pkt(LINKTYPE_ETHERNET, frame8, ts_ms=t_ms)
    t_ms += 10

    # 7. S1AP Paging (MME -> eNB)
    paging_s1ap = build_paging(ue_identity_index=123, mmec=1, m_tmsi=0x12345678, mcc="001", mnc="01", tac=1)
    frame9 = sctp(socket.inet_aton("127.0.0.21"), socket.inet_aton("127.0.0.20"), 36412, 36412, 18, paging_s1ap)
    writer.write_pkt(LINKTYPE_ETHERNET, frame9, ts_ms=t_ms)
    t_ms += 10

    # 8. LTE RRC Paging on PCCH (eNB -> UE)
    paging_rrc = build_rrc_paging(mmec=1, m_tmsi=0x12345678, cn_domain="ps")
    frame10 = exported_pdu("lte-rrc.pcch", paging_rrc)
    writer.write_pkt(LINKTYPE_WIRESHARK_UPPER_PDU, frame10, ts_ms=t_ms)
    t_ms += 10

    # 9. S1AP InitialUEMessage carrying compact 4-byte NAS Service Request (eNB -> MME)
    sr_nas = build_service_request(ksi=1, seq_short=0, mac_short=b"\x12\x34")
    init_ue = build_initial_ue_message(enb_ue_s1ap_id=2, nas_pdu=sr_nas)
    frame11 = sctp(socket.inet_aton("127.0.0.20"), socket.inet_aton("127.0.0.21"), 36412, 36412, 18, init_ue)
    writer.write_pkt(LINKTYPE_ETHERNET, frame11, ts_ms=t_ms)
    t_ms += 10

    # 10. S1AP InitialContextSetupRequest / Response (MME <-> eNB)
    ctxt_req = build_initial_context_setup_request(
        mme_ue_s1ap_id=1,
        enb_ue_s1ap_id=2,
        erab_id=5,
        qci=9,
        sgw_ip="127.0.0.22",
        sgw_teid=1001,
        nas_pdu=None,
        k_enb=b"\xdd" * 32,
    )
    ctxt_resp = build_initial_context_setup_response(
        mme_ue_s1ap_id=1,
        enb_ue_s1ap_id=2,
        erab_id=5,
        enb_ip="127.0.0.20",
        enb_teid=2002,
    )
    frame12 = sctp(socket.inet_aton("127.0.0.21"), socket.inet_aton("127.0.0.20"), 36412, 36412, 18, ctxt_req)
    frame13 = sctp(socket.inet_aton("127.0.0.20"), socket.inet_aton("127.0.0.21"), 36412, 36412, 18, ctxt_resp)
    writer.write_pkt(LINKTYPE_ETHERNET, frame12, ts_ms=t_ms)
    t_ms += 10
    writer.write_pkt(LINKTYPE_ETHERNET, frame13, ts_ms=t_ms)
    t_ms += 10

    # 11. GTPv2-C Modify Bearer Request / Response (MME <-> SGW)
    mb_b_ctx = make_bearer_context_ie(make_ebi_ie(5) + make_f_teid_ie(IFACE_S1_U_ENB_GTP_U, 2002, "127.0.0.20"))
    mb_req = build_gtpv2_msg(
        msg_type=MSG_MODIFY_BEARER_REQUEST,
        teid=200,
        seq=3,
        ies=[mb_b_ctx],
    )
    mb_resp = build_gtpv2_msg(
        msg_type=MSG_MODIFY_BEARER_RESPONSE,
        teid=100,
        seq=3,
        ies=[make_cause_ie(CAUSE_REQUEST_ACCEPTED)],
    )
    frame14 = udp(socket.inet_aton("127.0.0.21"), socket.inet_aton("127.0.0.22"), 2123, 2123, mb_req)
    frame15 = udp(socket.inet_aton("127.0.0.22"), socket.inet_aton("127.0.0.21"), 2123, 2123, mb_resp)
    writer.write_pkt(LINKTYPE_ETHERNET, frame14, ts_ms=t_ms)
    t_ms += 10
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

        # 3. Verify S1AP Release & Paging
        s1ap_rel = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "s1ap.procedureCode == 18 || s1ap.procedureCode == 23"], text=True
        )
        assert len(s1ap_rel.strip()) > 0, "S1AP Context Release not recorded"

        s1ap_pag = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "s1ap.procedureCode == 10"], text=True
        )
        assert len(s1ap_pag.strip()) > 0, "S1AP Paging not recorded"

        # 4. Verify GTPv2 Release Access Bearers & DDN
        gtp_rel = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "gtpv2.message_type == 170 || gtpv2.message_type == 171"], text=True
        )
        assert len(gtp_rel.strip()) > 0, "GTPv2 Release Access Bearers not recorded"

        gtp_ddn = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "gtpv2.message_type == 176 || gtpv2.message_type == 177"], text=True
        )
        assert len(gtp_ddn.strip()) > 0, "GTPv2 Downlink Data Notification not recorded"

        # 5. Verify 4-byte NAS Service Request dissection
        sr_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "nas_eps.security_header_type == 12"], text=True
        )
        assert len(sr_out.strip()) > 0, "NAS compact Service Request not dissected"
