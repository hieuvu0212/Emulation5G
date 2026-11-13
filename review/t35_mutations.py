"""Review 35 - đột biến cho đợt sửa theo Review 34 (J1..J8): kiểm cấu hình khi khởi tạo gNB.
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t35_mutations.py [tiền tố, ví dụ J3] [--all] [--root THƯ_MỤC]
--all: chạy cả tests/ (-m "not slow") thay cho tests/test_t2_4_as_security.py.
--root: chạy trên bản sao khác (ví dụ snapshot git archive của một commit).
Không chạy song song với pytest khác: test T2.x bind 127.0.0.5:38412, 127.0.0.8:80, 127.0.0.9:80.
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if '--root' in sys.argv:
    ROOT = os.path.abspath(sys.argv[sys.argv.index('--root') + 1])
GR = os.path.join('emu5g', 'gnb', 'rrc_conn.py')
T24 = ('tests/test_t2_4_as_security.py',)
MUTS = [
 ("J1 bỏ kiểm str của integ_algos", [(GR, "if isinstance(integ_algos, str):", "if False:")]),
 ("J2 bỏ kiểm str của ciph_algos", [(GR, "if isinstance(ciph_algos, str):", "if False:")]),
 ("J3 bỏ kiểm integ_algos rỗng", [(GR, "if not integ_algos:", "if False:")]),
 ("J4 bỏ kiểm ciph_algos rỗng", [(GR, "if not ciph_algos:", "if False:")]),
 ("J5 bỏ kiểm require_ciphering chỉ có nea0", [(GR, "if not ciph_non_zero:", "if False:")]),
 ("J6 coi nea0 là thuật toán mã hóa thật", [(GR, 'ciph_non_zero = [a for a in ciph_algos if a != "nea0"]',
                                             'ciph_non_zero = [a for a in ciph_algos]')]),
 ("J7 kiểm nea0 cả khi không đòi mã hóa", [(GR, "        if require_ciphering:\n            ciph_non_zero",
                                            "        if True:\n            ciph_non_zero")]),
 ("J8 kiểm str chỉ là ValueError, không TypeError", [(GR, "class AlgorithmTypeError(TypeError, ValueError):",
                                                      "class AlgorithmTypeError(ValueError):")]),
]

args = [a for a in sys.argv[1:] if not a.startswith('--') and os.path.abspath(a) != ROOT]
tests = ('tests',) if '--all' in sys.argv else T24
if args:
    MUTS = [m for m in MUTS if m[0].split()[0] in args]
caught = skipped = 0
for name, pairs in MUTS:
    d = tempfile.mkdtemp()
    for x in ('emu5g', 'tests', 'data', 'tools'):
        if os.path.isdir(os.path.join(ROOT, x)):
            shutil.copytree(os.path.join(ROOT, x), os.path.join(d, x), ignore=shutil.ignore_patterns('__pycache__'))
    for f in ('pytest.ini', 'radio_config.yaml', 'COVERAGE.md'):
        shutil.copy(os.path.join(ROOT, f), d)
    applied = True
    for path, old, new in pairs:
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
    print(f"  [{'BẮT ĐƯỢC' if ok else 'LỌT    '}] {name:50s} -> {last}", flush=True)
    shutil.rmtree(d, ignore_errors=True)
print(f"  Tổng: test bắt được {caught}/{len(MUTS)} đột biến" + (f" ({skipped} không áp được)" if skipped else ""))
