"""Review 28 - đột biến cho đợt sửa theo Review 27 (D1..D10).
D9 là "thử ngược": trả lại lớp chặn 5G-IA0 trong derive_nas_keys (đã có ở 1a1166f); nếu mọi test vẫn xanh thì việc bỏ lớp chặn không có test nào cần.
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t28_mutations.py [tiền tố, ví dụ D3]
Không chạy song song với pytest khác: test T2.x bind 127.0.0.5:38412, 127.0.0.8:80, 127.0.0.9:80.
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
NL = chr(10)
P = lambda *a: os.path.join('emu5g', *a)
SEC, UN, US, AI, AA = P('nas', 'security.py'), P('ue', 'nas.py'), P('ue', 'usim.py'), P('radio', 'air.py'), P('amf', 'auth.py')
T23 = ('tests/test_t2_3_nas_security.py',)
T0B = ('tests/test_t0_2b_air_rach.py', 'tests/test_t1_1_rach_rrc_setup.py')
ALL = ('tests',)
S4, S8, S12 = ' ' * 4, ' ' * 8, ' ' * 12
NIA0_GUARD = (S4 + "if integ_algo == NAS_ALG_NIA0:" + NL + S8 + "raise NasSecurityError(" + NL
              + S12 + "\"5G-IA0 (null integrity) is forbidden for non-emergency NAS security\"," + NL
              + S12 + "reason=\"UNSUPPORTED_ALGORITHM\"," + NL + S12 + "cause=24," + NL + S8 + ")" + NL)
MUTS = [
 ("D1 bản tin trơn trong danh sách miễn trừ vẫn nhận sau khi lập bảo mật", T23, [(SEC, "    if security_active:" + NL + S8 + "return False" + NL, "")]),
 ("D2 UE không dùng lại ngữ cảnh theo (ngKSI, K_AMF) (lỗi P178)", T23,
  [(UN, "existing_ctx = self._sec_ctx_by_key.get(ctx_key)" + NL + S8 + "if existing_ctx is None and self.nas_sec_ctx is not None:",
    "existing_ctx = None" + NL + S8 + "if False:")]),
 ("D3 AMF dựng ngữ cảnh mới mỗi SMC (COUNT DL về 0)", T23,
  [(AA, "existing_ctx = ctx.sec_ctx_by_key.get(ctx_key)" + NL + S8 + "if existing_ctx is None and ctx.nas_sec_ctx is not None:",
    "existing_ctx = None" + NL + S8 + "if False:")]),
 ("D4 T3560 gửi lại đúng byte SMC cũ (không bảo vệ lại với SQN mới)", T23, [(AA, "getattr(target, \"smc_pending\", False)", "False")]),
 ("D5 AMF thiếu SUPI không raise (dùng chuỗi rỗng)", T23, [(AA, "if not ctx.supi:", "if False:")]),
 ("D6 UE RINMR=1 mà chưa có Registration Request vẫn gửi Complete (không container)", T23, [(UN, "if self.last_reg_request_pdu is None:", "if False:")]),
 ("D7 USIM thiếu IMEISV không raise", T23, [(US, "elif self.imeisv is None:", "elif False:")]),
 ("D8 AirProcess không phát lại RAR đã có cho Msg1 tới muộn (race cũ)", T0B, [(AI, "cached_rar = self._rar_cache.get(key)", "cached_rar = None")]),
 ("D9 (thử ngược) trả lại lớp chặn 5G-IA0 trong derive_nas_keys", ALL,
  [(SEC, "    if integ_algo not in (NAS_ALG_NIA0, NAS_ALG_128_NIA2):", NIA0_GUARD + "    if integ_algo != NAS_ALG_128_NIA2:")]),
 ("D10 AirProcess nhận RAR thứ hai cho cùng RACH occasion", T0B, [(AI, "if key in self._rar_cache:" + NL + S12 + "    return", "if False:" + NL + S12 + "    return")]),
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
        open(p, 'w', encoding='utf8').write(s.replace(old, new, 1))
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
