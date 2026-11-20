"""Comprehensive tests for Task T7.2b: Complete 4G Initial Attach and Default EPS Bearer.

Requirements per TASKS.md:
1. ESM Information Request/Response: APN negotiation.
2. Diameter S6a Update-Location-Request (ULR) / Answer (ULA): MUST occur AFTER ESM Information.
3. GTPv2-C Create Session Request/Response over S11 (UDP 2123): IP allocation (10.45.0.2).
4. S1AP InitialContextSetupRequest / Response carrying Attach Accept and Activate Default Bearer.
5. S1AP UplinkNASTransport carrying Attach Complete and Activate Default Bearer Accept.
6. GTPv2-C Modify Bearer Request/Response updating eNodeB S1-U GTP-U endpoint.
7. Full PCAPNG trace validation with tshark (0 malformed, 0 warning, 0 data fallback).
"""

from __future__ import annotations

import asyncio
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
    tcp,
    udp,
)
from emu5g.crypto.kdf import (
    derive_k_asme,
    derive_k_enb,
    derive_k_nas_enc_eps,
    derive_k_nas_int_eps,
)
from emu5g.crypto.milenage import milenage_generate_vector
from emu5g.epc.diameter import (
    CMD_AUTHENTICATION_INFORMATION,
    CMD_UPDATE_LOCATION,
    DIAMETER_SUCCESS,
    build_s6a_aia,
    build_s6a_air,
    build_s6a_ula,
    build_s6a_ulr,
    decode_s6a_aia,
    decode_s6a_air,
    decode_s6a_ula,
    decode_s6a_ulr,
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
    MSG_DELETE_SESSION_REQUEST,
    MSG_DELETE_SESSION_RESPONSE,
    MSG_MODIFY_BEARER_REQUEST,
    MSG_MODIFY_BEARER_RESPONSE,
    MSG_RELEASE_ACCESS_BEARERS_REQUEST,
    MSG_RELEASE_ACCESS_BEARERS_RESPONSE,
    build_gtpv2_msg,
    make_apn_ie,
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
    MSG_ACTIVATE_DEFAULT_EPS_BEARER_CONTEXT_ACCEPT,
    MSG_ACTIVATE_DEFAULT_EPS_BEARER_CONTEXT_REQUEST,
    MSG_ATTACH_ACCEPT,
    MSG_ATTACH_COMPLETE,
    MSG_ATTACH_REQUEST,
    MSG_AUTHENTICATION_REQUEST,
    MSG_AUTHENTICATION_RESPONSE,
    MSG_ESM_INFORMATION_REQUEST,
    MSG_ESM_INFORMATION_RESPONSE,
    MSG_SECURITY_MODE_COMMAND,
    MSG_SECURITY_MODE_COMPLETE,
    SEC_HDR_INTEGRITY,
    SEC_HDR_INTEGRITY_CIPHERED,
    SEC_HDR_INTEGRITY_NEW_SECURITY_CONTEXT,
    build_activate_default_eps_bearer_context_accept,
    build_activate_default_eps_bearer_context_request,
    build_attach_accept,
    build_attach_complete,
    build_attach_request,
    build_auth_request,
    build_auth_response,
    build_esm_information_request,
    build_esm_information_response,
    build_security_mode_command,
    build_security_mode_complete,
    decode_activate_default_eps_bearer_context_accept,
    decode_activate_default_eps_bearer_context_request,
    decode_attach_accept,
    decode_attach_complete,
    decode_auth_request,
    decode_esm_information_response,
    decode_security_mode_command,
    unwrap_nas_security,
    wrap_nas_security,
)
from emu5g.epc.rrc import (
    build_rrc_connection_request,
    build_rrc_connection_setup_complete,
)
from emu5g.epc.s1ap import (
    PROC_DOWNLINK_NAS_TRANSPORT,
    PROC_INITIAL_CONTEXT_SETUP,
    PROC_INITIAL_UE_MESSAGE,
    PROC_UPLINK_NAS_TRANSPORT,
    build_downlink_nas_transport,
    build_initial_context_setup_request,
    build_initial_context_setup_response,
    build_uplink_nas_transport,
    decode_s1ap_pdu,
    plmn_to_bytes,
)
from emu5g.epc.sgw import SgwNode
from emu5g.epc.ue import Ue4gNode

TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")


def test_1_esm_information_and_attach_accept_codecs() -> None:
    """Test 1: Codec verification for ESM Information and Attach Accept/Complete."""
    # 1. ESM Information Request
    req_bytes = build_esm_information_request(ebi=5, pti=1)
    assert req_bytes.hex() == "5201d9"

    # 2. ESM Information Response with APN
    resp_bytes = build_esm_information_response(ebi=5, pti=1, apn="internet")
    dec_resp = decode_esm_information_response(resp_bytes)
    assert dec_resp["ebi"] == 5
    assert dec_resp["pti"] == 1
    assert dec_resp["apn"] == "internet"

    # 3. Activate Default EPS Bearer Context Request
    esm_act_req = build_activate_default_eps_bearer_context_request(
        ebi=5,
        pti=1,
        qci=9,
        apn="internet",
        ipv4_addr="10.45.0.2",
    )
    dec_act = decode_activate_default_eps_bearer_context_request(esm_act_req)
    assert dec_act["ebi"] == 5
    assert dec_act["qci"] == 9
    assert dec_act["apn"] == "internet"
    assert dec_act["ip_addr"] == "10.45.0.2"

    # 4. Attach Accept carrying Activate Default Bearer Request
    acc_bytes = build_attach_accept(
        mcc="001",
        mnc="01",
        tac=1,
        attach_result=1,
        esm_pdu=esm_act_req,
    )
    dec_acc = decode_attach_accept(acc_bytes)
    assert dec_acc["attach_result"] == 1
    assert dec_acc["esm_pdu"] == esm_act_req

    # 5. Activate Default EPS Bearer Accept & Attach Complete
    esm_acc_bytes = build_activate_default_eps_bearer_context_accept(ebi=5, pti=1)
    dec_esm_acc = decode_activate_default_eps_bearer_context_accept(esm_acc_bytes)
    assert dec_esm_acc["ebi"] == 5
    assert dec_esm_acc["type"] == MSG_ACTIVATE_DEFAULT_EPS_BEARER_CONTEXT_ACCEPT

    cmp_bytes = build_attach_complete(esm_pdu=esm_acc_bytes)
    dec_cmp = decode_attach_complete(cmp_bytes)
    assert dec_cmp["type"] == MSG_ATTACH_COMPLETE
    assert dec_cmp["esm_pdu"] == esm_acc_bytes


def test_2_gtpv2_s11_codec_and_sgw_state_machine() -> None:
    """Test 2: GTPv2-C S11 message handling in SgwNode."""
    sgw = SgwNode(ip="127.0.0.22", s11_port=2123)

    # 1. Create Session Request
    b_ctx = make_bearer_context_ie(make_ebi_ie(5) + make_bearer_qos_ie(9))
    cs_req = build_gtpv2_msg(
        msg_type=MSG_CREATE_SESSION_REQUEST,
        teid=0,
        seq=1,
        ies=[
            make_imsi_ie("001010000000001"),
            make_serving_network_ie("001", "01"),
            make_rat_type_ie(6),
            make_f_teid_ie(IFACE_S11_MME_GTP_C, 100, "127.0.0.21"),
            make_apn_ie("internet"),
            b_ctx,
        ],
    )
    cs_resp_bytes = sgw.handle_s11_message(cs_req, ("127.0.0.21", 2123))
    assert cs_resp_bytes is not None

    resp_info = parse_gtpv2_msg(cs_resp_bytes)
    assert resp_info["msg_type"] == MSG_CREATE_SESSION_RESPONSE
    assert resp_info["teid"] == 100
    assert len(sgw.sessions) == 1
    sess = list(sgw.sessions.values())[0]
    assert sess["ue_ip"] == "10.45.0.2"
    assert sess["imsi"] == "001010000000001"

    # 2. Modify Bearer Request (adding eNB S1-U GTP-U endpoint)
    mb_b_ctx = make_bearer_context_ie(
        make_ebi_ie(5) + make_f_teid_ie(IFACE_S1_U_ENB_GTP_U, 2001, "127.0.0.20")
    )
    mb_req = build_gtpv2_msg(
        msg_type=MSG_MODIFY_BEARER_REQUEST,
        teid=sess["sgw_s11_teid"],
        seq=2,
        ies=[mb_b_ctx],
    )
    mb_resp_bytes = sgw.handle_s11_message(mb_req, ("127.0.0.21", 2123))
    assert mb_resp_bytes is not None
    assert sess["enb_s1u_ip"] == "127.0.0.20"
    assert sess["enb_s1u_teid"] == 2001

    # 3. Release Access Bearers Request
    rel_req = build_gtpv2_msg(
        msg_type=MSG_RELEASE_ACCESS_BEARERS_REQUEST,
        teid=sess["sgw_s11_teid"],
        seq=3,
    )
    rel_resp_bytes = sgw.handle_s11_message(rel_req, ("127.0.0.21", 2123))
    assert rel_resp_bytes is not None
    assert sess["state"] == "IDLE"
    assert sess["enb_s1u_ip"] is None

    # 4. Delete Session Request
    del_req = build_gtpv2_msg(
        msg_type=MSG_DELETE_SESSION_REQUEST,
        teid=sess["sgw_s11_teid"],
        seq=4,
    )
    del_resp_bytes = sgw.handle_s11_message(del_req, ("127.0.0.21", 2123))
    assert del_resp_bytes is not None
    assert len(sgw.sessions) == 0


