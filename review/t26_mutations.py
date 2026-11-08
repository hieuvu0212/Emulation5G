"""Review 26 - đột biến cho phần sửa của Review 25 (B1..B3).
Mỗi đột biến chạy trên bản sao trong thư mục tạm, với file test của task đó.
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t26_mutations.py [tiền tố, ví dụ B1]
Không chạy song song với pytest khác: test T2.x bind 127.0.0.5:38412, 127.0.0.8:80, 127.0.0.9:80.
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
P = lambda *a: os.path.join('emu5g', *a)
UR = P('ue', 'rrc_conn.py')
T11 = ('tests/test_t1_1_rach_rrc_setup.py',)
T12 = ('tests/test_t1_2_rrc_setup_complete.py',)
TE = ('tests/test_t2_2_e2e.py',)
DL = "if msg_type in (\"DL_DCCH\", \"DL_DCCH_MESSAGE\"):"
MUTS = [
 ("B1 UE lại phân loại DL-DCCH theo channel (lỗi P171)", T11 + T12 + TE,
  [(UR, DL, "if msg_type in (\"DL_DCCH\", \"DL_DCCH_MESSAGE\") or msg.get(\"channel\") == \"nr-rrc.dl.dcch\":")]),
 ("B2 UE coi UNICAST là DL-DCCH", T11 + T12 + TE, [(UR, DL, "if msg_type in (\"DL_DCCH\", \"DL_DCCH_MESSAGE\", \"UNICAST\"):")]),
 ("B3 UE chỉ nhận DL_DCCH_MESSAGE, bỏ DL_DCCH (thử độ phủ: gNB chỉ gửi DL_DCCH_MESSAGE)", T11 + T12 + TE,
  [(UR, DL, "if msg_type == \"DL_DCCH_MESSAGE\":")]),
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
