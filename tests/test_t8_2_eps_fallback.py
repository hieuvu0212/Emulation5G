"""Test T8.2: 5G to 4G EPS Fallback via Redirection and Handover (Story 8).

Verifies:
1. RRCRelease with eutra redirectedCarrierInfo (EARFCN 1800, cnType 'epc') per TS 38.331.
2. NGAP HandoverRequired with handoverType 'fivegs-to-eps' and LTE transparent container per TS 38.413.
3. E2E EPS Fallback: 5G voice attempt redirected to 4G LTE eNB, TAU, and VoLTE QCI 1 bearer established.
4. PCAPNG trace generation and Wireshark tshark validation (0 malformed, 0 warning).
"""

import os
import subprocess
import pytest

from emu5g.rrc.nr_rrc_dcch import (
    encode_rrc_release,
    decode_rrc_release,
)
from emu5g.ngap.codec import (
    encode_handover_required,
    decode_handover_required,
)
from emu5g.epc.sip import (
    build_sip_invite,
    build_sip_183_session_progress,
    build_sip_prack,
    build_sip_200_ok,
    build_sip_180_ringing,
    build_sip_ack,
    build_sip_bye,
    decode_sip_msg,
)
from emu5g.epc.rrc import (
    build_rrc_connection_request,
    decode_rrc_connection_request,
    build_rrc_connection_setup,
    decode_rrc_connection_setup,
    build_rrc_connection_setup_complete,
    decode_rrc_connection_setup_complete,
    build_rrc_connection_reconfiguration_dedicated_bearer,
)
from emu5g.epc.s1ap import (
    build_initial_ue_message,
    build_initial_context_setup_request,
    build_initial_context_setup_response,
    build_e_rab_setup_request,
    build_e_rab_setup_response,
    decode_s1ap_pdu,
    build_source_to_target_container,
)
from emu5g.epc.gtpv2 import (
    build_create_bearer_request,
    decode_create_bearer_request,
    build_create_bearer_response,
    decode_create_bearer_response,
)
from emu5g.epc.nas import (
    build_activate_dedicated_eps_bearer_context_request,
    decode_activate_dedicated_eps_bearer_context_request,
    build_activate_dedicated_eps_bearer_context_accept,
    decode_activate_dedicated_eps_bearer_context_accept,
    build_tracking_area_update_request,
)
from emu5g.collector.pcapng import (
    PcapNGWriter,
    LINKTYPE_WIRESHARK_UPPER_PDU,
    exported_pdu,
)

TSHARK_PATH = r"D:\Tools\Wireshark\tshark.exe"


def test_1_rrc_release_with_eutra_redirection_codec():
    """Test 1: RRCRelease with E-UTRA redirection codec per TS 38.331."""
    # 1. Encode RRCRelease with eutra redirection to EARFCN 1800, EPC
    pdu = encode_rrc_release(
        tx_id=1,
        redirected_carrier_info={"eutra": {"earfcn": 1800, "cn_type": "epc"}},
    )
    assert isinstance(pdu, (bytes, bytearray))
    assert len(pdu) > 0

    # 2. Decode RRCRelease and verify fields
    dec = decode_rrc_release(pdu)
    assert dec["message_type"] == "rrcRelease"
    assert dec["tx_id"] == 1
    assert dec["suspend_config"] is None
    assert dec["redirected_carrier_info"] is not None
    assert dec["redirected_carrier_info"]["type"] == "eutra"
    assert dec["redirected_carrier_info"]["earfcn"] == 1800
    assert dec["redirected_carrier_info"]["cn_type"] == "epc"

    # 3. Normal RRCRelease without redirection
    pdu_norm = encode_rrc_release(tx_id=2)
    dec_norm = decode_rrc_release(pdu_norm)
    assert dec_norm["redirected_carrier_info"] is None


