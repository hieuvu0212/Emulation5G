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
14. Targeted test coverage for I1..I14 mutations and Review 11 behaviors.
"""

import json
import math
import random
import socket
import struct
import threading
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

    - Air forwards Msg1s; gNB issues Msg2 RAR with bi=2 (20 ms) for both UEs.
    - Both UEs send Msg3 with distinct identities.
    - gNB arbitrates: UE1 wins, UE2 loses contention (Msg4 has NO backoff_ms).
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
                    "bi": 2,  # 20 ms backoff in RAR (TS 38.321)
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
    # RAR carries bi=3 (30 ms)
    ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 100, "bi": 3})
    ue._handle_incoming_message({
        "msg_type": "MSG4_RRC_SETUP",
        "pci": 1,
        "tc_rnti": 100,
        "contention_resolution_id": "other_ue",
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

    for i in range(25):
        clk = LocalClock(timeout_s=1000.0)
        orig = clk.call_later
        # Record only backoff delays (exclude contention resolution timer 64 ms and ra-ResponseWindow)
        clk.call_later = lambda d, cb, *a, _o=orig, **k: (delays_run1.append(d) if getattr(cb, "__name__", "") == "_on_backoff_expired" else None, _o(d, cb, *a, **k))[1]
        fa = FakeAir()
        ue = UeRachController(f"ue_{i}", fa, clk, pci=1, seed=20261031 + i)
        ue.start_rach(preamble_index=5, slot=0, ue_identity="idX")
        ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 1, "bi": 5})  # bi=5 is 60 ms
        ue._handle_incoming_message({
            "msg_type": "MSG4_RRC_SETUP",
            "pci": 1,
            "tc_rnti": 1,
            "contention_resolution_id": "other",
        })
        clk.close()

    assert all(0 <= d <= 60 for d in delays_run1)
    assert len(set(delays_run1)) >= 10, f"Expected varied backoff delays in [0, 60], got {set(delays_run1)}"

    # Re-run: must produce identical sequence
    delays_run2 = []
    for i in range(25):
        clk = LocalClock(timeout_s=1000.0)
        orig = clk.call_later
        clk.call_later = lambda d, cb, *a, _o=orig, **k: (delays_run2.append(d) if getattr(cb, "__name__", "") == "_on_backoff_expired" else None, _o(d, cb, *a, **k))[1]
        fa = FakeAir()
        ue = UeRachController(f"ue_{i}", fa, clk, pci=1, seed=20261031 + i)
        ue.start_rach(preamble_index=5, slot=0, ue_identity="idX")
        ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 1, "bi": 5})
        ue._handle_incoming_message({
            "msg_type": "MSG4_RRC_SETUP",
            "pci": 1,
            "tc_rnti": 1,
            "contention_resolution_id": "other",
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
    """Test 8: Malformed bi values ('abc', -5, 99) in RAR fall back safely to 0 (T02b-7, P31)."""
    for bad_bi in ("abc", -5, 99):
        clk = LocalClock(timeout_s=1000.0)
        clk.on_tick(0)
        fa = FakeAir()

        ue = UeRachController("ueX", fa, clk, pci=1)
        ue.start_rach(preamble_index=1, slot=0, ue_identity="idX")
        ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 1, "bi": bad_bi})

        # Deliver Msg4 without backoff
        ue._handle_incoming_message({
            "msg_type": "MSG4_RRC_SETUP",
            "pci": 1,
            "tc_rnti": 1,
            "contention_resolution_id": "other",
        })

        assert ue.had_contention_failure is True
        # PREAMBLE_BACKOFF is 0 when bi is invalid (TS 38.321 §5.1.4), so next tick triggers retransmission
        clk.on_tick(1)
        assert len(fa.sent) == 3, f"Failed to retransmit with bad bi {bad_bi}"
        assert fa.sent[-1]["msg_type"] == "PRACH_MSG1"
        clk.close()


def test_rar_no_bi_and_msg4_backoff_yields_zero_delay():
    """TS 38.321 §5.1.4: When RAR contains no BI, PREAMBLE_BACKOFF is 0 ms.
    Msg4 carries no backoff parameter; any backoff_ms in Msg4 is ignored and yields 0 delay (T02b-18).
    """
    clk = LocalClock(timeout_s=1000.0)
    clk.on_tick(0)
    delays = []
    orig = clk.call_later
    clk.call_later = lambda d, cb, *a, _o=orig, **k: (delays.append(d) if getattr(cb, "__name__", "") == "_on_backoff_expired" else None, _o(d, cb, *a, **k))[1]
    fa = FakeAir()
    ue = UeRachController("ue_no_bi", fa, clk, pci=1, seed=12345)
    ue.start_rach(preamble_index=1, slot=0, ue_identity="idH2")
    ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 10})  # No BI in RAR
    ue._handle_incoming_message({
        "msg_type": "MSG4_RRC_SETUP",
        "pci": 1,
        "tc_rnti": 10,
        "contention_resolution_id": "other_ue",
        "backoff_ms": 40,
    })
    clk.close()
    assert len(delays) == 1
    assert delays[0] == 0, "Backoff delay must be 0 ms when RAR lacks BI (Msg4 has no backoff field)"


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

    deadline = time.time() + 1.0
    while time.time() < deadline and "ueZ" not in air._entities:
        time.sleep(0.02)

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


# ==============================================================================
# Targeted Tests for Review 11 (Mutations I1..I14 and P42..P50 behaviors)
# ==============================================================================


def test_ue_ignores_msg4_with_mismatched_tc_rnti():
    """UE ignores Msg4 when tc_rnti does not match its allocated tc_rnti (kills I1)."""
    clk = LocalClock(timeout_s=1000.0)
    clk.on_tick(0)
    fa = FakeAir()
    ue = UeRachController("ue1", fa, clk, pci=1)
    ue.start_rach(preamble_index=10, slot=0, ue_identity="ue1_id")
    ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 100})
    assert ue.state == "WAIT_MSG4"

    # Mismatched tc_rnti 200 in Msg4
    ue._handle_incoming_message({
        "msg_type": "MSG4_RRC_SETUP",
        "pci": 1,
        "tc_rnti": 200,
        "contention_resolution_id": "other_id",
    })
    assert ue.state == "WAIT_MSG4", "UE must ignore Msg4 with mismatched tc_rnti (kills I1)"
    assert ue.had_contention_failure is False
    clk.close()


def test_air_msg4_delivered_only_to_matching_tc_rnti_ue():
    """Air delivers Msg4 only to UEs matching tc_rnti, not all UEs in cell (kills I2)."""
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
    # ue1 sends Msg1 (pci 1, slot 0, preamble 10)
    u1.send({"msg_type": "PRACH_MSG1", "ue_id": "ue1", "pci": 1, "preamble_index": 10, "slot": 0})
    time.sleep(0.05)
    # gNB sends RAR with tc_rnti 100 for preamble 10
    g.send({"msg_type": "RAR_MSG2", "pci": 1, "slot": 0, "rapid": 10, "tc_rnti": 100})
    time.sleep(0.05)
    u1_msgs.clear()
    u2_msgs.clear()

    # gNB sends Msg4 for tc_rnti 100
    g.send({"msg_type": "MSG4_RRC_SETUP", "pci": 1, "tc_rnti": 100, "contention_resolution_id": "ue1_id"})
    time.sleep(0.05)

    try:
        assert len(u1_msgs) == 1, "ue1 must receive Msg4 matching its tc_rnti"
        assert len(u2_msgs) == 0, "ue2 must NOT receive Msg4 intended for ue1's tc_rnti (kills I2)"
    finally:
        u1.close()
        u2.close()
        g.close()
        air.stop()


def test_air_clock_determines_slot_ignoring_ue_slot():
    """AirProcess with clock calculates slot from clock, ignoring slot declared by UE (kills I3)."""
    air_clk = LocalClock(timeout_s=1000.0)
    air_clk.on_tick(1000)
    port = get_free_port()
    air = AirProcess(host="127.0.0.1", port=port, clock=air_clk)
    air.start()

    g_msgs: List[dict] = []
    g = AirClient("gnb1", "gnb", air_port=port, pci=1)
    g.on_message_callback = g_msgs.append
    g.connect()

    u = AirClient("ue1", "ue", air_port=port, pci=1)
    u.connect()
    time.sleep(0.05)

    # UE sends Msg1 declaring slot 42, but clock is at 1000 ms
    u.send({"msg_type": "PRACH_MSG1", "pci": 1, "preamble_index": 5, "slot": 42})
    time.sleep(0.05)

    try:
        assert len(g_msgs) == 1
        assert g_msgs[0]["slot"] == 1000, "Air must set slot to clock.now_ms() // 1 (kills I3)"
    finally:
        u.close()
        g.close()
        air.stop()
        air_clk.close()


def test_air_broadcast_sender_validation_and_source_id_override():
    """Air drops broadcast from UE and overrides spoofed source_id with sender_id (kills I4, I5)."""
    port = get_free_port()
    air = AirProcess(host="127.0.0.1", port=port)
    air.start()

    u_rx_msgs: List[dict] = []
    u_rx = AirClient("ue_rx", "ue", air_port=port, pci=1, position=(50.0, 0.0))
    u_rx.on_message_callback = u_rx_msgs.append
    u_rx.connect()

    # I4: UE attempting BROADCAST
    u_bad = AirClient("ue_bad", "ue", air_port=port, pci=1)
    u_bad.connect()
    time.sleep(0.05)
    u_bad.send({"msg_type": "BROADCAST", "pci": 1, "payload": {"data": "bad"}})
    time.sleep(0.05)
    assert len(u_rx_msgs) == 0, "Air must reject BROADCAST from non-base-station (kills I4)"

    # I5: gNB1 sends BROADCAST with spoofed source_id="gnb_fake"
    g = AirClient("gnb1", "gnb", air_port=port, pci=1)
    g.connect()
    time.sleep(0.05)
    g.send({"msg_type": "BROADCAST", "source_id": "gnb_fake", "pci": 1, "payload": {"data": "ok"}})
    time.sleep(0.05)

    try:
        assert len(u_rx_msgs) == 1
        assert u_rx_msgs[0]["source_id"] == "gnb1", "Air must overwrite source_id with authentic connection id (kills I5)"
    finally:
        u_bad.close()
        u_rx.close()
        g.close()
        air.stop()


def test_air_prach_msg1_overwrites_spoofed_ue_id():
    """Air overwrites spoofed ue_id in PRACH_MSG1 with authentic sender entity_id (kills I6)."""
    port = get_free_port()
    air = AirProcess(host="127.0.0.1", port=port)
    air.start()

    g_msgs: List[dict] = []
    g = AirClient("gnb1", "gnb", air_port=port, pci=1)
    g.on_message_callback = g_msgs.append
    g.connect()

    u = AirClient("ue_real", "ue", air_port=port, pci=1)
    u.connect()
    time.sleep(0.05)

    # ue_real sends Msg1 claiming to be ue_spoofed
    u.send({"msg_type": "PRACH_MSG1", "ue_id": "ue_spoofed", "pci": 1, "preamble_index": 7, "slot": 0})
    time.sleep(0.05)

    try:
        assert len(g_msgs) == 1
        assert g_msgs[0]["ue_id"] == "ue_real", "Air must set ue_id to authentic registered connection entity (kills I6)"
    finally:
        u.close()
        g.close()
        air.stop()


def test_air_reconnect_cleanup_does_not_remove_new_socket():
    """Disconnecting old socket of reconnected entity does not remove new registration (kills I7)."""
    port = get_free_port()
    air = AirProcess(host="127.0.0.1", port=port)
    air.start()

    u1 = AirClient("ue1", "ue", air_port=port, pci=1)
    u1.connect()
    t0 = time.time()
    while time.time() - t0 < 1.0 and air._entities.get("ue1", {}).get("sock") is None:
        time.sleep(0.01)
    server_sock1 = air._entities.get("ue1", {}).get("sock")
    assert server_sock1 is not None

    # Connect u2 with same entity_id
    u2 = AirClient("ue1", "ue", air_port=port, pci=1)
    u2.connect()
    t0 = time.time()
    while time.time() - t0 < 1.0 and (air._entities.get("ue1", {}).get("sock") is None or air._entities.get("ue1", {}).get("sock") is server_sock1):
        time.sleep(0.01)
    server_sock2 = air._entities.get("ue1", {}).get("sock")
    assert server_sock2 is not None and server_sock2 is not server_sock1

    # Close old client u1
    u1.close()
    time.sleep(0.05)

    try:
        assert "ue1" in air._entities, "ue1 must remain registered after old socket disconnects (kills I7)"
        assert air._entities["ue1"]["sock"] is server_sock2
    finally:
        u2.close()
        air.stop()


def test_air_survives_handler_exception_and_accepts_next_message():
    """Client handler survives exceptions during message processing without thread death (kills I8)."""
    port = get_free_port()
    air = AirProcess(host="127.0.0.1", port=port)
    air.start()

    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.connect(("127.0.0.1", port))
    # Send REGISTER with pci="bad" which triggers int("bad") ValueError in _handle_register
    send_framed_msg(s, {"msg_type": "REGISTER", "entity_id": "ue_crash", "entity_type": "ue", "pci": "bad"})
    time.sleep(0.05)

    # Next valid message on same socket must succeed
    send_framed_msg(s, {"msg_type": "REGISTER", "entity_id": "ue_ok", "entity_type": "ue", "pci": 1})
    time.sleep(0.05)

    try:
        assert "ue_ok" in air._entities, "Handler thread must stay alive after message error (kills I8)"
    finally:
        s.close()
        air.stop()


def test_ue_retransmission_randomizes_preamble():
    """UE retransmission selects a pseudo-random preamble, not always fixed preamble 23 (kills I9)."""
    clk = LocalClock(timeout_s=1000.0)
    clk.on_tick(0)
    fa = FakeAir()
    ue = UeRachController("ue_preamble", fa, clk, pci=1, seed=42)
    preambles = []

    for i in range(20):
        ue.start_rach(preamble_index=1, slot=0, ue_identity="id")
        ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 1, "bi": 1})
        ue._handle_incoming_message({"msg_type": "MSG4_RRC_SETUP", "tc_rnti": 1, "contention_resolution_id": "other"})
        # Reset counter to keep retransmitting
        ue.preamble_trans_counter = 1
        clk.on_tick(clk.now_ms() + 50)
        retransmitted = fa.sent[-1]
        preambles.append(retransmitted.get("preamble_index"))

    clk.close()
    assert len(set(preambles)) > 1, f"Retransmissions must not all use preamble 23 (kills I9): {set(preambles)}"


def test_ue_rar_bi_sets_preamble_backoff():
    """RAR with bi=6 sets preamble_backoff_ms to 80 ms, producing delays > 20 ms (kills I10)."""
    delays = []
    for i in range(15):
        clk = LocalClock(timeout_s=1000.0)
        orig = clk.call_later
        clk.call_later = lambda d, cb, *a, _o=orig, **k: (delays.append(d) if getattr(cb, "__name__", "") == "_on_backoff_expired" else None, _o(d, cb, *a, **k))[1]
        fa = FakeAir()
        ue = UeRachController(f"ue_{i}", fa, clk, pci=1, seed=500 + i)
        ue.start_rach(preamble_index=1, slot=0, ue_identity="id")
        ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 1, "bi": 6})  # bi=6 is 80 ms
        ue._handle_incoming_message({"msg_type": "MSG4_RRC_SETUP", "tc_rnti": 1, "contention_resolution_id": "other"})
        clk.close()

    assert any(d > 20 for d in delays), f"Expected backoff delay > 20 ms with bi=6 (80 ms), got {delays} (kills I10)"


def test_air_clears_prach_record_after_rar():
    """AirProcess pops and clears prach_records entry after dispatching RAR (kills I11)."""
    port = get_free_port()
    air = AirProcess(host="127.0.0.1", port=port)
    air.start()

    g = AirClient("gnb1", "gnb", air_port=port, pci=1)
    g.connect()

    u = AirClient("ue1", "ue", air_port=port, pci=1)
    u.connect()
    time.sleep(0.05)

    u.send({"msg_type": "PRACH_MSG1", "pci": 1, "preamble_index": 12, "slot": 0})
    time.sleep(0.05)
    assert (1, 0, 12) in air._prach_records

    g.send({"msg_type": "RAR_MSG2", "pci": 1, "slot": 0, "rapid": 12, "tc_rnti": 50})
    time.sleep(0.05)

    try:
        assert (1, 0, 12) not in air._prach_records, "Air must clear _prach_records entry after RAR (kills I11)"
    finally:
        u.close()
        g.close()
        air.stop()


def test_air_uses_cell_specific_carrier_frequency():
    """Air calculates RSRP using cell's specific carrier frequency fc_ghz (kills I12)."""
    port = get_free_port()
    air = AirProcess(host="127.0.0.1", port=port)
    air.start()

    e = AirClient("enb1", "enb", air_port=port, position=(0.0, 0.0), pci=101)
    e.connect()

    u_msgs: List[dict] = []
    u = AirClient("ue_fc", "ue", air_port=port, position=(500.0, 0.0), pci=101)
    u.on_message_callback = u_msgs.append
    u.connect()
    time.sleep(0.05)

    # enb1 has fc_ghz=1.835 GHz, while default Air fc_ghz=2.55 GHz
    e.send({"msg_type": "BROADCAST", "source_id": "enb1", "pci": 101, "payload": {"test": True}})
    time.sleep(0.05)

    try:
        assert len(u_msgs) == 1
        # At 500 m: fc=1.835 GHz gives -109.10 dBm; fc=2.55 GHz gives -116.32 dBm
        assert abs(u_msgs[0]["rsrp_dbm"] - (-109.10)) < 0.5, "Air must use cell_fc (1.835 GHz) not default (kills I12)"
    finally:
        u.close()
        e.close()
        air.stop()


