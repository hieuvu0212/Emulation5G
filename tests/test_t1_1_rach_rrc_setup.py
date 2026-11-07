"""Tests for Task T1.1: 4-Step RACH and RRC Setup Establishment (TS 38.331 and TS 38.321).

Verifies:
1. Codec roundtrips: RRCSetupRequest (UPER 6 bytes), RRCSetup, RRCReject, CellGroupConfig.
2. Successful 4-step RACH + RRCSetup -> RRC_CONNECTED, PDCP SRB1 active, tshark validation.
3. Contention resolution between 2 UEs: matching CE connects, mismatching CE backs off.
4. Missing MAC CE or CE mismatch prevents RRC_CONNECTED.
5. RRCReject waitTime: stops T300, stays RRC_IDLE, blocks reconnection until waitTime expires.
6. T300 virtual timer expiry: returns to RRC_IDLE at exact SIB1 configured time.
7. Defensive decoding: malformed Msg3/Msg4 logs WARNING, threads remain alive.
"""

from binascii import hexlify, unhexlify
import os
import socket
import subprocess
import tempfile
import time
import pytest

from emu5g.common.simclock import LocalClock
from emu5g.collector.pcapng import PcapNGWriter
from emu5g.gnb.broadcast import GnbBroadcaster
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.radio.air import AirProcess, AirClient, UeRachController
from pycrate_asn1dir import RRCNR
NR = RRCNR.NR_RRC_Definitions
from emu5g.rrc.cell_selection import STATE_CAMPED_NORMALLY
from emu5g.rrc.nr_broadcast import (
    build_default_mib,
    build_default_sib1,
    encode_mib,
    encode_sib1,
)
from emu5g.rrc.nr_rrc_ccch import (
    build_contention_resolution_ce,
    decode_rrc_reject,
    decode_rrc_setup,
    decode_rrc_setup_request,
    encode_cell_group_config,
    encode_rrc_reject,
    encode_rrc_setup,
    encode_rrc_setup_request,
    generate_random_value_39,
    parse_t300_ms,
    verify_contention_resolution_ce,
)
from emu5g.ue.idle import UeIdleController
from emu5g.ue.rrc_conn import (
    STATE_BACKOFF,
    STATE_RRC_CONNECTED,
    STATE_RRC_IDLE,
    STATE_WAIT_MSG4,
    STATE_WAIT_RAR,
    UeRrcConnController,
)

TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")


def test_1_codec_rrc_setup_request_uper_length_and_fields():
    """Test 1: RRCSetupRequest encodes to exactly 6 bytes (48 bits) with 39-bit randomValue."""
    # Test with known randomValue
    rand_val = 0x12468ACF13  # 39 bits
    raw_bytes, used_rand = encode_rrc_setup_request(rand_val=rand_val, establishment_cause="mo-Signalling")
    assert len(raw_bytes) == 6, f"RRCSetupRequest UPER must be exactly 6 bytes, got {len(raw_bytes)}"
    assert used_rand == rand_val

    decoded = decode_rrc_setup_request(raw_bytes)
    assert decoded["message_type"] == "rrcSetupRequest"
    assert decoded["ue_identity_type"] == "randomValue"
    assert decoded["random_value"] == rand_val
    assert decoded["establishment_cause"] == "mo-Signalling"

    # Test with auto-generated 39-bit value
    raw_bytes2, rand2 = encode_rrc_setup_request(establishment_cause="mo-Signalling")
    assert len(raw_bytes2) == 6
    assert 0 <= rand2 < (1 << 39)
    decoded2 = decode_rrc_setup_request(raw_bytes2)
    assert decoded2["random_value"] == rand2