def test_2_ngap_handover_required_fivegs_to_eps_codec():
    """Test 2: NGAP HandoverRequired codec for fivegs-to-eps handover."""
    # 1. Encode NGAP HandoverRequired with fivegs-to-eps
    pdu_ho = encode_handover_required(
        amf_ue_ngap_id=10,
        ran_ue_ngap_id=20,
        target_pci=102,
        mcc="001",
        mnc="01",
        tac=b"\x00\x01",
        handover_type="fivegs-to-eps",
    )
    assert isinstance(pdu_ho, bytes)

    # 2. Decode and verify fields
    dec_ho = decode_handover_required(pdu_ho)
    assert dec_ho["msg_name"] == "HandoverRequired"
    assert dec_ho["amf_ue_ngap_id"] == 10
    assert dec_ho["ran_ue_ngap_id"] == 20
    assert dec_ho["handover_type"] == "fivegs-to-eps"
    assert dec_ho["target_type"] == "enb"
    assert dec_ho["target_pci"] == 102
    assert dec_ho["source_to_target_container"] is not None
    assert len(dec_ho["source_to_target_container"]) > 0

    # 3. Verify normal intra5gs handover
    pdu_intra = encode_handover_required(
        amf_ue_ngap_id=11,
        ran_ue_ngap_id=21,
        target_pci=200,
        handover_type="intra5gs",
    )
    dec_intra = decode_handover_required(pdu_intra)
    assert dec_intra["handover_type"] == "intra5gs"
    assert dec_intra["target_type"] == "ran"
    assert dec_intra["target_pci"] == 200


def test_3_eps_fallback_e2e_redirection_and_lte_volte_connection():
    """Test 3: E2E EPS Fallback redirection, 4G connection setup, and VoLTE bearer."""
    imsi = "001010000000001"
    target_earfcn = 1800

    # Step 1: 5G Active - UE triggers voice call by sending SIP INVITE
    invite_5g = build_sip_invite(
        calling_user=imsi,
        called_user="001010000000002",
        cseq=101,
        call_id="call-001@10.45.0.2",
        contact_ip="10.45.0.2",
    )
    parsed_invite = decode_sip_msg(invite_5g)
    assert parsed_invite["method"] == "INVITE"

    # Step 2: gNB decides VoNR is not available, triggers EPS Fallback via RRCRelease redirection
    rrc_rel = encode_rrc_release(
        tx_id=1,
        redirected_carrier_info={"eutra": {"earfcn": target_earfcn, "cn_type": "epc"}},
    )
    dec_rel = decode_rrc_release(rrc_rel)
    assert dec_rel["redirected_carrier_info"]["earfcn"] == target_earfcn

    # Step 3: UE receives RRCRelease, releases 5G connection, tunes to LTE EARFCN 1800
    # Connects to 4G eNB: RRC Connection Setup
    rrc_req = build_rrc_connection_request(ue_identity=0x123456789A, establishment_cause="mo-Signalling")
    dec_req = decode_rrc_connection_request(rrc_req)
    assert dec_req["establishment_cause"] == "mo-Signalling"

    rrc_setup = build_rrc_connection_setup(rrc_transaction_identifier=1)
    dec_setup = decode_rrc_connection_setup(rrc_setup)
    assert dec_setup["rrc_transaction_identifier"] == 1

    nas_tau = build_tracking_area_update_request(imsi=imsi)
    rrc_cpl = build_rrc_connection_setup_complete(rrc_transaction_identifier=1, nas_pdu=nas_tau)
    dec_cpl = decode_rrc_connection_setup_complete(rrc_cpl)
    assert dec_cpl["rrc_transaction_identifier"] == 1

    # Step 4: S1AP Initial UE Message (eNB -> MME)
    init_ue = build_initial_ue_message(
        enb_ue_s1ap_id=1,
        nas_pdu=nas_tau,
        tac=1,
        cell_id=102,
    )
    dec_init = decode_s1ap_pdu(init_ue)
    assert dec_init["message_name"] == "InitialUEMessage"
    assert dec_init["enb_ue_s1ap_id"] == 1

    # Step 5: S1AP Initial Context Setup
    ctx_req = build_initial_context_setup_request(
        mme_ue_s1ap_id=1,
        enb_ue_s1ap_id=1,
        erab_id=5,
        qci=9,
        sgw_ip="10.0.0.1",
        sgw_teid=0x11223344,
    )
    dec_ctx_req = decode_s1ap_pdu(ctx_req)
    assert dec_ctx_req["message_name"] == "InitialContextSetupRequest"
    assert dec_ctx_req["mme_ue_s1ap_id"] == 1

    ctx_resp = build_initial_context_setup_response(
        mme_ue_s1ap_id=1,
        enb_ue_s1ap_id=1,
        erab_id=5,
        enb_ip="10.0.0.2",
        enb_teid=0x55667788,
    )
    dec_ctx_resp = decode_s1ap_pdu(ctx_resp)
    assert dec_ctx_resp["message_name"] == "InitialContextSetupResponse"
    assert dec_ctx_resp["enb_ue_s1ap_id"] == 1

    # Step 6: Dedicated Bearer QCI 1 for VoLTE established
    create_req = build_create_bearer_request(
        mme_s11_teid=0x11112222,
        seq=1,
        ebi=6,
        qci=1,
        sgw_s1u_teid=0x33334444,
        sgw_s1u_ip="10.0.0.1",
    )
    dec_create_req = decode_create_bearer_request(create_req)
    assert dec_create_req["qci"] == 1

    erab_req = build_e_rab_setup_request(
        mme_ue_s1ap_id=1,
        enb_ue_s1ap_id=1,
        erab_id=6,
        qci=1,
        sgw_ip="10.0.0.1",
        sgw_teid=0x33334444,
    )
    dec_erab_req = decode_s1ap_pdu(erab_req)
    assert dec_erab_req["message_name"] == "E-RABSetupRequest"
    assert dec_erab_req["erab_id"] == 6

    # 4G LTE RRC Connection Reconfiguration for DRB 2 (QCI 1)
    rrc_drb2 = build_rrc_connection_reconfiguration_dedicated_bearer(
        rrc_transaction_identifier=2,
        drb_id=2,
        eps_bearer_id=6,
    )
    assert len(rrc_drb2) > 0

    erab_resp = build_e_rab_setup_response(
        mme_ue_s1ap_id=1,
        enb_ue_s1ap_id=1,
        erab_id=6,
        enb_ip="10.0.0.2",
        enb_teid=0x55556666,
    )
    dec_erab_resp = decode_s1ap_pdu(erab_resp)
    assert dec_erab_resp["message_name"] == "E-RABSetupResponse"
    assert dec_erab_resp["erab_id"] == 6

    # Step 7: VoLTE call proceeds over 4G LTE
    resp_183 = build_sip_183_session_progress(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-inv01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>",
        call_id="call-001@10.45.0.2",
        cseq=101,
    )
    assert decode_sip_msg(resp_183)["status_code"] == 183

    prack = build_sip_prack(
        req_uri="sip:001010000000002@127.0.0.26:5060",
        via_ip="10.45.0.2",
        via_port=5060,
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
    )
    assert decode_sip_msg(prack)["method"] == "PRACK"

    prack_200 = build_sip_200_ok(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-prk01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
        cseq_str="102 PRACK",
    )
    assert decode_sip_msg(prack_200)["status_code"] == 200

    resp_180 = build_sip_180_ringing(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-inv01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
    )
    assert decode_sip_msg(resp_180)["status_code"] == 180

    resp_200 = build_sip_200_ok(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-inv01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
        cseq_str="101 INVITE",
    )
    assert decode_sip_msg(resp_200)["status_code"] == 200

    ack = build_sip_ack(
        req_uri="sip:001010000000002@127.0.0.26:5060",
        via_ip="10.45.0.2",
        via_port=5060,
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
    )
    assert decode_sip_msg(ack)["method"] == "ACK"

    bye = build_sip_bye(
        req_uri="sip:001010000000002@127.0.0.26:5060",
        via_ip="10.45.0.2",
        via_port=5060,
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
    )
    assert decode_sip_msg(bye)["method"] == "BYE"

    bye_200 = build_sip_200_ok(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-bye01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
        cseq_str="104 BYE",
    )
    assert decode_sip_msg(bye_200)["status_code"] == 200


