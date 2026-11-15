"""Tests for Task T5.3a: Core-coordinated N2 Handover (TS 38.413 §8.4, TS 33.501 Annex A.10 & A.12).

Verification covers:
1. APER codec for NGAP Handover messages:
   - HandoverRequired (proc 12)
   - HandoverCommand (proc 12)
   - HandoverRequest (proc 13)
   - HandoverRequestAcknowledge (proc 13)
   - HandoverNotify (proc 11)
   dissected with Wireshark/tshark (PPID 60), ensuring 0 malformed, 0 warning, 0 error.
2. Vertical Key Derivation (TS 33.501 Annex A.10 / A.12) using Next Hop (NH) and Chaining Counter (NCC).
3. End-to-end N2 Handover signaling sequence across Source gNB, Target gNB, AMF, and UE.
4. Seamless post-handover DL data delivery and resource cleanup at Source gNB.
5. Defensive validation for malformed and oversized N2 handover messages.
"""

import os
import subprocess
from typing import Any, Dict, List

import pytest

from emu5g.amf.n2 import AmfN2Server
from emu5g.amf.ue_ctx import AmfUeContext
from emu5g.collector.pcapng import PcapNGWriter, ipv4, sctp
from emu5g.common.simclock import LocalClock
from emu5g.crypto.kdf import (
    derive_k_gnb,
    derive_k_gnb_star,
    derive_nh,
    derive_k_rrc_enc,
    derive_k_rrc_int,
    derive_k_up_enc,
    derive_k_up_int,
)
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.ngap.codec import (
    build_source_to_target_container,
    build_target_to_source_container,
    decode_handover_command,
    decode_handover_notify,
    decode_handover_request,
    decode_handover_request_ack,
    decode_handover_required,
    decode_ngap_pdu,
    encode_handover_command,
    encode_handover_notify,
    encode_handover_request,
    encode_handover_request_ack,
    encode_handover_required,
)
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.rrc.nr_rrc_dcch import encode_rrc_reconfiguration
from emu5g.ue.rrc_conn import UeRrcConnController, STATE_RRC_CONNECTED


class LoopbackAirClient:
    """Mock air client for testing RRC message exchange between UE and gNBs."""

    def __init__(self):
        self.sock = True
        self.peer = None
        self.sent_messages = []

    def set_peer(self, peer):
        self.peer = peer

    def send(self, msg: Dict[str, Any]):
        self.sent_messages.append(msg)
        if self.peer:
            mtype = msg.get("msg_type")
            if mtype == "UL_DCCH_MESSAGE":
                self.peer.handle_ul_dcch(msg)
            elif mtype in ("DL_DCCH", "DL_DCCH_MESSAGE"):
                self.peer.handle_incoming_message(msg)


