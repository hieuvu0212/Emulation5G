"""Tests for Task T1.2: RRCSetupComplete carrying Registration Request (TS 38.331 and TS 24.501).

Verifies:
1. Codec NAS 5GMM Registration Request with SUCI null-scheme and UE Security Capability.
   Tshark verification: nas-5gs.mm.message_type == 0x41, nas-5gs.mm.suci.msin == MSIN.
2. Codec RRCSetupComplete UPER: selectedPLMN-Identity == 1, dedicatedNAS-Message.
   registeredAMF and ng-5G-S-TMSI absent on initial registration; present when 5G-GUTI available.
3. End-to-end integration: Camped UE -> RACH -> RRCSetup -> RRCSetupComplete -> gNB queues NAS for AMF.
4. T3510 virtual timer lifecycle (15 seconds per TS 24.501 §10.2).
5. Defensive handling: oversized (>9000 bytes) and malformed UL-DCCH PDUs handled safely without crashing.
"""

from binascii import unhexlify
import os
import socket
import subprocess
import tempfile
import time
import pytest

from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.gnb.broadcast import GnbBroadcaster
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.nas.fgmm import build_registration_request, decode_registration_request
from emu5g.nas.suci import build_suci_null, parse_suci
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.radio.air import AirProcess, AirClient
from emu5g.rrc.cell_selection import STATE_CAMPED_NORMALLY
from emu5g.rrc.nr_rrc_dcch import decode_rrc_setup_complete, encode_rrc_setup_complete
from emu5g.ue.idle import UeIdleController
from emu5g.ue.rrc_conn import (
    STATE_RRC_CONNECTED,
    UeRrcConnController,
)

TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FakeAirClient:
    """Mock connected AirClient for unit tests."""
    def __init__(self, entity_id: str = "ue1") -> None:
        self.entity_id = entity_id
        self.sent = []
        self.on_message_callback = None
        self.sock = object()

    def send(self, msg: dict) -> None:
        self.sent.append(msg)

    def close(self) -> None:
        pass


def wait(cond, t=3.0):
    end = time.time() + t
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def test_1_codec_nas_registration_request_and_suci(tmp_path):
    """Test 1: Registration Request encodes 4 mandatory IEs and validates with tshark."""
    mcc, mnc, msin = "001", "01", "0000000001"
    raw_nas = build_registration_request(mcc=mcc, mnc=mnc, msin=msin, ngksi=7, follow_on_req=True)
    assert len(raw_nas) > 10

    # 1. Decode with project dissector
    decoded = decode_registration_request(raw_nas)
    assert decoded["msg_type"] == 65  # 0x41 Registration Request
    assert decoded["sec_hdr"] == 0   # Plain NAS
    assert decoded["ngksi"] == 7
    assert decoded["for_bit"] is True
    assert decoded["reg_type"] == 1  # Initial registration

    suci = decoded["suci"]
    assert suci["mcc"] == mcc
    assert suci["mnc"] == mnc
    assert suci["msin"] == msin
    assert suci["scheme_id"] == 0  # Null-scheme

    sec_cap = decoded["ue_sec_cap"]
    assert sec_cap["5G-EA0"] is True
    assert sec_cap["5G-EA2_128"] is True
    assert sec_cap["5G-IA2_128"] is True

    # 2. Inspect with tshark
    if os.path.exists(TSHARK):
        pcap_path = str(tmp_path / "nas_reg_req.pcapng")
        writer = PcapNGWriter(pcap_path)
        writer.write_event({
            "kind": "msg",
            "proto": "nas-5gs",
            "name": "Registration request",
            "raw_hex": raw_nas.hex(),
        })
        writer.close()

        res = subprocess.run(
            [
                TSHARK,
                "-r",
                pcap_path,
                "-T",
                "fields",
                "-e",
                "nas-5gs.mm.message_type",
                "-e",
                "nas-5gs.mm.suci.msin",
                "-e",
                "_ws.malformed",
            ],
            capture_output=True,
            text=True,
        )
        assert "0x41" in res.stdout
        assert msin in res.stdout
        assert "Malformed" not in res.stdout


