"""Review 32 - đột biến cho đợt sửa theo Review 31 (G1..G12).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t32_mutations.py [tiền tố, ví dụ G3]
Không chạy song song với pytest khác: test T2.x bind 127.0.0.5:38412, 127.0.0.8:80, 127.0.0.9:80.
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
NL = chr(10)
P = lambda *a: os.path.join('emu5g', *a)
GR, UR, UN, CO = P('gnb', 'rrc_conn.py'), P('ue', 'rrc_conn.py'), P('ue', 'nas.py'), P('ngap', 'codec.py')
T24 = ('tests/test_t2_4_as_security.py',)
S8, S12, S16, S20 = ' ' * 8, ' ' * 12, ' ' * 16, ' ' * 20
GNB_FAIL_RESET = (S16 + "if srb1_pdcp:" + NL + S20 + "srb1_pdcp.set_security(" + NL)
MUTS = [
 ("G1 gNB nhận Failure không bảo vệ cả khi không chờ SMC", T24,
  [(GR, 'if ctx.get("smc_pending") and len(pdcp_bytes) >= 6:', 'if len(pdcp_bytes) >= 6:'),
   (GR, 'if ctx.get("smc_pending") and decoded_smc_fail.get("tx_id")', 'if decoded_smc_fail.get("tx_id")')]),
 ("G2 gNB nhận Failure có MAC-I khác 0 qua đường không bảo vệ", T24, [(GR, 'and rx_mac_i == b"\\x00\\x00\\x00\\x00"', '')]),
 ("G3 gNB nhận Complete khi không chờ SMC", T24, [(GR, 'if ctx.get("smc_pending") and decoded_smc_comp.get("tx_id")', 'if True or decoded_smc_comp.get("tx_id")')]),
 ("G4 gNB nhận Complete tx_id khác SMC", T24, [(GR, 'and decoded_smc_comp.get("tx_id") == ctx.get("smc_tx_id", 1):', ':')]),
 ("G5 gNB sau Failure giữ integrity và mã hóa DL", T24, [(GR, GNB_FAIL_RESET, S16 + "if False:" + NL + S20 + "srb1_pdcp.set_security(" + NL)]),
 ("G6 UE không kiểm MAC-I của SMC", T24, [(UR, "if not hmac.compare_digest(calc_mac_i, rx_mac_i):", "if False:")]),
 ("G7 UE gửi Failure khi MAC-I sai ngoài SMC (lỗi P188)", T24,
  [(UR, 'self.integrity_failures = getattr(self, "integrity_failures", 0) + 1', "self._send_security_mode_failure(tx_id=1)")]),
 ("G8 UE không cập nhật COUNT UL ở UL NAS đã bảo vệ (K_gNB lệch)", ('tests',),
  [(UN, S8 + "self.last_tx_ul_count = self.nas_sec_ctx.ul_count - 1" + NL + S8 + "self._dispatch_ul_nas(wire_pdu)",
    S8 + "self._dispatch_ul_nas(wire_pdu)")]),
 ("G9 bitmap NEA2 sai bit (0x2000)", T24, [(CO, 'if sec_cap.get("5G-EA2_128"):' + NL + S8 + "nr_enc |= 0x4000", 'if sec_cap.get("5G-EA2_128"):' + NL + S8 + "nr_enc |= 0x2000")]),
 ("G10 UE nhận DL-DCCH trước SMC bằng integrity (lỗi P187)", T24,
  [(UR, S8 + "else:" + NL + S16 + "try:" + NL + S20 + "rrc_bytes = self.srb1_pdcp.receive(pdcp_bytes) if self.srb1_pdcp else pdcp_bytes",
    S8 + "else:" + NL + S16 + "if self.nas and getattr(self.nas, 'k_amf', None) and self.srb1_pdcp:" + NL
    + S20 + "self.srb1_pdcp.set_security(key_int=derive_k_rrc_int(derive_k_gnb(self.nas.k_amf, 0, 1), 2), enable_integrity=True, enable_ciphering=False)" + NL
    + S16 + "try:" + NL + S20 + "rrc_bytes = self.srb1_pdcp.receive(pdcp_bytes) if self.srb1_pdcp else pdcp_bytes")]),
 # Review 33: G11, G12 đổi neo theo mã đã sửa ở 50706fb, 05e088c
 ("G11 UE Failure MAC-I sai mang tx_id cố định 1 (lỗi P194)", T24,
  [(UR, "SecurityModeCommand MAC-I mismatch; sending SecurityModeFailure\")" + NL + S12 + "self._send_security_mode_failure(tx_id=tx_id)",
    "SecurityModeCommand MAC-I mismatch; sending SecurityModeFailure\")" + NL + S12 + "self._send_security_mode_failure(tx_id=1)")]),
 ("G12 gNB chọn NEA0 khi đòi mã hóa", T24,
  [(GR, 'if not (self.require_ciphering and a == "nea0")]', "]"),
   (GR, 'elif algo == "nea0" and not self.require_ciphering:', 'elif algo == "nea0":')]),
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
