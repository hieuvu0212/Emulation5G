"""Tests for Task T0.7: Cell Reselection Criteria (R-Criterion per 3GPP TS 38.304 §5.2.4.6)."""

import pytest
import yaml
from typing import Any, Dict, List, Tuple

from emu5g.common.simclock import LocalClock
from emu5g.gnb.broadcast import GnbBroadcaster
from emu5g.rrc.cell_reselection import (
    CellReselectionManager,
    calculate_r_criterion,
    parse_q_hyst,
    parse_q_offset,
)
from emu5g.rrc.cell_selection import STATE_ANY_CELL_SELECTION, STATE_CAMPED_NORMALLY
from emu5g.rrc.nr_broadcast import (
    build_default_mib,
    build_default_sib1,
    build_default_sib2,
    build_default_sib3,
    build_system_information,
    encode_mib,
    encode_sib1,
    encode_system_information,
)
from emu5g.ue.idle import UeIdleController


def setup_ue(clock: LocalClock, position=(100.0, 0.0)) -> Tuple[UeIdleController, List[Dict[str, Any]]]:
    trace_events: List[Dict[str, Any]] = []
    ue = UeIdleController(
        ue_id="UE#1",
        clock=clock,
        position=position,
        trace_callback=trace_events.append,
    )
    # Configure serving cell gnb1 in cache
    ue._cell_cache["gnb1"] = {
        "cell_id": "gnb1",
        "pci": 1,
        "cell_barred": "notBarred",
        "q_rxlevmin_field": -65,  # Qrxlevmin = -130 dBm
        "rsrp_dbm": -75.0,
        "q_hyst": "dB2",
        "t_reselection_nr": 1,  # 1 second
        "intra_freq_neigh_cell_list": [
            {"physCellId": 2, "q-OffsetCell": "dB0"}
        ],
    }
    # Configure neighbor cell gnb2 in cache
    ue._cell_cache["gnb2"] = {
        "cell_id": "gnb2",
        "pci": 2,
        "cell_barred": "notBarred",
        "q_rxlevmin_field": -65,  # Qrxlevmin = -130 dBm
        "rsrp_dbm": -70.0,
    }
    return ue, trace_events


def test_1_reselection_after_exact_treselection_tasks_scenario():
    """Test 1: Reselection to gnb2 occurs at exactly Treselection (1.0 s), not 1 tick earlier (TASKS scenario)."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    ue, events = setup_ue(clock, position=(50.0, 0.0))

    # Initial cell selection on gnb1 at t = 0
    suitable, s_rxlev = ue.evaluate_cell("gnb1", rsrp_override=-75.0)
    assert suitable
    assert ue.camped_cell_id == "gnb1"
    assert ue.camped_start_time_ms == 0

    # Advance clock to t = 1500 ms (UE camped > 1.0 s), UE moves to x = 700 m (nearer gnb2)
    clock.on_tick(1500)
    ue.set_position((700.0, 0.0))

    # Serving RSRP = -122, neighbor RSRP = -116, q-Hyst = dB2 -> Rs = -120, Rn = -116 -> Rn > Rs
    ue.evaluate_reselection(measurements_override={"gnb1": -122.0, "gnb2": -116.0})

    mgr = ue.reselection_mgr
    assert mgr.active_timer_target == "gnb2"
    assert mgr.active_timer_start_ms == 1500
    assert mgr.active_timer_expiry_ms == 2500

    # Advance clock to t = 2490 ms (1 tick before 2500 ms, 10 ms tick) -> must still be camped on gnb1
    clock.on_tick(2490)
    assert ue.camped_cell_id == "gnb1", "Reselection triggered too early (before Treselection elapsed)!"

    # Advance clock to exactly t = 2500 ms -> Treselection timer expires and triggers reselection to gnb2
    clock.on_tick(2500)
    assert ue.camped_cell_id == "gnb2", "UE failed to reselect to gnb2 at exactly Treselection!"
    assert ue.camped_pci == 2
    assert ue.state == STATE_CAMPED_NORMALLY
    assert ue.camped_start_time_ms == 2500
    assert mgr.active_timer_target is None


def test_2_reselection_condition_lost_after_0_5s_cancels_timer():
    """Test 2: Condition Rn > Rs held for only 0.5 s then lost -> timer cancelled, no reselection."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    ue, events = setup_ue(clock)

    ue.evaluate_cell("gnb1", rsrp_override=-75.0)
    assert ue.camped_cell_id == "gnb1"

    # At t = 1500 ms: condition Rn > Rs starts timer
    clock.on_tick(1500)
    ue.evaluate_reselection(measurements_override={"gnb1": -75.0, "gnb2": -70.0})
    assert ue.reselection_mgr.active_timer_target == "gnb2"

    # At t = 2000 ms (0.5 s later): channel changes so Rn <= Rs
    clock.on_tick(2000)
    ue.evaluate_reselection(measurements_override={"gnb1": -70.0, "gnb2": -75.0})
    assert ue.reselection_mgr.active_timer_target is None, "Timer was not cancelled when Rn > Rs was lost!"

    # Advance clock to t = 2500 ms and beyond: UE must remain on gnb1
    clock.on_tick(2500)
    clock.on_tick(3000)
    assert ue.camped_cell_id == "gnb1"


