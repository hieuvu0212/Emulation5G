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
    build_mac_dl_sch_pdu,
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

    port = free_port()
    ap = AirProcess(host="127.0.0.1", port=port, clock=clock)
    ap.start()
    clients = []
    try:
        ga = AirClient(entity_id="gnb1", entity_type="gnb", air_port=port, pci=1, local_clock=clock, position=(0.0, 0.0))
        ga.connect(); clients.append(ga)
        gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=ga, trace_callback=on_trace)

        ua = AirClient(entity_id="ue_1", entity_type="ue", air_port=port, pci=1, local_clock=clock, position=(50.0, 0.0))
        ua.connect(); clients.append(ua)
        ue = UeRrcConnController(ue_id="1", clock=clock, pci=1, t300_ms=1000, seed=123456, air_client=ua, trace_callback=on_trace)

        time.sleep(0.1)
        clock.on_tick(100)
        ue.start_connection(establishment_cause="mo-Signalling")
        wait(lambda: ue.state == STATE_RRC_CONNECTED, 2.0)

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
    finally:
        for c in clients:
            try:
                c.close()
            except Exception:
                pass
        ap.stop()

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
    """Test 6: Contention resolution between two UEs with identical preamble over AirProcess.
    
    Both UEs transmit identical preamble at same slot. One wins contention resolution (MAC CE match),
    the other detects contention mismatch, enters BACKOFF (using BI from cell config), backs off,
    and retransmits. Eventually both UEs reach RRC_CONNECTED with distinct C-RNTIs.
    """
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    port = free_port()
    ap = AirProcess(host="127.0.0.1", port=port, clock=clock)
    ap.start()
    clients = []
    try:
        ga = AirClient(entity_id="gnb1", entity_type="gnb", air_port=port, pci=1, local_clock=clock, position=(0.0, 0.0))
        ga.connect(); clients.append(ga)
        gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=ga)

        ues = []
        for i in (1, 2):
            ua = AirClient(entity_id=f"ue_{i}", entity_type="ue", air_port=port, pci=1, local_clock=clock, position=(50.0, 0.0))
            ua.connect(); clients.append(ua)
            ues.append(UeRrcConnController(ue_id=str(i), clock=clock, pci=1, seed=100 + i, air_client=ua))

        time.sleep(0.1)
        for ue in ues:
            ue.start_connection(preamble_index=23, slot=0)

        # Wait until RAR is processed by both
        wait(lambda: all(ue.state != STATE_WAIT_RAR for ue in ues), 5.0)
        assert ues[0].rach_controller.tc_rnti == ues[1].rach_controller.tc_rnti

        # Wait until Msg4 is processed (one connects, one enters backoff)
        wait(lambda: any(ue.state == STATE_RRC_CONNECTED for ue in ues) and any(ue.had_contention_failure for ue in ues), 5.0)
        failures = [ue.had_contention_failure for ue in ues]
        assert failures.count(True) == 1, "Exactly one UE must experience contention failure (catches X5)"
        assert failures.count(False) == 1

        loser = next(ue for ue in ues if ue.had_contention_failure)
        assert loser.rach_controller.preamble_backoff_ms == 20, "Loser must receive BI=2 -> 20ms backoff (catches X16)"

        def _in_flight():
            return any(
                ue.state in (STATE_WAIT_RAR, STATE_WAIT_MSG4)
                or (getattr(ue, 'rach_controller', None) and ue.rach_controller.state in ('WAIT_RAR', 'WAIT_MSG4'))
                for ue in ues
            )

        # Advance virtual clock through backoff and retransmission, advancing only when no messages in flight
        for t in range(10, 3000, 10):
            t_end = time.time() + 2.0
            while time.time() < t_end and _in_flight():
                time.sleep(0.001)

            if all(ue.state == STATE_RRC_CONNECTED for ue in ues):
                break

            clock.on_tick(t)

            t_end = time.time() + 2.0
            while time.time() < t_end and _in_flight():
                time.sleep(0.001)

            time.sleep(0.002)
            if all(ue.state == STATE_RRC_CONNECTED for ue in ues):
                break

        wait(lambda: all(ue.state == STATE_RRC_CONNECTED for ue in ues), 5.0)
        assert all(ue.state == STATE_RRC_CONNECTED for ue in ues), "Both UEs must reach RRC_CONNECTED after backoff retry (catches X6)"
        assert ues[0].c_rnti != ues[1].c_rnti
        assert loser.rach_controller.retransmissions >= 1
    finally:
        for c in clients:
            try:
                c.close()
            except Exception:
                pass
        ap.stop()