def test_2_codec_rrc_setup_and_cell_group_config():
    """Test 2: CellGroupConfig encodes SRB1 RLC/MAC configuration, RRCSetup encodes and decodes cleanly."""
    cgc_bytes = encode_cell_group_config(cell_group_id=0)
    assert len(cgc_bytes) > 0
    NR.CellGroupConfig.from_uper(cgc_bytes)
    cgc_dict = NR.CellGroupConfig.get_val()
    assert cgc_dict["cellGroupId"] == 0
    assert "rlc-BearerToAddModList" in cgc_dict
    assert cgc_dict["rlc-BearerToAddModList"][0]["logicalChannelIdentity"] == 1

    setup_bytes = encode_rrc_setup(tx_id=1, srb_id=1, cell_group_id=0)
    assert len(setup_bytes) > 0

    decoded = decode_rrc_setup(setup_bytes)
    assert decoded["message_type"] == "rrcSetup"
    assert decoded["tx_id"] == 1
    assert decoded["srb_to_add_mod_list"] == [{"srb-Identity": 1}]
    assert decoded["master_cell_group"] == cgc_bytes


def test_3_codec_rrc_reject():
    """Test 3: RRCReject encodes waitTime and decodes correctly."""
    rej_bytes = encode_rrc_reject(wait_time_s=5)
    decoded = decode_rrc_reject(rej_bytes)
    assert decoded["message_type"] == "rrcReject"
    assert decoded["wait_time_s"] == 5

    # Boundary validation: 1..16
    with pytest.raises(ValueError, match="waitTime"):
        encode_rrc_reject(wait_time_s=0)
    with pytest.raises(ValueError, match="waitTime"):
        encode_rrc_reject(wait_time_s=17)


def test_4_mac_ce_contention_resolution_identity():
    """Test 4: MAC CE UE Contention Resolution Identity extracts first 48 bits of Msg3 SDU."""
    msg3_bytes, _ = encode_rrc_setup_request(rand_val=0x55AA55AA55)
    ce_bytes = build_contention_resolution_ce(msg3_bytes)
    assert len(ce_bytes) == 6, f"MAC CE must be 6 bytes, got {len(ce_bytes)}"
    assert ce_bytes == msg3_bytes[:6]

    # Verification function
    assert verify_contention_resolution_ce(ce_bytes, msg3_bytes) is True
    # Corrupted CE
    corrupt_ce = bytearray(ce_bytes)
    corrupt_ce[0] ^= 0xFF
    assert verify_contention_resolution_ce(bytes(corrupt_ce), msg3_bytes) is False


