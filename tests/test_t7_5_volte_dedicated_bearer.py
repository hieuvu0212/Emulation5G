"""Test suite for Task T7.5: 4G VoLTE IMS Service & Dedicated Bearer QCI 1 (L6).

Covers:
1. SIP RFC 3261 codecs & IMS-AKA registration (REGISTER -> 401 Unauthorized -> REGISTER -> 200 OK).
2. Diameter Rx (TS 29.214) & Gx (TS 29.212) codecs for VoLTE QoS authorization.
3. GTPv2-C Create Bearer Request/Response and Delete Bearer Request/Response over S11.
4. S1AP (TS 36.413) E-RABSetup and E-RABRelease codecs with LTE RRC dedicated radio bearer.
5. End-to-end VoLTE call setup and teardown sequence matching TS 23.401 §5.4.1 / TS 23.228.
6. Full PCAPNG trace export and tshark validation (0 malformed, 0 warning).
"""

import os
import subprocess
import pytest

from emu5g.collector.pcapng import LINKTYPE_ETHERNET, LINKTYPE_WIRESHARK_UPPER_PDU, PcapNGWriter, exported_pdu
from emu5g.epc.diameter import (
    APP_GX,
    APP_RX,
    CMD_AA,
    CMD_RE_AUTH,
    DIAMETER_SUCCESS,
    build_gx_raa,
    build_gx_rar,
    build_rx_aaa,
    build_rx_aar,
    decode_gx_rar,
    decode_rx_aar,
)
from emu5g.epc.gtpv2 import (
    CAUSE_REQUEST_ACCEPTED,
    MSG_CREATE_BEARER_REQUEST,
    MSG_CREATE_BEARER_RESPONSE,
    MSG_DELETE_BEARER_REQUEST,
    MSG_DELETE_BEARER_RESPONSE,
    build_create_bearer_request,
    build_create_bearer_response,
    build_delete_bearer_request,
    build_delete_bearer_response,
    decode_create_bearer_request,
    decode_create_bearer_response,
)
from emu5g.epc.hss import HssNode
from emu5g.epc.mme import MmeNode
from emu5g.epc.nas import (
    build_activate_dedicated_eps_bearer_context_accept,
    build_activate_dedicated_eps_bearer_context_request,
    build_dl_nas_transport,
    decode_activate_dedicated_eps_bearer_context_accept,
    decode_activate_dedicated_eps_bearer_context_request,
)
from emu5g.epc.rrc import build_rrc_connection_reconfiguration_dedicated_bearer
from emu5g.epc.s1ap import (
    PROC_E_RAB_RELEASE,
    PROC_E_RAB_SETUP,
    build_e_rab_release_command,
    build_e_rab_release_response,
    build_e_rab_setup_request,
    build_e_rab_setup_response,
    decode_s1ap_pdu,
)
from emu5g.epc.sgw import SgwNode
from emu5g.epc.sip import (
    build_sip_180_ringing,
    build_sip_183_session_progress,
    build_sip_200_ok,
    build_sip_401_unauthorized,
    build_sip_ack,
    build_sip_bye,
    build_sip_invite,
    build_sip_prack,
    build_sip_register,
    build_sip_update,
    decode_sip_msg,
)

TSHARK_PATH = r"D:\Tools\Wireshark\tshark.exe"


