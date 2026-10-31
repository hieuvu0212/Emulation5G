"""Review T0.1 - đối chiếu độc lập.
(1) Milenage của reviewer (review/r1_crypto_check.py, viết ở Review 1, không dùng code emu5g) chạy trên đầu vào Test Set 1..6
    lấy từ tests/test_t0_1_crypto.py, so với giá trị 'expected' Antigravity ghi trong test.
(2) Chuỗi KDF 5G: so emu5g.crypto.kdf với cách dựng chuỗi S độc lập của reviewer.
Chạy: review/.venv/Scripts/python.exe review/t01_crosscheck.py
"""
import ast, hmac, hashlib, io, os, re, sys, contextlib
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE); sys.path.insert(0, ROOT)
with contextlib.redirect_stdout(io.StringIO()):
    import r1_crypto_check as R          # Milenage + kdf độc lập của reviewer
src = open(os.path.join(ROOT, 'tests', 'test_t0_1_crypto.py'), encoding='utf8').read()
tree = ast.parse(src)
names = {'k': 'K', 'rand': 'RAND', 'sqn': 'SQN', 'amf': 'AMF', 'op': 'OP'}
keymap = {'exp_opc': 'OPc', 'exp_f1': 'f1', 'exp_f1star': 'f1s', 'exp_f2': 'f2', 'exp_f3': 'f3', 'exp_f4': 'f4', 'exp_f5': 'f5', 'exp_f5star': 'f5s'}
print("(1) Milenage độc lập của reviewer vs giá trị expected trong test của Antigravity")
for fn in [n for n in tree.body if isinstance(n, ast.FunctionDef) and re.match(r'test_milenage_ts35_208_set\d', n.name)]:
    inp, exp = {}, {}
    for st in fn.body:
        if isinstance(st, ast.Assign) and isinstance(st.targets[0], ast.Name):
            nm = st.targets[0].id; v = st.value
            if nm in names and isinstance(v, ast.Call): inp[names[nm]] = bytes.fromhex(v.args[0].value)
            if nm in keymap and isinstance(v, ast.Constant): exp[keymap[nm]] = v.value
    r = R.milenage(inp['K'], inp['OP'], inp['RAND'], inp['SQN'], inp['AMF'])
    bad = [k for k in exp if r[k].hex() != exp[k]]
    print(f"    {fn.name}: {len(exp)}/8 giá trị, lệch: {bad if bad else 'không'}   (K={inp['K'].hex()[:8]}…)")

print("(2) emu5g.crypto.kdf vs chuỗi S do reviewer tự dựng (FC || P0 || L0(2B) || ...)")
import importlib; K = importlib.import_module("emu5g.crypto.kdf")   # gói emu5g.crypto che tên module kdf bằng hàm kdf
def ref(key, fc, *ps): return hmac.new(key, bytes([fc]) + b''.join(p + len(p).to_bytes(2, 'big') for p in ps), hashlib.sha256).digest()
key = bytes(range(32)); a, b = b'5G:mnc001.mcc001.3gppnetwork.org', bytes.fromhex('112233445566')
print("    kdf(key,0x6A,P0,P1) == HMAC(S độc lập):", K.kdf(key, 0x6A, a, b) == ref(key, 0x6A, a, b))
print("    K_AUSF/K_SEAF/K_AMF/K_NAS*/K_gNB emu5g == r1_crypto_check (Review 1):",
      all(x == y for x, y in [(K.derive_k_ausf(R.CK, R.IK, R.SNN, R.SQNxAK), R.K_AUSF), (K.derive_k_seaf(R.K_AUSF, R.SNN), R.K_SEAF),
                               (K.derive_k_amf(R.K_SEAF, R.SUPI), R.K_AMF), (K.derive_k_nas_int(R.K_AMF), R.K_NASint),
                               (K.derive_k_nas_enc(R.K_AMF), R.K_NASenc), (K.derive_k_gnb(R.K_AMF), R.K_gNB)]))
print("    K_AMF với SUPI 'imsi-001010000000001' == với '001010000000001':",
      K.derive_k_amf(R.K_SEAF, 'imsi-001010000000001') == K.derive_k_amf(R.K_SEAF, '001010000000001'))
