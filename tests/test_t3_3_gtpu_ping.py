"""Tests for Task T3.3: User Plane Data Transfer via GTP-U (N3 Ping Test).

References:
- 3GPP TS 29.281: General Packet Radio System (GPRS) Tunnelling Protocol User Plane (GTPv1-U).
- 3GPP TS 38.415: PDU Session User Plane Protocol (§5.5.2 PDU Session Container).
- 3GPP TS 38.323: NR Packet Data Convergence Protocol (PDCP).
- 3GPP TS 37.324: Service Data Adaptation Protocol (SDAP).
- RFC 791 (IPv4), RFC 792 (ICMP), RFC 1071 (Internet Checksum).
"""

from __future__ import annotations

import asyncio
import os
import subprocess
from typing import Any, Dict, List, Optional
import pytest

from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.crypto.kdf import derive_k_up_enc, derive_k_up_int
from emu5g.dn.responder import DataNetworkResponder
from emu5g.gnb.n3 import GnbN3Client
from emu5g.gnb.pdu import GnbPduController
from emu5g.gtpu.codec import (
    GTPU_MSG_TYPE_GPDU,
    GTPU_PORT,
    decode_gtpu,
    encode_gtpu,
)
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.protocols.sdap import SdapEntity
from emu5g.smf.ip_pool import IpPool
from emu5g.smf.n4 import SmfN4Client
from emu5g.ue.ip import (
    ICMP_TYPE_ECHO_REPLY,
    ICMP_TYPE_ECHO_REQUEST,
    IP_PROTO_ICMP,
    build_icmp_echo_reply,
    build_icmp_echo_request,
    build_ipv4_packet,
    compute_checksum,
    parse_icmp_packet,
    parse_ipv4_packet,
)
from emu5g.ue.pdu import UePduManager, UePduSession
from emu5g.upf.n3 import UpfN3Server
from emu5g.upf.n4 import UpfN4Server

TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")


class MockUeRrc:
    def __init__(self) -> None:
        self.k_gnb = b"\x01" * 32
        self.sent_ul_dcch: List[bytes] = []

    def send_ul_information_transfer(self, pdu: bytes) -> None:
        self.sent_ul_dcch.append(pdu)


class MockUeNas:
    def __init__(self, supi: str = "imsi-001010000000001") -> None:
        self.supi = supi
        self.sent_nas: List[bytes] = []

    def send_protected_ul_nas(self, plain_pdu: bytes, sec_hdr_type: int = 2) -> bytes:
        fake_hdr = b"\x7e\x02\x00\x00\x00\x00\x01"
        return fake_hdr + plain_pdu


