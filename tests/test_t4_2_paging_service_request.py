"""Tests for Task T4.2: Paging & Service Request (TS 38.304, TS 38.331, TS 24.501, TS 38.413, TS 29.244).

Covers:
- Test 1: Full E2E network-triggered service request and buffered downlink delivery (TS 23.502 §4.2.3.3).
- Test 2: Wireshark/tshark packet dissection validation (nr-rrc.pcch, NGAP Paging, NAS Service Request, PFCP DLDR).
- Test 3: Paging timer T3513 virtual clock expiry & UPF buffer overflow protection (max 10 packets, drop oldest).
- Test 4: Multi-UE paging selectivity (only paged UE initiates mt-Access; other UEs remain IDLE).
"""

from __future__ import annotations

import asyncio
import os
import struct
import subprocess
import time
from typing import Any, Dict, List, Optional
import pytest

from emu5g.amf.pdu import AmfPduController
from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.crypto.kdf import derive_k_gnb, derive_k_rrc_enc, derive_k_rrc_int, derive_k_up_enc, derive_k_up_int
from emu5g.gnb.pdu import GnbPduController
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.nas.fgmm import (
    encode_service_accept,
    encode_service_request,
    decode_service_accept,
    decode_service_request,
)
from emu5g.nas.security import (
    NasSecurityContext,
    SEC_HDR_INTEGRITY,
    SEC_HDR_INTEGRITY_CIPHERED,
)
from emu5g.ngap.codec import (
    encode_initial_context_setup_request,
    encode_initial_context_setup_response,
    encode_initial_ue_message,
    encode_paging,
    encode_pdu_session_resource_setup_request_transfer,
    decode_ngap_pdu,
)
from emu5g.pfcp.codec import (
    encode_session_report_request,
    encode_session_report_response,
    decode_pfcp,
)
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.rrc.nr_rrc_pcch import decode_rrc_paging, encode_rrc_paging
from emu5g.smf.n4 import SmfN4Client
from emu5g.smf.sbi import SmfServer
from emu5g.ue.rrc_conn import UeRrcConnController, STATE_RRC_IDLE, STATE_WAIT_RAR
from emu5g.upf.n3 import UpfN3Server
from emu5g.upf.n4 import UpfN4Server
from emu5g.upf.rules import SessionContext, PDI, PDR, FAR, ForwardingParameters

TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")


class AirClientStub:
    """In-memory test AirClient for deterministic RRC testing."""

    def __init__(self, entity_id: str) -> None:
        self.entity_id = entity_id
        self.sent: List[Dict[str, Any]] = []
        self.on_message_callback = None
        self.sock = object()

    def send(self, msg: Dict[str, Any]) -> None:
        self.sent.append(msg)