def test_2_codec_rrc_setup_complete_presence_rules():
    """Test 2: RRCSetupComplete presence: registeredAMF omitted for initial reg; present when 5G-GUTI available."""
    sample_nas = b"\x7e\x00\x41\x79\x00"

    # Case A: Initial registration (no 5G-GUTI) -> registeredAMF and s_tmsi must be absent
    raw_initial = encode_rrc_setup_complete(
        tx_id=1,
        selected_plmn_id=1,
        dedicated_nas_bytes=sample_nas,
        registered_amf=None,
        s_tmsi=None,
    )
    dec_initial = decode_rrc_setup_complete(raw_initial)
    assert dec_initial["tx_id"] == 1
    assert dec_initial["selected_plmn_id"] == 1
    assert dec_initial["dedicated_nas_bytes"] == sample_nas
    assert dec_initial["registered_amf"] is None
    assert dec_initial["s_tmsi"] is None

    # Case B: Subsequent registration with existing 5G-GUTI -> registeredAMF present
    guami_data = {
        "plmn": {"mcc": "001", "mnc": "01"},
        "region_id": 1,
        "set_id": 1,
        "pointer": 0,
    }
    raw_subsequent = encode_rrc_setup_complete(
        tx_id=2,
        selected_plmn_id=1,
        dedicated_nas_bytes=sample_nas,
        registered_amf=guami_data,
        s_tmsi=0x123456789ABC,
    )
    dec_subsequent = decode_rrc_setup_complete(raw_subsequent)
    assert dec_subsequent["tx_id"] == 2
    assert dec_subsequent["registered_amf"] is not None
    assert dec_subsequent["s_tmsi"] is not None


def test_3_integration_rrc_setup_to_complete_e2e(tmp_path):
    """Test 3: Full end-to-end integration: Camping -> RACH -> Setup -> Complete -> gNB queues NAS."""
    clock = LocalClock()
    clock.on_tick(0)
    events = []

    pcap_path = str(tmp_path / "t1_2_complete.pcapng")
    writer = PcapNGWriter(pcap_path)

    def on_trace(ev):
        events.append(ev)
        writer.write_event(ev)

    port = free_port()
    ap = AirProcess(host="127.0.0.1", port=port, clock=clock)
    ap.start()
    clients = []

    try:
        # 1. Broadcaster and UE Idle Controller
        ue_idle = UeIdleController(ue_id="ue_t12", clock=clock, position=(50.0, 0.0), trace_callback=on_trace)
        bcast = GnbBroadcaster(cell_id="gnb1", clock=clock, broadcast_callback=ue_idle.handle_broadcast_message, q_rxlevmin_field=-60)
        bcast.start()

        clock.on_tick(0)
        clock.on_tick(200)
        assert ue_idle.state == STATE_CAMPED_NORMALLY

        # 2. gNodeB Controller
        ga = AirClient(entity_id="gnb1", entity_type="gnb", air_port=port, pci=1, local_clock=clock, position=(0.0, 0.0))
        ga.connect(); clients.append(ga)
        gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=ga, trace_callback=on_trace)

        # 3. UE initiates RRC connection over Air
        ua = AirClient(entity_id="ue_t12", entity_type="ue", air_port=port, pci=1, local_clock=clock, position=(50.0, 0.0))
        ua.connect(); clients.append(ua)

        ue_rrc = ue_idle.start_rrc_setup(establishment_cause="mo-Signalling", air_client=ua)
        wait(lambda: ue_rrc.state == STATE_RRC_CONNECTED and len(gnb.nas_uplink_queue) == 1, 2.0)

        # Verify UE state
        assert ue_rrc.state == STATE_RRC_CONNECTED
        assert ue_rrc.fgmm_state == "5GMM-REGISTERED-INITIATED"

        # Verify gNodeB received and queued NAS Registration Request for AMF
        assert len(gnb.nas_uplink_queue) == 1
        nas_item = gnb.nas_uplink_queue[0]
        assert nas_item["c_rnti"] == ue_rrc.c_rnti
        assert len(nas_item["nas_pdu"]) > 0

        # Decoded NAS from gNB queue matches UE's identity
        nas_decoded = decode_registration_request(nas_item["nas_pdu"])
        assert nas_decoded["suci"]["msin"] == ue_rrc.msin
    finally:
        for c in clients:
            try:
                c.close()
            except Exception:
                pass
        ap.stop()
        bcast.stop()

    writer.close()

    # Tshark verification
    if os.path.exists(TSHARK):
        # Frame with RRCSetupComplete
        res = subprocess.run(
            [
                TSHARK,
                "-r",
                pcap_path,
                "-Y",
                "nr-rrc.rrcSetupComplete_element",
                "-T",
                "fields",
                "-e",
                "nr-rrc.selectedPLMN_Identity",
                "-e",
                "_ws.malformed",
            ],
            capture_output=True,
            text=True,
        )
        assert "1" in res.stdout
        assert "Malformed" not in res.stdout


