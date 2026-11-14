"""Test suite for Task T5.1a: Measurement Configuration and Event A3 Measurement Report (TS 38.331 §5.5).

Covers:
1. UPER codec for MeasConfig in RRCReconfiguration and MeasurementReport in UL-DCCH-Message with tshark dissection.
2. Layer 3 (L3) filtering mathematics: F_n = (1 - a) * F_{n-1} + a * M_n with k=4 (a=0.5).
3. Event A3 Time-to-Trigger (TTT=320 ms) interruption and timer reset (ping-pong prevention).
4. End-to-end Event A3 trigger and gNB reception over air channel with PDCP security.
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
from emu5g.gnb.rrc_conn import GnbRrcConnController


class LoopbackAirClient:
    """Mock air client interconnecting UE and gNB for testing RRC message exchange."""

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


def test_1_meas_config_and_report_codec_tshark_validity(tmp_path):
    """Test 1: Verify pycrate UPER encoding/decoding of MeasConfig and MeasurementReport with tshark."""
    # 1. Build and verify MeasConfig
    meas_cfg = build_meas_config(
        meas_id=1,
        meas_object_id=1,
        report_config_id=1,
        ssb_frequency=640000,
        event_type="eventA3",
        a3_offset_db=2,
        hysteresis_db=1.0,
        time_to_trigger="ms320",
    )
    reconf_bytes = encode_rrc_reconfiguration(
        tx_id=1,
        srb_id=2,
        meas_config=meas_cfg,
    )
    assert len(reconf_bytes) > 0

    decoded_reconf = decode_rrc_reconfiguration(reconf_bytes)
    assert decoded_reconf["message_type"] == "rrcReconfiguration"
    assert decoded_reconf["meas_config"] is not None
    assert len(decoded_reconf["meas_config"]["measIdToAddModList"]) == 1
    assert decoded_reconf["meas_config"]["measIdToAddModList"][0]["measId"] == 1

    # 2. Build and verify MeasurementReport
    meas_report_bytes = encode_measurement_report(
        meas_id=1,
        serv_pci=1,
        serv_rsrp_dbm=-85.0,
        serv_rsrq_db=-11.0,
        serv_sinr_db=18.0,
        neigh_meas_list=[
            {
                "pci": 2,
                "rsrp_dbm": -70.0,
                "rsrq_db": -9.0,
                "sinr_db": 22.0,
            }
        ],
    )
    assert len(meas_report_bytes) > 0

    decoded_report = decode_measurement_report(meas_report_bytes)
    assert decoded_report["message_type"] == "measurementReport"
    assert decoded_report["meas_id"] == 1
    assert decoded_report["serv_cell"]["pci"] == 1
    assert abs(decoded_report["serv_cell"]["rsrp_dbm"] - (-85.0)) <= 1.0
    assert len(decoded_report["neigh_cells"]) == 1
    assert decoded_report["neigh_cells"][0]["pci"] == 2
    assert abs(decoded_report["neigh_cells"][0]["rsrp_dbm"] - (-70.0)) <= 1.0

    # 3. Dissect with Wireshark tshark
    pcap_path = str(tmp_path / "t5_1a_codec.pcapng")
    writer = PcapNGWriter(pcap_path)
    writer.write_event({
        "kind": "msg",
        "proto": "nr-rrc",
        "channel": "nr-rrc.dl.dcch",
        "raw_hex": reconf_bytes.hex(),
        "plain_hex": reconf_bytes.hex(),
        "ts_sim_ms": 100,
    })
    writer.write_event({
        "kind": "msg",
        "proto": "nr-rrc",
        "channel": "nr-rrc.ul.dcch",
        "raw_hex": meas_report_bytes.hex(),
        "plain_hex": meas_report_bytes.hex(),
        "ts_sim_ms": 200,
    })
    writer.close()

    tshark_path = r"D:\Tools\Wireshark\tshark.exe"
    if os.path.exists(tshark_path):
        res_mal = subprocess.run([tshark_path, "-r", pcap_path, "-Y", "_ws.malformed"], capture_output=True, text=True)
        assert res_mal.stdout.strip() == "", f"Malformed packets detected: {res_mal.stdout}"

        res_v = subprocess.run([tshark_path, "-r", pcap_path, "-V"], capture_output=True, text=True)
        assert "measConfig" in res_v.stdout
        assert "eventA3" in res_v.stdout
        assert "measResults" in res_v.stdout


def test_2_l3_filter_math_and_smoothing():
    """Test 2: Verify Layer 3 filtering mathematical formula per TS 38.331 §5.5.3.2."""
    clock = LocalClock()
    ue_air = LoopbackAirClient()
    ue = UeRrcConnController(
        ue_id="ue1",
        pci=1,
        clock=clock,
        air_client=ue_air,
    )
    ue.state = STATE_RRC_CONNECTED
    ue.l3_filter_k = 4  # a = (1/2)^(4/4) = 0.5

    # Sample 0: Initial sample F_0 = M_0 = -90.0
    ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-90.0,
        neighbor_measurements=[{"pci": 2, "rsrp_dbm": -80.0}],
        current_time_ms=10,
    )
    assert abs(ue.filtered_rsrp[1] - (-90.0)) < 1e-4
    assert abs(ue.filtered_rsrp[2] - (-80.0)) < 1e-4

    # Sample 1: M_1 = -70.0 -> F_1 = 0.5 * (-90.0) + 0.5 * (-70.0) = -80.0
    ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-70.0,
        neighbor_measurements=[{"pci": 2, "rsrp_dbm": -60.0}],
        current_time_ms=20,
    )
    assert abs(ue.filtered_rsrp[1] - (-80.0)) < 1e-4
    assert abs(ue.filtered_rsrp[2] - (-70.0)) < 1e-4

    # Sample 2: M_2 = -70.0 -> F_2 = 0.5 * (-80.0) + 0.5 * (-70.0) = -75.0
    ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-70.0,
        neighbor_measurements=[{"pci": 2, "rsrp_dbm": -60.0}],
        current_time_ms=30,
    )
    assert abs(ue.filtered_rsrp[1] - (-75.0)) < 1e-4
    assert abs(ue.filtered_rsrp[2] - (-65.0)) < 1e-4

    # Sample 3: M_3 = -70.0 -> F_3 = 0.5 * (-75.0) + 0.5 * (-70.0) = -72.5
    ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-70.0,
        neighbor_measurements=[{"pci": 2, "rsrp_dbm": -60.0}],
        current_time_ms=40,
    )
    assert abs(ue.filtered_rsrp[1] - (-72.5)) < 1e-4
    assert abs(ue.filtered_rsrp[2] - (-62.5)) < 1e-4


def test_3_event_a3_ttt_interruption_resets_timer():
    """Test 3: Verify Event A3 Time-to-Trigger (TTT) resets when condition is interrupted before 320 ms."""
    clock = LocalClock()
    ue_air = LoopbackAirClient()
    ue = UeRrcConnController(
        ue_id="ue1",
        pci=1,
        clock=clock,
        air_client=ue_air,
    )
    ue.state = STATE_RRC_CONNECTED
    # Set measConfig with Event A3: Offset = 2 dB, Hysteresis = 1 dB (hysteresis IE = 2), TTT = 320 ms
    ue.meas_config = build_meas_config(
        a3_offset_db=2,
        hysteresis_db=1.0,
        time_to_trigger="ms320",
    )

    # Condition: Mn - Hys > Mp + Off <=> Mn - 1.0 > Mp + 2.0 <=> Mn - Mp > 3.0 dB
    # Step 1: at t = 100 ms, Mp = -80 dBm, Mn = -75 dBm (Mn - Mp = 5 dB > 3 dB). Entering condition met!
    ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-80.0,
        neighbor_measurements=[{"pci": 2, "rsrp_dbm": -75.0}],
        current_time_ms=100,
    )
    assert ue.a3_entering_timestamp == 100
    assert len(ue.measurement_reports_sent) == 0

    # Step 2: at t = 250 ms (150 ms elapsed, < 320 ms), condition still met.
    ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-80.0,
        neighbor_measurements=[{"pci": 2, "rsrp_dbm": -75.0}],
        current_time_ms=250,
    )
    assert ue.a3_entering_timestamp == 100
    assert len(ue.measurement_reports_sent) == 0

    # Step 3: at t = 300 ms (200 ms elapsed, < 320 ms), neighbor drops to -85 dBm (Mn - Mp = -5 dB < 3 dB).
    # Interrupted!
    ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-80.0,
        neighbor_measurements=[{"pci": 2, "rsrp_dbm": -85.0}],
        current_time_ms=300,
    )
    # Timestamp must be reset to None!
    assert ue.a3_entering_timestamp is None
    assert len(ue.measurement_reports_sent) == 0

    # Step 4: Advance past original 320 ms threshold (to t = 500 ms). No report must be sent!
    ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-80.0,
        neighbor_measurements=[{"pci": 2, "rsrp_dbm": -85.0}],
        current_time_ms=500,
    )
    assert len(ue.measurement_reports_sent) == 0


def test_4_event_a3_continuous_triggering_and_gnb_reception():
    """Test 4: Verify Event A3 triggers after continuous 320 ms and gNB receives MeasurementReport."""
    clock = LocalClock()
    ue_air = LoopbackAirClient()
    gnb_air = LoopbackAirClient()
    ue_air.set_peer(None)  # manual routing for precise control

    c_rnti = 0x4521
    k_amf = b"\x22" * 32
    k_gnb = derive_k_gnb(k_amf, 1)
    k_rrc_enc = derive_k_rrc_enc(k_gnb)
    k_rrc_int = derive_k_rrc_int(k_gnb)

    # Initialize gNB
    gnb = GnbRrcConnController(
        cell_id="gnb1",
        pci=1,
        clock=clock,
        air_client=gnb_air,
    )
    gnb.ue_contexts[c_rnti] = {
        "c_rnti": c_rnti,
        "ue_id": "ue1",
        "k_gnb": k_gnb,
        "k_rrc_enc": k_rrc_enc,
        "k_rrc_int": k_rrc_int,
        "as_security_active": True,
        "srb1_pdcp": PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb"),
    }
    gnb.ue_contexts[c_rnti]["srb1_pdcp"].set_security(
        key_int=k_rrc_int,
        key_enc=k_rrc_enc,
        enable_integrity=True,
        enable_ciphering=True,
    )

    # Initialize UE
    ue = UeRrcConnController(
        ue_id="ue1",
        pci=1,
        clock=clock,
        air_client=ue_air,
    )
    ue.c_rnti = c_rnti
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

    # gNB transmits RRCReconfiguration with MeasConfig
    meas_cfg = build_meas_config(
        meas_id=1,
        a3_offset_db=2,
        hysteresis_db=1.0,
        time_to_trigger="ms320",
    )
    gnb.send_rrc_reconfiguration(
        c_rnti=c_rnti,
        tx_id=1,
        srb_id=2,
        meas_config=meas_cfg,
    )

    assert len(gnb_air.sent_messages) == 1
    dl_reconf_msg = gnb_air.sent_messages[0]

    # Deliver to UE
    ue_air.set_peer(gnb)
    ue.handle_incoming_message(dl_reconf_msg)
    assert ue.meas_config is not None

    # Connect air links
    gnb_air.set_peer(ue)

    # Simulate radio environment over time:
    # At t = 100 ms: Mp = -85 dBm, Mn = -78 dBm (Mn - Mp = 7.0 dB > 3.0 dB)
    clock.on_tick(100)
    ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-85.0,
        neighbor_measurements=[{"pci": 2, "rsrp_dbm": -78.0, "rsrq_db": -10.0, "sinr_db": 20.0}],
        current_time_ms=100,
    )
    assert ue.a3_entering_timestamp == 100
    assert len(gnb.measurement_reports) == 0

    # At t = 250 ms: Condition continues to hold
    clock.on_tick(250)
    ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-85.0,
        neighbor_measurements=[{"pci": 2, "rsrp_dbm": -77.0, "rsrq_db": -10.0, "sinr_db": 20.0}],
        current_time_ms=250,
    )
    assert len(gnb.measurement_reports) == 0

    # At t = 420 ms (320 ms after entering condition at t=100 ms):
    clock.on_tick(420)
    rep_bytes = ue.update_radio_measurements(
        serving_pci=1,
        serving_rsrp_dbm=-85.0,
        neighbor_measurements=[{"pci": 2, "rsrp_dbm": -76.0, "rsrq_db": -10.0, "sinr_db": 21.0}],
        current_time_ms=420,
    )
    assert rep_bytes is not None

    # Verify gNB received the MeasurementReport
    assert len(gnb.measurement_reports) == 1
    gnb_rep = gnb.measurement_reports[0]
    assert gnb_rep["c_rnti"] == c_rnti
    assert gnb_rep["ue_id"] == "ue1"
    parsed_report = gnb_rep["report"]
    assert parsed_report["meas_id"] == 1
    assert parsed_report["serv_cell"]["pci"] == 1
    assert len(parsed_report["neigh_cells"]) == 1
    assert parsed_report["neigh_cells"][0]["pci"] == 2
    assert abs(parsed_report["neigh_cells"][0]["rsrp_dbm"] - (-76.0)) <= 3.0