def test_3_ue_camped_less_than_1s_blocks_reselection_even_if_treselection_elapsed():
    """Test 3: UE camped on serving cell <= 1.0 s blocks reselection even if Treselection elapsed."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(1000)
    ue, events = setup_ue(clock, position=(700.0, 0.0))

    # UE camps on gnb1 at t = 1000 ms
    ue.evaluate_cell("gnb1", rsrp_override=-75.0)
    assert ue.camped_cell_id == "gnb1"
    assert ue.camped_start_time_ms == 1000

    # Short Treselection = 0.5 s (500 ms)
    ue._cell_cache["gnb1"]["t_reselection_nr"] = 0.5

    # At t = 1000 ms: timer starts for 500 ms (expiry 1500 ms)
    ue.evaluate_reselection(measurements_override={"gnb1": -122.0, "gnb2": -116.0})
    assert ue.reselection_mgr.active_timer_expiry_ms == 1500

    # At t = 1500 ms: Treselection (500 ms) has elapsed, but UE camped for only 500 ms (<= 1000 ms)
    clock.on_tick(1500)
    assert ue.camped_cell_id == "gnb1", "Reselection occurred before 1 second elapsed since camping!"

    # Advance to t = 2100 ms (UE camped for 1100 ms > 1.0 s)
    clock.on_tick(2100)
    # Now evaluating reselection with Treselection = 0.5 s triggers reselection after timer
    ue.evaluate_reselection(measurements_override={"gnb1": -122.0, "gnb2": -116.0})
    clock.on_tick(2600)
    assert ue.camped_cell_id == "gnb2"


def test_4_boundary_rn_equal_rs_no_reselection():
    """Test 4: Boundary Rn == Rs does NOT trigger reselection (strictly greater required)."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    ue, events = setup_ue(clock)

    ue.evaluate_cell("gnb1", rsrp_override=-75.0)
    clock.on_tick(1500)

    # Serving = -75, q_hyst = 2 -> Rs = -73
    # Neighbor = -73, q_offset = 0 -> Rn = -73
    # Rn == Rs: strictly greater is False
    rs, rn, is_better = calculate_r_criterion(-75.0, 2.0, -73.0, 0.0)
    assert rs == -73.0
    assert rn == -73.0
    assert not is_better

    ue.evaluate_reselection(measurements_override={"gnb1": -75.0, "gnb2": -73.0})
    assert ue.reselection_mgr.active_timer_target is None, "Timer started on boundary Rn == Rs!"

    clock.on_tick(3000)
    assert ue.camped_cell_id == "gnb1"


