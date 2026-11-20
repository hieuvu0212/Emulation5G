"""Test suite for Task T8.1: 5G VoNR SIP Service & QoS Flow 5QI 1 Setup.

Covers:
1. SIP RFC 3261 codecs over 5G IMS PDU Session (DNN 'ims').
2. 5GS NAS FGSM PDU Session Modification Command/Complete for QoS Flow 5QI 1.
3. NGAP PDU Session Resource Modify & NR RRC Reconfiguration mapping QFI 1 to DRB 2.
4. PCAPNG trace generation and tshark validation (0 malformed, 0 warning).
"""

import os
import subprocess
import pytest

from emu5g.collector.pcapng import LINKTYPE_WIRESHARK_UPPER_PDU, PcapNGWriter, exported_pdu
from emu5g.nas.fgsm import (
    build_pdu_session_modification_command,
    build_pdu_session_modification_complete,
    decode_pdu_session_modification_command,
    decode_pdu_session_modification_complete,
)
from emu5g.ngap.codec import (
    decode_pdu_session_resource_modify_request,
    decode_pdu_session_resource_modify_response,
    encode_pdu_session_resource_modify_request,
    encode_pdu_session_resource_modify_request_transfer,
    encode_pdu_session_resource_modify_response,
    encode_pdu_session_resource_modify_response_transfer,
)
from emu5g.rrc.nr_rrc_dcch import (
    decode_rrc_reconfiguration,
    decode_rrc_reconfiguration_complete,
    encode_rrc_reconfiguration,
    encode_rrc_reconfiguration_complete,
)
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


def test_1_vonr_sip_signaling_over_5g_pdu_session() -> None:
    """Test 1: 5G VoNR SIP signaling flow (IMS registration, INVITE, and call teardown)."""
    user = "001010000000001"
    domain = "ims.mnc001.mcc001.3gppnetwork.org"

    # 1. SIP REGISTER -> 401 Unauthorized -> REGISTER (auth) -> 200 OK
    reg1 = build_sip_register(user_uri=user, domain=domain, cseq=1)
    dec_reg1 = decode_sip_msg(reg1)
    assert dec_reg1["method"] == "REGISTER"

    resp_401 = build_sip_401_unauthorized(
        via=dec_reg1["via"],
        from_hdr=dec_reg1["from"],
        to_hdr=dec_reg1["to"],
        call_id=dec_reg1["call_id"],
        cseq=1,
    )
    dec_401 = decode_sip_msg(resp_401)
    assert dec_401["status_code"] == 401

    reg2 = build_sip_register(
        user_uri=user,
        domain=domain,
        cseq=2,
        auth_header='Digest response="6629fae49393a05397450978507c4ef1"',
    )
    dec_reg2 = decode_sip_msg(reg2)
    assert dec_reg2["cseq_num"] == 2

    resp_200 = build_sip_200_ok(
        via=dec_reg2["via"],
        from_hdr=dec_reg2["from"],
        to_hdr=dec_reg2["to"],
        call_id=dec_reg2["call_id"],
        cseq_str="2 REGISTER",
    )
    assert decode_sip_msg(resp_200)["status_code"] == 200

    # 2. SIP Call setup: INVITE -> 183 -> PRACK -> 200 OK -> UPDATE -> 200 OK -> 180 -> 200 OK -> ACK
    invite = build_sip_invite(calling_user=user, called_user="001010000000002", cseq=101)
    dec_inv = decode_sip_msg(invite)
    assert dec_inv["method"] == "INVITE"
    assert "application/sdp" in dec_inv["headers"]["content-type"]
    assert "m=audio" in dec_inv["body"]

    sip_183 = build_sip_183_session_progress(
        via=dec_inv["via"],
        from_hdr=dec_inv["from"],
        to_hdr=dec_inv["to"],
        call_id=dec_inv["call_id"],
        cseq=101,
    )
    dec_183 = decode_sip_msg(sip_183)
    assert dec_183["status_code"] == 183
    assert "m=audio" in dec_183["body"]

    # 3. Call teardown: BYE -> 200 OK
    bye = build_sip_bye(
        req_uri="sip:001010000000002@127.0.0.26:5060",
        via_ip="10.45.0.2",
        via_port=5060,
        from_hdr=dec_inv["from"],
        to_hdr=dec_183["to"],
        call_id=dec_inv["call_id"],
    )
    dec_bye = decode_sip_msg(bye)
    assert dec_bye["method"] == "BYE"