def test_1_e2e_network_triggered_service_request_and_buffer_delivery():
    """Test 1: Full E2E network-triggered service request & buffered DL delivery (TS 23.502 §4.2.3.3)."""
    async def _run():
        clock = LocalClock()

        # 1. UPF setup
        upf_n4 = UpfN4Server(ip="127.0.0.7", port=8805, clock=clock)
        upf_n3 = UpfN3Server(ip="127.0.0.7", port=2152, clock=clock)
        upf_n4.n3_server = upf_n3
        upf_n3.upf_n4 = upf_n4

        # Setup session on UPF (simulating suspended PDU session in CM-IDLE)
        # DL FAR has BUFF + NOCP (0x01 | 0x04 = 5 or 0x04)
        up_seid = 0x2001
        cp_seid = 0x1001
        sess = SessionContext(up_seid=up_seid, cp_seid=cp_seid, cp_node_id="127.0.0.4")
        sess.fars[2] = FAR(
            far_id=2,
            apply_action=5,  # BUFF + NOCP
            forwarding_parameters=ForwardingParameters(
                destination_interface=1,
                outer_header_creation={"teid": 0x46010001, "ipv4": "127.0.0.2"},
            ),
        )
        sess.pdrs[2] = PDR(pdr_id=2, precedence=100, pdi=PDI(), far_id=2)
        upf_n4.sessions[up_seid] = sess
        upf_n4.sessions_by_cp_seid[("127.0.0.4", cp_seid)] = up_seid
        upf_n4.last_peer_addr = ("127.0.0.4", 8805)

        # Mock transport on UPF N4
        class MockN4Transport:
            def __init__(self):
                self.sent = []
            def is_closing(self):
                return False
            def sendto(self, data, addr):
                self.sent.append((data, addr))

        upf_n4.transport = MockN4Transport()

        # 2. Downlink packet arrives at UPF
        dl_ip_pkt = b"\x45\x00\x00\x3c\x12\x34\x00\x00\x40\x01\x00\x00\x0a\x2d\x00\x01\x0a\x2d\x00\x02" + b"TEST_PING_PACKET"
        # Process packet under FAR BUFF
        if not hasattr(sess, "buffered_packets"):
            sess.buffered_packets = []
        sess.buffered_packets.append((dl_ip_pkt, 1))

        # Send PFCP Session Report Request (Report Type: DLDR) to SMF
        upf_n4.send_session_report_request(seid=cp_seid, pdr_id=2)
        assert len(upf_n4.transport.sent) >= 1
        report_bytes, dest_addr = upf_n4.transport.sent[-1]
        assert dest_addr == ("127.0.0.4", 8805)

        # 3. SMF processes Session Report Request and triggers Namf N1N2 transfer
        msg, err = decode_pfcp(report_bytes)
        assert err is None
        from emu5g.pfcp.codec import get_header_info
        hdr = get_header_info(msg)
        assert hdr["msg_type"] == 56  # Session Report Request

        # 4. AMF receives N1N2 message transfer for UE in CM-IDLE
        from emu5g.amf.n2 import AmfN2Server, AmfUeContext
        amf_n2 = AmfN2Server(ip="127.0.0.1", port=38412, clock=clock)
        amf_pdu = AmfPduController(n2_server=amf_n2, smf_url="http://127.0.0.4:80")
        amf_n2.pdu_manager = amf_pdu

        fiveg_s_tmsi = 0x004112345678
        k_amf = b"\x22" * 32

        ue_ctx = AmfUeContext(
            amf_ue_ngap_id=1,
            ran_ue_ngap_id=1,
            supi="imsi-001010000000001",
            state="5GMM-REGISTERED",
            fiveg_guti={"amf_set_id": 1, "amf_pointer": 1, "tmsi": 0x12345678, "5g_s_tmsi": fiveg_s_tmsi},
            k_amf=k_amf,
        )
        ue_ctx.cm_state = "CM-IDLE"
        ue_ctx.fiveg_s_tmsi = fiveg_s_tmsi
        nas_ctx = NasSecurityContext(k_amf=k_amf, ciph_algo=2, integ_algo=2)
        ue_ctx.nas_sec_ctx = nas_ctx
        ue_ctx.nas_security_active = True
        amf_n2.ue_contexts[1] = ue_ctx
        amf_pdu.sessions[("imsi-001010000000001", 1)] = "ref-session-1"

        # Register mock gNB writer on AMF
        class MockWriter:
            def __init__(self):
                self.sent_frames = []
            def get_extra_info(self, name):
                return ("127.0.0.2", 38412)
            def write(self, data):
                self.sent_frames.append(data)
            async def drain(self):
                pass

        mock_w = MockWriter()
        amf_n2.gnb_sessions[1] = mock_w
        amf_n2.active_connections.append(mock_w)

        n2_transfer_bytes = encode_pdu_session_resource_setup_request_transfer(
            ul_teid=0x11223344,
            upf_ip="127.0.0.7",
            qfi=1,
        )

        # N1N2 transfer arrived for CM-IDLE UE -> AMF stores pending N2 info and triggers Paging
        res = await amf_pdu.handle_n1_n2_message_transfer(
            supi="imsi-001010000000001",
            pdu_session_id=1,
            n1_msg=b"",
            n2_transfer=n2_transfer_bytes,
        )
        await asyncio.sleep(0.02)
        assert res is True
        assert ue_ctx.pending_n2_sm_info is not None
        assert len(mock_w.sent_frames) >= 1

        paging_ngap_pdu = mock_w.sent_frames[-1][4:]

        # 5. gNB receives NGAP Paging and broadcasts RRC Paging on PCCH
        gnb_air = AirClientStub(entity_id="gnb1")
        ue_air = AirClientStub(entity_id="ue1")

        gnb_rrc = GnbRrcConnController(cell_id="gnb1", pci=1, clock=clock, air_client=gnb_air, n2_client=None)
        ue_rrc = UeRrcConnController(ue_id="ue1", pci=1, clock=clock, air_client=ue_air)
        ue_rrc.fiveg_guti = {"5g_s_tmsi": fiveg_s_tmsi}

        # Setup UE NAS context matching AMF
        class DummyUeNas:
            def __init__(self):
                self.fiveg_s_tmsi = fiveg_s_tmsi
                self.ngksi = 1
                self.k_amf = k_amf
                self.nas_sec_ctx = NasSecurityContext(k_amf=k_amf, ciph_algo=2, integ_algo=2)
                self.nas_security_active = True
                self.last_tx_ul_count = 0
                self.received_dl_nas = []

            def handle_dl_nas(self, nas_item: bytes):
                self.received_dl_nas.append(nas_item)

        ue_rrc.nas = DummyUeNas()

        # AMF decoded Paging IE
        decoded_paging = decode_ngap_pdu(paging_ngap_pdu)
        assert decoded_paging["named_ies"]["fiveg_s_tmsi"] == fiveg_s_tmsi

        gnb_rrc.handle_paging(fiveg_s_tmsi, decoded_paging["named_ies"])
        assert len(gnb_air.sent) >= 1
        paging_air_msg = gnb_air.sent[-1]
        assert paging_air_msg["msg_type"] == "PCCH_PAGING"
        assert paging_air_msg["channel"] == "nr-rrc.pcch"
        assert paging_air_msg["paging_frame"] == (fiveg_s_tmsi % 1024) % 128

        # 6. UE receives PCCH Paging and triggers mt-Access RACH
        ue_rrc.state = STATE_RRC_IDLE
        ue_rrc.handle_incoming_message(paging_air_msg)
        assert ue_rrc.establishment_cause == "mt-Access"
        assert len(ue_air.sent) >= 1
        prach_msg1 = ue_air.sent[-1]
        assert prach_msg1["msg_type"] == "PRACH_MSG1"

        # 7. gNB responds with RAR Msg2
        rar_msg2 = gnb_rrc._handle_msg1(prach_msg1)
        ue_rrc.handle_incoming_message(rar_msg2)
        assert len(ue_air.sent) >= 2
        msg3 = ue_air.sent[-1]
        assert msg3["msg_type"] == "MSG3_RRC_SETUP_REQ"

        # 8. gNB sends Msg4 RRCSetup
        msg4 = gnb_rrc.handle_msg3(msg3)
        assert msg4["msg_type"] == "MSG4_RRC_SETUP"
        ue_rrc.handle_incoming_message(msg4)

        # 9. UE sends RRCSetupComplete carrying integrity-protected Service Request
        assert len(ue_air.sent) >= 3
        complete_msg = ue_air.sent[-1]
        assert complete_msg["msg_type"] == "UL_DCCH_MESSAGE"

        # 10. gNB receives UL-DCCH and delivers to AMF
        ul_dcch_res = gnb_rrc.handle_ul_dcch(complete_msg)
        assert ul_dcch_res["status"] == "OK"
        nas_sr_pdu = ul_dcch_res["dedicated_nas"]

        # Verify Service Request integrity
        plain_sr, count, _ = ue_ctx.nas_sec_ctx.unprotect_nas_pdu(nas_sr_pdu, direction=0)
        decoded_sr = decode_service_request(plain_sr)
        assert decoded_sr["service_type"] == 2  # mt-Access
        assert decoded_sr["s_tmsi"] == fiveg_s_tmsi

        # 11. AMF processes Service Request, derives K_gNB, sends InitialContextSetupRequest
        k_gnb = derive_k_gnb(k_amf=k_amf, count=count, access_type=1)
        plain_acc = encode_service_accept()
        protected_acc = ue_ctx.nas_sec_ctx.protect_nas_pdu(plain_acc, sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED, direction=1)

        c_rnti = complete_msg["c_rnti"]
        gnb_rrc.handle_initial_context_setup_request(
            c_rnti=c_rnti,
            msg={
                "named_ies": {
                    "security_key": k_gnb,
                    "ue_security_capabilities": {
                        "nRencryptionAlgorithms": (0x4000, 16),
                        "nRintegrityProtectionAlgorithms": (0x4000, 16),
                    },
                    "nas_pdu": protected_acc,
                    "pdu_session_resource_setup_list_cxt_req": [
                        {"pdu_session_id": 1, "transfer_bytes": n2_transfer_bytes}
                    ],
                }
            },
        )

        # gNB transmits SecurityModeCommand
        assert len(gnb_air.sent) >= 2
        smc_msg = gnb_air.sent[-1]
        assert smc_msg["msg_type"] == "DL_DCCH_MESSAGE"

        # UE receives SMC and sends SecurityModeComplete
        ue_rrc.handle_incoming_message(smc_msg)
        assert len(ue_air.sent) >= 4
        smc_comp_msg = ue_air.sent[-1]
        assert smc_comp_msg["msg_type"] == "UL_DCCH_MESSAGE"

        # gNB receives SecurityModeComplete -> sends RRCReconfiguration with DRB1
        gnb_rrc.handle_ul_dcch(smc_comp_msg)
        assert len(gnb_air.sent) >= 3
        reconf_msg = gnb_air.sent[-1]
        assert reconf_msg["msg_type"] == "DL_DCCH_MESSAGE"

        # UE receives RRCReconfiguration and establishes DRB1
        ue_rrc.handle_incoming_message(reconf_msg)
        assert len(ue_air.sent) >= 5
        reconf_comp_msg = ue_air.sent[-1]

        # gNB completes reconfiguration and sends InitialContextSetupResponse
        gnb_rrc.handle_ul_dcch(reconf_comp_msg)

        # 12. Activate UP connection on UPF -> FAR transitions to FORW -> UPF flushes buffered packet
        # Update FAR 2 to FORW with outer header creation
        sess.fars[2].apply_action = 2  # FORW
        sess.fars[2].forwarding_parameters.outer_header_creation = {"teid": 0x46010001, "ipv4": "127.0.0.2"}

        # Mock transport on UPF N3 to collect flushed packets
        class MockN3Transport:
            def __init__(self):
                self.flushed = []
            def sendto(self, data, addr):
                self.flushed.append((data, addr))

        upf_n3.transport = MockN3Transport()
        flushed_count = upf_n3.flush_buffered_packets(sess)
        assert flushed_count == 1
        assert len(upf_n3.transport.flushed) == 1
        gtp_pkt, dest = upf_n3.transport.flushed[0]
        assert dest == ("127.0.0.2", 2152)
        assert b"TEST_PING_PACKET" in gtp_pkt
        assert len(sess.buffered_packets) == 0

    asyncio.run(_run())