def test_5_neighbor_srxlev_le_zero_not_ranked():
    """Test 5: Neighbor cell with Srxlev <= 0 fails S-criterion and is NOT ranked per TS 38.304 §5.2.4.6."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    ue, events = setup_ue(clock)

    ue.evaluate_cell("gnb1", rsrp_override=-75.0)
    clock.on_tick(1500)

    # Neighbor RSRP = -140 dBm with q_rxlevmin = -130 dBm -> Srxlev = -10 dBm <= 0
    ue.evaluate_reselection(measurements_override={"gnb1": -75.0, "gnb2": -140.0})
    assert ue.reselection_mgr.active_timer_target is None, "Neighbor with Srxlev <= 0 was ranked!"

    clock.on_tick(3000)
    assert ue.camped_cell_id == "gnb1"


def test_6_calc_trace_event_emitted_with_all_plan_fields():
    """Test 6: TraceEvent (kind='calc') emitted with Rs, Rn, Qhyst, Qoffset, and PLAN §5 fields."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(1500)
    ue, events = setup_ue(clock)
    ue.evaluate_cell("gnb1", rsrp_override=-75.0)

    events.clear()
    ue.evaluate_reselection(measurements_override={"gnb1": -75.0, "gnb2": -70.0})

    calc_events = [e for e in events if e.get("kind") == "calc" and e.get("name") == "R-Criterion Evaluation"]
    assert len(calc_events) >= 1
    ev = calc_events[0]

    assert ev["proto"] == "nr-rrc"
    assert ev["iface"] == "Uu"
    assert ev["src"] == "UE#1"
    assert ev["dst"] in ("gnb2", "gNB#2")
    assert ev["schema_version"] == 1

    calc = ev["calc"]
    assert calc["Rs"] == -73.0
    assert calc["Rn"] == -70.0
    assert calc["Qhyst"] == 2.0
    assert calc["Qoffset"] == 0.0
    assert calc["neighbor_suitable"] is True


def test_7_intra_freq_measurement_rule_s_intrasearch_p():
    """Test 7: TS 38.304 §5.2.4.2 rule - when Srxlev > SIntraSearchP, UE skips neighbor measurement if configured."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(1500)
    ue, events = setup_ue(clock)
    ue.evaluate_cell("gnb1", rsrp_override=-75.0)

    # Serving Srxlev = -75 - (-130) = 55 dB
    # Configure s-IntraSearchP = 20 -> SIntraSearchP = 40 dB (Srxlev > SIntraSearchP)
    ue._cell_cache["gnb1"]["s_intrasearch_p"] = 20
    ue.reselection_mgr.always_measure_neighbors = False
    ue.reselection_mgr.always_measure_intra_freq = False

    ue.evaluate_reselection(measurements_override={"gnb1": -75.0, "gnb2": -70.0})
    assert ue.reselection_mgr.active_timer_target is None, "UE measured neighbors despite Srxlev > SIntraSearchP!"

    # Now drop serving RSRP to -95 dBm -> Srxlev = 35 dB <= 40 dB
    ue.evaluate_reselection(measurements_override={"gnb1": -95.0, "gnb2": -70.0})
    assert ue.reselection_mgr.active_timer_target == "gnb2", "UE failed to measure neighbors when Srxlev <= SIntraSearchP!"


@pytest.mark.slow
def test_8_spatial_movement_reselection_using_measure():
    """Test 8: Realistic spatial movement using real GnbBroadcasters and measure() per §5.5."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    events: List[Dict[str, Any]] = []
    ue = UeIdleController(
        ue_id="UE#1",
        clock=clock,
        position=(50.0, 0.0),
        trace_callback=events.append,
    )
    b1 = GnbBroadcaster(cell_id="gnb1", clock=clock, broadcast_callback=ue.handle_broadcast_message, q_rxlevmin_field=-65)
    b2 = GnbBroadcaster(cell_id="gnb2", clock=clock, broadcast_callback=ue.handle_broadcast_message, q_rxlevmin_field=-65)
    b1.start()
    b2.start()

    try:
        # Initial tick at t=0 and t=160 ms for initial cell selection window to close
        clock.on_tick(0)
        clock.on_tick(160)
        assert ue.camped_cell_id == "gnb1"
        assert ue.state == STATE_CAMPED_NORMALLY

        # Advance clock to t = 1500 ms (camped > 1 s)
        clock.on_tick(1500)

        # At t = 1500 ms, UE moves to x = 660 m (serving cell still satisfies S: Rs=-119.02 < Rn=-117.62)
        ue.set_position((660.0, 0.0))

        # Advance clock: Treselection = 1000 ms (step 80 ms)
        for t in range(1580, 2600, 80):
            clock.on_tick(t)

        assert ue.camped_cell_id == "gnb2"
        assert ue.camped_pci == 2
        assert ue.state == STATE_CAMPED_NORMALLY
    finally:
        b1.stop()
        b2.stop()


