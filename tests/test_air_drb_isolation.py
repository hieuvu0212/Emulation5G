"""Tests for AirProcess DL_DRB_MESSAGE routing and multi-UE isolation.

Verifies:
- DL_DRB_MESSAGE without ue_id is dropped and logged, NOT given to the first UE matching PCI.
- Two UEs in the same cell ping concurrently, each receiving strictly its own DL DRB packets.
"""

import socket
import time
from typing import List
import pytest

from emu5g.radio.air import AirClient, AirProcess


def _get_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_dl_drb_message_missing_ue_id_is_dropped() -> None:
    """DL_DRB_MESSAGE without ue_id must be dropped, not given to the first UE matching PCI."""
    port = _get_free_port()
    air = AirProcess(host="127.0.0.1", port=port)
    air.start()

    g = AirClient("gnb1", "gnb", air_port=port, pci=1)
    g.connect()

    rx1: List[dict] = []
    u1 = AirClient("ue1", "ue", air_port=port, pci=1, position=(50.0, 0.0))
    u1.on_message_callback = rx1.append
    u1.connect()

    rx2: List[dict] = []
    u2 = AirClient("ue2", "ue", air_port=port, pci=1, position=(60.0, 0.0))
    u2.on_message_callback = rx2.append
    u2.connect()

    time.sleep(0.1)

    try:
        # gNB sends DL_DRB_MESSAGE missing ue_id
        g.send({
            "msg_type": "DL_DRB_MESSAGE",
            # ue_id intentionally omitted
            "c_rnti": 0x4601,
            "pci": 1,
            "pdu_session_id": 1,
            "drb_id": 1,
            "pdu": "01020304",
        })

        time.sleep(0.15)

        # Neither ue1 nor ue2 should have received this message
        assert len(rx1) == 0, f"ue1 erroneously received DL_DRB_MESSAGE without ue_id: {rx1}"
        assert len(rx2) == 0, f"ue2 erroneously received DL_DRB_MESSAGE without ue_id: {rx2}"

    finally:
        u1.close()
        u2.close()
        g.close()
        air.stop()


def test_two_ues_concurrent_ping_isolation() -> None:
    """Two UEs in same cell ping concurrently, each receiving strictly its own packets."""
    port = _get_free_port()
    air = AirProcess(host="127.0.0.1", port=port)
    air.start()

    g = AirClient("gnb1", "gnb", air_port=port, pci=1)
    g.connect()

    rx1: List[dict] = []
    u1 = AirClient("ue1", "ue", air_port=port, pci=1, position=(50.0, 0.0))
    u1.on_message_callback = rx1.append
    u1.connect()

    rx2: List[dict] = []
    u2 = AirClient("ue2", "ue", air_port=port, pci=1, position=(60.0, 0.0))
    u2.on_message_callback = rx2.append
    u2.connect()

    time.sleep(0.1)

    try:
        # Interleave DL_DRB_MESSAGE to ue1 and ue2
        for seq in range(10):
            g.send({
                "msg_type": "DL_DRB_MESSAGE",
                "ue_id": "ue1",
                "c_rnti": 0x4601,
                "pci": 1,
                "pdu_session_id": 1,
                "drb_id": 1,
                "pdu": f"deadbeef{seq:02x}",
            })
            g.send({
                "msg_type": "DL_DRB_MESSAGE",
                "ue_id": "ue2",
                "c_rnti": 0x4602,
                "pci": 1,
                "pdu_session_id": 1,
                "drb_id": 1,
                "pdu": f"cafebabe{seq:02x}",
            })

        time.sleep(0.2)

        # Verify ue1 received all 10 packets intended for ue1, and none for ue2
        assert len(rx1) == 10, f"ue1 expected 10 packets, got {len(rx1)}"
        for msg in rx1:
            assert msg.get("ue_id") == "ue1"
            assert msg.get("pdu", "").startswith("deadbeef")

        # Verify ue2 received all 10 packets intended for ue2, and none for ue1
        assert len(rx2) == 10, f"ue2 expected 10 packets, got {len(rx2)}"
        for msg in rx2:
            assert msg.get("ue_id") == "ue2"
            assert msg.get("pdu", "").startswith("cafebabe")

    finally:
        u1.close()
        u2.close()
        g.close()
        air.stop()
