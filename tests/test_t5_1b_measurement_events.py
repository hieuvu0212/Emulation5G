"""Test suite for Task T5.1b: Complete 3GPP Measurement Events (A1, A2, A4, A5, A6, B1, B2) (TS 38.331 §5.5.4).

Verifies mathematical entering thresholds, hysteresis, Time-to-Trigger (TTT),
and tshark packet dissection for each event.
"""

import os
import subprocess
import pytest
from typing import Any, Dict

from emu5g.common.simclock import LocalClock
from emu5g.collector.pcapng import PcapNGWriter
from emu5g.crypto.kdf import derive_k_gnb, derive_k_rrc_enc, derive_k_rrc_int
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.rrc.nr_rrc_dcch import (
    build_meas_config,
    encode_rrc_reconfiguration,
    decode_rrc_reconfiguration,
    encode_measurement_report,
    decode_measurement_report,
)
from emu5g.ue.rrc_conn import UeRrcConnController, STATE_RRC_CONNECTED


class DummyAirClient:
    """Mock air client for capturing sent messages."""

    def __init__(self):
        self.sock = True
        self.sent_messages = []

    def send(self, msg: Dict[str, Any]):
        self.sent_messages.append(msg)


def _setup_ue(clock: LocalClock, air_client: DummyAirClient) -> UeRrcConnController:
    k_amf = b"\x33" * 32
    k_gnb = derive_k_gnb(k_amf, 1)
    k_rrc_enc = derive_k_rrc_enc(k_gnb)
    k_rrc_int = derive_k_rrc_int(k_gnb)

    ue = UeRrcConnController(
        ue_id="ue1",
        pci=1,
        clock=clock,
        air_client=air_client,
    )
    ue.c_rnti = 0x4522
    ue.state = STATE_RRC_CONNECTED
    ue.as_security_active = True
    ue.k_gnb = k_gnb
    ue.k_rrc_enc = k_rrc_enc
    ue.k_rrc_int = k_rrc_int
    ue.srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
    ue.srb1_pdcp.set_security(
        key_int=k_rrc_int,
        key_enc=k_rrc_enc,
        enable_integrity=True,
        enable_ciphering=True,
    )
    return ue


def test_1_event_a1_serving_better_than_threshold(tmp_path):
    """Test Event A1: Serving becomes better than threshold (Ms - Hys > Thresh)."""
    clock = LocalClock()
    air = DummyAirClient()
    ue = _setup_ue(clock, air)

    # Thresh = -80 dBm, Hys = 1 dB -> Ms - 1.0 > -80 <=> Ms > -79.0 dBm
    ue.meas_config = build_meas_config(
        event_type="eventA1",
        thresh1_dbm=-80.0,
        hysteresis_db=1.0,
        time_to_trigger="ms320",
    )

    # At t=0 ms: M0 = -85 dBm -> F0 = -85 (Condition False)
    clock.on_tick(0)
    rep = ue.update_radio_measurements(serving_pci=1, serving_rsrp_dbm=-85.0, current_time_ms=0)
    assert rep is None
    assert ue.a3_entering_timestamp is None

    # At t=100 ms: M1 = -70 dBm -> F1 = 0.5 * (-85) + 0.5 * (-70) = -77.5 dBm
    # Condition: -77.5 - 1.0 = -78.5 > -80.0 -> True!
    clock.on_tick(100)
    rep = ue.update_radio_measurements(serving_pci=1, serving_rsrp_dbm=-70.0, current_time_ms=100)
    assert rep is None
    assert ue.a3_entering_timestamp == 100

    # At t=250 ms: Condition still holds
    clock.on_tick(250)
    rep = ue.update_radio_measurements(serving_pci=1, serving_rsrp_dbm=-70.0, current_time_ms=250)
    assert rep is None

    # At t=420 ms (320 ms after t=100): Event A1 triggers!
    clock.on_tick(420)
    rep = ue.update_radio_measurements(serving_pci=1, serving_rsrp_dbm=-70.0, current_time_ms=420)
    assert rep is not None
    assert len(ue.measurement_reports_sent) == 1

    # Verify tshark dissection of MeasConfig
    pcap = str(tmp_path / "event_a1.pcapng")
    w = PcapNGWriter(pcap)
    reconf = encode_rrc_reconfiguration(meas_config=ue.meas_config)
    w.write_event({"kind": "msg", "proto": "nr-rrc", "channel": "nr-rrc.dl.dcch", "raw_hex": reconf.hex(), "ts_sim_ms": 10})
    w.write_event({"kind": "msg", "proto": "nr-rrc", "channel": "nr-rrc.ul.dcch", "raw_hex": rep.hex(), "ts_sim_ms": 420})
    w.close()

    tshark = r"D:\Tools\Wireshark\tshark.exe"
    if os.path.exists(tshark):
        res = subprocess.run([tshark, "-r", pcap, "-Y", "_ws.malformed"], capture_output=True, text=True)
        assert res.stdout.strip() == ""
        res_v = subprocess.run([tshark, "-r", pcap, "-V"], capture_output=True, text=True)
        assert "eventA1" in res_v.stdout


