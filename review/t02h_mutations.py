"""Review 13 - đột biến nhắm vào phần sửa của commit 4dd0305 (K1..K7), chạy tests/test_t0_2b_air_rach.py.
Chạy: review/.venv/Scripts/python.exe review/t02h_mutations.py   (~1 phút)
Chuỗi không còn trong code -> in "KHÔNG ÁP ĐƯỢC", không tính là bắt được.
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
A = os.path.join('emu5g', 'radio', 'air.py')
NL = chr(10)
MUTS = [
 ("K1 khởi tạo RA không đặt lại bộ đếm",
  "            self.preamble_trans_counter = 1" + NL + "            self.preamble_backoff_ms = 0" + NL,
  "            self.preamble_backoff_ms = 0" + NL),
 ("K2 khởi tạo RA không đặt lại PREAMBLE_BACKOFF",
  "            self.preamble_backoff_ms = 0" + NL + "            self._has_rar_bi = False" + NL + "            self.retransmissions = 0",
  "            self._has_rar_bi = False" + NL + "            self.retransmissions = 0"),
 ("K3 hết backoff gọi lại start_rach (bộ đếm về 1)",
  "self._transmit_msg1(preamble_index=new_preamble, slot=slot)",
  "self.start_rach(preamble_index=new_preamble, slot=slot, ue_identity=self.ue_identity)"),
 ("K4 Msg3 nhận từ gNB",
  'if sender_type != "ue":' + NL + '                logger.warning(f"Rejecting MSG3',
  'if False:' + NL + '                logger.warning(f"Rejecting MSG3'),
 ("K5 UNICAST giữ source_id tự khai",
  '            msg["source_id"] = sender_id' + NL + '            self._handle_unicast(msg)',
  '            self._handle_unicast(msg)'),
 ("K6 đường dẫn tương đối tính theo thư mục hiện hành",
  "    return os.path.join(PROJECT_ROOT, path)", "    return path"),
 ("K7 Msg4 không kiểm trạng thái WAIT_MSG4",
  '                if self.state != "WAIT_MSG4":' + NL + '                    return' + NL + '                if rx_tc_rnti',
  '                if rx_tc_rnti'),
]
caught = skipped = 0
for name, old, new in MUTS:
    d = tempfile.mkdtemp()
    for x in ('emu5g', 'tests'): shutil.copytree(os.path.join(ROOT, x), os.path.join(d, x), ignore=shutil.ignore_patterns('__pycache__'))
    for f in ('pytest.ini', 'radio_config.yaml'): shutil.copy(os.path.join(ROOT, f), d)
    p = os.path.join(d, A); s = open(p, encoding='utf8').read()
    if old not in s:
        skipped += 1
        print(f"  [KHÔNG ÁP ĐƯỢC] {name}", flush=True)
        shutil.rmtree(d, ignore_errors=True); continue
    open(p, 'w', encoding='utf8').write(s.replace(old, new, 1))
    try:
        r = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-x', '-p', 'no:cacheprovider', 'tests/test_t0_2b_air_rach.py'],
                           cwd=d, capture_output=True, text=True, encoding='utf8', env=dict(os.environ, PYTHONIOENCODING='utf-8'), timeout=180)
        last = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-200:]
        ok = r.returncode != 0
    except subprocess.TimeoutExpired:
        last, ok = "treo > 180 s", True
    caught += ok
    print(f"  [{'BẮT ĐƯỢC' if ok else 'LỌT    '}] {name:44s} -> {last}", flush=True)
    shutil.rmtree(d, ignore_errors=True)
print(f"  Tổng: test bắt được {caught}/{len(MUTS)} đột biến" + (f" ({skipped} không áp được)" if skipped else ""))
