"""Tests for Task T0.7: Cell Reselection Criteria (R-Criterion per 3GPP TS 38.304 §5.2.4.6)."""

import pytest
from typing import Any, Dict, List, Tuple

from emu5g.common.simclock import LocalClock
from emu5g.rrc.cell_reselection import (
    CellReselectionManager,
    calculate_r_criterion,
    parse_q_hyst,
    parse_q_offset,
)
from emu5g.rrc.cell_selection import STATE_CAMPED_NORMALLY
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
        "q_rxlevmin_field": -60,  # Qrxlevmin = -120 dBm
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
        "q_rxlevmin_field": -60,  # Qrxlevmin = -120 dBm
        "rsrp_dbm": -70.0,
    }
    return ue, trace_events


def test_1_reselection_after_exact_treselection_tasks_scenario():
    """Test 1: Reselection to gnb2 occurs at exactly Treselection (1.0 s), not 1 tick earlier (TASKS scenario)."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    ue, events = setup_ue(clock)

    # Initial cell selection on gnb1 at t = 0
    suitable, s_rxlev = ue.evaluate_cell("gnb1", rsrp_override=-75.0)
    assert suitable
    assert ue.camped_cell_id == "gnb1"
    assert ue.camped_start_time_ms == 0

    # Advance clock to t = 1500 ms (UE camped > 1.0 s)
    clock.on_tick(1500)

    # Serving RSRP = -75, neighbor RSRP = -70, q-Hyst = dB2 -> Rs = -73, Rn = -70 -> Rn > Rs
    ue.evaluate_reselection(measurements_override={"gnb1": -75.0, "gnb2": -70.0})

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
    ue, events = setup_ue(clock)

    # UE camps on gnb1 at t = 1000 ms
    ue.evaluate_cell("gnb1", rsrp_override=-75.0)
    assert ue.camped_cell_id == "gnb1"
    assert ue.camped_start_time_ms == 1000

    # Short Treselection = 0.5 s (500 ms)
    ue._cell_cache["gnb1"]["t_reselection_nr"] = 0.5

    # At t = 1000 ms: timer starts for 500 ms (expiry 1500 ms)
    ue.evaluate_reselection(measurements_override={"gnb1": -75.0, "gnb2": -70.0})
    assert ue.reselection_mgr.active_timer_expiry_ms == 1500

    # At t = 1500 ms: Treselection (500 ms) has elapsed, but UE camped for only 500 ms (<= 1000 ms)
    clock.on_tick(1500)
    assert ue.camped_cell_id == "gnb1", "Reselection occurred before 1 second elapsed since camping!"

    # Advance to t = 2100 ms (UE camped for 1100 ms > 1.0 s)
    clock.on_tick(2100)
    # Now evaluating reselection with Treselection = 0.5 s triggers reselection after timer
    ue.evaluate_reselection(measurements_override={"gnb1": -75.0, "gnb2": -70.0})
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

    # Neighbor RSRP = -125 dBm with q_rxlevmin = -120 dBm -> Srxlev = -5 dBm <= 0
    ue.evaluate_reselection(measurements_override={"gnb1": -75.0, "gnb2": -125.0})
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
    assert ev["dst"] == "gnb2"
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

    # Serving Srxlev = -75 - (-120) = 45 dB
    # Configure s-IntraSearchP = 20 -> SIntraSearchP = 40 dB (Srxlev > SIntraSearchP)
    ue._cell_cache["gnb1"]["s_intrasearch_p"] = 20
    ue.reselection_mgr.always_measure_neighbors = False

    ue.evaluate_reselection(measurements_override={"gnb1": -75.0, "gnb2": -70.0})
    assert ue.reselection_mgr.active_timer_target is None, "UE measured neighbors despite Srxlev > SIntraSearchP!"

    # Now drop serving RSRP to -85 dBm -> Srxlev = 35 dB <= 40 dB
    ue.evaluate_reselection(measurements_override={"gnb1": -85.0, "gnb2": -70.0})
    assert ue.reselection_mgr.active_timer_target == "gnb2", "UE failed to measure neighbors when Srxlev <= SIntraSearchP!"


def test_8_spatial_movement_reselection_using_measure():
    """Test 8: Realistic spatial movement from near gnb1 (x=100m) to near gnb2 (x=1100m)."""
    clock = LocalClock(timeout_s=10.0)
    clock.on_tick(0)
    ue, events = setup_ue(clock, position=(100.0, 0.0))

    # Camp on gnb1 at t = 0
    ue.evaluate_cell("gnb1")
    assert ue.camped_cell_id == "gnb1"

    # Advance to t = 2000 ms (camped > 1 s)
    clock.on_tick(2000)

    # Move UE to near gnb2
    ue.set_position((1100.0, 0.0))
    # At x = 1100 m, gnb2 RSRP is ~ -89 dBm while gnb1 RSRP is ~ -130 dBm
    ue.evaluate_reselection()
    assert ue.reselection_mgr.active_timer_target == "gnb2"

    # Advance clock by Treselection (1.0 s)
    clock.on_tick(3000)
    assert ue.camped_cell_id == "gnb2"
    assert ue.state == STATE_CAMPED_NORMALLY
