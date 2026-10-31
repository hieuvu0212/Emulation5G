"""Review 2 - đo COVERAGE.md bản sửa: số dòng, STT liên tục, dòng gộp kiểu khác "/", cột frame tham chiếu,
và các bản tin bắt buộc có mặt hay không.  Chạy: review/.venv/Scripts/python.exe review/r2_coverage_check.py
"""
import os, re, collections
rows = []
for ln, line in enumerate(open(os.path.join(os.path.dirname(__file__), '..', 'COVERAGE.md'), encoding='utf8'), 1):
    m = re.match(r'^\|\s*(\d+)\s*\|(.*)\|\s*$', line.strip())
    if m:
        cols = [c.strip() for c in m[2].split('|')]
        rows.append((int(m[1]), ln, cols))
print("số dòng:", len(rows))
stt = [r[0] for r in rows]
print("STT liên tục 1..N:", stt == list(range(1, len(rows) + 1)), "| trùng:", [k for k, v in collections.Counter(stt).items() if v > 1][:10])

print("\n(a) tên bản tin vẫn gộp bằng ký hiệu khác '/':")
pat = re.compile(r'\s(và|hoặc|&|\+)\s|,\s|–|\bor\b|\band\b', re.I)
hits = [(r[0], r[2][0]) for r in rows if pat.search(r[2][0])]
for h in hits: print("   ", h)
print("    tổng:", len(hits))

print("\n(b) cột 'Frame tham chiếu':")
refs = [r[2][5] for r in rows]
files = collections.Counter(re.sub(r'#.*', '', x).strip('` ') for x in refs)
print("    file được trỏ tới:", dict(files))
print("    docs/ref tồn tại:", os.path.isdir(os.path.join(os.path.dirname(__file__), '..', 'docs', 'ref')))
for r in rows:
    if r[2][2] in ('PHY Event', 'Math Event') or r[2][3].strip('`') == 'calc':
        print(f"    STT {r[0]:3d} {r[2][0][:55]:55s} giao thức={r[2][2]:10s} -> {r[2][5]}")
nums = [int(m) for x in refs for m in re.findall(r'#(\d+)', x)]
print("    số frame có phải đúng = STT (đánh số máy móc)?",
      sum(1 for r in rows if re.search(r'#(\d+)', r[2][5]) and int(re.search(r'#(\d+)', r[2][5])[1]) == r[0]), "/", len(rows))

print("\n(c) bản tin bắt buộc (tìm theo từ khóa trong cột tên):")
need = {
 'LTE SIB4': r'LTE.*SIB4|SIB4.*LTE|SystemInformationBlockType4', 'LTE SIB5': r'LTE.*SIB5|SIB5.*LTE|SystemInformationBlockType5',
 'LTE SIB6': r'SIB6', 'LTE SIB7': r'SIB7', 'LTE PSS/SSS': r'LTE.*(PSS|SSS)|(PSS|SSS).*LTE', 'LTE S/R': r'LTE.*(Tiêu chuẩn|Criterion)',
 'A1': r'\bA1\b', 'A2': r'\bA2\b', 'A4': r'\bA4\b', 'A5': r'\bA5\b', 'A6': r'\bA6\b', 'B1': r'\bB1\b', 'B2': r'\bB2\b',
 'LTE MeasurementReport': r'MeasurementReport.*(LTE|4G)|(LTE|4G).*MeasurementReport', 'Measurement Gap': r'[Gg]ap',
 'IMS REGISTER 4G': r'REGISTER', '401': r'401', 'Activate Dedicated EPS Bearer': r'Activate Dedicated',
 'Rx AAR': r'AAR', 'Gx RAR': r'RAR', 'UECapabilityInfoIndication (S1AP)': r'UECapabilityInfoIndication',
 'UERadioCapabilityInfoIndication': r'UERadioCapabilityInfoIndication', 'Nsmf UpdateSMContext': r'UpdateSMContext',
 'PFCP Session Deletion': r'Deletion', 'RRCConnectionRelease': r'RRCConnectionRelease', 'Release Access Bearers': r'Release Access Bearers',
 'X2AP UEContextRelease': r'X2AP.*UEContextRelease', 'HandoverNotify': r'HandoverNotify', 'SUCI ECIES': r'ECIES|SUCI',
 'Security Mode Reject': r'Security Mode Reject|SecurityModeReject', 'RRCConnectionReestablishment (DL)': r'^RRCConnectionReestablishment$|RRCConnectionReestablishment\b(?!Request|Complete|Reject)',
}
for k, p in need.items():
    m = [r[0] for r in rows if re.search(p, r[2][0])]
    print(f"    {k:36s} {'CÓ  ' if m else 'THIẾU'} {m[:6]}")

print("\n(d) cùng một mục 3GPP (không kèm tên bản tin) bị gán cho >= 2 bản tin khác nhau:")
by = collections.defaultdict(set)
for s, ln, c in rows:
    sec = c[4]
    if re.fullmatch(r'TS [\d.]+ §[\d.]+', sec):          # chỉ xét mục trần, không có tên bản tin phía sau
        base = re.sub(r'\s*\(.*?\)', '', c[0]).strip()
        by[sec].add((s, base))
dup = {k: v for k, v in by.items() if len({b for _, b in v}) >= 2}
for k, v in sorted(dup.items()):
    print(f"    {k:24s} -> {sorted(v)}")
print("    tổng số mục bị gán trùng:", len(dup))
