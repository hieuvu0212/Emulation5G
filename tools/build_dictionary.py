"""Script to build and validate data/explanations_5g.json and data/explanations_4g.json."""

import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from tests.test_t0_4_dictionary_coverage import parse_coverage_file
from pycrate_asn1dir import RRCNR, RRCLTE, NGAP, S1AP, XnAP, X2AP

NR = RRCNR.NR_RRC_Definitions
LTE = RRCLTE.EUTRA_RRC_Definitions

AP_PROTO = {
    "NGAP": (NGAP.NGAP_PDU_Contents, NGAP.NGAP_Constants),
    "S1AP": (S1AP.S1AP_PDU_Contents, S1AP.S1AP_Constants),
    "XnAP": (XnAP.XnAP_PDU_Contents, XnAP.XnAP_Constants),
    "X2AP": (X2AP.X2AP_PDU_Contents, X2AP.X2AP_Constants),
}
PMAP = {"mandatory": "M", "optional": "O", "conditional": "C"}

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

# 1. Load TOCs
TOC_DIR = os.path.join(ROOT, "data", "toc")
TOCS = {}
if os.path.isdir(TOC_DIR):
    for fn in os.listdir(TOC_DIR):
        if fn.endswith(".json"):
            spec = fn[:-5]
            TOCS[spec] = json.load(open(os.path.join(TOC_DIR, fn), encoding="utf-8"))["muc"]

# 2. Load IE Tables
TABLES_DIR = os.path.join(ROOT, "data", "ie_tables")
IE_TABLES = {}
if os.path.isdir(TABLES_DIR):
    for fn in os.listdir(TABLES_DIR):
        if fn.endswith(".json"):
            key = fn[:-5]
            IE_TABLES[key] = json.load(open(os.path.join(TABLES_DIR, fn), encoding="utf-8"))


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def extract_nguon(ts_str):
    m = re.search(r"TS\s+(\d{2}\.\d{3})\s+§?([\d.A-Za-z_-]+)", ts_str)
    if m:
        spec, sec = m.group(1), m.group(2)
        return f"https://itecspec.com/3gpp/{spec}/s/{sec}"
    m = re.search(r"RFC\s+(\d+)\s+§?([\d.]+)", ts_str)
    if m:
        return f"https://www.rfc-editor.org/rfc/rfc{m.group(1)}.txt"
    return None


def extract_spec_sec(ts_str):
    m = re.search(r"TS\s+(\d{2}\.\d{3})\s+§?([\d.A-Za-z_-]+)", ts_str)
    if m:
        return m.group(1), m.group(2)
    m = re.search(r"RFC\s+(\d+)\s+§?([\d.]+)", ts_str)
    if m:
        return f"RFC {m.group(1)}", m.group(2)
    return None, None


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
    clean_name = name.replace("-", "_").replace(" ", "")
    for cand in (
        clean_name + "IEs",
        clean_name + "_IEs",
        clean_name.replace("eNB", "ENB") + "IEs",
        clean_name.replace("eNB", "ENB") + "_IEs",
    ):
        s = getattr(contents, cand, None)
        if s is not None and getattr(s, "_val", None) is not None:
            return cand, s._val.root

    for tok in re.findall(r"[A-Za-z][A-Za-z0-9]+", name):
        for cand in (
            tok + "IEs",
            tok + "_IEs",
            tok.replace("eNB", "ENB") + "IEs",
            tok.replace("eNB", "ENB") + "_IEs",
        ):
            s = getattr(contents, cand, None)
            if s is not None and getattr(s, "_val", None) is not None:
                return cand, s._val.root

    for prefix in (
        "E_RABSetupRequest",
        "E_RABSetupResponse",
        "E_RABReleaseCommand",
        "E_RABReleaseResponse",
        "ENBStatusTransfer",
    ):
        if prefix.lower() in clean_name.lower():
            for cand in (prefix + "IEs", prefix + "_IEs"):
                s = getattr(contents, cand, None)
                if s is not None and getattr(s, "_val", None) is not None:
                    return cand, s._val.root
    return None, None