def test_4_t3510_virtual_timer_lifecycle():
    """Test 4: T3510 virtual timer runs for 15 seconds (TS 24.501 §10.2)."""
    clock = LocalClock()
    clock.on_tick(0)
    events = []
    fake_air = FakeAirClient(entity_id="ue_t3510")

    ue = UeRrcConnController(ue_id="ue_t3510", clock=clock, pci=1, trace_callback=events.append, air_client=fake_air)
    ue.state = STATE_RRC_CONNECTED
    ue.srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")

    # Transmit RRCSetupComplete at t=1000 ms
    clock.on_tick(1000)
    ue.send_rrc_setup_complete(tx_id=1)

    assert ue.fgmm_state == "5GMM-REGISTERED-INITIATED"
    assert ue._t3510_timer_handle is not None

    # Advance to t=15000 ms (elapsed 14000 ms -> T3510 still active)
    clock.on_tick(15000)
    assert ue._t3510_timer_handle is not None

    # Advance past 16000 ms (elapsed 15000 ms -> T3510 expires and restarts attempt 2 per TS 24.501 §5.5.1.2.6)
    clock.on_tick(16100)
    assert ue.registration_attempt_counter == 2
    exp_events = [e for e in events if e.get("name") == "T3510 expired"]
    assert len(exp_events) == 1

    # Advance past attempt 5 expiry (t = 76100 ms) -> Aborts registration, timer stops
    clock.on_tick(76100)
    assert ue._t3510_timer_handle is None