def test_5_successful_4step_rach_rrc_connected_and_tshark(tmp_path):
    """Test 5: Full 4-step RACH -> RRC_CONNECTED, PDCP SRB1 entity, and tshark inspection."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)

    pcap_path = str(tmp_path / "t1_1_successful.pcapng")
    writer = PcapNGWriter(pcap_path)

    trace_events = []

    def on_trace(ev):
        trace_events.append(ev)
        writer.write_event(ev)

    # 1. Setup gNB controller
    gnb = GnbRrcConnController(
        cell_id="gnb1",
        clock=clock,
        pci=1,
        trace_callback=on_trace,
    )

    # 2. Setup UE controller
    ue = UeRrcConnController(
        ue_id="UE#1",
        clock=clock,
        pci=1,
        t300_ms=1000,
        seed=123456,
        trace_callback=on_trace,
    )

    # Wire send callbacks
    def ue_to_gnb(msg):
        if msg.get("msg_type") == "PRACH_MSG1":
            rar = gnb.handle_msg1(msg)
            ue.handle_incoming_message(rar)
        elif msg.get("msg_type") == "MSG3_RRC_SETUP_REQ":
            msg4 = gnb.handle_msg3(msg)
            if msg4:
                ue.handle_incoming_message(msg4)

    ue.send_callback = ue_to_gnb

    # Start connection at t=100 ms
    clock.on_tick(100)
    ue.start_connection(establishment_cause="mo-Signalling")

    # Verify UE transitioned to RRC_CONNECTED
    assert ue.state == STATE_RRC_CONNECTED, f"Expected RRC_CONNECTED, got {ue.state}"
    assert ue.c_rnti is not None
    assert ue.c_rnti == ue.tc_rnti
    assert ue.srb1_pdcp is not None
    assert isinstance(ue.srb1_pdcp, PdcpEntity)
    assert ue.srb1_pdcp.rb_id == 1
    assert ue.srb1_pdcp.is_srb is True

    # Verify gNB stored UE context
    assert ue.c_rnti in gnb.ue_contexts
    ctx = gnb.ue_contexts[ue.c_rnti]
    assert ctx["random_value"] == ue.random_value
    assert ctx["state"] == "RRC_CONNECTED"
    assert ctx["srb1_pdcp"].rb_id == 1

    writer.close()

    # Tshark inspection if available
    if os.path.exists(TSHARK):
        hf = ["--enable-heuristic", "mac_nr_udp", "--enable-heuristic", "mac_lte_udp"]
        # 1. No malformed packets
        r_mal = subprocess.run([TSHARK, *hf, "-r", pcap_path, "-Y", "_ws.malformed"], capture_output=True, text=True)
        assert not r_mal.stdout.strip(), f"Found malformed packets in tshark: {r_mal.stdout}"

        # 2. No expert warnings
        r_warn = subprocess.run([TSHARK, *hf, "-r", pcap_path, "-Y", "expert.severity >= warning"], capture_output=True, text=True)
        assert not r_warn.stdout.strip(), f"Found tshark expert warnings: {r_warn.stdout}"

        # 3. Exactly 2 frames matching RRC Setup Request or RRC Setup
        r_rrc = subprocess.run(
            [TSHARK, *hf, "-r", pcap_path, "-Y", "nr-rrc.rrcSetupRequest_element or nr-rrc.rrcSetup_element"],
            capture_output=True,
            text=True,
        )
        lines = [ln for ln in r_rrc.stdout.strip().splitlines() if ln.strip()]
        assert len(lines) == 2, f"Expected 2 RRC frames, got {len(lines)}:\n{r_rrc.stdout}"

        # 4. Check establishmentCause = mo-Signalling (3 in TS 38.331) and randomValue
        r_fields = subprocess.run(
            [
                TSHARK,
                *hf,
                "-r",
                pcap_path,
                "-Y",
                "nr-rrc.rrcSetupRequest_element",
                "-T",
                "fields",
                "-e",
                "nr-rrc.establishmentCause",
            ],
            capture_output=True,
            text=True,
        )
        assert r_fields.stdout.strip() in ("3", "mo-Signalling"), (
            f"Expected establishmentCause 3 (mo-Signalling), got {r_fields.stdout}"
        )

        # 5. Check Msg4 has MAC CE (LCID 62) and RRCSetup in single frame with rnti-type == 3 (catches V5)
        r_msg4 = subprocess.run(
            [
                TSHARK,
                *hf,
                "-r",
                pcap_path,
                "-Y",
                "mac-nr.dlsch.lcid == 62 and nr-rrc.rrcSetup_element",
                "-T",
                "fields",
                "-e",
                "mac-nr.rnti-type",
            ],
            capture_output=True,
            text=True,
        )
        assert r_msg4.stdout.strip() == "3", (
            f"Expected Msg4 frame with LCID 62 and RRCSetup and rnti-type 3, got {r_msg4.stdout}"
        )


def test_6_contention_between_two_ues():
    """Test 6: Contention resolution between two UEs with identical preamble.
    
    Only the UE matching MAC CE transitions to RRC_CONNECTED; the other detects contention failure and backs off.
    """
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)

    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1)

    ue1 = UeRrcConnController(ue_id="UE#1", clock=clock, pci=1, seed=111)
    ue2 = UeRrcConnController(ue_id="UE#2", clock=clock, pci=1, seed=222)

    # Step 1: Both UEs send Msg1 with preamble 23
    ue1.start_connection(preamble_index=23)
    ue2.start_connection(preamble_index=23)
    rar = gnb.handle_msg1({"preamble_index": 23})

    # Both UEs receive the same RAR (same TC-RNTI)
    ue1.handle_incoming_message(rar)
    ue2.handle_incoming_message(rar)

    assert ue1.state == STATE_WAIT_MSG4
    assert ue2.state == STATE_WAIT_MSG4
    assert ue1.random_value != ue2.random_value

    # Step 2: gNB receives UE1's Msg3 first and answers with Msg4
    msg4 = gnb.handle_msg3({
        "ue_id": ue1.ue_id,
        "tc_rnti": ue1.tc_rnti,
        "raw_hex": ue1.msg3_bytes.hex(),
    })
    assert msg4 is not None

    sent2 = []
    ue2.send_callback = sent2.append

    # Step 3: Broadcast Msg4 reaches both UEs (TS 38.321 §5.1.5)
    ue1.handle_incoming_message(msg4)
    ue2.handle_incoming_message(msg4)

    # UE1 matched MAC CE -> RRC_CONNECTED
    assert ue1.state == STATE_RRC_CONNECTED
    assert ue1.contention_failed is False

    # UE2 mismatched MAC CE -> BACKOFF, contention failure
    assert ue2.state == STATE_BACKOFF
    assert ue2.contention_failed is True
    assert ue2.had_contention_failure is True

    # Verify backoff interval is non-zero and within (0, BI] (catches V2)
    assert ue2.preamble_backoff_ms == 20
    clock.on_tick(2)
    assert len(sent2) == 0, "Msg1 must not be resent before backoff timer expires (catches V2)"
    clock.on_tick(3)
    assert len(sent2) == 1, "Msg1 must be resent when backoff timer expires at t=3ms"
    assert sent2[0].get("msg_type") == "PRACH_MSG1"


def test_7_missing_mac_ce_or_ce_mismatch_prevents_connected():
    """Test 7: Missing MAC CE or corrupted CE prevents RRC_CONNECTED."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)

    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1)
    ue = UeRrcConnController(ue_id="UE#1", clock=clock, pci=1, seed=999)

    ue.start_connection(preamble_index=5)
    rar = gnb.handle_msg1({"preamble_index": 5})
    ue.handle_incoming_message(rar)
    assert ue.state == STATE_WAIT_MSG4

    # Case A: Msg4 without MAC CE
    setup_bytes = encode_rrc_setup(tx_id=1, srb_id=1, cell_group_id=0)
    msg4_no_ce = {
        "msg_type": "MSG4_RRC_SETUP",
        "tc_rnti": ue.tc_rnti,
        "raw_hex": setup_bytes.hex(),
    }
    ue.handle_incoming_message(msg4_no_ce)
    assert ue.state == STATE_BACKOFF
    assert ue.contention_failed is True

    # Case B: Msg4 with mismatched MAC CE
    ue.state = STATE_WAIT_MSG4
    msg4_bad_ce = {
        "msg_type": "MSG4_RRC_SETUP",
        "tc_rnti": ue.tc_rnti,
        "raw_hex": setup_bytes.hex(),
        "contention_resolution_id": "001122334455",
    }
    ue.handle_incoming_message(msg4_bad_ce)
    assert ue.state == STATE_BACKOFF
    assert ue.contention_failed is True


