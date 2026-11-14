"""Tests for Task T5.2: Direct Xn-based Handover (TS 38.423, TS 38.401, TS 33.501 Annex A.11).

Verification covers:
1. APER codec for XnAP (HandoverRequest, HandoverRequestAcknowledge, SNStatusTransfer, UEContextRelease)
   and NGAP (PathSwitchRequest, PathSwitchRequestAcknowledge) with tshark 0 malformed dissection.
2. Cryptographic separation & horizontal key derivation (K_gNB*) per TS 33.501 Annex A.11.
3. Complete Xn handover signaling sequence between Source gNB, Target gNB, UE, and AMF.
4. User plane DL data forwarding over Xn during handover with zero packet loss.
5. Post-handover traffic flow and resource cleanup at Source gNB.
"""

import os
import subprocess
from typing import Any, Dict, List

import pytest

from emu5g.collector.pcapng import PcapNGWriter, ipv4, sctp
from emu5g.common.simclock import LocalClock
from emu5g.crypto.kdf import (
    derive_k_gnb,
    derive_k_gnb_star,
    derive_k_rrc_enc,
    derive_k_rrc_int,
    derive_k_up_enc,
    derive_k_up_int,
)
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.ngap.codec import (
    encode_path_switch_request,
    decode_path_switch_request,
    encode_path_switch_request_ack,
    decode_path_switch_request_ack,
)
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.ue.rrc_conn import UeRrcConnController, STATE_RRC_CONNECTED
from emu5g.xnap.codec import (
    encode_handover_request,
    decode_handover_request,
    encode_handover_request_ack,
    decode_handover_request_ack,
    encode_sn_status_transfer,
    decode_sn_status_transfer,
    encode_ue_context_release,
    decode_ue_context_release,
    decode_xnap_pdu,
)


class LoopbackAirClient:
    """Mock air client for testing RRC message exchange."""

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


