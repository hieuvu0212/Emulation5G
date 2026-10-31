"""Review 5 - 6 đột biến MỚI (Antigravity chưa thấy) vào emu5g/crypto; cùng khung với review/t01_mutations.py.
Chạy: review/.venv/Scripts/python.exe review/t01b_mutations_new.py
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
MUTS = [
 ("C1 ABBA mặc định 0x0000 -> 0x0001",        "kdf.py", 'abba: bytes = b"\\x00\\x00"', 'abba: bytes = b"\\x00\\x01"'),
 ("C2 COUNT K_gNB little-endian",             "kdf.py", 'p0 = count.to_bytes(4, "big")', 'p0 = count.to_bytes(4, "little")'),
 ("C3 KDF đảo thứ tự tham số",                "kdf.py", "for p_bytes in encoded_params:", "for p_bytes in reversed(encoded_params):"),
 ("C4 K_AUSF khóa IK||CK thay vì CK||IK",     "kdf.py", "    key = ck + ik\n    return kdf(key, 0x6A", "    key = ik + ck\n    return kdf(key, 0x6A"),
 ("C5 RES* đổi chỗ RAND và RES",              "kdf.py", "kdf(key, 0x6B, serving_network_name, rand, res)", "kdf(key, 0x6B, serving_network_name, res, rand)"),
 ("C6 bỏ chuẩn hóa tiền tố imsi-",            "kdf.py", 'if supi.startswith("imsi-"):\n            supi = supi[5:]', 'if False:\n            supi = supi[5:]'),
]
caught = 0
for name, f, old, new in MUTS:
    d = tempfile.mkdtemp()
    for x in ('emu5g', 'tests'): shutil.copytree(os.path.join(ROOT, x), os.path.join(d, x), ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copy(os.path.join(ROOT, 'pytest.ini'), d)
    p = os.path.join(d, 'emu5g', 'crypto', f); s = open(p, encoding='utf8').read()
    assert old in s, f"không thấy chuỗi đột biến cho {name}"
    open(p, 'w', encoding='utf8').write(s.replace(old, new, 1))
    r = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', 'tests/test_t0_1_crypto.py'],
                       cwd=d, capture_output=True, text=True, encoding='utf8', env=dict(os.environ, PYTHONIOENCODING='utf-8'))
    last = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-200:]
    ok = r.returncode != 0; caught += ok
    print(f"  [{'BẮT ĐƯỢC' if ok else 'LỌT    '}] {name:42s} -> {last}")
    shutil.rmtree(d, ignore_errors=True)
print(f"  Tổng: test bắt được {caught}/{len(MUTS)} đột biến")