def test_2_nas_fgsm_pdu_session_modification_for_5qi1() -> None:
    """Test 2: 5GS NAS FGSM PDU Session Modification Command and Complete for QoS Flow 5QI 1."""
    # 1. PDU Session Modification Command (SMF -> UE via gNB)
    mod_cmd = build_pdu_session_modification_command(
        pdu_session_id=1,
        pti=5,
        dl_mbps=64,
        ul_mbps=64,
        qfi=1,
    )
    assert len(mod_cmd) > 10

    dec_cmd = decode_pdu_session_modification_command(mod_cmd)
    assert dec_cmd["pdu_session_id"] == 1
    assert dec_cmd["pti"] == 5
    assert dec_cmd["session_ambr"] is not None

    # 2. PDU Session Modification Complete (UE -> SMF via gNB)
    mod_cpl = build_pdu_session_modification_complete(pdu_session_id=1, pti=5)
    assert len(mod_cpl) >= 4

    dec_cpl = decode_pdu_session_modification_complete(mod_cpl)
    assert dec_cpl["pdu_session_id"] == 1
    assert dec_cpl["pti"] == 5


def test_3_ngap_and_nr_rrc_vonr_qos_flow_drb_mapping() -> None:
    """Test 3: NGAP PDU Session Resource Modify & NR RRC Reconfiguration mapping QFI 1 to DRB 2."""
    nas_cmd = build_pdu_session_modification_command(pdu_session_id=1, pti=5, qfi=1)

    # 1. NGAP PDU Session Resource Modify Request (AMF -> gNB)
    transfer_req = encode_pdu_session_resource_modify_request_transfer(dl_mbps=64, ul_mbps=64)
    ngap_req = encode_pdu_session_resource_modify_request(
        amf_ue_ngap_id=10,
        ran_ue_ngap_id=20,
        pdu_session_id=1,
        transfer_bytes=transfer_req,
        nas_pdu=nas_cmd,
    )
    assert len(ngap_req) > 20

    dec_ngap_req = decode_pdu_session_resource_modify_request(ngap_req)
    assert dec_ngap_req["procedure_code"] == 26
    assert dec_ngap_req["amf_ue_ngap_id"] == 10
    assert dec_ngap_req["ran_ue_ngap_id"] == 20
    assert len(dec_ngap_req["sessions"]) == 1
    assert dec_ngap_req["sessions"][0]["pdu_session_id"] == 1
    assert dec_ngap_req["sessions"][0]["nas_pdu"] == nas_cmd

    # 2. NR RRC Reconfiguration (gNB -> UE): DRB 2, PDU Session 1, QFI [1]
    rrc_rec = encode_rrc_reconfiguration(
        tx_id=1,
        drb_id=2,
        pdu_session_id=1,
        qfi_list=[1],
        dedicated_nas_list=[nas_cmd],
    )
    assert len(rrc_rec) > 10

    dec_rrc = decode_rrc_reconfiguration(rrc_rec)
    assert dec_rrc.get("tx_id") == 1
    assert dec_rrc.get("drb_ids") == [2]
    sdap = dec_rrc.get("sdap_configs", [])[0]
    assert sdap.get("pdu-Session") == 1
    assert sdap.get("mappedQoS-FlowsToAdd") == [1]

    # 3. NR RRC Reconfiguration Complete (UE -> gNB)
    rrc_cpl = encode_rrc_reconfiguration_complete(tx_id=1)
    assert len(rrc_cpl) > 0
    dec_cpl = decode_rrc_reconfiguration_complete(rrc_cpl)
    assert dec_cpl.get("tx_id") == 1

    # 4. NGAP PDU Session Resource Modify Response (gNB -> AMF)
    transfer_res = encode_pdu_session_resource_modify_response_transfer()
    ngap_res = encode_pdu_session_resource_modify_response(
        amf_ue_ngap_id=10,
        ran_ue_ngap_id=20,
        pdu_session_id=1,
        transfer_bytes=transfer_res,
    )
    assert len(ngap_res) > 20

    dec_ngap_res = decode_pdu_session_resource_modify_response(ngap_res)
    assert dec_ngap_res["procedure_code"] == 26
    assert dec_ngap_res["amf_ue_ngap_id"] == 10
    assert dec_ngap_res["ran_ue_ngap_id"] == 20
    assert dec_ngap_res["sessions"][0]["pdu_session_id"] == 1