def test_air_loads_cell_position_from_config_when_unspecified():
    """Air loads position from radio_config for base station registered without position (kills I13)."""
    port = get_free_port()
    air = AirProcess(host="127.0.0.1", port=port)
    air.start()

    # gnb2 has position [1200.0, 0.0] in radio_config.yaml
    g = AirClient("gnb2", "gnb", air_port=port, pci=2, position=None)
    g.connect()
    time.sleep(0.05)

    try:
        assert air._entities["gnb2"]["position"] == (1200.0, 0.0), "Air must load position from config (kills I13)"
    finally:
        g.close()
        air.stop()


def test_air_process_bind_host_security_check():
    """AirProcess rejects non-loopback host 0.0.0.0 (kills I14)."""
    with pytest.raises(ValueError, match="Security policy violation"):
        AirProcess(host="0.0.0.0")


def test_ue_ra_response_window_timeout_and_max_transmissions():
    """ra-ResponseWindow timeout triggers retransmission; exceeds preambleTransMax -> RA_PROBLEM (P46)."""
    clk = LocalClock(timeout_s=1000.0)
    clk.on_tick(0)
    fa = FakeAir()
    ue = UeRachController("ue_rar_timeout", fa, clk, pci=1)
    ue.start_rach(preamble_index=3, ue_identity="ue_rar")

    assert ue.state == "WAIT_RAR"
    # Advance clock past 5000 ms: triggers retransmissions until preambleTransMax
    clk.on_tick(5000)

    assert ue.state == "RA_PROBLEM"
    msg1_count = sum(1 for m in fa.sent if m.get("msg_type") == "PRACH_MSG1")
    assert msg1_count == 10
    clk.close()


