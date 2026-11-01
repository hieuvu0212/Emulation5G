"""Tests for Task T0.3a: Central Collector, PCAPNG Export, and 6 Tshark Criteria."""

import json
import os
import socket
import struct
import subprocess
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

        # 1. Send 2 MiB oversized line without newline, then newline
        s.sendall(b"X" * (2 * 1024 * 1024) + b"\n")
        time.sleep(0.1)

        # 2. Send corrupted non-JSON line
        s.sendall(b"THIS_IS_NOT_A_VALID_JSON_OBJECT\n")
        time.sleep(0.05)

        # 3. Send odd-length hex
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
        time.sleep(0.05)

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
        time.sleep(0.2)
        s.close()

        # Collector should have discarded the 3 bad inputs and accepted the 1 valid event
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

    try:
        client = TraceClient(host="127.0.0.100", port=port)
        client.start()

        # 1. NR RRC MIB
        client.emit({
            "run_id": "test4", "ts_sim_ms": 0, "src": "gNB#1", "dst": "UE#1",
            "iface": "Uu", "proto": "nr-rrc", "channel": "nr-rrc.bcch.bch",
            "name": "NR MIB", "raw_hex": msgs['NR MIB']['hex'], "kind": "msg"
        })

        # 2. NR RRC SIB1
        client.emit({
            "run_id": "test4", "ts_sim_ms": 10, "src": "gNB#1", "dst": "UE#1",
            "iface": "Uu", "proto": "nr-rrc", "channel": "nr-rrc.bcch.dl.sch",
            "name": "NR SIB1", "raw_hex": msgs['NR SIB1']['hex'], "kind": "msg"
        })

        # 3. NR RRCSetupRequest (UL-CCCH)
        client.emit({
            "run_id": "test4", "ts_sim_ms": 20, "src": "UE#1", "dst": "gNB#1",
            "iface": "Uu", "proto": "nr-rrc", "channel": "nr-rrc.ul.ccch",
            "name": "NR RRCSetupRequest", "raw_hex": msgs['NR RRCSetupRequest']['hex'], "kind": "msg"
        })

        # 4. NR UECapabilityInformation (UL-DCCH)
        client.emit({
            "run_id": "test4", "ts_sim_ms": 30, "src": "UE#1", "dst": "gNB#1",
            "iface": "Uu", "proto": "nr-rrc", "channel": "nr-rrc.ul.dcch",
            "name": "NR UECapabilityInformation", "raw_hex": msgs['NR UECapabilityInformation']['hex'], "kind": "msg"
        })

        # 5. 5GS Registration Request (Standalone NAS)
        client.emit({
            "run_id": "test4", "ts_sim_ms": 40, "src": "UE#1", "dst": "AMF",
            "iface": "N1", "proto": "nas-5gs", "channel": None,
            "name": "5GS Registration Request", "raw_hex": msgs['5GS Registration Request']['hex'], "kind": "msg"
        })

        # 6. NGAP InitialUEMessage (SCTP PPID 60)
        client.emit({
            "run_id": "test4", "ts_sim_ms": 50, "src": "gNB#1", "dst": "AMF",
            "iface": "N2", "proto": "ngap", "channel": None,
            "name": "NGAP InitialUEMessage", "raw_hex": msgs['NGAP InitialUEMessage']['hex'],
            "kind": "msg", "l4": {"ppid": 60}
        })

        # 7. LTE SIB2 (LTE RRC Exported PDU)
        client.emit({
            "run_id": "test4", "ts_sim_ms": 60, "src": "eNB#1", "dst": "UE#1",
            "iface": "Uu", "proto": "lte-rrc", "channel": "lte-rrc.bcch.dl.sch",
            "name": "LTE SIB2", "raw_hex": msgs['LTE SIB2']['hex'], "kind": "msg"
        })

        # 8. S1AP InitialContextSetupRequest (SCTP PPID 18)
        client.emit({
            "run_id": "test4", "ts_sim_ms": 70, "src": "MME", "dst": "eNB#1",
            "iface": "S1-MME", "proto": "s1ap", "channel": None,
            "name": "S1AP InitialContextSetupRequest", "raw_hex": msgs['S1AP InitialContextSetupRequest']['hex'],
            "kind": "msg", "l4": {"ppid": 18}
        })

        # 9. PFCP Association Setup Request (UDP 8805)
        pfcp_raw = pfcp_assoc_setup_req([127, 0, 0, 4]).hex()
        client.emit({
            "run_id": "test4", "ts_sim_ms": 80, "src": "SMF", "dst": "UPF",
            "iface": "N4", "proto": "pfcp", "channel": None,
            "name": "PFCP Association Setup Request", "raw_hex": pfcp_raw, "kind": "msg"
        })

        # 10. GTP-U with ICMP (UDP 2152)
        gtpu_raw = gtpu_gpdu(1, 1, True, icmp_echo([10, 45, 0, 2], [8, 8, 8, 8])).hex()
        client.emit({
            "run_id": "test4", "ts_sim_ms": 90, "src": "gNB#1", "dst": "UPF",
            "iface": "N3", "proto": "gtpu", "channel": None,
            "name": "GTP-U Ping Echo", "raw_hex": gtpu_raw, "kind": "msg"
        })

        # 11. SBI HTTP/1.1 JSON (TCP 80)
        sbi_body = b'{"supiOrSuci":"suci-0-001-01-0-0-0-0000000001","servingNetworkName":"5G:mnc001.mcc001.3gppnetwork.org"}'
        sbi_http = (
            b"POST /nausf-auth/v1/ue-authentications HTTP/1.1\r\n"
            b"Host: 127.0.0.8\r\n"
            b"Content-Type: application/json\r\n"
            b"Content-Length: " + str(len(sbi_body)).encode() + b"\r\n\r\n" + sbi_body
        )
        client.emit({
            "run_id": "test4", "ts_sim_ms": 100, "src": "AMF", "dst": "AUSF",
            "iface": "SBI", "proto": "http", "channel": None,
            "name": "Nausf_UEAuthentication Request", "raw_hex": sbi_http.hex(), "kind": "msg"
        })

        # 12. MAC-NR RAR (UDP framing mac_nr_udp)
        rar_nr_raw = (bytes([0x57]) + bytes.fromhex("00800a1b2c4601")).hex()
        client.emit({
            "run_id": "test4", "ts_sim_ms": 110, "src": "gNB#1", "dst": "UE#1",
            "iface": "Uu", "proto": "mac-nr", "channel": None,
            "name": "MAC-NR RAR", "raw_hex": rar_nr_raw, "kind": "msg"
        })

        # 13. MAC-LTE RAR (UDP framing mac_lte_udp)
        rar_lte_raw = (bytes([0x40 | 23]) + bytes.fromhex("00a0123446ab")).hex()
        client.emit({
            "run_id": "test4", "ts_sim_ms": 120, "src": "eNB#1", "dst": "UE#1",
            "iface": "Uu", "proto": "mac-lte", "channel": None,
            "name": "MAC-LTE RAR", "raw_hex": rar_lte_raw, "kind": "msg"
        })

        # 14. NAS sau SMC (2 frames: ciphered frame + plaintext with comment 'plaintext')
        client.emit({
            "run_id": "test4", "ts_sim_ms": 130, "src": "UE#1", "dst": "AMF",
            "iface": "N1", "proto": "nas-5gs", "channel": None,
            "name": "Registration Complete (SMC Secured)",
            "raw_hex": "7e02deadbeefcafe",  # Ciphered bytes on wire
            "plain_hex": "7e0043000000",   # Plaintext
            "kind": "msg"
        })

        # 15. Msg1 PRACH Preamble (kind='phy', should be SKIPPED)
        client.emit({
            "run_id": "test4", "ts_sim_ms": 140, "src": "UE#1", "dst": "Air",
            "iface": "Uu", "proto": "nr-rrc", "channel": None,
            "name": "PRACH Msg1", "raw_hex": "00", "kind": "phy"
        })

        time.sleep(0.5)
        client.close()
    finally:
        collector.stop()

    # Total PCAPNG frames expected: 13 + 2 (from SMC) = 15 frames!
    # (Msg1 skipped)

    # Criteria 1: 0 Malformed packets
    res_mal = subprocess.run([TSHARK, *HEURISTIC_FLAGS, "-r", pcap_path, "-Y", "_ws.malformed"], capture_output=True, text=True)
    assert res_mal.returncode == 0
    mal_lines = [l for l in res_mal.stdout.strip().splitlines() if l.strip()]
    assert len(mal_lines) == 0, f"Malformed packets found: {mal_lines}"

    # Criteria 2: 0 Warnings (expert severity >= warning)
    res_exp = subprocess.run([TSHARK, *HEURISTIC_FLAGS, "-r", pcap_path, "-Y", "_ws.expert.severity >= 6291456"], capture_output=True, text=True)
    assert res_exp.returncode == 0
    exp_lines = [l for l in res_exp.stdout.strip().splitlines() if l.strip()]
    assert len(exp_lines) == 0, f"Expert warnings found: {exp_lines}"

    # Criteria 3: 0 Raw data fallback
    res_data = subprocess.run([TSHARK, *HEURISTIC_FLAGS, "-r", pcap_path, "-Y", "data && !gtp && !icmp && !http"], capture_output=True, text=True)
    assert res_data.returncode == 0
    data_lines = [l for l in res_data.stdout.strip().splitlines() if l.strip()]
    assert len(data_lines) == 0, f"Packets dropped to data: {data_lines}"

    # Criteria 6: SCTP Checksum status == 0 yields 0 lines
    res_sctp = subprocess.run(
        [TSHARK, *HEURISTIC_FLAGS, "-o", "sctp.checksum:CRC-32c", "-r", pcap_path, "-Y", "sctp.checksum.status == 0"],
        capture_output=True, text=True
    )
    assert res_sctp.returncode == 0
    sctp_bad_lines = [l for l in res_sctp.stdout.strip().splitlines() if l.strip()]
    assert len(sctp_bad_lines) == 0, f"Bad SCTP CRC32c checksum detected: {sctp_bad_lines}"

    # Criteria 4 & 5: Check frame protocols and no exported_pdu unparsed
    res_frames = subprocess.run(
        [TSHARK, *HEURISTIC_FLAGS, "-r", pcap_path, "-T", "fields", "-e", "frame.number", "-e", "frame.protocols", "-e", "_ws.col.Info"],
        capture_output=True, text=True
    )
    assert res_frames.returncode == 0
    frame_lines = [l for l in res_frames.stdout.strip().splitlines() if l.strip()]
    assert len(frame_lines) == 15, f"Expected 15 frames in PCAPNG, got {len(frame_lines)}"

    for line in frame_lines:
        parts = line.split("\t")
        fn = int(parts[0])
        proto = parts[1] if len(parts) > 1 else ""
        assert proto != "exported_pdu", f"Frame {fn} failed to dissect beyond exported_pdu"