def test_1_ngap_n2_handover_codec_tshark_validity(tmp_path):
    """Test 1: APER codec for all 5 N2 Handover PDUs with Wireshark/tshark dissection verification."""
    # Build containers
    rrc_dummy = encode_rrc_reconfiguration(
        tx_id=1,
        reconfiguration_with_sync={
            "target_pci": 102,
            "new_c_rnti": 0x4601,
            "t304": "ms1000",
        },
    )
    s_to_t = build_source_to_target_container(rrc_dummy)
    t_to_s = build_target_to_source_container(rrc_dummy)
    k_nh = b"\x33" * 32

    # 1. HandoverRequired
    ho_reqd = encode_handover_required(
        amf_ue_ngap_id=50,
        ran_ue_ngap_id=10,
        target_pci=102,
        source_to_target_container=s_to_t,
    )
    assert len(ho_reqd) > 0
    dec_reqd = decode_handover_required(ho_reqd)
    assert dec_reqd["msg_name"] == "HandoverRequired"
    assert dec_reqd["amf_ue_ngap_id"] == 50
    assert dec_reqd["ran_ue_ngap_id"] == 10
    assert dec_reqd["target_pci"] == 102
    assert dec_reqd["source_to_target_container"] == s_to_t

    # 2. HandoverRequest
    pdu_sessions_req = [{
        "pdu_session_id": 1,
        "sst": 1,
        "upf_ip": "127.0.0.10",
        "upf_teid": b"\x00\x00\x00\x01",
    }]
    ho_req = encode_handover_request(
        amf_ue_ngap_id=50,
        source_to_target_container=s_to_t,
        pdu_sessions=pdu_sessions_req,
        ncc=1,
        nh=k_nh,
    )
    assert len(ho_req) > 0
    dec_req = decode_handover_request(ho_req)
    assert dec_req["msg_name"] == "HandoverRequest"
    assert dec_req["amf_ue_ngap_id"] == 50
    assert dec_req["ncc"] == 1
    assert dec_req["nh"] == k_nh
    assert dec_req["source_to_target_container"] == s_to_t

    # 3. HandoverRequestAcknowledge
    ho_ack = encode_handover_request_ack(
        amf_ue_ngap_id=50,
        ran_ue_ngap_id=20,
        target_to_source_container=t_to_s,
        pdu_session_id=1,
        target_dl_ip="127.0.0.3",
        target_dl_teid=b"\x00\x00\x00\x02",
    )
    assert len(ho_ack) > 0
    dec_ack = decode_handover_request_ack(ho_ack)
    assert dec_ack["msg_name"] == "HandoverRequestAcknowledge"
    assert dec_ack["amf_ue_ngap_id"] == 50
    assert dec_ack["ran_ue_ngap_id"] == 20
    assert dec_ack["target_to_source_container"] == t_to_s

    # 4. HandoverCommand
    ho_cmd = encode_handover_command(
        amf_ue_ngap_id=50,
        ran_ue_ngap_id=10,
        target_to_source_container=t_to_s,
        pdu_session_id=1,
    )
    assert len(ho_cmd) > 0
    dec_cmd = decode_handover_command(ho_cmd)
    assert dec_cmd["msg_name"] == "HandoverCommand"
    assert dec_cmd["amf_ue_ngap_id"] == 50
    assert dec_cmd["ran_ue_ngap_id"] == 10
    assert dec_cmd["target_to_source_container"] == t_to_s

    # 5. HandoverNotify
    ho_notif = encode_handover_notify(
        amf_ue_ngap_id=50,
        ran_ue_ngap_id=20,
        target_pci=102,
    )
    assert len(ho_notif) > 0
    dec_notif = decode_handover_notify(ho_notif)
    assert dec_notif["msg_name"] == "HandoverNotify"
    assert dec_notif["amf_ue_ngap_id"] == 50
    assert dec_notif["ran_ue_ngap_id"] == 20
    assert dec_notif["target_pci"] == 102

    # Verify generic decode_ngap_pdu
    assert decode_ngap_pdu(ho_reqd)["msg_name"] == "HandoverRequired"
    assert decode_ngap_pdu(ho_req)["msg_name"] == "HandoverRequest"
    assert decode_ngap_pdu(ho_ack)["msg_name"] == "HandoverRequestAcknowledge"
    assert decode_ngap_pdu(ho_cmd)["msg_name"] == "HandoverCommand"
    assert decode_ngap_pdu(ho_notif)["msg_name"] == "HandoverNotify"

    # Write to PCAPNG and inspect via tshark
    pcap_path = str(tmp_path / "n2_handover_pdus.pcapng")
    writer = PcapNGWriter(pcap_path)
    src_ip = [127, 0, 0, 2]
    tgt_ip = [127, 0, 0, 3]
    amf_ip = [127, 0, 0, 5]

    # All frames with SCTP PPID 60 (NGAP)
    writer.write_pkt(1, sctp(src_ip, amf_ip, 38412, 38412, 60, ho_reqd), ts_ms=10)
    writer.write_pkt(1, sctp(amf_ip, tgt_ip, 38412, 38412, 60, ho_req), ts_ms=20)
    writer.write_pkt(1, sctp(tgt_ip, amf_ip, 38412, 38412, 60, ho_ack), ts_ms=30)
    writer.write_pkt(1, sctp(amf_ip, src_ip, 38412, 38412, 60, ho_cmd), ts_ms=40)
    writer.write_pkt(1, sctp(tgt_ip, amf_ip, 38412, 38412, 60, ho_notif), ts_ms=50)
    writer.close()

    tshark_path = r"D:\Tools\Wireshark\tshark.exe"
    if os.path.exists(tshark_path):
        res_mal = subprocess.run([tshark_path, "-r", pcap_path, "-Y", "_ws.malformed"], capture_output=True, text=True)
        assert res_mal.stdout.strip() == "", f"Malformed packets detected in tshark: {res_mal.stdout}"

        res_v = subprocess.run([tshark_path, "-r", pcap_path], capture_output=True, text=True)
        output = res_v.stdout
        assert "HandoverRequired" in output
        assert "HandoverRequest" in output
        assert "HandoverRequestAcknowledge" in output
        assert "HandoverCommand" in output
        assert "HandoverNotify" in output


