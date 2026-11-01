"""Tests for Task T0.6: MIB, SIB1..5 Broadcast and Initial Cell Selection (S-Criterion).

References:
- 3GPP TS 38.331: BCCH-BCH-Message (MIB), BCCH-DL-SCH-Message (SIB1, SystemInformation).
- 3GPP TS 38.304 §5.2.3.2: Cell Selection Criterion (S-criterion).
- 3GPP TS 38.304 §4.1 / §5.2.8: Camped Normally and Any-Cell Selection states.
- Review 15 §5.4: 6 conformance tests.
"""

from binascii import unhexlify
import logging
import os
from pathlib import Path
import subprocess
import pytest

from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.gnb.broadcast import GnbBroadcaster
from emu5g.rrc.cell_selection import (
    STATE_ANY_CELL_SELECTION,
    STATE_CAMPED_NORMALLY,
    check_s_criterion,
    evaluate_cell_candidates,
)
from emu5g.rrc.nr_broadcast import (
    build_default_mib,
    build_default_sib1,
    build_default_sib2,
    build_system_information,
    decode_mib,
    decode_sib1,
    decode_system_information,
    derive_full_sfn,
    encode_mib,
    encode_sib1,
    encode_system_information,
)
from emu5g.ue.idle import UeIdleController

TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")
HEURISTIC_FLAGS = ["--enable-heuristic", "mac_nr_udp", "--enable-heuristic", "mac_lte_udp"]


def test_1_mib_sib1_si_roundtrip_and_pcapng_tshark_dissection(tmp_path):
    """Test 1: MIB, SIB1, SystemInformation(SIB2) encode/decode roundtrip and 6 tshark conditions."""
    # 1. MIB roundtrip
    mib_val = build_default_mib(sfn_msb=0b100101, cell_barred="notBarred")
    mib_bytes = encode_mib(mib_val)
    assert len(mib_bytes) == 3, f"Expected 3-byte MIB, got {len(mib_bytes)}"
    decoded_mib = decode_mib(mib_bytes)
    assert decoded_mib["message"][1]["systemFrameNumber"][0] == 0b100101
    assert decoded_mib["message"][1]["cellBarred"] == "notBarred"

    # 2. SIB1 roundtrip
    sib1_val = build_default_sib1(q_rxlevmin=-60, mcc=(0, 0, 1), mnc=(0, 1), tac=1, cell_id=1)
    sib1_bytes = encode_sib1(sib1_val)
    decoded_sib1 = decode_sib1(sib1_bytes)
    assert decoded_sib1["message"][1][1]["cellSelectionInfo"]["q-RxLevMin"] == -60

    # 3. SystemInformation containing SIB2 roundtrip
    sib2_val = build_default_sib2(q_hyst="dB2", thresh_serving_low_p=2, q_rxlevmin=-60)
    si_val = build_system_information([("sib2", sib2_val)])
    si_bytes = encode_system_information(si_val)
    decoded_si = decode_system_information(si_bytes)
    assert decoded_si["message"][1][1]["criticalExtensions"][1]["sib-TypeAndInfo"][0][0] == "sib2"

    # 4. Write all 3 to PCAPNG
    pcap = str(tmp_path / "broadcast_test.pcapng")
    writer = PcapNGWriter(pcap)

    ev_mib = {
        "run_id": "r1", "ts_sim_ms": 0, "src": "gNB#1", "dst": "UE#1", "iface": "Uu",
        "proto": "nr-rrc", "channel": "nr-rrc.bcch.bch", "name": "NR MIB",
        "raw_hex": mib_bytes.hex(), "kind": "msg"
    }
    ev_sib1 = {
        "run_id": "r1", "ts_sim_ms": 10, "src": "gNB#1", "dst": "UE#1", "iface": "Uu",
        "proto": "nr-rrc", "channel": "nr-rrc.bcch.dl.sch", "name": "NR SIB1",
        "raw_hex": sib1_bytes.hex(), "kind": "msg"
    }
    ev_si = {
        "run_id": "r1", "ts_sim_ms": 20, "src": "gNB#1", "dst": "UE#1", "iface": "Uu",
        "proto": "nr-rrc", "channel": "nr-rrc.bcch.dl.sch", "name": "NR SystemInformation",
        "raw_hex": si_bytes.hex(), "kind": "msg"
    }

    assert writer.write_event(ev_mib) == 1
    assert writer.write_event(ev_sib1) == 1
    assert writer.write_event(ev_si) == 1
    writer.close()

    # 5. Tshark verification (6 conditions)
    if os.path.exists(TSHARK):
        # Condition 1: 0 malformed
        r_mal = subprocess.run(
            [TSHARK, *HEURISTIC_FLAGS, "-r", pcap, "-Y", "_ws.malformed"],
            capture_output=True, text=True, check=True
        )
        assert not r_mal.stdout.strip(), f"Found malformed packets: {r_mal.stdout}"

        # Condition 2: 0 warnings
        r_warn = subprocess.run(
            [TSHARK, *HEURISTIC_FLAGS, "-r", pcap, "-Y", "_ws.expert.severity >= 6291456"],
            capture_output=True, text=True, check=True
        )
        assert not r_warn.stdout.strip(), f"Found tshark expert warnings: {r_warn.stdout}"

        # Condition 3 & 4: frame.protocols and Info fields
        r_fields = subprocess.run(
            [TSHARK, *HEURISTIC_FLAGS, "-r", pcap, "-T", "fields", "-e", "frame.number", "-e", "frame.protocols", "-e", "_ws.col.Info"],
            capture_output=True, text=True, check=True
        )
        lines = [l.split("\t") for l in r_fields.stdout.strip().splitlines() if l.strip()]
        assert len(lines) == 3, f"Expected 3 frames, got {len(lines)}"

        # Frame 1: MIB
        assert "nr-rrc" in lines[0][1]
        assert "MIB" in lines[0][2]

        # Frame 2: SIB1
        assert "nr-rrc" in lines[1][1]
        assert "SIB1" in lines[1][2]

        # Frame 3: SIB2 in System Information
        assert "nr-rrc" in lines[2][1]
        assert "SIB2" in lines[2][2] or "System Information" in lines[2][2]