def test_5_adversarial_crc_break_and_heuristic_break_and_reconnection(tmp_path):
    """Test 5: Adversarial break checks (CRC corruption, missing heuristic) and NF reconnection."""
    assert os.path.exists(TSHARK), f"tshark not found at {TSHARK}"

    # 1. Part A: Corrupted SCTP CRC32c bit is caught by Condition 6
    bad_pcap = str(tmp_path / "bad_crc.pcapng")
    w = PcapNGWriter(bad_pcap)
    # SCTP with flipped CRC bit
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

    # 2. Part B: Missing heuristic flag causes RAR to drop to data and caught by Condition 3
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

    # 3. Part C: NF Reconnection when collector stops and restarts (P27 & P28 behavior)
    clock_port = get_free_port()
    srv1 = SimClockServer(host="127.0.0.100", port=clock_port)
    srv1.start()
    time.sleep(0.1)

    lc = LocalClock(timeout_s=0.5)
    cl = SimClockClient(host="127.0.0.100", port=clock_port, local_clock=lc)
    cl.start()
    time.sleep(0.1)
    assert not lc.is_fallback_mode()

    # Kill server -> NF switches to fallback
    srv1.stop()
    time.sleep(0.7)
    assert lc.is_fallback_mode(), "NF failed to enter fallback mode when server stopped!"

    # Restart server on same port -> NF reconnects and exits fallback
    srv2 = SimClockServer(host="127.0.0.100", port=clock_port)
    srv2.start()
    time.sleep(1.0)

    assert not lc.is_fallback_mode(), "NF failed to exit fallback mode after server reconnected!"
    cl.close()
    srv2.stop()
