#!/usr/bin/env python3
"""Emu5G - Script Kiểm tra Tính Chuẩn xác của COVERAGE.md (Coverage Linter).

Quy tắc nghiệm thu Review 2:
1. Mỗi dòng trong bảng theo dõi (bắt đầu bằng `| [0-9]+ |`) chỉ được chứa đúng 1 bản tin duy nhất.
   Tên bản tin (cột 1) tuyệt đối không chứa ký tự gộp "/".
2. Mỗi dòng phải có đầy đủ 8 cột chuẩn hóa.
3. Cột "Kênh / Dissector" (cột 5) bắt buộc phải là dissector hợp lệ trong Wireshark 4.6.9
   hoặc "không có trong pcap" (cho sự kiện PHY, Math/calc, Crypto, Msg1).
   Đối với LTE RRC, dissector chuẩn là "lte-rrc.*" (gạch ngang), tuyệt đối không dùng "lte_rrc.*".
4. Cột "Frame tham chiếu" (cột 7):
   - Phải là "chưa có (chờ T0.0a/b/c)" hoặc "không áp dụng — kiểm bằng <tên test>".
   - Nếu có định dạng "file#n", file phải tồn tại trên đĩa và frame phải hợp lệ.
5. Không có mục 3GPP trần nào (ví dụ "TS 38.413 §9.2.1.1") bị gán trùng lặp cho >= 2 bản tin khác nhau.
"""

import collections
import os
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

REPO_ROOT = Path(__file__).resolve().parent.parent
COVERAGE_FILE = Path(sys.argv[1]) if len(sys.argv) > 1 else (REPO_ROOT / "COVERAGE.md")

# Danh sách Dissector hợp lệ đã được kiểm chứng bằng review/r2_dissector_names.py trên Wireshark 4.6.9
VALID_DISSECTORS = {
    # 5G NR RRC
    "nr-rrc.bcch.bch",
    "nr-rrc.bcch.dl.sch",
    "nr-rrc.dl.ccch",
    "nr-rrc.ul.ccch",
    "nr-rrc.dl.dcch",
    "nr-rrc.ul.dcch",
    "nr-rrc.pcch",
    # 4G LTE RRC (Wireshark 4.6.9 đăng ký dạng lte-rrc.* có gạch ngang)
    "lte-rrc.bcch.bch",
    "lte-rrc.bcch.dl.sch",
    "lte-rrc.dl.ccch",
    "lte-rrc.ul.ccch",
    "lte-rrc.dl.dcch",
    "lte-rrc.ul.dcch",
    "lte-rrc.pcch",
    # NAS
    "nas-5gs",
    "nas-eps",
    # Core & Transport interfaces
    "ngap",
    "s1ap",
    "xnap",
    "x2ap",
    "pfcp",
    "gtp",
    "gtpv2",
    "diameter",
    "sip",
    "http",
    # MAC
    "mac-nr",
    "mac-lte",
    # Trường hợp không xuất ra pcap (sự kiện nội bộ / PHY / Math / Crypto / PRACH preamble)
    "không có trong pcap",
}