def test_1_xnap_and_ngap_codec_tshark_validity(tmp_path):
    """Test 1: Verify pycrate APER encoding and decoding of XnAP and NGAP PathSwitch PDUs with tshark."""
    # 1. Encode all 4 XnAP PDUs
    k_test = b"\xaa" * 32
    rrc_dummy = b"\x01\x02\x03\x04"
    ho_req = encode_handover_request(
        source_ue_id=10,
        target_pci=102,
        amf_ue_ngap_id=50,
        k_gnb_star=k_test,
        rrc_context=rrc_dummy,
        mcc="001",
        mnc="01",
        source_ip="127.0.0.2",
        upf_ip="127.0.0.10",
        pdu_session_id=1,
    )
    assert len(ho_req) > 0
    dec_req = decode_handover_request(ho_req)
    assert dec_req["msg_name"] == "HandoverRequest"
    assert dec_req["source_ue_id"] == 10
    assert dec_req["target_pci"] == 102
    assert dec_req["amf_ue_ngap_id"] == 50
    assert dec_req["k_gnb_star"] == k_test

    ho_ack = encode_handover_request_ack(
        source_ue_id=10,
        target_ue_id=20,
        pdu_session_id=1,
        qfi=1,
        rrc_container=rrc_dummy,
    )
    assert len(ho_ack) > 0
    dec_ack = decode_handover_request_ack(ho_ack)
    assert dec_ack["msg_name"] == "HandoverRequestAcknowledge"
    assert dec_ack["source_ue_id"] == 10
    assert dec_ack["target_ue_id"] == 20
    assert dec_ack["rrc_container"] == rrc_dummy

    sn_trans = encode_sn_status_transfer(
        source_ue_id=10,
        target_ue_id=20,
        drb_id=1,
        ul_sn=5,
        dl_sn=12,
        ul_hfn=1,
        dl_hfn=2,
    )
    assert len(sn_trans) > 0
    dec_sn = decode_sn_status_transfer(sn_trans)
    assert dec_sn["msg_name"] == "SNStatusTransfer"
    assert dec_sn["source_ue_id"] == 10
    assert dec_sn["target_ue_id"] == 20
    assert len(dec_sn["drbs"]) == 1
    assert dec_sn["drbs"][0]["drb_id"] == 1
    assert dec_sn["drbs"][0]["ul_sn"] == 5
    assert dec_sn["drbs"][0]["dl_sn"] == 12

    ue_rel = encode_ue_context_release(source_ue_id=10, target_ue_id=20)
    assert len(ue_rel) > 0
    dec_rel = decode_ue_context_release(ue_rel)
    assert dec_rel["msg_name"] == "UEContextRelease"
    assert dec_rel["source_ue_id"] == 10
    assert dec_rel["target_ue_id"] == 20

    # Test generic dispatcher
    assert decode_xnap_pdu(ho_req)["msg_name"] == "HandoverRequest"
    assert decode_xnap_pdu(ho_ack)["msg_name"] == "HandoverRequestAcknowledge"
    assert decode_xnap_pdu(sn_trans)["msg_name"] == "SNStatusTransfer"
    assert decode_xnap_pdu(ue_rel)["msg_name"] == "UEContextRelease"

    # 2. Encode NGAP PathSwitch PDUs
    ps_req = encode_path_switch_request(
        ran_ue_ngap_id=20,
        amf_ue_ngap_id=50,
        pdu_sessions=[{
            "pdu_session_id": 1,
            "target_dl_ip": "127.0.0.3",
            "target_dl_teid": b"\x00\x00\x00\x02",
            "qfi": 1,
        }],
        mcc="001",
        mnc="01",
        target_pci=102,
    )
    assert len(ps_req) > 0
    dec_ps_req = decode_path_switch_request(ps_req)
    assert dec_ps_req["msg_name"] == "PathSwitchRequest"
    assert dec_ps_req["ran_ue_ngap_id"] == 20
    assert dec_ps_req["amf_ue_ngap_id"] == 50
    assert len(dec_ps_req["pdu_sessions"]) == 1
    assert dec_ps_req["pdu_sessions"][0]["pdu_session_id"] == 1
    assert dec_ps_req["pdu_sessions"][0]["target_dl_ip"] == "127.0.0.3"
    assert dec_ps_req["pdu_sessions"][0]["target_dl_teid"] == b"\x00\x00\x00\x02"

    ps_ack = encode_path_switch_request_ack(
        amf_ue_ngap_id=50,
        ran_ue_ngap_id=20,
        pdu_sessions_switched=[{
            "pdu_session_id": 1,
            "upf_ip": "127.0.0.10",
            "upf_teid": b"\x00\x00\x00\x01",
        }],
        ncc=0,
        nh_key=k_test,
        sst=1,
    )
    assert len(ps_ack) > 0
    dec_ps_ack = decode_path_switch_request_ack(ps_ack)
    assert dec_ps_ack["msg_name"] == "PathSwitchRequestAcknowledge"
    assert dec_ps_ack["amf_ue_ngap_id"] == 50
    assert dec_ps_ack["ran_ue_ngap_id"] == 20
    assert len(dec_ps_ack["pdu_sessions_switched"]) == 1
    assert dec_ps_ack["pdu_sessions_switched"][0]["upf_ip"] == "127.0.0.10"

    # 3. Write to PCAPNG and inspect via Wireshark / tshark
    pcap_path = str(tmp_path / "xnap_ngap_ho.pcapng")
    writer = PcapNGWriter(pcap_path)
    src_ip = [127, 0, 0, 2]
    dst_ip = [127, 0, 0, 3]
    amf_ip = [127, 0, 0, 1]

    # XnAP frames (PPID 61)
    writer.write_pkt(1, sctp(src_ip, dst_ip, 38422, 38422, 61, ho_req), ts_ms=10)
    writer.write_pkt(1, sctp(dst_ip, src_ip, 38422, 38422, 61, ho_ack), ts_ms=20)
    writer.write_pkt(1, sctp(src_ip, dst_ip, 38422, 38422, 61, sn_trans), ts_ms=30)
    writer.write_pkt(1, sctp(dst_ip, src_ip, 38422, 38422, 61, ue_rel), ts_ms=70)

    # NGAP frames (PPID 60)
    writer.write_pkt(1, sctp(dst_ip, amf_ip, 38412, 38412, 60, ps_req), ts_ms=40)
    writer.write_pkt(1, sctp(amf_ip, dst_ip, 38412, 38412, 60, ps_ack), ts_ms=50)
    writer.close()

    tshark_path = r"D:\Tools\Wireshark\tshark.exe"
    if os.path.exists(tshark_path):
        res_mal = subprocess.run([tshark_path, "-r", pcap_path, "-Y", "_ws.malformed"], capture_output=True, text=True)
        assert res_mal.stdout.strip() == "", f"Malformed packets detected in tshark: {res_mal.stdout}"

        res_v = subprocess.run([tshark_path, "-r", pcap_path], capture_output=True, text=True)
        output = res_v.stdout
        assert "HandoverRequest" in output
        assert "HandoverRequestAcknowledge" in output
        assert "SNStatusTransfer" in output
        assert "UEContextRelease" in output
        assert "PathSwitchRequest" in output