ALIAS_KIEU = {
    "ngKSI": "NAS key set identifier",
    "5G-GUTI": "5GS mobile identity",
    "Old GUTI": "EPS mobile identity",
    "CP F-SEID": "F-SEID",
    "UP F-SEID": "F-SEID",
    "F-SEID": "F-SEID",
    "Bearer Context to be created": "Bearer Context",
    "Bearer Context created": "Bearer Context",
    "Bearer Context modified": "Bearer Context",
    "Bearer Contexts to be modified": "Bearer Context",
    "Bearer Contexts to be removed": "Bearer Context",
    "TAI list": "Tracking area identity list",
    "TAI List": "TAI",
    "Replayed UE security capabilities": "UE security capability",
    "Selected NAS security algorithms": "NAS security algorithms",
    "User-Name": "User-Name AVP",
    "Auth-Session-State": "Auth-Session-State AVP",
    "Session-Id": "Session-Id AVP",
    "Origin-Host": "Origin-Host AVP",
    "Origin-Realm": "Origin-Realm AVP",
    "Destination-Realm": "Destination-Realm AVP",
    "Result-Code": "Result-Code AVP",
    "Authentication-Info": "Authentication-Info AVP",
    "Subscription-Data": "Subscription-Data AVP",
    "Media-Component-Description": "Media-Component-Description AVP",
    "Charging-Rule-Install": "Charging-Rule-Install AVP",
    "Re-Auth-Type": "Re-Auth-Type AVP",
    "PDU session ID": "PDU session identity",
    "PTI": "Procedure transaction identity",
    "Procedure transaction identity": "Procedure transaction identity",
    "ESM message container": "ESM message container",
    "Authentication parameter RAND": "Authentication parameter RAND",
    "Authentication parameter AUTN": "Authentication parameter AUTN",
    "5GMM cause": "5GMM cause",
    "EMM cause": "EMM cause",
    "5GSM cause": "5GSM cause",
    "ESM cause": "ESM cause",
}


def verify_ie_ts(entry_ts, ie):
    ie_ts = ie.get("ts", "")
    if ie_ts == entry_ts:
        return entry_ts
    spec, sec = extract_spec_sec(ie_ts)
    if not spec:
        return entry_ts
    if spec in ("38.331", "36.331"):
        return ie_ts

    if "kieu" not in ie and ie["ten"] in ALIAS_KIEU:
        ie["kieu"] = ALIAS_KIEU[ie["ten"]]

    if spec in TOCS:
        if sec in TOCS[spec]:
            title = TOCS[spec][sec]
            t_norm = norm(title)
            ten_norm = norm(ie["ten"])
            kieu_norm = norm(ie.get("kieu", ""))
            if (ten_norm in t_norm or t_norm in ten_norm or
                (kieu_norm and (kieu_norm in t_norm or t_norm in kieu_norm))):
                return ie_ts
        # Not verified against TOC -> fallback to entry_ts
        return entry_ts

    # Unknown spec -> fallback to entry_ts
    return entry_ts


def types_for(mod, name):
    found = []
    for tok in re.findall(r"[A-Za-z][A-Za-z0-9-]+", name):
        base = tok.replace("-", "_")
        for cand in (base, base + "_IEs", base + "_r8_IEs", base + "_v8a0_IEs"):
            t = getattr(mod, cand, None)
            if t is not None and hasattr(t, "_cont") and hasattr(t, "_root_mand"):
                found.append((cand, t))
    return found


def resolve_rrc_presence(mod, msg_name, ie_name):
    if "(" in ie_name:
        m = re.match(r"^[^(]+\(([^)]+)\)\.(.+)$", ie_name)
        if m:
            type_name, subpath = m.group(1), m.group(2)
            cur = getattr(mod, type_name, None)
            if cur is None:
                return None
            parts = subpath.split(".")
            for i, p in enumerate(parts):
                if not hasattr(cur, "_cont") or p not in cur._cont:
                    return None
                is_last = (i == len(parts) - 1)
                is_mand = hasattr(cur, "_root_mand") and p in cur._root_mand
                if is_last:
                    return ("M" if is_mand else "O")
                cur = cur._cont[p]
    elif "." in ie_name:
        parts = ie_name.split(".")
        effective_msg = "RRCConnectionReconfiguration" if msg_name == "Measurement Gap Pattern Configuration" else msg_name
        ts = types_for(mod, effective_msg)
        for _, t in ts:
            cur = t
            valid = True
            for i, p in enumerate(parts):
                if not hasattr(cur, "_cont") or p not in cur._cont:
                    valid = False
                    break
                is_last = (i == len(parts) - 1)
                is_mand = hasattr(cur, "_root_mand") and p in cur._root_mand
                if is_last:
                    return ("M" if is_mand else "O")
                cur = cur._cont[p]
    else:
        effective_msg = "RRCConnectionReconfiguration" if msg_name == "Measurement Gap Pattern Configuration" else msg_name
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