def test_8_rrc_reject_wait_time():
    """Test 8: RRCReject waitTime blocks reconnection until waitTime elapses (TS 38.331 §5.3.15)."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)

    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, reject_mode=True, reject_wait_time_s=3)
    ue = UeRrcConnController(ue_id="UE#1", clock=clock, pci=1, seed=777)

    ue.start_connection(preamble_index=12)
    rar = gnb.handle_msg1({"preamble_index": 12})
    ue.handle_incoming_message(rar)
    assert ue.state == STATE_WAIT_MSG4

    msg4_rej = gnb.handle_msg3({
        "ue_id": ue.ue_id,
        "tc_rnti": ue.tc_rnti,
        "raw_hex": ue.msg3_bytes.hex(),
    })
    assert msg4_rej["msg_type"] == "MSG4_RRC_REJECT"

    # UE processes RRCReject
    ue.handle_incoming_message(msg4_rej)
    assert ue.state == STATE_RRC_IDLE
    assert ue.can_reconnect is False
    assert ue.last_wait_time_s == 3

    # Attempting to connect before 3000 ms must be blocked
    clock.on_tick(1500)
    ue.start_connection()
    assert ue.state == STATE_RRC_IDLE, "Connection must remain blocked during waitTime"

    # Advance past 3000 ms
    clock.on_tick(3100)
    assert ue.can_reconnect is True


def test_9_t300_timer_expiry_returns_to_idle():
    """Test 9: When gNB does not respond, T300 expiry returns UE to RRC_IDLE (TS 38.331 §5.3.3.7)."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)

    trace_events = []
    ue = UeRrcConnController(
        ue_id="UE#1",
        clock=clock,
        pci=1,
        t300_ms=400,  # 400 ms T300
        seed=555,
        trace_callback=trace_events.append,
    )

    # Step 1: Start RACH
    ue.start_connection()
    assert ue.state == STATE_WAIT_RAR

    # Step 2: Receive RAR at t=10 ms -> sends Msg3, starts T300 (expiry at 10 + 400 = 410 ms)
    clock.on_tick(10)
    ue.handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 100})
    assert ue.state == STATE_WAIT_MSG4

    # Advance clock to t=350 ms: T300 has not expired yet
    clock.on_tick(350)
    assert ue.state == STATE_WAIT_MSG4

    # Advance clock past t=410 ms -> T300 expires
    clock.on_tick(420)
    assert ue.state == STATE_RRC_IDLE, f"UE must return to RRC_IDLE upon T300 expiry, got {ue.state}"

    # Verify RRC_IDLE state event was emitted
    idle_events = [ev for ev in trace_events if ev.get("kind") == "state" and ev.get("state") == "RRC_IDLE"]
    assert len(idle_events) >= 1


