"""Script to build and validate data/explanations_5g.json and data/explanations_4g.json."""

import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from tests.test_t0_4_dictionary_coverage import parse_coverage_file
from pycrate_asn1dir import RRCNR, RRCLTE

NR = RRCNR.NR_RRC_Definitions
LTE = RRCLTE.EUTRA_RRC_Definitions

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


def extract_nguon(ts_str):
    m = re.search(r'TS\s+(\d{2}\.\d{3})\s+§([\d.]+)', ts_str)
    if m:
        spec, sec = m.group(1), m.group(2)
        return f"https://itecspec.com/3gpp/{spec}/s/{sec}"
    return None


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
        ts = types_for(mod, msg_name)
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
        ts = types_for(mod, msg_name)
        allf, mand = set(), set()
        for _, t in ts:
            allf |= set(t._cont.keys())
            mand |= set(t._root_mand)
        if ie_name in mand:
            return "M"
        elif ie_name in allf:
            return "O"
    return None


def process_entry(stt, cov, meta, all_explanations):
    giai_thich = meta["giai_thich"].strip()
    assert len(giai_thich) >= 60, f"STT {stt} giai_thich too short ({len(giai_thich)} < 60)"
    assert "nhằm phục vụ các thủ tục" not in giai_thich, f"STT {stt} contains boilerplate phrase"
    assert giai_thich not in all_explanations, f"STT {stt} has duplicate explanation!"
    all_explanations.add(giai_thich)

    ies = [dict(x) for x in meta["ies"]]
    proto = cov["giao_thuc"]

    # Specific overrides and enhancements from Review 15 §4.2:
    if stt == 21:
        ies = [
            {"ten": "AMF Name", "giai_thich": "Tên định danh dạng chuỗi của nút mạng AMF quản lý.", "ts": "TS 38.413 §9.3.3.21", "presence": "M"},
            {"ten": "Relative AMF Capacity", "giai_thich": "Trọng số năng lực phục vụ tương đối (0..255) phục vụ cân bằng tải giữa các AMF.", "ts": "TS 38.413 §9.3.1.32", "presence": "O"},
            {"ten": "Served GUAMI List", "giai_thich": "Danh sách các định danh GUAMI toàn cầu do AMF này đảm nhiệm.", "ts": "TS 38.413 §9.3.3.3", "presence": "M"},
            {"ten": "PLMN Support List", "giai_thich": "Danh sách các mạng PLMN cùng Slice Support mà AMF hỗ trợ phục vụ.", "ts": "TS 38.413 §9.3.1.54", "presence": "M"}
        ]
    elif stt == 30:
        ies = [
            {"ten": "ngKSI", "giai_thich": "Chỉ số tập khóa nhận dạng khóa bảo mật NAS K_amf.", "ts": "TS 24.501 §9.11.3.32", "presence": "M"},
            {"ten": "ABBA", "giai_thich": "Tham số Anti-Bidding down Between Architectures chống tấn công hạ cấp an ninh mạng.", "ts": "TS 24.501 §9.11.3.10", "presence": "M"},
            {"ten": "RAND", "giai_thich": "Số ngẫu nhiên thử thách từ mạng dùng để tạo khóa và tính kết quả xác thực.", "ts": "TS 24.501 §9.11.3.41", "presence": "O"},
            {"ten": "AUTN", "giai_thich": "Mã xác thực mạng gồm SQN xor AK, AMF và MAC xác thực mạng với UE.", "ts": "TS 24.501 §9.11.3.15", "presence": "O"}
        ]
    elif stt == 36:
        ies = [
            {"ten": "IMEISV", "giai_thich": "Số nhận dạng thiết bị di động quốc tế kèm phiên bản phần mềm theo yêu cầu từ AMF.", "ts": "TS 24.501 §9.11.3.4", "presence": "O"}
        ]
    elif stt == 47:
        ies = [
            {"ten": "5GS registration result", "giai_thich": "Kết quả đăng ký mạng 5GS xác nhận quyền truy cập qua 3GPP hoặc non-3GPP.", "ts": "TS 24.501 §9.11.3.6", "presence": "M"},
            {"ten": "5G-GUTI", "giai_thich": "Định danh tạm thời toàn cầu phân bổ cho UE để bảo mật định danh thuê bao thực SUPI.", "ts": "TS 24.501 §9.11.3.4", "presence": "O"},
            {"ten": "TAI list", "giai_thich": "Danh sách các vùng theo dõi Tracking Area mà UE được phép đăng ký hoạt động.", "ts": "TS 24.501 §9.11.3.9", "presence": "O"}
        ]
    elif stt == 62:
        ies = [
            {"ten": "Node ID", "giai_thich": "Định danh duy nhất của nút mạng phát yêu cầu (địa chỉ IPv4/IPv6 hoặc FQDN).", "ts": "TS 29.244 §8.2.38", "presence": "M"},
            {"ten": "Recovery Time Stamp", "giai_thich": "Thời điểm khởi động lại gần nhất của nút mạng nhằm phát hiện sự cố khởi động.", "ts": "TS 29.244 §8.2.65", "presence": "M"}
        ]
    elif stt == 103:
        ies = [
            {"ten": "Report Type", "giai_thich": "Loại báo cáo sự kiện phiên người dùng (Downlink Data Report hoặc Usage Report).", "ts": "TS 29.244 §8.2.21", "presence": "M"},
            {"ten": "Downlink Data Report", "giai_thich": "Báo cáo dữ liệu đường xuống xuất hiện khi có gói tin đầu tiên gửi tới UE đang Idle.", "ts": "TS 29.244 §7.5.8.2", "presence": "C"}
        ]
    elif stt == 104:
        ies = [
            {"ten": "Cause", "giai_thich": "Mã nguyên nhân kết quả xử lý báo cáo phiên (Success hoặc Request Rejected).", "ts": "TS 29.244 §8.2.4", "presence": "M"}
        ]
    elif stt == 127:
        ies = [
            {"ten": "Cause", "giai_thich": "Mã kết quả phản hồi yêu cầu sửa đổi phiên truyền dữ liệu người dùng.", "ts": "TS 29.244 §8.2.4", "presence": "M"}
        ]
    elif stt in (111, 112, 113, 114, 115, 116, 117, 118):
        ies = [
            {"ten": "measResults.measId", "giai_thich": "Định danh cấu hình đo kiểm đã kích hoạt sự kiện báo cáo.", "ts": "TS 38.331 §6.2.2", "presence": "M"},
            {"ten": "measResults.measResultServingMOList", "giai_thich": "Kết quả đo kiểm chất lượng sóng của đối tượng đo kiểm ô phục vụ.", "ts": "TS 38.331 §6.2.2", "presence": "M"},
            {"ten": "measResults.measResultNeighCells", "giai_thich": "Kết quả đo kiểm tín hiệu của danh sách các ô mạng lân cận kích hoạt sự kiện.", "ts": "TS 38.331 §6.2.2", "presence": "O"}
        ]
    elif stt == 121:
        ies = [
            {"ten": "rrc-TransactionIdentifier", "giai_thich": "Số định danh giao dịch RRC để đối soát yêu cầu và phản hồi cấu hình lại.", "ts": "TS 38.331 §6.2.2", "presence": "M"},
            {"ten": "masterCellGroup(CellGroupConfig).spCellConfig.reconfigurationWithSync", "giai_thich": "Cấu hình đồng bộ hóa ô SpCell phục vụ thủ tục chuyển giao ô mạng handover trong cùng nhóm MCG.", "ts": "TS 38.331 §6.2.2", "presence": "O"}
        ]
    elif stt == 16:
        for ie in ies:
            if ie["ten"] == "masterCellGroup":
                ie["ts"] = "TS 38.331 §6.3.2"
    elif stt == 194:
        for ie in ies:
            if "Sender F-TEID" in ie["ten"]:
                ie["presence"] = "C"
    elif stt == 208:
        ies = [
            {"ten": "Bearer Contexts to be modified", "giai_thich": "Danh sách ngữ cảnh EPS Bearer cần sửa đổi (F-TEID người dùng hoặc mức QoS).", "ts": "TS 29.274 §7.2.7", "presence": "C"}
        ]
    elif stt == 226:
        for ie in ies:
            if "MM Context" in ie["ten"]:
                ie["presence"] = "C"
    elif stt == 239:
        for ie in ies:
            if ie["ten"] == "E-UTRAN CGI":
                ie["ts"] = "TS 36.413 §9.2.1.38"
                ie["presence"] = "M"
    elif stt == 245:
        for ie in ies:
            if "Transparent Container" in ie["ten"]:
                ie["ts"] = "TS 36.413 §9.2.1.8"
                ie["presence"] = "M"
    elif stt == 258:
        has_linked = any(ie["ten"] == "Linked EPS Bearer ID" for ie in ies)
        if not has_linked:
            ies.append({
                "ten": "Linked EPS Bearer ID",
                "giai_thich": "Định danh EPS Bearer mặc định liên kết với bearer chuyên dụng này.",
                "ts": "TS 24.301 §9.9.4.6",
                "presence": "M"
            })

    # For RRC messages, resolve presence via pycrate ASN.1
    if proto in ("NR RRC", "LTE RRC"):
        mod = NR if proto == "NR RRC" else LTE
        for ie in ies:
            if "presence" not in ie:
                pres = resolve_rrc_presence(mod, cov["ten"], ie["ten"])
                ie["presence"] = pres or "M"
    else:
        # Non-RRC messages
        for ie in ies:
            if "presence" not in ie:
                ie["presence"] = "M"

    # Backward compatibility: populate ie_bat_buoc with top-level mandatory fields
    if proto in ("NR RRC", "LTE RRC"):
        mod = NR if proto == "NR RRC" else LTE
        ts_types = types_for(mod, cov["ten"])
        mand_set = set()
        for _, t in ts_types:
            mand_set |= set(t._root_mand)
        ies_bat_buoc = []
        for ie in ies:
            name = ie["ten"]
            if name in mand_set:
                ies_bat_buoc.append(ie)
            elif "." in name:
                top = name.split(".")[0]
                if top in mand_set and not any(x["ten"] == top for x in ies_bat_buoc):
                    ies_bat_buoc.append({"ten": top, "giai_thich": ie["giai_thich"], "ts": ie["ts"], "presence": "M"})
    else:
        ies_bat_buoc = [ie for ie in ies if ie.get("presence") == "M"]

    entry = {
        "stt": stt,
        "ten": cov["ten"],
        "giao_dien": cov["giao_dien"],
        "giao_thuc": cov["giao_thuc"],
        "dissector": cov["dissector"],
        "ts": cov["ts"],
        "giai_thich": giai_thich,
        "ie": ies,
        "ie_bat_buoc": ies_bat_buoc
    }

    if proto not in ("NR RRC", "LTE RRC") and cov["ts"].startswith("TS ") and "Phụ lục" not in cov["ts"]:
        nguon = extract_nguon(cov["ts"])
        if nguon:
            entry["nguon"] = nguon

    return entry