def test_7_missing_mac_ce_or_ce_mismatch_prevents_connected():
    """Test 7: Missing MAC CE or corrupted CE prevents RRC_CONNECTED."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)

    # Case A: Msg4 without MAC CE
    fake_air1 = FakeAirClient(entity_id="ue1")
    ue1 = UeRrcConnController(ue_id="UE#1", clock=clock, pci=1, seed=999, air_client=fake_air1)

    ue1.start_connection(preamble_index=5)
    rar1 = {"msg_type": "RAR_MSG2", "cell_id": "gnb1", "pci": 1, "tc_rnti": 10, "rapid": 5, "slot": 0, "bi": 2}
    ue1.handle_incoming_message(rar1)
    assert ue1.state == STATE_WAIT_MSG4

    setup_bytes = encode_rrc_setup(tx_id=1, srb_id=1, cell_group_id=0)
    msg4_no_ce = {
        "msg_type": "MSG4_RRC_SETUP",
        "tc_rnti": ue1.tc_rnti,
        "raw_hex": setup_bytes.hex(),
    }
    ue1.handle_incoming_message(msg4_no_ce)
    assert ue1.state == STATE_BACKOFF
    assert ue1.contention_failed is True

    # Case B: Msg4 with mismatched MAC CE (separate UE instance without manual state overwrite)
    fake_air2 = FakeAirClient(entity_id="ue2")
    ue2 = UeRrcConnController(ue_id="UE#2", clock=clock, pci=1, seed=888, air_client=fake_air2)

    ue2.start_connection(preamble_index=6)
    rar2 = {"msg_type": "RAR_MSG2", "cell_id": "gnb1", "pci": 1, "tc_rnti": 12, "rapid": 6, "slot": 0, "bi": 2}
    ue2.handle_incoming_message(rar2)
    assert ue2.state == STATE_WAIT_MSG4

    msg4_bad_ce = {
        "msg_type": "MSG4_RRC_SETUP",
        "tc_rnti": ue2.tc_rnti,
        "raw_hex": setup_bytes.hex(),
        "contention_resolution_id": "001122334455",
    }
    ue2.handle_incoming_message(msg4_bad_ce)
    assert ue2.state == STATE_BACKOFF
    assert ue2.contention_failed is True


def test_8_rrc_reject_wait_time():
    """Test 8: RRCReject waitTime blocks reconnection until waitTime elapses (TS 38.331 §5.3.15)."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)

    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, reject_mode=True, reject_wait_time_s=3)
    fake_air = FakeAirClient(entity_id="ue_8")
    ue = UeRrcConnController(ue_id="UE#1", clock=clock, pci=1, seed=777, air_client=fake_air)

    ue.start_connection(preamble_index=12)
    rar = {"msg_type": "RAR_MSG2", "cell_id": "gnb1", "pci": 1, "tc_rnti": 10, "rapid": 12, "slot": 0, "bi": 2}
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
    fake_air = FakeAirClient(entity_id="ue_9")
    ue = UeRrcConnController(
        ue_id="UE#1",
        clock=clock,
        pci=1,
        t300_ms=400,  # 400 ms T300 per TS 38.331 §5.3.3.7
        seed=555,
        air_client=fake_air,
        trace_callback=trace_events.append,
    )

    # Step 1: Start RACH -> Msg1 sent, state WAIT_RAR
    ue.start_connection()
    assert ue.state == STATE_WAIT_RAR
    msg1_count_initial = len([m for m in fake_air.sent if m.get("msg_type") == "PRACH_MSG1"])
    assert msg1_count_initial == 1

    # Step 2: Receive RAR at t=5 ms (within 10 ms RAR window) -> sends Msg3, starts T300 (expiry at 5 + 400 = 405 ms)
    # Contention Resolution Timer is 64 ms (expiry at 5 + 64 = 69 ms)
    clock.on_tick(5)
    ue.handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 100})
    assert ue.state == STATE_WAIT_MSG4

    # At t=50 ms: CR timer (69 ms) has not expired yet; UE is still WAIT_MSG4 and Msg1 count is 1
    clock.on_tick(50)
    assert ue.state == STATE_WAIT_MSG4
    assert len([m for m in fake_air.sent if m.get("msg_type") == "PRACH_MSG1"]) == 1

    # Step 3: Advance clock past contention resolution timeout (69 ms) to t=100 ms.
    # Without Msg4 arriving, the 64 ms CR timer expires at t=69 ms.
    # MAC initiates backoff and retries RACH (transmits Msg1 again).
    # If CR timer is improperly prolonged (e.g. 1400 ms in mutation L14), no retry happens by t=100 ms.
    clock.on_tick(100)
    msg1_retries = [m for m in fake_air.sent if m.get("msg_type") == "PRACH_MSG1"]
    assert len(msg1_retries) >= 2, f"Expected at least 2 PRACH Msg1 transmissions due to CR retry, got {len(msg1_retries)}"

    # Advance clock further: MAC may continue retrying during T300
    clock.on_tick(250)
    assert ue.state != STATE_RRC_CONNECTED

    # Step 4: Advance clock past T300 expiry (410 ms) -> t=420 ms
    clock.on_tick(420)
    assert ue.state == STATE_RRC_IDLE, f"UE must return to RRC_IDLE upon T300 expiry, got {ue.state}"
    assert ue.rach_controller.state == "IDLE", f"RACH controller must be reset to IDLE upon T300 expiry, got {ue.rach_controller.state}"

    # Verify no more RACH transmissions occur after T300 expiry
    count_at_expiry = len([m for m in fake_air.sent if m.get("msg_type") == "PRACH_MSG1"])
    clock.on_tick(600)
    assert len([m for m in fake_air.sent if m.get("msg_type") == "PRACH_MSG1"]) == count_at_expiry

    # Verify RRC_IDLE state event was emitted
    idle_events = [ev for ev in trace_events if ev.get("kind") == "state" and ev.get("state") == "RRC_IDLE"]
    assert len(idle_events) >= 1


def test_10_defensive_decoding_corrupt_messages():
    """Test 10: Corrupt Msg3 / Msg4 logged as WARNING, thread remains alive, no exceptions."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)

    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1)
    fake_air = FakeAirClient(entity_id="ue_10")
    ue = UeRrcConnController(ue_id="UE#1", clock=clock, pci=1, air_client=fake_air)

    # Corrupt Msg3 to gNB
    res = gnb.handle_msg3({"raw_hex": "deadbeef1234"})
    assert res is None, "gNB must discard malformed Msg3"

    res_empty = gnb.handle_msg3({"raw_hex": ""})
    assert res_empty is None

    # Corrupt Msg4 to UE (missing tc_rnti and malformed payload must be discarded, staying in WAIT_MSG4)
    ue.start_connection(preamble_index=5)
    ue.handle_incoming_message({"msg_type": "RAR_MSG2", "pci": 1, "rapid": 5, "tc_rnti": 10, "slot": 0})
    assert ue.state == STATE_WAIT_MSG4
    ue.handle_incoming_message({"msg_type": "MSG4_RRC_SETUP", "raw_hex": "badhex"})
    assert ue.state == STATE_WAIT_MSG4, "UE must remain alive and discard malformed Msg4"


def test_11_integration_camped_idle_to_rrc_connected():
    """Test 11: End-to-end integration: UeIdleController camps normally and initiates RRC setup over Air."""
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

    port = free_port()
    ap = AirProcess(host="127.0.0.1", port=port, clock=clock)
    ap.start()
    clients = []

    try:
        # Close initial cell selection window (160 ms)
        clock.on_tick(0)
        clock.on_tick(160)
        assert ue.state == STATE_CAMPED_NORMALLY
        assert ue.camped_cell_id == "gnb1"

        ga = AirClient(entity_id="gnb1", entity_type="gnb", air_port=port, pci=1, local_clock=clock, position=(0.0, 0.0))
        ga.connect(); clients.append(ga)
        gnb_rrc = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=ga, trace_callback=events.append)

        ua = AirClient(entity_id="ue_e2e", entity_type="ue", air_port=port, pci=1, local_clock=clock, position=(50.0, 0.0))
        ua.connect(); clients.append(ua)

        rrc = ue.start_rrc_setup(establishment_cause="mo-Signalling", air_client=ua)
        wait(lambda: rrc.state == STATE_RRC_CONNECTED, 2.0)
        assert rrc.state == STATE_RRC_CONNECTED
        assert rrc.c_rnti in gnb_rrc.ue_contexts
    finally:
        for c in clients:
            try:
                c.close()
            except Exception:
                pass
        ap.stop()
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
        gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=gnb_client)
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
    fake_air = FakeAirClient(entity_id="ue_def")
    ue = UeRrcConnController(
        ue_id="UE_defensive",
        clock=clock,
        pci=1,
        seed=123,
        air_client=fake_air,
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
    ue.handle_incoming_message({
        "msg_type": "MSG4_RRC_SETUP",
        "tc_rnti": 200,
        "raw_hex": setup_bytes.hex(),
        "contention_resolution_id": "001122334455",
    })
    assert ue.state == STATE_BACKOFF
    assert ue.contention_failed is True
    # Tick clock forward: backoff expires and retries Msg1
    clock.on_tick(50)
    assert ue.rach_controller.preamble_trans_counter > 1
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

    fake_air = FakeAirClient(entity_id="ue_t300")
    rrc = ue.start_rrc_setup(air_client=fake_air)
    assert rrc.t300_ms == 400


def test_15_rach_at_t500_over_air_process():
    """Test 15: Single UE initiates RACH over AirProcess at virtual time t=500 -> reaches RRC_CONNECTED."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(500)
    port = free_port()
    ap = AirProcess(host="127.0.0.1", port=port, clock=clock)
    ap.start()
    clients = []
    try:
        ga = AirClient(entity_id="gnb1", entity_type="gnb", air_port=port, pci=1, local_clock=clock, position=(0.0, 0.0))
        ga.connect(); clients.append(ga)
        gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=ga)

        ua = AirClient(entity_id="ue_1", entity_type="ue", air_port=port, pci=1, local_clock=clock, position=(50.0, 0.0))
        ua.connect(); clients.append(ua)
        ue = UeRrcConnController(ue_id="1", clock=clock, pci=1, seed=42, air_client=ua)

        time.sleep(0.1)
        ue.start_connection(preamble_index=23, slot=0)
        wait(lambda: ue.state == STATE_RRC_CONNECTED, 2.0)
        assert ue.state == STATE_RRC_CONNECTED
        assert ue.c_rnti is not None
    finally:
        for c in clients:
            try:
                c.close()
            except Exception:
                pass
        ap.stop()


