"""Tests for AirProcess DL_DRB_MESSAGE routing and multi-UE isolation.

Verifies:
- DL_DRB_MESSAGE without ue_id is dropped and logged, NOT given to the first UE matching PCI.
- Two UEs in the same cell ping concurrently, each receiving strictly its own DL DRB packets.
- GnbRrcConnController + GnbPduController + GnbN3Client.handle_datagram routes DL GTP-U packets
  to the exact UE matching each DL TEID and C-RNTI over AirProcess.
"""

import socket
import time
from typing import List
import pytest

from emu5g.gnb.n3 import GnbN3Client
from emu5g.gnb.pdu import GnbPduController
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.gtpu.codec import encode_gtpu
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.protocols.sdap import SdapEntity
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


def test_gnb_n3_handle_datagram_routes_dl_drb_to_matching_ue_context() -> None:
    """Two UEs with distinct C-RNTI and DL TEID in same gNB receive strictly their own GTP-U DL packets via GnbN3Client.handle_datagram."""
    port = _get_free_port()
    air = AirProcess(host="127.0.0.1", port=port)
    air.start()

    gnb_air = AirClient("gnb1", "gnb", air_port=port, pci=1)
    gnb_air.connect()

    rx1: List[dict] = []
    u1 = AirClient("ue1", "ue", air_port=port, pci=1, position=(50.0, 0.0))
    u1.on_message_callback = rx1.append
    u1.connect()

    rx2: List[dict] = []
    u2 = AirClient("ue2", "ue", air_port=port, pci=1, position=(60.0, 0.0))
    u2.on_message_callback = rx2.append
    u2.connect()

    gnb_rrc = GnbRrcConnController(
        cell_id="gnb1",
        pci=1,
        air_client=gnb_air,
        inactivity_timeout_s=0,
    )
    gnb_pdu = GnbPduController(n2_client=None, rrc_conn=gnb_rrc, gnb_ip="127.0.0.2")
    gnb_n3 = GnbN3Client(gnb_ip="127.0.0.2", port=2152, gnb_pdu=gnb_pdu)

    c_rnti_1, dl_teid_1 = 0x4601, 0x01000001
    c_rnti_2, dl_teid_2 = 0x4602, 0x01000002

    gnb_rrc.ue_contexts[c_rnti_1] = {"c_rnti": c_rnti_1, "ue_id": "ue1", "state": "RRC_CONNECTED"}
    gnb_rrc.ue_contexts[c_rnti_2] = {"c_rnti": c_rnti_2, "ue_id": "ue2", "state": "RRC_CONNECTED"}

    gnb_pdu.tunnels[c_rnti_1] = {
        1: {
            "pdu_session_id": 1,
            "drb_id": 1,
            "dl_teid": dl_teid_1,
            "ul_teid": 0x02000001,
            "upf_ip": "127.0.0.7",
            "qfi": 1,
            "pdcp_entity": PdcpEntity(rb_id=3, is_srb=False, entity_side="gnb"),
            "sdap_entity": SdapEntity(pdu_session_id=1, drb_id=1, has_ul_header=True, has_dl_header=False),
        }
    }
    gnb_pdu.tunnels[c_rnti_2] = {
        1: {
            "pdu_session_id": 1,
            "drb_id": 1,
            "dl_teid": dl_teid_2,
            "ul_teid": 0x02000002,
            "upf_ip": "127.0.0.7",
            "qfi": 1,
            "pdcp_entity": PdcpEntity(rb_id=3, is_srb=False, entity_side="gnb"),
            "sdap_entity": SdapEntity(pdu_session_id=1, drb_id=1, has_ul_header=True, has_dl_header=False),
        }
    }

    ue1_pdcp = PdcpEntity(rb_id=3, is_srb=False, entity_side="ue")
    ue1_sdap = SdapEntity(pdu_session_id=1, drb_id=1, has_ul_header=True, has_dl_header=False)
    ue2_pdcp = PdcpEntity(rb_id=3, is_srb=False, entity_side="ue")
    ue2_sdap = SdapEntity(pdu_session_id=1, drb_id=1, has_ul_header=True, has_dl_header=False)

    time.sleep(0.1)

    try:
        for seq in range(5):
            pkt1 = encode_gtpu(teid=dl_teid_1, payload=f"UE1-DL-{seq}".encode(), qfi=1, is_dl=True)
            pkt2 = encode_gtpu(teid=dl_teid_2, payload=f"UE2-DL-{seq}".encode(), qfi=1, is_dl=True)
            gnb_n3.handle_datagram(pkt1, ("127.0.0.7", 2152))
            gnb_n3.handle_datagram(pkt2, ("127.0.0.7", 2152))

        deadline = time.time() + 2.0
        while time.time() < deadline and (len(rx1) < 5 or len(rx2) < 5):
            time.sleep(0.02)

        assert len(rx1) == 5, f"ue1 expected 5 DL DRB messages from GnbN3Client, got {len(rx1)}"
        assert len(rx2) == 5, f"ue2 expected 5 DL DRB messages from GnbN3Client, got {len(rx2)}"

        for seq, msg in enumerate(rx1):
            assert msg.get("msg_type") == "DL_DRB_MESSAGE"
            assert msg.get("ue_id") == "ue1"
            assert msg.get("c_rnti") == c_rnti_1
            raw_sdu = ue1_pdcp.receive(bytes.fromhex(msg["pdu"]))
            _, payload = ue1_sdap.process_dl(raw_sdu)
            assert payload == f"UE1-DL-{seq}".encode()

        for seq, msg in enumerate(rx2):
            assert msg.get("msg_type") == "DL_DRB_MESSAGE"
            assert msg.get("ue_id") == "ue2"
            assert msg.get("c_rnti") == c_rnti_2
            raw_sdu = ue2_pdcp.receive(bytes.fromhex(msg["pdu"]))
            _, payload = ue2_sdap.process_dl(raw_sdu)
            assert payload == f"UE2-DL-{seq}".encode()

    finally:
        gnb_rrc.stop()
        u1.close()
        u2.close()
        gnb_air.close()
        air.stop()