def test_1_sip_codecs_and_ims_aka_registration() -> None:
    """Test 1: RFC 3261 SIP codecs for IMS-AKA registration flow."""
    user = "001010000000001"
    domain = "ims.mnc001.mcc001.3gppnetwork.org"

    # 1. REGISTER without auth
    reg1 = build_sip_register(user_uri=user, domain=domain, call_id="reg-01@10.45.0.2", cseq=1)
    dec_reg1 = decode_sip_msg(reg1)
    assert not dec_reg1["is_response"]
    assert dec_reg1["method"] == "REGISTER"
    assert dec_reg1["cseq_num"] == 1
    assert "authorization" not in dec_reg1["headers"]

    # 2. 401 Unauthorized with IMS-AKA challenge
    resp_401 = build_sip_401_unauthorized(
        via=dec_reg1["via"],
        from_hdr=dec_reg1["from"],
        to_hdr=dec_reg1["to"],
        call_id=dec_reg1["call_id"],
        cseq=1,
        realm=domain,
        nonce="11223344556677889900aabbccddeeff",
    )
    dec_401 = decode_sip_msg(resp_401)
    assert dec_401["is_response"]
    assert dec_401["status_code"] == 401
    assert "www-authenticate" in dec_401["headers"]
    assert "AKAv1-MD5" in dec_401["headers"]["www-authenticate"]

    # 3. REGISTER with Authorization header
    auth_hdr = (
        f'Digest username="{user}@{domain}", realm="{domain}", '
        f'nonce="11223344556677889900aabbccddeeff", uri="sip:{domain}", '
        f'response="6629fae49393a05397450978507c4ef1"'
    )
    reg2 = build_sip_register(
        user_uri=user,
        domain=domain,
        call_id=dec_reg1["call_id"],
        cseq=2,
        auth_header=auth_hdr,
    )
    dec_reg2 = decode_sip_msg(reg2)
    assert dec_reg2["cseq_num"] == 2
    assert "authorization" in dec_reg2["headers"]
    assert "response=" in dec_reg2["headers"]["authorization"]

    # 4. 200 OK (Registration success)
    resp_200 = build_sip_200_ok(
        via=dec_reg2["via"],
        from_hdr=dec_reg2["from"],
        to_hdr=dec_reg2["to"],
        call_id=dec_reg2["call_id"],
        cseq_str="2 REGISTER",
        to_tag="pcscf01",
        contact=dec_reg2["contact"],
    )
    dec_200 = decode_sip_msg(resp_200)
    assert dec_200["is_response"]
    assert dec_200["status_code"] == 200
    assert dec_200["cseq_method"] == "REGISTER"


def test_2_diameter_rx_and_gx_codecs_for_qos() -> None:
    """Test 2: Diameter Rx & Gx codecs for VoLTE audio session authorization and rule installation."""
    session_id = "pcscf.ims.mnc001.mcc001.3gppnetwork.org;1700000000;1"

    # 1. Diameter Rx AAR (P-CSCF -> PCRF)
    aar = build_rx_aar(
        session_id=session_id,
        media_type=0,  # Audio
        bandwidth_kbps=64,
        hbid=10,
        eeid=20,
    )
    dec_aar = decode_rx_aar(aar)
    assert dec_aar["command_code"] == CMD_AA
    assert dec_aar["is_request"] is True
    assert dec_aar["session_id"] == session_id
    assert dec_aar["media_type"] == 0
    assert dec_aar["bandwidth_dl"] == 64000
    assert dec_aar["bandwidth_ul"] == 64000

    # 2. Diameter Rx AAA (PCRF -> P-CSCF)
    aaa = build_rx_aaa(session_id=session_id, result_code=DIAMETER_SUCCESS, hbid=10, eeid=20)
    assert len(aaa) > 20

    # 3. Diameter Gx RAR (PCRF -> PGW)
    rar = build_gx_rar(
        session_id="pgw.epc.mnc001.mcc001.3gppnetwork.org;999;1",
        qci=1,
        rule_name="volte-voice",
        hbid=11,
        eeid=21,
    )
    dec_rar = decode_gx_rar(rar)
    assert dec_rar["command_code"] == CMD_RE_AUTH
    assert dec_rar["is_request"] is True
    assert dec_rar["rule_name"] == "volte-voice"
    assert dec_rar["qci"] == 1

    # 4. Diameter Gx RAA (PGW -> PCRF)
    raa = build_gx_raa(
        session_id="pgw.epc.mnc001.mcc001.3gppnetwork.org;999;1",
        result_code=DIAMETER_SUCCESS,
        hbid=11,
        eeid=21,
    )
    assert len(raa) > 20


