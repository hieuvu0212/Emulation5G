"""Review 6 - đột biến vào emu5g/common/simclock.py, chạy tests/test_t0_2a_simclock.py trên bản sao.
Chạy: review/.venv/Scripts/python.exe review/t02a_mutations.py   (~3 phút)
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
F = "simclock.py"
LC_TICK = "            if t_ms > self._now_ms:\n                target = t_ms"
MUTS = [
 ("D1 SimClock bỏ kiểm pause",                 "            if self._paused:\n                return\n\n            target", "            target"),
 ("D2 SimClock bỏ kiểm cancelled",             "                timer = self._timers.pop(0)\n                if not timer.cancelled:\n                    self._now_ms = timer.expiry_sim_ms\n                    timer.callback(*timer.args, **timer.kwargs)\n\n            self._now_ms = target\n\n\nclass LocalClock",
                                               "                timer = self._timers.pop(0)\n                if True:\n                    self._now_ms = timer.expiry_sim_ms\n                    timer.callback(*timer.args, **timer.kwargs)\n\n            self._now_ms = target\n\n\nclass LocalClock"),
 ("D3 SimClock cùng hạn: đăng ký sau chạy trước", "                self._timers.sort(key=lambda t: (t.expiry_sim_ms, t.seq))\n                if not self._timers or self._timers[0].expiry_sim_ms > target:\n                    break\n\n                timer = self._timers.pop(0)\n                if not timer.cancelled:\n                    self._now_ms = timer.expiry_sim_ms\n                    timer.callback(*timer.args, **timer.kwargs)\n\n            self._now_ms = target\n\n\nclass",
                                               "                self._timers.sort(key=lambda t: (t.expiry_sim_ms, -t.seq))\n                if not self._timers or self._timers[0].expiry_sim_ms > target:\n                    break\n\n                timer = self._timers.pop(0)\n                if not timer.cancelled:\n                    self._now_ms = timer.expiry_sim_ms\n                    timer.callback(*timer.args, **timer.kwargs)\n\n            self._now_ms = target\n\n\nclass"),
 ("D4 SimClock timer đúng hạn biên trễ 1 lượt", "                if not self._timers or self._timers[0].expiry_sim_ms > target:\n                    break\n\n                timer = self._timers.pop(0)\n                if not timer.cancelled:\n                    self._now_ms = timer.expiry_sim_ms\n                    timer.callback(*timer.args, **timer.kwargs)\n\n            self._now_ms = target\n\n\nclass LocalClock",
                                               "                if not self._timers or self._timers[0].expiry_sim_ms >= target:\n                    break\n\n                timer = self._timers.pop(0)\n                if not timer.cancelled:\n                    self._now_ms = timer.expiry_sim_ms\n                    timer.callback(*timer.args, **timer.kwargs)\n\n            self._now_ms = target\n\n\nclass LocalClock"),
 ("D5 LocalClock tự tăng giờ theo monotonic",   "            if self._fallback_mode:\n                elapsed_real_ms", "            if True:\n                elapsed_real_ms"),
 ("D6 LocalClock bỏ kiểm cancelled",           "                    timer = self._timers.pop(0)\n                    if not timer.cancelled:", "                    timer = self._timers.pop(0)\n                    if True:"),
 ("D7 LocalClock cùng hạn: đăng ký sau chạy trước", "                    self._timers.sort(key=lambda t: (t.expiry_sim_ms, t.seq))\n                    if not self._timers or self._timers[0].expiry_sim_ms > target:",
                                               "                    self._timers.sort(key=lambda t: (t.expiry_sim_ms, -t.seq))\n                    if not self._timers or self._timers[0].expiry_sim_ms > target:"),
 ("D8 LocalClock chạy timer trễ 1 TICK",       "                    if not self._timers or self._timers[0].expiry_sim_ms > target:\n                        break",
                                               "                    if not self._timers or self._timers[0].expiry_sim_ms >= target:\n                        break"),
 ("D9 LocalClock: TICK lặp lại không tính là còn sống", "            self._last_tick_mono = time.monotonic()\n            if self._fallback_mode:\n                return\n\n            if t_ms > self._now_ms:",
                                               "            if t_ms > self._now_ms:\n                self._last_tick_mono = time.monotonic()\n            if self._fallback_mode:\n                return\n\n            if t_ms > self._now_ms:"),
 ("D10 watchdog ngưỡng 3.0 -> 3.6 s",           "time.monotonic() - self._last_tick_mono > self._timeout_s:", "time.monotonic() - self._last_tick_mono > self._timeout_s + 0.6:"),
 ("D11 master ngừng heartbeat lúc pause",       "                tick_msg = f\"TICK {self.clock.now_ms()}\\n\".encode(\"utf-8\")\n            else:",
                                               "                time.sleep(self.tick_interval_s); continue\n            else:"),
 ("D12 grant không gửi GRANT",                 "                    client_sock.sendall(b\"GRANT\\n\")", "                    pass"),
 ("D13 grant bỏ qua seq_hint (luôn lấy đầu)",   "            if seq_hint is None:", "            if True:"),
 ("D14 grant không tiến giờ",                  "                if delta_ms > 0:\n                    self.clock.advance_by(delta_ms)", "                if False:\n                    self.clock.advance_by(delta_ms)"),
 ("D15 gate_send_sync không xóa GRANT cũ", "        self._grant_event.clear()\n        req", "        req"),
]
caught = skipped = 0
for name, old, new in MUTS:
    d = tempfile.mkdtemp()
    for x in ('emu5g', 'tests'): shutil.copytree(os.path.join(ROOT, x), os.path.join(d, x), ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copy(os.path.join(ROOT, 'pytest.ini'), d)
    p = os.path.join(d, 'emu5g', 'common', F); s = open(p, encoding='utf8').read()
    if old not in s:  # Review 8: code đã đổi -> báo, không dừng cả bộ
        skipped += 1; print(f"  [KHÔNG ÁP ĐƯỢC] {name}", flush=True)
        shutil.rmtree(d, ignore_errors=True); continue
    open(p, 'w', encoding='utf8').write(s.replace(old, new, 1))
    r = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-x', '-p', 'no:cacheprovider', 'tests/test_t0_2a_simclock.py'],
                       cwd=d, capture_output=True, text=True, encoding='utf8', env=dict(os.environ, PYTHONIOENCODING='utf-8'), timeout=120)
    last = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-200:]
    ok = r.returncode != 0; caught += ok
    print(f"  [{'BẮT ĐƯỢC' if ok else 'LỌT    '}] {name:48s} -> {last}", flush=True)
    shutil.rmtree(d, ignore_errors=True)
print(f"  Tổng: test bắt được {caught}/{len(MUTS)} đột biến" + (f" ({skipped} không áp được)" if skipped else ""))
