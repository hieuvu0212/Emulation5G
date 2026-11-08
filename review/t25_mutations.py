"""Review 25 - đột biến cho phần sửa của Review 24 (A1..A16).
Mỗi đột biến chạy trên bản sao trong thư mục tạm, với file test của task đó (có thể nhiều file).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t25_mutations.py [tiền tố, ví dụ A3]
Không chạy song song với pytest khác: test T2.x bind 127.0.0.5:38412, 127.0.0.8:80, 127.0.0.9:80.
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
NL = chr(10)
P = lambda *a: os.path.join('emu5g', *a)
UR, GR, AI = P('ue', 'rrc_conn.py'), P('gnb', 'rrc_conn.py'), P('radio', 'air.py')
T11 = ('tests/test_t1_1_rach_rrc_setup.py',)
T12 = ('tests/test_t1_2_rrc_setup_complete.py',)
T0B = ('tests/test_t0_2b_air_rach.py',)
TE = ('tests/test_t2_2_e2e.py',)
T2A = ('tests/test_t2_2a_aka_success.py',)
S12, S16 = ' ' * 12, ' ' * 16
STRAY = "if expected_state is not None and self.state != expected_state:"
UL_HDR = "elif msg_type == \"UL_DCCH_MESSAGE\":" + NL + S12 + "if sender_type != \"ue\":" + NL
DL_HDR = "elif msg_type in (\"DL_DCCH\", \"DL_DCCH_MESSAGE\"):" + NL + S12 + "if sender_type not in (\"gnb\", \"enb\"):" + NL
SET_PCI = S12 + "msg[\"pci\"] = pci = sender_info.get(\"pci\")" + NL
UL_ALL = T11 + T12 + T0B + TE
MUTS = [
 ("A1 MAC xử lý RAR ở mọi state (bỏ RAR khỏi bảng state)", T11 + T12 + TE, [(AI, "\"RAR_MSG2\": \"WAIT_RAR\",", "")]),
 ("A2 MAC xử lý Msg4 RRCSetup ở mọi state", T11 + T12 + TE, [(AI, "\"MSG4_RRC_SETUP\": \"WAIT_MSG4\",", "")]),
 ("A3 MAC xử lý Msg4 RRCReject ở mọi state", T11 + T12 + TE, [(AI, "\"MSG4_RRC_REJECT\": \"WAIT_MSG4\",", "")]),
 ("A4 bản tin RACH sai state lại đẩy lên on_other_message (vòng cũ)", T11 + T12 + TE,
  [(AI, STRAY + NL, STRAY + NL + S12 + "cb = getattr(self, \"on_other_message\", None)" + NL + S12 + "if cb is not None:" + NL + S16 + "cb(msg)" + NL)]),
 ("A5 AirProcess UL-DCCH nhận từ mọi loại thực thể", UL_ALL, [(AI, UL_HDR, "elif msg_type == \"UL_DCCH_MESSAGE\":" + NL + S12 + "if False:" + NL)]),
 ("A6 AirProcess UL-DCCH giữ ue_id người gửi tự khai", UL_ALL,
  [(AI, S12 + "msg[\"ue_id\"] = sender_id" + NL + SET_PCI, S12 + "msg.setdefault(\"ue_id\", sender_id)" + NL + SET_PCI)]),
 ("A7 AirProcess UL-DCCH lấy pci trong bản tin", UL_ALL,
  [(AI, S12 + "msg[\"ue_id\"] = sender_id" + NL + SET_PCI, S12 + "msg[\"ue_id\"] = sender_id" + NL + S12 + "pci = int(msg.get(\"pci\", 1))" + NL)]),
 ("A8 AirProcess DL-DCCH nhận từ mọi loại thực thể", UL_ALL, [(AI, DL_HDR, "elif msg_type in (\"DL_DCCH\", \"DL_DCCH_MESSAGE\"):" + NL + S12 + "if False:" + NL)]),
 ("A9 AirProcess DL-DCCH lấy pci trong bản tin", UL_ALL,
  [(AI, SET_PCI + S12 + "ue_id = msg.get(\"ue_id\")", S12 + "pci = int(msg.get(\"pci\", 1))" + NL + S12 + "ue_id = msg.get(\"ue_id\")")]),
 ("A10 gNB UL-DCCH bỏ so ue_id với chủ C-RNTI", T11 + T12 + TE,
  [(GR, "if ctx_ue_id is None or msg.get(\"ue_id\") != ctx_ue_id:", "if False:")]),
 ("A11 gNB UL-DCCH thiếu ue_id thì cho qua", T11 + T12 + TE,
  [(GR, "if ctx_ue_id is None or msg.get(\"ue_id\") != ctx_ue_id:", "if ctx_ue_id is None or (msg.get(\"ue_id\") is not None and msg.get(\"ue_id\") != ctx_ue_id):")]),
 ("A12 gNB _send_over_air không air_client thì lặng lẽ bỏ", T11 + T12 + TE,
  [(GR, "raise ConnectionError(f\"gNB {self.cell_id}: no air_client; cannot send {msg.get('msg_type')}\")", "return")]),
 ("A13 gNB DLInformationTransfer bỏ raise sớm (PDCP tăng SN rồi mới raise)", T11 + T12 + TE,
  [(GR, "if self.air_client is None:" + NL + S12 + "raise ConnectionError(f\"gNB {self.cell_id}: no air_client; cannot send DLInformationTransfer\")", "pass")]),
 ("A14 gNB N2 không loop: bỏ coro.close() (cả hai chỗ)", T11 + T12 + TE + T2A, [(GR, S16 + "        coro.close()" + NL, "", 'all')]),
 ("A15 gNB N2 không loop: bỏ logger.error (InitialUE)", T11 + T12 + TE + T2A,
  [(GR, "logger.error(" + NL + S16 + "            f\"gNB {self.cell_id}: no running event loop for N2 InitialUEMessage", "(" + NL + S16 + "            f\"gNB {self.cell_id}: no running event loop for N2 InitialUEMessage")]),
 ("A16 UE chuyển mọi bản tin không phải DCCH cho MAC (Z10 của Review 24)", T11 + T12 + TE,
  [(UR, "if msg_type in (\"RAR_MSG2\", \"MSG4_RRC_SETUP\", \"MSG4_RRC_REJECT\"):", "if True:")]),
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