def test_3_gtpv2_create_bearer_and_s11_interaction() -> None:
    """Test 3: GTPv2 Create Bearer Request/Response and Delete Bearer codecs on S11."""
    # 1. Create Bearer Request
    cb_req = build_create_bearer_request(
        mme_s11_teid=10,
        seq=50,
        ebi=6,
        qci=1,
        sgw_s1u_ip="127.0.0.22",
        sgw_s1u_teid=1002,
        charging_id=9876,
        linked_ebi=5,
    )
    dec_req = decode_create_bearer_request(cb_req)
    assert dec_req["msg_type"] == MSG_CREATE_BEARER_REQUEST
    assert dec_req["teid"] == 10
    assert dec_req["seq"] == 50
    assert dec_req["ebi"] == 6
    assert dec_req["qci"] == 1
    assert dec_req["sgw_s1u_ip"] == "127.0.0.22"
    assert dec_req["sgw_s1u_teid"] == 1002
    assert dec_req["charging_id"] == 9876
    assert dec_req["linked_ebi"] == 5

    # 2. Create Bearer Response
    cb_res = build_create_bearer_response(
        sgw_s11_teid=100,
        seq=50,
        ebi=6,
        enb_s1u_ip="127.0.0.20",
        enb_s1u_teid=2002,
        cause=CAUSE_REQUEST_ACCEPTED,
    )
    dec_res = decode_create_bearer_response(cb_res)
    assert dec_res["msg_type"] == MSG_CREATE_BEARER_RESPONSE
    assert dec_res["teid"] == 100
    assert dec_res["seq"] == 50
    assert dec_res["ebi"] == 6
    assert dec_res["cause"] == CAUSE_REQUEST_ACCEPTED
    assert dec_res["enb_s1u_ip"] == "127.0.0.20"
    assert dec_res["enb_s1u_teid"] == 2002

    # 3. Delete Bearer Request & Response
    db_req = build_delete_bearer_request(mme_s11_teid=10, seq=51, ebi=6)
    assert len(db_req) > 8

    db_res = build_delete_bearer_response(sgw_s11_teid=100, seq=51, ebi=6)
    assert len(db_res) > 8


def test_4_s1ap_and_rrc_dedicated_bearer_qci1_setup_and_release() -> None:
    """Test 4: S1AP E-RABSetup and E-RABRelease with LTE RRC dedicated bearer reconfiguration."""
    # 1. ESM Activate Dedicated EPS Bearer Context Request
    esm_req = build_activate_dedicated_eps_bearer_context_request(ebi=6, pti=1, linked_ebi=5, qci=1)
    dec_esm = decode_activate_dedicated_eps_bearer_context_request(esm_req)
    assert dec_esm["ebi"] == 6
    assert dec_esm["linked_ebi"] == 5
    assert dec_esm["qci"] == 1

    # 2. S1AP E-RABSetupRequest
    s1_req = build_e_rab_setup_request(
        mme_ue_s1ap_id=10,
        enb_ue_s1ap_id=1,
        erab_id=6,
        qci=1,
        sgw_ip="127.0.0.22",
        sgw_teid=1002,
        nas_pdu=build_dl_nas_transport(esm_req),
    )
    dec_s1_req = decode_s1ap_pdu(s1_req)
    assert dec_s1_req["procedure_code"] == PROC_E_RAB_SETUP
    assert dec_s1_req["mme_ue_s1ap_id"] == 10
    assert dec_s1_req["enb_ue_s1ap_id"] == 1
    assert dec_s1_req["erab_id"] == 6
    assert dec_s1_req["qci"] == 1
    assert dec_s1_req["sgw_ip"] == "127.0.0.22"
    assert dec_s1_req["sgw_teid"] == 1002
    assert dec_s1_req["nas_pdu"] is not None

    # 3. RRCConnectionReconfiguration adding DRB 2 for QCI 1
    rrc_reconf = build_rrc_connection_reconfiguration_dedicated_bearer(drb_id=2, eps_bearer_id=6, qci=1)
    assert len(rrc_reconf) > 0

    # 4. ESM Activate Dedicated EPS Bearer Context Accept
    esm_acc = build_activate_dedicated_eps_bearer_context_accept(ebi=6, pti=1)
    dec_esm_acc = decode_activate_dedicated_eps_bearer_context_accept(esm_acc)
    assert dec_esm_acc["ebi"] == 6

    # 5. S1AP E-RABSetupResponse
    s1_res = build_e_rab_setup_response(
        mme_ue_s1ap_id=10,
        enb_ue_s1ap_id=1,
        erab_id=6,
        enb_ip="127.0.0.20",
        enb_teid=2002,
    )
    dec_s1_res = decode_s1ap_pdu(s1_res)
    assert dec_s1_res["procedure_code"] == PROC_E_RAB_SETUP
    assert dec_s1_res["mme_ue_s1ap_id"] == 10
    assert dec_s1_res["enb_ue_s1ap_id"] == 1
    assert dec_s1_res["erab_id"] == 6
    assert dec_s1_res["enb_ip"] == "127.0.0.20"
    assert dec_s1_res["enb_teid"] == 2002

    # 6. S1AP E-RABReleaseCommand
    s1_rel_cmd = build_e_rab_release_command(mme_ue_s1ap_id=10, enb_ue_s1ap_id=1, erab_id=6)
    dec_cmd = decode_s1ap_pdu(s1_rel_cmd)
    assert dec_cmd["procedure_code"] == PROC_E_RAB_RELEASE
    assert dec_cmd["erab_id"] == 6
    assert dec_cmd["cause_value"] == "user-inactivity"

    # 7. S1AP E-RABReleaseResponse
    s1_rel_res = build_e_rab_release_response(mme_ue_s1ap_id=10, enb_ue_s1ap_id=1, erab_id=6)
    dec_rel_res = decode_s1ap_pdu(s1_rel_res)
    assert dec_rel_res["procedure_code"] == PROC_E_RAB_RELEASE
    assert dec_rel_res["erab_id"] == 6