def test_2_k_gnb_star_horizontal_key_derivation():
    """Test 2: Cryptographic separation & horizontal key derivation (K_gNB*) per TS 33.501 Annex A.11."""
    # 1. Base key at source gNB (PCI=101)
    k_amf = bytes.fromhex("11" * 32)
    source_k_gnb = derive_k_gnb(k_amf=k_amf, count=0, access_type=1)

    source_k_rrc_enc = derive_k_rrc_enc(source_k_gnb, 2)
    source_k_rrc_int = derive_k_rrc_int(source_k_gnb, 2)
    source_k_up_enc = derive_k_up_enc(source_k_gnb, 2)
    source_k_up_int = derive_k_up_int(source_k_gnb, 2)

    # 2. Derive K_gNB* for target gNB (PCI=102, ARFCN=640000)
    target_pci = 102
    target_arfcn = 640000
    target_k_gnb_star = derive_k_gnb_star(source_k_gnb, target_pci, target_arfcn)

    assert len(target_k_gnb_star) == 32
    assert target_k_gnb_star != source_k_gnb, "K_gNB* must not equal source K_gNB"

    # Derive target AS keys
    target_k_rrc_enc = derive_k_rrc_enc(target_k_gnb_star, 2)
    target_k_rrc_int = derive_k_rrc_int(target_k_gnb_star, 2)
    target_k_up_enc = derive_k_up_enc(target_k_gnb_star, 2)
    target_k_up_int = derive_k_up_int(target_k_gnb_star, 2)

    # All target keys must differ from source keys
    assert target_k_rrc_enc != source_k_rrc_enc
    assert target_k_rrc_int != source_k_rrc_int
    assert target_k_up_enc != source_k_up_enc
    assert target_k_up_int != source_k_up_int

    # Determinism: same parameters yield same key
    assert derive_k_gnb_star(source_k_gnb, target_pci, target_arfcn) == target_k_gnb_star

    # Different target PCI or ARFCN yields completely different key
    assert derive_k_gnb_star(source_k_gnb, 103, target_arfcn) != target_k_gnb_star
    assert derive_k_gnb_star(source_k_gnb, target_pci, 650000) != target_k_gnb_star