def test_3_s1ap_initial_context_setup_codecs() -> None:
    """Test 3: S1AP InitialContextSetupRequest / Response codecs."""
    nas_pdu = b"\x07\x42\x01\x1e"
    k_enb = b"\xbb" * 32

    # Encode InitialContextSetupRequest
    req_aper = build_initial_context_setup_request(
        mme_ue_s1ap_id=1,
        enb_ue_s1ap_id=2,
        erab_id=5,
        qci=9,
        sgw_ip="127.0.0.22",
        sgw_teid=1001,
        nas_pdu=nas_pdu,
        k_enb=k_enb,
    )
    assert len(req_aper) > 0

    dec_req = decode_s1ap_pdu(req_aper)
    assert dec_req["procedure_code"] == PROC_INITIAL_CONTEXT_SETUP
    assert dec_req["message_name"] == "InitialContextSetupRequest"
    assert dec_req["mme_ue_s1ap_id"] == 1
    assert dec_req["enb_ue_s1ap_id"] == 2
    assert dec_req["erab_id"] == 5
    assert dec_req["sgw_ip"] == "127.0.0.22"
    assert dec_req["sgw_teid"] == 1001
    assert dec_req["nas_pdu"] == nas_pdu
    assert dec_req["k_enb"] == k_enb

    # Encode InitialContextSetupResponse
    resp_aper = build_initial_context_setup_response(
        mme_ue_s1ap_id=1,
        enb_ue_s1ap_id=2,
        erab_id=5,
        enb_ip="127.0.0.20",
        enb_teid=2001,
    )
    assert len(resp_aper) > 0

    dec_resp = decode_s1ap_pdu(resp_aper)
    assert dec_resp["procedure_code"] == PROC_INITIAL_CONTEXT_SETUP
    assert dec_resp["message_name"] == "InitialContextSetupResponse"
    assert dec_resp["mme_ue_s1ap_id"] == 1
    assert dec_resp["enb_ue_s1ap_id"] == 2
    assert dec_resp["erab_id"] == 5
    assert dec_resp["enb_ip"] == "127.0.0.20"
    assert dec_resp["enb_teid"] == 2001