def test_16_two_ues_dl_information_transfer_isolation():
    """Test 16: Verify DLInformationTransfer for UE 1 is delivered only to UE 1, not UE 2."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    port = free_port()
    ap = AirProcess(host="127.0.0.1", port=port, clock=clock)
    ap.start()
    got = {1: [], 2: []}
    clients = []
    try:
        ga = AirClient(entity_id="gnb1", entity_type="gnb", air_port=port, pci=1, local_clock=clock, position=(0.0, 0.0))
        ga.connect(); clients.append(ga)
        gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=ga)

        for i in (1, 2):
            ua = AirClient(entity_id=f"ue_{i}", entity_type="ue", air_port=port, pci=1, local_clock=clock, position=(50.0, 0.0))
            ua.on_message_callback = got[i].append
            ua.connect(); clients.append(ua)

        time.sleep(0.1)
        gnb.ue_contexts[0x10] = {
            "c_rnti": 0x10,
            "tc_rnti": 0x10,
            "ue_id": "ue_1",
            "state": "RRC_CONNECTED",
        }
        gnb.send_dl_information_transfer(c_rnti=0x10, nas_pdu=b"\x7e\x00\x56")
        time.sleep(0.2)
        assert len(got[1]) == 1
        assert got[1][0].get("msg_type") == "DL_DCCH_MESSAGE"
        assert got[1][0].get("c_rnti") == 0x10
        assert len(got[2]) == 0
    finally:
        for c in clients:
            try:
                c.close()
            except Exception:
                pass
        ap.stop()


def test_17_rar_missing_tc_rnti_discarded():
    """Test 17 (X2): RAR missing tc_rnti must be discarded by UE, remaining in WAIT_RAR."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    fake_air = FakeAirClient(entity_id="ue_x2")
    ue = UeRrcConnController(ue_id="UE#x2", clock=clock, pci=1, air_client=fake_air)
    ue.start_connection()
    assert ue.state == STATE_WAIT_RAR
    ue.handle_incoming_message({"msg_type": "RAR_MSG2", "pci": 1, "rapid": 23, "tc_rnti": None})
    assert ue.state == STATE_WAIT_RAR
    assert ue.rach_controller.state == "WAIT_RAR"


def test_18_msg4_missing_tc_rnti_discarded():
    """Test 18 (X3): Msg4 missing tc_rnti must be discarded by UE, remaining in WAIT_MSG4."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    fake_air = FakeAirClient(entity_id="ue_x3")
    ue = UeRrcConnController(ue_id="UE#x3", clock=clock, pci=1, seed=5, air_client=fake_air)
    ue.start_connection(preamble_index=5)
    ue.handle_incoming_message({"msg_type": "RAR_MSG2", "pci": 1, "rapid": 5, "tc_rnti": 10, "slot": 0})
    assert ue.state == STATE_WAIT_MSG4
    ue.rach_controller.tc_rnti = None
    setup_bytes = encode_rrc_setup(tx_id=1, srb_id=1, cell_group_id=0)
    ce_bytes = build_contention_resolution_ce(ue.msg3_bytes or b"\x00" * 6)
    mac_pdu = build_mac_dl_sch_pdu(ce_bytes, setup_bytes)
    msg4 = {
        "msg_type": "MSG4_RRC_SETUP",
        "mac_pdu": mac_pdu.hex(),
    }
    ue.handle_incoming_message(msg4)
    assert ue.state == STATE_WAIT_MSG4
    assert ue.rach_controller.state == "WAIT_MSG4"


def test_19_gnb_uses_msg1_slot_not_local_time():
    """Test 19 (Y6): gNB must take slot from Msg1, not local clock.
    If local clock advances between Msg1 arrival and RAR generation,
    RAR must still carry the original Msg1 slot so AirProcess routes it correctly."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    port = free_port()
    ap = AirProcess(host="127.0.0.1", port=port, clock=clock)
    ap.start()

    cs = []
    try:
        ga = AirClient(entity_id="gnb1", entity_type="gnb", air_port=port, pci=1, local_clock=clock, position=(0.0, 0.0))
        ga.connect()
        cs.append(ga)

        gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=ga)

        # Wrap ga.on_message_callback to advance clock between Msg1 arrival and RAR generation
        orig_cb = ga.on_message_callback
        def advancing_cb(m):
            if m.get("msg_type") == "PRACH_MSG1":
                # Advance clock by 1 ms so self.clock.now_ms() != msg.get("slot") while within ra-ResponseWindow (10 ms)
                clock.on_tick(clock.now_ms() + 1)
            return orig_cb(m)
        ga.on_message_callback = advancing_cb

        ua = AirClient(entity_id="ue_y6", entity_type="ue", air_port=port, pci=1, local_clock=clock, position=(50.0, 0.0))
        ua.connect()
        cs.append(ua)

        ue = UeRrcConnController(ue_id="ue_y6", clock=clock, pci=1, seed=42, air_client=ua)
        time.sleep(0.1)

        # Start RACH at slot=0
        ue.start_connection(preamble_index=23, slot=0)

        # Wait until UE reaches RRC_CONNECTED
        end_time = time.time() + 3.0
        while time.time() < end_time and ue.state != STATE_RRC_CONNECTED:
            time.sleep(0.02)

        assert ue.state == STATE_RRC_CONNECTED, f"UE must reach RRC_CONNECTED even if clock advances, got {ue.state}"
    finally:
        for c in cs:
            try:
                c.close()
            except Exception:
                pass
        ap.stop()