def test_4_pcapng_export_and_tshark_validation(tmp_path):
    """Test 4: PCAPNG trace of EPS Fallback validated by Wireshark tshark (0 malformed, 0 warning)."""
    imsi = "001010000000001"
    target_earfcn = 1800
    pcap_path = str(tmp_path / "test_t8_2_eps_fallback.pcapng")
    w = PcapNGWriter(pcap_path)
    t_ms = 1000

    # 1. 5G SIP INVITE (UE -> P-CSCF)
    inv = build_sip_invite(
        calling_user=imsi,
        called_user="001010000000002",
        cseq=101,
        call_id="call-001@10.45.0.2",
        contact_ip="10.45.0.2",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "UE", "dst": "P-CSCF", "raw_hex": inv.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 2. NGAP HandoverRequired fivegs-to-eps (gNB -> AMF)
    ngap_ho = encode_handover_required(
        amf_ue_ngap_id=1,
        ran_ue_ngap_id=1,
        target_pci=102,
        handover_type="fivegs-to-eps",
    )
    w.write_event({"kind": "msg", "proto": "ngap", "src": "GNB", "dst": "AMF", "raw_hex": ngap_ho.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 3. NR RRC Release with Redirection to E-UTRA EARFCN 1800 (gNB -> UE)
    nr_rel = encode_rrc_release(
        tx_id=1,
        redirected_carrier_info={"eutra": {"earfcn": target_earfcn, "cn_type": "epc"}},
    )
    w.write_pkt(LINKTYPE_WIRESHARK_UPPER_PDU, exported_pdu("nr-rrc.dl.dcch", nr_rel), ts_ms=t_ms)
    t_ms += 20

    # 4. LTE RRC Connection Request (UE -> eNB)
    lte_req = build_rrc_connection_request(ue_identity=0x123456789A, establishment_cause="mo-Signalling")
    w.write_pkt(LINKTYPE_WIRESHARK_UPPER_PDU, exported_pdu("lte-rrc.ul.ccch", lte_req), ts_ms=t_ms)
    t_ms += 5

    # 5. LTE RRC Connection Setup (eNB -> UE)
    lte_setup = build_rrc_connection_setup(rrc_transaction_identifier=1)
    w.write_pkt(LINKTYPE_WIRESHARK_UPPER_PDU, exported_pdu("lte-rrc.dl.ccch", lte_setup), ts_ms=t_ms)
    t_ms += 5

    # 6. LTE RRC Connection Setup Complete (UE -> eNB)
    nas_tau = build_tracking_area_update_request(imsi=imsi)
    lte_cpl = build_rrc_connection_setup_complete(rrc_transaction_identifier=1, nas_pdu=nas_tau)
    w.write_pkt(LINKTYPE_WIRESHARK_UPPER_PDU, exported_pdu("lte-rrc.ul.dcch", lte_cpl), ts_ms=t_ms)
    t_ms += 5

    # 7. S1AP Initial UE Message (eNB -> MME)
    s1_init = build_initial_ue_message(
        enb_ue_s1ap_id=1,
        nas_pdu=nas_tau,
        tac=1,
        cell_id=102,
    )
    w.write_event({"kind": "msg", "proto": "s1ap", "src": "ENB", "dst": "MME", "raw_hex": s1_init.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 8. S1AP Initial Context Setup Request (MME -> eNB)
    s1_ctx_req = build_initial_context_setup_request(
        mme_ue_s1ap_id=1,
        enb_ue_s1ap_id=1,
        erab_id=5,
        qci=9,
        sgw_ip="10.0.0.1",
        sgw_teid=0x11223344,
    )
    w.write_event({"kind": "msg", "proto": "s1ap", "src": "MME", "dst": "ENB", "raw_hex": s1_ctx_req.hex(), "ts_sim_ms": t_ms})
    t_ms += 5

    # 9. S1AP Initial Context Setup Response (eNB -> MME)
    s1_ctx_resp = build_initial_context_setup_response(
        mme_ue_s1ap_id=1,
        enb_ue_s1ap_id=1,
        erab_id=5,
        enb_ip="10.0.0.2",
        enb_teid=0x55667788,
    )
    w.write_event({"kind": "msg", "proto": "s1ap", "src": "ENB", "dst": "MME", "raw_hex": s1_ctx_resp.hex(), "ts_sim_ms": t_ms})
    t_ms += 20

    # 10. GTPv2 Create Bearer Request (SGW -> MME)
    gtp_cb_req = build_create_bearer_request(
        mme_s11_teid=0x11112222,
        seq=1,
        ebi=6,
        qci=1,
        sgw_s1u_teid=0x33334444,
        sgw_s1u_ip="10.0.0.1",
    )
    w.write_event({"kind": "msg", "proto": "gtpv2", "src": "SGW", "dst": "MME", "raw_hex": gtp_cb_req.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 11. S1AP E-RAB Setup Request (MME -> eNB)
    s1_erab_req = build_e_rab_setup_request(
        mme_ue_s1ap_id=1,
        enb_ue_s1ap_id=1,
        erab_id=6,
        qci=1,
        sgw_ip="10.0.0.1",
        sgw_teid=0x33334444,
    )
    w.write_event({"kind": "msg", "proto": "s1ap", "src": "MME", "dst": "ENB", "raw_hex": s1_erab_req.hex(), "ts_sim_ms": t_ms})
    t_ms += 5

    # 12. LTE RRC Connection Reconfiguration adding DRB 2 (eNB -> UE)
    lte_rec = build_rrc_connection_reconfiguration_dedicated_bearer(
        rrc_transaction_identifier=2,
        drb_id=2,
        eps_bearer_id=6,
    )
    w.write_pkt(LINKTYPE_WIRESHARK_UPPER_PDU, exported_pdu("lte-rrc.dl.dcch", lte_rec), ts_ms=t_ms)
    t_ms += 5

    # 13. S1AP E-RAB Setup Response (eNB -> MME)
    s1_erab_resp = build_e_rab_setup_response(
        mme_ue_s1ap_id=1,
        enb_ue_s1ap_id=1,
        erab_id=6,
        enb_ip="10.0.0.2",
        enb_teid=0x55556666,
    )
    w.write_event({"kind": "msg", "proto": "s1ap", "src": "ENB", "dst": "MME", "raw_hex": s1_erab_resp.hex(), "ts_sim_ms": t_ms})
    t_ms += 5

    # 14. GTPv2 Create Bearer Response (MME -> SGW)
    gtp_cb_resp = build_create_bearer_response(
        sgw_s11_teid=0x22223333,
        seq=1,
        ebi=6,
        enb_s1u_teid=0x55556666,
        enb_s1u_ip="10.0.0.2",
    )
    w.write_event({"kind": "msg", "proto": "gtpv2", "src": "MME", "dst": "SGW", "raw_hex": gtp_cb_resp.hex(), "ts_sim_ms": t_ms})
    t_ms += 20

    # 15. SIP 183 Session Progress (P-CSCF -> UE)
    sip_183 = build_sip_183_session_progress(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-inv01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>",
        call_id="call-001@10.45.0.2",
        cseq=101,
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "P-CSCF", "dst": "UE", "raw_hex": sip_183.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 16. SIP PRACK (UE -> P-CSCF)
    sip_prack = build_sip_prack(
        req_uri="sip:001010000000002@127.0.0.26:5060",
        via_ip="10.45.0.2",
        via_port=5060,
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "UE", "dst": "P-CSCF", "raw_hex": sip_prack.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 17. SIP 200 OK PRACK (P-CSCF -> UE)
    sip_200_prack = build_sip_200_ok(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-prk01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
        cseq_str="102 PRACK",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "P-CSCF", "dst": "UE", "raw_hex": sip_200_prack.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 18. SIP 180 Ringing (P-CSCF -> UE)
    sip_180 = build_sip_180_ringing(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-inv01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "P-CSCF", "dst": "UE", "raw_hex": sip_180.hex(), "ts_sim_ms": t_ms})
    t_ms += 20

    # 19. SIP 200 OK INVITE (P-CSCF -> UE)
    sip_200 = build_sip_200_ok(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-inv01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
        cseq_str="101 INVITE",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "P-CSCF", "dst": "UE", "raw_hex": sip_200.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 20. SIP ACK (UE -> P-CSCF)
    sip_ack = build_sip_ack(
        req_uri="sip:001010000000002@127.0.0.26:5060",
        via_ip="10.45.0.2",
        via_port=5060,
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "UE", "dst": "P-CSCF", "raw_hex": sip_ack.hex(), "ts_sim_ms": t_ms})
    t_ms += 100

    # 21. SIP BYE (UE -> P-CSCF)
    sip_bye = build_sip_bye(
        req_uri="sip:001010000000002@127.0.0.26:5060",
        via_ip="10.45.0.2",
        via_port=5060,
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "UE", "dst": "P-CSCF", "raw_hex": sip_bye.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 22. SIP 200 OK BYE (P-CSCF -> UE)
    sip_200_bye = build_sip_200_ok(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-bye01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
        cseq_str="104 BYE",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "P-CSCF", "dst": "UE", "raw_hex": sip_200_bye.hex(), "ts_sim_ms": t_ms})

    w.close()

    # Validate with tshark
    assert os.path.exists(TSHARK_PATH), f"tshark not found at {TSHARK_PATH}"
    cmd = [
        TSHARK_PATH,
        "-r", pcap_path,
        "-Y", "_ws.malformed or (_ws.expert.severity >= 6291456)",
        "-T", "fields",
        "-e", "frame.number",
        "-e", "_ws.expert.message",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    out = res.stdout.strip()
    assert out == "", f"Found malformed or warning frames in tshark: {out}"
    assert res.returncode == 0