def test_5_e2e_volte_call_setup_and_teardown_flow() -> None:
    """Test 5: Full E2E VoLTE call establishment and release sequence."""
    imsi = "001010000000001"
    hss = HssNode()
    sgw = SgwNode(ip="127.0.0.22", s11_port=2123)
    mme = MmeNode(mme_id=1, hss_node=hss, sgw_node=sgw, enable_full_attach=True)

    mme_ue_id = mme.allocate_ue_context(enb_ue_s1ap_id=1)
    ctx = mme.ue_contexts[mme_ue_id]
    ctx["imsi"] = imsi
    ctx["state"] = "ATTACHED"
    ctx["sgw_s11_teid"] = 100
    ctx["enb_s1u_ip"] = "127.0.0.20"
    ctx["enb_s1u_teid"] = 2001
    ctx["bearers"] = {5: {"ebi": 5, "qci": 9, "state": "ACTIVE"}}

    # Phase 1: IMS Registration
    reg1 = build_sip_register(user_uri=imsi, cseq=1)
    resp_401 = build_sip_401_unauthorized(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-reg01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=tag01",
        to_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>",
        call_id="reg-001@10.45.0.2",
        cseq=1,
    )
    reg2 = build_sip_register(user_uri=imsi, cseq=2, auth_header='Digest response="6629fae49393a05397450978507c4ef1"')
    resp_200_reg = build_sip_200_ok(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-reg02",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=tag01",
        to_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=pcscf01",
        call_id="reg-001@10.45.0.2",
        cseq_str="2 REGISTER",
    )

    # Phase 2: Call Setup initiation
    invite = build_sip_invite(calling_user=imsi, called_user="001010000000002", cseq=101)
    rx_aar = build_rx_aar(session_id="pcscf;1", bandwidth_kbps=64)
    rx_aaa = build_rx_aaa(session_id="pcscf;1")
    gx_rar = build_gx_rar(session_id="pgw;1", qci=1)
    gx_raa = build_gx_raa(session_id="pgw;1")

    # Phase 3: Dedicated Bearer Establishment (QCI 1)
    s1_erab_req = mme.handle_create_bearer_request(
        mme_ue_s1ap_id=mme_ue_id,
        enb_ue_s1ap_id=1,
        ebi=6,
        qci=1,
        sgw_ip="127.0.0.22",
        sgw_teid=1002,
    )
    assert ctx["bearers"][6]["state"] == "SETUP_PENDING"

    rrc_reconf = build_rrc_connection_reconfiguration_dedicated_bearer(drb_id=2, eps_bearer_id=6, qci=1)
    assert len(rrc_reconf) > 0

    s1_erab_res = build_e_rab_setup_response(
        mme_ue_s1ap_id=mme_ue_id,
        enb_ue_s1ap_id=1,
        erab_id=6,
        enb_ip="127.0.0.20",
        enb_teid=2002,
    )
    cb_res = mme.handle_e_rab_setup_response(
        mme_ue_s1ap_id=mme_ue_id,
        erab_id=6,
        enb_ip="127.0.0.20",
        enb_teid=2002,
    )
    assert ctx["bearers"][6]["state"] == "ACTIVE"
    assert ctx["bearers"][6]["enb_s1u_teid"] == 2002

    # Phase 4: SIP Call Completion
    sip_183 = build_sip_183_session_progress(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-inv01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>",
        call_id="call-001@10.45.0.2",
        cseq=101,
    )
    prack = build_sip_prack(
        req_uri="sip:001010000000002@127.0.0.26:5060",
        via_ip="10.45.0.2",
        via_port=5060,
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
    )
    prack_200 = build_sip_200_ok(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-prk01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
        cseq_str="102 PRACK",
    )
    update = build_sip_update(
        req_uri="sip:001010000000002@127.0.0.26:5060",
        via_ip="10.45.0.2",
        via_port=5060,
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
    )
    update_200 = build_sip_200_ok(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-upd01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
        cseq_str="103 UPDATE",
    )
    ringing = build_sip_180_ringing(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-inv01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
    )
    invite_200 = build_sip_200_ok(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-inv01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
        cseq_str="101 INVITE",
    )
    ack = build_sip_ack(
        req_uri="sip:001010000000002@127.0.0.26:5060",
        via_ip="10.45.0.2",
        via_port=5060,
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
    )

    # Phase 5: Call Teardown & Bearer Release
    bye = build_sip_bye(
        req_uri="sip:001010000000002@127.0.0.26:5060",
        via_ip="10.45.0.2",
        via_port=5060,
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
    )
    bye_200 = build_sip_200_ok(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-bye01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
        cseq_str="104 BYE",
    )
    rel_cmd = mme.handle_release_dedicated_bearer(mme_ue_s1ap_id=mme_ue_id, enb_ue_s1ap_id=1, erab_id=6)
    rel_res = build_e_rab_release_response(mme_ue_s1ap_id=mme_ue_id, enb_ue_s1ap_id=1, erab_id=6)
    db_res = mme.handle_e_rab_release_response(mme_ue_s1ap_id=mme_ue_id, erab_id=6)

    assert 6 not in ctx["bearers"]
    assert len(db_res) > 8