def test_20_air_process_dl_dcch_without_ue_id_is_not_broadcast():
    """Test 20 (Y7): AirProcess must NOT broadcast DL-DCCH when ue_id is missing."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    port = free_port()
    ap = AirProcess(host="127.0.0.1", port=port, clock=clock)
    ap.start()

    cs = []
    received_ue1 = []
    received_ue2 = []
    try:
        ga = AirClient(entity_id="gnb1", entity_type="gnb", air_port=port, pci=1, local_clock=clock, position=(0.0, 0.0))
        ga.connect()
        cs.append(ga)

        ua1 = AirClient(entity_id="ue_1", entity_type="ue", air_port=port, pci=1, local_clock=clock, position=(50.0, 0.0))
        ua1.on_message_callback = received_ue1.append
        ua1.connect()
        cs.append(ua1)

        ua2 = AirClient(entity_id="ue_2", entity_type="ue", air_port=port, pci=1, local_clock=clock, position=(50.0, 0.0))
        ua2.on_message_callback = received_ue2.append
        ua2.connect()
        cs.append(ua2)

        time.sleep(0.1)

        # Send DL-DCCH without ue_id
        ga.send({"msg_type": "DL_DCCH_MESSAGE", "pci": 1, "c_rnti": 10, "pdcp_pdu": "00"})
        time.sleep(0.2)

        assert len(received_ue1) == 0, "ue_1 must not receive DL-DCCH when ue_id is missing"
        assert len(received_ue2) == 0, "ue_2 must not receive DL-DCCH when ue_id is missing"
    finally:
        for c in cs:
            try:
                c.close()
            except Exception:
                pass
        ap.stop()


def test_21_ue_without_c_rnti_discards_dl_dcch():
    """Test 21 (Y8): UE must discard DL-DCCH if it has not yet established C-RNTI."""
    clock = LocalClock()
    clock.on_tick(0)
    fake_air = FakeAirClient("ue1")
    ue = UeRrcConnController(ue_id="UE#1", clock=clock, pci=1, air_client=fake_air)

    class SpyNas:
        def __init__(self):
            self.dl_nas_calls = []
        def handle_dl_nas(self, nas_bytes):
            self.dl_nas_calls.append(nas_bytes)

    spy_nas = SpyNas()
    ue.nas = spy_nas
    assert ue.c_rnti is None

    from emu5g.rrc.nr_rrc_dcch import encode_dl_information_transfer
    dl_transfer_pdu = encode_dl_information_transfer(dedicated_nas_bytes=b"\x7e\x00\x56\x00")

    # Send DL_DCCH_MESSAGE when UE has no C-RNTI
    ue.handle_incoming_message({
        "msg_type": "DL_DCCH_MESSAGE",
        "c_rnti": 10,
        "pdcp_pdu": dl_transfer_pdu.hex(),
    })

    assert len(spy_nas.dl_nas_calls) == 0, "NAS must not receive DL-DCCH when UE has no C-RNTI"



# ---------------------------------------------------------------------------
# Review 24 §4.1: bản tin RACH tới sai state bị MAC bỏ, không đệ quy MAC <-> RRC
# ---------------------------------------------------------------------------

def _make_ue(uid="u24", seed=3):
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    fake_air = FakeAirClient(entity_id=uid)
    ue = UeRrcConnController(ue_id=uid, clock=clock, pci=1, seed=seed, air_client=fake_air)
    return ue, fake_air


def _rar(tc_rnti=10, rapid=5):
    return {"msg_type": "RAR_MSG2", "pci": 1, "rapid": rapid, "tc_rnti": tc_rnti, "slot": 0, "bi": 2}


def _msg4_setup(ue, tc_rnti):
    setup_bytes = encode_rrc_setup(tx_id=1, srb_id=1, cell_group_id=0)
    ce_bytes = build_contention_resolution_ce(ue.msg3_bytes)
    return {
        "msg_type": "MSG4_RRC_SETUP",
        "tc_rnti": tc_rnti,
        "mac_pdu": build_mac_dl_sch_pdu(ce_bytes, setup_bytes).hex(),
    }


def _feed(ue, via):
    return ue.handle_incoming_message if via == "rrc" else ue.rach_controller.handle_incoming_message


STRAY_VIAS = ("rrc", "mac")


@pytest.mark.parametrize("via", STRAY_VIAS)
def test_22_second_rar_in_wait_msg4_is_dropped(via):
    """Test 22 (§4.1): RAR lần hai khi UE đã WAIT_MSG4 bị bỏ; không đệ quy, không đổi TC-RNTI, không gửi Msg3 thứ hai."""
    ue, air = _make_ue()
    ue.start_connection(preamble_index=5)
    feed = _feed(ue, via)
    feed(_rar(tc_rnti=10))
    assert ue.state == STATE_WAIT_MSG4
    assert sum(1 for m in air.sent if m.get("msg_type") == "MSG3_RRC_SETUP_REQ") == 1

    feed(_rar(tc_rnti=11))
    assert ue.state == STATE_WAIT_MSG4
    assert ue.rach_controller.state == "WAIT_MSG4"
    assert ue.rach_controller.tc_rnti == 10
    assert sum(1 for m in air.sent if m.get("msg_type") == "MSG3_RRC_SETUP_REQ") == 1


@pytest.mark.parametrize("via", STRAY_VIAS)
def test_23_rar_in_backoff_is_dropped(via):
    """Test 23 (§4.1): RAR tới khi UE đang BACKOFF bị bỏ."""
    ue, air = _make_ue()
    ue.start_connection(preamble_index=5)
    ue.handle_incoming_message(_rar(tc_rnti=10))
    bad = _msg4_setup(ue, 10)
    bad["mac_pdu"] = build_mac_dl_sch_pdu(b"\x00" * 6, encode_rrc_setup(tx_id=1, srb_id=1, cell_group_id=0)).hex()
    ue.handle_incoming_message(bad)
    assert ue.state == STATE_BACKOFF
    sent_before = len(air.sent)

    _feed(ue, via)(_rar(tc_rnti=12))
    assert ue.state == STATE_BACKOFF
    assert ue.rach_controller.state == "BACKOFF"
    assert ue.rach_controller.tc_rnti == 10
    assert len(air.sent) == sent_before


@pytest.mark.parametrize("via", STRAY_VIAS)
def test_24_rar_and_duplicate_msg4_when_rrc_connected_are_dropped(via):
    """Test 24 (§4.1): RAR và Msg4 thừa tới khi UE đã RRC_CONNECTED bị bỏ; C-RNTI và SRB1 không đổi."""
    ue, air = _make_ue()
    ue.start_connection(preamble_index=5)
    ue.handle_incoming_message(_rar(tc_rnti=10))
    msg4 = _msg4_setup(ue, 10)
    ue.handle_incoming_message(msg4)
    assert ue.state == STATE_RRC_CONNECTED
    srb1 = ue.srb1_pdcp
    sent_before = len(air.sent)

    feed = _feed(ue, via)
    feed(_rar(tc_rnti=13))
    feed(dict(msg4))
    feed({"msg_type": "MSG4_RRC_REJECT", "tc_rnti": 10, "wait_time_s": 5})
    assert ue.state == STATE_RRC_CONNECTED
    assert ue.rach_controller.state == "CONNECTED"
    assert ue.c_rnti == 10
    assert ue.srb1_pdcp is srb1
    assert ue.can_reconnect is True
    assert len(air.sent) == sent_before


@pytest.mark.parametrize("via", STRAY_VIAS)
@pytest.mark.parametrize("kind", ("setup", "reject"))
def test_25_msg4_in_wait_rar_is_dropped(via, kind):
    """Test 25 (§4.1): Msg4 (RRCSetup hoặc RRCReject) tới khi MAC còn WAIT_RAR bị bỏ."""
    ue, _air = _make_ue()
    ue.start_connection(preamble_index=5)
    assert ue.state == STATE_WAIT_RAR
    if kind == "setup":
        msg = _msg4_setup(ue, 10)
    else:
        msg = {"msg_type": "MSG4_RRC_REJECT", "tc_rnti": 10, "wait_time_s": 5}

    _feed(ue, via)(msg)
    assert ue.state == STATE_WAIT_RAR
    assert ue.rach_controller.state == "WAIT_RAR"
    assert ue.can_reconnect is True
    assert ue.c_rnti is None


@pytest.mark.parametrize("via", STRAY_VIAS)
def test_26_stray_rach_message_not_sent_to_on_other_message(via):
    """Test 26 (§4.1): bản tin RACH sai state không được đẩy lên on_other_message; loại khác thì có, đúng một lần."""
    ue, _air = _make_ue()
    other = []
    ue.rach_controller.on_other_message = other.append
    ue.start_connection(preamble_index=5)
    feed = _feed(ue, via)
    feed(_rar(tc_rnti=10))
    feed(_rar(tc_rnti=11))
    feed({"msg_type": "MSG4_RRC_REJECT", "tc_rnti": 99, "wait_time_s": 1})
    assert other == []

    ue.rach_controller.handle_incoming_message({"msg_type": "BROADCAST", "pci": 1})
    assert other == [{"msg_type": "BROADCAST", "pci": 1}]


@pytest.mark.parametrize("via", STRAY_VIAS)
@pytest.mark.parametrize("msg_type", ("BROADCAST", "UNICAST", "NO_SUCH_MESSAGE"))
def test_27_other_message_types_do_not_loop_between_mac_and_rrc(via, msg_type):
    """Test 27 (§4.1): bản tin không phải RACH/DCCH đi qua mỗi tầng một lần, không RecursionError."""
    ue, _air = _make_ue()
    ue.start_connection(preamble_index=5)
    state_before = (ue.state, ue.rach_controller.state)
    _feed(ue, via)({"msg_type": msg_type, "pci": 1})
    assert (ue.state, ue.rach_controller.state) == state_before


def test_28_duplicate_rar_over_air_process_reaches_rrc_connected(caplog):
    """Test 28 (§4.1): UE phát Msg1 hai lần cùng preamble, cùng slot -> nhận hai RAR qua AirProcess thật.
    UE vẫn tới RRC_CONNECTED; luồng nhận của UE không có lỗi (RecursionError) trong log."""
    import logging
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    port = free_port()
    ap = AirProcess(host="127.0.0.1", port=port, clock=clock)
    ap.start()
    clients = []
    rar_seen = []
    try:
        ga = AirClient(entity_id="gnb1", entity_type="gnb", air_port=port, pci=1, local_clock=clock, position=(0.0, 0.0))
        ga.connect(); clients.append(ga)
        gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=ga)

        ua = AirClient(entity_id="ue_1", entity_type="ue", air_port=port, pci=1, local_clock=clock, position=(50.0, 0.0))
        ua.connect(); clients.append(ua)
        ue = UeRrcConnController(ue_id="1", clock=clock, pci=1, seed=7, air_client=ua)

        orig_cb = ua.on_message_callback

        def spy(m):
            if m.get("msg_type") == "RAR_MSG2":
                rar_seen.append(m)
            return orig_cb(m)

        ua.on_message_callback = spy

        orig_send = ua.send

        def send_twice(m):
            orig_send(m)
            if m.get("msg_type") == "PRACH_MSG1":
                orig_send(dict(m))

        ua.send = send_twice

        time.sleep(0.1)
        with caplog.at_level(logging.DEBUG):
            ue.start_connection(preamble_index=23, slot=0)
            assert wait(lambda: len(rar_seen) >= 2, 3.0), f"UE must receive two RARs, got {len(rar_seen)}"
            assert wait(lambda: ue.state == STATE_RRC_CONNECTED, 3.0)
            time.sleep(0.2)
        assert ue.state == STATE_RRC_CONNECTED
        errors = [r for r in caplog.records if r.levelno >= logging.ERROR]
        assert errors == [], f"Receive thread must not fail: {[r.getMessage() for r in errors]}"
        assert not any("recursion" in (r.getMessage() + str(r.exc_info)).lower() for r in caplog.records)
    finally:
        for c in clients:
            try:
                c.close()
            except Exception:
                pass
        ap.stop()


# ---------------------------------------------------------------------------
# Review 24 §4.2: AirProcess kiểm thực thể gửi DL-DCCH / UL-DCCH; gNB kiểm chủ C-RNTI
# ---------------------------------------------------------------------------

import contextlib
import types


class _SpyN2:
    """n2_client giả của gNB: ghi lại NAS gNB chuyển lên AMF theo C-RNTI."""
    _loop = None

    def __init__(self):
        self.calls = []

    async def _noop(self):
        return None

    def send_initial_ue_message(self, c_rnti, nas_pdu, **kw):
        self.calls.append(("InitialUE", c_rnti, nas_pdu))
        return self._noop()

    def send_uplink_nas_transport(self, c_rnti, nas_pdu, **kw):
        self.calls.append(("UplinkNAS", c_rnti, nas_pdu))
        return self._noop()


class _SpyNas:
    def __init__(self):
        self.dl = []

    def handle_dl_nas(self, nas_bytes):
        self.dl.append(nas_bytes)


def _pdcp_pdu(side, rrc_bytes, sn):
    p = PdcpEntity(rb_id=1, is_srb=True, entity_side=side)
    p.tx_sn = sn
    return p.send(rrc_bytes).hex()


@contextlib.contextmanager
def _two_connected_ues():
    """AirProcess thật; gNB pci 1 (n2 giả), gNB pci 2, hai UE ue_1 và ue_2 làm RACH thật tới RRC_CONNECTED."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    port = free_port()
    ap = AirProcess(host="127.0.0.1", port=port, clock=clock)
    ap.start()
    clients = []
    try:
        ga = AirClient(entity_id="gnb1", entity_type="gnb", air_port=port, pci=1, local_clock=clock, position=(0.0, 0.0))
        ga.connect(); clients.append(ga)
        gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=ga)
        n2 = _SpyN2()
        gnb.n2_client = n2
        gb = AirClient(entity_id="gnb2", entity_type="gnb", air_port=port, pci=2, local_clock=clock, position=(9000.0, 0.0))
        gb.connect(); clients.append(gb)

        ues, uas = [], []
        for i in (1, 2):
            ua = AirClient(entity_id=f"ue_{i}", entity_type="ue", air_port=port, pci=1, local_clock=clock, position=(50.0, 0.0))
            ua.connect(); clients.append(ua)
            ues.append(UeRrcConnController(ue_id=f"ue_{i}", clock=clock, pci=1, seed=100 + i, air_client=ua))
            uas.append(ua)
        time.sleep(0.2)
        for i, ue in enumerate(ues):
            ue.start_connection(preamble_index=23 + i, slot=0)
        # Đồng hồ ảo đứng yên: preamble khác nhau nên không tranh chấp, không hết ra-ResponseWindow vì độ trễ thật
        assert wait(lambda: all(ue.state == STATE_RRC_CONNECTED for ue in ues), 5.0)
        assert wait(lambda: len(gnb.ue_contexts) == 2, 5.0)
        time.sleep(0.2)
        n2.calls.clear()
        yield types.SimpleNamespace(gnb=gnb, gnb_air=ga, gnb2_air=gb, ues=ues, uas=uas, n2=n2)
    finally:
        for c in clients:
            try:
                c.close()
            except Exception:
                pass
        ap.stop()


