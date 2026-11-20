"""Comprehensive tests for Task T7.3b: 4G TAU & Detach (L4).

Requirements per TASKS.md:
1. Tracking Area Update (TAU):
   - Intra-MME TAU: UE sends TAU Request -> MME replies TAU Accept -> UE sends TAU Complete.
   - Inter-MME TAU: New MME receives TAU Request with GUTI -> S10 Context Request to Old MME
     -> Old MME S10 Context Response -> S10 Context Ack -> S11 Modify Bearer -> TAU Accept.
2. Detach Procedure:
   - UE-initiated Detach (MO Detach): normal (with Detach Accept) and switch-off (no Detach Accept).
   - Network-initiated Detach (MT Detach): MME sends Detach Request -> UE replies Detach Accept.
   - SGW Delete Session Request/Response over S11 to tear down EPS bearer.
3. PCAPNG export & tshark validation:
   - Zero malformed, zero warning, clean dissection of S10 Context Transfer and Detach.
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
    IFACE_S10_MME_GTP_C,
    IFACE_S11_MME_GTP_C,
    IFACE_S11_SGW_GTP_C,
    IFACE_S1_U_ENB_GTP_U,
    IFACE_S1_U_SGW_GTP_U,
    MSG_CONTEXT_ACKNOWLEDGE,
    MSG_CONTEXT_REQUEST,
    MSG_CONTEXT_RESPONSE,
    MSG_CREATE_SESSION_REQUEST,
    MSG_CREATE_SESSION_RESPONSE,
    MSG_DELETE_SESSION_REQUEST,
    MSG_DELETE_SESSION_RESPONSE,
    MSG_MODIFY_BEARER_REQUEST,
    MSG_MODIFY_BEARER_RESPONSE,
    build_gtpv2_msg,
    make_bearer_context_ie,
    make_cause_ie,
    make_ebi_ie,
    make_f_teid_ie,
    make_imsi_ie,
    parse_gtpv2_msg,
)
from emu5g.epc.hss import HssNode
from emu5g.epc.mme import MmeNode
from emu5g.epc.nas import (
    MSG_DETACH_ACCEPT,
    MSG_DETACH_REQUEST,
    MSG_TRACKING_AREA_UPDATE_ACCEPT,
    MSG_TRACKING_AREA_UPDATE_COMPLETE,
    MSG_TRACKING_AREA_UPDATE_REQUEST,
    PROT_DISC_EMM,
    SEC_HDR_INTEGRITY_CIPHERED,
    SEC_HDR_PLAIN,
    build_attach_complete,
    build_attach_request,
    build_auth_response,
    build_detach_accept,
    build_detach_request_mo,
    build_detach_request_mt,
    build_esm_information_response,
    build_security_mode_complete,
    build_tracking_area_update_accept,
    build_tracking_area_update_complete,
    build_tracking_area_update_request,
    decode_detach_accept,
    decode_detach_request_mo,
    decode_detach_request_mt,
    decode_tracking_area_update_accept,
    decode_tracking_area_update_request,
    unwrap_nas_security,
    wrap_nas_security,
)
from emu5g.epc.s1ap import (
    build_downlink_nas_transport,
    build_initial_ue_message,
    build_uplink_nas_transport,
    decode_s1ap_pdu,
)
from emu5g.epc.sgw import SgwNode
from emu5g.epc.ue import Ue4gNode

TSHARK = r"D:\Tools\Wireshark\tshark.exe"


def test_1_nas_tau_and_detach_codecs() -> None:
    """Test 1: Codec verification for TAU and Detach messages."""
    # 1. TAU Request
    imsi = "001010123456789"
    tau_req = build_tracking_area_update_request(imsi=imsi, ksi=1, update_type=0)
    assert len(tau_req) > 5
    dec_tau_req = decode_tracking_area_update_request(tau_req)
    assert dec_tau_req["type"] == MSG_TRACKING_AREA_UPDATE_REQUEST
    assert dec_tau_req["imsi"] == imsi
    assert dec_tau_req["update_type"] == 0

    # 2. TAU Accept
    tau_acc = build_tracking_area_update_accept(update_result=0)
    assert len(tau_acc) >= 2
    dec_tau_acc = decode_tracking_area_update_accept(tau_acc)
    assert dec_tau_acc["type"] == MSG_TRACKING_AREA_UPDATE_ACCEPT
    assert dec_tau_acc["update_result"] == 0

    # 3. TAU Complete
    tau_cmp = build_tracking_area_update_complete()
    assert len(tau_cmp) >= 2
    assert tau_cmp[1] == MSG_TRACKING_AREA_UPDATE_COMPLETE

    # 4. Detach Request MO (normal, switch_off=0)
    det_norm = build_detach_request_mo(imsi=imsi, ksi=2, switch_off=0, detach_type=1)
    dec_det_norm = decode_detach_request_mo(det_norm)
    assert dec_det_norm["type"] == MSG_DETACH_REQUEST
    assert dec_det_norm["switch_off"] == 0
    assert dec_det_norm["detach_type"] == 1
    assert dec_det_norm["imsi"] == imsi

    # 5. Detach Request MO (switch-off, switch_off=1)
    det_sw = build_detach_request_mo(imsi=imsi, ksi=2, switch_off=1, detach_type=1)
    dec_det_sw = decode_detach_request_mo(det_sw)
    assert dec_det_sw["type"] == MSG_DETACH_REQUEST
    assert dec_det_sw["switch_off"] == 1

    # 6. Detach Request MT (Network-initiated)
    det_mt = build_detach_request_mt(detach_type=1)
    dec_det_mt = decode_detach_request_mt(det_mt)
    assert dec_det_mt["type"] == MSG_DETACH_REQUEST
    assert dec_det_mt["detach_type"] == 1

    # 7. Detach Accept
    det_acc = build_detach_accept()
    dec_det_acc = decode_detach_accept(det_acc)
    assert dec_det_acc["type"] == MSG_DETACH_ACCEPT


def test_2_intra_mme_tau_and_detach_flow() -> None:
    """Test 2: Intra-MME TAU and UE-initiated Detach flow."""
    imsi = "001010123456789"
    key = b"\x46\x5b\x5c\xe8\xb1\x99\xb4\x9f\xaa\x5f\x0a\x2e\xe2\x38\xa6\xbc"
    opc = b"\xcd\xc2\x02\xd5\x12\x3e\x20\xf6\x2b\x6d\x67\x6a\xc7\x2c\xb3\x18"

    hss = HssNode()
    hss.register_subscriber(imsi=imsi, k=key, opc=opc)

    sgw = SgwNode(ip="127.0.0.22", s11_port=2123)
    mme = MmeNode(mme_id=1, hss_node=hss, sgw_node=sgw, enable_full_attach=True)

    ue = Ue4gNode(imsi=imsi, k=key, opc=opc)
    ue.state = "ATTACHED"
    ue.k_nas_enc = b"\x11" * 16
    ue.k_nas_int = b"\x22" * 16
    ue.security_active = True

    # 1. Establish initial attached session in MME & SGW
    mme_ue_id = mme.allocate_ue_context(enb_ue_s1ap_id=10)
    ctx = mme.ue_contexts[mme_ue_id]
    ctx["imsi"] = imsi
    ctx["state"] = "ATTACHED"
    ctx["ecm_state"] = "ECM-CONNECTED"
    ctx["kasme"] = b"\xcc" * 32
    ctx["k_nas_enc"] = b"\x11" * 16
    ctx["k_nas_int"] = b"\x22" * 16
    ctx["security_active"] = True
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

    assert ctx["state"] == "ATTACHED"
    assert ue.state == "ATTACHED"
    assert ctx["sgw_s11_teid"] in sgw.sessions

    # --- Step 1: Intra-MME TAU ---
    tau_req = build_tracking_area_update_request(imsi=imsi, ksi=1, update_type=0)
    tau_acc_pdu = mme.process_uplink_nas_transport(mme_ue_s1ap_id=mme_ue_id, enb_ue_s1ap_id=10, nas_pdu=tau_req)
    assert tau_acc_pdu is not None
    dec_tau_acc = decode_s1ap_pdu(tau_acc_pdu)
    valid_mac, plain_acc, _ = unwrap_nas_security(
        dec_tau_acc["nas_pdu"],
        ue.k_nas_int,
        ue.k_nas_enc,
        count=ctx["dl_nas_count"] - 1,
        bearer=0,
        direction=1,
        cipher_alg=2,
        integ_alg=2,
    )
    assert valid_mac is True
    tau_cmp = ue.handle_tracking_area_update_accept(plain_acc)

    mme.process_uplink_nas_transport(mme_ue_s1ap_id=mme_ue_id, enb_ue_s1ap_id=10, nas_pdu=tau_cmp)
    assert ctx["state"] == "ATTACHED"
    assert ue.state == "ATTACHED"

    # --- Step 2: UE-Initiated Detach (Normal, switch_off=0) ---
    det_req = ue.trigger_detach_mo(switch_off=0)
    det_acc_pdu = mme.process_uplink_nas_transport(mme_ue_s1ap_id=mme_ue_id, enb_ue_s1ap_id=10, nas_pdu=det_req)
    assert det_acc_pdu is not None
    dec_det_acc = decode_s1ap_pdu(det_acc_pdu)
    valid_mac, plain_det_acc, _ = unwrap_nas_security(
        dec_det_acc["nas_pdu"],
        ue.k_nas_int,
        ue.k_nas_enc,
        count=ctx["dl_nas_count"] - 1,
        bearer=0,
        direction=1,
        cipher_alg=2,
        integ_alg=2,
    )
    assert valid_mac is True
    dec_det_acc_info = decode_detach_accept(plain_det_acc)
    assert dec_det_acc_info["type"] == MSG_DETACH_ACCEPT
    assert ctx["state"] == "DETACHED"
    assert ue.state == "DETACHED"
    # Verify SGW session was deleted
    assert ctx["sgw_s11_teid"] not in sgw.sessions

    # --- Step 3: Network-Initiated Detach (MT Detach) ---
    # Re-attach UE
    ue.state = "ATTACHED"
    ctx["state"] = "ATTACHED"
    mt_det_pdu = mme.trigger_network_initiated_detach(mme_ue_s1ap_id=mme_ue_id, detach_type=1)
    assert mt_det_pdu is not None
    dec_mt_det = decode_s1ap_pdu(mt_det_pdu)
    valid_mac, plain_mt_det, _ = unwrap_nas_security(
        dec_mt_det["nas_pdu"],
        ue.k_nas_int,
        ue.k_nas_enc,
        count=ctx["dl_nas_count"] - 1,
        bearer=0,
        direction=1,
        cipher_alg=2,
        integ_alg=2,
    )
    assert valid_mac is True
    det_acc_resp = ue.handle_detach_request_mt(plain_mt_det)
    assert len(det_acc_resp) > 0
    assert ue.state == "DETACHED"


def test_3_inter_mme_tau_with_s10_context_transfer() -> None:
    """Test 3: Inter-MME TAU with GTPv2-C S10 Context Transfer."""
    imsi = "001010987654321"
    key = b"\x11" * 16
    opc = b"\x22" * 16

    hss = HssNode()
    hss.register_subscriber(imsi=imsi, k=key, opc=opc)
    sgw = SgwNode(ip="127.0.0.22")

    old_mme = MmeNode(mme_id=1, ip="127.0.0.23", hss_node=hss, sgw_node=sgw)
    new_mme = MmeNode(mme_id=2, ip="127.0.0.21", hss_node=hss, sgw_node=sgw)

    # Establish initial session on old_mme
    old_uid = old_mme.allocate_ue_context(enb_ue_s1ap_id=5)
    old_mme.ue_contexts[old_uid]["imsi"] = imsi
    old_mme.ue_contexts[old_uid]["kasme"] = b"\xaa" * 32
    old_mme.ue_contexts[old_uid]["sgw_s11_teid"] = 7788
    old_mme.ue_contexts[old_uid]["state"] = "ATTACHED"

    # UE moves to New MME cell and sends TAU Request with Old GUTI
    tau_req = build_tracking_area_update_request(imsi=imsi, ksi=1, update_type=0)

    # New MME processes Inter-MME TAU via S10
    new_uid, ctx_req, ctx_resp, ctx_ack, tau_acc_pdu = new_mme.process_inter_mme_tau(
        old_mme=old_mme,
        enb_ue_s1ap_id=6,
        tau_req_nas=tau_req,
    )

    # Validate Context Request (130)
    msg_req = parse_gtpv2_msg(ctx_req)
    assert msg_req["msg_type"] == MSG_CONTEXT_REQUEST
    assert msg_req["teid"] == old_uid

    # Validate Context Response (131)
    msg_resp = parse_gtpv2_msg(ctx_resp)
    assert msg_resp["msg_type"] == MSG_CONTEXT_RESPONSE
    assert msg_resp["teid"] == new_uid

    # Validate Context Acknowledge (132)
    msg_ack = parse_gtpv2_msg(ctx_ack)
    assert msg_ack["msg_type"] == MSG_CONTEXT_ACKNOWLEDGE
    assert msg_ack["teid"] == old_uid

    # Validate S1AP TAU Accept PDU
    dec_tau = decode_s1ap_pdu(tau_acc_pdu)
    assert dec_tau["mme_ue_s1ap_id"] == new_uid
    assert dec_tau["enb_ue_s1ap_id"] == 6

    # Verify context state in New MME
    assert new_mme.ue_contexts[new_uid]["state"] == "ATTACHED"
    assert new_mme.ue_contexts[new_uid]["kasme"] == b"\xaa" * 32
    assert new_mme.ue_contexts[new_uid]["sgw_s11_teid"] == 7788


def test_4_pcapng_export_and_tshark_validation(tmp_path) -> None:
    """Test 4: Export S10, S11, and S1AP TAU & Detach sequence to PCAPNG and validate with tshark."""
    pcapng_path = str(tmp_path / "tau_detach_4g.pcapng")
    writer = PcapNGWriter(pcapng_path)

    t_ms = 1000

    # 1. S10 GTPv2-C Context Request (MSG 130: New MME -> Old MME)
    ctx_req = build_gtpv2_msg(
        msg_type=MSG_CONTEXT_REQUEST,
        teid=1,
        seq=10,
        ies=[
            make_imsi_ie("001010123456789"),
            make_f_teid_ie(IFACE_S10_MME_GTP_C, 2, "127.0.0.21"),
        ],
    )
    frame1 = udp(socket.inet_aton("127.0.0.21"), socket.inet_aton("127.0.0.23"), 2123, 2123, ctx_req)
    writer.write_pkt(LINKTYPE_ETHERNET, frame1, ts_ms=t_ms)
    t_ms += 10

    # 2. S10 GTPv2-C Context Response (MSG 131: Old MME -> New MME)
    ctx_resp = build_gtpv2_msg(
        msg_type=MSG_CONTEXT_RESPONSE,
        teid=2,
        seq=10,
        ies=[
            make_cause_ie(CAUSE_REQUEST_ACCEPTED),
            make_imsi_ie("001010123456789"),
            make_f_teid_ie(IFACE_S10_MME_GTP_C, 1, "127.0.0.23"),
            make_f_teid_ie(IFACE_S11_SGW_GTP_C, 1001, "127.0.0.22"),
        ],
    )
    frame2 = udp(socket.inet_aton("127.0.0.23"), socket.inet_aton("127.0.0.21"), 2123, 2123, ctx_resp)
    writer.write_pkt(LINKTYPE_ETHERNET, frame2, ts_ms=t_ms)
    t_ms += 10

    # 3. S10 GTPv2-C Context Acknowledge (MSG 132: New MME -> Old MME)
    ctx_ack = build_gtpv2_msg(
        msg_type=MSG_CONTEXT_ACKNOWLEDGE,
        teid=1,
        seq=11,
        ies=[make_cause_ie(CAUSE_REQUEST_ACCEPTED)],
    )
    frame3 = udp(socket.inet_aton("127.0.0.21"), socket.inet_aton("127.0.0.23"), 2123, 2123, ctx_ack)
    writer.write_pkt(LINKTYPE_ETHERNET, frame3, ts_ms=t_ms)
    t_ms += 10

    # 4. S1AP UplinkNASTransport carrying TAU Request (eNB -> MME)
    tau_req = build_tracking_area_update_request(imsi="001010123456789", ksi=1, update_type=0)
    tau_req_wire = wrap_nas_security(
        plain_nas=tau_req,
        k_nas_int=b"\x11" * 16,
        k_nas_enc=b"\x22" * 16,
        count=5,
        bearer=0,
        direction=0,
        sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
        cipher_alg=0,
        integ_alg=1,
    )
    s1ap_tau_req = build_uplink_nas_transport(mme_ue_s1ap_id=2, enb_ue_s1ap_id=1, nas_pdu=tau_req_wire)
    frame4 = sctp(socket.inet_aton("127.0.0.20"), socket.inet_aton("127.0.0.21"), 36412, 36412, 18, s1ap_tau_req)
    writer.write_pkt(LINKTYPE_ETHERNET, frame4, ts_ms=t_ms)
    t_ms += 10

    # 5. S1AP DownlinkNASTransport carrying TAU Accept (MME -> eNB)
    tau_acc = build_tracking_area_update_accept(update_result=0)
    tau_acc_wire = wrap_nas_security(
        plain_nas=tau_acc,
        k_nas_int=b"\x11" * 16,
        k_nas_enc=b"\x22" * 16,
        count=5,
        bearer=0,
        direction=1,
        sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
        cipher_alg=0,
        integ_alg=1,
    )
    s1ap_tau_acc = build_downlink_nas_transport(mme_ue_s1ap_id=2, enb_ue_s1ap_id=1, nas_pdu=tau_acc_wire)
    frame5 = sctp(socket.inet_aton("127.0.0.21"), socket.inet_aton("127.0.0.20"), 36412, 36412, 18, s1ap_tau_acc)
    writer.write_pkt(LINKTYPE_ETHERNET, frame5, ts_ms=t_ms)
    t_ms += 10

    # 6. S1AP UplinkNASTransport carrying TAU Complete (eNB -> MME)
    tau_cmp = build_tracking_area_update_complete()
    tau_cmp_wire = wrap_nas_security(
        plain_nas=tau_cmp,
        k_nas_int=b"\x11" * 16,
        k_nas_enc=b"\x22" * 16,
        count=6,
        bearer=0,
        direction=0,
        sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
        cipher_alg=0,
        integ_alg=1,
    )
    s1ap_tau_cmp = build_uplink_nas_transport(mme_ue_s1ap_id=2, enb_ue_s1ap_id=1, nas_pdu=tau_cmp_wire)
    frame6 = sctp(socket.inet_aton("127.0.0.20"), socket.inet_aton("127.0.0.21"), 36412, 36412, 18, s1ap_tau_cmp)
    writer.write_pkt(LINKTYPE_ETHERNET, frame6, ts_ms=t_ms)
    t_ms += 10

    # 7. S1AP UplinkNASTransport carrying Detach Request MO (eNB -> MME)
    det_req = build_detach_request_mo(imsi="001010123456789", ksi=1, switch_off=0, detach_type=1)
    det_req_wire = wrap_nas_security(
        plain_nas=det_req,
        k_nas_int=b"\x11" * 16,
        k_nas_enc=b"\x22" * 16,
        count=7,
        bearer=0,
        direction=0,
        sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
        cipher_alg=0,
        integ_alg=1,
    )
    s1ap_det_req = build_uplink_nas_transport(mme_ue_s1ap_id=2, enb_ue_s1ap_id=1, nas_pdu=det_req_wire)
    frame7 = sctp(socket.inet_aton("127.0.0.20"), socket.inet_aton("127.0.0.21"), 36412, 36412, 18, s1ap_det_req)
    writer.write_pkt(LINKTYPE_ETHERNET, frame7, ts_ms=t_ms)
    t_ms += 10

    # 8. S11 GTPv2-C Delete Session Request (MME -> SGW)
    del_req = build_gtpv2_msg(
        msg_type=MSG_DELETE_SESSION_REQUEST,
        teid=1001,
        seq=12,
        ies=[make_cause_ie(CAUSE_REQUEST_ACCEPTED)],
    )
    frame8 = udp(socket.inet_aton("127.0.0.21"), socket.inet_aton("127.0.0.22"), 2123, 2123, del_req)
    writer.write_pkt(LINKTYPE_ETHERNET, frame8, ts_ms=t_ms)
    t_ms += 10

    # 9. S11 GTPv2-C Delete Session Response (SGW -> MME)
    del_resp = build_gtpv2_msg(
        msg_type=MSG_DELETE_SESSION_RESPONSE,
        teid=2,
        seq=12,
        ies=[make_cause_ie(CAUSE_REQUEST_ACCEPTED)],
    )
    frame9 = udp(socket.inet_aton("127.0.0.22"), socket.inet_aton("127.0.0.21"), 2123, 2123, del_resp)
    writer.write_pkt(LINKTYPE_ETHERNET, frame9, ts_ms=t_ms)
    t_ms += 10

    # 10. S1AP DownlinkNASTransport carrying Detach Accept (MME -> eNB)
    det_acc = build_detach_accept()
    det_acc_wire = wrap_nas_security(
        plain_nas=det_acc,
        k_nas_int=b"\x11" * 16,
        k_nas_enc=b"\x22" * 16,
        count=6,
        bearer=0,
        direction=1,
        sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED,
        cipher_alg=0,
        integ_alg=1,
    )
    s1ap_det_acc = build_downlink_nas_transport(mme_ue_s1ap_id=2, enb_ue_s1ap_id=1, nas_pdu=det_acc_wire)
    frame10 = sctp(socket.inet_aton("127.0.0.21"), socket.inet_aton("127.0.0.20"), 36412, 36412, 18, s1ap_det_acc)
    writer.write_pkt(LINKTYPE_ETHERNET, frame10, ts_ms=t_ms)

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

        # 3. Verify S10 Context Transfer GTPv2 messages
        s10_req = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "gtpv2.message_type == 130"], text=True
        )
        assert len(s10_req.strip()) > 0, "GTPv2 Context Request not recorded"

        s10_resp = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "gtpv2.message_type == 131"], text=True
        )
        assert len(s10_resp.strip()) > 0, "GTPv2 Context Response not recorded"

        s10_ack = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "gtpv2.message_type == 132"], text=True
        )
        assert len(s10_ack.strip()) > 0, "GTPv2 Context Acknowledge not recorded"

        # 4. Verify Delete Session messages (36, 37)
        del_sess = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "gtpv2.message_type == 36 || gtpv2.message_type == 37"], text=True
        )
        assert len(del_sess.strip()) > 0, "GTPv2 Delete Session not recorded"

        # 5. Verify NAS messages
        nas_tau = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "nas_eps.nas_msg_emm_type == 0x48 || nas_eps.nas_msg_emm_type == 0x49"], text=True
        )
        assert len(nas_tau.strip()) > 0, "NAS TAU Request/Accept not recorded"