def test_air_hung_client_does_not_block_healthy_client():
    """Hung client socket does not delay broadcasts to healthy client (>10 frames in < 0.2s) (P50)."""
    port = get_free_port()
    air = AirProcess(host="127.0.0.1", port=port)
    air.start()

    g = AirClient("gnb1", "gnb", air_port=port, pci=1)
    g.connect()

    # Hung client with tiny 4KB receive buffer
    dead = socket.socket()
    dead.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    dead.connect(("127.0.0.1", port))
    send_framed_msg(dead, {"msg_type": "REGISTER", "entity_id": "a_treo", "entity_type": "ue", "pci": 1, "position": [50, 0]})

    healthy_msgs: List[dict] = []
    healthy = AirClient("z_khoe", "ue", air_port=port, pci=1, position=(60.0, 0.0))
    healthy.on_message_callback = healthy_msgs.append
    healthy.connect()
    time.sleep(0.05)

    # Fill dead client's buffer
    g.send({"msg_type": "BROADCAST", "pci": 1, "payload": {"pad": "x" * 2_000_000}})
    time.sleep(0.05)

    t0 = time.monotonic()
    for i in range(10):
        g.send({"msg_type": "BROADCAST", "pci": 1, "payload": {"type": "SIB1", "i": i}})

    for _ in range(50):
        if len(healthy_msgs) >= 10:
            break
        time.sleep(0.01)

    elapsed = time.monotonic() - t0
    try:
        assert len(healthy_msgs) >= 10, f"Healthy client should receive all 10 SIB1, got {len(healthy_msgs)}"
        assert elapsed < 0.2, f"Expected delivery in < 0.2s, took {elapsed:.2f}s (P50)"
    finally:
        dead.close()
        healthy.close()
        g.close()
        air.stop()