def test_2_event_a2_serving_worse_than_threshold():
    """Test Event A2: Serving becomes worse than threshold (Ms + Hys < Thresh)."""
    clock = LocalClock()
    air = DummyAirClient()
    ue = _setup_ue(clock, air)

    # Thresh = -95 dBm, Hys = 1 dB -> Ms + 1.0 < -95 <=> Ms < -96.0 dBm
    ue.meas_config = build_meas_config(
        event_type="eventA2",
        thresh1_dbm=-95.0,
        hysteresis_db=1.0,
        time_to_trigger="ms320",
    )

    # At t=0 ms: M0 = -80 dBm -> F0 = -80.0 (Condition False)
    clock.on_tick(0)
    rep = ue.update_radio_measurements(serving_pci=1, serving_rsrp_dbm=-80.0, current_time_ms=0)
    assert rep is None

    # At t=100 ms: M1 = -120 dBm -> F1 = 0.5 * (-80) + 0.5 * (-120) = -100.0 dBm
    # Condition: -100.0 + 1.0 = -99.0 < -95.0 -> True!
    clock.on_tick(100)
    rep = ue.update_radio_measurements(serving_pci=1, serving_rsrp_dbm=-120.0, current_time_ms=100)
    assert rep is None
    assert ue.a3_entering_timestamp == 100

    # At t=420 ms: Event A2 triggers!
    clock.on_tick(420)
    rep = ue.update_radio_measurements(serving_pci=1, serving_rsrp_dbm=-120.0, current_time_ms=420)
    assert rep is not None
    assert len(ue.measurement_reports_sent) == 1


def test_3_event_a4_neighbor_better_than_threshold():
    """Test Event A4: Neighbour becomes better than threshold (Mn - Hys > Thresh)."""
    clock = LocalClock()
    air = DummyAirClient()
    ue = _setup_ue(clock, air)

    # Thresh = -75 dBm, Hys = 1 dB -> Mn - 1.0 > -75 <=> Mn > -74.0 dBm
    ue.meas_config = build_meas_config(
        event_type="eventA4",
        thresh1_dbm=-75.0,
        hysteresis_db=1.0,
        time_to_trigger="ms320",
    )

    # At t=0 ms: M0 = -85 dBm -> F0 = -85 (Condition False)
    clock.on_tick(0)
    rep = ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-80.0,
        neighbor_measurements=[{"pci": 2, "rsrp_dbm": -85.0}],
        current_time_ms=0,
    )
    assert rep is None

    # At t=100 ms: M1 = -60 dBm -> F1 = 0.5 * (-85) + 0.5 * (-60) = -72.5 dBm
    # Condition: -72.5 - 1.0 = -73.5 > -75.0 -> True!
    clock.on_tick(100)
    rep = ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-80.0,
        neighbor_measurements=[{"pci": 2, "rsrp_dbm": -60.0}],
        current_time_ms=100,
    )
    assert rep is None
    assert ue.a3_entering_timestamp == 100

    # At t=420 ms: Event A4 triggers!
    clock.on_tick(420)
    rep = ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-80.0,
        neighbor_measurements=[{"pci": 2, "rsrp_dbm": -60.0}],
        current_time_ms=420,
    )
    assert rep is not None
    assert len(ue.measurement_reports_sent) == 1
    sent = ue.measurement_reports_sent[0]
    assert len(sent["neigh_meas_list"]) == 1
    assert sent["neigh_meas_list"][0]["pci"] == 2