def _dl_msg(ue_id, pci, c_rnti, nas, sn):
    from emu5g.rrc.nr_rrc_dcch import encode_dl_information_transfer
    return {
        "msg_type": "DL_DCCH_MESSAGE", "ue_id": ue_id, "pci": pci, "c_rnti": c_rnti,
        "channel": "nr-rrc.dl.dcch",
        "pdcp_pdu": _pdcp_pdu("gnb", encode_dl_information_transfer(dedicated_nas_bytes=nas), sn),
    }


def _ul_msg(ue_id, pci, c_rnti, nas, sn):
    from emu5g.rrc.nr_rrc_dcch import encode_ul_information_transfer
    return {
        "msg_type": "UL_DCCH_MESSAGE", "ue_id": ue_id, "pci": pci, "c_rnti": c_rnti,
        "channel": "nr-rrc.ul.dcch",
        "pdcp_pdu": _pdcp_pdu("ue", encode_ul_information_transfer(dedicated_nas_bytes=nas), sn),
    }


def test_29_air_dl_dcch_only_from_base_station_of_target_cell():
    """Test 29 (§4.2, bắt Z4, Z5): DL-DCCH chỉ giao khi gửi từ gNB/eNB, pci theo trạm gửi, đích là UE cùng cell."""
    with _two_connected_ues() as net:
        ue1, ue2 = net.ues
        spy1, spy2 = _SpyNas(), _SpyNas()
        ue1.nas, ue2.nas = spy1, spy2
        c1 = ue1.c_rnti

        # UE khác giả DL-DCCH cho ue_1
        net.uas[1].send(_dl_msg("ue_1", 1, c1, b"\x7e\x00FROM_UE2", 20))
        # UE khác gửi UNICAST mang channel nr-rrc.dl.dcch cho ue_1 (P171, Review 25 §4.1)
        unicast_fake = dict(_dl_msg("ue_1", 1, c1, b"\x7e\x00FROM_UE2_UNICAST", 24))
        unicast_fake["msg_type"] = "UNICAST"
        unicast_fake["target_id"] = "ue_1"
        net.uas[1].send(unicast_fake)
        # gNB khác cell ghi pci=1 trong bản tin
        net.gnb2_air.send(_dl_msg("ue_1", 1, c1, b"\x7e\x00FROM_GNB2_FAKE_PCI", 21))
        # gNB khác cell, ghi đúng pci của mình (2) nhưng ue_1 thuộc cell pci 1
        net.gnb2_air.send(_dl_msg("ue_1", 2, c1, b"\x7e\x00FROM_GNB2_OWN_PCI", 22))
        # gNB đúng cell nhưng đích là một gNB (không phải UE)
        seen_gnb = []
        orig_cb = net.gnb_air.on_message_callback
        net.gnb_air.on_message_callback = lambda m: (seen_gnb.append(m), orig_cb(m))[1]
        net.gnb_air.send(_dl_msg("gnb1", 1, c1, b"\x7e\x00TO_GNB", 23))
        time.sleep(0.4)
        assert spy1.dl == [], f"ue_1 nhận NAS giả: {spy1.dl}"
        assert spy2.dl == []
        assert seen_gnb == [], "DL-DCCH không được giao cho thực thể loại gnb"

        # gNB đúng cell: chỉ UE đích nhận
        net.gnb.send_dl_information_transfer(c_rnti=c1, nas_pdu=b"\x7e\x00REAL")
        assert wait(lambda: spy1.dl == [b"\x7e\x00REAL"], 2.0), spy1.dl
        time.sleep(0.2)
        assert spy2.dl == []


