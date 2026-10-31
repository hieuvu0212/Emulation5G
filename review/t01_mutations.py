"""Review T0.1 - đột biến code emu5g/crypto (không phải test). Test tốt phải FAIL với mọi đột biến làm sai thuật toán.
Chạy: review/.venv/Scripts/python.exe review/t01_mutations.py
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
MUTS = [
 ("A1 Milenage r5 = 96 -> 64",            "milenage.py", "_R_CONST: list[int] = [64, 0, 32, 64, 96]", "_R_CONST: list[int] = [64, 0, 32, 64, 64]"),
 ("A2 Milenage c5 = ..08 -> ..10",        "milenage.py", "for val in (1, 2, 4, 8)]", "for val in (1, 2, 4, 16)]"),
 ("A3 rot sang phải thay vì trái",         "milenage.py", "return x[r_bytes:] + x[:r_bytes]", "return x[-r_bytes:] + x[:-r_bytes] if r_bytes else x"),
 ("A4 f1* lấy nhầm OUT1[0:8]",             "milenage.py", "return out1[8:16]", "return out1[:8]"),
 ("A5 RES lấy nhầm OUT2[0:8]",             "milenage.py", "res = out2[8:16]  # 64 bits", "res = out2[:8]  # 64 bits"),
 ("B1 KDF: độ dài Li 1 byte thay vì 2",    "kdf.py", 's_parts.append(len(p_bytes).to_bytes(2, "big"))', 's_parts.append(len(p_bytes).to_bytes(1, "big"))'),
 ("B2 RES* lấy 128 bit đầu thay vì cuối",  "kdf.py", "    out = kdf(key, 0x6B, serving_network_name, rand, res)\n    return out[-16:]", "    out = kdf(key, 0x6B, serving_network_name, rand, res)\n    return out[:16]"),
 ("B3 K_gNB access type 3GPP = 0x02",      "kdf.py", "count: int = 0, access_type: int = 1", "count: int = 0, access_type: int = 2"),
 ("B4 K_NASint dùng P0 0x01 (của enc)",    "kdf.py", "    p0 = bytes([0x02])\n    p1 = bytes([algorithm_id])\n    out = kdf(k_amf", "    p0 = bytes([0x01])\n    p1 = bytes([algorithm_id])\n    out = kdf(k_amf"),
 ("B5 K_SEAF FC 0x6C -> 0x6D",             "kdf.py", "return kdf(k_ausf, 0x6C, serving_network_name)", "return kdf(k_ausf, 0x6D, serving_network_name)"),
 ("B6 K_RRCint P0 0x04 -> 0x02 (lỗi cũ PLAN)", "kdf.py", "    p0 = bytes([0x04])", "    p0 = bytes([0x02])"),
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
