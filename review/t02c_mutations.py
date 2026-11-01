"""Review 8 - 11 đột biến vào đường code mới của commit c1a0270 (F1..F12, bỏ F8).
Chạy: review/.venv/Scripts/python.exe review/t02c_mutations.py   (~4 phút)
Chuỗi không còn trong code (do đã sửa) -> in "KHÔNG ÁP ĐƯỢC", không tính là bắt được.
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
MUTS = [
 ("F1 T02-8 GRANT thả waiter cũ nhất, không theo id",
  "                                waiter = self._waiters.get(grant_hint)",
  "                                waiter = next(iter(self._waiters.values()), None)"),
 ("F2 T02-8 async: id = hint (không thêm số đếm)",
  "        req_id = self._next_req_id(seq_hint) if seq_hint else self._next_req_id(\"req\")",
  "        req_id = seq_hint or \"req\""),
 ("F3 T02-8 sync: id = hint (không thêm số đếm)",
  "        req_id = self._next_req_id(seq_hint) if seq_hint else \"\"",
  "        req_id = seq_hint"),
 ("F4 T02-8 bộ đếm id không tăng",
  "            self._req_counter += 1\n", "            pass\n"),
 ("F5 T02-8 server grant: hint khớp theo tiền tố bất kỳ",
  "                    if (\n                        hint == seq_hint\n",
  "                    if (\n                        hint.startswith(seq_hint)\n"),
 ("F6 T02-9 SimClock không bọc callback",
  "                callback=safe_cb,", "                callback=cb,"),
 ("F7 T02-11 on_tick giữ _lock khi chạy callback",
  "                        self._lock.release()\n                        try:\n                            timer.callback(*timer.args, **timer.kwargs)\n                        except Exception:\n                            logger.exception(\"LocalClock timer callback error\")\n                        finally:\n                            self._lock.acquire()\n",
  "                        try:\n                            timer.callback(*timer.args, **timer.kwargs)\n                        except Exception:\n                            logger.exception(\"LocalClock timer callback error\")\n"),
 ("F9 T02-12 thoát fallback: giờ = t_ms (đi lùi)",
  "                self._now_ms = max(now_fb, t_ms)", "                self._now_ms = t_ms"),
 ("F10 T02-12 bỏ so với mốc đầu fallback",
  "            if getattr(self, \"_in_resync_check\", False) and self._fallback_mode:\n                return self._fallback_base_sim_ms\n",
  ""),
 ("F11 T02-13 call_later trước TICK đầu không hoãn",
  "            if not self._synced:\n                self._seq += 1", "            if False:\n                self._seq += 1"),
 ("F12 T02-13 timer hoãn tính hạn từ 0 thay vì TICK đầu",
  "                    handle.expiry_sim_ms = t_ms + delay_ms", "                    handle.expiry_sim_ms = delay_ms"),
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
    print(f"  [{'BẮT ĐƯỢC' if ok else 'LỌT    '}] {name:52s} -> {last}", flush=True)
    shutil.rmtree(d, ignore_errors=True)
print(f"  Tổng: test bắt được {caught}/{len(MUTS)} đột biến" + (f" ({skipped} không áp được)" if skipped else ""))
