"""Review 27 - đột biến cho T2.3 NAS Security Mode (C1..C18).
Mỗi đột biến chạy trên bản sao trong thư mục tạm, với file test T2.3 (và e2e khi đột biến ở đường tích hợp).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t27_mutations.py [tiền tố, ví dụ C3]
Không chạy song song với pytest khác: test T2.x bind 127.0.0.5:38412, 127.0.0.8:80, 127.0.0.9:80.
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
NL = chr(10)
P = lambda *a: os.path.join('emu5g', *a)
SEC, KDF, UN, AA = P('nas', 'security.py'), P('crypto', 'kdf.py'), P('ue', 'nas.py'), P('amf', 'auth.py')
T23 = ('tests/test_t2_3_nas_security.py',)
TE = ('tests/test_t2_2_e2e.py', 'tests/test_t2_2a_aka_success.py')
S8, S12, S16 = ' ' * 8, ' ' * 12, ' ' * 16
MUTS = [
 ("C1 MAC không gồm SQN", T23, [(SEC, "mac_input = bytes([sqn_byte]) + payload", "mac_input = payload")]),
 ("C2 BEARER = 1 (cả gửi lẫn nhận)", T23, [(SEC, "NAS_BEARER_3GPP = 0", "NAS_BEARER_3GPP = 1")]),
 ("C3 SMC Complete (hdr 4) không mã hóa", T23 + TE,
  [(SEC, "should_cipher = sec_hdr_type in (" + NL + S12 + "SEC_HDR_INTEGRITY_CIPHERED," + NL + S12 + "SEC_HDR_INTEGRITY_CIPHERED_NEW_CTX," + NL,
    "should_cipher = sec_hdr_type in (" + NL + S12 + "SEC_HDR_INTEGRITY_CIPHERED," + NL)]),
 ("C4 bỏ chống phát lại", T23, [(SEC, "if est_count in seen:", "if False:")]),
 ("C5 bỏ kiểm MAC phía nhận", T23 + TE, [(SEC, "if not hmac.compare_digest(computed_mac, rx_mac):", "if False:")]),
 ("C6 SQN quay vòng không tăng overflow (UL)", T23, [(SEC, "if self.ul_sqn == 0:" + NL + S16 + "self.ul_overflow", "if False:" + NL + S16 + "self.ul_overflow")]),
 ("C7 bên nhận không ước lượng overflow khi SQN quay vòng", T23, [(SEC, "if last_sqn is not None and rx_sqn < last_sqn:", "if False:")]),
 ("C8 K_NASint P0 0x02 -> 0x04 (giá trị RRC)", T23, [(KDF, "p0 = bytes([0x02])", "p0 = bytes([0x04])")]),
 ("C9 K_AMF giữ tiền tố imsi-", T23, [(KDF, "        if supi.startswith(\"imsi-\"):" + NL + S12 + "supi = supi[5:]", "        pass")]),
 ("C10 UE bỏ kiểm replayed UE security capabilities", T23,
  [(UN, "decoded.get(\"replayed_ue_sec_cap\") != self.sent_ue_sec_cap" + NL + S12 + "or decoded.get(\"replayed_ue_sec_cap_raw\") != expected_cap_raw", "False")]),
 ("C11 UE nhận 5G-IA0", T23, [(UN, "if integ_algo == NAS_ALG_NIA0 or integ_algo != NAS_ALG_128_NIA2 or", "if integ_algo not in (NAS_ALG_NIA0, NAS_ALG_128_NIA2) or")]),
 ("C12 Reject luôn không bảo vệ (kể cả khi có ngữ cảnh cũ)", T23, [(UN, S8 + "if self.nas_security_active and self.nas_sec_ctx is not None:" + NL + S12 + "rej_wire", S8 + "if False:" + NL + S12 + "rej_wire")]),
 ("C13 UE chấp nhận SMC không bảo vệ (bỏ nhánh 0x5D trơn)", T23, [(UN, "if msg_type_plain == 0x5D:", "if False:")]),
 ("C14 UE không gửi IMEISV khi được hỏi", T23 + TE, [(UN, "imeisv_val = self.imeisv if", "imeisv_val = None if")]),
 ("C15 AMF không chạy T3560 cho SMC", T23, [(AA, "ctx.t3560_count = 0" + NL + NL + S8 + "if self.clock:" + NL + S12 + "self._start_t3560(ctx)" + NL + NL + S8 + "cb = send_nas_callback",
                                              "ctx.t3560_count = 0" + NL + NL + S8 + "cb = send_nas_callback")]),
 ("C16 AMF nhận SMC Complete với mọi header type", T23, [(AA, "expected_sec_hdr=SEC_HDR_INTEGRITY_CIPHERED_NEW_CTX,", "expected_sec_hdr=None,")]),
 ("C17 SMC mã hóa luôn (hdr 3 cũng mã hóa)", T23 + TE,
  [(SEC, "should_cipher = sec_hdr_type in (" + NL + S12 + "SEC_HDR_INTEGRITY_CIPHERED," + NL,
    "should_cipher = sec_hdr_type in (" + NL + S12 + "SEC_HDR_INTEGRITY_NEW_CTX," + NL + S12 + "SEC_HDR_INTEGRITY_CIPHERED," + NL)]),
 ("C18 DIRECTION đảo (UL dùng 1)", T23, [(SEC, "NAS_DIR_UPLINK = 0" + NL + "NAS_DIR_DOWNLINK = 1", "NAS_DIR_UPLINK = 1" + NL + "NAS_DIR_DOWNLINK = 0")]),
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