def test_5_defensive_oversized_and_malformed_ul_dcch():
    """Test 5: Defensive validation of oversized and malformed UL-DCCH PDUs."""
    clock = LocalClock()
    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1)

    # Register mock UE context
    c_rnti = 100
    gnb.ue_contexts[c_rnti] = {
        "c_rnti": c_rnti,
        "srb1_pdcp": PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb"),
        "ue_id": "ue_test",
    }

    # 1. Unknown C-RNTI discarded
    res_unknown = gnb.handle_ul_dcch({"c_rnti": 999, "pdcp_pdu": "00"})
    assert res_unknown is None

    # 2. Missing pdcp_pdu discarded cleanly
    res_no_pdcp = gnb.handle_ul_dcch({"c_rnti": c_rnti, "ue_id": "ue_test", "raw_hex": "00"})
    assert res_no_pdcp is None

    # 3. Corrupt hex discarded cleanly
    res_corrupt = gnb.handle_ul_dcch({"c_rnti": c_rnti, "ue_id": "ue_test", "pdcp_pdu": "not_hex"})
    assert res_corrupt is None

    # 4. Oversized payload discarded cleanly
    oversized_hex = "00" * 10000
    res_oversized = gnb.handle_ul_dcch({"c_rnti": c_rnti, "ue_id": "ue_test", "pdcp_pdu": oversized_hex})
    assert res_oversized is None
    assert len(gnb.nas_uplink_queue) == 0

    # 5. Valid RRCSetupComplete with dedicatedNAS-Message > 9000 bytes packed in PDCP discarded (catches V10)
    c_rnti_valid = 101
    gnb.ue_contexts[c_rnti_valid] = {
        "c_rnti": c_rnti_valid,
        "srb1_pdcp": PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb"),
        "ue_id": "ue_valid_oversized",
    }
    srb1_ue = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
    oversized_nas = b"\x7e\x00\x41" + b"\x00" * 8998  # 9001 bytes
    valid_rrc_oversized = encode_rrc_setup_complete(
        tx_id=1,
        selected_plmn_id=1,
        dedicated_nas_bytes=oversized_nas,
    )
    pdcp_pdu_oversized = srb1_ue.send(valid_rrc_oversized)
    res_valid_oversized = gnb.handle_ul_dcch(
        {"c_rnti": c_rnti_valid, "ue_id": "ue_valid_oversized", "pdcp_pdu": pdcp_pdu_oversized.hex()}
    )
    assert res_valid_oversized is None
    assert len(gnb.nas_uplink_queue) == 0

    # 6. Đối chứng: cùng đường đi với NAS 8900 byte (PDCP PDU dưới 9000 byte) vẫn nhận, giới hạn không chặn nhầm
    max_nas = b"\x7e\x00\x41" + b"\x00" * 8897  # 8900 bytes
    rrc_max = encode_rrc_setup_complete(tx_id=1, selected_plmn_id=1, dedicated_nas_bytes=max_nas)
    res_max = gnb.handle_ul_dcch(
        {"c_rnti": c_rnti_valid, "ue_id": "ue_valid_oversized", "pdcp_pdu": srb1_ue.send(rrc_max).hex()}
    )
    assert res_max is not None and len(res_max["dedicated_nas"]) == 8900
    assert len(gnb.nas_uplink_queue) == 1


def test_6_tx_id_echo_and_no_registered_amf_without_guti():
    """Test 6: Real UE path echoes RRCSetup tx_id (catches V6), omits registeredAMF when no GUTI (catches V7), ngKSI=7 (catches V12)."""
    clock = LocalClock()
    clock.on_tick(0)
    fake_air = FakeAirClient(entity_id="ue_tx_echo")
    ue = UeRrcConnController(ue_id="ue_tx_echo", clock=clock, pci=1, seed=7, air_client=fake_air)
    assert ue.fiveg_guti is None

    # Step 1: Start connection
    ue.start_connection()
    # Step 2: Handle RAR
    ue.handle_incoming_message({"msg_type": "RAR_MSG2", "pci": 1, "tc_rnti": 88, "bi": 0})
    # Step 3: Handle Msg4 RRCSetup with tx_id=2 (non-default tx_id to catch V6)
    from emu5g.rrc import nr_rrc_ccch as cc
    setup_pdu = cc.encode_rrc_setup(tx_id=2, srb_id=1, cell_group_id=0)
    ce_bytes = cc.build_contention_resolution_ce(ue.msg3_bytes)
    ue.handle_incoming_message({
        "msg_type": "MSG4_RRC_SETUP",
        "tc_rnti": 88,
        "raw_hex": setup_pdu.hex(),
        "mac_ce": {"raw_hex": ce_bytes.hex()},
    })

    # UE state must be connected
    assert ue.state == STATE_RRC_CONNECTED

    # Verify sent UL-DCCH message
    ul_msgs = [m for m in fake_air.sent if m.get("msg_type") == "UL_DCCH_MESSAGE"]
    assert len(ul_msgs) == 1
    ul_msg = ul_msgs[0]

    # Verify PDCP PDU is present and not bare RRC (catches V9)
    assert "pdcp_pdu" in ul_msg

    # Decode RRCSetupComplete payload via PDCP on gNB side
    gnb_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
    rrc_bytes = gnb_pdcp.receive(bytes.fromhex(ul_msg["pdcp_pdu"]))
    decoded_rrc = decode_rrc_setup_complete(rrc_bytes)
    assert decoded_rrc["tx_id"] == 2, f"RRCSetupComplete tx_id must echo RRCSetup tx_id (expected 2, got {decoded_rrc['tx_id']})"
    assert decoded_rrc["registered_amf"] is None, "registeredAMF must be absent without 5G-GUTI (catches V7)"
    assert decoded_rrc["s_tmsi"] is None, "ng-5G-S-TMSI-Value must be absent without 5G-GUTI (catches V7)"

    # Verify NAS Registration Request inside RRCSetupComplete has ngksi == 7 (catches V12)
    nas_decoded = decode_registration_request(decoded_rrc["dedicated_nas_bytes"])
    assert nas_decoded["ngksi"] == 7, f"ngKSI must be 7 (catches V12, got {nas_decoded['ngksi']})"


