"""Review 24 - đột biến cho phần sửa của Review 23 (Z1..Z10).
Mỗi đột biến chạy trên bản sao trong thư mục tạm, với file test của task đó (có thể nhiều file).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t24_mutations.py [tiền tố, ví dụ Z3]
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
S12 = ' ' * 12
DCCH_OK = "if ue_info.get(\"type\") == \"ue\" and ue_info.get(\"pci\") == pci:"
MUTS = [
 ("Z1 UeRrcConnController nhận air_client chưa connect (bỏ kiểm sock)", T11 + T12 + TE,
  [(UR, "if air_client is None or getattr(air_client, \"sock\", None) is None:", "if air_client is None:")]),
 ("Z2 UeRrcConnController không raise khi thiếu air_client", T11 + T12 + TE,
  [(UR, "if air_client is None or getattr(air_client, \"sock\", None) is None:", "if False:")]),
 ("Z3 AirClient.send chưa connect thì bỏ lặng lẽ", T11 + T12 + T0B + TE,
  [(AI, "if self.sock is None:" + NL + S12 + "raise ConnectionError(\"AirClient is not connected\")", "if self.sock is None:" + NL + S12 + "return")]),
 ("Z4 AirProcess DL-DCCH bỏ so pci", T11 + T12 + T0B + TE, [(AI, DCCH_OK, "if ue_info.get(\"type\") == \"ue\":")]),
 ("Z5 AirProcess DL-DCCH bỏ so loại thực thể đích", T11 + T12 + T0B + TE, [(AI, DCCH_OK, "if ue_info.get(\"pci\") == pci:")]),
 ("Z6 UL-DCCH (RRCSetupComplete) mang lại NAS rõ", T11 + T12 + TE,
  [(UR, "\"pdcp_pdu\": pdcp_pdu.hex()," + NL, "\"pdcp_pdu\": pdcp_pdu.hex()," + NL + S12 + "\"dedicated_nas\": nas_pdu.hex()," + NL)]),
 ("Z7 cả hai UL-DCCH (SetupComplete, ULInfoTransfer) mang lại NAS rõ", T11 + T12 + TE,
  [(UR, "\"pdcp_pdu\": pdcp_pdu.hex()," + NL, "\"pdcp_pdu\": pdcp_pdu.hex()," + NL + S12 + "\"dedicated_nas\": nas_pdu.hex()," + NL, 'all')]),
 ("Z8 UE nhận DL-DCCH của C-RNTI khác", T11 + T12 + TE,
  [(UR, "if self.c_rnti is None or c_rnti is None or c_rnti != self.c_rnti:", "if self.c_rnti is None:")]),
 ("Z9 gNB RAR lấy slot của Msg1 cộng 1", T11 + T12 + TE, [(GR, "\"slot\": slot,", "\"slot\": slot + 1,")]),
 ("Z10 UE chuyển mọi bản tin không phải DCCH cho MAC", T11 + T12 + TE,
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