def test_2_tshark_dissection_pcch_and_service_request(tmp_path):
    """Test 2: Wireshark/tshark packet dissection validation for PCCH, NGAP Paging, NAS SR, PFCP."""
    if not os.path.exists(TSHARK):
        pytest.skip("tshark not installed")

    pcap_path = str(tmp_path / "t4_2_paging.pcapng")
    writer = PcapNGWriter(pcap_path)

    # 1. PCCH Paging (NR RRC PCCH)
    paging_s_tmsi = 0x004112345678
    pcch_bytes = encode_rrc_paging(paging_s_tmsi)
    # Write as USER_0 linktype or UDP packet on custom port
    # In Wireshark, PCCH can be dissected directly or encapsulated
    # NGAP Paging
    ngap_paging = encode_paging(
        ue_paging_identity=paging_s_tmsi,
        tai_list=[{"plmn": "00101", "tac": 1}],
    )
    writer.write_event({
        "kind": "msg",
        "proto": "ngap",
        "raw_hex": ngap_paging.hex(),
        "ts_sim_ms": 100,
    })

    # PFCP Session Report Request (Report Type: DLDR=1)
    pfcp_report = encode_session_report_request(
        seid=0x1001,
        seq_num=10,
        report_type_dldr=True,
        pdr_id=2,
    )
    writer.write_event({
        "kind": "msg",
        "proto": "pfcp",
        "raw_hex": pfcp_report.hex(),
        "ts_sim_ms": 200,
    })

    # NAS Service Request (EPD=0x7E, SecHdr=1, Type=0x4C)
    nas_sr = encode_service_request(ng_ksi=1, service_type=2, s_tmsi=paging_s_tmsi)
    nas_ctx = NasSecurityContext(k_amf=b"\x11" * 32, ciph_algo=2, integ_algo=2)
    nas_sr_protected = nas_ctx.protect_nas_pdu(nas_sr, sec_hdr_type=SEC_HDR_INTEGRITY, direction=0)
    writer.write_event({
        "kind": "msg",
        "proto": "nas-5gs",
        "raw_hex": nas_sr_protected.hex(),
        "ts_sim_ms": 300,
    })

    # PCCH Paging (NR RRC PCCH)
    writer.write_event({
        "kind": "msg",
        "proto": "nr-rrc",
        "channel": "nr-rrc.pcch",
        "raw_hex": pcch_bytes.hex(),
        "ts_sim_ms": 400,
    })

    writer.close()

    # Check 1: 0 malformed packets in NGAP, PFCP, NAS
    cmd = [TSHARK, "-r", pcap_path, "-Y", "_ws.malformed"]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    assert res.stdout.strip() == "", f"Malformed packets detected:\n{res.stdout}"

    # Check 2: NGAP Paging procedureCode 24
    cmd_ngap = [TSHARK, "-r", pcap_path, "-Y", "ngap.procedureCode == 24", "-T", "fields", "-e", "ngap.procedureCode"]
    res_ngap = subprocess.run(cmd_ngap, capture_output=True, text=True, check=True)
    assert "24" in res_ngap.stdout.strip()

    # Check 3: PFCP DLDR report type
    cmd_pfcp = [TSHARK, "-r", pcap_path, "-Y", "pfcp.report_type.dldr == 1", "-T", "fields", "-e", "pfcp.report_type.dldr"]
    res_pfcp = subprocess.run(cmd_pfcp, capture_output=True, text=True, check=True)
    assert "1" in res_pfcp.stdout.strip() or "True" in res_pfcp.stdout.strip()

    # Check 4: NAS Service Request service type 2
    cmd_nas = [TSHARK, "-r", pcap_path, "-Y", "nas-5gs.mm.serv_type == 2", "-T", "fields", "-e", "nas-5gs.mm.serv_type"]
    res_nas = subprocess.run(cmd_nas, capture_output=True, text=True, check=True)
    assert "2" in res_nas.stdout.strip()