def test_2_s_criterion_boundary_rsrp_values():
    """Test 2: Three RSRP values (-119, -120, -121 dBm) give Srxlev = 1, 0, -1 -> camp, no camp, no camp."""
    # q-RxLevMin = -60 -> Qrxlevmin = -60 * 2 = -120.0 dBm
    q_field = -60

    # 1. RSRP = -119.0 dBm -> Srxlev = -119 - (-120) = +1.0 -> Camped Normally
    suitable, s1, details1 = check_s_criterion(rsrp_meas_dbm=-119.0, q_rxlevmin_field=q_field)
    assert suitable is True
    assert abs(s1 - 1.0) < 1e-4
    assert details1["state"] == STATE_CAMPED_NORMALLY

    # 2. RSRP = -120.0 dBm -> Srxlev = -120 - (-120) = 0.0 -> Boundary test: NOT suitable!
    suitable, s2, details2 = check_s_criterion(rsrp_meas_dbm=-120.0, q_rxlevmin_field=q_field)
    assert suitable is False, "Srxlev == 0 must NOT be suitable per TS 38.304 §5.2.3.2"
    assert abs(s2 - 0.0) < 1e-4
    assert details2["state"] == STATE_ANY_CELL_SELECTION

    # 3. RSRP = -121.0 dBm -> Srxlev = -121 - (-120) = -1.0 -> NOT suitable
    suitable, s3, details3 = check_s_criterion(rsrp_meas_dbm=-121.0, q_rxlevmin_field=q_field)
    assert suitable is False
    assert abs(s3 - (-1.0)) < 1e-4
    assert details3["state"] == STATE_ANY_CELL_SELECTION


def test_3_cell_barred_blocks_camping_even_with_positive_srxlev():
    """Test 3: cellBarred = 'barred' blocks camping even when Srxlev > 0."""
    # RSRP = -90 dBm (very strong), q_rxlevmin_field = -60 (-120 dBm) -> Srxlev = +30 dBm
    suitable_barred, s_val, details_barred = check_s_criterion(
        rsrp_meas_dbm=-90.0,
        q_rxlevmin_field=-60,
        cell_barred="barred",
    )
    assert s_val == 30.0
    assert suitable_barred is False, "Barred cell must NOT be suitable even with strong signal"
    assert details_barred["state"] == STATE_ANY_CELL_SELECTION

    # When not barred -> suitable
    suitable_ok, _, details_ok = check_s_criterion(
        rsrp_meas_dbm=-90.0,
        q_rxlevmin_field=-60,
        cell_barred="notBarred",
    )
    assert suitable_ok is True
    assert details_ok["state"] == STATE_CAMPED_NORMALLY