def test_7_fiveg_s_tmsi_part1_and_part2():
    """Test 7: When UE has 5G-GUTI, RRCSetupRequest carries Part1 (39 bits) and RRCSetupComplete carries Part2 (9 bits)."""
    clock = LocalClock()
    clock.on_tick(0)
    fake_air = FakeAirClient(entity_id="ue_s_tmsi")
    ue = UeRrcConnController(ue_id="ue_s_tmsi", clock=clock, pci=1, seed=8, air_client=fake_air)

    full_s_tmsi = 0x123456789ABC  # 48-bit value: 0x123 (9 bits MSB), 0x0456789ABC (39 bits LSB)
    expected_part1 = full_s_tmsi & ((1 << 39) - 1)
    expected_part2 = (full_s_tmsi >> 39) & 0x1FF

    ue.fiveg_guti = {
        "guami": {"plmn": {"mcc": "001", "mnc": "01"}, "region_id": 1, "set_id": 1, "pointer": 0},
        "5g_s_tmsi": full_s_tmsi,
    }

    # Start connection
    ue.start_connection()
    from emu5g.rrc.nr_rrc_ccch import decode_rrc_setup_request
    req_dec = decode_rrc_setup_request(ue.msg3_bytes)
    assert req_dec["ue_identity_type"] == "ng-5G-S-TMSI-Part1"
    assert req_dec["s_tmsi_part1"] == expected_part1

    # Receive RAR and Msg4 RRCSetup with tx_id=3
    from emu5g.rrc import nr_rrc_ccch as cc
    ue.handle_incoming_message({"msg_type": "RAR_MSG2", "pci": 1, "tc_rnti": 99, "bi": 0})
    setup_pdu = cc.encode_rrc_setup(tx_id=3, srb_id=1, cell_group_id=0)
    ue.handle_incoming_message({
        "msg_type": "MSG4_RRC_SETUP",
        "tc_rnti": 99,
        "raw_hex": setup_pdu.hex(),
        "mac_ce": {"raw_hex": cc.build_contention_resolution_ce(ue.msg3_bytes).hex()},
    })

    ul_msgs = [m for m in fake_air.sent if m.get("msg_type") == "UL_DCCH_MESSAGE"]
    assert len(ul_msgs) == 1
    gnb_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
    rrc_bytes = gnb_pdcp.receive(bytes.fromhex(ul_msgs[0]["pdcp_pdu"]))
    dec_complete = decode_rrc_setup_complete(rrc_bytes)
    assert dec_complete["tx_id"] == 3
    assert dec_complete["registered_amf"] is not None
    s_tmsi_val = dec_complete["s_tmsi"]
    assert isinstance(s_tmsi_val, tuple)
    assert s_tmsi_val[0] == "ng-5G-S-TMSI-Part2"
    part2_val = s_tmsi_val[1][0] if isinstance(s_tmsi_val[1], (tuple, list)) else int(s_tmsi_val[1])
    assert part2_val == expected_part2

    # Reconstitute 48-bit 5G-S-TMSI
    reconstituted = (expected_part2 << 39) | expected_part1
    assert reconstituted == full_s_tmsi