def test_30_air_ul_dcch_only_from_ue_with_sender_identity():
    """Test 30 (§4.2): UL-DCCH chỉ từ UE; ue_id, pci do Air ghi theo thực thể gửi; gNB không chuyển NAS của UE khác."""
    with _two_connected_ues() as net:
        ue1, ue2 = net.ues
        ua1, ua2 = net.uas
        c1, c2 = ue1.c_rnti, ue2.c_rnti
        assert c1 != c2
        seen_g2 = []
        net.gnb2_air.on_message_callback = lambda m: seen_g2.append(m)

        # ue_2 giả UL-DCCH mang C-RNTI của ue_1 (kể cả khi tự ghi ue_id=ue_1)
        for ue_claim in ("ue_2", "ue_1"):
            ua2.send(_ul_msg(ue_claim, 1, c1, b"\x7e\x00GIA_UL_UE2", 20))
        time.sleep(0.4)
        assert net.n2.calls == [], f"gNB chuyển NAS của UE khác lên AMF: {net.n2.calls}"

        # gNB gửi UL-DCCH (không phải UE) bị Air từ chối: không tới gNB nào, kể cả gNB gửi
        net.gnb_air.send(_ul_msg("ue_1", 1, c1, b"\x7e\x00FROM_GNB", 21))
        net.gnb2_air.send(_ul_msg("ue_1", 2, c1, b"\x7e\x00FROM_GNB2", 21))
        time.sleep(0.3)
        assert net.n2.calls == []
        assert seen_g2 == [], f"Air giao UL-DCCH của gNB cho gNB: {seen_g2}"

        # UE gửi UL-DCCH của chính nó: gNB chuyển đúng C-RNTI
        ue1.send_ul_information_transfer(b"\x7e\x00THAT")
        assert wait(lambda: net.n2.calls == [("UplinkNAS", c1, b"\x7e\x00THAT")], 2.0), net.n2.calls

        # ue_2 tự ghi ue_id=ue_1 và pci=2 trên UL-DCCH hợp lệ của nó: Air sửa theo thực thể gửi -> tới gNB pci 1 dưới tên ue_2
        net.n2.calls.clear()
        orig_send = ua2.send

        def forged(m):
            m = dict(m)
            if m.get("msg_type") == "UL_DCCH_MESSAGE":
                m["ue_id"] = "ue_1"
                m["pci"] = 2
            orig_send(m)

        ua2.send = forged
        ue2.send_ul_information_transfer(b"\x7e\x00UE2_REAL")
        assert wait(lambda: net.n2.calls == [("UplinkNAS", c2, b"\x7e\x00UE2_REAL")], 2.0), net.n2.calls
        time.sleep(0.2)
        assert [m for m in seen_g2 if m.get("msg_type") == "UL_DCCH_MESSAGE"] == [], "UL-DCCH không được tới gNB cell khác"


