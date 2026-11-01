"""Review 9 - đột biến thay cho D12, D14, E8, E13, F10 (chuỗi cũ đã mất sau Review 8) và vài đường code mới (G1..G9).
Chạy: review/.venv/Scripts/python.exe review/t02d_mutations.py   (~4 phút)
Chuỗi không còn trong code -> in "KHÔNG ÁP ĐƯỢC", không tính là bắt được.
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
MUTS = [
 ("G1 (thay D12) grant() không gửi GRANT",
  "            try:\n                client_sock.sendall(f\"GRANT {hint}",
  "            try:\n                (lambda *a: None)(f\"GRANT {hint}"),
 ("G2 (thay D14) grant() không tiến giờ",
  "                self.clock.step(delta_ms)\n            return True", "                pass\n            return True"),
 ("G3 (thay E8) step() không khôi phục pause",
  "            finally:\n                self._paused = was_paused", "            finally:\n                pass"),
 ("G4 (thay E13) không bao giờ thoát fallback",
  "                if t_ms >= fb_base:\n                    self._fallback_mode = False",
  "                if False:\n                    self._fallback_mode = False"),
 ("G5 (thay F10) so TICK với giờ fallback hiện tại",
  "                if t_ms >= fb_base:", "                if t_ms >= now_fb:"),
 ("G6 T02-15 GRANT trần thả mọi waiter sync",
  "                            logger.warning(\"SimClockClient: received naked GRANT without req_id, ignoring\")",
  "                            [w.set() for w in list(self._waiters.values()) if isinstance(w, threading.Event)]"),
 ("G7 T02-15 sync không hint gửi SEND_REQ không id",
  "        if not req_id:\n            req_id = self._next_req_id(\"req\")", "        pass"),
 ("G8 T02-16 grant() bỏ khớp nguyên id",
  "                        hint == seq_hint\n                        or hint.rsplit", "                        False\n                        or hint.rsplit"),
 ("G9 T02-16 grant() bỏ khớp hint gốc",
  "                        or hint.rsplit(\".\", 1)[0] == seq_hint\n", "                        or False\n"),
]
caught = skipped = 0
for name, old, new in MUTS:
    d = tempfile.mkdtemp()
    for x in ('emu5g', 'tests'): shutil.copytree(os.path.join(ROOT, x), os.path.join(d, x), ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copy(os.path.join(ROOT, 'pytest.ini'), d)
    p = os.path.join(d, 'emu5g', 'common', 'simclock.py'); s = open(p, encoding='utf8').read()
    if old not in s:
        skipped += 1
        print(f"  [KHÔNG ÁP ĐƯỢC] {name}", flush=True)
        shutil.rmtree(d, ignore_errors=True); continue
    open(p, 'w', encoding='utf8').write(s.replace(old, new, 1))
    try:
        r = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-x', '-p', 'no:cacheprovider', 'tests/test_t0_2a_simclock.py'],
                           cwd=d, capture_output=True, text=True, encoding='utf8', env=dict(os.environ, PYTHONIOENCODING='utf-8'), timeout=180)
        last = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-200:]
        ok = r.returncode != 0
    except subprocess.TimeoutExpired:
        last, ok = "treo > 180 s", True
    caught += ok
    print(f"  [{'BẮT ĐƯỢC' if ok else 'LỌT    '}] {name:48s} -> {last}", flush=True)
    shutil.rmtree(d, ignore_errors=True)
print(f"  Tổng: test bắt được {caught}/{len(MUTS)} đột biến" + (f" ({skipped} không áp được)" if skipped else ""))
