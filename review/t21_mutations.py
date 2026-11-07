"""Review 21 - đột biến cho phần sửa của Review 20 (W1..W12).
Mỗi đột biến chạy trên bản sao trong thư mục tạm, với file test của task đó (có thể nhiều file).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t21_mutations.py [tiền tố, ví dụ W3]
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
MUTS = [
 ("W1 T3560 không bao giờ gửi lại", TAK + TE, [(AA, "if target.t3560_count < 5:", "if target.t3560_count < 1:")]),
 ("W2 USIM bỏ giới hạn Δ", TAK + TE, [(US, "elif (sqn_int - self.sqn_ms) > self.delta:", "elif False:")]),
 ("W3 bỏ giới hạn đồng bộ lại", TAK + TE, [(AA, "if ctx.resync_count > 2:", "if False:")]),
 ("W4 AUSF giữ ngữ cảnh sau PUT", TAK + TE, [(AU, "ctx = self.auth_contexts.pop(auth_ctx_id, None)", "ctx = self.auth_contexts.get(auth_ctx_id)")]),
 ("W5 AMF bỏ so gNB trong UL NAS", T21 + TE, [(AN, "if ran_ue_id != ctx.ran_ue_ngap_id or (ctx.gnb_id is not None and ctx.gnb_id != real_gnb_id):", "if ran_ue_id != ctx.ran_ue_ngap_id:")]),
 ("W6 gNB không thử lại sau TimeToWait", T21, [(GN, "                        self._schedule_retry(TIME_TO_WAIT_MS[time_to_wait])", "                        pass")]),
 ("W7 AMF bỏ kiểm PLMN NGSetup", T21, [(AN, "has_plmn = any(bp.get(\"pLMNIdentity\") == expected_plmn for bp in bplmn_list)", "has_plmn = True")]),
 ("W8 UE nhận Reject không vô hiệu USIM", TAK + TE, [(NS, "            self.usim.is_valid = False", "            pass")]),
 ("W9 UE không chạy T3520", TAK + TE, [(NS, "                self._start_t3520()", "                pass")]),
 ("W10 gNB DLInformationTransfer bỏ PDCP", TE + T12, [(GR, "pdcp_pdu = srb1_pdcp.send(rrc_pdu) if srb1_pdcp else rrc_pdu", "pdcp_pdu = rrc_pdu")]),
 ("W11 RES* sai: AMF không gửi Reject", TAK + TE, [(AA, "                rej = build_authentication_reject()" + NL + "                res = cb(rej)", "                rej = build_authentication_reject()" + NL + "                res = None")]),
 ("W12 USIM bỏ kiểm bit tách", TAK + TE, [(US, "if not (amf[0] & 0x80):", "if False:")]),
 ("W13 (thay U1) UE bỏ kiểm CE trong Msg4", T11 + TE, [(UR, "if not ce_bytes or not verify_contention_resolution_ce(ce_bytes, self.msg3_bytes or b\"\"):", "if not ce_bytes:")]),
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