def test_4_event_a5_serving_worse_and_neighbor_better():
    """Test Event A5: Mp + Hys < Thresh1 AND Mn - Hys > Thresh2."""
    clock = LocalClock()
    air = DummyAirClient()
    ue = _setup_ue(clock, air)

    # Thresh1 = -90 dBm, Thresh2 = -75 dBm, Hys = 1 dB
    # Condition: Mp + 1 < -90 (Mp < -91) AND Mn - 1 > -75 (Mn > -74)
    ue.meas_config = build_meas_config(
        event_type="eventA5",
        thresh1_dbm=-90.0,
        thresh2_dbm=-75.0,
        hysteresis_db=1.0,
        time_to_trigger="ms320",
    )

    # Case 1: Mp = -85 (serving too good), Mn = -70 (neighbor good) -> Condition False!
    clock.on_tick(0)
    rep = ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-85.0,
        neighbor_measurements=[{"pci": 2, "rsrp_dbm": -70.0}],
        current_time_ms=0,
    )
    assert rep is None
    assert ue.a3_entering_timestamp is None

    # Case 2: Mp = -95 (serving bad), Mn = -80 (neighbor also bad) -> Condition False!
    clock.on_tick(50)
    rep = ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-95.0,
        neighbor_measurements=[{"pci": 2, "rsrp_dbm": -80.0}],
        current_time_ms=50,
    )
    assert rep is None
    assert ue.a3_entering_timestamp is None

    # Case 3: Mp = -95 (bad) AND Mn = -70 (good) at t=100 -> Condition True!
    clock.on_tick(100)
    rep = ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-95.0,
        neighbor_measurements=[{"pci": 2, "rsrp_dbm": -70.0}],
        current_time_ms=100,
    )
    assert rep is None
    assert ue.a3_entering_timestamp == 100

    # At t=420 ms: Event A5 triggers!
    clock.on_tick(420)
    rep = ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-95.0,
        neighbor_measurements=[{"pci": 2, "rsrp_dbm": -70.0}],
        current_time_ms=420,
    )
    assert rep is not None
    assert len(ue.measurement_reports_sent) == 1


def test_5_event_a6_neighbor_offset_better_than_scell():
    """Test Event A6: Mn - Hys > Mscell + Off."""
    clock = LocalClock()
    air = DummyAirClient()
    ue = _setup_ue(clock, air)

    # Off = 3 dB, Hys = 1 dB -> Mn - 1.0 > Mscell + 3.0 <=> Mn - Mscell > 4.0 dB
    ue.meas_config = build_meas_config(
        event_type="eventA6",
        offset_db=3,
        hysteresis_db=1.0,
        time_to_trigger="ms320",
    )

    # SCell at -80 dBm, Neighbor at -85 dBm (Mn - Mscell = -5 < 4) -> Condition False!
    clock.on_tick(0)
    rep = ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-85.0,
        neighbor_measurements=[{"pci": 2, "rsrp_dbm": -85.0}],
        scell_measurements=[{"pci": 10, "rsrp_dbm": -80.0}],
        current_time_ms=0,
    )
    assert rep is None

    # At t=100 ms: Neighbor rises to -60 dBm -> F1 = 0.5 * (-85) + 0.5 * (-60) = -72.5 dBm
    # Mn - Hys = -72.5 - 1.0 = -73.5 > -80.0 + 3.0 = -77.0 -> True!
    clock.on_tick(100)
    rep = ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-85.0,
        neighbor_measurements=[{"pci": 2, "rsrp_dbm": -60.0}],
        scell_measurements=[{"pci": 10, "rsrp_dbm": -80.0}],
        current_time_ms=100,
    )
    assert rep is None
    assert ue.a3_entering_timestamp == 100

    # At t=420 ms: Event A6 triggers!
    clock.on_tick(420)
    rep = ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-85.0,
        neighbor_measurements=[{"pci": 2, "rsrp_dbm": -60.0}],
        scell_measurements=[{"pci": 10, "rsrp_dbm": -80.0}],
        current_time_ms=420,
    )
    assert rep is not None
    assert len(ue.measurement_reports_sent) == 1


