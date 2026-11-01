"""Unit and Integration Tests for Task T0.2b: Air Process and PRACH Contention Resolution.

Verifies:
1. Broadcast distribution with physical sensitivity threshold filtering (RSRP >= -140 dBm).
2. Pathloss and RSRP calculations matching 3GPP TR 38.901 UMa (Band n41, 2.55 GHz).
3. Single UE successful 4-step RACH.
4. Two UEs transmitting the same preamble in the same slot: contention arbitration,
   winning UE connects, losing UE enters backoff via LocalClock and successfully retransmits.
5. Backoff delay timing and virtual clock progression (H1, H2).
6. Backoff pseudo-randomness and deterministic repeatability (T02b-2, P29).
7. Non-contending UEs with distinct preambles both connect successfully (T02b-1, P34).
8. Contention resolution timer expiry triggers backoff and retransmission (T02b-7, P33).
9. Malformed / bad backoff values from network do not hang UE (T02b-7, P31).
10. RAR delivery isolated strictly to matching preamble and slot (H7, P35).
11. Exact physical sensitivity boundary threshold verification (H3).
12. Distance clamp (min 10 m) and pathloss formula accuracy (H4, H5, H6).
13. Oversized frame rejection and Air process socket robustness (H12, P36, P37, P39, P41).
"""

import json
import math
import random
import socket
import struct
import time
from typing import List

import pytest

from emu5g.common.simclock import LocalClock
from emu5g.radio.air import (
    AirClient,
    AirProcess,
    UeRachController,
    recv_framed_msg,
    send_framed_msg,
)
from emu5g.radio.channel import (
    compute_pathloss_uma,
    compute_rsrp,
    is_signal_detectable,
)


class FakeAir:
    """Mock Air client for deterministic virtual clock testing."""

    def __init__(self) -> None:
        self.sent: List[dict] = []
        self.on_message_callback = None

    def send(self, msg: dict) -> None:
        self.sent.append(msg)