def test_6_pcapng_export_and_tshark_validation(tmp_path) -> None:
    """Test 6: Full PCAPNG export of VoLTE call signaling validated by Wireshark tshark."""
    pcap_path = str(tmp_path / "test_t7_5_volte.pcapng")
    w = PcapNGWriter(pcap_path)

    imsi = "001010000000001"
    t_ms = 1000

    # 1. SIP REGISTER
    reg1 = build_sip_register(user_uri=imsi, cseq=1)
    w.write_event({"kind": "msg", "proto": "sip", "src": "UE", "dst": "P-CSCF", "raw_hex": reg1.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 2. SIP 401 Unauthorized
    resp_401 = build_sip_401_unauthorized(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-reg01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=tag01",
        to_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>",
        call_id="reg-001@10.45.0.2",
        cseq=1,
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "P-CSCF", "dst": "UE", "raw_hex": resp_401.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 3. SIP REGISTER (auth)
    reg2 = build_sip_register(user_uri=imsi, cseq=2, auth_header='Digest response="6629fae49393a05397450978507c4ef1"')
    w.write_event({"kind": "msg", "proto": "sip", "src": "UE", "dst": "P-CSCF", "raw_hex": reg2.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 4. SIP 200 OK (REGISTER)
    resp_200 = build_sip_200_ok(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-reg02",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=tag01",
        to_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=pcscf01",
        call_id="reg-001@10.45.0.2",
        cseq_str="2 REGISTER",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "P-CSCF", "dst": "UE", "raw_hex": resp_200.hex(), "ts_sim_ms": t_ms})
    t_ms += 50

    # 5. SIP INVITE (SDP offer)
    invite = build_sip_invite(calling_user=imsi, called_user="001010000000002", cseq=101)
    w.write_event({"kind": "msg", "proto": "sip", "src": "UE", "dst": "P-CSCF", "raw_hex": invite.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 6. Diameter Rx AAR (P-CSCF -> PCRF)
    rx_aar = build_rx_aar(session_id="pcscf;1", bandwidth_kbps=64)
    w.write_event({"kind": "msg", "proto": "diameter", "src": "P-CSCF", "dst": "PCRF", "raw_hex": rx_aar.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 7. Diameter Rx AAA (PCRF -> P-CSCF)
    rx_aaa = build_rx_aaa(session_id="pcscf;1")
    w.write_event({"kind": "msg", "proto": "diameter", "src": "PCRF", "dst": "P-CSCF", "raw_hex": rx_aaa.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 8. Diameter Gx RAR (PCRF -> PGW)
    gx_rar = build_gx_rar(session_id="pgw;1", qci=1)
    w.write_event({"kind": "msg", "proto": "diameter", "src": "PCRF", "dst": "PGW", "raw_hex": gx_rar.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 9. Diameter Gx RAA (PGW -> PCRF)
    gx_raa = build_gx_raa(session_id="pgw;1")
    w.write_event({"kind": "msg", "proto": "diameter", "src": "PGW", "dst": "PCRF", "raw_hex": gx_raa.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 10. GTPv2 Create Bearer Request (SGW -> MME)
    cb_req = build_create_bearer_request(mme_s11_teid=10, seq=100, ebi=6, qci=1)
    w.write_event({"kind": "msg", "proto": "gtpv2", "src": "SGW", "dst": "MME", "raw_hex": cb_req.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 11. S1AP E-RABSetupRequest (MME -> eNB)
    s1_setup_req = build_e_rab_setup_request(mme_ue_s1ap_id=10, enb_ue_s1ap_id=1, erab_id=6, qci=1)
    w.write_event({"kind": "msg", "proto": "s1ap", "src": "MME", "dst": "ENB", "raw_hex": s1_setup_req.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 12. LTE RRC Connection Reconfiguration (eNB -> UE)
    rrc_reconf = build_rrc_connection_reconfiguration_dedicated_bearer(drb_id=2, eps_bearer_id=6, qci=1)
    w.write_pkt(LINKTYPE_WIRESHARK_UPPER_PDU, exported_pdu("lte-rrc.dl.dcch", rrc_reconf), ts_ms=t_ms)
    t_ms += 10

    # 13. S1AP E-RABSetupResponse (eNB -> MME)
    s1_setup_res = build_e_rab_setup_response(mme_ue_s1ap_id=10, enb_ue_s1ap_id=1, erab_id=6)
    w.write_event({"kind": "msg", "proto": "s1ap", "src": "ENB", "dst": "MME", "raw_hex": s1_setup_res.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 14. GTPv2 Create Bearer Response (MME -> SGW)
    cb_res = build_create_bearer_response(sgw_s11_teid=100, seq=100, ebi=6)
    w.write_event({"kind": "msg", "proto": "gtpv2", "src": "MME", "dst": "SGW", "raw_hex": cb_res.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 15. SIP 183 Session Progress (P-CSCF -> UE)
    sip_183 = build_sip_183_session_progress(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-inv01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>",
        call_id="call-001@10.45.0.2",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "P-CSCF", "dst": "UE", "raw_hex": sip_183.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 16. SIP PRACK (UE -> P-CSCF)
    prack = build_sip_prack(
        req_uri="sip:001010000000002@127.0.0.26:5060",
        via_ip="10.45.0.2",
        via_port=5060,
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "UE", "dst": "P-CSCF", "raw_hex": prack.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 17. SIP 200 OK (PRACK)
    prack_200 = build_sip_200_ok(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-prk01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
        cseq_str="102 PRACK",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "P-CSCF", "dst": "UE", "raw_hex": prack_200.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 18. SIP UPDATE (UE -> P-CSCF)
    update = build_sip_update(
        req_uri="sip:001010000000002@127.0.0.26:5060",
        via_ip="10.45.0.2",
        via_port=5060,
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "UE", "dst": "P-CSCF", "raw_hex": update.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 19. SIP 200 OK (UPDATE)
    update_200 = build_sip_200_ok(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-upd01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
        cseq_str="103 UPDATE",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "P-CSCF", "dst": "UE", "raw_hex": update_200.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 20. SIP 180 Ringing (P-CSCF -> UE)
    ringing = build_sip_180_ringing(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-inv01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "P-CSCF", "dst": "UE", "raw_hex": ringing.hex(), "ts_sim_ms": t_ms})
    t_ms += 20

    # 21. SIP 200 OK (INVITE)
    invite_200 = build_sip_200_ok(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-inv01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
        cseq_str="101 INVITE",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "P-CSCF", "dst": "UE", "raw_hex": invite_200.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 22. SIP ACK (UE -> P-CSCF)
    ack = build_sip_ack(
        req_uri="sip:001010000000002@127.0.0.26:5060",
        via_ip="10.45.0.2",
        via_port=5060,
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "UE", "dst": "P-CSCF", "raw_hex": ack.hex(), "ts_sim_ms": t_ms})
    t_ms += 100

    # 23. SIP BYE (UE -> P-CSCF)
    bye = build_sip_bye(
        req_uri="sip:001010000000002@127.0.0.26:5060",
        via_ip="10.45.0.2",
        via_port=5060,
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "UE", "dst": "P-CSCF", "raw_hex": bye.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 24. SIP 200 OK (BYE)
    bye_200 = build_sip_200_ok(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-bye01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
        cseq_str="104 BYE",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "P-CSCF", "dst": "UE", "raw_hex": bye_200.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 25. S1AP E-RABReleaseCommand (MME -> eNB)
    rel_cmd = build_e_rab_release_command(mme_ue_s1ap_id=10, enb_ue_s1ap_id=1, erab_id=6)
    w.write_event({"kind": "msg", "proto": "s1ap", "src": "MME", "dst": "ENB", "raw_hex": rel_cmd.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 26. S1AP E-RABReleaseResponse (eNB -> MME)
    rel_res = build_e_rab_release_response(mme_ue_s1ap_id=10, enb_ue_s1ap_id=1, erab_id=6)
    w.write_event({"kind": "msg", "proto": "s1ap", "src": "ENB", "dst": "MME", "raw_hex": rel_res.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 27. GTPv2 Delete Bearer Response (MME -> SGW)
    db_res = build_delete_bearer_response(sgw_s11_teid=100, seq=101, ebi=6)
    w.write_event({"kind": "msg", "proto": "gtpv2", "src": "MME", "dst": "SGW", "raw_hex": db_res.hex(), "ts_sim_ms": t_ms})

    w.close()

    # Validate with tshark
    assert os.path.exists(TSHARK_PATH), f"tshark not found at {TSHARK_PATH}"
    cmd = [
        TSHARK_PATH,
        "-r",
        pcap_path,
        "-T",
        "fields",
        "-e",
        "frame.number",
        "-e",
        "_ws.col.Protocol",
        "-e",
        "_ws.malformed",
        "-e",
        "_ws.expert.severity",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    lines = res.stdout.strip().split("\n")
    assert len(lines) == 27, f"Expected 27 frames, got {len(lines)}"

    for line in lines:
        parts = line.split("\t")
        frame_num = parts[0]
        malformed = parts[2] if len(parts) > 2 else ""
        severity = parts[3] if len(parts) > 3 else ""

        assert malformed == "", f"Frame {frame_num} is malformed: {line}"
        if severity:
            try:
                sev_val = int(severity.split(",")[0])
                assert sev_val < 6291456, f"Frame {frame_num} has warning/error severity {sev_val}: {line}"
            except ValueError:
                pass
