"""Review 23 - đột biến cho phần sửa của Review 22 (Y1..Y16).
Mỗi đột biến chạy trên bản sao trong thư mục tạm, với file test của task đó (có thể nhiều file).
"Thử ngược": xóa đoạn mã mới; nếu mọi test vẫn xanh thì đoạn đó không có test nào cần, chỉ probe cần.
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t23_mutations.py [tiền tố, ví dụ Y3]
Không chạy song song với pytest khác: test T2.x bind 127.0.0.5:38412, 127.0.0.8:80, 127.0.0.9:80.
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
NL = chr(10)
P = lambda *a: os.path.join('emu5g', *a)
UR, GR, ID, AI, NS = P('ue', 'rrc_conn.py'), P('gnb', 'rrc_conn.py'), P('ue', 'idle.py'), P('radio', 'air.py'), P('ue', 'nas.py')
ALL = ('tests',)
T11 = ('tests/test_t1_1_rach_rrc_setup.py',)
T12 = ('tests/test_t1_2_rrc_setup_complete.py',)
TE = ('tests/test_t2_2_e2e.py',)
T2A = ('tests/test_t2_2a_aka_success.py',)
S8, S12, S16, S20 = ' ' * 8, ' ' * 12, ' ' * 16, ' ' * 20
GUESS = (S16 + "if not target_ue:" + NL + S20 + "cand = f\"ue_{int(c_rnti) % 10}\"" + NL + S20 + "if cand in self._entities:" + NL
         + S20 + "    target_ue = cand" + NL + S20 + "elif f\"ue_{c_rnti}\" in self._entities:" + NL + S20 + "    target_ue = f\"ue_{c_rnti}\"" + NL)
MUTS = [
 ("Y1 (thử ngược) AirProcess bỏ đoán tên ue_{c_rnti % 10}", ALL, [(AI, GUESS, "")]),
 ("Y2 (thử ngược) bỏ bí danh đối tượng handle_msg1", ALL, [(GR, S8 + "self.handle_msg1 = self._handle_msg1" + NL, "")]),
 ("Y3 (thử ngược) idle.py bỏ chép ra_response_window_ms/preamble_trans_max", ALL,
  [(ID, S8 + "rrc.ra_response_window_ms = rrc.rach_controller.ra_response_window_ms" + NL + S8 + "rrc.preamble_trans_max = rrc.rach_controller.preamble_trans_max" + NL, "")]),
 ("Y4 (thử ngược) RRC không ghi đè state của UeRachController", ALL,
  [(UR, S8 + "if self.state == STATE_WAIT_MSG4 and self.rach_controller.state != \"WAIT_MSG4\":" + NL + S12 + "self.rach_controller.state = \"WAIT_MSG4\"" + NL, "")]),
 ("Y5 RAR luôn slot 0 (lỗi Review 22)", T11 + T12 + TE, [(GR, "\"slot\": slot,", "\"slot\": 0,")]),
 ("Y6 gNB tự tính slot theo giờ của nó", T11 + T12 + TE, [(GR, "slot = msg.get(\"slot\", 0)", "slot = self.clock.now_ms() if self.clock else 0")]),
 ("Y7 AirProcess thiếu ue_id thì phát DL-DCCH cho mọi UE", T11 + T12 + TE,
  [(AI, S12 + "if target_ue and target_ue in self._entities:" + NL + S16 + "self._enqueue_msg(self._entities[target_ue][\"sock\"], msg, target_ue)",
    S12 + "if target_ue and target_ue in self._entities:" + NL + S16 + "self._enqueue_msg(self._entities[target_ue][\"sock\"], msg, target_ue)" + NL
    + S12 + "if not ue_id:" + NL + S16 + "for uid, uinfo in self._entities.items():" + NL + S20 + "if uinfo.get(\"type\") == \"ue\" and uid != target_ue:" + NL
    + S20 + "    self._enqueue_msg(uinfo[\"sock\"], msg, uid)")]),
 ("Y8 UE chưa có C-RNTI vẫn nhận DL-DCCH", T11 + T12 + TE,
  [(UR, "if self.c_rnti is None or c_rnti is None or c_rnti != self.c_rnti:", "if c_rnti is not None and self.c_rnti is not None and c_rnti != self.c_rnti:")]),
 ("Y9 gNB DL-DCCH bỏ ue_id", T11 + T12 + TE, [(GR, "\"ue_id\": ctx.get(\"ue_id\"),", "\"ue_id\": None,")]),
 ("Y10 AirProcess không ghi C-RNTI khi chuyển Msg4", T11 + TE,
  [(AI, S20 + "if tc_rnti is not None:" + NL + S20 + "    self._crnti_to_ue[(pci, int(tc_rnti))] = ue_id" + NL, "")]),
 ("Y11 UE RRC không nhận bản tin khác từ UeRachController", T11 + T12 + TE,
  [(UR, "self.rach_controller.on_other_message = self.handle_incoming_message", "pass")]),
 ("Y12 UeNas bỏ loop đã giữ", T2A + TE, [(NS, S8 + "self._loop = loop", S8 + "self._loop = None")]),
 ("Y13 UeNas gọi coroutine từ luồng khác: bỏ coroutine", T2A + TE, [(NS, "asyncio.run_coroutine_threadsafe(res, loop)", "res.close()")]),
 ("Y14 AirProcess ghi C-RNTI khi RAR cho UE đầu tiên thay vì cuối", T11 + TE,
  [(AI, S16 + "for uid in contending_ues:" + NL + S20 + "self._crnti_to_ue[(pci, int(tc_rnti))] = uid", S16 + "pass")]),
 ("Y15 UeRachController không chuyển bản tin khác lên RRC", T11 + T12 + TE,
  [(AI, S12 + "if cb_other is not None:" + NL + S16 + "cb_other(msg)", S12 + "pass")]),
 ("Y16 T300 hết hạn không về RRC_IDLE", T11 + T12, [(UR, S12 + "self._t300_timer_handle = None" + NL + S12 + "self.state = STATE_RRC_IDLE", S12 + "self._t300_timer_handle = None")]),
]

if len(sys.argv) > 1:
    MUTS = [m for m in MUTS if m[0].split()[0] in sys.argv[1:]]
caught = skipped = 0
for name, tests, pairs in MUTS:
    d = tempfile.mkdtemp()
    for x in ('emu5g', 'tests', 'data', 'tools'):
        if os.path.isdir(os.path.join(ROOT, x)):
            shutil.copytree(os.path.join(ROOT, x), os.path.join(d, x), ignore=shutil.ignore_patterns('__pycache__'))
    for f in ('pytest.ini', 'radio_config.yaml', 'COVERAGE.md'):
        shutil.copy(os.path.join(ROOT, f), d)
    applied = True
    for m in pairs:
        path, old, new = m[:3]
        p = os.path.join(d, path); s = open(p, encoding='utf8').read()
        if old not in s:
            applied = False; break
        open(p, 'w', encoding='utf8').write(s.replace(old, new) if len(m) > 3 else s.replace(old, new, 1))
    if not applied:
        skipped += 1
        print(f"  [KHÔNG ÁP ĐƯỢC] {name}", flush=True)
        shutil.rmtree(d, ignore_errors=True); continue
    try:
        r = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-x', '-rf', '-p', 'no:cacheprovider', '-m', 'not slow', *tests],
                           cwd=d, capture_output=True, text=True, encoding='utf8', env=dict(os.environ, PYTHONIOENCODING='utf-8'), timeout=400)
        last = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-200:]
        failed = [l.split(' ')[1].split('::')[-1] for l in r.stdout.splitlines() if l.startswith('FAILED ')]
        last += f"  [{', '.join(failed)}]" if failed else ''
        ok = r.returncode != 0
    except subprocess.TimeoutExpired:
        last, ok = "treo > 400 s", True
    caught += ok
    print(f"  [{'BẮT ĐƯỢC' if ok else 'LỌT    '}] {name:58s} -> {last}", flush=True)
    shutil.rmtree(d, ignore_errors=True)
print(f"  Tổng: test bắt được {caught}/{len(MUTS)} đột biến" + (f" ({skipped} không áp được)" if skipped else ""))