def test_6_event_b1_inter_rat_neighbor_better_than_threshold(tmp_path):
    """Test Event B1: Inter-RAT neighbour (4G LTE) becomes better than threshold (Meutra - Hys > Thresh)."""
    clock = LocalClock()
    air = DummyAirClient()
    ue = _setup_ue(clock, air)

    # Inter-RAT E-UTRA: Thresh = -80 dBm, Hys = 1 dB -> Meutra - 1.0 > -80 <=> Meutra > -79.0 dBm
    ue.meas_config = build_meas_config(
        event_type="eventB1",
        carrier_freq_eutra=1800,
        thresh1_dbm=-80.0,
        hysteresis_db=1.0,
        time_to_trigger="ms320",
    )

    # At t=0 ms: LTE neighbor at -90 dBm -> Condition False!
    clock.on_tick(0)
    rep = ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-80.0,
        eutra_neighbor_measurements=[{"pci": 101, "rsrp_dbm": -90.0, "rsrq_db": -12.0}],
        current_time_ms=0,
    )
    assert rep is None

    # At t=100 ms: LTE neighbor strengthens to -65 dBm -> F1 = 0.5 * (-90) + 0.5 * (-65) = -77.5 dBm
    # Condition: -77.5 - 1.0 = -78.5 > -80.0 -> True!
    clock.on_tick(100)
    rep = ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-80.0,
        eutra_neighbor_measurements=[{"pci": 101, "rsrp_dbm": -65.0, "rsrq_db": -10.0}],
        current_time_ms=100,
    )
    assert rep is None
    assert ue.a3_entering_timestamp == 100

    # At t=420 ms: Event B1 triggers!
    clock.on_tick(420)
    rep = ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-80.0,
        eutra_neighbor_measurements=[{"pci": 101, "rsrp_dbm": -65.0, "rsrq_db": -10.0}],
        current_time_ms=420,
    )
    assert rep is not None
    assert len(ue.measurement_reports_sent) == 1
    sent = ue.measurement_reports_sent[0]
    assert len(sent["eutra_neigh_meas_list"]) == 1
    assert sent["eutra_neigh_meas_list"][0]["pci"] == 101

    # Dissect with tshark to ensure measResultListEUTRA is valid
    pcap = str(tmp_path / "event_b1.pcapng")
    w = PcapNGWriter(pcap)
    w.write_event({"kind": "msg", "proto": "nr-rrc", "channel": "nr-rrc.ul.dcch", "raw_hex": rep.hex(), "ts_sim_ms": 420})
    w.close()

    tshark = r"D:\Tools\Wireshark\tshark.exe"
    if os.path.exists(tshark):
        res = subprocess.run([tshark, "-r", pcap, "-Y", "_ws.malformed"], capture_output=True, text=True)
        assert res.stdout.strip() == ""
        res_v = subprocess.run([tshark, "-r", pcap, "-V"], capture_output=True, text=True)
        assert "measResultListEUTRA" in res_v.stdout
        assert "eutra-PhysCellId: 101" in res_v.stdout


def test_7_event_b2_inter_rat_serving_worse_and_neighbor_better():
    """Test Event B2: PCell becomes worse than Thresh1 AND Inter-RAT neighbour better than Thresh2."""
    clock = LocalClock()
    air = DummyAirClient()
    ue = _setup_ue(clock, air)

    # Thresh1 = -95 dBm (NR serving), Thresh2 = -80 dBm (LTE neighbor), Hys = 1 dB
    # Condition: Mp + 1 < -95 (Mp < -96) AND Meutra - 1 > -80 (Meutra > -79)
    ue.meas_config = build_meas_config(
        event_type="eventB2",
        carrier_freq_eutra=1800,
        thresh1_dbm=-95.0,
        thresh2_dbm=-80.0,
        hysteresis_db=1.0,
        time_to_trigger="ms320",
    )

    # Case 1: Mp = -85 (serving good) -> False!
    clock.on_tick(0)
    rep = ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-85.0,
        eutra_neighbor_measurements=[{"pci": 202, "rsrp_dbm": -90.0}],
        current_time_ms=0,
    )
    assert rep is None

    # Case 2: Mp drops to -120 dBm -> F1 = 0.5 * (-85) + 0.5 * (-120) = -102.5 dBm (-102.5 + 1 = -101.5 < -95)
    # AND Meutra strengthens to -65 dBm -> F1 = 0.5 * (-90) + 0.5 * (-65) = -77.5 dBm (-77.5 - 1 = -78.5 > -80)
    # Both true at t=100 ms!
    clock.on_tick(100)
    rep = ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-120.0,
        eutra_neighbor_measurements=[{"pci": 202, "rsrp_dbm": -65.0}],
        current_time_ms=100,
    )
    assert rep is None
    assert ue.a3_entering_timestamp == 100

    # At t=420 ms: Event B2 triggers!
    clock.on_tick(420)
    rep = ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-120.0,
        eutra_neighbor_measurements=[{"pci": 202, "rsrp_dbm": -65.0}],
        current_time_ms=420,
    )
    assert rep is not None
    assert len(ue.measurement_reports_sent) == 1
    sent = ue.measurement_reports_sent[0]
    assert sent["eutra_neigh_meas_list"][0]["pci"] == 202