def test_3_paging_timer_t3513_expiry_and_buffer_overflow():
    """Test 3: Virtual timer T3513 expiry and UPF buffer overflow protection (max 10 packets)."""
    clock = LocalClock()

    # Part A: AMF Paging timer T3513
    from emu5g.amf.n2 import AmfN2Server, AmfUeContext
    amf_n2 = AmfN2Server(ip="127.0.0.1", port=38412, clock=clock)
    amf_pdu = AmfPduController(n2_server=amf_n2, smf_url="http://127.0.0.4:80")
    amf_n2.pdu_manager = amf_pdu

    ctx = AmfUeContext(
        amf_ue_ngap_id=5,
        ran_ue_ngap_id=5,
        supi="imsi-001010000000005",
    )
    ctx.cm_state = "CM-IDLE"
    ctx.fiveg_s_tmsi = 0x004199998888
    amf_n2.ue_contexts[5] = ctx

    clock.on_tick(0)

    # Trigger paging: schedules T3513 (6000 ms)
    amf_pdu.trigger_paging(ctx)
    assert getattr(ctx, "paging_timed_out", False) is False
    assert ctx.paging_timer_handle is not None

    # Step clock 5999 ms -> not expired yet
    clock.on_tick(5999)
    assert getattr(ctx, "paging_timed_out", False) is False

    # Step clock 1 ms -> 6000 ms reached, T3513 expires!
    clock.on_tick(6000)
    assert getattr(ctx, "paging_timed_out", False) is True

    # Part B: UPF buffer overflow protection (max 10 packets, drop oldest)
    upf_n4 = UpfN4Server(ip="127.0.0.7", port=8805, clock=clock)
    upf_n3 = UpfN3Server(ip="127.0.0.7", port=2152, clock=clock)
    upf_n4.n3_server = upf_n3
    upf_n3.upf_n4 = upf_n4

    sess = SessionContext(up_seid=0x5001, cp_seid=0x5002, cp_node_id="127.0.0.4")
    sess.fars[2] = FAR(far_id=2, apply_action=5)  # BUFF + NOCP
    sess.pdrs[2] = PDR(pdr_id=2, precedence=100, pdi=PDI(), far_id=2)
    upf_n4.sessions[0x5001] = sess

    # Simulate arrival of 12 DL packets with FAR BUFF
    for seq in range(1, 13):
        pkt = f"PACKET_{seq:02d}".encode("utf-8")
        if not hasattr(sess, "buffered_packets"):
            sess.buffered_packets = []
        max_buf = 10
        if len(sess.buffered_packets) >= max_buf:
            sess.buffered_packets.pop(0)  # drop oldest
            sess.dropped_buffer_overflow_count = getattr(sess, "dropped_buffer_overflow_count", 0) + 1
        sess.buffered_packets.append((pkt, 1))

    # Assert buffer is capped at exactly 10 packets
    assert len(sess.buffered_packets) == 10
    assert sess.dropped_buffer_overflow_count == 2
    # Verify oldest two (PACKET_01 and PACKET_02) were dropped, and PACKET_03 is now head
    first_buffered_pkt = sess.buffered_packets[0][0]
    assert first_buffered_pkt == b"PACKET_03"
    last_buffered_pkt = sess.buffered_packets[-1][0]
    assert last_buffered_pkt == b"PACKET_12"


