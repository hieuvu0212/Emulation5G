"""Tests for Task T0.3a: Central Collector, PCAPNG Export, and 6 Tshark Criteria."""

import json
import logging
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from binascii import hexlify, unhexlify
from pathlib import Path
import pytest

from emu5g.collector.collector import (
    CollectorSecurityError,
    CollectorServer,
    TraceClient,
)
from emu5g.collector.pcapng import (
    PcapNGWriter,
    exported_pdu,
    ipv4,
    mac_lte_rar_frame,
    mac_nr_rar_frame,
    resolve_ip,
    sctp,
    tcp,
    udp,
)
from emu5g.common.simclock import LocalClock, SimClockClient, SimClockServer
from tools.feasibility.run_all import (
    icmp_echo,
    pfcp_assoc_setup_req,
    gtpu_gpdu,
    test_codecs as _load_test_codecs,
)

TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")
HEURISTIC_FLAGS = ["--enable-heuristic", "mac_nr_udp", "--enable-heuristic", "mac_lte_udp"]


def get_free_port(host="127.0.0.100") -> int:
    """Find an available port on 127.0.0.100."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return s.getsockname()[1]


def make_dia_packet() -> bytes:
    """Construct a complete Diameter packet with mandatory AVPs."""
    def make_avp(code: int, flags: int, data: bytes) -> bytes:
        hdr = struct.pack(">II", code, (flags << 24) | (8 + len(data)))
        pad = (-len(data)) % 4
        return hdr + data + (b"\x00" * pad)

    avp1 = make_avp(263, 0x40, b"session-01")
    avp2 = make_avp(264, 0x40, b"pcf.node")
    avp3 = make_avp(296, 0x40, b"realm.org")
    avps = avp1 + avp2 + avp3
    msg_len = 20 + len(avps)
    dia_hdr = struct.pack(">I", (1 << 24) | msg_len) + struct.pack(">I", (0x80 << 24) | 258) + struct.pack(">III", 16777238, 1, 1)
    return dia_hdr + avps


def test_1_100_sequential_trace_events():
    """Test 1: 100 TraceEvents sent over TCP -> sequential monotonic seq 1..100 without drops."""
    port = get_free_port()
    collector = CollectorServer(host="127.0.0.100", port=port)
    collector.start()

    try:
        client = TraceClient(host="127.0.0.100", port=port)
        client.start()

        for i in range(1, 101):
            event = {
                "run_id": "run-test-1",
                "ts_sim_ms": i * 10,
                "src": "UE#1",
                "dst": "gNB#1",
                "ue": "imsi-001010000000001",
                "iface": "Uu",
                "proto": "nr-rrc",
                "channel": "nr-rrc.ul.ccch",
                "name": f"Event-{i}",
                "raw_hex": "1b4b4b4b4b46",
                "plain_hex": None,
                "kind": "msg",
                "l4": None,
                "schema_version": 1,
            }
            assert client.emit(event)

        # Wait for queue processing
        t0 = time.monotonic()
        while len(collector.get_events()) < 100 and time.monotonic() - t0 < 5.0:
            time.sleep(0.02)

        client.close()
        events = collector.get_events()
        assert len(events) == 100, f"Expected 100 events, got {len(events)}"

        seqs = [e["seq"] for e in events]
        assert seqs == list(range(1, 101)), "Sequence numbers are not strictly sequential 1..100"
    finally:
        collector.stop()


def test_2_parallel_nfs_sending_no_dup_no_drop():
    """Test 2: 5 parallel NFs sending events -> no duplicates, no dropped seq IDs."""
    port = get_free_port()
    collector = CollectorServer(host="127.0.0.100", port=port)
    collector.start()

    num_nfs = 5
    events_per_nf = 20
    total_expected = num_nfs * events_per_nf

    def nf_worker(nf_id: int):
        client = TraceClient(host="127.0.0.100", port=port)
        client.start()
        for j in range(events_per_nf):
            event = {
                "run_id": "run-test-2",
                "ts_sim_ms": (j + 1) * 5,
                "src": f"NF#{nf_id}",
                "dst": "AMF",
                "ue": None,
                "iface": "N2",
                "proto": "ngap",
                "channel": None,
                "name": f"NF{nf_id}-Msg{j}",
                "raw_hex": "000f4042",
                "plain_hex": None,
                "kind": "msg",
                "l4": {"ppid": 60},
                "schema_version": 1,
            }
            client.emit(event)
            time.sleep(0.002)
        client.close()

    threads = [threading.Thread(target=nf_worker, args=(i,)) for i in range(num_nfs)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5.0)

    # Wait for collector queue to finish processing
    t0 = time.monotonic()
    while len(collector.get_events()) < total_expected and time.monotonic() - t0 < 5.0:
        time.sleep(0.02)

    collector.stop()
    events = collector.get_events()
    assert len(events) == total_expected, f"Expected {total_expected} events, got {len(events)}"

    seq_set = set(e["seq"] for e in events)
    assert len(seq_set) == total_expected, "Duplicate seq detected!"
    assert seq_set == set(range(1, total_expected + 1)), "Gaps detected in seq IDs!"


def test_3_malformed_json_oversized_line_recovery():
    """Test 3: Oversized line (>1 MiB), corrupted JSON, odd-length hex -> collector survives and receives next."""
    port = get_free_port()
    collector = CollectorServer(host="127.0.0.100", port=port)
    collector.start()

    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.connect(("127.0.0.100", port))

        # 1. Send valid JSON line that is 1 MiB + 10 bytes long (kills N7)
        oversized_valid_event = {
            "run_id": "r3-oversized",
            "ts_sim_ms": 1,
            "src": "UE#1",
            "dst": "gNB#1",
            "iface": "Uu",
            "proto": "nr-rrc",
            "channel": "nr-rrc.bcch.bch",
            "name": "OversizedValid",
            "raw_hex": "4b6604",
            "kind": "msg",
            "padding": "A" * (1024 * 1024 + 10),
        }
        oversized_line = (json.dumps(oversized_valid_event) + "\n").encode("utf-8")
        assert len(oversized_line) > 1024 * 1024
        s.sendall(oversized_line)

        # 2. Send corrupted non-JSON line
        s.sendall(b"THIS_IS_NOT_A_VALID_JSON_OBJECT\n")

        # 3. Send odd-length hex (kills N2)
        bad_hex_event = {
            "run_id": "r3",
            "ts_sim_ms": 1,
            "src": "UE",
            "dst": "gNB",
            "iface": "Uu",
            "proto": "nr-rrc",
            "name": "BadHex",
            "raw_hex": "123",  # Odd length!
            "kind": "msg",
        }
        s.sendall((json.dumps(bad_hex_event) + "\n").encode("utf-8"))

        # 4. Send valid event
        valid_event = {
            "run_id": "r3",
            "ts_sim_ms": 100,
            "src": "UE#1",
            "dst": "gNB#1",
            "iface": "Uu",
            "proto": "nr-rrc",
            "channel": "nr-rrc.bcch.bch",
            "name": "NR MIB",
            "raw_hex": "4b6604",
            "kind": "msg",
        }
        s.sendall((json.dumps(valid_event) + "\n").encode("utf-8"))
        t0 = time.monotonic()
        while len(collector.get_events()) < 1 and time.monotonic() - t0 < 3.0:
            time.sleep(0.05)
        s.close()

        # Collector should have discarded the 3 bad inputs and accepted ONLY the 1 valid event
        events = collector.get_events()
        assert len(events) == 1, f"Expected exactly 1 valid event, got {len(events)}"
        assert events[0]["seq"] == 1
        assert events[0]["name"] == "NR MIB"

        # Security check: verify collector rejects non 127.0.0.x host
        with pytest.raises(CollectorSecurityError):
            CollectorServer(host="192.168.1.1", port=9999)

        # Security check: verify path traversal is rejected
        with pytest.raises(CollectorSecurityError):
            CollectorServer(host="127.0.0.100", port=9999, pcapng_path="../outside.pcapng")
    finally:
        collector.stop()


def test_4_pcapng_six_tshark_conditions_and_coverage(tmp_path):
    """Test 4: Generated PCAPNG meets all 6 tshark criteria and covers every PLAN §2.2 row."""
    assert os.path.exists(TSHARK), f"tshark not found at {TSHARK} - required by specification!"

    pcap_path = str(tmp_path / "test_collector.pcapng")
    port = get_free_port()
    collector = CollectorServer(host="127.0.0.100", port=port, pcapng_path=pcap_path)
    collector.start()

    # Pre-generate valid ASN.1 codec payloads
    msgs = _load_test_codecs()
    dia_full = make_dia_packet()

    # Define events for EVERY single row of PLAN §2.2
    events = [
        # 1. NR RRC MIB (BCCH-BCH)
        {"run_id": "t4", "ts_sim_ms": 0, "src": "gNB#1", "dst": "UE#1", "iface": "Uu", "proto": "nr-rrc", "channel": "nr-rrc.bcch.bch", "name": "NR MIB", "raw_hex": msgs["NR MIB"]["hex"], "kind": "msg"},
        # 2. NR RRC SIB1 (BCCH-DL-SCH)
        {"run_id": "t4", "ts_sim_ms": 10, "src": "gNB#1", "dst": "UE#1", "iface": "Uu", "proto": "nr-rrc", "channel": "nr-rrc.bcch.dl.sch", "name": "NR SIB1", "raw_hex": msgs["NR SIB1"]["hex"], "kind": "msg"},
        # 3. NR RRCSetupRequest (UL-CCCH)
        {"run_id": "t4", "ts_sim_ms": 20, "src": "UE#1", "dst": "gNB#1", "iface": "Uu", "proto": "nr-rrc", "channel": "nr-rrc.ul.ccch", "name": "NR RRCSetupRequest", "raw_hex": msgs["NR RRCSetupRequest"]["hex"], "kind": "msg"},
        # 4. NR RRCReject (DL-CCCH)
        {"run_id": "t4", "ts_sim_ms": 25, "src": "gNB#1", "dst": "UE#1", "iface": "Uu", "proto": "nr-rrc", "channel": "nr-rrc.dl.ccch", "name": "NR RRCReject", "raw_hex": "0880", "kind": "msg"},
        # 5. NR UECapabilityInformation (UL-DCCH)
        {"run_id": "t4", "ts_sim_ms": 30, "src": "UE#1", "dst": "gNB#1", "iface": "Uu", "proto": "nr-rrc", "channel": "nr-rrc.ul.dcch", "name": "NR UECapabilityInformation", "raw_hex": msgs["NR UECapabilityInformation"]["hex"], "kind": "msg"},
        # 6. NR Paging (PCCH)
        {"run_id": "t4", "ts_sim_ms": 35, "src": "gNB#1", "dst": "UE#1", "iface": "Uu", "proto": "nr-rrc", "channel": "nr-rrc.pcch", "name": "NR Paging", "raw_hex": "2000000000000004", "kind": "msg"},
        # 7. LTE SIB2 (BCCH-DL-SCH)
        {"run_id": "t4", "ts_sim_ms": 40, "src": "eNB#1", "dst": "UE#1", "iface": "Uu", "proto": "lte-rrc", "channel": "lte-rrc.bcch.dl.sch", "name": "LTE SIB2", "raw_hex": msgs["LTE SIB2"]["hex"], "kind": "msg"},
        # 8. LTE RRCConnectionRequest (UL-CCCH)
        {"run_id": "t4", "ts_sim_ms": 45, "src": "UE#1", "dst": "eNB#1", "iface": "Uu", "proto": "lte-rrc", "channel": "lte-rrc.ul.ccch", "name": "LTE RRCConnectionRequest", "raw_hex": "5123456789a6", "kind": "msg"},
        # 9. LTE RRCConnectionRelease (DL-DCCH)
        {"run_id": "t4", "ts_sim_ms": 50, "src": "eNB#1", "dst": "UE#1", "iface": "Uu", "proto": "lte-rrc", "channel": "lte-rrc.dl.dcch", "name": "LTE RRCConnectionRelease", "raw_hex": "2802", "kind": "msg"},
        # 10. 5GS Registration Request (Standalone NAS)
        {"run_id": "t4", "ts_sim_ms": 55, "src": "UE#1", "dst": "AMF", "iface": "N1", "proto": "nas-5gs", "channel": None, "name": "5GS Registration Request", "raw_hex": msgs["5GS Registration Request"]["hex"], "kind": "msg"},
        # 11. EPS Attach Complete (Standalone EPS NAS)
        {"run_id": "t4", "ts_sim_ms": 60, "src": "UE#1", "dst": "MME", "iface": "S1-NAS", "proto": "nas-eps", "channel": None, "name": "EPS Attach Complete", "raw_hex": "074300035200c2", "kind": "msg"},
        # 12. MAC-NR RAR (mac_nr_udp framing)
        {"run_id": "t4", "ts_sim_ms": 65, "src": "gNB#1", "dst": "UE#1", "iface": "Uu", "proto": "mac-nr", "name": "MAC-NR RAR", "raw_hex": (bytes([0x57]) + bytes.fromhex("00800a1b2c4601")).hex(), "kind": "msg"},
        # 13. MAC-LTE RAR (mac_lte_udp framing)
        {"run_id": "t4", "ts_sim_ms": 70, "src": "eNB#1", "dst": "UE#1", "iface": "Uu", "proto": "mac-lte", "name": "MAC-LTE RAR", "raw_hex": (bytes([0x40 | 23]) + bytes.fromhex("00a0123446ab")).hex(), "kind": "msg"},
        # 14. NGAP InitialUEMessage (NO l4: verify default PPID 60)
        {"run_id": "t4", "ts_sim_ms": 75, "src": "gNB#1", "dst": "AMF", "iface": "N2", "proto": "ngap", "name": "NGAP InitialUEMessage", "raw_hex": msgs["NGAP InitialUEMessage"]["hex"], "kind": "msg"},
        # 15. S1AP InitialContextSetupRequest (NO l4: verify default PPID 18)
        {"run_id": "t4", "ts_sim_ms": 80, "src": "MME", "dst": "eNB#1", "iface": "S1-MME", "proto": "s1ap", "name": "S1AP InitialContextSetupRequest", "raw_hex": msgs["S1AP InitialContextSetupRequest"]["hex"], "kind": "msg"},
        # 16. XnAP ResetRequest (NO l4: verify default PPID 61)
        {"run_id": "t4", "ts_sim_ms": 85, "src": "gNB#1", "dst": "gNB#2", "iface": "Xn", "proto": "xnap", "name": "XnAP ResetRequest", "raw_hex": "00070003000000", "kind": "msg"},
        # 17. X2AP ResetRequest (NO l4: verify default PPID 27)
        {"run_id": "t4", "ts_sim_ms": 90, "src": "eNB#1", "dst": "eNB", "iface": "X2", "proto": "x2ap", "name": "X2AP ResetRequest", "raw_hex": "00070003000000", "kind": "msg"},
        # 18. PFCP Association Setup Request (UDP 8805)
        {"run_id": "t4", "ts_sim_ms": 95, "src": "SMF", "dst": "UPF", "iface": "N4", "proto": "pfcp", "name": "PFCP Association Setup Request", "raw_hex": pfcp_assoc_setup_req([127, 0, 0, 4]).hex(), "kind": "msg"},
        # 19. GTP-U with ICMP (UDP 2152)
        {"run_id": "t4", "ts_sim_ms": 100, "src": "gNB#1", "dst": "UPF", "iface": "N3", "proto": "gtpu", "name": "GTP-U Ping Echo", "raw_hex": gtpu_gpdu(1, 1, True, icmp_echo([10, 45, 0, 2], [8, 8, 8, 8])).hex(), "kind": "msg"},
        # 20. GTPv2-C Echo Request (UDP 2123)
        {"run_id": "t4", "ts_sim_ms": 105, "src": "AMF", "dst": "MME", "iface": "N26", "proto": "gtpv2", "name": "GTPv2 Echo Request", "raw_hex": "4001000400000100", "kind": "msg"},
        # 21 & 22: SBI 2 consecutive frames (TCP port 80, seq tracking)
        {"run_id": "t4", "ts_sim_ms": 110, "src": "AMF", "dst": "AUSF", "iface": "SBI", "proto": "http", "name": "SBI Request 1", "raw_hex": b"POST /nausf-auth/v1/ue-authentications HTTP/1.1\r\nHost: ausf\r\nContent-Type: application/json\r\nContent-Length: 7\r\n\r\n{\"a\":1}".hex(), "kind": "msg"},
        {"run_id": "t4", "ts_sim_ms": 115, "src": "AMF", "dst": "AUSF", "iface": "SBI", "proto": "http", "name": "SBI Request 2", "raw_hex": b"POST /nausf-auth/v1/ue-authentications HTTP/1.1\r\nHost: ausf\r\nContent-Type: application/json\r\nContent-Length: 7\r\n\r\n{\"b\":2}".hex(), "kind": "msg"},
        # 23. Diameter Gx RAR with 'RAR' in name (TCP port 3868)
        {"run_id": "t4", "ts_sim_ms": 120, "src": "PCF", "dst": "PGW", "iface": "Gx", "proto": "diameter", "name": "Diameter Gx Re-Auth-Request (RAR)", "raw_hex": dia_full.hex(), "kind": "msg"},
        # 24. SIP INVITE (UDP 5060)
        {"run_id": "t4", "ts_sim_ms": 125, "src": "UE#1", "dst": "P-CSCF", "iface": "Gm", "proto": "sip", "name": "SIP INVITE", "raw_hex": b"INVITE sip:alice@127.0.0.25 SIP/2.0\r\nVia: SIP/2.0/UDP 127.0.0.11:5060;branch=z9hG4bK-123\r\nFrom: <sip:bob@127.0.0.11>;tag=123\r\nTo: <sip:alice@127.0.0.25>\r\nCall-ID: 123456@127.0.0.11\r\nCSeq: 1 INVITE\r\nContent-Length: 0\r\n\r\n".hex(), "kind": "msg"},
        # 25 & 26: NAS sau SMC (2 frames: wire encrypted + plaintext with comment 'plaintext')
        {"run_id": "t4", "ts_sim_ms": 130, "src": "UE#1", "dst": "AMF", "iface": "N1", "proto": "nas-5gs", "name": "Registration Complete (SMC Secured)", "raw_hex": "7e02deadbeefcafe", "plain_hex": "7e0043000000", "kind": "msg"},
        # 27: Msg1 PRACH (kind='phy', must be skipped -> 0 frames written)
        {"run_id": "t4", "ts_sim_ms": 135, "src": "UE#1", "dst": "Air", "iface": "Uu", "proto": "nr-rrc", "channel": "nr-rrc.ul.ccch", "name": "PRACH Msg1", "raw_hex": "00", "kind": "phy"},
    ]

    try:
        client = TraceClient(host="127.0.0.100", port=port)
        client.start()
        for ev in events:
            assert client.emit(ev)

        # Wait for all events to be written
        deadline = time.monotonic() + 2.0
        while len(collector.get_events()) < len(events) and time.monotonic() < deadline:
            time.sleep(0.01)
        client.close()
    finally:
        collector.stop()

    # Total PCAPNG frames expected: 26 frames (Msg1 skipped)
    # -------------------------------------------------------------
    # Six Tshark Verification Criteria (PLAN §2.3)
    # -------------------------------------------------------------
    # Condition 1: 0 Malformed packets
    res_mal = subprocess.run([TSHARK, *HEURISTIC_FLAGS, "-r", pcap_path, "-Y", "_ws.malformed"], capture_output=True, text=True)
    assert res_mal.returncode == 0
    mal_lines = [l for l in res_mal.stdout.strip().splitlines() if l.strip()]
    assert len(mal_lines) == 0, f"Malformed packets found: {mal_lines}"

    # Condition 2: 0 Warnings (expert severity >= warning)
    res_exp = subprocess.run([TSHARK, *HEURISTIC_FLAGS, "-r", pcap_path, "-Y", "_ws.expert.severity >= 6291456"], capture_output=True, text=True)
    assert res_exp.returncode == 0
    exp_lines = [l for l in res_exp.stdout.strip().splitlines() if l.strip()]
    assert len(exp_lines) == 0, f"Expert warnings found: {exp_lines}"

    # Condition 3: 0 Raw data fallback
    res_data = subprocess.run([TSHARK, *HEURISTIC_FLAGS, "-r", pcap_path, "-Y", "data && !gtp && !icmp && !http"], capture_output=True, text=True)
    assert res_data.returncode == 0
    data_lines = [l for l in res_data.stdout.strip().splitlines() if l.strip()]
    assert len(data_lines) == 0, f"Packets dropped to data: {data_lines}"

    # Condition 6: SCTP Checksum status == 0 yields 0 lines
    res_sctp = subprocess.run(
        [TSHARK, *HEURISTIC_FLAGS, "-o", "sctp.checksum:CRC-32c", "-r", pcap_path, "-Y", "sctp.checksum.status == 0"],
        capture_output=True, text=True
    )
    assert res_sctp.returncode == 0
    sctp_bad_lines = [l for l in res_sctp.stdout.strip().splitlines() if l.strip()]
    assert len(sctp_bad_lines) == 0, f"Bad SCTP CRC32c checksum detected: {sctp_bad_lines}"

    # Condition 4 & 5: Exact frame dissection and Info string matching
    res_frames = subprocess.run(
        [
            TSHARK, *HEURISTIC_FLAGS, "-r", pcap_path, "-T", "fields",
            "-e", "frame.number",
            "-e", "frame.protocols",
            "-e", "_ws.col.Info",
            "-e", "sctp.data_payload_proto_id",
            "-e", "frame.comment",
            "-e", "frame.time_relative",
        ],
        capture_output=True, text=True
    )
    assert res_frames.returncode == 0
    frame_lines = [l for l in res_frames.stdout.strip().splitlines() if l.strip()]
    assert len(frame_lines) == 26, f"Expected exactly 26 frames in PCAPNG, got {len(frame_lines)}"

    EXPECTED_FRAMES = [
        (1, "exported_pdu:nr-rrc", "MIB"),
        (2, "exported_pdu:nr-rrc", "SIB1"),
        (3, "exported_pdu:nr-rrc", "RRC Setup Request"),
        (4, "exported_pdu:nr-rrc", "RRC Reject"),
        (5, "exported_pdu:nr-rrc", "UE Capability Information"),
        (6, "exported_pdu:nr-rrc", "Paging"),
        (7, "exported_pdu:lte_rrc", "SystemInformation"),
        (8, "exported_pdu:lte_rrc", "RRCConnectionRequest"),
        (9, "exported_pdu:lte_rrc", "RRCConnectionRelease"),
        (10, "exported_pdu:nas-5gs", "Registration request"),
        (11, "exported_pdu:nas-eps", "Attach complete"),
        (12, "eth:ethertype:ip:udp:mac-nr", "RAR"),
        (13, "eth:ethertype:ip:udp:mac-lte", "RAR"),
        (14, "eth:ethertype:ip:sctp:ngap", "InitialUEMessage"),
        (15, "eth:ethertype:ip:sctp:s1ap", "InitialContextSetupRequest"),
        (16, "eth:ethertype:ip:sctp:xnap", "SNodeAdditionRequest"),
        (17, "eth:ethertype:ip:sctp:x2ap", "ResetRequest"),
        (18, "eth:ethertype:ip:udp:pfcp", "PFCP Association Setup Request"),
        (19, "eth:ethertype:ip:udp:gtp:ip:icmp:data", "Echo (ping) request"),
        (20, "eth:ethertype:ip:udp:gtp:gtpv2", "Echo Request"),
        (21, "eth:ethertype:ip:tcp:http:json", "POST /nausf-auth/v1/ue-authentications"),
        (22, "eth:ethertype:ip:tcp:http:json", "POST /nausf-auth/v1/ue-authentications"),
        (23, "eth:ethertype:ip:tcp:diameter", "Re-Auth Request"),
        (24, "eth:ethertype:ip:udp:sip", "INVITE"),
        (25, "exported_pdu:nas-5gs", ""),
        (26, "exported_pdu:nas-5gs", "Registration complete"),
    ]

    for expected, line in zip(EXPECTED_FRAMES, frame_lines):
        parts = line.split("\t")
        fn = int(parts[0])
        proto = parts[1] if len(parts) > 1 else ""
        info = parts[2] if len(parts) > 2 else ""
        sctp_ppid = parts[3] if len(parts) > 3 else ""
        comment = parts[4] if len(parts) > 4 else ""
        time_rel = parts[5] if len(parts) > 5 else ""

        exp_fn, exp_proto, exp_info = expected
        assert fn == exp_fn, f"Frame number mismatch: expected {exp_fn}, got {fn}"

        # Condition 5: Must dissect beyond exported_pdu
        assert proto != "exported_pdu", f"Frame {fn} failed to dissect beyond raw exported_pdu"

        # Condition 4: frame.protocols and Info substring match
        assert (exp_proto in proto or proto.startswith(exp_proto)), (
            f"Frame {fn} protocol mismatch: expected '{exp_proto}' in '{proto}'"
        )
        if exp_info:
            assert exp_info.lower() in info.lower(), (
                f"Frame {fn} Info mismatch: expected '{exp_info}' in '{info}'"
            )

        # Verification of default PPIDs when l4 is omitted (kills N1, N12, N13)
        if fn == 14:
            assert sctp_ppid == "60", f"NGAP default PPID mismatch: expected 60, got {sctp_ppid}"
        elif fn == 15:
            assert sctp_ppid == "18", f"S1AP default PPID mismatch: expected 18, got {sctp_ppid}"
        elif fn == 16:
            assert sctp_ppid == "61", f"XnAP default PPID mismatch: expected 61, got {sctp_ppid}"
        elif fn == 17:
            assert sctp_ppid == "27", f"X2AP default PPID mismatch: expected 27, got {sctp_ppid}"

        # Verification of comment on plain NAS frame (kills N4)
        if fn == 26:
            assert comment == "plaintext", f"Frame 26 comment mismatch: expected 'plaintext', got '{comment}'"

        # Verification of time_relative (kills N5)
        if fn in (25, 26):
            assert float(time_rel) == pytest.approx(0.130, abs=1e-4), (
                f"Frame {fn} time_relative mismatch: expected 0.130s, got {time_rel}"
            )


def test_5_adversarial_crc_break_and_heuristic_break_and_reconnection(tmp_path):
    """Test 5: Adversarial break checks (CRC corruption, missing heuristic) and SimClock reconnection."""
    assert os.path.exists(TSHARK), f"tshark not found at {TSHARK}"

    # 1. Part A: Corrupted SCTP CRC32c bit is caught by Condition 6 (kills N9)
    bad_pcap = str(tmp_path / "bad_crc.pcapng")
    w = PcapNGWriter(bad_pcap)
    chunk = b"\x00\x00\x00\x10\x00\x00\x00\x00\x00\x00\x00\x3c" + b"B" * 16
    common = (38412).to_bytes(2, "big") + (38412).to_bytes(2, "big") + (0).to_bytes(4, "big")
    bad_crc = 0x12345678
    sctp_pkt = common + struct.pack("<I", bad_crc) + chunk
    eth_ip_sctp = ipv4(132, [127, 0, 0, 2], [127, 0, 0, 5], sctp_pkt)
    w.write_pkt(1, eth_ip_sctp)
    w.close()

    res_bad_sctp = subprocess.run(
        [TSHARK, *HEURISTIC_FLAGS, "-o", "sctp.checksum:CRC-32c", "-r", bad_pcap, "-Y", "sctp.checksum.status == 0"],
        capture_output=True, text=True
    )
    assert len(res_bad_sctp.stdout.strip().splitlines()) >= 1, "Condition 6 failed to catch corrupted SCTP CRC!"

    # 2. Part B: Missing heuristic flag causes RAR to drop to data and caught by Condition 3 (kills N8)
    rar_pcap = str(tmp_path / "rar_test.pcapng")
    w_rar = PcapNGWriter(rar_pcap)
    rar_payload = mac_nr_rar_frame(bytes([0x57]) + bytes.fromhex("00800a1b2c4601"))
    rar_pkt = udp([127, 0, 0, 2], [127, 0, 0, 11], 40000, 9999, rar_payload)
    w_rar.write_pkt(1, rar_pkt)
    w_rar.close()

    # Without heuristic flag, drops to data
    res_no_heur = subprocess.run(
        [TSHARK, "-r", rar_pcap, "-Y", "data && !gtp && !icmp && !http"],
        capture_output=True, text=True
    )
    assert len(res_no_heur.stdout.strip().splitlines()) >= 1, "Condition 3 failed to catch data fallback without heuristic!"

    # 3. Part C: NF Reconnection when clock server stops and restarts
    clock_port = get_free_port()
    srv1 = SimClockServer(host="127.0.0.100", port=clock_port)
    srv1.start()

    lc = LocalClock(timeout_s=0.15)
    cl = SimClockClient(host="127.0.0.100", port=clock_port, local_clock=lc)
    cl.start()
    deadline = time.monotonic() + 1.0
    while not lc._synced and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not lc.is_fallback_mode()

    # Kill server -> NF switches to fallback
    srv1.stop()
    deadline = time.monotonic() + 1.5
    while not lc.is_fallback_mode() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert lc.is_fallback_mode(), "NF failed to enter fallback mode when server stopped!"

    # Restart server on same port -> NF reconnects and exits fallback
    srv2 = SimClockServer(host="127.0.0.100", port=clock_port)
    srv2.start()
    deadline = time.monotonic() + 2.0
    while lc.is_fallback_mode() and time.monotonic() < deadline:
        time.sleep(0.02)

    assert not lc.is_fallback_mode(), "NF failed to exit fallback mode after server reconnected!"
    cl.close()
    srv2.stop()


def test_6_trace_client_reconnection_and_no_event_loss():
    """Test 6: TraceClient reconnects when collector restarts; all 15 events delivered (P69, kills N10)."""
    port = get_free_port()
    srv1 = CollectorServer(host="127.0.0.100", port=port)
    srv1.start()

    tc = TraceClient(host="127.0.0.100", port=port, reconnect_delay_min=0.05, reconnect_delay_max=0.2)
    tc.start()

    ev = lambda j: {
        "run_id": "r-reconnect",
        "ts_sim_ms": j,
        "src": "AMF",
        "dst": "SMF",
        "iface": "N4",
        "proto": "pfcp",
        "name": f"e{j}",
        "raw_hex": "00",
        "kind": "msg",
    }

    # Send first 5 events (e0..e4)
    for j in range(5):
        assert tc.emit(ev(j))
    deadline = time.monotonic() + 1.5
    while len(srv1.get_events()) < 5 and time.monotonic() < deadline:
        time.sleep(0.01)

    # Stop collector: client will face socket failure on next emit
    srv1.stop()
    time.sleep(0.05)

    # Emit next 5 events (e5..e9) while collector is down
    for j in range(5, 10):
        assert tc.emit(ev(j))
    time.sleep(0.05)

    # Restart collector on same port
    srv2 = CollectorServer(host="127.0.0.100", port=port)
    srv2.start()

    # Emit last 5 events (e10..e14)
    for j in range(10, 15):
        assert tc.emit(ev(j))

    deadline = time.monotonic() + 3.0
    while (len(srv1.get_events()) + len(srv2.get_events())) < 15 and time.monotonic() < deadline:
        time.sleep(0.02)

    got = [e["name"] for e in srv1.get_events()] + [e["name"] for e in srv2.get_events()]
    tc.close()
    srv2.stop()

    # All 15 distinct events must be received (at most 1 in-flight duplicate allowed)
    for j in range(15):
        assert f"e{j}" in got, f"Missing event e{j} after collector reconnect!"
    assert 15 <= len(got) <= 16, f"Expected 15 or 16 received events, got {len(got)}"


def test_7_max_clients_limit_65_connections():
    """Test 7: 64 concurrent connections accepted; 65th connection is rejected/closed (kills N11)."""
    port = get_free_port()
    collector = CollectorServer(host="127.0.0.100", port=port, max_clients=64)
    collector.start()

    sockets = []
    try:
        # Open 64 connections
        for _ in range(64):
            s = socket.create_connection(("127.0.0.100", port), timeout=2.0)
            sockets.append(s)

        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            with collector._clients_lock:
                if len(collector._clients) == 64:
                    break
            time.sleep(0.01)
        with collector._clients_lock:
            assert len(collector._clients) == 64, f"Expected 64 connected clients, got {len(collector._clients)}"

        # Open 65th connection
        s65 = socket.create_connection(("127.0.0.100", port), timeout=2.0)
        s65.settimeout(0.5)

        # In server, connection 65 must be rejected/closed
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            with collector._clients_lock:
                if len(collector._clients) == 64:
                    break
            time.sleep(0.01)
        with collector._clients_lock:
            assert len(collector._clients) == 64, "Collector accepted more than max_clients (64)!"

        # s65 should be closed by server (recv returns 0 bytes or raises error)
        try:
            data = s65.recv(1024)
            assert data == b"", "65th connection was not closed by collector!"
        except (OSError, ConnectionResetError):
            pass
        finally:
            try:
                s65.close()
            except Exception:
                pass

        # Verify that the first of the 64 clients can still send valid events
        ev = {
            "run_id": "r7", "ts_sim_ms": 1, "src": "UE#1", "dst": "gNB#1",
            "iface": "Uu", "proto": "nr-rrc", "channel": "nr-rrc.bcch.bch",
            "name": "NR MIB", "raw_hex": "4b6604", "kind": "msg"
        }
        sockets[0].sendall((json.dumps(ev) + "\n").encode("utf-8"))
        deadline = time.monotonic() + 1.0
        while len(collector.get_events()) < 1 and time.monotonic() < deadline:
            time.sleep(0.01)

        events = collector.get_events()
        assert len(events) == 1
        assert events[0]["name"] == "NR MIB"
    finally:
        for s in sockets:
            try:
                s.close()
            except Exception:
                pass
        collector.stop()


def test_8_deterministic_pcapng_across_pythonhashseed(tmp_path):
    """Test 8: PCAPNG output is bit-for-bit deterministic regardless of PYTHONHASHSEED (P68)."""
    pcap1 = str(tmp_path / "hash_seed_1.pcapng")
    pcap2 = str(tmp_path / "hash_seed_2.pcapng")

    script = (
        "import sys\n"
        "from emu5g.collector.pcapng import PcapNGWriter\n"
        "pcap_path = sys.argv[1]\n"
        "w = PcapNGWriter(pcap_path)\n"
        "w.write_event({'run_id': 'r', 'ts_sim_ms': 10, 'src': 'NRF', 'dst': 'UDR', 'iface': 'SBI', 'proto': 'http', 'name': 'SBI Msg', 'raw_hex': '00', 'kind': 'msg'})\n"
        "w.write_event({'run_id': 'r', 'ts_sim_ms': 20, 'src': 'UDR', 'dst': 'NRF', 'iface': 'SBI', 'proto': 'http', 'name': 'SBI Msg 2', 'raw_hex': '00', 'kind': 'msg'})\n"
        "w.close()\n"
    )

    env1 = dict(os.environ, PYTHONHASHSEED="1")
    env2 = dict(os.environ, PYTHONHASHSEED="2")

    subprocess.run([sys.executable, "-c", script, pcap1], env=env1, check=True)
    subprocess.run([sys.executable, "-c", script, pcap2], env=env2, check=True)

    bytes1 = Path(pcap1).read_bytes()
    bytes2 = Path(pcap2).read_bytes()
    assert bytes1 == bytes2, "PCAPNG files generated under different PYTHONHASHSEED differ!"


def test_9_untrusted_l4_validation_rrc_proto_and_tcp_ack(tmp_path):
    """Test 9: Verify untrusted L4 validation, RRC channel requirement, unknown proto rejection, and TCP ACK in reverse direction."""
    pcap = str(tmp_path / "test_9.pcapng")
    writer = PcapNGWriter(pcap)

    # 1. Untrusted L4 validation (kills O3): non-127.0.0.x IPs must be discarded
    ev_o3_1 = {
        "run_id": "r9", "ts_sim_ms": 1, "src": "AMF", "dst": "AUSF", "iface": "SBI", "proto": "http",
        "name": "BadIP1", "raw_hex": "00", "kind": "msg",
        "l4": {"src": "10.0.0.1:80", "dst": "127.0.0.6:80"}
    }
    assert writer.write_event(ev_o3_1) == 0

    ev_o3_2 = {
        "run_id": "r9", "ts_sim_ms": 2, "src": "AMF", "dst": "AUSF", "iface": "SBI", "proto": "http",
        "name": "BadIP2", "raw_hex": "00", "kind": "msg",
        "l4": {"src": "192.168.1.1:80", "dst": "127.0.0.6:80"}
    }
    assert writer.write_event(ev_o3_2) == 0

    # 2. Untrusted L4 invalid port/format must be discarded, not fall back to name resolution (kills O4)
    ev_o4_1 = {
        "run_id": "r9", "ts_sim_ms": 3, "src": "AMF", "dst": "AUSF", "iface": "SBI", "proto": "http",
        "name": "BadPort", "raw_hex": "00", "kind": "msg",
        "l4": {"src": "127.0.0.5:0", "dst": "127.0.0.6:80"}
    }
    assert writer.write_event(ev_o4_1) == 0

    ev_o4_2 = {
        "run_id": "r9", "ts_sim_ms": 4, "src": "AMF", "dst": "AUSF", "iface": "SBI", "proto": "http",
        "name": "BadOctet", "raw_hex": "00", "kind": "msg",
        "l4": {"src": "127.0.0.300:80", "dst": "127.0.0.6:80"}
    }
    assert writer.write_event(ev_o4_2) == 0

    ev_o4_3 = {
        "run_id": "r9", "ts_sim_ms": 5, "src": "AMF", "dst": "AUSF", "iface": "SBI", "proto": "http",
        "name": "NotAnIP", "raw_hex": "00", "kind": "msg",
        "l4": {"src": "garbage_endpoint", "dst": "127.0.0.6:80"}
    }
    assert writer.write_event(ev_o4_3) == 0

    # 3. RRC without channel must be discarded (kills O7)
    ev_o7_1 = {
        "run_id": "r9", "ts_sim_ms": 6, "src": "gNB#1", "dst": "UE#1", "iface": "Uu", "proto": "nr-rrc",
        "name": "RRCNoChannel", "raw_hex": "4b6604", "kind": "msg"
    }
    assert writer.write_event(ev_o7_1) == 0

    ev_o7_2 = {
        "run_id": "r9", "ts_sim_ms": 7, "src": "eNB#1", "dst": "UE#1", "iface": "Uu", "proto": "lte-rrc",
        "channel": "", "name": "RRCBlankChannel", "raw_hex": "2802", "kind": "msg"
    }
    assert writer.write_event(ev_o7_2) == 0

    # 4. Unrecognized protocol must be discarded (kills O8)
    ev_o8 = {
        "run_id": "r9", "ts_sim_ms": 8, "src": "gNB#1", "dst": "UE#1", "iface": "Uu", "proto": "unknown_proto_xyz",
        "name": "UnknownProto", "raw_hex": "001122", "kind": "msg"
    }
    assert writer.write_event(ev_o8) == 0

    # 5. TCP ack tracking in reverse direction for request-response (kills O6)
    req_body = b'{"hello":"world"}'
    req_payload = (
        b"POST /service HTTP/1.1\r\nHost: ausf\r\nContent-Type: application/json\r\nContent-Length: "
        + str(len(req_body)).encode()
        + b"\r\n\r\n"
        + req_body
    )
    resp_body = b'{"status":"ok"}'
    resp_payload = (
        b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: "
        + str(len(resp_body)).encode()
        + b"\r\n\r\n"
        + resp_body
    )

    ev_req = {
        "run_id": "r9", "ts_sim_ms": 10, "src": "AMF", "dst": "AUSF", "iface": "SBI", "proto": "http",
        "name": "SBI Req", "raw_hex": req_payload.hex(), "kind": "msg"
    }
    ev_resp = {
        "run_id": "r9", "ts_sim_ms": 20, "src": "AUSF", "dst": "AMF", "iface": "SBI", "proto": "http",
        "name": "SBI Resp", "raw_hex": resp_payload.hex(), "kind": "msg"
    }
    assert writer.write_event(ev_req) == 1
    assert writer.write_event(ev_resp) == 1

    # 6. PHY event vs normal MAC event with "Preamble" in name (verifies Review 15 §4.3 & P71)
    ev_mac = {
        "run_id": "r9", "ts_sim_ms": 30, "src": "gNB#1", "dst": "UE#1", "iface": "Uu", "proto": "mac-nr",
        "name": "Msg2 RAR cho Preamble 23", "raw_hex": (bytes([0x57]) + bytes.fromhex("00800a1b2c4601")).hex(),
        "kind": "msg"
    }
    assert writer.write_event(ev_mac) == 1

    ev_phy = {
        "run_id": "r9", "ts_sim_ms": 40, "src": "UE#1", "dst": "Air", "iface": "Uu", "proto": "nr-rrc",
        "channel": "nr-rrc.ul.ccch", "name": "Any Event", "raw_hex": "00", "kind": "phy"
    }
    assert writer.write_event(ev_phy) == 0

    writer.close()

    # Now verify TCP Ack in PCAP via raw parsing of EPBs in file
    expected_ack = 100 + len(req_payload)
    data = Path(pcap).read_bytes()
    idx = 0
    epb_packets = []
    while idx < len(data):
        blk_type, blk_len = struct.unpack_from("<II", data, idx)
        if blk_type == 6:  # Enhanced Packet Block
            caplen = struct.unpack_from("<I", data, idx + 20)[0]
            pkt_bytes = data[idx + 28 : idx + 28 + caplen]
            epb_packets.append(pkt_bytes)
        idx += blk_len

    assert len(epb_packets) == 3, f"Expected 3 packets (req, resp, mac), got {len(epb_packets)}"
    resp_pkt = epb_packets[1]
    # Ethernet (14) + IPv4 (20) -> TCP header starts at offset 34
    tcp_hdr = resp_pkt[34:54]
    resp_sport, resp_dport, resp_seq, resp_ack = struct.unpack("!HHII", tcp_hdr[:12])
    assert resp_sport == 80, f"Expected resp_sport == 80, got {resp_sport}"
    assert resp_ack == expected_ack, f"TCP ACK mismatch: expected {expected_ack}, got {resp_ack}"
    assert resp_ack != 1, "TCP ACK did not track reverse flow (was 1)!"

    # Also verify with tshark if available
    if os.path.exists(TSHARK):
        res = subprocess.run(
            [TSHARK, "-r", pcap, "-Y", "frame.number == 2", "-T", "fields", "-e", "tcp.ack_raw", "-e", "tcp.stream", "-e", "tcp.srcport"],
            capture_output=True, text=True, check=True
        )
        fields = res.stdout.strip().split("\t")
        assert int(fields[0]) == expected_ack
        assert fields[1] == "0", f"Expected stream 0, got {fields[1]}"
        assert int(fields[2]) == 80


def test_10_ambiguous_mac_protocol_discarded_with_warning(tmp_path, caplog):
    """Test 10: Event with proto='mac' without RAT (LTE or NR) is discarded with 0 frames written and warning logged (kills N14)."""
    pcap = str(tmp_path / "mac_ambiguous.pcapng")
    writer = PcapNGWriter(pcap)
    ev_mac = {
        "run_id": "r-mac-ambig",
        "ts_sim_ms": 10,
        "src": "gNB#1",
        "dst": "UE#1",
        "iface": "Uu",
        "proto": "mac",
        "name": "Msg2 RAR",
        "raw_hex": "5700800a1b2c4601",
        "kind": "msg",
    }
    with caplog.at_level(logging.WARNING):
        count = writer.write_event(ev_mac)
    writer.close()
    assert count == 0, f"Expected 0 frames for ambiguous proto='mac', got {count}"
    assert any("Ambiguous MAC protocol" in record.message for record in caplog.records), (
        "Expected warning logged for ambiguous proto='mac'"
    )