def test_10_defensive_decoding_corrupt_messages():
    """Test 10: Corrupt Msg3 / Msg4 logged as WARNING, thread remains alive, no exceptions."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)

    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1)
    ue = UeRrcConnController(ue_id="UE#1", clock=clock, pci=1)

    # Corrupt Msg3 to gNB
    res = gnb.handle_msg3({"raw_hex": "deadbeef1234"})
    assert res is None, "gNB must discard malformed Msg3"

    res_empty = gnb.handle_msg3({"raw_hex": ""})
    assert res_empty is None

    # Corrupt Msg4 to UE
    ue.state = STATE_WAIT_MSG4
    ue.handle_incoming_message({"msg_type": "MSG4_RRC_SETUP", "raw_hex": "badhex"})
    assert ue.state == STATE_WAIT_MSG4, "UE must remain alive and discard malformed Msg4"


def test_11_integration_camped_idle_to_rrc_connected():
    """Test 11: End-to-end integration: UeIdleController camps normally and initiates RRC setup."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)

    events = []
    ue = UeIdleController(
        ue_id="ue_e2e",
        clock=clock,
        position=(50.0, 0.0),
        trace_callback=events.append,
    )

    # gNB Broadcaster with SIB1 configured with t300 = ms600
    gnb_bcast = GnbBroadcaster(
        cell_id="gnb1",
        clock=clock,
        broadcast_callback=ue.handle_broadcast_message,
        q_rxlevmin_field=-60,
    )
    gnb_bcast.start()

    try:
        # Close initial cell selection window (160 ms)
        clock.on_tick(0)
        clock.on_tick(160)
        assert ue.state == STATE_CAMPED_NORMALLY
        assert ue.camped_cell_id == "gnb1"

        # Setup gNB RRC controller
        gnb_rrc = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, trace_callback=events.append)

        # UE initiates RRC connection
        def ue_tx(msg):
            if msg.get("msg_type") == "PRACH_MSG1":
                rar = gnb_rrc.handle_msg1(msg)
                ue.rrc_conn.handle_incoming_message(rar)
            elif msg.get("msg_type") == "MSG3_RRC_SETUP_REQ":
                msg4 = gnb_rrc.handle_msg3(msg)
                if msg4:
                    ue.rrc_conn.handle_incoming_message(msg4)

        rrc = ue.start_rrc_setup(establishment_cause="mo-Signalling", send_callback=ue_tx)
        assert rrc.state == STATE_RRC_CONNECTED
        assert rrc.c_rnti in gnb_rrc.ue_contexts
    finally:
        gnb_bcast.stop()


