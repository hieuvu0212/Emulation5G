"""Unit and Integration Tests for Task T0.2b: Air Process and PRACH Contention Resolution.

Verifies:
1. Broadcast distribution with physical sensitivity threshold filtering (RSRP >= -140 dBm).
2. Pathloss and RSRP calculations matching 3GPP TR 38.901 UMa (Band n41, 2.55 GHz).
3. Single UE successful 4-step RACH.
4. Two UEs transmitting the same preamble in the same slot: contention arbitration,
   winning UE connects, losing UE enters backoff via LocalClock and successfully retransmits.
"""

import socket
import time
from typing import List

import pytest

from emu5g.common.simclock import LocalClock
from emu5g.radio.air import (
    AirClient,
    AirProcess,
    UeRachController,
    send_framed_msg,
)
from emu5g.radio.channel import compute_pathloss_uma, compute_rsrp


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
    # 1. Direct mathematical verification of TR 38.901 UMa
    d3d_50, _, pl_nlos_50 = compute_pathloss_uma(50.0)
    rsrp_50 = compute_rsrp(50.0)
    assert abs(rsrp_50 - (-78.91)) < 0.1, f"Expected RSRP(50m) ~ -78.91 dBm, got {rsrp_50}"
    assert abs(pl_nlos_50 - 89.76) < 0.1, f"Expected PL_NLOS(50m) ~ 89.76 dB, got {pl_nlos_50}"

    d3d_1000, _, pl_nlos_1000 = compute_pathloss_uma(1000.0)
    rsrp_1000 = compute_rsrp(1000.0)
    assert abs(rsrp_1000 - (-128.07)) < 0.1, f"Expected RSRP(1000m) ~ -128.07 dBm, got {rsrp_1000}"

    # 2. Integration test with AirProcess
    port = get_free_port()
    air = AirProcess(host="127.0.0.1", port=port)
    air.start()

    # gNB at (0, 0)
    gnb_client = AirClient(entity_id="gnb1", entity_type="gnb", air_port=port, position=(0.0, 0.0), pci=1)
    gnb_client.connect()

    # UE1 at (50, 0) -> RSRP ~ -78.91 dBm >= -140 dBm (in range)
    ue1_msgs: List[dict] = []
    ue1_client = AirClient(entity_id="ue1", entity_type="ue", air_port=port, position=(50.0, 0.0), pci=1)
    ue1_client.on_message_callback = lambda m: ue1_msgs.append(m)
    ue1_client.connect()

    # UE2 at (6000, 0) -> RSRP < -140 dBm (out of physical sensitivity range)
    ue2_msgs: List[dict] = []
    ue2_client = AirClient(entity_id="ue2", entity_type="ue", air_port=port, position=(6000.0, 0.0), pci=1)
    ue2_client.on_message_callback = lambda m: ue2_msgs.append(m)
    ue2_client.connect()

    time.sleep(0.05)

    # gNB broadcasts MIB/SIB1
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

    # Mock gNB client handling RACH
    gnb_client = AirClient(entity_id="gnb1", entity_type="gnb", air_port=port, position=(0.0, 0.0), pci=1)

    def gnb_handler(msg: dict):
        mtype = msg.get("msg_type")
        if mtype == "PRACH_MSG1":
            # gNB sends Msg2 RAR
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
            # gNB sends Msg4 RRCSetup with matching Contention Resolution ID
            gnb_client.send({
                "msg_type": "MSG4_RRC_SETUP",
                "pci": msg.get("pci", 1),
                "tc_rnti": msg.get("tc_rnti"),
                "contention_resolution_id": msg.get("ue_identity"),
            })

    gnb_client.on_message_callback = gnb_handler
    gnb_client.connect()

    # UE1 with LocalClock (in fallback mode so timers advance)
    local_clock = LocalClock(timeout_s=100.0)
    local_clock._trigger_fallback()

    ue1_client = AirClient(
        entity_id="ue1", entity_type="ue", air_port=port, position=(100.0, 0.0), pci=1, local_clock=local_clock
    )
    ue1_controller = UeRachController(ue_id="ue1", air_client=ue1_client, local_clock=local_clock, pci=1)
    ue1_client.connect()

    time.sleep(0.05)

    # Initiate RACH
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

    # Track state in mock gNB
    slot0_preambles: List[dict] = []
    first_rar_sent = [False]
    first_msg4_sent = [False]

    gnb_client = AirClient(entity_id="gnb1", entity_type="gnb", air_port=port, position=(0.0, 0.0), pci=1)

    def gnb_handler(msg: dict):
        mtype = msg.get("msg_type")
        if mtype == "PRACH_MSG1":
            slot = msg.get("slot", 0)
            if slot == 0:
                slot0_preambles.append(msg)
                # When both contending UEs have transmitted in slot 0, gNB issues single RAR
                if len(slot0_preambles) == 2 and not first_rar_sent[0]:
                    first_rar_sent[0] = True
                    gnb_client.send({
                        "msg_type": "RAR_MSG2",
                        "pci": 1,
                        "slot": 0,
                        "rapid": 23,
                        "tc_rnti": 17921,
                        "ta": 16,
                        "ul_grant": 4660,
                    })
            else:
                # Retransmission attempt from UE2 (slot 1)
                gnb_client.send({
                    "msg_type": "RAR_MSG2",
                    "pci": 1,
                    "slot": 1,
                    "rapid": 23,
                    "tc_rnti": 17922,
                    "ta": 16,
                    "ul_grant": 4660,
                })

        elif mtype == "MSG3_RRC_SETUP_REQ":
            tc_rnti = msg.get("tc_rnti")
            ue_identity = msg.get("ue_identity")
            if tc_rnti == 17921:
                # In first attempt, gNB picks UE1 ("ue_rand_1") as the winner
                if not first_msg4_sent[0]:
                    first_msg4_sent[0] = True
                    gnb_client.send({
                        "msg_type": "MSG4_RRC_SETUP",
                        "pci": 1,
                        "tc_rnti": 17921,
                        "contention_resolution_id": "ue_rand_1",  # UE1 wins!
                        "backoff_ms": 20,
                    })
            elif tc_rnti == 17922:
                # Retransmission from UE2: gNB grants UE2
                gnb_client.send({
                    "msg_type": "MSG4_RRC_SETUP",
                    "pci": 1,
                    "tc_rnti": 17922,
                    "contention_resolution_id": ue_identity,  # UE2 wins retransmission
                })

    gnb_client.on_message_callback = gnb_handler
    gnb_client.connect()

    # UE1 setup
    clk1 = LocalClock(timeout_s=100.0)
    clk1.on_tick(0)
    clk1._trigger_fallback()
    ue1_client = AirClient(entity_id="ue1", entity_type="ue", air_port=port, position=(50.0, 0.0), pci=1, local_clock=clk1)
    ue1_controller = UeRachController(ue_id="ue1", air_client=ue1_client, local_clock=clk1, pci=1)
    ue1_client.connect()

    # UE2 setup
    clk2 = LocalClock(timeout_s=100.0)
    clk2.on_tick(0)
    clk2._trigger_fallback()
    ue2_client = AirClient(entity_id="ue2", entity_type="ue", air_port=port, position=(60.0, 0.0), pci=1, local_clock=clk2)
    ue2_controller = UeRachController(ue_id="ue2", air_client=ue2_client, local_clock=clk2, pci=1)
    ue2_client.connect()

    time.sleep(0.05)

    # Both UEs simultaneously transmit PRACH Msg1 with SAME preamble 23 in SAME slot 0
    ue1_controller.start_rach(preamble_index=23, slot=0, ue_identity="ue_rand_1")
    ue2_controller.start_rach(preamble_index=23, slot=0, ue_identity="ue_rand_2")

    # Wait for initial contention resolution
    time.sleep(0.1)

    assert ue1_controller.rach_success is True, "UE1 should win contention resolution"
    assert ue1_controller.state == "CONNECTED"
    assert ue1_controller.c_rnti == 17921

    assert ue2_controller.had_contention_failure is True, "UE2 should detect contention failure"
    assert ue2_controller.retransmissions >= 1, "UE2 should count retransmission"

    # Wait for virtual backoff timer (20 ms) to expire and retransmit
    time.sleep(0.2)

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