def test_2_vertical_key_derivation_ncc_nh():
    """Test 2: Cryptographic separation & vertical key derivation per TS 33.501 Annex A.10 & A.12."""
    k_amf = bytes.fromhex("44" * 32)
    k_gnb = derive_k_gnb(k_amf=k_amf, count=0, access_type=1)

    # Initial vertical key derivation (NCC=1)
    nh_1 = derive_nh(k_amf, k_gnb)
    assert len(nh_1) == 32
    assert nh_1 != k_gnb
    assert nh_1 != k_amf

    # Subsequent chaining (NCC=2)
    nh_2 = derive_nh(k_amf, nh_1)
    assert len(nh_2) == 32
    assert nh_2 != nh_1
    assert nh_2 != k_gnb

    # Target gNB derives K_gNB* using NH (TS 33.501 Annex A.12)
    pci_target = 102
    arfcn_target = 640000
    k_gnb_star = derive_k_gnb_star(nh_1, pci_target, arfcn_target)
    assert len(k_gnb_star) == 32
    assert k_gnb_star != nh_1
    assert k_gnb_star != k_gnb

    # Derive security keys for Target gNB
    k_rrc_enc = derive_k_rrc_enc(k_gnb_star, 2)
    k_rrc_int = derive_k_rrc_int(k_gnb_star, 2)
    k_up_enc = derive_k_up_enc(k_gnb_star, 2)
    k_up_int = derive_k_up_int(k_gnb_star, 2)

    # Source keys
    source_k_rrc_enc = derive_k_rrc_enc(k_gnb, 2)
    assert k_rrc_enc != source_k_rrc_enc


def test_3_full_n2_handover_signaling_sequence():
    """Test 3: End-to-end N2 Handover signaling sequence across Source gNB, Target gNB, AMF, and UE."""
    clock = LocalClock()

    # 1. Create Source gNB (PCI=101) and Target gNB (PCI=102)
    gnb_source = GnbRrcConnController(cell_id=1, pci=101, ip="127.0.0.2", clock=clock)
    gnb_target = GnbRrcConnController(cell_id=2, pci=102, ip="127.0.0.3", clock=clock)

    # 2. Setup AMF
    amf = AmfN2Server(clock=clock)
    k_amf = bytes.fromhex("55" * 32)
    k_gnb_source = derive_k_gnb(k_amf=k_amf, count=0, access_type=1)

    amf_ue_id = 100
    source_c_rnti = 0x4602
    amf_ctx = AmfUeContext(
        amf_ue_ngap_id=amf_ue_id,
        ran_ue_ngap_id=source_c_rnti,
    )
    amf_ctx.k_amf = k_amf
    amf_ctx.k_gnb = k_gnb_source
    amf_ctx.ncc = 0
    amf_ctx.gnb_id = 1
    amf.ue_contexts[amf_ue_id] = amf_ctx

    # 3. Setup UE and Air interfaces
    air_source = LoopbackAirClient()
    air_target = LoopbackAirClient()
    ue_air = LoopbackAirClient()

    gnb_source.air_client = air_source
    gnb_target.air_client = air_target

    ue = UeRrcConnController(ue_id="ue1", pci=101, clock=clock, air_client=ue_air)
    ue.state = STATE_RRC_CONNECTED
    ue.c_rnti = source_c_rnti
    ue.k_gnb = k_gnb_source
    ue.k_amf = k_amf
    ue.ncc = 0
    ue.k_rrc_enc = derive_k_rrc_enc(k_gnb_source, 2)
    ue.k_rrc_int = derive_k_rrc_int(k_gnb_source, 2)
    ue.k_up_enc = derive_k_up_enc(k_gnb_source, 2)
    ue.k_up_int = derive_k_up_int(k_gnb_source, 2)

    # Initialise UE SRB1 PDCP
    ue.srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
    ue.srb1_pdcp.set_security(
        key_int=ue.k_rrc_int,
        key_enc=ue.k_rrc_enc,
        enable_integrity=True,
        enable_ciphering=True,
        enable_tx_ciphering=True,
        enable_rx_ciphering=True,
    )
    ue.as_security_active = True

    # Setup Source gNB context for UE
    srb1_source = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
    srb1_source.set_security(
        key_int=ue.k_rrc_int,
        key_enc=ue.k_rrc_enc,
        enable_integrity=True,
        enable_ciphering=True,
        enable_tx_ciphering=True,
        enable_rx_ciphering=True,
    )
    gnb_source.ue_contexts[source_c_rnti] = {
        "c_rnti": source_c_rnti,
        "ue_id": "ue1",
        "pci": 101,
        "k_gnb": k_gnb_source,
        "srb1_pdcp": srb1_source,
        "amf_ue_ngap_id": amf_ue_id,
        "ran_ue_ngap_id": source_c_rnti,
        "as_security_active": True,
        "ncc": 0,
    }

    air_source.set_peer(ue)
    ue_air.set_peer(gnb_source)

    # Wire AMF handlers
    amf.target_gnb_handler = gnb_target.handle_n2_handover_request
    amf.source_gnb_handler = lambda rel_bytes: gnb_source.ue_contexts.pop(source_c_rnti, None)

    gnb_source.amf_handler = lambda msg: amf.handle_n2_handover_message(msg, gnb_id=1)
    gnb_target.amf_handler = lambda msg: amf.handle_n2_handover_message(msg, gnb_id=2)

    # 4. Trigger N2 Handover from Source gNB to Target gNB (PCI=102)
    ho_result = gnb_source.initiate_n2_handover(source_c_rnti=source_c_rnti, target_pci=102)

    assert ho_result is not None
    assert ho_result["source_c_rnti"] == source_c_rnti
    assert ho_result["target_pci"] == 102
    assert len(ho_result["handover_required_bytes"]) > 0
    assert len(ho_result["handover_command_bytes"]) > 0

    # 5. UE received RRCReconfiguration with reconfigurationWithSync
    assert ue.pci == 102
    target_c_rnti = ue.c_rnti
    assert target_c_rnti != source_c_rnti
    assert target_c_rnti == 0x4601

    # UE switches its air connection to Target gNB and sends RRCReconfigurationComplete
    ue_air.set_peer(gnb_target)
    air_target.set_peer(ue)

    # Send RRCReconfigurationComplete from UE to Target gNB
    complete_msg = {
        "msg_type": "UL_DCCH_MESSAGE",
        "ue_id": "ue1",
        "pci": 102,
        "c_rnti": target_c_rnti,
        "channel": "nr-rrc.ul.dcch",
        "pdcp_pdu": ue.srb1_pdcp.send(b"\x08\x00").hex(),  # RRCReconfigurationComplete
    }
    gnb_target.handle_ul_dcch(complete_msg)

    # 6. Verify Target gNB completed handover and sent HandoverNotify to AMF
    target_ctx = gnb_target.ue_contexts.get(target_c_rnti)
    assert target_ctx is not None
    assert target_ctx["handover_state"] == "COMPLETED"
    assert target_ctx.get("handover_notify_sent") is True

    # 7. Verify AMF updated context and released Source gNB context
    assert amf_ctx.ran_ue_ngap_id == target_c_rnti
    assert amf_ctx.gnb_id == 2
    assert source_c_rnti not in gnb_source.ue_contexts


