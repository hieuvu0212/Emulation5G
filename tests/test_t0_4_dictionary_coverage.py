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
from pycrate_asn1dir import RRCNR, RRCLTE, NGAP, S1AP, XnAP, X2AP

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
COVERAGE_FILE = os.path.join(ROOT_DIR, "COVERAGE.md")
TOC_DIR = os.path.join(ROOT_DIR, "data", "toc")
TABLES_DIR = os.path.join(ROOT_DIR, "data", "ie_tables")

NR = RRCNR.NR_RRC_Definitions
LTE = RRCLTE.EUTRA_RRC_Definitions

AP_PROTO = {
    "NGAP": (NGAP.NGAP_PDU_Contents, NGAP.NGAP_Constants),
    "S1AP": (S1AP.S1AP_PDU_Contents, S1AP.S1AP_Constants),
    "XnAP": (XnAP.XnAP_PDU_Contents, XnAP.XnAP_Constants),
    "X2AP": (X2AP.X2AP_PDU_Contents, X2AP.X2AP_Constants),
}
PMAP = {"mandatory": "M", "optional": "O", "conditional": "C"}


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def ap_id_names(const):
    out = {}
    for a in dir(const):
        if a.startswith("id_"):
            v = getattr(const, a)
            val = getattr(v, "_val", None)
            tr = getattr(v, "_typeref", None)
            if isinstance(val, int) and tr is not None and "ProtocolIE-ID" in str(tr.called):
                out[val] = a[3:]
    return out


def ap_ie_set(contents, name):
    for tok in re.findall(r"[A-Za-z0-9_-]+", name):
        base = tok.replace("-", "_")
        for cand in (
            tok + "IEs",
            tok + "_IEs",
            base + "IEs",
            base + "_IEs",
            tok.replace("eNB", "ENB") + "IEs",
            base.replace("eNB", "ENB") + "IEs",
        ):
            s = getattr(contents, cand, None)
            if s is not None and getattr(s, "_val", None) is not None:
                return cand, s._val.root
    return None, None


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


def types_for(mod, name):
    found = []
    for tok in re.findall(r'[A-Za-z][A-Za-z0-9-]+', name):
        base = tok.replace('-', '_')
        for cand in (base, base + '_IEs', base + '_r8_IEs', base + '_v8a0_IEs'):
            t = getattr(mod, cand, None)
            if t is not None and hasattr(t, '_cont') and hasattr(t, '_root_mand'):
                found.append((cand, t))
    return found


def resolve_rrc_presence(mod, msg_name, ie_name):
    """Resolve presence ('M' or 'O') of an RRC IE name or nested path in pycrate ASN.1."""
    effective_msg = "RRCConnectionReconfiguration" if msg_name == "Measurement Gap Pattern Configuration" else msg_name
    if "(" in ie_name:
        m = re.match(r'^[^(]+\(([^)]+)\)\.(.+)$', ie_name)
        if m:
            type_name, subpath = m.group(1), m.group(2)
            cur = getattr(mod, type_name, None)
            if cur is None:
                return None
            parts = subpath.split(".")
            for i, p in enumerate(parts):
                if not hasattr(cur, '_cont') or p not in cur._cont:
                    return None
                is_last = (i == len(parts) - 1)
                is_mand = hasattr(cur, '_root_mand') and p in cur._root_mand
                if is_last:
                    return ("M" if is_mand else "O")
                cur = cur._cont[p]
    elif "." in ie_name:
        parts = ie_name.split(".")
        ts = types_for(mod, effective_msg)
        for _, t in ts:
            cur = t
            valid = True
            for i, p in enumerate(parts):
                if not hasattr(cur, '_cont') or p not in cur._cont:
                    valid = False
                    break
                is_last = (i == len(parts) - 1)
                is_mand = hasattr(cur, '_root_mand') and p in cur._root_mand
                if is_last:
                    return ("M" if is_mand else "O")
                cur = cur._cont[p]
    else:
        ts = types_for(mod, effective_msg)
        allf, mand = set(), set()
        for _, t in ts:
            allf |= set(t._cont.keys())
            mand |= set(t._root_mand)
        if ie_name in mand:
            return "M"
        elif ie_name in allf:
            return "O"
    return None