def test_9_q_offset_cell_db4_blocks_reselection():
    """Test 9: SIB3 q-OffsetCell = 'dB4' reduces Rn by 4 dB, preventing reselection (catches T3, T10)."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    ue, events = setup_ue(clock)

    ue.evaluate_cell("gnb1", rsrp_override=-75.0)
    clock.on_tick(1500)

    # Set q-OffsetCell = dB4 for neighbor pci 2
    ue._cell_cache["gnb1"]["intra_freq_neigh_cell_list"] = [
        {"physCellId": 2, "q-OffsetCell": "dB4"}
    ]

    # Serving RSRP = -75, q_hyst = 2 -> Rs = -73 dBm
    # Neighbor RSRP = -70. With q_offset = 4 -> Rn = -70 - 4 = -74 dBm < Rs (-73 dBm)
    ue.evaluate_reselection(measurements_override={"gnb1": -75.0, "gnb2": -70.0})
    assert ue.reselection_mgr.active_timer_target is None, "Reselection timer started despite Rn < Rs due to q-OffsetCell!"


def test_10_neighbor_stronger_rsrp_failing_s_criterion_not_ranked():
    """Test 10: Neighbor with stronger RSRP but failing S-criterion is NOT ranked (catches T6)."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    ue, events = setup_ue(clock)

    ue.evaluate_cell("gnb1", rsrp_override=-75.0)
    clock.on_tick(1500)

    # Neighbor is barred
    ue._cell_cache["gnb2"]["cell_barred"] = "barred"

    # Neighbor RSRP = -65 dBm (much stronger than serving -75 dBm), but barred
    ue.evaluate_reselection(measurements_override={"gnb1": -75.0, "gnb2": -65.0})
    assert ue.reselection_mgr.active_timer_target is None, "Barred neighbor fulfilling Rn > Rs was ranked!"


def test_11_sib2_q_hyst_db6_prevents_unwarranted_reselection():
    """Test 11: SIB2 with q-Hyst = 'dB6' sets Rs correctly to prevent reselection (catches T12)."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    ue, events = setup_ue(clock)

    # Feed real SIB2 with q-Hyst = dB6
    sib2 = build_default_sib2(q_hyst="dB6")
    si_val = build_system_information([("sib2", sib2)])
    raw_si = encode_system_information(si_val).hex()
    ue.handle_broadcast_message({
        "source_id": "gnb1",
        "pci": 1,
        "channel": "nr-rrc.bcch.dl.sch",
        "name": "SystemInformation",
        "raw_hex": raw_si,
    })

    assert ue._cell_cache["gnb1"].get("q_hyst") == "dB6"

    ue.evaluate_cell("gnb1", rsrp_override=-75.0)
    clock.on_tick(1500)

    # Serving RSRP = -75 -> Rs = -75 + 6 = -69 dBm
    # Neighbor RSRP = -71 -> Rn = -71 dBm < Rs (-69 dBm)
    # If q-Hyst were dB2: Rs = -73 dBm < Rn (-71 dBm) -> would start timer!
    ue.evaluate_reselection(measurements_override={"gnb1": -75.0, "gnb2": -71.0})
    assert ue.reselection_mgr.active_timer_target is None, "Timer started despite Rs > Rn with q-Hyst dB6!"


def test_12_serving_cell_s_criterion_failure_cancels_timer():
    """Test 12: When serving cell fails S-criterion, active reselection timer is cancelled immediately (P87)."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    ue, events = setup_ue(clock)

    ue.evaluate_cell("gnb1", rsrp_override=-75.0)
    clock.on_tick(1500)

    # Start timer for gnb2
    ue.evaluate_reselection(measurements_override={"gnb1": -75.0, "gnb2": -70.0})
    assert ue.reselection_mgr.active_timer_target == "gnb2"

    # Serving cell gnb1 drops to -145 dBm (< -130 dBm Qrxlevmin), failing S-criterion
    suitable, s_rxlev = ue.evaluate_cell("gnb1", rsrp_override=-145.0)
    assert not suitable
    assert ue.state == STATE_ANY_CELL_SELECTION
    assert ue.camped_cell_id is None
    assert ue.reselection_mgr.active_timer_target is None, "Active timer was not cancelled when serving cell failed S!"


