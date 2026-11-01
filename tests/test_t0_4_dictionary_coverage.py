"""Tests for Task T0.4: Vietnamese explanation dictionary and coverage verification."""

import os
import re
import pytest

from emu5g.dictionary.lookup import (
    MessageNotFoundError,
    SchemaValidationError,
    load_dictionary_4g,
    load_dictionary_5g,
    lookup,
    lookup_4g,
    lookup_5g,
)

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
COVERAGE_FILE = os.path.join(ROOT_DIR, "COVERAGE.md")


def parse_coverage_file():
    """Dynamically parse COVERAGE.md markdown tables without hardcoding message lists."""
    assert os.path.exists(COVERAGE_FILE), f"COVERAGE.md not found at {COVERAGE_FILE}"
    with open(COVERAGE_FILE, "r", encoding="utf-8") as f:
        content = f.read()

    sec_5g_header = "## 1. Danh mục Bản tin 5G SA Đầy đủ"
    sec_4g_header = "## 2. Danh mục Bản tin 4G LTE"

    idx_5g = content.find(sec_5g_header)
    idx_4g = content.find(sec_4g_header, idx_5g)
    assert idx_5g != -1, "5G section header missing in COVERAGE.md"
    assert idx_4g != -1, "4G section header missing in COVERAGE.md"

    text_5g = content[idx_5g:idx_4g]
    text_4g = content[idx_4g:]

    def extract_rows(table_text):
        rows = []
        for line in table_text.splitlines():
            line_s = line.strip()
            if line_s.startswith("|"):
                parts = [p.strip() for p in line_s.split("|")[1:-1]]
                if len(parts) >= 6 and parts[0].isdigit():
                    rows.append({
                        "stt": int(parts[0]),
                        "ten": parts[1],
                        "giao_dien": parts[2],
                        "giao_thuc": parts[3],
                        "dissector": parts[4],
                        "ts": parts[5],
                    })
        return rows

    rows_5g = extract_rows(text_5g)
    rows_4g = extract_rows(text_4g)
    return rows_5g, rows_4g


def test_1_coverage_all_messages_exist():
    """Test 1: 100% of messages in COVERAGE.md exist in dictionary (lookup by STT and name)."""
    rows_5g, rows_4g = parse_coverage_file()

    assert len(rows_5g) == 154, f"Expected 154 5G messages in COVERAGE.md, got {len(rows_5g)}"
    assert len(rows_4g) == 131, f"Expected 131 4G messages in COVERAGE.md, got {len(rows_4g)}"
    assert len(rows_5g) + len(rows_4g) == 285

    # Check 5G messages
    for r in rows_5g:
        stt = r["stt"]
        name = r["ten"]

        entry_by_stt = lookup_5g(stt)
        assert entry_by_stt is not None, f"5G STT {stt} not found"
        assert entry_by_stt["stt"] == stt
        assert entry_by_stt["ten"] == name

        entry_by_name = lookup_5g(name)
        assert entry_by_name is not None, f"5G Name '{name}' not found"
        assert entry_by_name["ten"] == name

        # General lookup
        assert lookup(stt, rat="5g")["stt"] == stt
        assert lookup(name, rat="5g")["ten"] == name

    # Check 4G messages
    for r in rows_4g:
        stt = r["stt"]
        name = r["ten"]

        entry_by_stt = lookup_4g(stt)
        assert entry_by_stt is not None, f"4G STT {stt} not found"
        assert entry_by_stt["stt"] == stt
        assert entry_by_stt["ten"] == name

        entry_by_name = lookup_4g(name)
        assert entry_by_name is not None, f"4G Name '{name}' not found"
        assert entry_by_name["ten"] == name

        # General lookup
        assert lookup(stt, rat="4g")["stt"] == stt
        assert lookup(name, rat="4g")["ten"] == name

    # Error handling verification
    with pytest.raises(MessageNotFoundError):
        lookup_5g(99999)
    with pytest.raises(MessageNotFoundError):
        lookup_4g(99999)
    with pytest.raises(MessageNotFoundError):
        lookup("NonExistentMessageName_XYZ")