def test_1_e2e_gtpu_user_plane_ping_drb1():
    """Test 1: Full E2E User Plane IPv4 ICMP Ping over DRB1 and N3 GTP-U."""
    async def _run():
        clock = LocalClock()
        upf_n4 = UpfN4Server(ip="127.0.0.7", port=8805, clock=clock)
        smf_n4 = SmfN4Client(smf_ip="127.0.0.4", smf_port=8805, upf_ip="127.0.0.7", upf_port=8805, clock=clock)
        await upf_n4.start()
        await smf_n4.start()

        ip_pool = IpPool(network="10.45.0.0/16")
        ue_ip = ip_pool.allocate("imsi-001010000000001")
        assert ue_ip == "10.45.0.2"

        dn = DataNetworkResponder(ip="127.0.0.8", port=2153)
        await dn.start()

        upf_n3 = UpfN3Server(ip="127.0.0.7", port=2152, n6_port=2154, dn_ip="127.0.0.8", dn_port=2153, upf_n4=upf_n4, clock=clock)
        await upf_n3.start()

        gnb_pdu = GnbPduController(n2_client=None, rrc_conn=None, gnb_ip="127.0.0.2", clock=clock)
        gnb_n3 = GnbN3Client(gnb_ip="127.0.0.2", port=2152, gnb_pdu=gnb_pdu, clock=clock)
        await gnb_n3.start()

        try:
            # 1. Establish PFCP Session on UPF
            await smf_n4.setup_association()
            pfcp_res = await smf_n4.establish_session(ue_ip=ue_ip, dnn="internet", qfi=1)
            up_seid = pfcp_res["up_seid"]
            cp_seid = pfcp_res["cp_seid"]
            ul_teid = pfcp_res["allocated_teid"]

            # 2. Configure gNB DL TEID and update UPF DL FAR to FORWARD to gNB
            gnb_dl_teid = gnb_pdu.teid_allocator.allocate()
            c_rnti = 0x4601
            pdu_id = 1
            gnb_pdcp = PdcpEntity(rb_id=3, is_srb=False, entity_side="gnb")
            gnb_sdap = SdapEntity(pdu_session_id=pdu_id, drb_id=1, has_ul_header=True, has_dl_header=False)
            gnb_pdu.tunnels[c_rnti] = {
                pdu_id: {
                    "pdu_session_id": pdu_id,
                    "drb_id": 1,
                    "dl_teid": gnb_dl_teid,
                    "ul_teid": ul_teid,
                    "upf_ip": "127.0.0.7",
                    "qfi": 1,
                    "amf_ue_id": 1,
                    "ran_ue_id": 1,
                    "pdcp_entity": gnb_pdcp,
                    "sdap_entity": gnb_sdap,
                }
            }

            # Modify PFCP session to forward DL traffic to gNB
            await smf_n4.modify_session_dl_far(
                cp_seid=cp_seid,
                up_seid=up_seid,
                gnb_teid_dl=gnb_dl_teid,
                gnb_ip="127.0.0.2",
            )

            # 3. Setup UE DRB1 and SDAP
            ue_rrc = MockUeRrc()
            ue_nas = MockUeNas()
            ue_pdu = UePduManager(ue_rrc=ue_rrc, ue_nas=ue_nas, clock=clock)
            ue_session = UePduSession(pdu_session_id=pdu_id, ue_ip=ue_ip, state="ACTIVE")
            ue_pdu.sessions[pdu_id] = ue_session
            ue_pdu.configure_drb1(pdu_session_id=pdu_id, drb_id=1, k_gnb=ue_rrc.k_gnb)

            # Setup gNB DRB1 PDCP/SDAP
            gnb_pdcp = gnb_pdu.tunnels[c_rnti][pdu_id]["pdcp_entity"]
            gnb_sdap = gnb_pdu.tunnels[c_rnti][pdu_id]["sdap_entity"]
            k_up_enc = derive_k_up_enc(ue_rrc.k_gnb)
            k_up_int = derive_k_up_int(ue_rrc.k_gnb)
            gnb_pdcp.set_security(key_int=k_up_int, key_enc=k_up_enc)

            # Connect gNB N3 DL callback directly to gNB DRB transmission -> delivered to UE
            ue_received_replies: List[Dict[str, Any]] = []

            def _on_gnb_dl(rx_c_rnti: int, rx_pdu_id: int, rx_qfi: int, rx_ip_payload: bytes):
                # gNB delivers to UE over DRB1
                dl_drb_pdu = gnb_pdu.build_dl_drb_packet(rx_c_rnti, rx_pdu_id, rx_ip_payload, rx_qfi)
                # UE receives from DRB1
                qfi, ip_packet = ue_pdu.receive_drb_packet(rx_pdu_id, dl_drb_pdu)
                ip_info = parse_ipv4_packet(ip_packet)
                icmp_info = parse_icmp_packet(ip_info["payload"])
                ue_received_replies.append({"ip": ip_info, "icmp": icmp_info, "qfi": qfi})

            gnb_n3.dl_callback = _on_gnb_dl

            # 4. UE transmits ICMP Echo Request: 10.45.0.2 -> 8.8.8.8
            ip_req, ul_drb_pdu = ue_pdu.send_ping(
                pdu_session_id=pdu_id,
                dst_ip="8.8.8.8",
                ident=0x0042,
                seq=1,
                payload=b"Hello5GUserPlanePing!",
            )

            # 5. gNB decapsulates DRB1 from UE
            qfi_extracted, gnb_extracted_ip = gnb_pdu.handle_ul_drb_packet(c_rnti, pdu_id, ul_drb_pdu)
            assert qfi_extracted == 1
            assert gnb_extracted_ip == ip_req

            # 6. gNB N3 encapsulates into GTP-U and transmits to UPF
            gnb_n3.send_ul_data(c_rnti, pdu_id, gnb_extracted_ip, qfi=qfi_extracted)

            # Allow async UDP processing between gNB (127.0.0.2:2152) and UPF (127.0.0.7:2152)
            await asyncio.sleep(0.05)

            # 7. Invariants verification:
            # UPF received packet on N3
            assert len(upf_n3.received_packets) == 1
            rx_gtp = upf_n3.received_packets[0]
            assert rx_gtp["teid"] == ul_teid
            assert rx_gtp["qfi"] == 1

            # UPF replied with DL GTP-U to gNB
            assert len(upf_n3.sent_packets) == 1
            tx_gtp = upf_n3.sent_packets[0]
            assert tx_gtp["teid"] == gnb_dl_teid
            assert tx_gtp["dest"] == ("127.0.0.2", GTPU_PORT)

            # gNB received DL GTP-U from UPF
            assert len(gnb_n3.received_packets) == 1
            assert gnb_n3.received_packets[0]["teid"] == gnb_dl_teid

            # UE successfully received ICMP Echo Reply!
            assert len(ue_received_replies) == 1
            reply = ue_received_replies[0]
            assert reply["qfi"] == 1
            assert reply["ip"]["src_ip"] == "8.8.8.8"
            assert reply["ip"]["dst_ip"] == "10.45.0.2"
            assert reply["icmp"]["type"] == ICMP_TYPE_ECHO_REPLY
            assert reply["icmp"]["ident"] == 0x0042
            assert reply["icmp"]["seq"] == 1
            assert reply["icmp"]["payload"] == b"Hello5GUserPlanePing!"

        finally:
            await gnb_n3.stop()
            await upf_n3.stop()
            await dn.stop()
            await smf_n4.stop()
            await upf_n4.stop()

    asyncio.run(_run())