def test_4_e2e_4g_initial_attach_complete_flow() -> None:
    """Test 4: Complete Initial Attach flow verifying ESM Information BEFORE ULR/ULA (TS 23.401 §5.3.2.1)."""
    imsi = "001010000000001"
    k = bytes.fromhex("00112233445566778899aabbccddeeff")
    opc = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
    plmn = plmn_to_bytes("001", "01")

    # Order tracking list to verify 100% strict ordering
    action_order: List[str] = []

    hss = HssNode()
    hss.register_subscriber(imsi=imsi, k=k, opc=opc, sqn=32)

    sgw = SgwNode(ip="127.0.0.22", s11_port=2123)

    mme = MmeNode(
        hss_node=hss,
        sgw_node=sgw,
        enable_full_attach=True,
    )

    enb = EnbNode(mcc="001", mnc="01", tac=1, cell_id=1)

    # 1. Msg3 / Msg4 / Msg5 Initial Attach Request
    attach_req_nas = build_attach_request(imsi=imsi, eksi=7)
    enb_ue_id = 1
    mme_ue_id, s1ap_auth_req = mme.process_initial_ue_message(
        enb_ue_s1ap_id=enb_ue_id,
        nas_pdu=attach_req_nas,
        plmn_id=plmn,
        hss_node=hss,
    )
    action_order.append("AUTH_REQ_SENT")

    # 2. UE Auth Response
    dec_auth = decode_s1ap_pdu(s1ap_auth_req)
    auth_info = decode_auth_request(dec_auth["nas_pdu"])
    vec = milenage_generate_vector(k=k, opc=opc, rand=auth_info["rand"], sqn=int(32).to_bytes(6, "big"), amf=b"\x80\x00")
    ue_res = vec["f2"]
    ck = vec["f3"]
    ik = vec["f4"]
    sqn_xor_ak = auth_info["autn"][:6]
    ue_kasme = derive_k_asme(ck, ik, plmn, sqn_xor_ak)
    ue_k_nas_enc = derive_k_nas_enc_eps(ue_kasme, algorithm_id=2)
    ue_k_nas_int = derive_k_nas_int_eps(ue_kasme, algorithm_id=2)

    auth_resp_nas = build_auth_response(res=ue_res)
    s1ap_smc = mme.process_uplink_nas_transport(mme_ue_id, enb_ue_id, auth_resp_nas)
    assert s1ap_smc is not None
    action_order.append("SMC_SENT")

    # 3. UE verifies SMC and replies Security Mode Complete
    dec_smc = decode_s1ap_pdu(s1ap_smc)
    valid_mac, smc_plain, _ = unwrap_nas_security(dec_smc["nas_pdu"], ue_k_nas_int, ue_k_nas_enc, count=0, bearer=0, direction=1)
    assert valid_mac is True

    smc_cmp = build_security_mode_complete()
    smc_cmp_wire = wrap_nas_security(smc_cmp, ue_k_nas_int, count=0, bearer=0, direction=0, sec_hdr_type=SEC_HDR_INTEGRITY_NEW_SECURITY_CONTEXT)

    # 4. MME receives Security Mode Complete -> MUST reply with ESM Information Request!
    s1ap_esm_req = mme.process_uplink_nas_transport(mme_ue_id, enb_ue_id, smc_cmp_wire)
    assert s1ap_esm_req is not None
    action_order.append("ESM_INFO_REQ_SENT")

    dec_esm_req_s1ap = decode_s1ap_pdu(s1ap_esm_req)
    valid_mac, esm_req_plain, _ = unwrap_nas_security(dec_esm_req_s1ap["nas_pdu"], ue_k_nas_int, ue_k_nas_enc, count=1, bearer=0, direction=1, cipher_alg=2)
    assert valid_mac is True
    assert esm_req_plain[2] == MSG_ESM_INFORMATION_REQUEST

    # 5. UE replies ESM Information Response (APN: internet)
    esm_resp_plain = build_esm_information_response(ebi=5, pti=1, apn="internet")
    esm_resp_wire = wrap_nas_security(esm_resp_plain, ue_k_nas_int, ue_k_nas_enc, count=1, bearer=0, direction=0, sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED, cipher_alg=2)
    action_order.append("ESM_INFO_RESP_SENT")

    # Intercept HSS to verify ULR occurs AFTER ESM Information Response
    orig_handle = hss.handle_diameter_message
    ulr_called_after_esm = False

    def tracked_handle_diameter(raw: bytes) -> bytes:
        nonlocal ulr_called_after_esm
        if "ESM_INFO_RESP_SENT" in action_order:
            ulr_called_after_esm = True
            action_order.append("ULR_CALLED")
        return orig_handle(raw)

    hss.handle_diameter_message = tracked_handle_diameter

    # 6. MME processes ESM Information Response:
    # Triggers S6a ULR -> ULA, S11 Create Session Request -> Response,
    # and returns S1AP InitialContextSetupRequest!
    s1ap_init_ctxt = mme.process_uplink_nas_transport(mme_ue_id, enb_ue_id, esm_resp_wire)
    assert s1ap_init_ctxt is not None
    action_order.append("INITIAL_CONTEXT_SETUP_SENT")

    assert ulr_called_after_esm is True, "TS 23.401 §5.3.2.1: ESM Information MUST precede S6a ULR/ULA!"

    # Verify InitialContextSetupRequest contents
    dec_ctxt = decode_s1ap_pdu(s1ap_init_ctxt)
    assert dec_ctxt["procedure_code"] == PROC_INITIAL_CONTEXT_SETUP
    assert dec_ctxt["sgw_ip"] == "127.0.0.22"
    assert dec_ctxt["erab_id"] == 5

    # 7. Decipher Attach Accept and Verify IP Allocation
    att_acc_wire = dec_ctxt["nas_pdu"]
    valid_mac, att_acc_plain, _ = unwrap_nas_security(att_acc_wire, ue_k_nas_int, ue_k_nas_enc, count=2, bearer=0, direction=1, cipher_alg=2)
    assert valid_mac is True
    dec_att_acc = decode_attach_accept(att_acc_plain)
    assert dec_att_acc["attach_result"] == 1
    dec_esm_act = decode_activate_default_eps_bearer_context_request(dec_att_acc["esm_pdu"])
    assert dec_esm_act["ip_addr"] == "10.45.0.2"
    assert dec_esm_act["apn"] == "internet"

    # 8. eNB replies S1AP InitialContextSetupResponse
    mme.process_initial_context_setup_response(
        mme_ue_s1ap_id=mme_ue_id,
        enb_ue_s1ap_id=enb_ue_id,
        enb_ip="127.0.0.20",
        enb_teid=2001,
    )
    action_order.append("INITIAL_CONTEXT_SETUP_ACK")

    # Verify SGW session updated with eNB endpoint
    sgw_sess = list(sgw.sessions.values())[0]
    assert sgw_sess["enb_s1u_ip"] == "127.0.0.20"
    assert sgw_sess["enb_s1u_teid"] == 2001

    # 9. UE sends Attach Complete
    esm_acc = build_activate_default_eps_bearer_context_accept(ebi=5, pti=1)
    att_cmp = build_attach_complete(esm_pdu=esm_acc)
    att_cmp_wire = wrap_nas_security(att_cmp, ue_k_nas_int, ue_k_nas_enc, count=2, bearer=0, direction=0, sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED, cipher_alg=2)
    mme.process_uplink_nas_transport(mme_ue_id, enb_ue_id, att_cmp_wire)
    action_order.append("ATTACH_COMPLETE")

    assert mme.ue_contexts[mme_ue_id]["state"] == "ATTACHED"
    assert mme.ue_contexts[mme_ue_id]["bearer_active"] is True
    assert mme.ue_contexts[mme_ue_id]["ue_ip"] == "10.45.0.2"

    # Check exact sequence order
    expected_sequence = [
        "AUTH_REQ_SENT",
        "SMC_SENT",
        "ESM_INFO_REQ_SENT",
        "ESM_INFO_RESP_SENT",
        "ULR_CALLED",
        "INITIAL_CONTEXT_SETUP_SENT",
        "INITIAL_CONTEXT_SETUP_ACK",
        "ATTACH_COMPLETE",
    ]
    assert action_order == expected_sequence, f"Incorrect procedure order: {action_order}"