def process_entry(stt, cov, meta, all_explanations):
    giai_thich = meta["giai_thich"].strip()
    assert len(giai_thich) >= 60, f"STT {stt} giai_thich too short ({len(giai_thich)} < 60)"
    assert "nhằm phục vụ các thủ tục" not in giai_thich, f"STT {stt} contains boilerplate phrase"
    assert giai_thich not in all_explanations, f"STT {stt} has duplicate explanation!"
    all_explanations.add(giai_thich)

    ies = [dict(x) for x in meta["ies"]]
    proto = cov["giao_thuc"]
    cov_ts = cov["ts"]

    # Specific overrides and enhancements from Review 15 & Review 16 §4.1:
    if stt == 21:
        ies = [
            {"ten": "AMF Name", "giai_thich": "Tên định danh dạng chuỗi của nút mạng AMF quản lý.", "ts": "TS 38.413 §9.3.3.21", "presence": "M"},
            {"ten": "Relative AMF Capacity", "giai_thich": "Trọng số năng lực phục vụ tương đối (0..255) phục vụ cân bằng tải giữa các AMF.", "ts": "TS 38.413 §9.3.1.32", "presence": "M"},
            {"ten": "Served GUAMI List", "giai_thich": "Danh sách các định danh GUAMI toàn cầu do AMF này đảm nhiệm.", "ts": cov_ts, "presence": "M"},
            {"ten": "PLMN Support List", "giai_thich": "Danh sách các mạng PLMN cùng Slice Support mà AMF hỗ trợ phục vụ.", "ts": cov_ts, "presence": "M"}
        ]
    elif stt == 22:
        ies = [
            {"ten": "5GS registration type", "giai_thich": "Kiểu yêu cầu đăng ký (đăng ký ban đầu, cập nhật định kỳ hoặc cập nhật di động).", "ts": "TS 24.501 §9.11.3.7", "presence": "M"},
            {"ten": "ngKSI", "giai_thich": "Chỉ số nhận dạng tập khóa bảo mật NAS hiện hữu hoặc phân bổ mới.", "ts": "TS 24.501 §9.11.3.32", "kieu": "NAS key set identifier", "presence": "M"},
            {"ten": "5GS mobile identity", "giai_thich": "Định danh thuê bao di động sử dụng SUCI khi khởi tạo hoặc 5G-GUTI khi tái đăng ký.", "ts": "TS 24.501 §9.11.3.4", "kieu": "5GS mobile identity", "presence": "M"},
            {"ten": "UE security capability", "giai_thich": "Năng lực thuật toán mật mã và bảo toàn toàn vẹn được hỗ trợ bởi thiết bị UE.", "ts": "TS 24.501 §9.11.3.54", "presence": "O"}
        ]
    elif stt == 30:
        ies = [
            {"ten": "ngKSI", "giai_thich": "Chỉ số tập khóa nhận dạng khóa bảo mật NAS K_amf.", "ts": "TS 24.501 §9.11.3.32", "kieu": "NAS key set identifier", "presence": "M"},
            {"ten": "ABBA", "giai_thich": "Tham số Anti-Bidding down Between Architectures chống tấn công hạ cấp an ninh mạng.", "ts": "TS 24.501 §9.11.3.10", "presence": "M"},
            {"ten": "RAND", "giai_thich": "Số ngẫu nhiên thử thách từ mạng dùng để tạo khóa và tính kết quả xác thực.", "ts": "TS 24.501 §9.11.3.41", "kieu": "RAND", "presence": "O"},
            {"ten": "AUTN", "giai_thich": "Mã xác thực mạng gồm SQN xor AK, AMF và MAC xác thực mạng với UE.", "ts": "TS 24.501 §9.11.3.15", "presence": "O"}
        ]
    elif stt == 36:
        ies = [
            {"ten": "IMEISV", "giai_thich": "Số nhận dạng thiết bị di động quốc tế kèm phiên bản phần mềm theo yêu cầu từ AMF.", "ts": "TS 24.501 §9.11.3.4", "kieu": "5GS mobile identity", "presence": "O"}
        ]
    elif stt == 41:
        ies = [
            {"ten": "AMF UE NGAP ID", "giai_thich": "Định danh duy nhất phân bổ bởi AMF quản lý phiên kết nối của UE trên giao diện NGAP.", "ts": "TS 38.413 §9.3.3.1", "presence": "M"},
            {"ten": "RAN UE NGAP ID", "giai_thich": "Định danh phân bổ bởi trạm gNB định danh kết nối báo hiệu vô tuyến của UE.", "ts": "TS 38.413 §9.3.3.2", "presence": "M"},
            {"ten": "UE Aggregate Maximum Bit Rate", "giai_thich": "Tốc độ bit cực đại tổng hợp cho phép trên tất cả các luồng Non-GBR của UE.", "ts": "TS 38.413 §9.3.1.11", "presence": "C"},
            {"ten": "UESecurityCapabilities", "giai_thich": "Năng lực bảo mật của thiết bị UE được mạng phê chuẩn phục vụ mã hóa.", "ts": "TS 38.413 §9.3.1.86", "presence": "M"},
            {"ten": "SecurityKey", "giai_thich": "Khóa an ninh cơ sở K_gNB chuyển giao từ AMF phục vụ thiết lập bảo mật tầng AS.", "ts": "TS 38.413 §9.3.1.87", "presence": "M"}
        ]
    elif stt == 47:
        ies = [
            {"ten": "5GS registration result", "giai_thich": "Kết quả đăng ký mạng 5GS xác nhận quyền truy cập qua 3GPP hoặc non-3GPP.", "ts": "TS 24.501 §9.11.3.6", "presence": "M"},
            {"ten": "5G-GUTI", "giai_thich": "Định danh tạm thời toàn cầu phân bổ cho UE để bảo mật định danh thuê bao thực SUPI.", "ts": "TS 24.501 §9.11.3.4", "kieu": "5GS mobile identity", "presence": "O"},
            {"ten": "TAI list", "giai_thich": "Danh sách các vùng theo dõi Tracking Area mà UE được phép đăng ký hoạt động.", "ts": "TS 24.501 §9.11.3.9", "kieu": "5GS tracking area identity list", "presence": "O"}
        ]
    elif stt == 62:
        ies = [
            {"ten": "Node ID", "giai_thich": "Định danh duy nhất của nút mạng phát yêu cầu (địa chỉ IPv4/IPv6 hoặc FQDN).", "ts": "TS 29.244 §8.2.38", "presence": "M"},
            {"ten": "Recovery Time Stamp", "giai_thich": "Thời điểm khởi động lại gần nhất của nút mạng nhằm phát hiện sự cố khởi động.", "ts": "TS 29.244 §8.2.65", "presence": "M"}
        ]
    elif stt == 64:
        ies = [
            {"ten": "Node ID", "giai_thich": "Định danh nút mạng điều khiển SMF thiết lập phiên giao tiếp qua giao diện N4.", "ts": "TS 29.244 §8.2.38", "presence": "M"},
            {"ten": "CP F-SEID", "giai_thich": "Định danh phiên F-SEID của phía Control Plane (SMF) cấp phát cho phiên PFCP.", "ts": "TS 29.244 §8.2.37", "kieu": "F-SEID", "presence": "M"},
            {"ten": "Create PDR", "giai_thich": "Tập quy tắc phát hiện gói dữ liệu Packet Detection Rule cấu hình cho UPF.", "ts": "TS 29.244 §7.5.2.2", "presence": "M"},
            {"ten": "Create FAR", "giai_thich": "Tập quy tắc chuyển tiếp gói tin Forwarding Action Rule cấu hình đường truyền tại UPF.", "ts": "TS 29.244 §7.5.2.3", "presence": "M"}
        ]
    elif stt == 65:
        ies = [
            {"ten": "Node ID", "giai_thich": "Định danh nút mạng UPF phản hồi kết quả khởi tạo phiên.", "ts": "TS 29.244 §8.2.38", "presence": "M"},
            {"ten": "Cause", "giai_thich": "Mã nguyên nhân báo kết quả xử lý thành công hoặc lý do từ chối thiết lập phiên.", "ts": "TS 29.244 §8.2.1", "presence": "M"},
            {"ten": "UP F-SEID", "giai_thich": "Định danh phiên gán bởi UPF hoàn tất cặp F-SEID song phương cho phiên dữ liệu.", "ts": "TS 29.244 §8.2.37", "kieu": "F-SEID", "presence": "C"}
        ]
    elif stt == 72:
        ies = [
            {"ten": "AMF UE NGAP ID", "giai_thich": "Định danh duy nhất phân bổ bởi AMF quản lý phiên kết nối của UE trên giao diện NGAP.", "ts": "TS 38.413 §9.3.3.1", "presence": "M"},
            {"ten": "RAN UE NGAP ID", "giai_thich": "Định danh phân bổ bởi trạm gNB định danh kết nối báo hiệu vô tuyến của UE.", "ts": "TS 38.413 §9.3.3.2", "presence": "M"},
            {"ten": "PDU Session Resource Setup List SU Res", "giai_thich": "Danh sách các tài nguyên PDU Session đã được trạm gNB tiếp nhận và phân bổ thành công.", "ts": "TS 38.413 §9.3.4.2", "presence": "O"}
        ]
    elif stt == 90:
        ies = [
            {"ten": "PDU session ID", "giai_thich": "Định danh số hiệu phiên PDU Session đã được giải phóng hoàn tất.", "ts": "TS 24.501 §9.4", "kieu": "PDU session identity", "presence": "M"},
            {"ten": "PTI", "giai_thich": "Chỉ số giao dịch báo hiệu tương ứng với yêu cầu giải phóng phiên từ mạng.", "ts": "TS 24.501 §9.6", "kieu": "Procedure transaction identity", "presence": "M"}
        ]
    elif stt == 91:
        ies = [
            {"ten": "AMF UE NGAP ID", "giai_thich": "Định danh duy nhất phân bổ bởi AMF quản lý phiên kết nối của UE trên giao diện NGAP.", "ts": "TS 38.413 §9.3.3.1", "presence": "M"},
            {"ten": "RAN UE NGAP ID", "giai_thich": "Định danh phân bổ bởi trạm gNB định danh kết nối báo hiệu vô tuyến của UE.", "ts": "TS 38.413 §9.3.3.2", "presence": "M"},
            {"ten": "Cause", "giai_thich": "Lý do đề nghị giải phóng ngữ cảnh (ví dụ User Inactivity không còn truyền dữ liệu).", "ts": "TS 38.413 §9.3.1.1", "presence": "M"},
            {"ten": "PDUSessionResourceListCxtRelReq", "giai_thich": "Danh sách các phiên PDU Session cần đồng thời giải phóng tài nguyên mạng.", "ts": cov_ts, "presence": "O"}
        ]
    elif stt == 92:
        ies = [
            {"ten": "Cause", "giai_thich": "Nguyên nhân ra lệnh giải phóng ngữ cảnh điều khiển do mạng kích hoạt.", "ts": "TS 38.413 §9.3.1.1", "presence": "M"},
            {"ten": "UE_NGAP_IDs", "giai_thich": "Cặp định danh liên kết AMF UE NGAP ID và RAN UE NGAP ID của kết nối UE.", "ts": cov_ts, "presence": "M"}
        ]
    elif stt == 103:
        ies = [
            {"ten": "Report Type", "giai_thich": "Loại báo cáo sự kiện phiên người dùng (Downlink Data Report hoặc Usage Report).", "ts": "TS 29.244 §8.2.21", "presence": "M"},
            {"ten": "Downlink Data Report", "giai_thich": "Báo cáo dữ liệu đường xuống xuất hiện khi có gói tin đầu tiên gửi tới UE đang Idle.", "ts": "TS 29.244 §7.5.8.2", "presence": "C"}
        ]
    elif stt == 104:
        ies = [
            {"ten": "Cause", "giai_thich": "Mã nguyên nhân kết quả xử lý báo cáo phiên (Success hoặc Request Rejected).", "ts": "TS 29.244 §8.2.1", "presence": "M"}
        ]
    elif stt == 106:
        ies = [
            {"ten": "UEPagingIdentity", "giai_thich": "Định danh gọi trang của thiết bị di động (5G-S-TMSI phân bổ tạm thời).", "ts": "TS 38.413 §9.3.3.10", "presence": "M"},
            {"ten": "PagingDRX", "giai_thich": "Chu kỳ chu kỳ thức tỉnh lắng nghe bản tin gọi trang cấu hình cho UE.", "ts": "TS 38.413 §9.3.1.18", "presence": "O"},
            {"ten": "TAIListForPaging", "giai_thich": "Danh sách các vùng Tracking Area cần phát quảng bá gọi trang tìm thiết bị.", "ts": "TS 38.413 §9.3.3.11", "presence": "M"}
        ]
    elif stt in (111, 112, 113, 114, 115, 116, 117, 118):
        ies = [
            {"ten": "measResults.measId", "giai_thich": "Định danh cấu hình đo kiểm đã kích hoạt sự kiện báo cáo.", "ts": "TS 38.331 §6.2.2", "presence": "M"},
            {"ten": "measResults.measResultServingMOList", "giai_thich": "Kết quả đo kiểm chất lượng sóng của đối tượng đo kiểm ô phục vụ.", "ts": "TS 38.331 §6.2.2", "presence": "M"},
            {"ten": "measResults.measResultNeighCells", "giai_thich": "Kết quả đo kiểm tín hiệu của danh sách các ô mạng lân cận kích hoạt sự kiện.", "ts": "TS 38.331 §6.2.2", "presence": "O"}
        ]
    elif stt == 119:
        ies = [
            {"ten": "sourceNG-RANnodeUEXnAPID", "giai_thich": "Định danh UE trên giao diện Xn phía gNB nguồn.", "ts": cov_ts, "presence": "M"},
            {"ten": "Cause", "giai_thich": "Lý do chuyển giao vô tuyến giữa hai trạm gNB.", "ts": cov_ts, "presence": "M"},
            {"ten": "targetCellGlobalID", "giai_thich": "Định danh toàn cầu của ô đích phục vụ tiếp nhận UE.", "ts": cov_ts, "presence": "M"},
            {"ten": "UE Context Information.Source NG-RAN node to Target NG-RAN node Transparent Container", "giai_thich": "Container chứa thông tin ngữ cảnh RRC và bảo mật từ trạm nguồn.", "ts": cov_ts, "presence": "M"}
        ]
    elif stt == 121:
        ies = [
            {"ten": "rrc-TransactionIdentifier", "giai_thich": "Số định danh giao dịch RRC để đối soát yêu cầu và phản hồi cấu hình lại.", "ts": "TS 38.331 §6.2.2", "presence": "M"},
            {"ten": "masterCellGroup(CellGroupConfig).spCellConfig.reconfigurationWithSync", "giai_thich": "Cấu hình đồng bộ hóa ô SpCell phục vụ thủ tục chuyển giao ô mạng handover trong cùng nhóm MCG.", "ts": "TS 38.331 §6.2.2", "presence": "O"}
        ]
    elif stt == 124:
        ies = [
            {"ten": "RAN UE NGAP ID", "giai_thich": "Định danh phiên vô tuyến cấp bởi gNB mục tiêu nhận chuyển giao.", "ts": "TS 38.413 §9.3.3.2", "presence": "M"},
            {"ten": "SourceAMF-UE-NGAP-ID", "giai_thich": "Định danh UE NGAP ID phía nguồn liên kết phiên người dùng trước khi hoán đổi đường dẫn.", "ts": cov_ts, "presence": "M"},
            {"ten": "UserLocationInformation", "giai_thich": "Thông tin vị trí ô mạng mới SpCell của UE phục vụ chuyển mạch luồng.", "ts": "TS 38.413 §9.3.2.1", "presence": "M"},
            {"ten": "UESecurityCapabilities", "giai_thich": "Năng lực bảo mật của thiết bị UE được gNB tiếp nhận cập nhật cho AMF.", "ts": "TS 38.413 §9.3.1.86", "presence": "M"},
            {"ten": "PDUSessionResourceToBeSwitchedDLList", "giai_thich": "Danh sách các luồng PDU Session cần hoán đổi đường truyền dữ liệu xuống gNB mới.", "ts": cov_ts, "presence": "M"}
        ]
    elif stt == 126:
        ies = [
            {"ten": "CP F-SEID", "giai_thich": "Định danh phiên Control Plane chỉ định phiên kết nối cần sửa đổi tham số.", "ts": "TS 29.244 §8.2.37", "kieu": "F-SEID", "presence": "C"},
            {"ten": "Update FAR", "giai_thich": "Quy tắc hành động chuyển tiếp sửa đổi chỉ thị đích truyền dữ liệu mới của gNB mục tiêu.", "ts": "TS 29.244 §7.5.4.3", "presence": "C"}
        ]
    elif stt == 127:
        ies = [
            {"ten": "Cause", "giai_thich": "Mã kết quả phản hồi yêu cầu sửa đổi phiên truyền dữ liệu người dùng.", "ts": "TS 29.244 §8.2.1", "presence": "M"}
        ]
    elif stt == 16:
        for ie in ies:
            if ie["ten"] == "masterCellGroup":
                ie["ts"] = "TS 38.331 §6.3.2"
    elif stt == 181:
        ies = [
            {"ten": "NAS key set identifier", "giai_thich": "Chỉ số nhận dạng tập khóa nhận diện khóa eKSI tạo ra từ xác thực.", "ts": "TS 24.301 §9.9.3.21", "presence": "M"},
            {"ten": "Authentication parameter RAND", "giai_thich": "Số ngẫu nhiên thách thức từ mạng HSS/MME dùng cho thuật toán Milenage tạo khóa xác thực.", "ts": "TS 24.301 §9.9.3.3", "presence": "M"},
            {"ten": "Authentication parameter AUTN", "giai_thich": "Chuỗi mã xác thực mạng gồm mã SQN xor AK và MAC bảo đảm tính xác thực từ mạng gốc.", "ts": "TS 24.301 §9.9.3.2", "presence": "M"}
        ]
    elif stt == 191:
        ies = [
            {"ten": "Session-Id", "giai_thich": "Định danh phiên Diameter duy nhất trên toàn cầu phục vụ kiểm soát giao dịch.", "ts": "RFC 6733 §8.8", "presence": "M"},
            {"ten": "Auth-Session-State", "giai_thich": "Trạng thái duy trì phiên xác thực Diameter (NO_STATE_MAINTAINED).", "ts": "RFC 6733 §8.11", "presence": "M"},
            {"ten": "Origin-Host", "giai_thich": "Tên định danh FQDN của nút mạng gốc phát sinh bản tin (MME).", "ts": "RFC 6733 §6.3", "presence": "M"},
            {"ten": "Origin-Realm", "giai_thich": "Miền mạng của nút mạng gốc gửi yêu cầu xác thực.", "ts": "RFC 6733 §6.4", "presence": "M"},
            {"ten": "Destination-Realm", "giai_thich": "Miền mạng của nút mạng đích xử lý yêu cầu xác thực người dùng.", "ts": "RFC 6733 §6.6", "presence": "M"},
            {"ten": "User-Name", "giai_thich": "Tên thuê bao dạng IMSI phục vụ tra cứu thông tin định tuyến thuê bao.", "ts": "RFC 6733 §8.14", "presence": "M"},
            {"ten": "ULR-Flags", "giai_thich": "Cờ chỉ thị loại cập nhật vị trí thuê bao (Initial-Attach hay S1-Handover).", "ts": "TS 29.272 §7.3.7", "presence": "M"},
            {"ten": "Visited-PLMN-Id", "giai_thich": "Định danh mạng PLMN nơi UE đang truy cập phục vụ kiểm tra vùng roaming.", "ts": "TS 29.272 §7.3.9", "presence": "M"},
            {"ten": "RAT-Type", "giai_thich": "Kiểu công nghệ truy cập vô tuyến của thuê bao (E-UTRAN).", "ts": "TS 29.272 §7.3.13", "presence": "M"}
        ]
    elif stt == 194:
        for ie in ies:
            if "Sender F-TEID" in ie["ten"]:
                ie["presence"] = "C"
    elif stt == 201:
        ies = [
            {"ten": "EPS attach result", "giai_thich": "Kết quả tiếp nhận kết nối mạng (Combined EPS/IMSI attach hoặc EPS only).", "ts": "TS 24.301 §9.9.3.10", "presence": "M"},
            {"ten": "T3412 value", "giai_thich": "Giá trị bộ đếm chu kỳ cập nhật vùng theo dõi Tracking Area định kỳ.", "ts": "TS 24.301 §9.9.3.16", "presence": "M"},
            {"ten": "TAI list", "giai_thich": "Danh sách các mã nhận dạng vùng Tracking Area được phép hoạt động của UE.", "ts": "TS 24.301 §9.9.3.33", "kieu": "Tracking area identity list", "presence": "M"},
            {"ten": "ESM message container", "giai_thich": "Bản tin tầng quản lý phiên ESM lồng ghép (Activate default EPS bearer context request).", "ts": "TS 24.301 §9.9.3.15", "presence": "M"},
            {"ten": "GUTI", "giai_thich": "Định danh tạm thời toàn cầu EPS phân bổ cho UE.", "ts": "TS 24.301 §9.9.3.12", "kieu": "EPS mobile identity", "presence": "O"}
        ]
    elif stt == 206:
        ies = [
            {"ten": "ESM message container", "giai_thich": "Bản tin tầng quản lý phiên ESM phản hồi (Activate default EPS bearer context accept).", "ts": "TS 24.301 §9.9.3.15", "presence": "M"}
        ]
    elif stt == 208:
        ies = [
            {"ten": "Bearer Contexts to be modified", "giai_thich": "Danh sách ngữ cảnh EPS Bearer cần sửa đổi (F-TEID người dùng hoặc mức QoS).", "ts": "TS 29.274 §7.2.7", "presence": "C"}
        ]
    elif stt == 226:
        for ie in ies:
            if "MM Context" in ie["ten"]:
                ie["presence"] = "C"
    elif stt == 233:
        ies = [
            {"ten": "measConfig.measGapConfig", "giai_thich": "Cấu hình chu kỳ đo kiểm khe hổng thời gian Measurement Gap trong bản tin RRCConnectionReconfiguration.", "ts": "TS 36.331 §6.3.5", "presence": "O"}
        ]
    elif stt == 239:
        for ie in ies:
            if ie["ten"] == "E-UTRAN CGI":
                ie["ts"] = "TS 36.413 §9.2.1.38"
                ie["presence"] = "M"
    elif stt == 245:
        for ie in ies:
            if "Transparent Container" in ie["ten"]:
                ie["ts"] = "TS 36.413 §9.2.1.8"
                ie["kieu"] = "Target eNB to Source eNB Transparent Container"
                ie["presence"] = "M"
    elif stt == 258:
        for ie in ies:
            if "Linked" in ie["ten"]:
                ie["presence"] = "M"
                ie["ts"] = "TS 24.301 §9.9.4.6"
        has_linked = any(ie["ten"] == "Linked EPS Bearer ID" for ie in ies)
        if not has_linked:
            ies.append({
                "ten": "Linked EPS Bearer ID",
                "giai_thich": "Định danh EPS Bearer mặc định liên kết với bearer chuyên dụng này.",
                "ts": "TS 24.301 §9.9.4.6",
                "presence": "M"
            })
    elif stt == 264:
        for ie in ies:
            if "E-RAB Setup List" in ie["ten"]:
                ie["presence"] = "O"
    elif stt == 279:
        for ie in ies:
            if "E-RAB Release List" in ie["ten"]:
                ie["presence"] = "O"

    # Automated presence resolution for RRC
    if proto in ("NR RRC", "LTE RRC"):
        mod = NR if proto == "NR RRC" else LTE
        for ie in ies:
            pres = resolve_rrc_presence(mod, cov["ten"], ie["ten"])
            if pres:
                ie["presence"] = pres
            elif "presence" not in ie:
                ie["presence"] = "M"
    # Automated presence resolution for AP (NGAP, S1AP, XnAP, X2AP)
    elif proto in AP_PROTO:
        contents, const = AP_PROTO[proto]
        ids = ap_id_names(const)
        sname, root = ap_ie_set(contents, cov["ten"])
        if root is not None:
            ap_table = {norm(ids.get(r["id"], str(r["id"]))): (ids.get(r["id"], str(r["id"])), PMAP.get(r["presence"], r["presence"])) for r in root}
            for ie in ies:
                hit = ap_table.get(norm(ie["ten"]))
                if hit is not None:
                    ie["presence"] = hit[1]
                elif "presence" not in ie:
                    ie["presence"] = "M"
        else:
            for ie in ies:
                if "presence" not in ie:
                    ie["presence"] = "M"
    else:
        # Check data/ie_tables
        spec, sec = extract_spec_sec(cov_ts)
        table_key = f"{spec}_{sec}" if spec and sec else None
        if table_key and table_key in IE_TABLES:
            ref_table = IE_TABLES[table_key].get("ie", {})
            for ie in ies:
                if ie["ten"] in ref_table:
                    ie["presence"] = ref_table[ie["ten"]]
                elif "presence" not in ie:
                    ie["presence"] = "M"
        else:
            for ie in ies:
                if "presence" not in ie:
                    ie["presence"] = "M"

    for ie in ies:
        if "presence" not in ie or not ie["presence"]:
            ie["presence"] = "M"

    # Enforce TOC verification on ie.ts
    for ie in ies:
        ie["ts"] = verify_ie_ts(cov_ts, ie)

    # Backward compatibility: populate ie_bat_buoc with top-level mandatory fields
    if proto in ("NR RRC", "LTE RRC"):
        mod = NR if proto == "NR RRC" else LTE
        effective_msg = "RRCConnectionReconfiguration" if cov["ten"] == "Measurement Gap Pattern Configuration" else cov["ten"]
        ts_types = types_for(mod, effective_msg)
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