def test_2_mandatory_ies_quality_and_format(capsys):
    """Test 2: >= 90% of mandatory IEs have valid Vietnamese explanations and TS format."""
    d5 = load_dictionary_5g()
    d4 = load_dictionary_4g()

    ts_pattern = re.compile(r"^TS \d{2}\.\d{3} §\s*[\d.]+")

    total_evaluated = 0
    valid_count = 0
    can_kiem_count = 0

    all_entries = d5.all_entries() + d4.all_entries()
    assert len(all_entries) == 285

    for entry in all_entries:
        ies = entry.get("ie_bat_buoc", [])
        assert len(ies) >= 1, f"Entry {entry.get('stt')} ({entry.get('ten')}) has no IEs"

        for ie in ies:
            if ie.get("can_kiem"):
                can_kiem_count += 1
                continue

            total_evaluated += 1
            # Must have non-empty Vietnamese explanation
            assert isinstance(ie.get("giai_thich"), str) and len(ie["giai_thich"].strip()) > 0
            # Must have non-empty name
            assert isinstance(ie.get("ten"), str) and len(ie["ten"].strip()) > 0

            # Must match standard TS section reference
            ts_str = ie.get("ts", "")
            if ts_pattern.match(ts_str):
                valid_count += 1

    assert total_evaluated > 0, "No evaluated mandatory IEs found"
    ratio = (valid_count / total_evaluated) * 100.0

    # Print exact ratio to stdout as required by specification
    msg = (
        f"\n[T0.4] Mandatory IEs: {valid_count}/{total_evaluated} valid TS format "
        f"({ratio:.2f}%), can_kiem={can_kiem_count}"
    )
    print(msg)

    assert ratio >= 90.0, f"Mandatory IE coverage ratio {ratio:.2f}% < 90.0%"


def test_3_ts_references_match_coverage_and_r3_4():
    """Test 3: Message TS references match COVERAGE.md and verify R3-4 fixes."""
    rows_5g, rows_4g = parse_coverage_file()
    all_rows = rows_5g + rows_4g

    for r in all_rows:
        stt = r["stt"]
        entry = lookup(stt)
        # Entry TS citation must match COVERAGE.md TS column
        assert entry["ts"] == r["ts"], f"STT {stt} TS '{entry['ts']}' does not match COVERAGE '{r['ts']}'"

    # Specific verification of R3-4 fixes (TS 38.413 section corrections)
    e46 = lookup(46)
    assert "§9.2.13.1" in e46["ts"] and "§9.2.14.1" not in e46["ts"], (
        f"R3-4 failed on STT 46: {e46['ts']}"
    )

    e91 = lookup(91)
    assert "§9.2.2.4" in e91["ts"] and "§9.2.4.1" not in e91["ts"], (
        f"R3-4 failed on STT 91: {e91['ts']}"
    )

    e92 = lookup(92)
    assert "§9.2.2.5" in e92["ts"] and "§9.2.4.2" not in e92["ts"], (
        f"R3-4 failed on STT 92: {e92['ts']}"
    )

    e94 = lookup(94)
    assert "§9.2.2.6" in e94["ts"] and "§9.2.4.3" not in e94["ts"], (
        f"R3-4 failed on STT 94: {e94['ts']}"
    )


def test_4_explanations_uniqueness_and_quality():
    """Test 4: All 285 message explanations are unique, >= 60 chars, and no template boilerplate."""
    d5 = load_dictionary_5g()
    d4 = load_dictionary_4g()
    all_entries = d5.all_entries() + d4.all_entries()
    assert len(all_entries) == 285

    seen_explanations = set()
    forbidden_phrase = "nhằm phục vụ các thủ tục"

    for entry in all_entries:
        stt = entry["stt"]
        gt = entry.get("giai_thich", "").strip()
        assert len(gt) >= 60, f"STT {stt} giai_thich too short ({len(gt)} < 60)"
        assert forbidden_phrase not in gt, f"STT {stt} contains boilerplate phrase '{forbidden_phrase}'"
        assert gt not in seen_explanations, f"STT {stt} has duplicate explanation!"
        seen_explanations.add(gt)

    assert len(seen_explanations) == 285