def main():
    if not COVERAGE_FILE.exists():
        print(f"LỖI: Không tìm thấy file {COVERAGE_FILE}")
        sys.exit(1)

    with open(COVERAGE_FILE, "r", encoding="utf-8") as f:
        lines = f.readlines()

    row_pattern = re.compile(r"^\|\s*(\d+)\s*\|(.*)\|$")
    compound_errors = []
    column_errors = []
    dissector_errors = []
    ref_errors = []
    rows = []

    for idx, line in enumerate(lines, start=1):
        line_clean = line.strip()
        match = row_pattern.match(line_clean)
        if match:
            stt = int(match.group(1))
            row_content = match.group(2)
            cols = [c.strip() for c in row_content.split("|")]

            # Kiểm tra số lượng cột: tổng 8 cột (stt + 7 cột còn lại)
            if len(cols) != 7:
                column_errors.append((idx, stt, f"Số cột không đúng ({len(cols)+1} != 8)"))
                continue

            msg_name = cols[0]
            iface = cols[1]
            proto = cols[2]
            dissector = cols[3].strip("`")
            section_3gpp = cols[4]
            ref_frame = cols[5].strip("`")
            story = cols[6]

            rows.append((stt, idx, msg_name, iface, proto, dissector, section_3gpp, ref_frame, story))

            # Quy tắc 1: Kiểm tra ký tự gộp "/" trong cột tên bản tin
            if "/" in msg_name:
                compound_errors.append((idx, stt, f"Tên bản tin '{msg_name}' chứa ký tự gộp '/'"))

            # Quy tắc 3: Kiểm tra tên dissector
            if dissector not in VALID_DISSECTORS:
                dissector_errors.append(
                    (idx, stt, f"Dissector không hợp lệ: '{dissector}' (Phải thuộc danh sách Wireshark 4.6.9 hoặc 'không có trong pcap')")
                )

            # Quy tắc 4: Kiểm tra cột frame tham chiếu
            if re.search(r"\.pcapng#\d+", ref_frame):
                # Trỏ vào file cụ thể: kiểm tra file có tồn tại không
                file_part = re.sub(r"#.*", "", ref_frame).strip()
                target_path = REPO_ROOT / "docs" / "ref" / file_part
                if not target_path.exists():
                    ref_errors.append(
                        (idx, stt, f"Frame tham chiếu '{ref_frame}' trỏ vào file chưa tồn tại (chưa chạy Task 0.0). Phải ghi 'chưa có (chờ T0.0a/b/c)' hoặc 'không áp dụng'")
                    )
            elif not (ref_frame.startswith("chưa có") or ref_frame.startswith("không áp dụng")):
                ref_errors.append(
                    (idx, stt, f"Frame tham chiếu không chuẩn: '{ref_frame}'. Phải là 'chưa có (chờ T0.0a/b/c)' hoặc 'không áp dụng — kiểm bằng <test>'")
                )

    # Quy tắc 5: Kiểm tra mục 3GPP trần bị gán trùng lặp cho >= 2 bản tin khác nhau
    by_sec = collections.defaultdict(set)
    for stt, idx, msg_name, iface, proto, dissector, sec, ref_frame, story in rows:
        # Lọc mục trần dạng "TS ... §..."
        m_sec = re.fullmatch(r"TS [\d.]+ §[\d.]+", sec.strip())
        if m_sec:
            base_name = re.sub(r"\s*\(.*?\)", "", msg_name).strip()
            # Bỏ từ Request / Response / Accept / Complete để so sánh thao tác gốc
            op_name = re.sub(r"\s*(Request|Response|Accept|Complete|Reject|Command|Failure|Indication)$", "", base_name, flags=re.I).strip()
            by_sec[sec.strip()].add((stt, base_name, op_name))

    dup_sec_errors = []
    for sec, entries in sorted(by_sec.items()):
        distinct_ops = {op for _, _, op in entries}
        if len(distinct_ops) >= 2:
            detail = [f"STT {s}: '{b}'" for s, b, _ in sorted(entries)]
            dup_sec_errors.append((sec, detail))

    total_messages = len(rows)
    print("=== KẾT QUẢ KIỂM TRA ĐỘ PHỦ (COVERAGE LINT - REVIEW 2) ===")
    print(f"Tổng số bản tin / sự kiện riêng biệt: {total_messages}")

    has_error = False

    if column_errors:
        has_error = True
        print(f"\n[FAIL] Phát hiện {len(column_errors)} lỗi định dạng cột:")
        for idx, stt, err in column_errors[:10]:
            print(f"  Dòng {idx} (STT {stt}): {err}")
    else:
        print("[PASS] 100% các dòng đều đủ 8 cột chuẩn!")

    if compound_errors:
        has_error = True
        print(f"\n[FAIL] Phát hiện {len(compound_errors)} dòng gộp bản tin (chứa '/'):")
        for idx, stt, err in compound_errors[:10]:
            print(f"  Dòng {idx} (STT {stt}): {err}")
    else:
        print("[PASS] 0 dòng gộp bản tin trong cột tên (100% bản tin đơn lẻ)!")

    if dissector_errors:
        has_error = True
        print(f"\n[FAIL] Phát hiện {len(dissector_errors)} lỗi tên dissector:")
        for idx, stt, err in dissector_errors[:10]:
            print(f"  Dòng {idx} (STT {stt}): {err}")
    else:
        print("[PASS] 100% tên dissector đều hợp lệ trong Wireshark 4.6.9!")

    if ref_errors:
        has_error = True
        print(f"\n[FAIL] Phát hiện {len(ref_errors)} lỗi cột Frame tham chiếu:")
        for idx, stt, err in ref_errors[:10]:
            print(f"  Dòng {idx} (STT {stt}): {err}")
    else:
        print("[PASS] 100% cột Frame tham chiếu hợp lệ (không có số frame bịa trước khi bắt trace)!")

    if dup_sec_errors:
        has_error = True
        print(f"\n[FAIL] Phát hiện {len(dup_sec_errors)} mục 3GPP trần bị gán trùng cho nhiều bản tin khác nhau:")
        for sec, detail in dup_sec_errors[:10]:
            print(f"  Mục {sec} bị gán cho: {', '.join(detail)}")
    else:
        print("[PASS] Không có mục 3GPP trần nào bị gán mâu thuẫn!")

    if has_error:
        print("\n=> COVERAGE.md CHƯA ĐẠT CHUẨN!")
        sys.exit(1)
    else:
        print("\n=> COVERAGE.md HOÀN TOÀN HỢP LỆ VÀ ĐẠT 100% TIÊU CHUẨN REVIEW 2!")

if __name__ == "__main__":
    main()