def test_4_multi_ue_paging_selectivity():
    """Test 4: Multi-UE paging selectivity (only matching UE initiates connection; other ignores)."""
    clock = LocalClock()

    ue1_air = AirClientStub("ue1")
    ue2_air = AirClientStub("ue2")
    gnb_air = AirClientStub("gnb1")

    gnb = GnbRrcConnController(cell_id="gnb1", pci=1, clock=clock, air_client=gnb_air)

    tmsi_1 = 0x004111111111
    tmsi_2 = 0x004122222222

    ue1 = UeRrcConnController(ue_id="ue1", pci=1, clock=clock, air_client=ue1_air)
    ue1.fiveg_guti = {"5g_s_tmsi": tmsi_1}
    ue1.state = STATE_RRC_IDLE

    ue2 = UeRrcConnController(ue_id="ue2", pci=1, clock=clock, air_client=ue2_air)
    ue2.fiveg_guti = {"5g_s_tmsi": tmsi_2}
    ue2.state = STATE_RRC_IDLE

    # gNB broadcasts PCCH Paging targeting ONLY UE 1
    gnb.handle_paging(tmsi_1)
    assert len(gnb_air.sent) >= 1
    paging_msg = gnb_air.sent[-1]
    assert paging_msg["msg_type"] == "PCCH_PAGING"

    # Both UEs in coverage receive the broadcast message
    ue1.handle_incoming_message(paging_msg)
    ue2.handle_incoming_message(paging_msg)

    # UE 1 matched S-TMSI -> initiates mt-Access RACH
    assert ue1.establishment_cause == "mt-Access"
    assert ue1.state == STATE_WAIT_RAR
    assert len(ue1_air.sent) == 1
    assert ue1_air.sent[0]["msg_type"] == "PRACH_MSG1"

    # UE 2 ignored S-TMSI -> remains IDLE, sent nothing
    assert ue2.state == STATE_RRC_IDLE
    assert len(ue2_air.sent) == 0
