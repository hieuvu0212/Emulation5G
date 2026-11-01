"""Script to build and validate data/explanations_5g.json and data/explanations_4g.json."""

import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from tests.test_t0_4_dictionary_coverage import parse_coverage_file
from tools.dict_5g_entries import ENTRIES_5G
from tools.dict_5g_part2 import ENTRIES_5G_PART2
from tools.dict_5g_part3 import ENTRIES_5G_PART3
from tools.dict_4g_part1 import ENTRIES_4G_PART1
from tools.dict_4g_part2 import ENTRIES_4G_PART2

# Combine 5G and 4G entries
all_5g_meta = {}
all_5g_meta.update(ENTRIES_5G)
all_5g_meta.update(ENTRIES_5G_PART2)
all_5g_meta.update(ENTRIES_5G_PART3)

all_4g_meta = {}
all_4g_meta.update(ENTRIES_4G_PART1)
all_4g_meta.update(ENTRIES_4G_PART2)

r5_list, r4_list = parse_coverage_file()
cov_5g = {r["stt"]: r for r in r5_list}
cov_4g = {r["stt"]: r for r in r4_list}

assert len(cov_5g) == 154, f"Expected 154 5G rows in COVERAGE, got {len(cov_5g)}"
assert len(cov_4g) == 131, f"Expected 131 4G rows in COVERAGE, got {len(cov_4g)}"
assert len(all_5g_meta) == 154, f"Expected 154 5G definitions, got {len(all_5g_meta)}"
assert len(all_4g_meta) == 131, f"Expected 131 4G definitions, got {len(all_4g_meta)}"

# Assemble 5G dictionary
dict_5g = {}
all_explanations = set()

for stt in sorted(cov_5g.keys()):
    cov = cov_5g[stt]
    meta = all_5g_meta[stt]
    giai_thich = meta["giai_thich"].strip()
    assert len(giai_thich) >= 60, f"5G STT {stt} giai_thich too short ({len(giai_thich)} < 60)"
    assert "nhằm phục vụ các thủ tục" not in giai_thich, f"5G STT {stt} contains boilerplate phrase"
    assert giai_thich not in all_explanations, f"5G STT {stt} has duplicate explanation!"
    all_explanations.add(giai_thich)

    entry = {
        "stt": stt,
        "ten": cov["ten"],
        "giao_dien": cov["giao_dien"],
        "giao_thuc": cov["giao_thuc"],
        "dissector": cov["dissector"],
        "ts": cov["ts"],
        "giai_thich": giai_thich,
        "ie_bat_buoc": meta["ies"]
    }
    dict_5g[str(stt)] = entry

# Assemble 4G dictionary
dict_4g = {}
for stt in sorted(cov_4g.keys()):
    cov = cov_4g[stt]
    meta = all_4g_meta[stt]
    giai_thich = meta["giai_thich"].strip()
    assert len(giai_thich) >= 60, f"4G STT {stt} giai_thich too short ({len(giai_thich)} < 60)"
    assert "nhằm phục vụ các thủ tục" not in giai_thich, f"4G STT {stt} contains boilerplate phrase"
    assert giai_thich not in all_explanations, f"4G STT {stt} has duplicate explanation!"
    all_explanations.add(giai_thich)

    entry = {
        "stt": stt,
        "ten": cov["ten"],
        "giao_dien": cov["giao_dien"],
        "giao_thuc": cov["giao_thuc"],
        "dissector": cov["dissector"],
        "ts": cov["ts"],
        "giai_thich": giai_thich,
        "ie_bat_buoc": meta["ies"]
    }
    dict_4g[str(stt)] = entry

print(f"Total unique explanations across 285 messages: {len(all_explanations)}")

# Cross-RAT citation checks
for stt_str, entry in dict_4g.items():
    stt = int(stt_str)
    # Check message TS
    assert not entry["ts"].startswith("TS 38."), f"4G STT {stt} message cites TS 38: {entry['ts']}"
    assert not entry["ts"].startswith("TS 24.501"), f"4G STT {stt} message cites TS 24.501: {entry['ts']}"
    # Check IE TS
    for ie in entry["ie_bat_buoc"]:
        ts_ie = ie.get("ts", "")
        assert not ts_ie.startswith("TS 38."), f"4G STT {stt} IE {ie['ten']} cites TS 38: {ts_ie}"
        assert not ts_ie.startswith("TS 24.501"), f"4G STT {stt} IE {ie['ten']} cites TS 24.501: {ts_ie}"

for stt_str, entry in dict_5g.items():
    stt = int(stt_str)
    if stt != 154:  # 154 is EPS Fallback inter-system handover
        assert not entry["ts"].startswith("TS 36."), f"5G STT {stt} message cites TS 36: {entry['ts']}"
        assert not entry["ts"].startswith("TS 24.301"), f"5G STT {stt} message cites TS 24.301: {entry['ts']}"
    for ie in entry["ie_bat_buoc"]:
        ts_ie = ie.get("ts", "")
        assert not ts_ie.startswith("TS 36."), f"5G STT {stt} IE {ie['ten']} cites TS 36: {ts_ie}"
        assert not ts_ie.startswith("TS 24.301"), f"5G STT {stt} IE {ie['ten']} cites TS 24.301: {ts_ie}"

# can_kiem statistics
total_ies = 0
can_kiem_count = 0
for d in (dict_5g, dict_4g):
    for entry in d.values():
        for ie in entry["ie_bat_buoc"]:
            total_ies += 1
            if ie.get("can_kiem"):
                can_kiem_count += 1

can_kiem_ratio = (can_kiem_count / total_ies) * 100.0
print(f"Total IEs: {total_ies}, can_kiem: {can_kiem_count} ({can_kiem_ratio:.2f}%)")

# 10 target pairs check
target_pairs = [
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

for stt, ie_name in target_pairs:
    d = dict_5g if stt <= 154 else dict_4g
    entry = d[str(stt)]
    ie_names = [ie["ten"] for ie in entry["ie_bat_buoc"]]
    assert ie_name in ie_names, f"Target pair ({stt}, '{ie_name}') not found in entry! Found: {ie_names}"
    print(f"[OK] Target pair ({stt}, '{ie_name}') verified in {entry['ten']}.")

# Write JSON files
path_5g = os.path.join(ROOT, "data", "explanations_5g.json")
path_4g = os.path.join(ROOT, "data", "explanations_4g.json")

with open(path_5g, "w", encoding="utf-8") as f:
    json.dump(dict_5g, f, indent=2, ensure_ascii=False)

with open(path_4g, "w", encoding="utf-8") as f:
    json.dump(dict_4g, f, indent=2, ensure_ascii=False)

print(f"Successfully generated {path_5g} and {path_4g}!")
