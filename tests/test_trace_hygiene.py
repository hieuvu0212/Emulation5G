"""Trace hygiene verification on real-stack PCAPNG captures.

Verifies:
- Zero malformed packets (_ws.malformed == 0)
- Zero bad SCTP CRC32c checksums (sctp.checksum.status == 0)
- No consecutive duplicate frames (same protocols and raw packet payload)
- All timestamps derived from virtual clock (frame.time_relative < 60.0s, no wall-clock epoch jumps)
- Presence of GTPv2-C Delete Bearer Request (type 99) in VoLTE teardown
- True peer IP on X2AP in T7.4 (127.0.0.30, never hardcoded 127.0.0.2)
- AmfPduController requires a virtual clock for timestamps
"""

import os
import struct
import subprocess
from pathlib import Path
from typing import List, Tuple

import pytest

from emu5g.amf.pdu import AmfPduController
from tests.test_t7_4_real_stack import test_1_x2_handover_real_sockets as _run_t7_4_x2
from tests.test_t7_5_real_stack import test_volte_ims_service_and_dedicated_bearer_real_sockets as _run_t7_5_volte
from tests.test_t8_1_real_stack import test_t8_1_5g_vonr_and_qos_flow_5qi1_real_sockets as _run_t8_1_vonr
from tests.test_t8_2_real_stack import test_t8_2_eps_fallback_handover_real_sockets as _run_t8_2_ho

TSHARK = r"D:\Tools\Wireshark\tshark.exe"


def _read_epb_packets(pcap_path: str) -> List[bytes]:
    """Parse Enhanced Packet Blocks (type 0x00000006) from a PCAPNG file."""
    data = Path(pcap_path).read_bytes()
    packets: List[bytes] = []
    pos = 0
    while pos + 12 <= len(data):
        blk_type, blk_len = struct.unpack("<II", data[pos : pos + 8])
        if blk_len < 12 or pos + blk_len > len(data):
            break
        if blk_type == 0x00000006 and blk_len >= 32:
            cap_len = struct.unpack("<I", data[pos + 20 : pos + 24])[0]
            pkt_start = pos + 28
            packets.append(data[pkt_start : pkt_start + cap_len])
        pos += blk_len
    return packets


def _tshark_fields(pcap_path: str, fields: List[str], display_filter: str = "") -> List[List[str]]:
    assert os.path.exists(TSHARK), f"tshark not found at {TSHARK}"
    cmd = [
        TSHARK,
        "-r",
        pcap_path,
        "-o",
        "nas-eps.null_decipher:FALSE",
        "-o",
        "sctp.checksum:crc32c",
        "--enable-heuristic",
        "mac_nr_udp",
        "--enable-heuristic",
        "mac_lte_udp",
    ]
    if display_filter:
        cmd += ["-Y", display_filter]
    cmd += ["-T", "fields"]
    for fld in fields:
        cmd += ["-e", fld]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    rows: List[List[str]] = []
    for line in res.stdout.splitlines():
        if line.strip():
            rows.append(line.split("\t"))
    return rows


def _assert_pcap_hygiene(pcap_path: str) -> None:
    malformed = _tshark_fields(pcap_path, ["frame.number"], "_ws.malformed")
    assert malformed == [], f"Malformed frames in {pcap_path}: {malformed}"

    bad_crc = _tshark_fields(pcap_path, ["frame.number"], "sctp.checksum.status == 0")
    assert bad_crc == [], f"Invalid SCTP CRC32c checksums in {pcap_path}: {bad_crc}"

    meta = _tshark_fields(pcap_path, ["frame.number", "frame.time_relative", "frame.protocols"])
    raw_pkts = _read_epb_packets(pcap_path)
    assert len(meta) == len(raw_pkts) and len(meta) > 0

    dups: List[Tuple[str, str, str]] = []
    for idx in range(len(meta)):
        fnum, rel_s, protos = meta[idx]
        rel = float(rel_s)
        assert rel < 60.0, f"Frame {fnum} has anomalous relative timestamp {rel}s (wall-clock fallback?)"
        if idx > 0:
            prev_fnum, _, prev_protos = meta[idx - 1]
            if protos == prev_protos and raw_pkts[idx] == raw_pkts[idx - 1]:
                dups.append((prev_fnum, fnum, protos))
    assert dups == [], f"Consecutive duplicate frames detected in {pcap_path}: {dups}"