def get_free_port() -> int:
    """Allocate an ephemeral port on 127.0.0.1."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_air_broadcast_filtering_by_sensitivity():
    """Test 1: Broadcast distribution and physical sensitivity threshold filtering.

    - Verifies 3GPP TR 38.901 UMa calculations at 50 m (-78.91 dBm) and 1000 m (-128.07 dBm).
    - Verifies UE within sensitivity threshold receives broadcast.
    - Verifies UE outside sensitivity threshold (e.g. 6000 m) is filtered out.
    """
    d3d_50, _, pl_nlos_50 = compute_pathloss_uma(50.0)
    rsrp_50 = compute_rsrp(50.0)
    assert abs(rsrp_50 - (-78.91)) < 0.1, f"Expected RSRP(50m) ~ -78.91 dBm, got {rsrp_50}"
    assert abs(pl_nlos_50 - 89.76) < 0.1, f"Expected PL_NLOS(50m) ~ 89.76 dB, got {pl_nlos_50}"

    d3d_1000, _, pl_nlos_1000 = compute_pathloss_uma(1000.0)
    rsrp_1000 = compute_rsrp(1000.0)
    assert abs(rsrp_1000 - (-128.07)) < 0.1, f"Expected RSRP(1000m) ~ -128.07 dBm, got {rsrp_1000}"

    port = get_free_port()
    air = AirProcess(host="127.0.0.1", port=port)
    air.start()

    gnb_client = AirClient(entity_id="gnb1", entity_type="gnb", air_port=port, position=(0.0, 0.0), pci=1)
    gnb_client.connect()

    ue1_msgs: List[dict] = []
    ue1_client = AirClient(entity_id="ue1", entity_type="ue", air_port=port, position=(50.0, 0.0), pci=1)
    ue1_client.on_message_callback = lambda m: ue1_msgs.append(m)
    ue1_client.connect()

    ue2_msgs: List[dict] = []
    ue2_client = AirClient(entity_id="ue2", entity_type="ue", air_port=port, position=(6000.0, 0.0), pci=1)
    ue2_client.on_message_callback = lambda m: ue2_msgs.append(m)
    ue2_client.connect()

    time.sleep(0.05)

    bcast_msg = {
        "msg_type": "BROADCAST",
        "source_id": "gnb1",
        "pci": 1,
        "payload": {"type": "SIB1", "cell_id": 1, "tac": 1},
    }
    gnb_client.send(bcast_msg)

    time.sleep(0.1)

    try:
        assert len(ue1_msgs) == 1, f"UE1 should receive broadcast, got {len(ue1_msgs)}"
        assert ue1_msgs[0]["payload"]["type"] == "SIB1"
        assert abs(ue1_msgs[0]["rsrp_dbm"] - (-78.91)) < 0.1
        assert len(ue2_msgs) == 0, f"UE2 should be filtered out by -140 dBm threshold, got {len(ue2_msgs)}"
    finally:
        ue1_client.close()
        ue2_client.close()
        gnb_client.close()
        air.stop()


def test_air_single_ue_rach_success():
    """Test 2: Single UE performs 4-step RACH through Air process to connected state."""
    port = get_free_port()
    air = AirProcess(host="127.0.0.1", port=port)
    air.start()

    gnb_client = AirClient(entity_id="gnb1", entity_type="gnb", air_port=port, position=(0.0, 0.0), pci=1)

    def gnb_handler(msg: dict):
        mtype = msg.get("msg_type")
        if mtype == "PRACH_MSG1":
            gnb_client.send({
                "msg_type": "RAR_MSG2",
                "pci": msg.get("pci", 1),
                "slot": msg.get("slot", 0),
                "rapid": msg.get("preamble_index", 15),
                "tc_rnti": 18001,
                "ta": 16,
                "ul_grant": 4660,
            })
        elif mtype == "MSG3_RRC_SETUP_REQ":
            gnb_client.send({
                "msg_type": "MSG4_RRC_SETUP",
                "pci": msg.get("pci", 1),
                "tc_rnti": msg.get("tc_rnti"),
                "contention_resolution_id": msg.get("ue_identity"),
            })

    gnb_client.on_message_callback = gnb_handler
    gnb_client.connect()

    local_clock = LocalClock(timeout_s=100.0)
    local_clock._trigger_fallback()

    ue1_client = AirClient(
        entity_id="ue1", entity_type="ue", air_port=port, position=(100.0, 0.0), pci=1, local_clock=local_clock
    )
    ue1_controller = UeRachController(ue_id="ue1", air_client=ue1_client, local_clock=local_clock, pci=1)
    ue1_client.connect()

    time.sleep(0.05)

    ue1_controller.start_rach(preamble_index=15, slot=0, ue_identity="rand_ue1_id")

    time.sleep(0.15)

    try:
        assert ue1_controller.rach_success is True, "RACH should succeed"
        assert ue1_controller.state == "CONNECTED", f"Expected state CONNECTED, got {ue1_controller.state}"
        assert ue1_controller.c_rnti == 18001, f"Expected C-RNTI 18001, got {ue1_controller.c_rnti}"
        assert ue1_controller.contention_failed is False
        assert ue1_controller.retransmissions == 0
    finally:
        ue1_client.close()
        gnb_client.close()
        local_clock.close()
        air.stop()


def test_air_two_ue_rach_contention_and_backoff():
    """Test 3: Two UEs send the SAME preamble in the SAME slot.

    - Air forwards Msg1s; gNB issues Msg2 RAR for both UEs.
    - Both UEs send Msg3 with distinct identities.
    - gNB arbitrates: UE1 wins, UE2 loses contention.
    - UE1 transitions to CONNECTED (contention resolution successful).
    - UE2 detects Contention Resolution Failure, enters BACKOFF via LocalClock.call_later.
    - When backoff expires, UE2 retransmits Msg1 and completes RACH successfully.
    """
    port = get_free_port()
    air = AirProcess(host="127.0.0.1", port=port)
    air.start()

    preambles_received: List[dict] = []
    first_rar_sent = [False]
    first_msg4_sent = [False]

    gnb_client = AirClient(entity_id="gnb1", entity_type="gnb", air_port=port, position=(0.0, 0.0), pci=1)

    def gnb_handler(msg: dict):
        mtype = msg.get("msg_type")
        if mtype == "PRACH_MSG1":
            preambles_received.append(msg)
            if len(preambles_received) == 2 and not first_rar_sent[0]:
                first_rar_sent[0] = True
                gnb_client.send({
                    "msg_type": "RAR_MSG2",
                    "pci": 1,
                    "slot": msg.get("slot", 0),
                    "rapid": msg.get("preamble_index", 23),
                    "tc_rnti": 17921,
                    "ta": 16,
                    "ul_grant": 4660,
                })
            elif len(preambles_received) > 2:
                # Retransmission from UE2: match preamble and slot sent by UE2
                gnb_client.send({
                    "msg_type": "RAR_MSG2",
                    "pci": 1,
                    "slot": msg.get("slot"),
                    "rapid": msg.get("preamble_index"),
                    "tc_rnti": 17922,
                    "ta": 16,
                    "ul_grant": 4660,
                })

        elif mtype == "MSG3_RRC_SETUP_REQ":
            tc_rnti = msg.get("tc_rnti")
            ue_identity = msg.get("ue_identity")
            if tc_rnti == 17921:
                if not first_msg4_sent[0]:
                    first_msg4_sent[0] = True
                    gnb_client.send({
                        "msg_type": "MSG4_RRC_SETUP",
                        "pci": 1,
                        "tc_rnti": 17921,
                        "contention_resolution_id": "ue_rand_1",
                        "backoff_ms": 20,
                    })
            elif tc_rnti == 17922:
                gnb_client.send({
                    "msg_type": "MSG4_RRC_SETUP",
                    "pci": 1,
                    "tc_rnti": 17922,
                    "contention_resolution_id": ue_identity,
                })

    gnb_client.on_message_callback = gnb_handler
    gnb_client.connect()

    clk1 = LocalClock(timeout_s=100.0)
    clk1.on_tick(0)
    clk1._trigger_fallback()
    ue1_client = AirClient(entity_id="ue1", entity_type="ue", air_port=port, position=(50.0, 0.0), pci=1, local_clock=clk1)
    ue1_controller = UeRachController(ue_id="ue1", air_client=ue1_client, local_clock=clk1, pci=1)
    ue1_client.connect()

    clk2 = LocalClock(timeout_s=100.0)
    clk2.on_tick(0)
    clk2._trigger_fallback()
    ue2_client = AirClient(entity_id="ue2", entity_type="ue", air_port=port, position=(60.0, 0.0), pci=1, local_clock=clk2)
    ue2_controller = UeRachController(ue_id="ue2", air_client=ue2_client, local_clock=clk2, pci=1)
    ue2_client.connect()

    time.sleep(0.05)

    ue1_controller.start_rach(preamble_index=23, slot=0, ue_identity="ue_rand_1")
    ue2_controller.start_rach(preamble_index=23, slot=0, ue_identity="ue_rand_2")

    time.sleep(0.1)

    assert ue1_controller.rach_success is True, "UE1 should win contention resolution"
    assert ue1_controller.state == "CONNECTED"
    assert ue1_controller.c_rnti == 17921

    assert ue2_controller.had_contention_failure is True, "UE2 should detect contention failure"
    assert ue2_controller.retransmissions >= 1, "UE2 should count retransmission"

    # Wait for virtual backoff timer (up to 20 ms) to expire and retransmit
    time.sleep(0.3)

    try:
        assert ue2_controller.rach_success is True, "UE2 should succeed upon retransmission"
        assert ue2_controller.state == "CONNECTED", f"UE2 should reach CONNECTED, got {ue2_controller.state}"
        assert ue2_controller.c_rnti == 17922, f"UE2 should obtain new C-RNTI 17922, got {ue2_controller.c_rnti}"
    finally:
        ue1_client.close()
        ue2_client.close()
        gnb_client.close()
        clk1.close()
        clk2.close()
        air.stop()


def test_ue_backoff_timing_via_local_clock():
    """Test 4: Virtual clock precision - no Msg1 sent before backoff expiration (kills H1, H2)."""
    clk = LocalClock(timeout_s=1000.0)
    clk.on_tick(0)
    fa = FakeAir()

    # Seed 12345 guarantees randint(0, 30) produces 13
    ue = UeRachController("ue_test", fa, clk, pci=1, seed=12345)
    ue.start_rach(preamble_index=1, slot=0, ue_identity="id1")
    ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 100})
    ue._handle_incoming_message({
        "msg_type": "MSG4_RRC_SETUP",
        "pci": 1,
        "tc_rnti": 100,
        "contention_resolution_id": "other_ue",
        "backoff_ms": 30,
    })

    assert len(fa.sent) == 2, "Only Msg1 and Msg3 should be sent so far"

    # At t = 12 (deadline - 1): Backoff timer has NOT expired
    clk.on_tick(12)
    assert len(fa.sent) == 2, "No retransmission before backoff deadline (kills H1/H2)"

    # At t = 13 (deadline): Backoff timer expires, retransmitting Msg1
    clk.on_tick(13)
    assert len(fa.sent) == 3, "Msg1 must be retransmitted exactly on backoff expiration"
    assert fa.sent[-1]["msg_type"] == "PRACH_MSG1"
    clk.close()


def test_ue_backoff_randomness_and_determinism():
    """Test 5: Backoff values are pseudo-random in [0, BI] and reproducible with same seed (T02b-2, P29)."""
    delays_run1 = []
    UeRachController.reset_rng(20261031)

    for _ in range(50):
        clk = LocalClock(timeout_s=1000.0)
        orig = clk.call_later
        # Record only backoff delays (exclude contention resolution timer 64 ms)
        clk.call_later = lambda d, cb, *a, _o=orig, **k: (delays_run1.append(d) if d <= 60 else None, _o(d, cb, *a, **k))[1]
        fa = FakeAir()
        ue = UeRachController("ueX", fa, clk, pci=1)
        ue.start_rach(preamble_index=5, slot=0, ue_identity="idX")
        ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 1})
        ue._handle_incoming_message({
            "msg_type": "MSG4_RRC_SETUP",
            "pci": 1,
            "tc_rnti": 1,
            "contention_resolution_id": "other",
            "backoff_ms": 60,
        })
        clk.close()

    assert all(0 <= d <= 60 for d in delays_run1)
    assert len(set(delays_run1)) >= 10, f"Expected varied backoff delays in [0, 60], got {set(delays_run1)}"

    # Reset seed and re-run: must produce identical sequence
    delays_run2 = []
    UeRachController.reset_rng(20261031)
    for _ in range(50):
        clk = LocalClock(timeout_s=1000.0)
        orig = clk.call_later
        clk.call_later = lambda d, cb, *a, _o=orig, **k: (delays_run2.append(d) if d <= 60 else None, _o(d, cb, *a, **k))[1]
        fa = FakeAir()
        ue = UeRachController("ueX", fa, clk, pci=1)
        ue.start_rach(preamble_index=5, slot=0, ue_identity="idX")
        ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 1})
        ue._handle_incoming_message({
            "msg_type": "MSG4_RRC_SETUP",
            "pci": 1,
            "tc_rnti": 1,
            "contention_resolution_id": "other",
            "backoff_ms": 60,
        })
        clk.close()

    assert delays_run1 == delays_run2, "Backoff generator must be reproducible with same seed"


def test_two_non_contending_ues_both_connected():
    """Test 6: Non-contending UEs (different preambles) both connect without failure (T02b-1, P34)."""
    port = get_free_port()
    air = AirProcess(host="127.0.0.1", port=port)
    air.start()

    g = AirClient("gnb1", "gnb", air_port=port, pci=1)
    msg3_list: List[dict] = []

    def gh(m: dict):
        mtype = m.get("msg_type")
        if mtype == "PRACH_MSG1":
            g.send({
                "msg_type": "RAR_MSG2",
                "pci": 1,
                "slot": m["slot"],
                "rapid": m["preamble_index"],
                "tc_rnti": 100 + m["preamble_index"],
            })
        elif mtype == "MSG3_RRC_SETUP_REQ":
            msg3_list.append(m)
            if len(msg3_list) == 2:
                for x in msg3_list:
                    g.send({
                        "msg_type": "MSG4_RRC_SETUP",
                        "pci": 1,
                        "tc_rnti": x["tc_rnti"],
                        "contention_resolution_id": x["ue_identity"],
                    })

    g.on_message_callback = gh
    g.connect()

    clks = [LocalClock(timeout_s=100.0), LocalClock(timeout_s=100.0)]
    for c in clks:
        c.on_tick(0)
        c._trigger_fallback()

    ues = []
    for i, clk in enumerate(clks):
        c = AirClient(f"ue{i+1}", "ue", air_port=port, pci=1, position=(50.0 + i, 0.0), local_clock=clk)
        ues.append((c, UeRachController(f"ue{i+1}", c, clk, pci=1)))
        c.connect()

    time.sleep(0.05)
    ues[0][1].start_rach(preamble_index=10, slot=0, ue_identity="id_1")
    ues[1][1].start_rach(preamble_index=20, slot=0, ue_identity="id_2")

    time.sleep(0.2)

    try:
        assert [u.state for _, u in ues] == ["CONNECTED", "CONNECTED"]
        assert [u.had_contention_failure for _, u in ues] == [False, False]
    finally:
        for c, _ in ues:
            c.close()
        for c in clks:
            c.close()
        g.close()
        air.stop()


def test_contention_resolution_timer_expiry():
    """Test 7: Expiry of ra-ContentionResolutionTimer triggers contention failure (T02b-7, P33)."""
    clk = LocalClock(timeout_s=1000.0)
    clk.on_tick(0)
    fa = FakeAir()

    ue = UeRachController("ueX", fa, clk, pci=1)
    ue.start_rach(preamble_index=15, slot=0, ue_identity="idX")
    ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 10})

    assert ue.state == "WAIT_MSG4"
    assert len(fa.sent) == 2  # Msg1 and Msg3

    # Advance clock past 64 ms (ra_contention_resolution_timer_ms) and past backoff (e.g. 5000 ms)
    clk.on_tick(5000)

    assert ue.had_contention_failure is True
    assert ue.retransmissions >= 1
    assert len(fa.sent) >= 3, "UE must retransmit Msg1 after timer expiration and backoff"
    clk.close()


def test_invalid_backoff_from_network_does_not_hang_ue():
    """Test 8: Malformed backoff_ms values ('abc', -5, None) fall back safely (T02b-7, P31)."""
    for bad_val in ("abc", -5, None):
        clk = LocalClock(timeout_s=1000.0)
        clk.on_tick(0)
        fa = FakeAir()

        ue = UeRachController("ueX", fa, clk, pci=1)
        ue.start_rach(preamble_index=1, slot=0, ue_identity="idX")
        ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 1})

        # Deliver invalid backoff
        ue._handle_incoming_message({
            "msg_type": "MSG4_RRC_SETUP",
            "pci": 1,
            "tc_rnti": 1,
            "contention_resolution_id": "other",
            "backoff_ms": bad_val,
        })

        assert ue.had_contention_failure is True
        # Advancing clock past default backoff must retransmit
        clk.on_tick(1000)
        assert len(fa.sent) == 3, f"Failed to retransmit with bad backoff {bad_val}"
        clk.close()


def test_rar_delivered_only_to_matching_preamble_and_slot():
    """Test 9: RAR is delivered exclusively to UEs with matching slot and preamble (kills H7, P35)."""
    port = get_free_port()
    air = AirProcess(host="127.0.0.1", port=port)
    air.start()

    g = AirClient("gnb1", "gnb", air_port=port, pci=1)
    g.connect()

    u1_msgs: List[dict] = []
    u1 = AirClient("ue1", "ue", air_port=port, pci=1)
    u1.on_message_callback = u1_msgs.append
    u1.connect()

    u2_msgs: List[dict] = []
    u2 = AirClient("ue2", "ue", air_port=port, pci=1)
    u2.on_message_callback = u2_msgs.append
    u2.connect()

    time.sleep(0.05)

    # UE1 transmits Msg1 with preamble 10, slot 0
    u1.send({"msg_type": "PRACH_MSG1", "ue_id": "ue1", "pci": 1, "preamble_index": 10, "slot": 0})
    time.sleep(0.05)

    # gNB transmits RAR specifically for preamble 10, slot 0
    g.send({"msg_type": "RAR_MSG2", "pci": 1, "slot": 0, "rapid": 10, "tc_rnti": 55})
    time.sleep(0.05)

    try:
        assert len(u1_msgs) == 1, "UE1 should receive RAR matching its preamble and slot"
        assert len(u2_msgs) == 0, "UE2 must not receive RAR intended for UE1 (kills H7)"
    finally:
        u1.close()
        u2.close()
        g.close()
        air.stop()


def test_physical_sensitivity_boundary_and_formula():
    """Test 10: Strict physical sensitivity threshold evaluation at boundary (kills H3)."""
    assert is_signal_detectable(-140.0, -140.0) is True, "Boundary >= -140.0 dBm must be detectable (kills H3)"
    assert is_signal_detectable(-140.001, -140.0) is False, "Signal below threshold must not be detectable"
    assert is_signal_detectable(-139.999, -140.0) is True


def test_pathloss_distance_clamp_and_los_accuracy():
    """Test 11: Distance clamp to 10 m and TR 38.901 pathloss formula accuracy (kills H4, H5, H6)."""
    # H5: pl_nlos must not be less than pl_los (test where pl_los > pl_nlos_prime)
    d3d, pl_los, pl_nlos = compute_pathloss_uma(10.0, fc_ghz=0.5, h_ut=20.0)
    assert pl_nlos >= pl_los, "pl_nlos must be max(pl_los, pl_nlos_prime) (kills H5)"
    assert abs(pl_nlos - 45.05) < 0.05, f"Expected pl_nlos ~ 45.05 dB, got {pl_nlos}"

    # H6: PL_LOS at 100 m follows TR 38.901 28.0 + 22.0*log10(d3D) + 20.0*log10(fc)
    d3d_100, pl_los_100, _ = compute_pathloss_uma(100.0)
    expected_los_100 = 28.0 + 22.0 * math.log10(d3d_100) + 20.0 * math.log10(2.55)
    assert abs(pl_los_100 - expected_los_100) < 0.01, "PL_LOS must use 22.0 coefficient (kills H6)"

    # H4: Air broadcast clamps distance to min 10.0 m for UMa model
    port = get_free_port()
    air = AirProcess(host="127.0.0.1", port=port)
    air.start()

    g = AirClient("gnb1", "gnb", air_port=port, position=(0.0, 0.0), pci=1)
    g.connect()

    u_msgs: List[dict] = []
    # Place UE at 5.0 m distance (< 10 m)
    u = AirClient("ue_near", "ue", air_port=port, position=(5.0, 0.0), pci=1)
    u.on_message_callback = u_msgs.append
    u.connect()

    time.sleep(0.05)
    g.send({"msg_type": "BROADCAST", "source_id": "gnb1", "pci": 1, "payload": {"test": 1}})
    time.sleep(0.05)

    try:
        assert len(u_msgs) == 1
        assert u_msgs[0]["d2d_m"] == 10.0, "Distance under 10 m must be clamped to 10.0 m (kills H4)"
    finally:
        u.close()
        g.close()
        air.stop()


def test_oversized_frame_rejected_and_robustness():
    """Test 12: Frame header exceeding 10 MiB is immediately rejected (kills H12, P36)."""
    s_client, s_server = socket.socketpair()
    s_server.settimeout(0.2)
    # Send frame header with length 11 MiB (> 10 MiB limit) followed by marker bytes
    s_client.sendall(struct.pack(">I", 11 * 1024 * 1024) + b"EXTRA")

    msg = recv_framed_msg(s_server)
    assert msg is None, "Frames exceeding 10 MiB must be rejected (kills H12)"
    # The socket buffer must not have consumed the payload in an unbounded loop
    rem = s_server.recv(5)
    assert rem == b"EXTRA"
    s_client.close()
    s_server.close()

    # P36 robustness: Air process survives malformed / missing fields
    port = get_free_port()
    air = AirProcess(host="127.0.0.1", port=port)
    air.start()

    s = socket.create_connection(("127.0.0.1", port))
    raw_bad = json.dumps({"msg_type": "REGISTER"}).encode()
    s.sendall(struct.pack(">I", len(raw_bad)) + raw_bad)
    time.sleep(0.05)

    # Valid registration after bad frame succeeds on same connection
    raw_ok = json.dumps({"msg_type": "REGISTER", "entity_id": "ueZ", "entity_type": "ue", "pci": 1}).encode()
    s.sendall(struct.pack(">I", len(raw_ok)) + raw_ok)
    time.sleep(0.05)

    try:
        assert "ueZ" in air._entities, "Valid REGISTER after malformed frame must succeed"
    finally:
        s.close()
        air.stop()


def test_air_reconnect_and_isolated_broadcast():
    """Test 13: Reconnecting entity retains registration; non-base-station broadcast dropped (P37, P39, P41)."""
    port = get_free_port()
    air = AirProcess(host="127.0.0.1", port=port)
    air.start()

    # P39: eNB cell configuration (1.835 GHz, 1200 RE)
    e = AirClient("enb1", "enb", air_port=port, position=(0.0, 0.0), pci=101)
    e.connect()

    u_msgs: List[dict] = []
    u = AirClient("ue1", "ue", air_port=port, position=(500.0, 0.0), pci=101)
    u.on_message_callback = u_msgs.append
    u.connect()

    time.sleep(0.05)
    e.send({"msg_type": "BROADCAST", "source_id": "enb1", "pci": 101, "payload": {"type": "MIB"}})
    time.sleep(0.05)

    assert len(u_msgs) == 1
    exp_rsrp = compute_rsrp(500.0, p_tx_dbm=46.0, n_re=100 * 12, fc_ghz=1.835)
    assert abs(u_msgs[0]["rsrp_dbm"] - round(exp_rsrp, 2)) < 0.05, f"Expected {exp_rsrp:.2f} dBm"

    # P41: UE attempting to send BROADCAST is rejected
    fake_ue = AirClient("ue_fake", "ue", air_port=port, pci=101)
    fake_ue.connect()
    time.sleep(0.05)
    u_msgs.clear()
    fake_ue.send({"msg_type": "BROADCAST", "source_id": "enb1", "pci": 101, "payload": {"fake": True}})
    time.sleep(0.05)
    assert len(u_msgs) == 0, "Broadcast from UE entity must be rejected"

    # P37: Reconnect with same entity_id
    u_reconnect_msgs: List[dict] = []
    u_new = AirClient("ue1", "ue", air_port=port, position=(500.0, 0.0), pci=101)
    u_new.on_message_callback = u_reconnect_msgs.append
    u_new.connect()
    time.sleep(0.05)
    u.close()
    time.sleep(0.05)

    assert "ue1" in air._entities, "ue1 must remain registered after old socket closes"
    e.send({"msg_type": "BROADCAST", "source_id": "enb1", "pci": 101, "payload": {"type": "SIB1"}})
    time.sleep(0.05)
    assert len(u_reconnect_msgs) == 1, "New socket must receive broadcast"

    fake_ue.close()
    u_new.close()
    e.close()
    air.stop()