def test_3_xn_handover_signaling_sequence(tmp_path):
    """Test 3: Complete Xn Handover signaling sequence across Source gNB, Target gNB, UE, and AMF."""
    clock = LocalClock()
    clock.on_tick(100)

    pcap_path = str(tmp_path / "xn_ho_signaling.pcapng")
    writer = PcapNGWriter(pcap_path)

    # 1. Setup Source gNB (PCI 101) and Target gNB (PCI 102)
    gnb_source = GnbRrcConnController(cell_id="gnb101", pci=101, clock=clock, ip="127.0.0.2")
    gnb_target = GnbRrcConnController(cell_id="gnb102", pci=102, clock=clock, ip="127.0.0.3")

    gnb_source.trace_collector = writer
    gnb_target.trace_collector = writer

    gnb_source.register_xn_peer(102, gnb_target)
    gnb_target.register_xn_peer(101, gnb_source)

    # 2. Setup mock AMF handler for Target gNB PathSwitch
    amf_received_path_switch = []

    def mock_amf_handler(req_bytes: bytes) -> bytes:
        amf_received_path_switch.append(req_bytes)
        req = decode_path_switch_request(req_bytes)
        return encode_path_switch_request_ack(
            amf_ue_ngap_id=req["amf_ue_ngap_id"],
            ran_ue_ngap_id=req["ran_ue_ngap_id"],
            pdu_sessions_switched=[{"pdu_session_id": 1, "upf_ip": "127.0.0.10", "upf_teid": b"\x00\x00\x00\x01"}],
            ncc=0,
            nh_key=b"\x55" * 32,
            sst=1,
        )

    gnb_target.amf_handler = mock_amf_handler

    # 3. Setup UE connected on Source gNB
    ue_air = LoopbackAirClient()
    ue = UeRrcConnController(ue_id="ue1", pci=101, clock=clock, air_client=ue_air)
    source_c_rnti = 0x4602
    source_k_gnb = b"\x33" * 32
    ue.c_rnti = source_c_rnti
    ue.state = STATE_RRC_CONNECTED
    ue.k_gnb = source_k_gnb
    ue.k_rrc_enc = derive_k_rrc_enc(source_k_gnb, 2)
    ue.k_rrc_int = derive_k_rrc_int(source_k_gnb, 2)
    ue.k_up_enc = derive_k_up_enc(source_k_gnb, 2)
    ue.k_up_int = derive_k_up_int(source_k_gnb, 2)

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

    # Setup context at Source gNB
    source_srb1 = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
    source_srb1.set_security(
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
        "k_gnb": source_k_gnb,
        "k_rrc_enc": ue.k_rrc_enc,
        "k_rrc_int": ue.k_rrc_int,
        "k_up_enc": ue.k_up_enc,
        "k_up_int": ue.k_up_int,
        "srb1_pdcp": source_srb1,
        "amf_ue_ngap_id": 50,
        "ran_ue_ngap_id": source_c_rnti,
        "pdu_session_id": 1,
    }

    # Interconnect air client to deliver UE messages to target gNB
    ue_reconf_complete_sent = []

    def custom_send(msg):
        ue_air.sent_messages.append(msg)
        if msg.get("channel") == "nr-rrc.ul.dcch":
            ue_reconf_complete_sent.append(msg)
            # Deliver to target gNB
            gnb_target.handle_incoming_message(msg)

    ue_air.send = custom_send

    # 4. Execute Xn Handover from Source gNB to Target gNB (PCI 102)
    clock.on_tick(200)
    ho_result = gnb_source.initiate_xn_handover(source_c_rnti=source_c_rnti, target_pci=102)

    assert ho_result is not None
    target_c_rnti = ho_result["target_c_rnti"]
    assert target_c_rnti != source_c_rnti

    # Target gNB prepared context
    assert target_c_rnti in gnb_target.ue_contexts
    target_ctx = gnb_target.ue_contexts[target_c_rnti]
    assert target_ctx["handover_state"] == "PREPARED"
    assert target_ctx["k_gnb"] == ho_result["k_gnb_star"]

    # 5. UE receives RRCReconfiguration and processes it
    clock.on_tick(250)
    # Simulate delivery of RRCReconfiguration container over Uu to UE
    enc_rrc = source_srb1.send(ho_result["rrc_container"])
    ue.handle_incoming_message({
        "msg_type": "DL_DCCH_MESSAGE",
        "c_rnti": source_c_rnti,
        "channel": "nr-rrc.dl.dcch",
        "pdcp_pdu": enc_rrc.hex(),
    })

    # UE state after handover
    assert ue.pci == 102, f"UE PCI should be 102, got {ue.pci}"
    assert ue.c_rnti == target_c_rnti, f"UE C-RNTI should be 0x{target_c_rnti:04x}, got 0x{ue.c_rnti:04x}"
    assert ue.k_gnb == ho_result["k_gnb_star"], "UE K_gNB* must match derived key"

    # 6. Verify Target gNB received RRCReconfigurationComplete and completed handover
    assert len(ue_reconf_complete_sent) == 1
    assert target_ctx["handover_state"] == "COMPLETED"

    # 7. Verify PathSwitchRequest was sent to AMF and acknowledged
    assert len(amf_received_path_switch) == 1
    assert target_ctx.get("path_switch_ack_received") is True

    # 8. Verify Source gNB released UE context following UEContextRelease
    assert source_c_rnti not in gnb_source.ue_contexts, "Source gNB should release old UE context"

    writer.close()

    # 9. Tshark verification of entire exchange
    tshark_path = r"D:\Tools\Wireshark\tshark.exe"
    if os.path.exists(tshark_path):
        res_mal = subprocess.run([tshark_path, "-r", pcap_path, "-Y", "_ws.malformed"], capture_output=True, text=True)
        assert res_mal.stdout.strip() == "", f"Malformed packets in handover trace: {res_mal.stdout}"