def test_1_coverage_all_messages_exist():
    """Test 1: 100% of messages in COVERAGE.md exist in dictionary (lookup by STT and name)."""
    rows_5g, rows_4g = parse_coverage_file()

    assert len(rows_5g) == 154, f"Expected 154 5G messages in COVERAGE.md, got {len(rows_5g)}"
    assert len(rows_4g) == 131, f"Expected 131 4G messages in COVERAGE.md, got {len(rows_4g)}"
    assert len(rows_5g) + len(rows_4g) == 285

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

        assert lookup(stt, rat="5g")["stt"] == stt
        assert lookup(name, rat="5g")["ten"] == name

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

        assert lookup(stt, rat="4g")["stt"] == stt
        assert lookup(name, rat="4g")["ten"] == name

    with pytest.raises(MessageNotFoundError):
        lookup_5g(99999)
    with pytest.raises(MessageNotFoundError):
        lookup_4g(99999)
    with pytest.raises(MessageNotFoundError):
        lookup("NonExistentMessageName_XYZ")


def test_2_mandatory_ies_quality_and_format(capsys):
    """Test 2: >= 90% of mandatory IEs (presence == 'M') have valid Vietnamese explanations and TS format."""
    d5 = load_dictionary_5g()
    d4 = load_dictionary_4g()

    ts_pattern = re.compile(r"^TS \d{2}\.\d{3} §\s*[\d.]+")

    total_evaluated = 0
    valid_count = 0
    can_kiem_count = 0

    all_entries = d5.all_entries() + d4.all_entries()
    assert len(all_entries) == 285

    for entry in all_entries:
        ies = entry.get("ie", entry.get("ie_bat_buoc", []))
        assert len(ies) >= 1, f"Entry {entry.get('stt')} ({entry.get('ten')}) has no IEs"

        for ie in ies:
            if ie.get("can_kiem"):
                can_kiem_count += 1
                continue

            # Only evaluate mandatory IEs for the SPEC >= 90% metric
            if ie.get("presence") != "M":
                continue

            total_evaluated += 1
            assert isinstance(ie.get("giai_thich"), str) and len(ie["giai_thich"].strip()) > 0
            assert isinstance(ie.get("ten"), str) and len(ie["ten"].strip()) > 0

            ts_str = ie.get("ts", "")
            if ts_pattern.match(ts_str):
                valid_count += 1

    assert total_evaluated > 0, "No evaluated mandatory IEs found"
    ratio = (valid_count / total_evaluated) * 100.0

    msg = (
        f"\n[T0.4 Review 15] Mandatory IEs (presence==M): {valid_count}/{total_evaluated} valid TS format "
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
        assert entry["ts"] == r["ts"], f"STT {stt} TS '{entry['ts']}' does not match COVERAGE '{r['ts']}'"

    e46 = lookup(46)
    assert "§9.2.13.1" in e46["ts"] and "§9.2.14.1" not in e46["ts"], f"R3-4 failed on STT 46: {e46['ts']}"

    e91 = lookup(91)
    assert "§9.2.2.4" in e91["ts"] and "§9.2.4.1" not in e91["ts"], f"R3-4 failed on STT 91: {e91['ts']}"

    e92 = lookup(92)
    assert "§9.2.2.5" in e92["ts"] and "§9.2.4.2" not in e92["ts"], f"R3-4 failed on STT 92: {e92['ts']}"

    e94 = lookup(94)
    assert "§9.2.2.6" in e94["ts"] and "§9.2.4.3" not in e94["ts"], f"R3-4 failed on STT 94: {e94['ts']}"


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

    for entry in d4.all_entries():
        stt = entry["stt"]
        msg_ts = entry.get("ts", "")
        assert not msg_ts.startswith("TS 38."), f"4G STT {stt} message cites TS 38: {msg_ts}"
        assert not msg_ts.startswith("TS 24.501"), f"4G STT {stt} message cites TS 24.501: {msg_ts}"

        for ie in entry.get("ie", entry.get("ie_bat_buoc", [])):
            ie_ts = ie.get("ts", "")
            assert not ie_ts.startswith("TS 38."), f"4G STT {stt} IE '{ie.get('ten')}' cites TS 38: {ie_ts}"
            assert not ie_ts.startswith("TS 24.501"), f"4G STT {stt} IE '{ie.get('ten')}' cites TS 24.501: {ie_ts}"

    for entry in d5.all_entries():
        stt = entry["stt"]
        msg_ts = entry.get("ts", "")
        if stt != 154:  # 154 is EPS Fallback inter-system handover
            assert not msg_ts.startswith("TS 36."), f"5G STT {stt} message cites TS 36: {msg_ts}"
            assert not msg_ts.startswith("TS 24.301"), f"5G STT {stt} message cites TS 24.301: {msg_ts}"

        for ie in entry.get("ie", entry.get("ie_bat_buoc", [])):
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
        for ie in entry.get("ie", entry.get("ie_bat_buoc", [])):
            total_ies += 1
            if ie.get("can_kiem"):
                can_kiem_count += 1

    ratio = (can_kiem_count / total_ies) * 100.0
    print(f"\n[T0.4 Review 15] Total IEs: {total_ies}, can_kiem: {can_kiem_count} ({ratio:.2f}%)")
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
        found_names = [ie["ten"] for ie in entry.get("ie", entry.get("ie_bat_buoc", []))]
        assert target_ie_name in found_names, (
            f"Handpicked pair ({stt}, '{target_ie_name}') not found in STT {stt} ({entry.get('ten')})! "
            f"Present IEs: {found_names}"
        )


def test_7_rrc_pycrate_asn1_presence_match():
    """Test 7 (Review 15 §5.1, Review 16 §5.1): Every RRC IE strictly matches pycrate ASN.1 presence (0 deviation). No exemption."""
    d5 = load_dictionary_5g()
    d4 = load_dictionary_4g()

    discrepancies = []
    checked = 0

    for rat, d, mod, proto in (("5g", d5, NR, "NR RRC"), ("4g", d4, LTE, "LTE RRC")):
        for entry in d.all_entries():
            if entry.get("giao_thuc") != proto:
                continue
            for ie in entry.get("ie", []):
                checked += 1
                name = ie["ten"]
                pres = ie.get("presence")
                expected = resolve_rrc_presence(mod, entry["ten"], name)
                if expected is None:
                    discrepancies.append(f"[{rat}] STT {entry['stt']} ({entry['ten']}) field '{name}' not found in ASN.1")
                elif pres != expected:
                    discrepancies.append(
                        f"[{rat}] STT {entry['stt']} ({entry['ten']}) field '{name}' presence '{pres}' != expected '{expected}'"
                    )

    print(f"\n[T0.4 Review 16] Checked {checked} RRC IEs against pycrate ASN.1: {len(discrepancies)} discrepancies")
    assert len(discrepancies) == 0, f"Found RRC presence discrepancies:\n" + "\n".join(discrepancies)


def test_8_non_rrc_nguon_urls():
    """Test 8 (Review 15 §5.1): Every non-RRC 3GPP message has an accurate iTecSpec URL in nguon."""
    d5 = load_dictionary_5g()
    d4 = load_dictionary_4g()
    all_entries = d5.all_entries() + d4.all_entries()

    for entry in all_entries:
        proto = entry.get("giao_thuc", "")
        ts_msg = entry.get("ts", "")
        if proto not in ("NR RRC", "LTE RRC") and ts_msg.startswith("TS ") and "Phụ lục" not in ts_msg:
            nguon = entry.get("nguon")
            assert nguon is not None, f"STT {entry['stt']} ({entry['ten']}) missing 'nguon' field"
            assert nguon.startswith("https://itecspec.com/3gpp/"), f"STT {entry['stt']} invalid nguon URL: {nguon}"

            m = re.search(r'TS\s+(\d{2}\.\d{3})\s+§([\d.]+)', ts_msg)
            assert m is not None, f"STT {entry['stt']} TS reference '{ts_msg}' cannot be parsed for nguon check"
            spec, sec = m.group(1), m.group(2)
            expected_url = f"https://itecspec.com/3gpp/{spec}/s/{sec}"
            assert nguon == expected_url, (
                f"STT {entry['stt']} nguon '{nguon}' does not match expected '{expected_url}'"
            )


def test_9_review15_regression_samples():
    """Test 9: Verify all specific samples and corrections noted in Review 15 §4.2."""
    # 5g 47 Registration Accept: 5GS registration result is M; 5G-GUTI, TAI list are O
    e47 = lookup(47)
    ies47 = {ie["ten"]: ie for ie in e47["ie"]}
    assert ies47["5GS registration result"]["presence"] == "M"
    assert ies47["5G-GUTI"]["presence"] == "O"
    assert ies47["TAI list"]["presence"] == "O"

    # 5g 36 NAS Security Mode Complete: IMEISV is O
    e36 = lookup(36)
    ies36 = {ie["ten"]: ie for ie in e36["ie"]}
    assert ies36["IMEISV"]["presence"] == "O"

    # 4g 208 Modify Bearer Request: Bearer Contexts to be modified is C
    e208 = lookup(208)
    ies208 = {ie["ten"]: ie for ie in e208["ie"]}
    assert ies208["Bearer Contexts to be modified"]["presence"] == "C"

    # 5g 62 PFCP Association Setup Request: Recovery Time Stamp is TS 29.244 §8.2.65
    e62 = lookup(62)
    ies62 = {ie["ten"]: ie for ie in e62["ie"]}
    assert "§8.2.65" in ies62["Recovery Time Stamp"]["ts"]
    assert ies62["Recovery Time Stamp"]["presence"] == "M"

    # 5g 21 NGSetupResponse: AMF Name §9.3.3.21, PLMN Support List M
    e21 = lookup(21)
    ies21 = {ie["ten"]: ie for ie in e21["ie"]}
    assert "§9.3.3.21" in ies21["AMF Name"]["ts"]
    assert ies21["AMF Name"]["presence"] == "M"
    assert "PLMN Support List" in ies21
    assert ies21["PLMN Support List"]["presence"] == "M"

    # 4g 258 Activate Dedicated EPS Bearer: Linked EPS Bearer ID is M
    e258 = lookup(258)
    ies258 = {ie["ten"]: ie for ie in e258["ie"]}
    assert "Linked EPS Bearer ID" in ies258
    assert ies258["Linked EPS Bearer ID"]["presence"] == "M"

    # 5g 103 PFCP Session Report Request: Downlink Data Report is TS 29.244 §7.5.8.2 C
    e103 = lookup(103)
    ies103 = {ie["ten"]: ie for ie in e103["ie"]}
    assert "§7.5.8.2" in ies103["Downlink Data Report"]["ts"]
    assert ies103["Downlink Data Report"]["presence"] == "C"

    # 4g 245 S1AP HandoverCommand: Target to Source Transparent Container is TS 36.413 §9.2.1.8 M
    e245 = lookup(245)
    ies245 = {ie["ten"]: ie for ie in e245["ie"]}
    assert "§9.2.1.8" in ies245["Target to Source Transparent Container"]["ts"]
    assert ies245["Target to Source Transparent Container"]["presence"] == "M"

    # 4g 239 S1AP PathSwitchRequest: E-UTRAN CGI is TS 36.413 §9.2.1.38 M
    e239 = lookup(239)
    ies239 = {ie["ten"]: ie for ie in e239["ie"]}
    assert "§9.2.1.38" in ies239["E-UTRAN CGI"]["ts"]
    assert ies239["E-UTRAN CGI"]["presence"] == "M"

    # 5g 16 RRCSetup: masterCellGroup is TS 38.331 §6.3.2 M
    e16 = lookup(16)
    ies16 = {ie["ten"]: ie for ie in e16["ie"]}
    assert "§6.3.2" in ies16["masterCellGroup"]["ts"]
    assert ies16["masterCellGroup"]["presence"] == "M"

    # 5g 70 RRCReconfiguration: radioBearerConfig is O
    e70 = lookup(70)
    ies70 = {ie["ten"]: ie for ie in e70["ie"]}
    assert ies70["radioBearerConfig"]["presence"] == "O"

    # 5g 111 MeasurementReport: measResults.measId is M
    e111 = lookup(111)
    ies111 = {ie["ten"]: ie for ie in e111["ie"]}
    assert ies111["measResults.measId"]["presence"] == "M"

    # 5g 121 RRCReconfiguration: masterCellGroup(CellGroupConfig).spCellConfig.reconfigurationWithSync is O
    e121 = lookup(121)
    ies121 = {ie["ten"]: ie for ie in e121["ie"]}
    assert ies121["masterCellGroup(CellGroupConfig).spCellConfig.reconfigurationWithSync"]["presence"] == "O"

    # Review 16 regression cases:
    # 5g 22: UE security capability is O
    e22 = lookup(22)
    ies22 = {ie["ten"]: ie for ie in e22["ie"]}
    assert ies22["UE security capability"]["presence"] == "O"

    # 5g 41: UE Aggregate Maximum Bit Rate is C
    e41 = lookup(41)
    ies41 = {ie["ten"]: ie for ie in e41["ie"]}
    assert ies41["UE Aggregate Maximum Bit Rate"]["presence"] == "C"

    # 5g 64: CP F-SEID is TS 29.244 §8.2.37, Create PDR is §7.5.2.2, Create FAR is §7.5.2.3
    e64 = lookup(64)
    ies64 = {ie["ten"]: ie for ie in e64["ie"]}
    assert "§8.2.37" in ies64["CP F-SEID"]["ts"]
    assert "§7.5.2.2" in ies64["Create PDR"]["ts"]
    assert "§7.5.2.3" in ies64["Create FAR"]["ts"]

    # 5g 72: PDU Session Resource Setup List SU Res is O
    e72 = lookup(72)
    ies72 = {ie["ten"]: ie for ie in e72["ie"]}
    assert ies72["PDU Session Resource Setup List SU Res"]["presence"] == "O"

    # 5g 90: PDU session ID is TS 24.501 §9.4 M, PTI is §9.6 M
    e90 = lookup(90)
    ies90 = {ie["ten"]: ie for ie in e90["ie"]}
    assert "§9.4" in ies90["PDU session ID"]["ts"]
    assert "§9.6" in ies90["PTI"]["ts"]

    # 5g 91: PDUSessionResourceListCxtRelReq is O
    e91 = lookup(91)
    ies91 = {ie["ten"]: ie for ie in e91["ie"]}
    assert ies91["PDUSessionResourceListCxtRelReq"]["presence"] == "O"

    # 5g 92: Cause is M, UE_NGAP_IDs is M
    e92 = lookup(92)
    ies92 = {ie["ten"]: ie for ie in e92["ie"]}
    assert ies92["Cause"]["presence"] == "M"
    assert ies92["UE_NGAP_IDs"]["presence"] == "M"

    # 5g 104: Cause is TS 29.244 §8.2.1 M
    e104 = lookup(104)
    ies104 = {ie["ten"]: ie for ie in e104["ie"]}
    assert "§8.2.1" in ies104["Cause"]["ts"]
    assert ies104["Cause"]["presence"] == "M"

    # 5g 106: PagingDRX is O
    e106 = lookup(106)
    ies106 = {ie["ten"]: ie for ie in e106["ie"]}
    assert ies106["PagingDRX"]["presence"] == "O"

    # 5g 124: SourceAMF-UE-NGAP-ID is M, UESecurityCapabilities is M
    e124 = lookup(124)
    ies124 = {ie["ten"]: ie for ie in e124["ie"]}
    assert ies124["SourceAMF-UE-NGAP-ID"]["presence"] == "M"
    assert ies124["UESecurityCapabilities"]["presence"] == "M"

    # 5g 126: Update FAR is TS 29.244 §7.5.4.3 C
    e126 = lookup(126)
    ies126 = {ie["ten"]: ie for ie in e126["ie"]}
    assert "§7.5.4.3" in ies126["Update FAR"]["ts"]
    assert ies126["Update FAR"]["presence"] == "C"

    # 4g 181: Authentication parameter RAND is TS 24.301 §9.9.3.3 M
    e181 = lookup(181)
    ies181 = {ie["ten"]: ie for ie in e181["ie"]}
    assert "§9.9.3.3" in ies181["Authentication parameter RAND"]["ts"]

    # 4g 191: S6a ULR AVPs
    e191 = lookup(191)
    ies191 = {ie["ten"]: ie for ie in e191["ie"]}
    assert "RFC 6733 §8.11" in ies191["Auth-Session-State"]["ts"]
    assert "RFC 6733 §8.14" in ies191["User-Name"]["ts"]
    assert "TS 29.272 §7.3.13" in ies191["RAT-Type"]["ts"]
    assert "TS 29.272 §7.3.7" in ies191["ULR-Flags"]["ts"]
    assert "TS 29.272 §7.3.9" in ies191["Visited-PLMN-Id"]["ts"]

    # 4g 201: ESM message container is TS 24.301 §9.9.3.15 M
    e201 = lookup(201)
    ies201 = {ie["ten"]: ie for ie in e201["ie"]}
    assert "§9.9.3.15" in ies201["ESM message container"]["ts"]
    assert ies201["TAI list"]["presence"] == "M"

    # 4g 206: ESM message container is TS 24.301 §9.9.3.15 M
    e206 = lookup(206)
    ies206 = {ie["ten"]: ie for ie in e206["ie"]}
    assert "§9.9.3.15" in ies206["ESM message container"]["ts"]

    # 4g 233: measConfig.measGapConfig is O
    e233 = lookup(233)
    ies233 = {ie["ten"]: ie for ie in e233["ie"]}
    assert ies233["measConfig.measGapConfig"]["presence"] == "O"

    # 4g 259: MME UE S1AP ID is M
    e259 = lookup(259)
    ies259 = {ie["ten"]: ie for ie in e259["ie"]}
    assert ies259["MME UE S1AP ID"]["presence"] == "M"

    # 4g 264: E-RAB Setup List is O
    e264 = lookup(264)
    ies264 = {ie["ten"]: ie for ie in e264["ie"]}
    assert ies264["E-RAB Setup List"]["presence"] == "O"

    # 4g 279: E-RAB Release List is O
    e279 = lookup(279)
    ies279 = {ie["ten"]: ie for ie in e279["ie"]}
    assert ies279["E-RAB Release List"]["presence"] == "O"


def test_10_ie_ts_matches_toc_or_entry():
    """Test 10 (Review 16 §5.1): Every IE ts strictly matches entry.ts or data/toc/<spec>.json."""
    import json
    tocs = {}
    if os.path.isdir(TOC_DIR):
        for fn in os.listdir(TOC_DIR):
            if fn.endswith(".json"):
                spec = fn[:-5]
                tocs[spec] = json.load(open(os.path.join(TOC_DIR, fn), encoding="utf-8"))["muc"]

    d5 = load_dictionary_5g()
    d4 = load_dictionary_4g()
    all_entries = d5.all_entries() + d4.all_entries()

    assigned_sections = {}  # (spec, sec) -> set of (ten / kieu)

    for entry in all_entries:
        entry_ts = entry["ts"]
        m_entry = re.search(r"TS\s+(\d{2}\.\d{3})", entry_ts)
        entry_spec = m_entry.group(1) if m_entry else ""

        for ie in entry["ie"]:
            ie_ts = ie.get("ts", "")
            if ie_ts == entry_ts:
                continue

            spec, sec = None, None
            m = re.search(r"TS\s+(\d{2}\.\d{3})\s+§?([\d.A-Za-z_-]+)", ie_ts)
            if m:
                spec, sec = m.group(1), m.group(2)
            else:
                m = re.search(r"RFC\s+(\d+)\s+§?([\d.]+)", ie_ts)
                if m:
                    spec, sec = f"RFC {m.group(1)}", m.group(2)

            assert spec is not None, f"STT {entry['stt']} IE '{ie['ten']}' invalid ts '{ie_ts}'"

            # Review 18 §5.3 rule: IE spec in {entry_spec, RFC 6733 for Diameter}
            proto = entry.get("giao_thuc", "")
            if proto == "Diameter":
                allowed_specs = {entry_spec, "RFC 6733"}
            elif entry.get("stt") == 233:
                allowed_specs = {entry_spec, "36.331"}
            elif "RFC 3261" in entry_ts:
                allowed_specs = {"RFC 3261", "RFC 6733"}
            else:
                allowed_specs = {entry_spec}

            assert spec in allowed_specs, (
                f"STT {entry['stt']} ({entry['ten']}) IE '{ie['ten']}' spec '{spec}' "
                f"not in allowed specs {allowed_specs} for message in '{entry_spec}'"
            )

            # RRC specs verified via ASN.1 in test 7
            if spec in ("38.331", "36.331"):
                continue

            assert spec in tocs, f"STT {entry['stt']} IE '{ie['ten']}' spec '{spec}' not found in data/toc"
            assert sec in tocs[spec], (
                f"STT {entry['stt']} IE '{ie['ten']}' section '{sec}' not found in TOC of {spec}"
            )

            title = tocs[spec][sec]
            t_norm = norm(title)
            ten_norm = norm(ie["ten"])
            kieu_norm = norm(ie.get("kieu", ""))

            match = (
                (ten_norm == t_norm)
                or (kieu_norm and kieu_norm == t_norm)
            )
            assert match, (
                f"STT {entry['stt']} IE '{ie['ten']}' (kieu='{ie.get('kieu')}') title mismatch with TOC '{title}' "
                f"at {spec} §{sec}"
            )

            assigned_sections.setdefault((spec, sec), set()).add(norm(ie.get("kieu") or ie["ten"]))

    # Cross-check: No (spec, sec) in TOC assigned to incompatible IEs
    for (spec, sec), vals in assigned_sections.items():
        val_list = list(vals)
        if len(val_list) > 1:
            compatible = all(
                any(v1 == v2 for v2 in val_list if v1 != v2)
                for v1 in val_list
            )
            assert compatible, (
                f"Cross-check collision at {spec} §{sec}: assigned to conflicting IEs {vals}"
            )


def test_11_ap_pycrate_asn1_presence_match():
    """Test 11 (Review 16 §5.1, Review 17 §5.3): AP (NGAP/S1AP/XnAP/X2AP) IEs strictly match pycrate ASN.1 presence and names."""
    d5 = load_dictionary_5g()
    d4 = load_dictionary_4g()
    all_entries = d5.all_entries() + d4.all_entries()

    for entry in all_entries:
        proto = entry.get("giao_thuc")
        if proto not in AP_PROTO:
            continue

        contents, const = AP_PROTO[proto]
        ids = ap_id_names(const)
        sname, root = ap_ie_set(contents, entry["ten"])
        assert root is not None, f"STT {entry['stt']} ({entry['ten']}) could not map to ASN.1 IEs set"

        table = {}
        for r in root:
            nm = ids.get(r["id"], str(r["id"]))
            table[norm(nm)] = (nm, PMAP.get(r["presence"], r["presence"]))

        # Check all present IEs match pycrate ASN.1
        dict_asn1_norms = set()
        for ie in entry["ie"]:
            target_name = ie.get("asn1") or ie["ten"]
            hit = table.get(norm(target_name))
            assert hit is not None, (
                f"STT {entry['stt']} ({entry['ten']}) IE '{ie['ten']}' (asn1='{ie.get('asn1')}') not found in ASN.1 IEs"
            )
            assert ie["presence"] == hit[1], (
                f"STT {entry['stt']} ({entry['ten']}) IE '{ie['ten']}' presence '{ie['presence']}' != expected '{hit[1]}'"
            )
            dict_asn1_norms.add(norm(target_name))

        # Check all mandatory ASN.1 IEs are present in dictionary
        for mand_norm, (mand_name, mand_p) in table.items():
            if mand_p == "M":
                assert mand_norm in dict_asn1_norms, (
                    f"STT {entry['stt']} ({entry['ten']}) missing mandatory ASN.1 IE '{mand_name}'"
                )


def test_12_non_ap_ie_tables_presence_match():
    """Test 12 (Review 16 §5.1, Review 17 §5.3): NAS/PFCP/GTPv2/Diameter messages strictly match data/ie_tables/."""
    import json
    tables = {}
    if os.path.isdir(TABLES_DIR):
        for fn in os.listdir(TABLES_DIR):
            if fn.endswith(".json"):
                key = fn[:-5]
                tables[key] = json.load(open(os.path.join(TABLES_DIR, fn), encoding="utf-8"))

    d5 = load_dictionary_5g()
    d4 = load_dictionary_4g()
    all_entries = d5.all_entries() + d4.all_entries()

    for entry in all_entries:
        proto = entry.get("giao_thuc", "")
        if proto not in ("5GS NAS", "EPS NAS", "PFCP", "GTPv2-C", "Diameter"):
            continue

        m = re.search(r"TS\s+(\d{2}\.\d{3})\s+§?([\d.A-Za-z_-]+)", entry["ts"])
        assert m is not None, f"STT {entry['stt']} ({entry['ten']}) invalid ts format '{entry['ts']}'"
        spec, sec = m.group(1), m.group(2)
        key = f"{spec}_{sec}"
        assert key in tables, f"STT {entry['stt']} ({entry['ten']}) missing IE table for '{key}'"

        ref = tables[key].get("ie", {})
        dict_ies = {norm(ie["ten"]): ie for ie in entry["ie"]}

        # Check that all dictionary IEs are present in reference table and have matching presence
        for ie in entry["ie"]:
            if "message identity" in ie["ten"].lower() or "message type" in ie["ten"].lower():
                continue
            hit_p = None
            target_name = ie.get("bang_ten") or ie["ten"]
            for rname, rp in ref.items():
                if norm(target_name) == norm(rname):
                    hit_p = rp
                    break
            assert hit_p is not None, (
                f"STT {entry['stt']} ({entry['ten']}) IE '{ie['ten']}' not found in table {key}"
            )
            assert ie["presence"] == hit_p, (
                f"STT {entry['stt']} ({entry['ten']}) IE '{ie['ten']}' presence '{ie['presence']}' != expected '{hit_p}' in table {key}"
            )

        # Check that all mandatory (M) IEs in table are present in dictionary
        for rname, rp in ref.items():
            if rp == "M":
                hit_dict = any(
                    norm(rname) == norm(ie.get("bang_ten") or ie["ten"])
                    for ie in entry["ie"]
                )
                assert hit_dict, (
                    f"STT {entry['stt']} ({entry['ten']}) missing mandatory table IE '{rname}' from table {key}"
                )

