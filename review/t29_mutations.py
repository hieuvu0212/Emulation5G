"""Review 29 - đột biến cho đợt sửa theo Review 28 (E1..E8).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t29_mutations.py [tiền tố, ví dụ E3]
Không chạy song song với pytest khác: test T2.x bind 127.0.0.5:38412, 127.0.0.8:80, 127.0.0.9:80.
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
NL = chr(10)
P = lambda *a: os.path.join('emu5g', *a)
SEC, AI, AA = P('nas', 'security.py'), P('radio', 'air.py'), P('amf', 'auth.py')
T23 = ('tests/test_t2_3_nas_security.py',)
T0B = ('tests/test_t0_2b_air_rach.py', 'tests/test_t1_1_rach_rrc_setup.py')
S8, S12, S16 = ' ' * 8, ' ' * 12, ' ' * 16
SYNC = (S8 + "if self._linked_ctx is not None:" + NL + S12 + "self._linked_ctx.ul_sqn = self.ul_sqn" + NL + S12 + "self._linked_ctx.ul_overflow = self.ul_overflow" + NL
        + S12 + "self._linked_ctx.dl_sqn = self.dl_sqn" + NL + S12 + "self._linked_ctx.dl_overflow = self.dl_overflow" + NL)
MUTS = [
 ("E1 NasSecurityContext nhận lại 5G-IA0", T23, [(SEC, "    if integ_algo == NAS_ALG_NIA0:" + NL + S8 + "raise NasSecurityError(", "    if False:" + NL + S8 + "raise NasSecurityError(")]),
 ("E2 ngữ cảnh chờ không chia bảng chống phát lại (bản sao rỗng)", T23, [(SEC, "pending._seen_counts = self._seen_counts", "pending._seen_counts = {k: set() for k in self._seen_counts}")]),
 ("E3 ngữ cảnh đang chạy gửi bản tin không đồng bộ COUNT sang ngữ cảnh chờ", T23, [(SEC, SYNC, "")]),
 ("E4 AMF áp thuật toán SMC ngay khi gửi (lỗi P183)", T23,
  [(AA, "pending_ctx = existing_ctx.create_pending_context(", "existing_ctx.update_algorithms(" + NL + S16 + "ciph_algo=sel_ciph, integ_algo=sel_integ, allow_nea0=self.allow_nea0)" + NL + S12 + "pending_ctx = existing_ctx" + NL + S12 + "_unused = existing_ctx.create_pending_context(")]),
 ("E5 AirProcess không hẹn xóa bản ghi khi nhận Msg1 (lỗi P184)", T0B, [(AI, S12 + "self._prach_records[key].append(ue_id)" + NL + S12 + "self._schedule_prach_record_expiry(key)" + NL, S12 + "self._prach_records[key].append(ue_id)" + NL)]),
 ("E6 AirProcess nhận RAR cho RACH occasion đã hết hạn", T0B, [(AI, S12 + "if key not in self._prach_records:" + NL + S16 + "logger.warning(", S12 + "if False:" + NL + S16 + "logger.warning(")]),
 ("E7 T3560 hết lần 5 không bỏ ngữ cảnh chờ", T23, [(AA, S16 + "target.pending_nas_sec_ctx = None" + NL, "")]),
 ("E8 Reject không trả thuật toán đã chọn về ngữ cảnh cũ", T23,
  [(AA, S12 + "ctx.selected_ciph_algo = ctx.nas_sec_ctx.ciph_algo" + NL, "")]),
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