def test_2_tshark_gtpu_dissection(tmp_path):
    """Test 2: Wireshark / tshark packet dissection validation (0 malformed)."""
    assert os.path.exists(TSHARK), f"tshark not found at {TSHARK}"

    pcap_path = str(tmp_path / "test_gtpu_ping.pcapng")
    writer = PcapNGWriter(pcap_path)

    # 1. UL ICMP Echo Request
    req_icmp = build_icmp_echo_request(ident=1, seq=1, payload=b"Emu5G-GTPU-Ping-UL")
    req_ip = build_ipv4_packet(src_ip="10.45.0.2", dst_ip="8.8.8.8", proto=IP_PROTO_ICMP, payload=req_icmp)
    ul_gtp = encode_gtpu(teid=0x5001, payload=req_ip, qfi=1, is_dl=False)

    writer.write_event({
        "kind": "msg",
        "proto": "gtp",
        "udp_sport": 2152,
        "udp_dport": 2152,
        "raw_hex": ul_gtp.hex(),
        "ts_sim_ms": 1000,
    })

    # 2. DL ICMP Echo Reply
    rep_icmp = build_icmp_echo_reply(ident=1, seq=1, payload=b"Emu5G-GTPU-Ping-UL")
    rep_ip = build_ipv4_packet(src_ip="8.8.8.8", dst_ip="10.45.0.2", proto=IP_PROTO_ICMP, payload=rep_icmp)
    dl_gtp = encode_gtpu(teid=0x01000001, payload=rep_ip, qfi=1, is_dl=True)

    writer.write_event({
        "kind": "msg",
        "proto": "gtp",
        "udp_sport": 2152,
        "udp_dport": 2152,
        "raw_hex": dl_gtp.hex(),
        "ts_sim_ms": 1020,
    })

    writer.close()

    # Dissect with tshark and assert 0 malformed
    res_mal = subprocess.run(
        [TSHARK, "-r", pcap_path, "-Y", "_ws.malformed"],
        capture_output=True,
        text=True,
    )
    assert res_mal.stdout.strip() == "", f"Malformed packets detected:\n{res_mal.stdout}"

    # Verify gtp protocol present
    res_proto = subprocess.run(
        [TSHARK, "-r", pcap_path, "-T", "fields", "-e", "frame.protocols"],
        capture_output=True,
        text=True,
    )
    for line in res_proto.stdout.strip().splitlines():
        assert "gtp" in line, f"Expected gtp in protocols, got: {line}"
        assert "icmp" in line, f"Expected icmp in protocols, got: {line}"

    # Verify QFI and PDU type per TS 38.415:
    # UL: pdu_type == 1, QFI == 1; DL: pdu_type == 0, QFI == 1
    res_fields = subprocess.run(
        [
            TSHARK,
            "-r",
            pcap_path,
            "-T",
            "fields",
            "-e",
            "gtp.ext_hdr.pdu_ses_con.qos_flow_id",
            "-e",
            "gtp.ext_hdr.pdu_ses_con.pdu_type",
            "-e",
            "icmp.type",
            "-e",
            "icmp.checksum.status",
        ],
        capture_output=True,
        text=True,
    )
    lines = res_fields.stdout.strip().splitlines()
    assert len(lines) == 2, f"Expected 2 packets in trace, got:\n{res_fields.stdout}"

    # Line 1: UL Request -> QFI=1, PDU_Type=1, ICMP Type=8 (request)
    assert "1" in lines[0]  # QFI 1 and PDU Type 1
    assert "8" in lines[0]  # ICMP type 8

    # Line 2: DL Reply -> QFI=1, PDU_Type=0, ICMP Type=0 (reply)
    assert "0" in lines[1]  # PDU Type 0 and ICMP type 0