def test_subsequent_ra_procedure_resets_transmission_counter():
    """TS 38.321 §5.1.1: Random Access procedure initialization resets PREAMBLE_TRANSMISSION_COUNTER to 1.
    Second RA procedure sends preamble_trans_max (10) Msg1 before reaching RA_PROBLEM (P52, T02b-19).
    Initial counter before RACH start must be 1 per TS 38.321 §5.1.1 (kills J5).
    """
    clk = LocalClock(timeout_s=1000.0)
    clk.on_tick(0)
    fa = FakeAir()
    ue = UeRachController("ue_ra_retry", fa, clk, pci=1)
    assert ue.preamble_trans_counter == 1, "Initial counter must be 1 per TS 38.321 §5.1.1 (kills J5)"
    ue.start_rach(preamble_index=3, ue_identity="a")
    clk.on_tick(5000)
    first_msg1 = sum(1 for m in fa.sent if m.get("msg_type") == "PRACH_MSG1")
    assert ue.state == "RA_PROBLEM"
    assert first_msg1 == 10

    # Start second RA procedure
    ue.start_rach(preamble_index=4, ue_identity="a")
    clk.on_tick(10000)
    second_msg1 = sum(1 for m in fa.sent if m.get("msg_type") == "PRACH_MSG1") - first_msg1
    assert ue.state == "RA_PROBLEM"
    assert second_msg1 == 10
    clk.close()