def test_amf_pdu_controller_requires_clock() -> None:
    """AmfPduController must raise RuntimeError if no clock is available."""
    class _DummyN2:
        clock = None

    pdu = AmfPduController(n2_server=_DummyN2())
    with pytest.raises(RuntimeError):
        pdu._now_ms()


def test_trace_hygiene_t7_5_volte(tmp_path: Path) -> None:
    """Verify T7.5 pcap has no duplicates, valid virtual timestamps, and includes GTPv2 type 99."""
    _run_t7_5_volte(tmp_path)
    pcap_path = str(tmp_path / "volte_real_stack.pcapng")
    _assert_pcap_hygiene(pcap_path)

    f_del_req = _tshark_fields(pcap_path, ["frame.number"], "gtpv2.message_type == 99")
    assert len(f_del_req) >= 1, "GTPv2 Delete Bearer Request (type 99) missing from trace"


def test_trace_hygiene_t8_1_vonr(tmp_path: Path) -> None:
    """Verify T8.1 pcap has no UL N3 duplicates, single ICS Response, real P-CSCF DL IP, and valid timestamps."""
    _run_t8_1_vonr(tmp_path)
    pcap_path = str(tmp_path / "t8_1_vonr_real.pcapng")
    _assert_pcap_hygiene(pcap_path)

    ul_rows = _tshark_fields(
        pcap_path,
        ["frame.number", "ip.src", "gtp.teid", "sip.Call-ID", "sip.CSeq"],
        "gtp && sip",
    )
    seen_ul: set[Tuple[str, str, str]] = set()
    ul_count = 0
    for fnum, ip_src, teid, call_id, cseq in ul_rows:
        if ip_src.startswith("127.0.0.2,"):
            ul_count += 1
            key = (teid, call_id, cseq)
            assert key not in seen_ul, f"Duplicate UL GTP-U N3 SIP frame {fnum}: {key}"
            seen_ul.add(key)
    assert ul_count >= 5

    f_ics_rsp = _tshark_fields(
        pcap_path,
        ["frame.number"],
        "ngap.procedureCode == 14 && ngap.successfulOutcome_element",
    )
    assert len(f_ics_rsp) == 1, f"Expected exactly 1 InitialContextSetupResponse, got {f_ics_rsp}"

    dl_sip_rows = _tshark_fields(
        pcap_path,
        ["frame.number", "ip.dst"],
        "ip.src == 127.0.0.26 && sip",
    )
    assert len(dl_sip_rows) >= 6
    for fnum, ip_dst in dl_sip_rows:
        assert "127.0.0.11" not in ip_dst, f"Fake P-CSCF DL target 127.0.0.11 in frame {fnum}: {ip_dst}"


def test_trace_hygiene_t8_2_handover(tmp_path: Path) -> None:
    """Verify T8.2 handover pcap has single HandoverCommand, no duplicates, and valid virtual timestamps."""
    _run_t8_2_ho(tmp_path)
    pcap_path = str(tmp_path / "t8_2_fallback_handover_real.pcapng")
    _assert_pcap_hygiene(pcap_path)

    f_ho_cmd = _tshark_fields(
        pcap_path,
        ["frame.number"],
        "ngap.procedureCode == 12 && ngap.successfulOutcome_element",
    )
    assert len(f_ho_cmd) == 1, f"Expected exactly 1 NGAP HandoverCommand, got {f_ho_cmd}"


def test_trace_hygiene_t7_4_x2ap_real_peer_ip(tmp_path: Path) -> None:
    """Verify T7.4 X2 handover pcap uses real peer IP 127.0.0.30 and has no duplicates."""
    _run_t7_4_x2(tmp_path)
    pcap_path = str(tmp_path / "x2_handover_real.pcapng")
    _assert_pcap_hygiene(pcap_path)

    x2_ips = _tshark_fields(pcap_path, ["ip.src", "ip.dst"], "x2ap")
    assert len(x2_ips) > 0
    for src, dst in x2_ips:
        assert "127.0.0.2" not in (src, dst), f"Hardcoded 127.0.0.2 found in T7.4 X2AP: {src} -> {dst}"
        assert {src, dst} == {"127.0.0.20", "127.0.0.30"}, f"Unexpected X2AP endpoints: {src} -> {dst}"