def test_4_data_forwarding_zero_packet_loss():
    """Test 4: Downlink data forwarding over Xn during handover with zero packet loss."""
    clock = LocalClock()
    clock.on_tick(100)

    gnb_source = GnbRrcConnController(cell_id="gnb101", pci=101, clock=clock, ip="127.0.0.2")
    gnb_target = GnbRrcConnController(cell_id="gnb102", pci=102, clock=clock, ip="127.0.0.3")
    gnb_source.register_xn_peer(102, gnb_target)
    gnb_target.register_xn_peer(101, gnb_source)

    ue_air = LoopbackAirClient()
    ue = UeRrcConnController(ue_id="ue1", pci=101, clock=clock, air_client=ue_air)
    source_c_rnti = 0x4602
    source_k_gnb = b"\x44" * 32
    ue.c_rnti = source_c_rnti
    ue.state = STATE_RRC_CONNECTED
    ue.k_gnb = source_k_gnb
    ue.k_rrc_enc = derive_k_rrc_enc(source_k_gnb, 2)
    ue.k_rrc_int = derive_k_rrc_int(source_k_gnb, 2)
    ue.k_up_enc = derive_k_up_enc(source_k_gnb, 2)
    ue.k_up_int = derive_k_up_int(source_k_gnb, 2)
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

    source_srb1 = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
    source_srb1.set_security(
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
        "k_gnb": source_k_gnb,
        "k_rrc_enc": ue.k_rrc_enc,
        "k_rrc_int": ue.k_rrc_int,
        "k_up_enc": ue.k_up_enc,
        "k_up_int": ue.k_up_int,
        "srb1_pdcp": source_srb1,
        "amf_ue_ngap_id": 50,
        "ran_ue_ngap_id": source_c_rnti,
        "pdu_session_id": 1,
    }

    dl_packets_received_by_ue = []

    def custom_send(msg):
        if msg.get("msg_type") == "DL_DATA":
            dl_packets_received_by_ue.append(bytes.fromhex(msg["data"]))
        elif msg.get("channel") == "nr-rrc.ul.dcch":
            gnb_target.handle_incoming_message(msg)

    ue_air.send = custom_send
    target_air = LoopbackAirClient()
    target_air.send = custom_send
    gnb_target.air_client = target_air

    # 1. Initiate Xn Handover preparation
    ho_result = gnb_source.initiate_xn_handover(source_c_rnti=source_c_rnti, target_pci=102)
    target_c_rnti = ho_result["target_c_rnti"]

    # 2. While UE is executing handover, 3 DL user plane packets arrive at Source gNB
    pkts = [b"DL_PACKET_#1", b"DL_PACKET_#2", b"DL_PACKET_#3"]
    for p in pkts:
        forwarded = gnb_source.forward_user_plane_data(source_c_rnti, p)
        assert forwarded is True, "Source gNB must forward DL packet over Xn during handover"

    # Verify packets are safely buffered at Target gNB, not lost
    target_ctx = gnb_target.ue_contexts[target_c_rnti]
    assert len(target_ctx.get("forwarded_dl_packets", [])) == 3
    assert len(dl_packets_received_by_ue) == 0, "Packets must wait until UE connects to Target cell"

    # 3. UE connects to Target gNB by delivering RRCReconfigurationComplete
    enc_rrc = source_srb1.send(ho_result["rrc_container"])
    ue.handle_incoming_message({
        "msg_type": "DL_DCCH_MESSAGE",
        "c_rnti": source_c_rnti,
        "channel": "nr-rrc.dl.dcch",
        "pdcp_pdu": enc_rrc.hex(),
    })

    # 4. Target gNB flushes buffer: all 3 packets are delivered to UE
    assert len(dl_packets_received_by_ue) == 3
    assert dl_packets_received_by_ue == pkts, "Packets must be delivered in exact sequence without loss"