def test_subsequent_ra_procedure_resets_preamble_backoff():
    """TS 38.321 §5.1.1: Random Access procedure initialization resets PREAMBLE_BACKOFF to 0 ms.
    If RA1 gets bi=13 (1920 ms) and completes CONNECTED, RA2 timeout without RAR yields backoff delay 0 ms (P53, T02b-19).
    """
    clk = LocalClock(timeout_s=1000.0)
    clk.on_tick(0)
    fa = FakeAir()
    ue = UeRachController("ue_bi_reset", fa, clk, pci=1)
    ue.start_rach(preamble_index=3, ue_identity="b")
    ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 5, "bi": 13})
    ue._handle_incoming_message({"msg_type": "MSG4_RRC_SETUP", "tc_rnti": 5, "contention_resolution_id": "b"})
    assert ue.state == "CONNECTED"

    delays = []
    orig = clk.call_later
    clk.call_later = lambda d, cb, *a, _o=orig, **k: (delays.append(d) if getattr(cb, "__name__", "") == "_on_backoff_expired" else None, _o(d, cb, *a, **k))[1]

    # Second RA procedure
    ue.start_rach(preamble_index=4, ue_identity="b")
    clk.on_tick(clk.now_ms() + ue.ra_response_window_ms)
    assert len(delays) == 1
    assert delays[0] == 0, f"Expected 0 ms backoff for fresh RA procedure without RAR BI, got {delays[0]}"
    clk.close()


def test_rar_bi_invalid_or_bool_resets_preamble_backoff():
    """TS 38.321 §5.1.4: Invalid BI index or missing BI resets PREAMBLE_BACKOFF to 0 ms.
    Boolean bi=True must not be treated as integer 1 (kills J6, J7).
    """
    clk = LocalClock(timeout_s=1000.0)
    clk.on_tick(0)
    ue = UeRachController("ue_bi_val", FakeAir(), clk, pci=1)
    ue.start_rach(preamble_index=1, slot=0)
    ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 1, "bi": 12})
    assert ue.preamble_backoff_ms == 960

    # Next RAR with invalid index bi=99 -> resets to 0 (kills J6)
    ue.state = "WAIT_RAR"
    ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 1, "bi": 99})
    assert ue.preamble_backoff_ms == 0, "Invalid bi=99 must reset PREAMBLE_BACKOFF to 0 ms (kills J6)"

    # Set to valid again
    ue.state = "WAIT_RAR"
    ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 1, "bi": 12})
    assert ue.preamble_backoff_ms == 960

    # Next RAR with bi=True (boolean) -> must reset to 0, not treated as int(1) (kills J7)
    ue.state = "WAIT_RAR"
    ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 1, "bi": True})
    assert ue.preamble_backoff_ms == 0, "Boolean bi=True must not be accepted as valid BI integer (kills J7)"

    # Next RAR without BI field -> resets to 0
    ue.state = "WAIT_RAR"
    ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 1, "bi": 12})
    ue.state = "WAIT_RAR"
    ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 1})
    assert ue.preamble_backoff_ms == 0
    clk.close()


