"""Review 10 - đột biến cho T0.2b (H1..H12): air.py và channel.py, chạy tests/test_t0_2b_air_rach.py.
Chạy: review/.venv/Scripts/python.exe review/t02e_mutations.py   (~1 phút)
Chuỗi không còn trong code -> in "KHÔNG ÁP ĐƯỢC", không tính là bắt được.
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
A, C = os.path.join('emu5g', 'radio', 'air.py'), os.path.join('emu5g', 'radio', 'channel.py')
MUTS = [
 ("H1 phát lại Msg1 ngay, không chờ backoff", A,
  "                self.local_clock.call_later(\n                    backoff_ms,",
  "                self.local_clock.call_later(\n                    0,"),
 ("H2 backoff cố định 0 ms bỏ qua mạng", A,  # Review 12: dòng cũ đọc backoff_ms của Msg4 phải bị xóa, nhắm vào bước chọn ngẫu nhiên
  "self._rng.randint(0, int(backoff_ms))", "0"),
 ("H3 ngưỡng nhạy thu >= thành >", C,
  "return rsrp_dbm >= sensitivity_threshold_dbm", "return rsrp_dbm > sensitivity_threshold_dbm"),
 ("H4 bỏ kẹp d2D tối thiểu 10 m", A,
  "d2d_m = max(d2d_m, 10.0)", "d2d_m = d2d_m"),
 ("H5 PL_NLOS bỏ max(PL_LOS, PL'_NLOS)", C,
  "pl_nlos = max(pl_los, pl_nlos_prime)", "pl_nlos = pl_nlos_prime"),
 ("H6 PL_LOS đoạn 1 hệ số 22 thành 20", C,
  "pl_los = 28.0 + 22.0 * math.log10(d3d_m)", "pl_los = 28.0 + 20.0 * math.log10(d3d_m)"),
 ("H7 RAR gửi cho mọi UE, không theo bảng tranh chấp", A,
  "            contending_ues = self._prach_records.get(key, [])",
  "            contending_ues = [k for k, v in self._entities.items() if v['type'] == 'ue']"),
 ("H8 UE coi mọi Msg4 là thắng", A,
  "            if rx_contention_id == self.ue_identity:", "            if True:"),
 ("H9 UE không cấp C-RNTI khi thắng", A,
  "                self.c_rnti = self.tc_rnti", "                pass"),
 ("H10 hết backoff không phát lại", A,
  "        if self.state == \"BACKOFF\":", "        if False:"),
 ("H11 Air không chuyển Msg1 tới gNB", A,
  "        key = (pci, slot, preamble_idx)\n        with self._lock:\n            if key not in self._prach_records:\n                self._prach_records[key] = []\n            self._prach_records[key].append(ue_id)\n\n            gnb_id = self._pci_to_gnb.get(pci)\n            if gnb_id and gnb_id in self._entities:",
  "        key = (pci, slot, preamble_idx)\n        with self._lock:\n            if key not in self._prach_records:\n                self._prach_records[key] = []\n            self._prach_records[key].append(ue_id)\n\n            gnb_id = self._pci_to_gnb.get(pci)\n            if False:"),
 ("H12 bỏ giới hạn kích thước khung", A,
  "        if length > 10 * 1024 * 1024:", "        if False:"),
]
caught = skipped = 0
for name, rel, old, new in MUTS:
    d = tempfile.mkdtemp()
    for x in ('emu5g', 'tests'): shutil.copytree(os.path.join(ROOT, x), os.path.join(d, x), ignore=shutil.ignore_patterns('__pycache__'))
    for f in ('pytest.ini', 'radio_config.yaml'): shutil.copy(os.path.join(ROOT, f), d)
    p = os.path.join(d, rel); s = open(p, encoding='utf8').read()
    if old not in s:
        skipped += 1
        print(f"  [KHÔNG ÁP ĐƯỢC] {name}", flush=True)
        shutil.rmtree(d, ignore_errors=True); continue
    open(p, 'w', encoding='utf8').write(s.replace(old, new, 1))
    try:
        r = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-x', '-p', 'no:cacheprovider', 'tests/test_t0_2b_air_rach.py'],
                           cwd=d, capture_output=True, text=True, encoding='utf8', env=dict(os.environ, PYTHONIOENCODING='utf-8'), timeout=120)
        last = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-200:]
        ok = r.returncode != 0
    except subprocess.TimeoutExpired:
        last, ok = "treo > 120 s", True
    caught += ok
    print(f"  [{'BẮT ĐƯỢC' if ok else 'LỌT    '}] {name:48s} -> {last}", flush=True)
    shutil.rmtree(d, ignore_errors=True)
print(f"  Tổng: test bắt được {caught}/{len(MUTS)} đột biến" + (f" ({skipped} không áp được)" if skipped else ""))
