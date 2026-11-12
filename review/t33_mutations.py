"""Review 33 - đột biến cho đợt sửa theo Review 32 (H1..H8).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t33_mutations.py [tiền tố, ví dụ H3]
Không chạy song song với pytest khác: test T2.x bind 127.0.0.5:38412, 127.0.0.8:80, 127.0.0.9:80.
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
NL = chr(10)
P = lambda *a: os.path.join('emu5g', *a)
GR, UR = P('gnb', 'rrc_conn.py'), P('ue', 'rrc_conn.py')
T24 = ('tests/test_t2_4_as_security.py',)
S16, S20 = ' ' * 16, ' ' * 20
MUTS = [
 ("H1 gNB bỏ danh sách mã hóa cấu hình, nhận mọi NEA UE báo", T24,
  [(GR, "ciph_candidates = [a for a in self.configured_ciph_algos if",
        'ciph_candidates = [a for a in ["nea2", "nea1", "nea3", "nea0"] if')]),
 ("H2 gNB bỏ danh sách toàn vẹn cấu hình, nhận mọi NIA UE báo", T24,
  [(GR, "for algo in self.configured_integ_algos:", 'for algo in ["nia2", "nia1", "nia3"]:')]),
 ("H3 UE nhận NEA1/NEA3 trong SMC", T24, [(UR, 'if ciph_algo not in ("nea0", "nea2"):', "if False:")]),
 ("H4 gNB chọn NEA0 khi đòi mã hóa (bỏ cả hai chặn)", T24,
  [(GR, 'if not (self.require_ciphering and a == "nea0")]', "]"),
   (GR, 'elif algo == "nea0" and not self.require_ciphering:', 'elif algo == "nea0":')]),
 ("H5 gNB chỉ bỏ lọc nea0 trong danh sách (tương đương: nhánh dưới còn chặn)", T24,
  [(GR, 'if not (self.require_ciphering and a == "nea0")]', "]")]),
 ("H6 gNB không kiểm bit UE cho NEA2", T24,
  [(GR, 'if algo == "nea2" and (nr_enc_val & 0x4000):', 'if algo == "nea2":')]),
 ("H7 gNB không kiểm bit UE cho NIA2", T24,
  [(GR, 'if algo == "nia2" and (nr_int_val & 0x4000):', 'if algo == "nia2":')]),
 ("H8 UE bỏ mọi DL-DCCH thường trước AS SMC (DL NAS trước ICS mất)", T24,
  [(UR, "self._handle_security_mode_command(decoded_smc, pdcp_bytes, rrc_bytes)" + NL + S20 + "return" + NL,
        "self._handle_security_mode_command(decoded_smc, pdcp_bytes, rrc_bytes)" + NL + S20 + "return" + NL + S16 + "return" + NL)]),
 ("H8b như H8, chỉ chạy test_8 (DL NAS trước ICS qua Air)", (T24[0] + "::test_8_integration_dl_nas_before_ics_auto_ics_false",),
  [(UR, "self._handle_security_mode_command(decoded_smc, pdcp_bytes, rrc_bytes)" + NL + S20 + "return" + NL,
        "self._handle_security_mode_command(decoded_smc, pdcp_bytes, rrc_bytes)" + NL + S20 + "return" + NL + S16 + "return" + NL)]),
 ("H9 UE bỏ DL NAS sau NAS SMC, trước AS SMC (chỉ test_8)", (T24[0] + "::test_8_integration_dl_nas_before_ics_auto_ics_false",),
  [(UR, "self._handle_security_mode_command(decoded_smc, pdcp_bytes, rrc_bytes)" + NL + S20 + "return" + NL + NL
        + S16 + "try:" + NL + S20 + "decoded = decode_dl_information_transfer(rrc_bytes)" + NL
        + S20 + 'nas_bytes = decoded.get("dedicated_nas_bytes", b"")' + NL + S20 + "if self.nas and nas_bytes:",
        "self._handle_security_mode_command(decoded_smc, pdcp_bytes, rrc_bytes)" + NL + S20 + "return" + NL + NL
        + S16 + "try:" + NL + S20 + "decoded = decode_dl_information_transfer(rrc_bytes)" + NL
        + S20 + 'nas_bytes = decoded.get("dedicated_nas_bytes", b"")' + NL
        + S20 + "if self.nas and nas_bytes and not getattr(self.nas, 'nas_security_active', False):")]),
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