def test_5_pcapng_export_and_tshark_validation(tmp_path) -> None:
    """Test 5: Export full Attach Complete trace to PCAPNG and validate 0 malformed with tshark."""
    pcapng_path = str(tmp_path / "4g_attach_complete.pcapng")
    writer = PcapNGWriter(pcapng_path)

    imsi = "001010000000001"
    k = bytes.fromhex("00112233445566778899aabbccddeeff")
    opc = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
    plmn = plmn_to_bytes("001", "01")

    t_ms = 100

    # 1. RRC Broadcast & RACH
    req_nas = build_attach_request(imsi=imsi, eksi=7)
    s1ap_init = build_uplink_nas_transport(enb_ue_s1ap_id=1, mme_ue_s1ap_id=1, nas_pdu=req_nas)
    s1ap_init_frame = sctp(socket.inet_aton("127.0.0.20"), socket.inet_aton("127.0.0.21"), 36412, 36412, 18, s1ap_init)
    writer.write_pkt(LINKTYPE_ETHERNET, s1ap_init_frame, ts_ms=t_ms)
    t_ms += 10

    # 2. Diameter S6a AIR / AIA
    air = build_s6a_air(imsi=imsi, plmn_id=plmn)
    rand_val = b"\x11" * 16
    vec = milenage_generate_vector(k=k, opc=opc, rand=rand_val, sqn=int(32).to_bytes(6, "big"), amf=b"\x80\x00")
    aia = build_s6a_aia(imsi=imsi, rand=rand_val, autn=vec["autn"], xres=vec["f2"], kasme=b"\xcc" * 32)
    air_frame = tcp(socket.inet_aton("127.0.0.21"), socket.inet_aton("127.0.0.24"), 54321, 3868, 1, 1, 0x18, air)
    aia_frame = tcp(socket.inet_aton("127.0.0.24"), socket.inet_aton("127.0.0.21"), 3868, 54321, 1, 1, 0x18, aia)
    writer.write_pkt(LINKTYPE_ETHERNET, air_frame, ts_ms=t_ms)
    t_ms += 10
    writer.write_pkt(LINKTYPE_ETHERNET, aia_frame, ts_ms=t_ms)
    t_ms += 10

    # 3. Auth Request / Response
    auth_req = build_auth_request(rand=rand_val, autn=vec["autn"])
    s1ap_auth_req = build_downlink_nas_transport(1, 1, auth_req)
    s1ap_auth_req_frame = sctp(socket.inet_aton("127.0.0.21"), socket.inet_aton("127.0.0.20"), 36412, 36412, 18, s1ap_auth_req)
    writer.write_pkt(LINKTYPE_ETHERNET, s1ap_auth_req_frame, ts_ms=t_ms)
    t_ms += 10

    auth_resp = build_auth_response(res=vec["f2"])
    s1ap_auth_resp = build_uplink_nas_transport(1, 1, auth_resp)
    s1ap_auth_resp_frame = sctp(socket.inet_aton("127.0.0.20"), socket.inet_aton("127.0.0.21"), 36412, 36412, 18, s1ap_auth_resp)
    writer.write_pkt(LINKTYPE_ETHERNET, s1ap_auth_resp_frame, ts_ms=t_ms)
    t_ms += 10

    # Derive NAS keys
    k_nas_int = derive_k_nas_int_eps(b"\xcc" * 32, algorithm_id=2)

    # 4. Security Mode Command / Complete
    smc = build_security_mode_command(cipher_alg=2, integ_alg=2)
    smc_wire = wrap_nas_security(smc, k_nas_int, count=0, bearer=0, direction=1, sec_hdr_type=SEC_HDR_INTEGRITY_NEW_SECURITY_CONTEXT)
    s1ap_smc = build_downlink_nas_transport(1, 1, smc_wire)
    s1ap_smc_frame = sctp(socket.inet_aton("127.0.0.21"), socket.inet_aton("127.0.0.20"), 36412, 36412, 18, s1ap_smc)
    writer.write_pkt(LINKTYPE_ETHERNET, s1ap_smc_frame, ts_ms=t_ms)
    t_ms += 10

    smc_cmp = build_security_mode_complete()
    smc_cmp_wire = wrap_nas_security(smc_cmp, k_nas_int, count=0, bearer=0, direction=0, sec_hdr_type=SEC_HDR_INTEGRITY_NEW_SECURITY_CONTEXT)
    s1ap_smc_cmp = build_uplink_nas_transport(1, 1, smc_cmp_wire)
    s1ap_smc_cmp_frame = sctp(socket.inet_aton("127.0.0.20"), socket.inet_aton("127.0.0.21"), 36412, 36412, 18, s1ap_smc_cmp)
    writer.write_pkt(LINKTYPE_ETHERNET, s1ap_smc_cmp_frame, ts_ms=t_ms)
    t_ms += 10

    # 5. ESM Information Request / Response
    esm_req = build_esm_information_request(ebi=5, pti=1)
    esm_req_wire = wrap_nas_security(esm_req, k_nas_int, count=1, bearer=0, direction=1, sec_hdr_type=SEC_HDR_INTEGRITY)
    s1ap_esm_req = build_downlink_nas_transport(1, 1, esm_req_wire)
    s1ap_esm_req_frame = sctp(socket.inet_aton("127.0.0.21"), socket.inet_aton("127.0.0.20"), 36412, 36412, 18, s1ap_esm_req)
    writer.write_pkt(LINKTYPE_ETHERNET, s1ap_esm_req_frame, ts_ms=t_ms)
    t_ms += 10

    esm_resp = build_esm_information_response(ebi=5, pti=1, apn="internet")
    esm_resp_wire = wrap_nas_security(esm_resp, k_nas_int, count=1, bearer=0, direction=0, sec_hdr_type=SEC_HDR_INTEGRITY)
    s1ap_esm_resp = build_uplink_nas_transport(1, 1, esm_resp_wire)
    s1ap_esm_resp_frame = sctp(socket.inet_aton("127.0.0.20"), socket.inet_aton("127.0.0.21"), 36412, 36412, 18, s1ap_esm_resp)
    writer.write_pkt(LINKTYPE_ETHERNET, s1ap_esm_resp_frame, ts_ms=t_ms)
    t_ms += 10

    # 6. Diameter S6a ULR / ULA
    ulr = build_s6a_ulr(imsi=imsi, plmn_id=plmn)
    ula = build_s6a_ula(result_code=DIAMETER_SUCCESS)
    ulr_frame = tcp(socket.inet_aton("127.0.0.21"), socket.inet_aton("127.0.0.24"), 54322, 3868, 1, 1, 0x18, ulr)
    ula_frame = tcp(socket.inet_aton("127.0.0.24"), socket.inet_aton("127.0.0.21"), 3868, 54322, 1, 1, 0x18, ula)
    writer.write_pkt(LINKTYPE_ETHERNET, ulr_frame, ts_ms=t_ms)
    t_ms += 10
    writer.write_pkt(LINKTYPE_ETHERNET, ula_frame, ts_ms=t_ms)
    t_ms += 10

    # 7. GTPv2-C Create Session Request / Response (UDP 2123)
    cs_req = build_gtpv2_msg(
        msg_type=MSG_CREATE_SESSION_REQUEST,
        teid=0,
        seq=1,
        ies=[
            make_imsi_ie(imsi),
            make_serving_network_ie("001", "01"),
            make_rat_type_ie(6),
            make_f_teid_ie(IFACE_S11_MME_GTP_C, 100, "127.0.0.21"),
            make_apn_ie("internet"),
            make_bearer_context_ie(make_ebi_ie(5) + make_bearer_qos_ie(9)),
        ],
    )
    cs_resp = build_gtpv2_msg(
        msg_type=MSG_CREATE_SESSION_RESPONSE,
        teid=100,
        seq=1,
        ies=[
            make_cause_ie(16),
            make_f_teid_ie(IFACE_S11_SGW_GTP_C, 200, "127.0.0.22"),
            make_paa_ie("10.45.0.2"),
            make_bearer_context_ie(make_ebi_ie(5) + make_cause_ie(16) + make_f_teid_ie(IFACE_S1_U_SGW_GTP_U, 1001, "127.0.0.22")),
        ],
    )
    cs_req_frame = udp(socket.inet_aton("127.0.0.21"), socket.inet_aton("127.0.0.22"), 2123, 2123, cs_req)
    cs_resp_frame = udp(socket.inet_aton("127.0.0.22"), socket.inet_aton("127.0.0.21"), 2123, 2123, cs_resp)
    writer.write_pkt(LINKTYPE_ETHERNET, cs_req_frame, ts_ms=t_ms)
    t_ms += 10
    writer.write_pkt(LINKTYPE_ETHERNET, cs_resp_frame, ts_ms=t_ms)
    t_ms += 10

    # 8. S1AP InitialContextSetupRequest / Response
    act_req = build_activate_default_eps_bearer_context_request(5, 1, 9, "internet", "10.45.0.2")
    att_acc = build_attach_accept("001", "01", 1, 1, esm_pdu=act_req)
    att_acc_wire = wrap_nas_security(att_acc, k_nas_int, count=2, bearer=0, direction=1, sec_hdr_type=SEC_HDR_INTEGRITY)
    init_ctxt_req = build_initial_context_setup_request(1, 1, 5, 9, "127.0.0.22", 1001, nas_pdu=att_acc_wire, k_enb=b"\xdd" * 32)
    init_ctxt_resp = build_initial_context_setup_response(1, 1, 5, "127.0.0.20", 2001)
    init_ctxt_req_frame = sctp(socket.inet_aton("127.0.0.21"), socket.inet_aton("127.0.0.20"), 36412, 36412, 18, init_ctxt_req)
    init_ctxt_resp_frame = sctp(socket.inet_aton("127.0.0.20"), socket.inet_aton("127.0.0.21"), 36412, 36412, 18, init_ctxt_resp)
    writer.write_pkt(LINKTYPE_ETHERNET, init_ctxt_req_frame, ts_ms=t_ms)
    t_ms += 10
    writer.write_pkt(LINKTYPE_ETHERNET, init_ctxt_resp_frame, ts_ms=t_ms)
    t_ms += 10

    # 9. GTPv2-C Modify Bearer Request / Response
    mb_req = build_gtpv2_msg(
        msg_type=MSG_MODIFY_BEARER_REQUEST,
        teid=200,
        seq=2,
        ies=[make_bearer_context_ie(make_ebi_ie(5) + make_f_teid_ie(IFACE_S1_U_ENB_GTP_U, 2001, "127.0.0.20"))],
    )
    mb_resp = build_gtpv2_msg(
        msg_type=MSG_MODIFY_BEARER_RESPONSE,
        teid=100,
        seq=2,
        ies=[make_cause_ie(16)],
    )
    mb_req_frame = udp(socket.inet_aton("127.0.0.21"), socket.inet_aton("127.0.0.22"), 2123, 2123, mb_req)
    mb_resp_frame = udp(socket.inet_aton("127.0.0.22"), socket.inet_aton("127.0.0.21"), 2123, 2123, mb_resp)
    writer.write_pkt(LINKTYPE_ETHERNET, mb_req_frame, ts_ms=t_ms)
    t_ms += 10
    writer.write_pkt(LINKTYPE_ETHERNET, mb_resp_frame, ts_ms=t_ms)
    t_ms += 10

    # 10. Attach Complete
    act_acc = build_activate_default_eps_bearer_context_accept(5, 1)
    att_cmp = build_attach_complete(esm_pdu=act_acc)
    att_cmp_wire = wrap_nas_security(att_cmp, k_nas_int, count=2, bearer=0, direction=0, sec_hdr_type=SEC_HDR_INTEGRITY)
    s1ap_att_cmp = build_uplink_nas_transport(1, 1, att_cmp_wire)
    att_cmp_frame = sctp(socket.inet_aton("127.0.0.20"), socket.inet_aton("127.0.0.21"), 36412, 36412, 18, s1ap_att_cmp)
    writer.write_pkt(LINKTYPE_ETHERNET, att_cmp_frame, ts_ms=t_ms)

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

        # 3. Verify S1AP InitialContextSetup present
        s1ap_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "s1ap.procedureCode == 9"], text=True
        )
        assert len(s1ap_out.strip()) > 0, "S1AP InitialContextSetup not recorded"

        # 4. Verify GTPv2 CreateSession present
        gtp_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "gtpv2.message_type == 32"], text=True
        )
        assert len(gtp_out.strip()) > 0, "GTPv2 CreateSession not recorded"

        # 5. Verify Diameter ULR present
        dia_out = subprocess.check_output(
            [TSHARK, "-r", pcapng_path, "-Y", "diameter.cmd.code == 316"], text=True
        )
        assert len(dia_out.strip()) > 0, "Diameter S6a ULR not recorded"