def test_13_timer_expiry_remeasure_cancels_if_condition_lost():
    """Test 13: Timer expiry re-measures channel and cancels if Rn > Rs condition was lost (P94)."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    ue = UeIdleController(ue_id="UE#1", clock=clock, position=(560.0, 0.0))

    # Feed MIB & SIB1 for both
    m1 = encode_mib(build_default_mib()).hex()
    s1 = encode_sib1(build_default_sib1(q_rxlevmin=-65)).hex()
    ue.handle_broadcast_message({"source_id": "gnb1", "pci": 1, "channel": "nr-rrc.bcch.bch", "name": "NR MIB", "raw_hex": m1})
    ue.handle_broadcast_message({"source_id": "gnb1", "pci": 1, "channel": "nr-rrc.bcch.dl.sch", "name": "NR SIB1", "raw_hex": s1})
    ue.handle_broadcast_message({"source_id": "gnb2", "pci": 2, "channel": "nr-rrc.bcch.bch", "name": "NR MIB", "raw_hex": m1})
    ue.handle_broadcast_message({"source_id": "gnb2", "pci": 2, "channel": "nr-rrc.bcch.dl.sch", "name": "NR SIB1", "raw_hex": s1})

    # Camp on gnb1 with simulated past timestamp
    ue.camped_cell_id = "gnb1"
    ue.state = STATE_CAMPED_NORMALLY
    ue.camped_start_time_ms = -5000
    ue._cell_cache["gnb1"]["q_hyst"] = "dB2"
    ue._cell_cache["gnb1"]["t_reselection_nr"] = 1

    # Start timer at t = 0 with override
    ue.evaluate_reselection(measurements_override={"gnb1": -100.0, "gnb2": -90.0})
    assert ue.reselection_mgr.active_timer_target == "gnb2"

    # Move UE to x = 50 m (where gnb1 is much stronger than gnb2) without calling evaluate_reselection
    ue.position = (50.0, 0.0)

    # Advance clock to expiry (1000 ms)
    for t in range(10, 1100, 10):
        clock.on_tick(t)

    # Timer callback re-measures channel, sees gnb1 stronger, cancels timer and stays on gnb1
    assert ue.camped_cell_id == "gnb1"


def test_14_neighbor_without_mib_sib1_not_ranked_t13():
    """Test 14: Serving cell still good, neighbor stronger but without decoded MIB/SIB1 is not ranked (catches T13)."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    ue, events = setup_ue(clock)
    ue.evaluate_cell("gnb1", rsrp_override=-75.0)
    clock.on_tick(1500)

    # gnb2 has NOT decoded MIB/SIB1: q_rxlevmin_field is None
    ue._cell_cache["gnb2"]["q_rxlevmin_field"] = None

    ue.evaluate_reselection(measurements_override={"gnb1": -75.0, "gnb2": -65.0})
    assert ue.reselection_mgr.active_timer_target is None, "Neighbor without MIB/SIB1 was ranked!"


def test_15_neighbor_with_different_nr_arfcn_or_rat_not_ranked_t14(tmp_path):
    """Test 15: Neighbor with different nr_arfcn in config is not ranked for intra-freq (catches T14)."""
    cfg_file = tmp_path / "radio_config.yaml"
    cfg_data = {
        "cells": {
            "gnb1": {"rat": "5G NR", "nr_arfcn": 510000, "pci": 1},
            "gnb3": {"rat": "5G NR", "nr_arfcn": 620000, "pci": 3},
        }
    }
    with open(cfg_file, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg_data, f)

    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    ue = UeIdleController(ue_id="UE#1", clock=clock, position=(100.0, 0.0))
    ue.reselection_mgr.radio_config_path = str(cfg_file)

    ue._cell_cache["gnb1"] = {
        "cell_id": "gnb1", "pci": 1, "cell_barred": "notBarred", "q_rxlevmin_field": -65,
        "rsrp_dbm": -75.0, "q_hyst": "dB2", "t_reselection_nr": 1,
    }
    ue._cell_cache["gnb3"] = {
        "cell_id": "gnb3", "pci": 3, "cell_barred": "notBarred", "q_rxlevmin_field": -65,
        "rsrp_dbm": -60.0,
    }
    ue.evaluate_cell("gnb1", rsrp_override=-75.0)
    clock.on_tick(1500)

    ue.evaluate_reselection(measurements_override={"gnb1": -75.0, "gnb3": -60.0})
    assert ue.reselection_mgr.active_timer_target is None, "Inter-frequency neighbor gnb3 was ranked as intra-frequency!"