def test_31_gnb_ul_dcch_requires_ue_id_to_match_c_rnti_owner():
    """Test 31 (§4.2): gNB so ue_id của bản tin với chủ của C-RNTI; không dùng ue_id mặc định khi thiếu."""
    with _two_connected_ues() as net:
        ue1, ue2 = net.ues
        c1 = ue1.c_rnti
        assert net.gnb.ue_contexts[c1]["ue_id"] == "ue_1"
        net.n2.calls.clear()

        # ue_id khác chủ C-RNTI, thiếu ue_id, ue_id mặc định kiểu f"ue_{c_rnti}" -> bỏ
        for bad in ({"ue_id": "ue_2"}, {}, {"ue_id": f"ue_{c1}"}):
            m = _ul_msg("x", 1, c1, b"\x7e\x00BAD", 20)
            m.pop("ue_id")
            m.update(bad)
            assert net.gnb.handle_ul_dcch(m) is None
        assert net.n2.calls == []

        # ngữ cảnh thiếu ue_id thì không nhận UL-DCCH nào
        net.gnb.ue_contexts[c1]["ue_id"] = None
        m = _ul_msg("ue_1", 1, c1, b"\x7e\x00NOOWNER", 20)
        assert net.gnb.handle_ul_dcch(m) is None
        m = _ul_msg(None, 1, c1, b"\x7e\x00NOOWNER", 20)
        assert net.gnb.handle_ul_dcch(m) is None
        assert net.n2.calls == []
        net.gnb.ue_contexts[c1]["ue_id"] = "ue_1"

        # đúng chủ: chuyển
        out = net.gnb.handle_ul_dcch(_ul_msg("ue_1", 1, c1, b"\x7e\x00OK", 21))
        assert out is not None and out["c_rnti"] == c1
        assert wait(lambda: net.n2.calls == [("UplinkNAS", c1, b"\x7e\x00OK")], 1.0), net.n2.calls


# ---------------------------------------------------------------------------
# Review 24 §4.3: Air bắt buộc, UL-DCCH chỉ mang pdcp_pdu, bỏ send_callback, lỗi N2 không nuốt
# ---------------------------------------------------------------------------

UL_DCCH_KEYS = {"msg_type", "ue_id", "pci", "c_rnti", "channel", "pdcp_pdu"}


def _connected_fake_ue(uid="u43"):
    """UE (FakeAirClient) đã qua RACH tới RRC_CONNECTED với C-RNTI 10; air.sent chứa RRCSetupComplete."""
    ue, air = _make_ue(uid)
    ue.start_connection(preamble_index=5)
    ue.handle_incoming_message(_rar(tc_rnti=10))
    ue.handle_incoming_message(_msg4_setup(ue, 10))
    assert ue.state == STATE_RRC_CONNECTED and ue.c_rnti == 10
    return ue, air


def test_32_ue_requires_connected_air_client():
    """Test 32 (§4.3, bắt Z1, Z2): UeRrcConnController không có air_client (hoặc chưa connect) thì raise ValueError."""
    clock = LocalClock()
    clock.on_tick(0)
    with pytest.raises(ValueError):
        UeRrcConnController(ue_id="x", clock=clock, pci=1)
    with pytest.raises(ValueError):
        UeRrcConnController(ue_id="x", clock=clock, pci=1, air_client=None)
    unconnected = AirClient(entity_id="ue_x", entity_type="ue", air_port=free_port(), pci=1, local_clock=clock)
    assert unconnected.sock is None
    with pytest.raises(ValueError):
        UeRrcConnController(ue_id="x", clock=clock, pci=1, air_client=unconnected)
    fake = FakeAirClient("x")
    fake.sock = None
    with pytest.raises(ValueError):
        UeRrcConnController(ue_id="x", clock=clock, pci=1, air_client=fake)


def test_33_air_client_send_before_connect_raises():
    """Test 33 (§4.3, bắt Z3): AirClient.send chưa connect() thì raise ConnectionError, không bỏ lặng lẽ."""
    ac = AirClient(entity_id="ue_x", entity_type="ue", air_port=free_port(), pci=1)
    with pytest.raises(ConnectionError):
        ac.send({"msg_type": "PRACH_MSG1"})
    ac2 = AirClient(entity_id="ue_y", entity_type="ue", air_port=free_port(), pci=1)
    with pytest.raises(ConnectionError):
        ac2.update_position(1.0, 2.0)


def test_34_send_callback_parameter_removed():
    """Test 34 (§4.3): send_callback không còn là tham số của UeRrcConnController và start_rrc_setup."""
    clock = LocalClock()
    clock.on_tick(0)
    with pytest.raises(TypeError):
        UeRrcConnController(ue_id="x", clock=clock, pci=1, air_client=FakeAirClient("x"), send_callback=lambda m: None)
    ue_idle = UeIdleController(ue_id="x", clock=clock)
    with pytest.raises(TypeError):
        ue_idle.start_rrc_setup(send_callback=lambda m: None, air_client=FakeAirClient("x"))
    assert not hasattr(UeRrcConnController(ue_id="x", clock=clock, pci=1, air_client=FakeAirClient("x")), "send_callback")


def test_35_ul_dcch_messages_carry_only_pdcp_pdu():
    """Test 35 (§4.3, bắt Z6, Z7): UL-DCCH UE gửi có đúng tập khóa, không mang NAS rõ; pdcp_pdu giải bằng PDCP phía gNB ra đúng PDU RRC."""
    from emu5g.rrc.nr_rrc_dcch import decode_rrc_setup_complete, decode_ul_information_transfer

    ue, air = _connected_fake_ue()
    gnb_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")

    complete = [m for m in air.sent if m.get("msg_type") == "UL_DCCH_MESSAGE"]
    assert len(complete) == 1
    assert set(complete[0].keys()) == UL_DCCH_KEYS
    assert complete[0]["c_rnti"] == 10 and complete[0]["channel"] == "nr-rrc.ul.dcch"
    rrc = gnb_pdcp.receive(bytes.fromhex(complete[0]["pdcp_pdu"]))
    nas_in_complete = decode_rrc_setup_complete(rrc)["dedicated_nas_bytes"]
    assert nas_in_complete and nas_in_complete[0] == 0x7E  # 5GMM Registration Request, chỉ trong pdcp_pdu

    nas = b"\x7e\x00\x41\x01"
    returned_rrc = ue.send_ul_information_transfer(nas)
    uplink = [m for m in air.sent if m.get("msg_type") == "UL_DCCH_MESSAGE"][1]
    assert set(uplink.keys()) == UL_DCCH_KEYS
    rrc2 = gnb_pdcp.receive(bytes.fromhex(uplink["pdcp_pdu"]))
    assert rrc2 == returned_rrc
    assert decode_ul_information_transfer(rrc2)["dedicated_nas_bytes"] == nas


