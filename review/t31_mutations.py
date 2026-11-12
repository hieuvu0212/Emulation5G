"""Review 31 - đột biến cho T2.4 (F1..F16).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t31_mutations.py [tiền tố, ví dụ F3]
Không chạy song song với pytest khác: test T2.x bind 127.0.0.5:38412, 127.0.0.8:80, 127.0.0.9:80.
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
NL = chr(10)
P = lambda *a: os.path.join('emu5g', *a)
GR, UR, AN, PD, AA = P('gnb', 'rrc_conn.py'), P('ue', 'rrc_conn.py'), P('amf', 'n2.py'), P('protocols', 'pdcp.py'), P('amf', 'auth.py')
T24 = ('tests/test_t2_4_as_security.py',)
ALL = ('tests',)
S8, S12, S16 = ' ' * 8, ' ' * 12, ' ' * 16
UE_SMC_SEC = ("key_int=self.k_rrc_int," + NL + S16 + "key_enc=self.k_rrc_enc," + NL + S16 + "enable_integrity=True," + NL
              + S16 + "enable_ciphering=False," + NL + S16 + "enable_tx_ciphering=False,")
GNB_SEC = ("key_int=k_rrc_int," + NL + S12 + "key_enc=k_rrc_enc," + NL + S12 + "enable_integrity=True," + NL
           + S12 + "enable_ciphering=False," + NL + S12 + "enable_tx_ciphering=False," + NL + S12 + "enable_rx_ciphering=False,")
MUTS = [
 ("F1 gNB không bật mã hóa DL sau khi gửi SMC", T24, [(GR, "srb1_pdcp.tx_ciphering_enabled = True", "pass")]),
 ("F2 gNB bật giải mã UL ngay từ SMC (trước Complete)", T24, [(GR, GNB_SEC, GNB_SEC.replace("enable_rx_ciphering=False", "enable_rx_ciphering=True"))]),
 ("F3 UE mã hóa SecurityModeComplete", T24, [(UR, UE_SMC_SEC, UE_SMC_SEC.replace("enable_tx_ciphering=False", "enable_tx_ciphering=True"))]),
 ("F4 AMF dùng UL NAS COUNT + 1 cho K_gNB", T24, [(AN, "count=ul_count, access_type=1", "count=ul_count + 1, access_type=1")]),
 ("F5 K_gNB với access type 0x02 ở cả AMF và UE", T24,
  [(AN, "count=ul_count, access_type=1", "count=ul_count, access_type=2"), (UR, "count=ul_count, access_type=1", "count=ul_count, access_type=2")]),
 ("F6 PDCP đặt lại COUNT gửi khi bật bảo mật", ALL,
  [(PD, S8 + "self.integrity_enabled = bool(enable_integrity and self._key_int is not None)" + NL,
    S8 + "self.integrity_enabled = bool(enable_integrity and self._key_int is not None)" + NL + S8 + "if enable_integrity:" + NL + S12 + "self.tx_sn = 0; self.tx_hfn = 0" + NL)]),
 ("F7 UE gửi SecurityModeFailure có bảo vệ toàn vẹn", T24, [(UR, "self.srb1_pdcp.integrity_enabled = False", "pass")]),
 # Review 33: F8, F14 đổi neo theo mã đã sửa ở 50706fb, 05e088c
 ("F8 gNB nhận NEA0 khi đòi mã hóa", T24, [(GR, 'if not (self.require_ciphering and a == "nea0")]', "]"),
                                          (GR, 'elif algo == "nea0" and not self.require_ciphering:', 'elif algo == "nea0":')]),
 ("F9 UE nhận NEA0 khi đòi mã hóa", T24, [(UR, 'if ciph_algo == "nea0" and self.require_ciphering:', "if False:")]),
 ("F10 UE nhận mọi thuật toán toàn vẹn", T24, [(UR, 'if integ_algo != "nia2":', "if False:")]),
 ("F11 gNB không giữ NAS-PDU của ICS", T24, [(GR, 'ctx["nas_pdu"] = named_ies["nas_pdu"]', "pass")]),
 ("F12 UE không bật mã hóa sau Complete", T24, [(UR, "self.srb1_pdcp.ciphering_enabled = True", "pass")]),
 ("F13 gNB không bật giải mã UL sau Complete", T24, [(GR, "srb1_pdcp.rx_ciphering_enabled = True", "pass")]),
 ("F14 UE MAC-I sai ở SMC thì bỏ lặng lẽ, không gửi Failure", T24,
  [(UR, 'MAC-I mismatch; sending SecurityModeFailure")' + NL + " " * 12 + "self._send_security_mode_failure(tx_id=tx_id)" + NL,
        'MAC-I mismatch; sending SecurityModeFailure")' + NL + " " * 12 + "pass" + NL)]),
 ("F15 AMF không lưu UL COUNT của SMC Complete", T24, [(AA, S8 + "ctx.last_rx_ul_count = rx_count" + NL, "")]),
 ("F16 gNB gửi SMC đã mã hóa", T24, [(GR, GNB_SEC, GNB_SEC.replace("enable_tx_ciphering=False", "enable_tx_ciphering=True"))]),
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