def test_ue_independent_prng_different_sequences_across_ues():
    """Independent PRNG per UE seeded by crc32(ue_id) yields distinct sequences across UEs (kills J8, P45, P54)."""
    clk_a = LocalClock(timeout_s=1000.0)
    clk_b = LocalClock(timeout_s=1000.0)
    ue_a = UeRachController("ue_alpha", FakeAir(), clk_a, pci=1)
    ue_b = UeRachController("ue_beta", FakeAir(), clk_b, pci=1)

    seq_a = [ue_a._rng.randint(0, 1000000) for _ in range(10)]
    seq_b = [ue_b._rng.randint(0, 1000000) for _ in range(10)]
    assert seq_a != seq_b, "Different UE IDs must produce distinct RNG sequences (kills J8)"

    # Same UE ID created again must reproduce exact same sequence
    ue_a2 = UeRachController("ue_alpha", FakeAir(), clk_a, pci=1)
    seq_a2 = [ue_a2._rng.randint(0, 1000000) for _ in range(10)]
    assert seq_a2 == seq_a, "Same UE ID must deterministically reproduce the RNG sequence"
    clk_a.close()
    clk_b.close()


def test_ue_and_air_ignore_cwd_radio_config(monkeypatch, tmp_path):
    """AirProcess and UeRachController must ignore rogue radio_config.yaml in cwd (kills J11, P57)."""
    fake_yaml = tmp_path / "radio_config.yaml"
    fake_yaml.write_text(
        "rach:\n  seed: 999\n  preamble_trans_max: 3\ncells:\n  gnb1:\n    pci: 1\n    position: [999.0, 0.0]\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    air = AirProcess("127.0.0.1", 0)
    ue = UeRachController("ue_cwd", FakeAir(), None, pci=1)
    pos = air.config.get("cells", {}).get("gnb1", {}).get("position")
    assert pos != [999.0, 0.0], f"Air loaded rogue cwd config: {pos}"
    assert ue.preamble_trans_max == 10, f"UE loaded rogue cwd config preamble_trans_max={ue.preamble_trans_max} (kills J11)"


def test_air_send_worker_error_closes_socket(monkeypatch):
    """Worker thread closes socket immediately upon send error (kills J10)."""
    import queue
    from emu5g.radio import air as air_mod

    port = get_free_port()
    air = AirProcess(host="127.0.0.1", port=port)
    server_sock, client_sock = socket.socketpair()

    def failing_send(sock, data):
        raise socket.timeout("Forced send timeout")

    monkeypatch.setattr(air_mod, "send_framed_msg", failing_send)
    air._running = True
    q = queue.Queue(maxsize=16)
    q.put({"type": "test_msg"})

    t = threading.Thread(target=air._send_worker, args=(server_sock, q, ("127.0.0.1", 1234)), daemon=True)
    t.start()
    t.join(timeout=1.0)

    assert server_sock.fileno() == -1, "Socket must be closed when send_framed_msg raises error (kills J10)"
    client_sock.close()


def test_air_send_queue_full_closes_socket():
    """Send queue overflow (>64 frames) terminates hung connection and increments dropped count (kills J12)."""
    import queue

    air = AirProcess(host="127.0.0.1", port=0)
    server_sock, client_sock = socket.socketpair()
    q = queue.Queue(maxsize=4)
    air._send_queues[server_sock] = q

    for i in range(4):
        q.put({"type": "fill", "i": i})

    air._enqueue_msg(server_sock, {"type": "overflow"}, "hung_ue")
    assert server_sock.fileno() == -1, "Socket must be closed when send queue is full (kills J12)"
    assert air._dropped_count.get("hung_ue", 0) > 0, "Dropped count must be incremented on queue full"
    client_sock.close()


def test_air_unicast_overwrites_source_id_and_msg3_rejected_from_gnb():
    """Air overwrites source_id in UNICAST with real sender; rejects MSG3 from non-UE (T02b-21, P55)."""
    port = get_free_port()
    air = AirProcess(host="127.0.0.1", port=port)
    air.start()

    grx = []
    g = AirClient("gnb1", "gnb", air_port=port, pci=1)
    g.on_message_callback = grx.append
    g.connect()

    rx1 = []
    u1 = AirClient("ue1", "ue", air_port=port, pci=1, position=(50.0, 0.0))
    u1.on_message_callback = rx1.append
    u1.connect()

    u2 = AirClient("ue2", "ue", air_port=port, pci=1, position=(60.0, 0.0))
    u2.on_message_callback = lambda m: None
    u2.connect()
    time.sleep(0.15)

    u2.send({"msg_type": "UNICAST", "target_id": "ue1", "source_id": "gnb1", "payload": {"type": "RRCRelease"}})
    g.send({"msg_type": "MSG3_RRC_SETUP_REQ", "pci": 1, "tc_rnti": 1, "ue_identity": "fake"})
    time.sleep(0.3)

    unicast_msgs = [m for m in rx1 if m.get("msg_type") == "UNICAST"]
    msg3_msgs = [m for m in grx if m.get("msg_type") == "MSG3_RRC_SETUP_REQ"]

    try:
        assert len(unicast_msgs) == 1
        assert unicast_msgs[0].get("source_id") == "ue2", f"Air must overwrite spoofed source_id, got {unicast_msgs[0].get('source_id')}"
        assert len(msg3_msgs) == 0, f"Air must reject MSG3 from gNB, got {msg3_msgs}"
    finally:
        u1.close()
        u2.close()
        g.close()
        air.stop()



def test_ue_relative_config_path_resolved_against_project_root(monkeypatch, tmp_path):
    """Relative config_path passed to UeRachController must be resolved against PROJECT_ROOT,
    not current working directory (T02b-25, kills K6).
    """
    import os
    from emu5g.radio.air import PROJECT_ROOT, resolve_config_path
    rel_path = os.path.join("tests", "dummy_rel_config.yaml")
    full_path = os.path.join(PROJECT_ROOT, rel_path)
    with open(full_path, "w", encoding="utf-8") as f:
        f.write("rach:\n  preamble_trans_max: 7\n  ra_response_window_ms: 15\n")
    try:
        monkeypatch.chdir(tmp_path)
        resolved = resolve_config_path(rel_path)
        assert os.path.isabs(resolved), f"Resolved path must be absolute: {resolved}"
        assert resolved == full_path, f"Resolved path must match PROJECT_ROOT/{rel_path}"

        clk = LocalClock(timeout_s=1000.0)
        clk.on_tick(0)
        ue = UeRachController("ue_rel", FakeAir(), clk, pci=1, config_path=rel_path)
        assert ue.preamble_trans_max == 7, f"UeRachController must load config from PROJECT_ROOT, got {ue.preamble_trans_max}"
        clk.close()
    finally:
        if os.path.exists(full_path):
            os.remove(full_path)


def test_air_one_rar_per_rach_occasion_when_second_msg1_arrives_after_rar():
    """Review 27 §4.4: AirProcess keeps (pci, slot, preamble) until ra-ResponseWindow expires in virtual time.
    If a second Msg1 with the same (pci, slot, preamble) arrives after RAR was already sent, AirProcess
    replays the cached RAR to the second UE without forwarding Msg1 to gNB a second time.
    """
    clk = LocalClock(timeout_s=1000.0)
    clk.on_tick(0)
    port = get_free_port()
    air = AirProcess(host="127.0.0.1", port=port, clock=clk)
    air.start()

    grx: List[dict] = []
    g = AirClient("gnb1", "gnb", air_port=port, pci=1)
    g.on_message_callback = grx.append
    g.connect()

    rx1: List[dict] = []
    u1 = AirClient("ue1", "ue", air_port=port, pci=1, position=(50.0, 0.0))
    u1.on_message_callback = rx1.append
    u1.connect()

    rx2: List[dict] = []
    u2 = AirClient("ue2", "ue", air_port=port, pci=1, position=(60.0, 0.0))
    u2.on_message_callback = rx2.append
    u2.connect()
    time.sleep(0.05)

    try:
        # 1. UE 1 sends Msg1 at slot 0, preamble 23
        u1.send({"msg_type": "PRACH_MSG1", "pci": 1, "preamble_index": 23, "slot": 0})
        for _ in range(50):
            if any(m.get("msg_type") == "PRACH_MSG1" for m in grx):
                break
            time.sleep(0.01)
        assert sum(1 for m in grx if m.get("msg_type") == "PRACH_MSG1") == 1

        # 2. gNB responds with RAR (tc_rnti=77) for (pci=1, slot=0, rapid=23)
        g.send({"msg_type": "RAR_MSG2", "pci": 1, "slot": 0, "rapid": 23, "tc_rnti": 77})
        for _ in range(50):
            if any(m.get("msg_type") == "RAR_MSG2" for m in rx1):
                break
            time.sleep(0.01)
        rar1 = [m for m in rx1 if m.get("msg_type") == "RAR_MSG2"]
        assert len(rar1) == 1 and rar1[0]["tc_rnti"] == 77
        assert (1, 0, 23) in air._prach_records

        # 3. UE 2 sends Msg1 with the SAME (pci=1, slot=0, preamble=23) AFTER RAR was already sent
        u2.send({"msg_type": "PRACH_MSG1", "pci": 1, "preamble_index": 23, "slot": 0})
        for _ in range(50):
            if any(m.get("msg_type") == "RAR_MSG2" for m in rx2):
                break
            time.sleep(0.01)
        rar2 = [m for m in rx2 if m.get("msg_type") == "RAR_MSG2"]
        assert len(rar2) == 1 and rar2[0]["tc_rnti"] == 77
        assert sum(1 for m in grx if m.get("msg_type") == "PRACH_MSG1") == 1, (
            "AirProcess must NOT forward duplicate Msg1 for the same RACH occasion after RAR"
        )
        assert set(air._tc_rnti_to_ues.get((1, 77), [])) == {"ue1", "ue2"}

        # 4. Advance virtual clock to end of ra-ResponseWindow -> record cleaned up
        clk.on_tick(air.ra_response_window_ms)
        assert (1, 0, 23) not in air._prach_records
        assert (1, 0, 23) not in air._rar_cache
    finally:
        u1.close()
        u2.close()
        g.close()
        air.stop()
        clk.close()


def test_air_gnb_duplicate_rar_for_same_occasion_delivered_only_once():
    """Review 28 §4.3 / D10: If gNB sends two RARs for the same RACH occasion, UE receives only one."""
    clk = LocalClock(timeout_s=1000.0)
    clk.on_tick(0)
    port = get_free_port()
    air = AirProcess(host="127.0.0.1", port=port, clock=clk)
    air.start()

    grx: List[dict] = []
    g = AirClient("gnb1", "gnb", air_port=port, pci=1)
    g.on_message_callback = grx.append
    g.connect()

    rx: List[dict] = []
    u = AirClient("ue1", "ue", air_port=port, pci=1, position=(50.0, 0.0))
    u.on_message_callback = rx.append
    u.connect()
    time.sleep(0.05)

    try:
        # 1. UE sends Msg1 at slot 0, preamble 23
        u.send({"msg_type": "PRACH_MSG1", "pci": 1, "preamble_index": 23, "slot": 0})
        for _ in range(50):
            if any(m.get("msg_type") == "PRACH_MSG1" for m in grx):
                break
            time.sleep(0.01)
        assert sum(1 for m in grx if m.get("msg_type") == "PRACH_MSG1") == 1

        # 2. gNB sends first RAR for (pci=1, slot=0, rapid=23)
        g.send({"msg_type": "RAR_MSG2", "pci": 1, "slot": 0, "rapid": 23, "tc_rnti": 77})
        for _ in range(50):
            if any(m.get("msg_type") == "RAR_MSG2" for m in rx):
                break
            time.sleep(0.01)
        assert sum(1 for m in rx if m.get("msg_type") == "RAR_MSG2") == 1

        # 3. gNB sends second RAR for the SAME occasion
        g.send({"msg_type": "RAR_MSG2", "pci": 1, "slot": 0, "rapid": 23, "tc_rnti": 77})
        time.sleep(0.05)
        # Verify UE only received one RAR (mutation D10 caught here)
        rars = [m for m in rx if m.get("msg_type") == "RAR_MSG2"]
        assert len(rars) == 1, f"Expected exactly 1 RAR delivered to UE, got {len(rars)}"
    finally:
        u.close()
        g.close()
        air.stop()
        clk.close()


def test_air_prach_records_expire_without_rar_across_multiple_slots():
    """Review 28 §4.3: Real AirProcess with Msg1 across multiple slots, no gNB.
    After ra-ResponseWindow in virtual time, _prach_records and _rar_cache are empty (P184 reaches 0).
    """
    clk = LocalClock(timeout_s=1000.0)
    clk.on_tick(0)
    port = get_free_port()
    air = AirProcess(host="127.0.0.1", port=port, clock=clk)
    air.start()

    try:
        u = AirClient("ue1", "ue", air_port=port, pci=1, local_clock=clk)
        u.connect()
        time.sleep(0.05)

        # Send Msg1 across multiple slots (slots 0, 10, 20, 30, 40)
        slots = [0, 10, 20, 30, 40]
        for s in slots:
            clk.on_tick(s)
            u.send({"msg_type": "PRACH_MSG1", "pci": 1, "preamble_index": 5, "slot": s})
            time.sleep(0.01)

        time.sleep(0.05)
        assert len(air._prach_records) > 0, "PRACH records should contain entries for recent slots"

        # Advance virtual clock past ra-ResponseWindow beyond the last slot (40 + 20 + 10 = 70 ms)
        clk.on_tick(40 + air.ra_response_window_ms + 10)
        time.sleep(0.05)

        assert len(air._prach_records) == 0, f"Expected empty _prach_records, got {air._prach_records}"
        assert len(air._rar_cache) == 0, f"Expected empty _rar_cache, got {air._rar_cache}"
        u.close()
    finally:
        air.stop()
        clk.close()


def test_air_rar_dropped_after_prach_record_expired():
    """Review 28 §4.3: If RAR arrives after PRACH record expired, AirProcess drops it."""
    clk = LocalClock(timeout_s=1000.0)
    clk.on_tick(0)
    port = get_free_port()
    air = AirProcess(host="127.0.0.1", port=port, clock=clk)
    air.start()

    grx: List[dict] = []
    g = AirClient("gnb1", "gnb", air_port=port, pci=1)
    g.on_message_callback = grx.append
    g.connect()

    rx: List[dict] = []
    u = AirClient("ue1", "ue", air_port=port, pci=1, position=(50.0, 0.0))
    u.on_message_callback = rx.append
    u.connect()
    time.sleep(0.05)

    try:
        u.send({"msg_type": "PRACH_MSG1", "pci": 1, "preamble_index": 23, "slot": 0})
        for _ in range(50):
            if any(m.get("msg_type") == "PRACH_MSG1" for m in grx):
                break
            time.sleep(0.01)

        # Advance virtual clock past ra-ResponseWindow -> record expires
        clk.on_tick(air.ra_response_window_ms + 5)
        assert (1, 0, 23) not in air._prach_records

        # Now gNB sends late RAR
        g.send({"msg_type": "RAR_MSG2", "pci": 1, "slot": 0, "rapid": 23, "tc_rnti": 77})
        time.sleep(0.05)
        # UE should NOT receive late RAR
        assert not any(m.get("msg_type") == "RAR_MSG2" for m in rx)
        assert (1, 0, 23) not in air._rar_cache
    finally:
        u.close()
        g.close()
        air.stop()
        clk.close()

