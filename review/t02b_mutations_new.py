"""Review 7 - 14 đột biến MỚI vào các đường code thêm theo Review 6 (Antigravity chưa thấy).
Chạy: review/.venv/Scripts/python.exe review/t02b_mutations_new.py   (~4 phút)
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
MUTS = [
 ("E1 T02-1 bỏ luồng dispatch: on_tick chạy trong luồng nhận",
  "                                self._tick_queue.put(t_ms)", "                                self.local_clock.on_tick(t_ms)"),
 ("E2 T02-2 LocalClock không bắt lỗi callback",
  "                        try:\n                            timer.callback(*timer.args, **timer.kwargs)\n                        except Exception:\n                            logger.exception(\"LocalClock timer callback error\")",
  "                        timer.callback(*timer.args, **timer.kwargs)"),
 ("E3 T02-2 ticker master không bắt lỗi",
  "                except Exception:\n                    logger.exception(\"SimClockServer ticker loop error\")", "                except ZeroDivisionError:\n                    pass"),
 ("E4 T02-2 TICK hỏng làm chết luồng nhận",
  "                            except (ValueError, IndexError):\n                                logger.warning", "                            except IndexError:\n                                logger.warning"),
 ("E5 T02-2 bỏ giới hạn 1024 byte phía client",
  "                if len(buf) > 1024 and b\"\\n\" not in buf:\n                    logger.warning(\"SimClockClient", "                if False:\n                    logger.warning(\"SimClockClient"),
 ("E6 T02-3 chế độ thường không tự GRANT",
  "                        if not self.clock.is_paused() and not self.step_mode:", "                        if False:"),
 ("E7 T02-3 tự GRANT bỏ qua step_mode",
  "                        if not self.clock.is_paused() and not self.step_mode:", "                        if not self.clock.is_paused():"),
 ("E8 T02-3 grant không khôi phục pause",
  "                self.clock._paused = was_paused\n                return True", "                return True"),
 ("E9 T02-3 bỏ kiểm regex seq_hint (sync)",
  "        if seq_hint and not re.match(r\"^[A-Za-z0-9_.-]{1,64}$\", seq_hint):\n            raise ValueError(f\"Invalid seq_hint: {seq_hint!r}. Must match ^[A-Za-z0-9_.-]{{1,64}}$\")\n\n        ev",
  "        ev"),
 ("E10 T02-3 fallback không bỏ qua cổng (sync)",
  "        if self.local_clock.is_fallback_mode() or not self._sock or not self._running:\n            logger.warning(\"SimClockClient in fallback or disconnected; bypassing gate_send_sync",
  "        if not self._sock or not self._running:\n            logger.warning(\"SimClockClient in fallback or disconnected; bypassing gate_send_sync"),
 ("E11 T02-4 watchdog vũ trang ngay khi tạo",
  "                if not self._synced:\n                    continue", "                pass"),
 ("E12 T02-4 fallback không chạy timer",
  "                        if not self._timers or self._timers[0].expiry_sim_ms > curr_now:\n                            break",
  "                        if True:\n                            break"),
 ("E13 T02-4 không bao giờ thoát fallback",
  "            if self._fallback_mode and t_ms >= self.now_ms():", "            if False:"),
 ("E14 T02-7 ticker không bù trễ (sleep cố định)",
  "            sleep_t = next_deadline - time.monotonic()\n            if sleep_t > 0:", "            sleep_t = self.tick_interval_s\n            if sleep_t > 0:"),
]
caught = skipped = 0
for name, old, new in MUTS:
    d = tempfile.mkdtemp()
    for x in ('emu5g', 'tests'): shutil.copytree(os.path.join(ROOT, x), os.path.join(d, x), ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copy(os.path.join(ROOT, 'pytest.ini'), d)
    p = os.path.join(d, 'emu5g', 'common', 'simclock.py'); s = open(p, encoding='utf8').read()
    if old not in s:  # Review 8: code đã đổi -> báo, không dừng cả bộ
        skipped += 1; print(f"  [KHÔNG ÁP ĐƯỢC] {name}", flush=True)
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
    print(f"  [{'BẮT ĐƯỢC' if ok else 'LỌT    '}] {name:58s} -> {last}", flush=True)
    shutil.rmtree(d, ignore_errors=True)
print(f"  Tổng: test bắt được {caught}/{len(MUTS)} đột biến" + (f" ({skipped} không áp được)" if skipped else ""))