def test_12_air_integration_rach():
    """Test 12: RACH execution via Air medium with UeRachController and GnbRrcConnController."""
    clock = LocalClock()
    clock.on_tick(0)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    air_proc = AirProcess(host="127.0.0.1", port=port, clock=clock)
    air_proc.start()
    try:
        gnb_client = AirClient(entity_id="gnb1", entity_type="gnb", air_port=port, position=(0.0, 0.0), pci=1)
        gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1)

        def gnb_handler(msg: dict):
            mtype = msg.get("msg_type")
            if mtype == "PRACH_MSG1":
                rar = gnb.handle_msg1(msg)
                gnb_client.send(rar)
            elif mtype == "MSG3_RRC_SETUP_REQ":
                msg4 = gnb.handle_msg3(msg)
                if msg4:
                    gnb_client.send(msg4)

        gnb_client.on_message_callback = gnb_handler
        gnb_client.connect()

        ue_client = AirClient(entity_id="ue_12", entity_type="ue", air_port=port, position=(50.0, 0.0), pci=1)
        ue_rach = UeRachController(ue_id="12", air_client=ue_client, local_clock=clock, pci=1, seed=42)
        ue_client.connect()

        setup_pdu, _ = encode_rrc_setup_request(rand_val=0x123456789A, establishment_cause="mo-Signalling", seed=42)
        connected_info = []
        ue_rach.on_rach_success = lambda c_rnti, sdu: connected_info.append((c_rnti, sdu))

        ue_rach.start_rach(preamble_index=23, slot=0, msg3_sdu=setup_pdu)

        for _ in range(20):
            if ue_rach.state == "CONNECTED":
                break
            time.sleep(0.05)

        assert ue_rach.state == "CONNECTED"
        assert ue_rach.c_rnti is not None
        assert len(connected_info) == 1
    finally:
        air_proc.stop()


