"""Review 22 - đột biến cho phần sửa của Review 21 (X1..X18).
Mỗi đột biến chạy trên bản sao trong thư mục tạm, với file test của task đó (có thể nhiều file).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t22_mutations.py [tiền tố, ví dụ X3]
Đột biến chuỗi: (path, old, new) thay lần đầu, (path, old, new, 'all') thay mọi chỗ.
Không chạy song song với pytest khác: test T2.x bind 127.0.0.5:38412, 127.0.0.8:80, 127.0.0.9:80.
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
NL = chr(10)
P = lambda *a: os.path.join('emu5g', *a)
UR, GR, ID, PC = P('ue', 'rrc_conn.py'), P('gnb', 'rrc_conn.py'), P('ue', 'idle.py'), P('collector', 'pcapng.py')
DC, FG, SU, SI = P('rrc', 'nr_rrc_dcch.py'), P('nas', 'fgmm.py'), P('nas', 'suci.py'), P('udm', 'sidf.py')
AN, GN, NC, FR = P('amf', 'n2.py'), P('gnb', 'n2.py'), P('ngap', 'codec.py'), P('common', 'framing.py')
US, UD, AU, AA, KD = P('ue', 'usim.py'), P('udm', 'ueau.py'), P('ausf', 'ue_auth.py'), P('amf', 'auth.py'), P('crypto', 'kdf.py')
SUBS = os.path.join('data', 'subscribers.yaml')
T11 = ('tests/test_t1_1_rach_rrc_setup.py',)
T12 = ('tests/test_t1_2_rrc_setup_complete.py',)
T21 = ('tests/test_t2_1_ngap_setup_init.py',)
T2A = ('tests/test_t2_2a_aka_success.py',)
T2B = ('tests/test_t2_2b_auth_failures.py',)
T2C = ('tests/test_t2_2c_suci_ecies.py',)
TAK = T2A + T2B + T2C
TE = ('tests/test_t2_2_e2e.py',)
NS = P('ue', 'nas.py')
T06 = ('tests/test_t0_6_broadcast_s_criterion.py', 'tests/test_t0_7_r_criterion.py')
AI = P('radio', 'air.py')
T02B = ('tests/test_t0_2b_air_rach.py',)
S12, S16, S8 = ' ' * 12, ' ' * 16, ' ' * 8
MUTS = [
 ("X1 RAR khác PCI vẫn nhận", T11 + TE, [(AI, S12 + "if rx_pci is not None and rx_pci != self.pci:", S12 + "if False:")]),
 ("X2 RAR thiếu TC-RNTI vẫn nhận", T11 + TE, [(AI, S12 + "if msg.get(\"tc_rnti\") is None:" + NL + S16 + "logger.warning(f\"UE {self.ue_id}: RAR missing tc_rnti; ignoring\")", S12 + "if False:" + NL + S16 + "pass")]),
 ("X3 Msg4 thiếu TC-RNTI vẫn nhận (P116)", T11 + TE, [(AI, S16 + "if rx_tc_rnti is None:" + NL + S16 + "    return" + NL + S16 + "if self.tc_rnti", S16 + "if self.tc_rnti")]),
 ("X4 Msg4 TC-RNTI khác vẫn nhận", T11 + TE, [(AI, S16 + "if self.tc_rnti is not None and rx_tc_rnti != self.tc_rnti:" + NL + S16 + "    return", S16 + "pass")]),
 ("X5 UeRachController coi mọi CE khác rỗng là khớp", T11 + TE, [(AI, "matched = verify_cb(ce_bytes)", "matched = bool(ce_bytes)")]),
 ("X6 thua tranh chấp không backoff", T11 + TE, [(AI, "on_fail(\"contention_mismatch\")" + NL + S16 + "self._start_backoff()", "on_fail(\"contention_mismatch\")")]),
 ("X7 RRCReject bỏ waitTime trong PDU", T11, [(AI, "on_fail(\"RRCReject\", raw_sdu, msg.get(\"wait_time_s\", 2))", "on_fail(\"RRCReject\", b\"\", 2)")]),
 ("X8 T300 hết hạn không reset UeRachController", T11 + T12, [(UR, S12 + "self.rach_controller.reset()", S12 + "pass")]),
 ("X9 AMF T3560 không gửi coroutine về loop", TAK + TE, [(AA, "asyncio.run_coroutine_threadsafe(res, loop)", "res.close()")]),
 ("X10 gNB TimeToWait timer không gửi về loop", T21, [(GN, "asyncio.run_coroutine_threadsafe(self._retry_setup(), self._loop)", "pass")]),
 ("X11 AMF client SBI bỏ IP nguồn 127.0.0.5", TAK + TE, [(AA, "local_addr=(\"127.0.0.5\", 0),", "", 'all')]),
 ("X12 AUSF client SBI bỏ IP nguồn 127.0.0.8", TAK + TE, [(AU, "local_addr=(\"127.0.0.8\", 0),", "")]),
 ("X13 AMF run_id gõ cứng r20", T21 + TE, [(AN, "self.run_id = run_id or str(uuid.uuid4())", "self.run_id = run_id or \"r20\"")]),
 ("X14 T3520 hết hạn không về DEREGISTERED", TAK + TE, [(NS, S8 + "self.t3520_handle = None" + NL + S8 + "self.state = \"5GMM-DEREGISTERED\"", S8 + "self.t3520_handle = None")]),
 ("X15 UE nhận RRCSetup không qua callback CE (bỏ verify_ce_callback)", T11 + TE, [(UR, "self.rach_controller.verify_ce_callback = self.verify_msg4_ce", "pass")]),
 ("X16 gNB bỏ BI trong RAR (luôn 0)", T11 + TE, [(GR, "\"bi\": bi,", "\"bi\": 0,")]),
 ("X17 (thay I1 t02f) Msg4 khác TC-RNTI vẫn nhận, test T0.2b", T02B, [(AI, S16 + "if self.tc_rnti is not None and rx_tc_rnti != self.tc_rnti:" + NL + S16 + "    return", S16 + "pass")]),
 ("X18 (thay H8 t02e) UeRachController coi mọi Msg4 là thắng, test T0.2b", T02B, [(AI, S12 + "if matched:" + NL + S16 + "with self._lock:", S12 + "if True:" + NL + S16 + "with self._lock:")]),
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
        r = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-x', '-rf', '-p', 'no:cacheprovider', *tests],
                           cwd=d, capture_output=True, text=True, encoding='utf8', env=dict(os.environ, PYTHONIOENCODING='utf-8'), timeout=300)
        last = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-200:]
        failed = [l.split(' ')[1].split('::')[-1] for l in r.stdout.splitlines() if l.startswith('FAILED ')]
        last += f"  [{', '.join(failed)}]" if failed else ''
        ok = r.returncode != 0
    except subprocess.TimeoutExpired:
        last, ok = "treo > 300 s", True
    caught += ok
    print(f"  [{'BẮT ĐƯỢC' if ok else 'LỌT    '}] {name:58s} -> {last}", flush=True)
    shutil.rmtree(d, ignore_errors=True)
print(f"  Tổng: test bắt được {caught}/{len(MUTS)} đột biến" + (f" ({skipped} không áp được)" if skipped else ""))