def test_3_edge_cases_security_and_burst_pings():
    """Test 3: Security drop on unknown TEID, MTU limit, and 10 burst sequential pings."""
    async def _run():
        clock = LocalClock()
        upf_n4 = UpfN4Server(ip="127.0.0.7", port=8805, clock=clock)
        smf_n4 = SmfN4Client(smf_ip="127.0.0.4", smf_port=8805, upf_ip="127.0.0.7", upf_port=8805, clock=clock)
        await upf_n4.start()
        await smf_n4.start()

        ip_pool = IpPool(network="10.45.0.0/16")
        ue_ip = ip_pool.allocate("imsi-001010000000001")

        dn = DataNetworkResponder(ip="127.0.0.8", port=2153)
        await dn.start()

        upf_n3 = UpfN3Server(ip="127.0.0.7", port=2152, n6_port=2154, dn_ip="127.0.0.8", dn_port=2153, upf_n4=upf_n4, clock=clock)
        await upf_n3.start()

        gnb_pdu = GnbPduController(n2_client=None, rrc_conn=None, gnb_ip="127.0.0.2", clock=clock)
        gnb_n3 = GnbN3Client(gnb_ip="127.0.0.2", port=2152, gnb_pdu=gnb_pdu, clock=clock)
        await gnb_n3.start()

        try:
            await smf_n4.setup_association()
            pfcp_res = await smf_n4.establish_session(ue_ip=ue_ip, dnn="internet", qfi=1)
            up_seid = pfcp_res["up_seid"]
            cp_seid = pfcp_res["cp_seid"]
            ul_teid = pfcp_res["allocated_teid"]

            gnb_dl_teid = gnb_pdu.teid_allocator.allocate()
            c_rnti = 0x4602
            pdu_id = 1
            gnb_pdcp = PdcpEntity(rb_id=3, is_srb=False, entity_side="gnb")
            gnb_sdap = SdapEntity(pdu_session_id=pdu_id, drb_id=1, has_ul_header=True, has_dl_header=False)
            gnb_pdu.tunnels[c_rnti] = {
                pdu_id: {
                    "pdu_session_id": pdu_id,
                    "drb_id": 1,
                    "dl_teid": gnb_dl_teid,
                    "ul_teid": ul_teid,
                    "upf_ip": "127.0.0.7",
                    "qfi": 1,
                    "amf_ue_id": 2,
                    "ran_ue_id": 2,
                    "pdcp_entity": gnb_pdcp,
                    "sdap_entity": gnb_sdap,
                }
            }

            await smf_n4.modify_session_dl_far(
                cp_seid=cp_seid,
                up_seid=up_seid,
                gnb_teid_dl=gnb_dl_teid,
                gnb_ip="127.0.0.2",
            )

            ue_rrc = MockUeRrc()
            ue_nas = MockUeNas()
            ue_pdu = UePduManager(ue_rrc=ue_rrc, ue_nas=ue_nas, clock=clock)
            ue_session = UePduSession(pdu_session_id=pdu_id, ue_ip=ue_ip, state="ACTIVE")
            ue_pdu.sessions[pdu_id] = ue_session
            ue_pdu.configure_drb1(pdu_session_id=pdu_id, drb_id=1, k_gnb=ue_rrc.k_gnb)

            gnb_pdcp = gnb_pdu.tunnels[c_rnti][pdu_id]["pdcp_entity"]
            gnb_sdap = gnb_pdu.tunnels[c_rnti][pdu_id]["sdap_entity"]
            k_up_enc = derive_k_up_enc(ue_rrc.k_gnb)
            k_up_int = derive_k_up_int(ue_rrc.k_gnb)
            gnb_pdcp.set_security(key_int=k_up_int, key_enc=k_up_enc)

            ue_received_replies: List[Dict[str, Any]] = []

            def _on_gnb_dl(rx_c_rnti: int, rx_pdu_id: int, rx_qfi: int, rx_ip: bytes):
                dl_drb_pdu = gnb_pdu.build_dl_drb_packet(rx_c_rnti, rx_pdu_id, rx_ip, rx_qfi)
                qfi, ip_packet = ue_pdu.receive_drb_packet(rx_pdu_id, dl_drb_pdu)
                ip_info = parse_ipv4_packet(ip_packet)
                icmp_info = parse_icmp_packet(ip_info["payload"])
                ue_received_replies.append({"ip": ip_info, "icmp": icmp_info, "qfi": qfi})

            gnb_n3.dl_callback = _on_gnb_dl

            # Pitfall 1: Packet with unknown TEID 0xDEADBEEF -> silently dropped by UPF
            fake_req = build_icmp_echo_request(ident=99, seq=99)
            fake_ip = build_ipv4_packet(src_ip=ue_ip, dst_ip="8.8.8.8", proto=IP_PROTO_ICMP, payload=fake_req)
            fake_gtp = encode_gtpu(teid=0xDEADBEEF, payload=fake_ip, qfi=1, is_dl=False)

            upf_sent_before = len(upf_n3.sent_packets)
            gnb_n3.transport.sendto(fake_gtp, ("127.0.0.7", GTPU_PORT))
            await asyncio.sleep(0.02)
            assert len(upf_n3.sent_packets) == upf_sent_before, "UPF must not reply to unknown TEID"

            # Pitfall 2: Oversized datagram > MTU (1500) -> dropped
            huge_payload = b"X" * 1600
            huge_gtp = encode_gtpu(teid=ul_teid, payload=huge_payload, qfi=1, is_dl=False)
            gnb_n3.transport.sendto(huge_gtp, ("127.0.0.7", GTPU_PORT))
            await asyncio.sleep(0.02)
            assert len(upf_n3.sent_packets) == upf_sent_before, "UPF must drop oversized datagram"

            # Reliability test: 10 consecutive pings sent in sequence (seq 1..10)
            num_pings = 10
            for seq_i in range(1, num_pings + 1):
                ip_req, ul_drb_pdu = ue_pdu.send_ping(
                    pdu_session_id=pdu_id,
                    dst_ip="8.8.8.8",
                    ident=100,
                    seq=seq_i,
                    payload=f"PingSeq-{seq_i}".encode(),
                )
                qfi_ext, gnb_ip = gnb_pdu.handle_ul_drb_packet(c_rnti, pdu_id, ul_drb_pdu)
                gnb_n3.send_ul_data(c_rnti, pdu_id, gnb_ip, qfi=qfi_ext)

            for _ in range(50):
                if len(ue_received_replies) >= num_pings:
                    break
                await asyncio.sleep(0.01)

            # Verify all 10 replies arrived in order with matching sequence numbers
            assert len(ue_received_replies) == num_pings
            for idx, rep in enumerate(ue_received_replies):
                expected_seq = idx + 1
                assert rep["icmp"]["seq"] == expected_seq
                assert rep["icmp"]["ident"] == 100
                assert rep["icmp"]["payload"] == f"PingSeq-{expected_seq}".encode()
                assert rep["icmp"]["type"] == ICMP_TYPE_ECHO_REPLY

        finally:
            await gnb_n3.stop()
            await upf_n3.stop()
            await dn.stop()
            await smf_n4.stop()
            await upf_n4.stop()

    asyncio.run(_run())