def test_4_pcapng_export_and_tshark_validation(tmp_path) -> None:
    """Test 4: Full PCAPNG export of 5G VoNR signaling validated by Wireshark tshark (0 malformed, 0 warning)."""
    pcap_path = str(tmp_path / "test_t8_1_vonr.pcapng")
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
    t_ms += 20

    # 6. NGAP PDU Session Resource Modify Request (AMF -> gNB)
    nas_cmd = build_pdu_session_modification_command(pdu_session_id=1, pti=5, qfi=1)
    transfer_req = encode_pdu_session_resource_modify_request_transfer(dl_mbps=64, ul_mbps=64)
    ngap_req = encode_pdu_session_resource_modify_request(
        amf_ue_ngap_id=10,
        ran_ue_ngap_id=20,
        pdu_session_id=1,
        transfer_bytes=transfer_req,
        nas_pdu=nas_cmd,
    )
    w.write_event({"kind": "msg", "proto": "ngap", "src": "AMF", "dst": "GNB", "raw_hex": ngap_req.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 7. NR RRC Reconfiguration (gNB -> UE)
    rrc_rec = encode_rrc_reconfiguration(
        tx_id=1,
        drb_id=2,
        pdu_session_id=1,
        qfi_list=[1],
        dedicated_nas_list=[nas_cmd],
    )
    w.write_pkt(LINKTYPE_WIRESHARK_UPPER_PDU, exported_pdu("nr-rrc.dl.dcch", rrc_rec), ts_ms=t_ms)
    t_ms += 10

    # 8. NR RRC Reconfiguration Complete (UE -> gNB)
    rrc_cpl = encode_rrc_reconfiguration_complete(tx_id=1)
    w.write_pkt(LINKTYPE_WIRESHARK_UPPER_PDU, exported_pdu("nr-rrc.ul.dcch", rrc_cpl), ts_ms=t_ms)
    t_ms += 10

    # 9. NGAP PDU Session Resource Modify Response (gNB -> AMF)
    transfer_res = encode_pdu_session_resource_modify_response_transfer()
    ngap_res = encode_pdu_session_resource_modify_response(
        amf_ue_ngap_id=10,
        ran_ue_ngap_id=20,
        pdu_session_id=1,
        transfer_bytes=transfer_res,
    )
    w.write_event({"kind": "msg", "proto": "ngap", "src": "GNB", "dst": "AMF", "raw_hex": ngap_res.hex(), "ts_sim_ms": t_ms})
    t_ms += 20

    # 10. SIP 183 Session Progress (P-CSCF -> UE)
    sip_183 = build_sip_183_session_progress(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-inv01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>",
        call_id="call-001@10.45.0.2",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "P-CSCF", "dst": "UE", "raw_hex": sip_183.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 11. SIP PRACK (UE -> P-CSCF)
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

    # 12. SIP 200 OK (PRACK)
    prack_200 = build_sip_200_ok(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-prk01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
        cseq_str="102 PRACK",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "P-CSCF", "dst": "UE", "raw_hex": prack_200.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 13. SIP UPDATE (UE -> P-CSCF)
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

    # 14. SIP 200 OK (UPDATE)
    update_200 = build_sip_200_ok(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-upd01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
        cseq_str="103 UPDATE",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "P-CSCF", "dst": "UE", "raw_hex": update_200.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 15. SIP 180 Ringing (P-CSCF -> UE)
    ringing = build_sip_180_ringing(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-inv01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "P-CSCF", "dst": "UE", "raw_hex": ringing.hex(), "ts_sim_ms": t_ms})
    t_ms += 20

    # 16. SIP 200 OK (INVITE)
    invite_200 = build_sip_200_ok(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-inv01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
        cseq_str="101 INVITE",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "P-CSCF", "dst": "UE", "raw_hex": invite_200.hex(), "ts_sim_ms": t_ms})
    t_ms += 10

    # 17. SIP ACK (UE -> P-CSCF)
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

    # 18. SIP BYE (UE -> P-CSCF)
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

    # 19. SIP 200 OK (BYE)
    bye_200 = build_sip_200_ok(
        via="SIP/2.0/UDP 10.45.0.2:5060;branch=z9hG4bK-bye01",
        from_hdr=f"<sip:{imsi}@ims.mnc001.mcc001.3gppnetwork.org>;tag=invtag01",
        to_hdr="<sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org>;tag=calltag02",
        call_id="call-001@10.45.0.2",
        cseq_str="104 BYE",
    )
    w.write_event({"kind": "msg", "proto": "sip", "src": "P-CSCF", "dst": "UE", "raw_hex": bye_200.hex(), "ts_sim_ms": t_ms})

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
    assert len(lines) == 19, f"Expected 19 frames, got {len(lines)}"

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