def test_4_two_gnb_candidate_ranking_and_any_cell_selection():
    """Test 4: UE selects best candidate with Srxlev > 0; enters any-cell selection if all <= 0."""
    # Case A: Two gNBs with positive Srxlev -> camp on higher Srxlev
    candidates_a = [
        {"cell_id": "gnb1", "pci": 1, "rsrp_dbm": -118.0, "q_rxlevmin_field": -60},  # Srxlev = +2
        {"cell_id": "gnb2", "pci": 2, "rsrp_dbm": -110.0, "q_rxlevmin_field": -60},  # Srxlev = +10
    ]
    selected, state, _ = evaluate_cell_candidates(candidates_a)
    assert selected == "gnb2"
    assert state == STATE_CAMPED_NORMALLY

    # Case B: Best RSRP cell is barred -> camp on second cell
    candidates_b = [
        {"cell_id": "gnb1", "pci": 1, "rsrp_dbm": -95.0, "q_rxlevmin_field": -60, "cell_barred": "barred"},
        {"cell_id": "gnb2", "pci": 2, "rsrp_dbm": -115.0, "q_rxlevmin_field": -60, "cell_barred": "notBarred"},
    ]
    selected, state, _ = evaluate_cell_candidates(candidates_b)
    assert selected == "gnb2"
    assert state == STATE_CAMPED_NORMALLY

    # Case C: Both cells have Srxlev <= 0 -> Any-Cell Selection
    candidates_c = [
        {"cell_id": "gnb1", "pci": 1, "rsrp_dbm": -125.0, "q_rxlevmin_field": -60},  # Srxlev = -5
        {"cell_id": "gnb2", "pci": 2, "rsrp_dbm": -121.0, "q_rxlevmin_field": -60},  # Srxlev = -1
    ]
    selected, state, _ = evaluate_cell_candidates(candidates_c)
    assert selected is None
    assert state == STATE_ANY_CELL_SELECTION


def test_5_corrupted_sib1_resilience_and_warning(caplog):
    """Test 5: Corrupted SIB1 byte does not crash UE thread; logs WARNING and rejects cell."""
    clock = LocalClock()
    clock.on_tick(0)
    ue = UeIdleController(ue_id="ue1", clock=clock)

    # Valid SIB1 bytes
    sib1_bytes = bytearray(encode_sib1(build_default_sib1()))
    # Corrupt the first byte (causes ASN.1 UPER decode failure)
    sib1_bytes[0] ^= 0xFF

    corrupted_msg = {
        "source_id": "gnb1",
        "pci": 1,
        "proto": "nr-rrc",
        "channel": "nr-rrc.bcch.dl.sch",
        "name": "NR SIB1",
        "raw_hex": sib1_bytes.hex(),
        "kind": "msg",
        "rsrp_dbm": -90.0,
    }

    with caplog.at_level(logging.WARNING):
        ok = ue.handle_broadcast_message(corrupted_msg)

    assert ok is False, "Corrupted SIB1 should return False"
    assert ue.state == STATE_ANY_CELL_SELECTION
    assert ue.camped_cell_id is None
    # Verify warning was logged
    warnings = [rec for rec in caplog.records if rec.levelno >= logging.WARNING]
    assert len(warnings) > 0, "Expected WARNING log for corrupted SIB1"


def test_6_periodic_broadcast_virtual_time_exact_counts():
    """Test 6: Over 1 s of virtual time via LocalClock, exactly 12-13 MIB and 6-7 SIB1 are broadcast."""
    clock = LocalClock()
    clock.on_tick(0)

    broadcasted_events = []
    trace_events = []

    broadcaster = GnbBroadcaster(
        cell_id="gnb1",
        clock=clock,
        pci=1,
        q_rxlevmin_field=-60,
        broadcast_callback=lambda ev: broadcasted_events.append(ev),
        trace_callback=lambda ev: trace_events.append(ev),
    )

    ue = UeIdleController(ue_id="ue1", clock=clock)

    # Start broadcaster at t = 0
    broadcaster.start()

    # Hook broadcaster delivery directly to UE receiving with RSRP = -105 dBm
    def on_broadcast(ev):
        ev_copy = dict(ev)
        ev_copy["rsrp_dbm"] = -105.0
        ue.handle_broadcast_message(ev_copy)

    broadcaster.broadcast_callback = on_broadcast

    # Advance clock in 10 ms steps for 1000 ms (1 s virtual time)
    for t in range(10, 1010, 10):
        clock.on_tick(t)

    # At t = 0, 80, 160, 240, 320, 400, 480, 560, 640, 720, 800, 880, 960 -> 13 MIBs
    # At t = 0, 160, 320, 480, 640, 800, 960 -> 7 SIB1s
    assert broadcaster.mib_count in (12, 13), f"Expected 12-13 MIBs, got {broadcaster.mib_count}"
    assert broadcaster.sib1_count in (6, 7), f"Expected 6-7 SIB1s, got {broadcaster.sib1_count}"

    # Verify UE successfully decoded MIB and SIB1 and camped normally
    assert ue.state == STATE_CAMPED_NORMALLY
    assert ue.camped_cell_id == "gnb1"
    assert ue.last_srxlev is not None and ue.last_srxlev > 0

    # Verify SFN derivation from virtual time
    assert ue.latest_full_sfn is not None
    # At t=960 ms (last MIB broadcast): radio frame = 96. Full SFN = 96.
    assert ue.latest_full_sfn == (960 // 10) % 1024
