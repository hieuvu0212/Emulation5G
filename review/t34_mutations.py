"""Review 34 - đột biến cho đợt sửa theo Review 33 (I1..I8).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t34_mutations.py [tiền tố, ví dụ I3] [--all]
--all: chạy cả tests/ (-m "not slow") thay cho tests/test_t2_4_as_security.py.
Không chạy song song với pytest khác: test T2.x bind 127.0.0.5:38412, 127.0.0.8:80, 127.0.0.9:80.
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
GR = os.path.join('emu5g', 'gnb', 'rrc_conn.py')
T24 = ('tests/test_t2_4_as_security.py',)
MUTS = [
 ("I1 gNB không kiểm danh sách toàn vẹn khi khởi tạo", [(GR, 'if a not in {"nia2"}:', "if False:")]),
 ("I2 gNB không kiểm danh sách mã hóa khi khởi tạo", [(GR, 'if a not in {"nea2", "nea0"}:', "if False:")]),
 ("I3 gNB nhận nea1 khi khởi tạo", [(GR, 'if a not in {"nea2", "nea0"}:', 'if a not in {"nea2", "nea0", "nea1"}:')]),
 ("I4 gNB nhận nia0 khi khởi tạo", [(GR, 'if a not in {"nia2"}:', 'if a not in {"nia2", "nia0"}:')]),
 ("I5 gNB bỏ qua tham số ciph_algos", [(GR, "self.configured_ciph_algos: List[str] = list(ciph_algos)",
                                        'self.configured_ciph_algos: List[str] = ["nea2", "nea0"]')]),
 ("I6 gNB bỏ qua tham số integ_algos (tương đương: chỉ nia2 hợp lệ)",
  [(GR, "self.configured_integ_algos: List[str] = list(integ_algos)", 'self.configured_integ_algos: List[str] = ["nia2"]')]),
 ("I7 mặc định ưu tiên nea0 trước nea2", [(GR, 'ciph_algos: Tuple[str, ...] = ("nea2", "nea0"),', 'ciph_algos: Tuple[str, ...] = ("nea0", "nea2"),')]),
 ("I8 gNB chỉ kiểm phần tử đầu của ciph_algos", [(GR, "for a in ciph_algos:", "for a in ciph_algos[:1]:")]),
]

args = [a for a in sys.argv[1:] if not a.startswith('--')]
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
    print(f"  [{'BẮT ĐƯỢC' if ok else 'LỌT    '}] {name:58s} -> {last}", flush=True)
    shutil.rmtree(d, ignore_errors=True)
print(f"  Tổng: test bắt được {caught}/{len(MUTS)} đột biến" + (f" ({skipped} không áp được)" if skipped else ""))
