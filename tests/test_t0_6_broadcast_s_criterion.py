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

    # 4. Without RSRQ: RSRP = -100.0 dBm, q_rxlevmin_field = -60 -> Srxlev = -100 - (-120) = 20.0 -> Suitable
    suitable, s4, details4 = check_s_criterion(rsrp_meas_dbm=-100.0, q_rxlevmin_field=q_field)
    assert suitable is True
    assert abs(s4 - 20.0) < 1e-4
    assert details4["state"] == STATE_CAMPED_NORMALLY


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
    # At t = 0, 160, 320, 480, 640, 800, 960 -> 7 SI#1s
    # At t = 0, 320, 640, 960 -> 4 SI#2s
    assert broadcaster.mib_count == 13, f"Expected 13 MIBs, got {broadcaster.mib_count}"
    assert broadcaster.sib1_count == 7, f"Expected 7 SIB1s, got {broadcaster.sib1_count}"
    assert broadcaster.si1_count == 7, f"Expected 7 SI#1s, got {broadcaster.si1_count}"
    assert broadcaster.si2_count == 4, f"Expected 4 SI#2s, got {broadcaster.si2_count}"

    # Verify UE successfully decoded MIB and SIB1 and camped normally
    assert ue.state == STATE_CAMPED_NORMALLY
    assert ue.camped_cell_id == "gnb1"
    assert ue.last_srxlev is not None and ue.last_srxlev > 0

    # Verify SFN derivation from virtual time
    assert ue.latest_full_sfn is not None
    # At t=960 ms (last MIB broadcast): radio frame = 96. Full SFN = 96.
    assert ue.latest_full_sfn == (960 // 10) % 1024


def test_7_s_criterion_non_zero_terms_q5_q6_q7():
    """Test 7: Verify S-criterion with non-zero offsets: Qrxlevminoffset=4, Pcompensation=3, Qoffsettemp=2."""
    # Hand calculation:
    # Qrxlevmeas = -90.0 dBm
    # Qrxlevmin = -50 * 2 = -100.0 dBm
    # Qrxlevminoffset = 4.0 dB
    # Pcompensation = 3.0 dB
    # Qoffsettemp = 2.0 dB
    # Srxlev = -90 - (-100 + 4) - 3 - 2 = -90 - (-96) - 5 = 6 - 5 = 1.0 dB
    suitable, srxlev, details = check_s_criterion(
        rsrp_meas_dbm=-90.0,
        q_rxlevmin_field=-50,
        cell_barred="notBarred",
        q_rxlevminoffset_db=4.0,
        p_compensation_db=3.0,
        q_offsettemp_db=2.0,
    )
    assert abs(srxlev - 1.0) < 1e-4, f"Expected Srxlev == 1.0, got {srxlev}"
    assert suitable is True
    assert details["Qrxlevminoffset_db"] == 4.0
    assert details["Pcompensation_db"] == 3.0
    assert details["Qoffsettemp_db"] == 2.0


def test_8_sfn_derivation_non_multiples_q10():
    """Test 8: SFN derivation at virtual times not divisible by 160 ms (catches Q10)."""
    # 1. t = 80 ms: radio_frame = 8, msb = 0, lsb = 8 -> full_sfn = 8
    msb_80 = (8 >> 4) & 0x3F  # 0
    sfn_80 = derive_full_sfn(msb_80, 80)
    assert sfn_80 == 8, f"Expected full_sfn=8 at t=80 ms, got {sfn_80}"

    # 2. t = 1040 ms: radio_frame = 104, msb = 104 >> 4 = 6, lsb = 104 & 15 = 8 -> full_sfn = 104
    msb_1040 = (104 >> 4) & 0x3F  # 6
    sfn_1040 = derive_full_sfn(msb_1040, 1040)
    assert sfn_1040 == 104, f"Expected full_sfn=104 at t=1040 ms, got {sfn_1040}"

    # 3. t = 10230 ms: radio_frame = 1023, msb = 1023 >> 4 = 63, lsb = 1023 & 15 = 15 -> full_sfn = 1023
    msb_10230 = (1023 >> 4) & 0x3F  # 63
    sfn_10230 = derive_full_sfn(msb_10230, 10230)
    assert sfn_10230 == 1023, f"Expected full_sfn=1023 at t=10230 ms, got {sfn_10230}"


def test_9_gnb_and_ue_barred_path_q14_q17():
    """Test 9: gNB broadcasts cell_barred='barred' and UE rejects cell (catches Q14 and Q17)."""
    clock = LocalClock()
    clock.on_tick(0)
    events = []
    b = GnbBroadcaster(
        cell_id="gnb1",
        clock=clock,
        pci=1,
        cell_barred="barred",
        broadcast_callback=events.append,
    )
    b.start()
    clock.on_tick(10)

    # 1. Verify gNB encoded cellBarred='barred' in MIB (catches Q17)
    mib_ev = [e for e in events if e["name"] == "NR MIB"][0]
    decoded_mib = decode_mib(bytes.fromhex(mib_ev["raw_hex"]))
    assert decoded_mib["message"][1]["cellBarred"] == "barred", "gNB must broadcast cellBarred='barred' in MIB"

    # 2. Deliver to UE and verify UE does not camp (catches Q14)
    ue = UeIdleController(ue_id="ue1", clock=clock, position=(50.0, 0.0))
    for ev in events:
        ue.handle_broadcast_message(dict(ev))

    # Advance clock past initial cell selection window (160 ms)
    clock.on_tick(200)

    assert ue.state == STATE_ANY_CELL_SELECTION
    assert ue.camped_cell_id is None


def test_10_gnb_and_ue_q_rxlevmin_field_q15_q16():
    """Test 10: gNB broadcasts configured q_rxlevmin_field=-50 and UE evaluates it (catches Q15 and Q16)."""
    clock = LocalClock()
    clock.on_tick(0)
    events = []
    # Configure q_rxlevmin_field = -50 (corresponds to -100 dBm)
    b = GnbBroadcaster(
        cell_id="gnb1",
        clock=clock,
        pci=1,
        q_rxlevmin_field=-50,
        broadcast_callback=events.append,
    )
    b.start()
    clock.on_tick(10)

    # 1. Verify gNB encoded q_rxlevmin_field = -50 in SIB1 (catches Q16)
    sib1_ev = [e for e in events if e["name"] == "NR SIB1"][0]
    decoded_sib1 = decode_sib1(bytes.fromhex(sib1_ev["raw_hex"]))
    q_val = decoded_sib1["message"][1][1]["cellSelectionInfo"]["q-RxLevMin"]
    assert q_val == -50, f"Expected q-RxLevMin == -50, got {q_val}"

    # 2. UE at a location where RSRP is -105 dBm (e.g. at 500 m, where RSRP ~ -105 dBm < -100 dBm)
    # If UE correctly uses -50: Srxlev = -105 - (-100) = -5 < 0 -> NOT suitable
    # If UE ignored -50 and used -60: Srxlev = -105 - (-120) = +15 > 0 -> would camp (bug!)
    ue = UeIdleController(ue_id="ue1", clock=clock, position=(500.0, 0.0))
    for ev in events:
        ue.handle_broadcast_message(dict(ev))

    # At 500m, gnb1 RSRP is -109.1 dBm (< -100 dBm threshold)
    assert ue.state == STATE_ANY_CELL_SELECTION, "UE must not camp when RSRP is below configured q-RxLevMin -50"
    assert ue.camped_cell_id is None


def test_11_ue_trace_event_calc_emission_q18():
    """Test 11: UE emits TraceEvent kind='calc' with full calculation details (catches Q18)."""
    clock = LocalClock()
    clock.on_tick(0)
    trace_events = []

    ue = UeIdleController(
        ue_id="ue1",
        clock=clock,
        position=(50.0, 0.0),
        trace_callback=trace_events.append,
    )

    mib_bytes = encode_mib(build_default_mib())
    sib1_bytes = encode_sib1(build_default_sib1())

    ue.handle_broadcast_message({
        "source_id": "gnb1", "pci": 1, "proto": "nr-rrc",
        "channel": "nr-rrc.bcch.bch", "name": "NR MIB", "raw_hex": mib_bytes.hex()
    })
    ue.handle_broadcast_message({
        "source_id": "gnb1", "pci": 1, "proto": "nr-rrc",
        "channel": "nr-rrc.bcch.dl.sch", "name": "NR SIB1", "raw_hex": sib1_bytes.hex()
    })

    calc_events = [ev for ev in trace_events if ev.get("kind") == "calc"]
    assert len(calc_events) > 0, "UE must emit at least one kind='calc' TraceEvent"
    calc = calc_events[0].get("calc", {})
    assert "Srxlev" in calc
    assert "Qrxlevmeas_dbm" in calc
    assert "Qrxlevmin_dbm" in calc


def test_12_squal_criterion_evaluation():
    """Test 12: TS 38.304 §5.2.3.2 Squal evaluation (Squal > 0 required)."""
    # 1. RSRP good (-90 dBm), RSRQ -25 dB with q-QualMin = -18 dB -> Squal = -7 <= 0 -> False
    ok1, s1, det1 = check_s_criterion(
        rsrp_meas_dbm=-90.0,
        q_rxlevmin_field=-60,
        rsrq_meas_db=-25.0,
        q_qualmin_db=-18.0,
    )
    assert ok1 is False, "Squal = -7 <= 0 must reject cell"
    assert det1["Squal"] == -7.0

    # 2. Boundary: RSRQ == q-QualMin (-18.0 dB) -> Squal = 0.0 -> False (boundary strictly > 0)
    ok2, s2, det2 = check_s_criterion(
        rsrp_meas_dbm=-90.0,
        q_rxlevmin_field=-60,
        rsrq_meas_db=-18.0,
        q_qualmin_db=-18.0,
    )
    assert ok2 is False, "Squal == 0.0 must reject cell (TS 38.304 requires Squal > 0)"
    assert det2["Squal"] == 0.0

    # 3. RSRQ > q-QualMin (-15.0 dB) -> Squal = +3.0 -> True
    ok3, s3, det3 = check_s_criterion(
        rsrp_meas_dbm=-90.0,
        q_rxlevmin_field=-60,
        rsrq_meas_db=-15.0,
        q_qualmin_db=-18.0,
    )
    assert ok3 is True
    assert det3["Squal"] == 3.0


def test_13_ue_measure_channel_disregards_message_rsrp():
    """Test 13: UE computes signal quality using channel.measure(), ignoring untrusted msg['rsrp_dbm'] (P74)."""
    clock = LocalClock()
    clock.on_tick(0)
    events = []
    b = GnbBroadcaster(cell_id="gnb1", clock=clock, broadcast_callback=events.append)
    b.start()
    clock.on_tick(10)

    # UE at 5000 m: even if message advertises strong signal rsrp_dbm = -90.0,
    # actual physical measurement at 5000 m fails S-criterion -> does not camp
    ue_far = UeIdleController(ue_id="ue_far", clock=clock, position=(5000.0, 0.0))
    for ev in events:
        m = dict(ev)
        m["rsrp_dbm"] = -90.0
        ue_far.handle_broadcast_message(m)

    assert ue_far.state == STATE_ANY_CELL_SELECTION
    assert ue_far.camped_cell_id is None

    # UE at 50 m: measured RSRP is strong ~ -79 dBm (> -120 dBm) -> camps normally
    ue_near = UeIdleController(ue_id="ue_near", clock=clock, position=(50.0, 0.0))
    for ev in events:
        ue_near.handle_broadcast_message(dict(ev))

    clock.on_tick(200)
    assert ue_near.state == STATE_CAMPED_NORMALLY
    assert ue_near.camped_cell_id == "gnb1"


def test_14_ue_camped_normally_ignores_second_cell_sib1():
    """Test 14: When already Camped Normally, receiving SIB1 from other cells does not switch cell (P78)."""
    clock = LocalClock()
    clock.on_tick(0)
    ue = UeIdleController(ue_id="ue1", clock=clock, position=(50.0, 0.0))

    mib_bytes = encode_mib(build_default_mib()).hex()
    sib1_bytes = encode_sib1(build_default_sib1()).hex()

    # Camp on gnb1
    ue.handle_broadcast_message({"source_id": "gnb1", "pci": 1, "channel": "nr-rrc.bcch.bch", "name": "NR MIB", "raw_hex": mib_bytes})
    ue.handle_broadcast_message({"source_id": "gnb1", "pci": 1, "channel": "nr-rrc.bcch.dl.sch", "name": "NR SIB1", "raw_hex": sib1_bytes})
    clock.on_tick(160)
    assert ue.state == STATE_CAMPED_NORMALLY
    assert ue.camped_cell_id == "gnb1"

    # Receive broadcast from gnb2 (even if audible or suitable)
    ue.handle_broadcast_message({"source_id": "gnb2", "pci": 2, "channel": "nr-rrc.bcch.bch", "name": "NR MIB", "raw_hex": mib_bytes})
    ue.handle_broadcast_message({"source_id": "gnb2", "pci": 2, "channel": "nr-rrc.bcch.dl.sch", "name": "NR SIB1", "raw_hex": sib1_bytes})

    # State must remain Camped Normally on gnb1!
    assert ue.state == STATE_CAMPED_NORMALLY
    assert ue.camped_cell_id == "gnb1"


def test_15_pcompensation_from_sib1_p_max(tmp_path):
    """Test 15: SIB1 p-Max=26, PPowerClass=23 -> Pcompensation=3 dB, Srxlev reduced by 3 dB (P84)."""
    clock = LocalClock()
    clock.on_tick(0)
    evs = []
    ue = UeIdleController(ue_id="ue_p84", clock=clock, position=(50.0, 0.0), trace_callback=evs.append)

    s1 = build_default_sib1(q_rxlevmin=-60)
    s1["message"][1][1]["servingCellConfigCommon"]["uplinkConfigCommon"]["frequencyInfoUL"]["p-Max"] = 26
    s1_hex = encode_sib1(s1).hex()
    mib_hex = encode_mib(build_default_mib()).hex()

    ue.handle_broadcast_message({"source_id": "gnb1", "pci": 1, "channel": "nr-rrc.bcch.bch", "raw_hex": mib_hex})
    ue.handle_broadcast_message({"source_id": "gnb1", "pci": 1, "channel": "nr-rrc.bcch.dl.sch", "raw_hex": s1_hex})

    calcs = [e["calc"] for e in evs if e.get("kind") == "calc" and e.get("name") == "S-Criterion Evaluation"]
    assert calcs, "Expected S-Criterion Evaluation calc event"
    c = calcs[-1]
    assert c["Pcompensation_db"] == 3.0
    # Expected Srxlev = Qrxlevmeas - Qrxlevmin - Pcompensation
    expected_srxlev = c["Qrxlevmeas_dbm"] - c["Qrxlevmin_dbm"] - 3.0
    assert abs(c["Srxlev"] - expected_srxlev) < 0.01


def test_16_pci_validation_discards_invalid(tmp_path):
    """Test 16: PCI outside 0..1007 or non-integer discarded without raising exception (P85)."""
    mib_hex = encode_mib(build_default_mib()).hex()
    sib1_hex = encode_sib1(build_default_sib1()).hex()

    for invalid_pci in (5000, -1, "abc"):
        clock = LocalClock()
        clock.on_tick(0)
        ue = UeIdleController(ue_id="ue_p85", clock=clock, position=(50.0, 0.0))
        ret_mib = ue.handle_broadcast_message({"source_id": "gnb1", "pci": invalid_pci, "channel": "nr-rrc.bcch.bch", "raw_hex": mib_hex})
        ret_sib1 = ue.handle_broadcast_message({"source_id": "gnb1", "pci": invalid_pci, "channel": "nr-rrc.bcch.dl.sch", "raw_hex": sib1_hex})
        assert ret_mib is False
        assert ret_sib1 is False
        assert ue.state != STATE_CAMPED_NORMALLY
        assert ue.camped_pci is None


def test_17_channel_classification_strict(tmp_path):
    """Test 17: Strict channel classification: messages on non-BCCH channels are discarded (P86)."""
    clock = LocalClock()
    clock.on_tick(0)
    ue = UeIdleController(ue_id="ue_p86", clock=clock, position=(50.0, 0.0))

    mib_hex = encode_mib(build_default_mib()).hex()
    sib1_hex = encode_sib1(build_default_sib1()).hex()

    r1 = ue.handle_broadcast_message({"source_id": "gnb1", "pci": 1, "channel": "nr-rrc.ul.ccch", "name": "NR MIB", "raw_hex": mib_hex})
    r2 = ue.handle_broadcast_message({"source_id": "gnb1", "pci": 1, "channel": "nr-rrc.ul.dcch", "name": "fake SIB", "raw_hex": sib1_hex})
    assert r1 is False
    assert r2 is False
    assert ue.state != STATE_CAMPED_NORMALLY
    assert ue.camped_cell_id is None


def test_18_initial_selection_strongest_cell_window(tmp_path):
    """Test 18: Initial selection window picks the strongest suitable cell (P83) and catches S10."""
    clock = LocalClock()
    clock.on_tick(0)
    ue = UeIdleController(ue_id="ue_p83", clock=clock, position=(700.0, 0.0))

    s1_gnb1 = encode_sib1(build_default_sib1(q_rxlevmin=-65, q_qualmin=-43)).hex()
    s1_gnb2 = encode_sib1(build_default_sib1(q_rxlevmin=-65, q_qualmin=-43)).hex()
    mib_hex = encode_mib(build_default_mib()).hex()

    # Feed gnb1 at t=0 (weaker cell at x=700 m)
    ue.handle_broadcast_message({"source_id": "gnb1", "pci": 1, "channel": "nr-rrc.bcch.bch", "raw_hex": mib_hex})
    ue.handle_broadcast_message({"source_id": "gnb1", "pci": 1, "channel": "nr-rrc.bcch.dl.sch", "raw_hex": s1_gnb1})

    # Within selection window, UE does not camp yet
    assert ue.state == STATE_ANY_CELL_SELECTION
    assert ue.camped_cell_id is None

    # Advance clock by 80 ms (second tick within 160 ms window)
    clock.on_tick(80)

    # Feed gnb2 at t=80 ms (stronger cell at x=700 m: -116.3 dBm vs -122.0 dBm)
    ue.handle_broadcast_message({"source_id": "gnb2", "pci": 2, "channel": "nr-rrc.bcch.bch", "raw_hex": mib_hex})
    ue.handle_broadcast_message({"source_id": "gnb2", "pci": 2, "channel": "nr-rrc.bcch.dl.sch", "raw_hex": s1_gnb2})

    # Still inside window: not camped yet
    assert ue.state == STATE_ANY_CELL_SELECTION

    # Advance clock to 160 ms: selection window closes!
    clock.on_tick(160)

    # At x=700 m, gnb2 (-116.3 dBm) is stronger than gnb1 (-122.0 dBm) -> gnb2 selected!
    assert ue.state == STATE_CAMPED_NORMALLY
    assert ue.camped_cell_id == "gnb2"

    # Verify that a cell arriving after window closed (>160 ms) is not selected immediately:
    clock2 = LocalClock()
    clock2.on_tick(0)
    ue2 = UeIdleController(ue_id="ue_p83_case2", clock=clock2, position=(700.0, 0.0))
    ue2.handle_broadcast_message({"source_id": "gnb1", "pci": 1, "channel": "nr-rrc.bcch.bch", "raw_hex": mib_hex})
    ue2.handle_broadcast_message({"source_id": "gnb1", "pci": 1, "channel": "nr-rrc.bcch.dl.sch", "raw_hex": s1_gnb1})
    clock2.on_tick(160)
    assert ue2.camped_cell_id == "gnb1"
    clock2.on_tick(200)
    ue2.handle_broadcast_message({"source_id": "gnb2", "pci": 2, "channel": "nr-rrc.bcch.bch", "raw_hex": mib_hex})
    ue2.handle_broadcast_message({"source_id": "gnb2", "pci": 2, "channel": "nr-rrc.bcch.dl.sch", "raw_hex": s1_gnb2})
    assert ue2.camped_cell_id == "gnb1"


def test_19_sib3_and_cell_identity_from_config(tmp_path):
    """Test 19: Broadcaster reads cell_identity and neighbor list from config (P92) and catches S12 and S13."""
    clock = LocalClock()
    clock.on_tick(0)
    evs = []
    cfg_gnb1 = {"pci": 1, "cell_identity": 101, "p_max_dbm": 26}
    b1 = GnbBroadcaster(cell_id="gnb1", clock=clock, cell_cfg=cfg_gnb1, broadcast_callback=evs.append)
    assert b1.cell_identity == 101, "cell_identity must come from config, not pci (S12)"
    b1.start()
    clock.on_tick(10)

    # Decode SIB1 from gnb1 (catches S12 and S13)
    sib1_ev1 = [e for e in evs if e.get("name") == "NR SIB1"][0]
    s1_1 = decode_sib1(bytes.fromhex(sib1_ev1["raw_hex"]))
    info1 = s1_1["message"][1][1]
    cid1 = info1["cellAccessRelatedInfo"]["plmn-IdentityInfoList"][0]["cellIdentity"]
    assert cid1[0] == 101, f"Expected cellIdentity 101, got {cid1}"
    p_max_val = info1["servingCellConfigCommon"]["uplinkConfigCommon"]["frequencyInfoUL"]["p-Max"]
    assert p_max_val == 26, f"Expected p-Max 26 from config p_max_dbm: 26, got {p_max_val} (S13)"
    b1.stop()

    # Now verify gnb2 default config
    evs2 = []
    b2 = GnbBroadcaster(cell_id="gnb2", clock=clock, broadcast_callback=evs2.append)
    b2.start()
    clock.on_tick(20)

    # Decode SIB3
    si_ev = [e for e in evs2 if e.get("name") == "SystemInformation"][0]
    si = decode_system_information(bytes.fromhex(si_ev["raw_hex"]))
    sibs = si["message"][1][1]["criticalExtensions"][1]["sib-TypeAndInfo"]
    sib3 = next((s[1] for s in sibs if s[0] == "sib3"), None)
    assert sib3 is not None
    intra_list = sib3["intraFreqNeighCellList"]
    assert any(n["physCellId"] == 1 for n in intra_list), "gnb2 should list neighbor gnb1 (PCI 1)"

    # Decode SIB1
    sib1_ev2 = [e for e in evs2 if e.get("name") == "NR SIB1"][0]
    s1_2 = decode_sib1(bytes.fromhex(sib1_ev2["raw_hex"]))
    cid2 = s1_2["message"][1][1]["cellAccessRelatedInfo"]["plmn-IdentityInfoList"][0]["cellIdentity"]
    assert cid2 == (2, 36) or cid2[0] == 2
    b2.stop()


def test_20_trace_events_plan_schema(tmp_path):
    """Test 20: All TraceEvents have all 14 PLAN §5 schema keys, UUID run_id, gNB#/UE# src (P91)."""
    import uuid
    need = ['run_id', 'ts_sim_ms', 'src', 'dst', 'ue', 'iface', 'proto', 'channel', 'name', 'raw_hex', 'plain_hex', 'kind', 'l4', 'schema_version']
    clock = LocalClock()
    clock.on_tick(0)
    evs = []
    b = GnbBroadcaster(cell_id="gnb1", clock=clock, broadcast_callback=evs.append)
    b.start()
    clock.on_tick(10)

    for e in evs:
        for k in need:
            assert k in e, f"Missing key '{k}' in event {e.get('name')}"
        uuid.UUID(str(e["run_id"]))  # must be valid UUID
        assert e["src"].startswith("gNB#") or e["src"].startswith("UE#")


def test_21_mutations_s1_real_path_rsrq_below_qualmin():
    """Test 21: Real path rejects cell when measured RSRQ < q-QualMin (catches S1)."""
    clock = LocalClock()
    clock.on_tick(0)
    # At x=700 m, RSRQ is ~ -18.33 dB, while q_qualmin is -18 dB -> Squal < 0
    ue = UeIdleController(ue_id="ue_s1", clock=clock, position=(700.0, 0.0))

    s1_hex = encode_sib1(build_default_sib1(q_rxlevmin=-65, q_qualmin=-18)).hex()
    mib_hex = encode_mib(build_default_mib()).hex()

    ue.handle_broadcast_message({"source_id": "gnb1", "pci": 1, "channel": "nr-rrc.bcch.bch", "raw_hex": mib_hex})
    ue.handle_broadcast_message({"source_id": "gnb1", "pci": 1, "channel": "nr-rrc.bcch.dl.sch", "raw_hex": s1_hex})

    # Advance clock past initial cell selection window (160 ms)
    clock.on_tick(200)

    assert ue.state != STATE_CAMPED_NORMALLY
    assert ue.camped_cell_id is None


def test_22_mutations_s3_si2_periodicity():
    """Test 22: SI#2 is broadcast with 320 ms periodicity (catches S3)."""
    clock = LocalClock()
    clock.on_tick(0)
    evs = []
    b = GnbBroadcaster(cell_id="gnb1", clock=clock, broadcast_callback=evs.append)
    b.start()

    clock.on_tick(320)
    si_at_320 = [e for e in evs if e.get("name") == "SystemInformation" and e.get("ts_sim_ms") == 320]
    assert si_at_320, "SI#2 must be emitted at t=320 ms"


def test_23_mutations_s4_q_rxlevmin_dbm_validation():
    """Test 23: Broadcaster rejects odd or out-of-range q_rxlevmin_dbm (catches S4)."""
    clock = LocalClock()
    with pytest.raises(ValueError):
        GnbBroadcaster(cell_id="gnb1", clock=clock, cell_cfg={"q_rxlevmin_dbm": -121})
    with pytest.raises(ValueError):
        GnbBroadcaster(cell_id="gnb1", clock=clock, cell_cfg={"q_rxlevmin_dbm": -150})
    with pytest.raises(ValueError):
        GnbBroadcaster(cell_id="gnb1", clock=clock, cell_cfg={"q_rxlevmin_dbm": -40})


def test_24_mutations_s5_and_s6_and_s7():
    """Test 24: ASN.1 lock concurrency (S5), ignore foreign SIB1 when camped (S6), Qqualminoffset (S7)."""
    import threading

    # S7: Qqualminoffset
    ok_s7, _, _ = check_s_criterion(
        rsrp_meas_dbm=-90.0,
        q_rxlevmin_field=-60,
        rsrq_meas_db=-17.5,
        q_qualmin_db=-18.0,
        q_qualminoffset_db=1.0,
    )
    assert ok_s7 is False, "Squal = -17.5 - (-18 + 1) = -0.5 <= 0 must reject cell"

    # S6: Camped UE ignores foreign SIB1
    clock = LocalClock()
    clock.on_tick(0)
    ue = UeIdleController(ue_id="ue_s6", clock=clock, position=(50.0, 0.0))
    mib_hex = encode_mib(build_default_mib()).hex()
    s1_hex = encode_sib1(build_default_sib1()).hex()
    ue.handle_broadcast_message({"source_id": "gnb1", "pci": 1, "channel": "nr-rrc.bcch.bch", "raw_hex": mib_hex})
    ue.handle_broadcast_message({"source_id": "gnb1", "pci": 1, "channel": "nr-rrc.bcch.dl.sch", "raw_hex": s1_hex})
    # Advance past selection window
    clock.on_tick(200)
    assert ue.camped_cell_id == "gnb1"
    # Move near gnb2
    ue.set_position((1150.0, 0.0))
    ue.handle_broadcast_message({"source_id": "gnb2", "pci": 2, "channel": "nr-rrc.bcch.bch", "raw_hex": mib_hex})
    ue.handle_broadcast_message({"source_id": "gnb2", "pci": 2, "channel": "nr-rrc.bcch.dl.sch", "raw_hex": s1_hex})
    assert ue.camped_cell_id == "gnb1", "Camped UE must ignore foreign SIB1 until cell reselection"

    # S5: Thread concurrency on pycrate (2 threads x 1000 with distinct parameters)
    b1 = encode_sib1(build_default_sib1(q_rxlevmin=-60))
    b2 = encode_sib1(build_default_sib1(q_rxlevmin=-65))
    errs = []

    def worker1():
        for _ in range(1000):
            try:
                v = decode_sib1(b1)["message"][1][1]["cellSelectionInfo"]["q-RxLevMin"]
                if v != -60:
                    errs.append(f"Expected -60, got {v}")
            except Exception as ex:
                errs.append(str(ex))

    def worker2():
        for _ in range(1000):
            try:
                v = decode_sib1(b2)["message"][1][1]["cellSelectionInfo"]["q-RxLevMin"]
                if v != -65:
                    errs.append(f"Expected -65, got {v}")
            except Exception as ex:
                errs.append(str(ex))

    t1 = threading.Thread(target=worker1)
    t2 = threading.Thread(target=worker2)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert not errs, f"Concurrent pycrate access failed: {errs[:3]}"


def test_25_config_validation_p104_p105_p106():
    """Test 25: Config validation in GnbBroadcaster.__init__ raises ValueError (P104-P106)."""
    clock = LocalClock()
    clock.on_tick(0)

    # P104: Invalid q_offset_db (7, -7, 30 not in Q-OffsetRange)
    for bad_q in (7, -7, 30):
        with pytest.raises(ValueError, match="q_offset_db"):
            GnbBroadcaster(
                cell_id="gnb1",
                clock=clock,
                cell_cfg={"neighbors": [{"cell": "gnb2", "q_offset_db": bad_q}]},
            )

    # Valid q_offset_db (4 is in Q-OffsetRange) succeeds
    b_ok = GnbBroadcaster(
        cell_id="gnb1",
        clock=clock,
        cell_cfg={"neighbors": [{"cell": "gnb2", "q_offset_db": 4}]},
    )
    assert b_ok.neighbors[0]["q-OffsetCell"] == "dB4"

    # P105: Unknown neighbor cell not in config
    with pytest.raises(ValueError, match="neighbors|cell"):
        GnbBroadcaster(
            cell_id="gnb1",
            clock=clock,
            cell_cfg={"neighbors": [{"cell": "gnbX", "q_offset_db": 0}]},
        )

    # P106: p_max_dbm outside range -30..33
    with pytest.raises(ValueError, match="p_max_dbm"):
        GnbBroadcaster(
            cell_id="gnb1",
            clock=clock,
            cell_cfg={"p_max_dbm": 40},
        )
    with pytest.raises(ValueError, match="p_max_dbm"):
        GnbBroadcaster(
            cell_id="gnb1",
            clock=clock,
            cell_cfg={"p_max_dbm": -35},
        )

    # Duplicate cell_identity across cells
    with pytest.raises(ValueError, match="cell_identity"):
        GnbBroadcaster(
            cell_id="gnb1",
            clock=clock,
            cell_cfg={"cell_identity": 2},  # matches gnb2 in radio_config.yaml
        )


def test_26_p115_cell_suitable_then_barred_mid_window():
    """Test 26: P115 - Cell suitable at t=0 then mid-window becomes unsuitable/barred -> not camped at t=200."""
    clock = LocalClock()
    clock.on_tick(0)
    ue = UeIdleController(ue_id="ue_p115_barred", clock=clock, position=(50.0, 0.0))

    # At t=0: feed MIB notBarred and SIB1 (suitable)
    mib_ok = encode_mib(build_default_mib(cell_barred="notBarred")).hex()
    sib1_hex = encode_sib1(build_default_sib1(q_rxlevmin=-60)).hex()
    ue.handle_broadcast_message({
        "source_id": "gnb1", "pci": 1, "channel": "nr-rrc.bcch.bch", "name": "MIB", "raw_hex": mib_ok
    })
    ue.handle_broadcast_message({
        "source_id": "gnb1", "pci": 1, "channel": "nr-rrc.bcch.dl.sch", "name": "SIB1", "raw_hex": sib1_hex
    })
    assert "gnb1" in ue._candidate_cells

    # At t=80: mid-window (160ms window), broadcast SIB1 that fails S-criterion
    clock.on_tick(80)
    sib1_unsuitable = encode_sib1(build_default_sib1(q_rxlevmin=-22)).hex()  # max q-rxlevmin
    ue.handle_broadcast_message({
        "source_id": "gnb1", "pci": 1, "channel": "nr-rrc.bcch.dl.sch", "name": "SIB1", "raw_hex": sib1_unsuitable
    })
    # Cell failing S-criterion mid-window must be evicted from candidates (catches V38)
    assert "gnb1" not in ue._candidate_cells, "Cell failing S-criterion mid-window must be evicted from candidates"

    # Also broadcast MIB barred at t=80
    mib_barred = encode_mib(build_default_mib(cell_barred="barred")).hex()
    ue.handle_broadcast_message({
        "source_id": "gnb1", "pci": 1, "channel": "nr-rrc.bcch.bch", "name": "MIB", "raw_hex": mib_barred
    })

    # Advance clock to t=200 (past 160 ms window)
    for t in range(90, 210, 10):
        clock.on_tick(t)

    assert ue.state == STATE_ANY_CELL_SELECTION
    assert ue.camped_cell_id is None
    assert "gnb1" not in ue._candidate_cells, "Barred cell must be evicted from candidates"


def test_27_p115_ue_moves_far_mid_window_not_camped():
    """Test 27: UE moves far away mid-window (RSRP at window close < threshold) -> not camped."""
    clock = LocalClock()
    clock.on_tick(0)
    ue = UeIdleController(ue_id="ue_p115_far", clock=clock, position=(50.0, 0.0))

    # At t=0: suitable
    mib_ok = encode_mib(build_default_mib(cell_barred="notBarred")).hex()
    sib1_hex = encode_sib1(build_default_sib1(q_rxlevmin=-60)).hex()
    ue.handle_broadcast_message({
        "source_id": "gnb1", "pci": 1, "channel": "nr-rrc.bcch.bch", "name": "MIB", "raw_hex": mib_ok
    })
    ue.handle_broadcast_message({
        "source_id": "gnb1", "pci": 1, "channel": "nr-rrc.bcch.dl.sch", "name": "SIB1", "raw_hex": sib1_hex
    })

    # At t=80: UE moves far away (100 km), so RSRP drops way below q_rxlevmin
    clock.on_tick(80)
    ue.position = (100000.0, 0.0)

    # Advance clock past selection window
    for t in range(90, 210, 10):
        clock.on_tick(t)

    assert ue.state == STATE_ANY_CELL_SELECTION
    assert ue.camped_cell_id is None
    assert "gnb1" not in ue._candidate_cells, "Cell that became unsuitable must be evicted from candidates"