def test_5_post_handover_end_to_end_traffic():
    """Test 5: Seamless user plane traffic flow directly through Target gNB after handover."""
    clock = LocalClock()
    clock.on_tick(100)

    gnb_source = GnbRrcConnController(cell_id="gnb101", pci=101, clock=clock, ip="127.0.0.2")
    gnb_target = GnbRrcConnController(cell_id="gnb102", pci=102, clock=clock, ip="127.0.0.3")
    gnb_source.register_xn_peer(102, gnb_target)
    gnb_target.register_xn_peer(101, gnb_source)

    def mock_amf_handler(req_bytes: bytes) -> bytes:
        req = decode_path_switch_request(req_bytes)
        return encode_path_switch_request_ack(
            amf_ue_ngap_id=req["amf_ue_ngap_id"],
            ran_ue_ngap_id=req["ran_ue_ngap_id"],
            pdu_sessions_switched=[{"pdu_session_id": 1, "upf_ip": "127.0.0.10", "upf_teid": b"\x00\x00\x00\x01"}],
            ncc=0,
            nh_key=b"\x55" * 32,
            sst=1,
        )

    gnb_target.amf_handler = mock_amf_handler

    ue_air = LoopbackAirClient()
    ue = UeRrcConnController(ue_id="ue1", pci=101, clock=clock, air_client=ue_air)
    source_c_rnti = 0x4602
    source_k_gnb = b"\x77" * 32
    ue.c_rnti = source_c_rnti
    ue.state = STATE_RRC_CONNECTED
    ue.k_gnb = source_k_gnb
    ue.k_rrc_enc = derive_k_rrc_enc(source_k_gnb, 2)
    ue.k_rrc_int = derive_k_rrc_int(source_k_gnb, 2)
    ue.k_up_enc = derive_k_up_enc(source_k_gnb, 2)
    ue.k_up_int = derive_k_up_int(source_k_gnb, 2)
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

    source_srb1 = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
    source_srb1.set_security(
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
        "k_gnb": source_k_gnb,
        "k_rrc_enc": ue.k_rrc_enc,
        "k_rrc_int": ue.k_rrc_int,
        "k_up_enc": ue.k_up_enc,
        "k_up_int": ue.k_up_int,
        "srb1_pdcp": source_srb1,
        "amf_ue_ngap_id": 50,
        "ran_ue_ngap_id": source_c_rnti,
        "pdu_session_id": 1,
    }

    traffic_received = []

    def custom_send(msg):
        if msg.get("msg_type") == "DL_DATA":
            traffic_received.append(bytes.fromhex(msg["data"]))
        elif msg.get("channel") == "nr-rrc.ul.dcch":
            gnb_target.handle_incoming_message(msg)

    ue_air.send = custom_send
    target_air = LoopbackAirClient()
    target_air.send = custom_send
    gnb_target.air_client = target_air

    # Complete Handover
    ho_result = gnb_source.initiate_xn_handover(source_c_rnti=source_c_rnti, target_pci=102)
    target_c_rnti = ho_result["target_c_rnti"]

    enc_rrc = source_srb1.send(ho_result["rrc_container"])
    ue.handle_incoming_message({
        "msg_type": "DL_DCCH_MESSAGE",
        "c_rnti": source_c_rnti,
        "channel": "nr-rrc.dl.dcch",
        "pdcp_pdu": enc_rrc.hex(),
    })

    # Post-handover: Target gNB receives DL user packet directly from UPF
    post_ho_pkt = b"POST_HANDOVER_DIRECT_DOWNLINK_TRAFFIC"
    gnb_target.receive_forwarded_data(target_c_rnti, post_ho_pkt)

    assert post_ho_pkt in traffic_received, "Traffic after handover must flow directly via Target gNB"
    # Source context must be gone
    assert source_c_rnti not in gnb_source.ue_contexts