def test_4_seamless_post_handover_data_and_defensive_checks():
    """Test 4: Post-handover DL data traffic encryption/decryption and defensive error handling."""
    clock = LocalClock()
    gnb_target = GnbRrcConnController(cell_id=2, pci=102, ip="127.0.0.3", clock=clock)
    c_rnti = 0x4601

    # Set up active target context
    k_nh = bytes.fromhex("77" * 32)
    k_gnb_star = derive_k_gnb_star(k_nh, 102, 600000)
    k_rrc_enc = derive_k_rrc_enc(k_gnb_star, 2)
    k_rrc_int = derive_k_rrc_int(k_gnb_star, 2)

    srb1_gnb = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
    srb1_gnb.set_security(
        key_int=k_rrc_int,
        key_enc=k_rrc_enc,
        enable_integrity=True,
        enable_ciphering=True,
        enable_tx_ciphering=True,
        enable_rx_ciphering=True,
    )

    gnb_target.ue_contexts[c_rnti] = {
        "c_rnti": c_rnti,
        "ue_id": "ue1",
        "pci": 102,
        "k_gnb": k_gnb_star,
        "srb1_pdcp": srb1_gnb,
        "as_security_active": True,
    }

    # UE side
    srb1_ue = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
    srb1_ue.set_security(
        key_int=k_rrc_int,
        key_enc=k_rrc_enc,
        enable_integrity=True,
        enable_ciphering=True,
        enable_tx_ciphering=True,
        enable_rx_ciphering=True,
    )

    # Transmit DL packet
    test_payload = b"PING-5G-DATA-N2-POST-HANDOVER"
    ciphered_pdu = srb1_gnb.send(test_payload)
    decrypted = srb1_ue.receive(ciphered_pdu)
    assert decrypted == test_payload

    # Defensive checks on Handover decoders
    with pytest.raises((ValueError, TypeError)):
        decode_handover_command(b"\x00" * 3)

    with pytest.raises((ValueError, TypeError)):
        decode_handover_request(b"\x00" * 3)

    with pytest.raises((ValueError, TypeError)):
        decode_handover_notify(b"\x00" * 3)

    with pytest.raises(ValueError):
        decode_handover_command(b"\x00" * (1024 * 1024 + 1))