def test_5_rat_isolation_and_no_cross_rat_citations():
    """Test 5: 4G messages must not cite TS 38.x/24.501; 5G must not cite TS 36.x/24.301."""
    d5 = load_dictionary_5g()
    d4 = load_dictionary_4g()

    # 4G checks
    for entry in d4.all_entries():
        stt = entry["stt"]
        msg_ts = entry.get("ts", "")
        assert not msg_ts.startswith("TS 38."), f"4G STT {stt} message cites TS 38: {msg_ts}"
        assert not msg_ts.startswith("TS 24.501"), f"4G STT {stt} message cites TS 24.501: {msg_ts}"

        for ie in entry.get("ie_bat_buoc", []):
            ie_ts = ie.get("ts", "")
            assert not ie_ts.startswith("TS 38."), f"4G STT {stt} IE '{ie.get('ten')}' cites TS 38: {ie_ts}"
            assert not ie_ts.startswith("TS 24.501"), f"4G STT {stt} IE '{ie.get('ten')}' cites TS 24.501: {ie_ts}"

    # 5G checks
    for entry in d5.all_entries():
        stt = entry["stt"]
        msg_ts = entry.get("ts", "")
        if stt != 154:  # 154 is EPS Fallback inter-system handover
            assert not msg_ts.startswith("TS 36."), f"5G STT {stt} message cites TS 36: {msg_ts}"
            assert not msg_ts.startswith("TS 24.301"), f"5G STT {stt} message cites TS 24.301: {msg_ts}"

        for ie in entry.get("ie_bat_buoc", []):
            ie_ts = ie.get("ts", "")
            assert not ie_ts.startswith("TS 36."), f"5G STT {stt} IE '{ie.get('ten')}' cites TS 36: {ie_ts}"
            assert not ie_ts.startswith("TS 24.301"), f"5G STT {stt} IE '{ie.get('ten')}' cites TS 24.301: {ie_ts}"


def test_6_can_kiem_bound_and_handpicked_pairs(capsys):
    """Test 6: can_kiem <= 10% and 10 handpicked standard-verified IE pairs are present."""
    d5 = load_dictionary_5g()
    d4 = load_dictionary_4g()
    all_entries = d5.all_entries() + d4.all_entries()

    total_ies = 0
    can_kiem_count = 0

    for entry in all_entries:
        for ie in entry.get("ie_bat_buoc", []):
            total_ies += 1
            if ie.get("can_kiem"):
                can_kiem_count += 1

    ratio = (can_kiem_count / total_ies) * 100.0
    print(f"\n[T0.4 Review 14] Total IEs: {total_ies}, can_kiem: {can_kiem_count} ({ratio:.2f}%)")
    assert ratio <= 10.0, f"can_kiem ratio {ratio:.2f}% exceeds 10.0% limit"

    handpicked_pairs = [
        (23, "RAN UE NGAP ID"),
        (132, "PDU Session Resource Admitted List"),
        (30, "ABBA"),
        (158, "dl-Bandwidth"),
        (104, "Cause"),
        (176, "eNB UE S1AP ID"),
        (174, "EPS attach type"),
        (102, "resumeIdentity"),
        (65, "Cause"),
        (159, "cellAccessRelatedInfo"),
    ]

    for stt, target_ie_name in handpicked_pairs:
        entry = lookup(stt)
        found_names = [ie["ten"] for ie in entry.get("ie_bat_buoc", [])]
        assert target_ie_name in found_names, (
            f"Handpicked pair ({stt}, '{target_ie_name}') not found in STT {stt} ({entry.get('ten')})! "
            f"Present IEs: {found_names}"
        )

