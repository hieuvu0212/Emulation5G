"""Review 43 - thử ngược: bỏ các bước test tự làm thay mạng, xem test còn xanh không (N1..N5).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t43_mutations.py [N1 N3 ...]
Không chạy song song với pytest khác (các test bind cổng cố định).
Kết quả "LỌT" ở đây nghĩa là bước test tự làm là thừa (sản phẩm tự làm được); "ĐỎ" nghĩa là sản phẩm
không tự làm được và test đang che lỗi.
"""
import os, re, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
T4 = 'tests/test_t4_e2e_real_stack.py'; T5 = 'tests/test_t5_e2e_real_stack.py'
T6 = 'tests/test_t6_e2e_real_stack.py'; T9 = 'tests/test_t9_4_interactive_map_e2e.py'
BC = r'^(\s*)gnb\d?_air\.send\(\{"msg_type": "BROADCAST".*\}\)\s*$'
MUTS = [
 ("N1 T4 bỏ dòng test tự nối tunnel cho C-RNTI mới", T4,
  [('lit', '                gnb_pdu.tunnels[new_c_rnti] = gnb_pdu.tunnels[c_rnti]', '                pass')],
  [T4], 300),
 ("N2 T6 bỏ BROADCAST do test gửi", T6, [('re', BC, r'\1pass')],
  [T6 + '::test_story6_e2e_rlf_and_reestablishment'], 300),
 ("N3 T9 bỏ BROADCAST do test gửi", T9, [('re', BC, r'\1pass')], [T9], 300),
 ("N4 T5 bỏ MeasConfig do test gửi", T5,
  [('re', r'^(\s*)gnb1_rrc\.send_rrc_reconfiguration\(c_rnti=c_rnti, tx_id=2, meas_config=meas_cfg\)\s*$', r'\1pass')],
  [T5 + '::test_story5_e2e_xn_handover_continuous_ping_and_tau'], 300),
 ("N5 bỏ vá IocpProactor.close trong conftest (cả bộ test)", 'tests/conftest.py',
  [('lit', '        asyncio.windows_events.IocpProactor.close = _safe_iocp_close', '        pass')],
  ['tests'], 900),
]
args = [a for a in sys.argv[1:] if not a.startswith('--')]
if args:
    MUTS = [m for m in MUTS if m[0].split()[0] in args]
for name, path, subs, tests, tmo in MUTS:
    d = tempfile.mkdtemp()
    for x in ('emu5g', 'tests', 'data', 'tools', 'docs'):
        if os.path.isdir(os.path.join(ROOT, x)):
            shutil.copytree(os.path.join(ROOT, x), os.path.join(d, x), ignore=shutil.ignore_patterns('__pycache__'))
    for f in ('pytest.ini', 'radio_config.yaml', 'COVERAGE.md'):
        if os.path.exists(os.path.join(ROOT, f)):
            shutil.copy(os.path.join(ROOT, f), d)
    p = os.path.join(d, path); s = open(p, encoding='utf8').read(); n = 0
    for kind, old, new in subs:
        if kind == 'lit':
            n += s.count(old); s = s.replace(old, new)
        else:
            s, k = re.subn(old, new, s, flags=re.M); n += k
    if n == 0:
        print(f"  [KHÔNG ÁP ĐƯỢC] {name}", flush=True); shutil.rmtree(d, ignore_errors=True); continue
    open(p, 'w', encoding='utf8').write(s)
    try:
        r = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-rf', '-p', 'no:cacheprovider', '--tb=line', *tests],
                           cwd=d, capture_output=True, text=True, encoding='utf8', env=dict(os.environ, PYTHONIOENCODING='utf-8'), timeout=tmo)
        lines = r.stdout.strip().splitlines()
        last = lines[-1] if lines else r.stderr[-200:]
        failed = [l.split(' ')[1] for l in r.stdout.splitlines() if l.startswith('FAILED ')]
        why = [l for l in r.stdout.splitlines() if 'Error' in l or 'assert' in l][:2]
        res = 'ĐỎ    ' if r.returncode != 0 else 'XANH  '
        last += (f"  [{', '.join(failed)}]" if failed else '') + (f"  {why}" if why and failed else '')
    except subprocess.TimeoutExpired:
        res, last = 'TREO  ', f"treo > {tmo} s"
    print(f"  [{res}] {name} ({n} chỗ) -> {last}", flush=True)
    shutil.rmtree(d, ignore_errors=True)