all_explanations = set()
dict_5g = {}
for stt in sorted(cov_5g.keys()):
    dict_5g[str(stt)] = process_entry(stt, cov_5g[stt], all_5g_meta[stt], all_explanations)

dict_4g = {}
for stt in sorted(cov_4g.keys()):
    dict_4g[str(stt)] = process_entry(stt, cov_4g[stt], all_4g_meta[stt], all_explanations)

print(f"Total unique explanations across 285 messages: {len(all_explanations)}")

# Cross-RAT citation checks
for stt_str, entry in dict_4g.items():
    stt = int(stt_str)
    assert not entry["ts"].startswith("TS 38."), f"4G STT {stt} message cites TS 38: {entry['ts']}"
    assert not entry["ts"].startswith("TS 24.501"), f"4G STT {stt} message cites TS 24.501: {entry['ts']}"
    for ie in entry["ie"]:
        ts_ie = ie.get("ts", "")
        assert not ts_ie.startswith("TS 38."), f"4G STT {stt} IE {ie['ten']} cites TS 38: {ts_ie}"
        assert not ts_ie.startswith("TS 24.501"), f"4G STT {stt} IE {ie['ten']} cites TS 24.501: {ts_ie}"

for stt_str, entry in dict_5g.items():
    stt = int(stt_str)
    if stt != 154:  # 154 is EPS Fallback inter-system handover
        assert not entry["ts"].startswith("TS 36."), f"5G STT {stt} message cites TS 36: {entry['ts']}"
        assert not entry["ts"].startswith("TS 24.301"), f"5G STT {stt} message cites TS 24.301: {entry['ts']}"
    for ie in entry["ie"]:
        ts_ie = ie.get("ts", "")
        assert not ts_ie.startswith("TS 36."), f"5G STT {stt} IE {ie['ten']} cites TS 36: {ts_ie}"
        assert not ts_ie.startswith("TS 24.301"), f"5G STT {stt} IE {ie['ten']} cites TS 24.301: {ts_ie}"

# can_kiem statistics
total_ies = 0
can_kiem_count = 0
for d in (dict_5g, dict_4g):
    for entry in d.values():
        for ie in entry["ie"]:
            total_ies += 1
            if ie.get("can_kiem"):
                can_kiem_count += 1

can_kiem_ratio = (can_kiem_count / total_ies) * 100.0
print(f"Total IEs: {total_ies}, can_kiem: {can_kiem_count} ({can_kiem_ratio:.2f}%)")
assert can_kiem_ratio <= 10.0, f"can_kiem ratio {can_kiem_ratio:.2f}% exceeds 10.0% limit"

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
    ie_names = [ie["ten"] for ie in entry["ie"]]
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