def test_16_neighbor_barred_at_timer_expiry_cancels_reselection_t16():
    """Test 16: Neighbor becomes barred before timer expiry; timer callback cancels reselection (catches T16)."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    # At x=700 m, gnb2 (-116.3 dBm) is stronger than gnb1 (-122.0 dBm), so Rn > Rs is satisfied
    ue = UeIdleController(ue_id="UE#1", clock=clock, position=(700.0, 0.0))

    m1 = encode_mib(build_default_mib()).hex()
    s1 = encode_sib1(build_default_sib1(q_rxlevmin=-65)).hex()
    ue.handle_broadcast_message({"source_id": "gnb1", "pci": 1, "channel": "nr-rrc.bcch.bch", "raw_hex": m1})
    ue.handle_broadcast_message({"source_id": "gnb1", "pci": 1, "channel": "nr-rrc.bcch.dl.sch", "raw_hex": s1})
    ue.handle_broadcast_message({"source_id": "gnb2", "pci": 2, "channel": "nr-rrc.bcch.bch", "raw_hex": m1})
    ue.handle_broadcast_message({"source_id": "gnb2", "pci": 2, "channel": "nr-rrc.bcch.dl.sch", "raw_hex": s1})

    # Let initial 160 ms selection window expire
    clock.on_tick(200)

    ue.camped_cell_id = "gnb1"
    ue.state = STATE_CAMPED_NORMALLY
    ue.camped_start_time_ms = -5000
    ue._cell_cache["gnb1"]["q_hyst"] = "dB2"
    ue._cell_cache["gnb1"]["t_reselection_nr"] = 1

    # Start timer for gnb2 at t=200
    ue.evaluate_reselection(measurements_override={"gnb1": -122.0, "gnb2": -116.0})
    assert ue.reselection_mgr.active_timer_target == "gnb2"

    # Before expiry, neighbor broadcasts MIB with cellBarred = barred
    ue._cell_cache["gnb2"]["cell_barred"] = "barred"

    # Advance clock to expiry (1000 ms -> 1200 ms)
    for t in range(210, 1300, 10):
        clock.on_tick(t)

    # Must cancel timer and NOT reselect gnb2
    assert ue.camped_cell_id == "gnb1", "UE reselected barred neighbor cell!"
    assert ue.reselection_mgr.active_timer_target is None


def test_17_neighbor_rsrq_below_qqualmin_not_ranked_t17():
    """Test 17: Neighbor with RSRQ below q-QualMin is not suitable and not ranked (catches T17)."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    ue, events = setup_ue(clock)
    ue.evaluate_cell("gnb1", rsrp_override=-75.0)
    clock.on_tick(1500)

    # gnb2 has q_qualmin_db = -18.0 dB, but measured RSRQ is -25.0 dB
    ue._cell_cache["gnb2"]["q_qualmin_db"] = -18.0
    ue._cell_cache["gnb2"]["rsrq_db"] = -25.0

    ue.evaluate_reselection(measurements_override={"gnb1": -75.0, "gnb2": -65.0})
    assert ue.reselection_mgr.active_timer_target is None, "Neighbor with Squal <= 0 was ranked!"


def test_18_default_ue_skips_neighbor_measurement_when_srxlev_above_s_intrasearch_t18():
    """Test 18: Default UeIdleController does not measure neighbors when Srxlev > SIntraSearchP (catches T18)."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    # Default UeIdleController (always_measure_intra_freq=False)
    ue = UeIdleController(ue_id="UE_def", clock=clock, position=(50.0, 0.0))
    ue._cell_cache["gnb1"] = {
        "cell_id": "gnb1", "pci": 1, "cell_barred": "notBarred", "q_rxlevmin_field": -65,
        "rsrp_dbm": -70.0, "q_hyst": "dB2", "t_reselection_nr": 1,
        "s_intrasearch_p": 20,  # SIntraSearchP = 40 dB
        "intra_freq_neigh_cell_list": [{"physCellId": 2, "q-OffsetCell": "dB0"}],
    }
    ue._cell_cache["gnb2"] = {
        "cell_id": "gnb2", "pci": 2, "cell_barred": "notBarred", "q_rxlevmin_field": -65,
        "rsrp_dbm": -60.0,
    }
    # Srxlev for gnb1 = -70 - (-130) = 60 dB > SIntraSearchP (40 dB)
    ue.evaluate_cell("gnb1", rsrp_override=-70.0)
    clock.on_tick(1500)

    res = ue.evaluate_reselection(measurements_override={"gnb1": -70.0, "gnb2": -60.0})
    assert res is None
    assert ue.reselection_mgr.active_timer_target is None, "Default UE measured neighbors despite Srxlev > SIntraSearchP!"
    assert ue.reselection_mgr.active_timer_target is None
