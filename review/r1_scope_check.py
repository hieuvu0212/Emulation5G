"""Review 1 - các phép đo phụ cho phần phạm vi/kế hoạch:
  (a) NR SIB2..SIB5 thực sự chứa gì (đọc thẳng ASN.1 TS 38.331 trong pycrate) - đối chiếu nhãn COVERAGE dòng 4..7
  (b) Tên các bản tin LTE RRC trên DL-CCCH - đối chiếu COVERAGE dòng 138
  (c) Thời gian import pycrate (ảnh hưởng tiêu chí "< 3 s")
  (d) RSRP theo đúng công thức PLAN §4.2 tại 50 m và 1000 m - đối chiếu TASKS 0.5
  (e) Chọn ngẫu nhiên 10 dòng COVERAGE để spot-check (seed cố định để chạy lại ra cùng kết quả)

Chạy:  review/.venv/Scripts/python.exe review/r1_scope_check.py
"""
import math, os, random, re, subprocess, sys, time

PY = sys.executable
def timed_import(mod):
    t = time.perf_counter()
    subprocess.run([PY, '-c', f'import {mod}'], check=True)
    return time.perf_counter() - t

print("(c) thời gian import trong tiến trình mới (lần 2, đã có .pyc):")
for mod in ['pycrate_asn1dir.RRCNR', 'pycrate_asn1dir.NGAP', 'pycrate_asn1dir.RRCLTE', 'pycrate_asn1dir.S1AP',
            'pycrate_mobile.NAS5G']:
    timed_import(mod)
    print(f"    {mod:28s} {timed_import(mod):.2f} s")

from pycrate_asn1dir import RRCNR, RRCLTE
NR = RRCNR.NR_RRC_Definitions
print("\n(a) trường gốc của NR SIB2..SIB5 (TS 38.331 ASN.1 trong pycrate):")
for n in ['SIB2', 'SIB3', 'SIB4', 'SIB5']:
    print(f"    {n}: {list(getattr(NR, n)._cont.keys())[:6]}")

LTE = RRCLTE.EUTRA_RRC_Definitions
print("\n(b) LTE DL-CCCH-MessageType c1:", list(LTE.DL_CCCH_MessageType._cont['c1']._cont.keys()))
print("    LTE SIB6/SIB7 tồn tại:", hasattr(LTE, 'SystemInformationBlockType6'), hasattr(LTE, 'SystemInformationBlockType7'))

print("\n(d) RSRP theo công thức PLAN §4.2 (Ptx 46 dBm / 273 PRB x 12 RE, fc 2.55 GHz, hBS 25, hUE 1.5, Gtx 0, không shadowing):")
p_re = 46 - 10 * math.log10(273 * 12)
for d2 in (50, 1000):
    d3 = math.hypot(d2, 25 - 1.5)
    los = 28.0 + 22.0 * math.log10(d3) + 20 * math.log10(2.55)
    nlos_plan = 13.54 + 39.03 * math.log10(d3) + 20 * math.log10(2.55)    # hệ số PLAN ghi
    nlos_std = 13.54 + 39.08 * math.log10(d3) + 20 * math.log10(2.55)     # TR 38.901 Bảng 7.4.1-1
    print(f"    d2D={d2:5d} m: PL_LOS={los:6.1f}  PL_NLOS(PLAN 39.03)={nlos_plan:6.1f}  PL_NLOS(38.901 39.08)={nlos_std:6.1f}"
          f"  -> RSRP(max)={p_re - max(los, nlos_plan):6.1f} dBm, RSRP(chỉ LOS)={p_re - los:6.1f} dBm")

print("\n(e) 10 dòng COVERAGE chọn ngẫu nhiên (random.seed(20261031)):")
rows = []
for line in open(os.path.join(os.path.dirname(__file__), '..', 'COVERAGE.md'), encoding='utf8'):
    m = re.match(r'\|\s*(\d+)\s*\|\s*([^|]+)\|\s*([^|]+)\|\s*([^|]+)\|', line)
    if m: rows.append((int(m[1]), m[2].strip(), m[3].strip(), m[4].strip()))
print(f"    tổng số dòng bản tin: {len(rows)}")
random.seed(20261031)
for r in sorted(random.sample(rows, 10)):
    print("   ", r)
