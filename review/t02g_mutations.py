"""Review 12 - đột biến nhắm vào code T0.2b mới của commit 4713e0f (J1..J12), chạy tests/test_t0_2b_air_rach.py.
Chạy: review/.venv/Scripts/python.exe review/t02g_mutations.py   (~1 phút)
Chuỗi không còn trong code -> in "KHÔNG ÁP ĐƯỢC", không tính là bắt được.
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
A = os.path.join('emu5g', 'radio', 'air.py')
MUTS = [
 ("J1 hết ra-ResponseWindow không làm gì",
  "            self._rar_window_timer_handle = None\n            self.contention_failed = True\n            self.had_contention_failure = True\n            self._start_backoff()",
  "            self._rar_window_timer_handle = None"),
 ("J2 ra-ResponseWindow dài gấp 100",
  "                    self.ra_response_window_ms,\n", "                    self.ra_response_window_ms * 100,\n"),
 ("J3 preambleTransMax lệch một (> thành >=)",
  "if self.preamble_trans_counter > self.preamble_trans_max:", "if self.preamble_trans_counter >= self.preamble_trans_max:"),
 ("J4 không bao giờ báo RA_PROBLEM",
  "if self.preamble_trans_counter > self.preamble_trans_max:", "if False:"),
 ("J5 PREAMBLE_TRANSMISSION_COUNTER khởi tạo 0",
  "self.preamble_trans_counter: int = 1", "self.preamble_trans_counter: int = 0"),
 ("J6 BI sai giữ PREAMBLE_BACKOFF cũ",
  "                    self.preamble_backoff_ms = 0\n                    self._has_rar_bi = False",
  "                    self._has_rar_bi = False"),
 ("J7 nhận bi kiểu bool (True -> 10 ms)",
  "isinstance(bi, int) and not isinstance(bi, bool) and", "isinstance(bi, int) and"),
 ("J8 RNG không theo ue_id (mọi UE cùng chuỗi)",
  "ue_seed = base_seed ^ (zlib.crc32(self.ue_id.encode(\"utf-8\")) & 0xFFFFFFFF)", "ue_seed = base_seed"),
 ("J9 quảng bá gửi thẳng, bỏ hàng đợi",
  "            self._enqueue_msg(sock, m, m.get(\"target_ue\"))", "            send_framed_msg(sock, m)"),
 ("J10 lỗi gửi giữa khung không đóng kết nối",
  "                logger.debug(f\"Send error to {addr}: {e}, closing socket\")\n                try:\n                    sock.close()",
  "                logger.debug(f\"Send error to {addr}: {e}, closing socket\")\n                try:\n                    pass"),
 ("J11 UE đọc config theo thư mục hiện hành",
  "cfg_file = config_path or DEFAULT_CONFIG_PATH", "cfg_file = config_path or \"radio_config.yaml\""),
 ("J12 hàng đợi đầy không đóng kết nối treo",
  "                logger.warning(f\"Send queue full for {eid}, closing hung connection\")\n                try:\n                    sock.close()",
  "                logger.warning(f\"Send queue full for {eid}, closing hung connection\")\n                try:\n                    pass"),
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