def test_13_defensive_tc_rnti_and_pci_and_srb1():
    """Test 13: Defensive filtering for RAR PCI, Msg4 TC-RNTI, SRB1 requirement, and contention retry."""
    clock = LocalClock()
    clock.on_tick(0)
    sent_msgs = []
    ue = UeRrcConnController(
        ue_id="UE_defensive",
        clock=clock,
        pci=1,
        seed=123,
        send_callback=sent_msgs.append,
    )

    # 1. Start connection -> WAIT_RAR
    ue.start_connection()
    assert ue.state == STATE_WAIT_RAR

    # 2. Receiving RAR of different PCI must be discarded (catches U9)
    ue.handle_incoming_message({"msg_type": "RAR_MSG2", "pci": 999, "tc_rnti": 100})
    assert ue.state == STATE_WAIT_RAR, "RAR with mismatched PCI must be ignored"

    # 3. Valid RAR with matching PCI moves to WAIT_MSG4
    ue.handle_incoming_message({"msg_type": "RAR_MSG2", "pci": 1, "tc_rnti": 100, "bi": 0})
    assert ue.state == STATE_WAIT_MSG4
    assert ue.tc_rnti == 100

    # 4. Msg4 with mismatched TC-RNTI must be discarded (catches U10)
    setup_bytes = encode_rrc_setup(tx_id=1, srb_id=1, cell_group_id=0)
    ce_hex = build_contention_resolution_ce(ue.msg3_bytes).hex()
    ue.handle_incoming_message({
        "msg_type": "MSG4_RRC_SETUP",
        "tc_rnti": 9999,
        "raw_hex": setup_bytes.hex(),
        "contention_resolution_id": ce_hex,
    })
    assert ue.state == STATE_WAIT_MSG4, "Msg4 with mismatched TC-RNTI must be ignored"

    # 5. Msg4 without TC-RNTI must be discarded
    ue.handle_incoming_message({
        "msg_type": "MSG4_RRC_SETUP",
        "raw_hex": setup_bytes.hex(),
        "contention_resolution_id": ce_hex,
    })
    assert ue.state == STATE_WAIT_MSG4, "Msg4 without TC-RNTI must be ignored"

    # 6. RRCReject with mismatched TC-RNTI must also be discarded
    rej_bytes = encode_rrc_reject(wait_time_s=2)
    ue.handle_incoming_message({
        "msg_type": "MSG4_RRC_REJECT",
        "tc_rnti": 9999,
        "raw_hex": rej_bytes.hex(),
    })
    assert ue.state == STATE_WAIT_MSG4, "RRCReject with mismatched TC-RNTI must be ignored"

    # 7. RRCSetup missing SRB1 configuration must be rejected
    bad_setup = {
        "message": (
            "c1",
            (
                "rrcSetup",
                {
                    "rrc-TransactionIdentifier": 1,
                    "criticalExtensions": (
                        "rrcSetup",
                        {
                            "radioBearerConfig": {"srb-ToAddModList": [{"srb-Identity": 2}]},
                            "masterCellGroup": encode_cell_group_config(0),
                        },
                    ),
                },
            ),
        )
    }
    NR.DL_CCCH_Message.set_val(bad_setup)
    bad_hex = NR.DL_CCCH_Message.to_uper().hex()
    ue.handle_incoming_message({
        "msg_type": "MSG4_RRC_SETUP",
        "tc_rnti": 100,
        "raw_hex": bad_hex,
        "contention_resolution_id": ce_hex,
    })
    assert ue.state == STATE_RRC_IDLE, "RRCSetup without SRB1 must not result in connected"

    # 8. Contention failure triggers backoff and retry
    ue.start_connection()
    ue.handle_incoming_message({"msg_type": "RAR_MSG2", "pci": 1, "tc_rnti": 200, "bi": 0})
    n_before = len(sent_msgs)
    ue.handle_incoming_message({
        "msg_type": "MSG4_RRC_SETUP",
        "tc_rnti": 200,
        "raw_hex": setup_bytes.hex(),
        "contention_resolution_id": "001122334455",
    })
    assert ue.state == STATE_BACKOFF
    assert ue.contention_failed is True
    # Tick clock forward: backoff expires and sends new Msg1
    clock.on_tick(50)
    assert len(sent_msgs) > n_before
    assert ue.state == STATE_WAIT_RAR


def test_14_t300_from_sib1_ms400():
    """Test 14: UE extracts non-default t300 (ms400) from SIB1."""
    s1 = build_default_sib1()
    s1["message"][1][1]["ue-TimersAndConstants"]["t300"] = "ms400"
    clock = LocalClock()
    clock.on_tick(0)
    ue = UeIdleController(ue_id="ue_t300", clock=clock, position=(50.0, 0.0))
    # Feed MIB and SIB1
    ue.handle_broadcast_message({
        "source_id": "gnb1",
        "pci": 1,
        "channel": "nr-rrc.bcch.bch",
        "raw_hex": encode_mib(build_default_mib()).hex(),
    })
    ue.handle_broadcast_message({
        "source_id": "gnb1",
        "pci": 1,
        "channel": "nr-rrc.bcch.dl.sch",
        "raw_hex": encode_sib1(s1).hex(),
    })
    # Advance past selection window
    clock.on_tick(200)
    assert ue.state == STATE_CAMPED_NORMALLY

    rrc = ue.start_rrc_setup(send_callback=lambda m: None)
    assert rrc.t300_ms == 400