def test_36_ue_discards_dl_dcch_for_other_c_rnti():
    """Test 36 (§4.3, bắt Z8): UE có C-RNTI 10 bỏ DL-DCCH cho C-RNTI 11, nhận DL-DCCH cho C-RNTI 10."""
    from emu5g.rrc.nr_rrc_dcch import encode_dl_information_transfer

    ue, _air = _connected_fake_ue()
    spy = _SpyNas()
    ue.nas = spy

    def dl(c_rnti, nas):
        pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
        pdu = pdcp.send(encode_dl_information_transfer(dedicated_nas_bytes=nas))
        return {"msg_type": "DL_DCCH_MESSAGE", "c_rnti": c_rnti, "pdcp_pdu": pdu.hex()}

    ue.handle_incoming_message(dl(11, b"\x7e\x00OTHER"))
    assert spy.dl == []
    ue.handle_incoming_message(dl(None, b"\x7e\x00NONE"))
    assert spy.dl == []
    ue.handle_incoming_message(dl(10, b"\x7e\x00MINE"))
    assert spy.dl == [b"\x7e\x00MINE"]
    # Bỏ bản tin UNICAST mang channel nr-rrc.dl.dcch (P171, Review 25 §4.1)
    ue.handle_incoming_message({
        "msg_type": "UNICAST", "channel": "nr-rrc.dl.dcch", "c_rnti": 10,
        "pdcp_pdu": dl(10, b"\x7e\x00UNICAST")["pdcp_pdu"],
    })
    assert spy.dl == [b"\x7e\x00MINE"]


def test_37_gnb_without_air_client_raises_on_send():
    """Test 37 (§4.3): gNB gửi qua Air mà không có air_client thì raise ConnectionError; các đường không gửi vẫn chạy."""
    clock = LocalClock()
    clock.on_tick(0)
    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1)
    gnb.ue_contexts[0x10] = {"c_rnti": 0x10, "tc_rnti": 0x10, "ue_id": "ue_1", "state": "RRC_CONNECTED",
                              "srb1_pdcp": PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")}
    with pytest.raises(ConnectionError):
        gnb.send_dl_information_transfer(c_rnti=0x10, nas_pdu=b"\x7e\x00\x56")
    # lỗi xảy ra trước khi PDCP tăng SN
    assert gnb.ue_contexts[0x10]["srb1_pdcp"].tx_sn == 0
    with pytest.raises(ConnectionError):
        gnb._handle_air_message({"msg_type": "PRACH_MSG1", "preamble_index": 5, "slot": 0, "pci": 1})
    # không gửi: _handle_msg1 và handle_ul_dcch không cần air_client
    assert gnb._handle_msg1({"preamble_index": 5, "slot": 0})["msg_type"] == "RAR_MSG2"
    assert gnb.handle_ul_dcch({"msg_type": "UL_DCCH_MESSAGE", "c_rnti": 0x99}) is None

    # có FakeAirClient thì gửi được
    fake = FakeAirClient("gnb1")
    gnb2 = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=fake)
    gnb2.ue_contexts[0x10] = {"c_rnti": 0x10, "tc_rnti": 0x10, "ue_id": "ue_1", "state": "RRC_CONNECTED"}
    gnb2.send_dl_information_transfer(c_rnti=0x10, nas_pdu=b"\x7e\x00\x56")
    assert [m["msg_type"] for m in fake.sent] == ["DL_DCCH_MESSAGE"]
    assert fake.sent[0]["ue_id"] == "ue_1"


def test_38_gnb_n2_without_event_loop_logs_error_and_closes_coroutine(caplog):
    """Test 38 (§4.3): không có event loop cho N2 thì ghi ERROR và đóng coroutine, không nuốt lặng lẽ."""
    import logging
    from emu5g.rrc.nr_rrc_dcch import encode_rrc_setup_complete, encode_ul_information_transfer

    class CoroN2:
        _loop = None

        def __init__(self):
            self.coros = []

        async def _noop(self):
            return None

        def send_initial_ue_message(self, **kw):
            c = self._noop()
            self.coros.append(c)
            return c

        def send_uplink_nas_transport(self, **kw):
            c = self._noop()
            self.coros.append(c)
            return c

    clock = LocalClock()
    clock.on_tick(0)
    n2 = CoroN2()
    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, n2_client=n2)
    gnb.ue_contexts[0x10] = {"c_rnti": 0x10, "tc_rnti": 0x10, "ue_id": "ue_1", "state": "RRC_CONNECTED"}

    complete = encode_rrc_setup_complete(tx_id=1, selected_plmn_id=1, dedicated_nas_bytes=b"\x7e\x00\x41")
    uplink = encode_ul_information_transfer(dedicated_nas_bytes=b"\x7e\x00\x41")
    with caplog.at_level(logging.ERROR):
        for rrc in (complete, uplink):
            assert gnb.handle_ul_dcch({"c_rnti": 0x10, "ue_id": "ue_1", "pdcp_pdu": rrc.hex()}) is not None
    assert len(n2.coros) == 2
    assert all(c.cr_frame is None for c in n2.coros), "coroutine phải được đóng"
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 2, [r.getMessage() for r in errors]


# ---------------------------------------------------------------------------
# Review 25 §4.1: UE chỉ nhận DL-DCCH theo msg_type, không theo channel
# ---------------------------------------------------------------------------


def test_39_air_ue_ignores_unicast_with_dl_dcch_channel():
    """Test 39 (§4.1, P171): UE gửi UNICAST mang channel nr-rrc.dl.dcch cho UE kia -> UeNas không nhận; DL-DCCH thật từ gNB vẫn nhận."""
    from emu5g.rrc.nr_rrc_dcch import encode_dl_information_transfer

    with _two_connected_ues() as net:
        ue1, ue2 = net.ues
        spy1 = _SpyNas()
        ue1.nas = spy1
        c1 = ue1.c_rnti

        # UE 2 gửi UNICAST mang channel nr-rrc.dl.dcch tới UE 1 qua AirProcess thật
        net.uas[1].send({
            "msg_type": "UNICAST",
            "target_id": "ue_1",
            "channel": "nr-rrc.dl.dcch",
            "c_rnti": c1,
            "pdcp_pdu": _pdcp_pdu("gnb", encode_dl_information_transfer(dedicated_nas_bytes=b"\x7e\x00GIA_UNICAST"), 30),
        })
        time.sleep(0.3)
        assert spy1.dl == [], f"ue_1 nhận NAS giả qua UNICAST: {spy1.dl}"

        # DL-DCCH thật từ gNB vẫn nhận
        net.gnb.send_dl_information_transfer(c_rnti=c1, nas_pdu=b"\x7e\x00THAT_GNB")
        assert wait(lambda: spy1.dl == [b"\x7e\x00THAT_GNB"], 2.0), spy1.dl
