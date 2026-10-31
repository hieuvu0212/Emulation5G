"""Review 1 - kiểm Milenage (TS 35.206 thuật toán, TS 35.208 §4.3 Test Set 1) và KDF (TS 33.220 Annex B.2,
tham số theo TS 33.501 Annex A), cài độc lập bằng `cryptography`, không dùng CryptoMobile.

Chạy:  review/.venv/Scripts/python.exe review/r1_crypto_check.py
"""
import hmac, hashlib
from binascii import unhexlify as u, hexlify
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

def h(b): return hexlify(b).decode()
def aes(k, x): e = Cipher(algorithms.AES(k), modes.ECB()).encryptor(); return e.update(x) + e.finalize()
def xor(a, b): return bytes(i ^ j for i, j in zip(a, b))
def rot(x, r): r //= 8; return x[r:] + x[:r]

C = [bytes(16)] + [bytes(15) + bytes([i]) for i in (1, 2, 4, 8)]
R = [64, 0, 32, 64, 96]

def milenage(K, OP, RAND, SQN, AMF):
    OPc = xor(aes(K, OP), OP)
    temp = aes(K, xor(RAND, OPc))
    in1 = SQN + AMF + SQN + AMF
    out1 = xor(aes(K, xor(xor(temp, rot(xor(in1, OPc), R[0])), C[0])), OPc)
    out = [None, out1]
    for i in (2, 3, 4, 5):
        out.append(xor(aes(K, xor(rot(xor(temp, OPc), R[i - 1]), C[i - 1])), OPc))
    return dict(OPc=OPc, f1=out1[:8], f1s=out1[8:], f2=out[2][8:], f5=out[2][:6],
                f3=out[3], f4=out[4], f5s=out[5][:6])

# TS 35.208 §4.3 Test Set 1  (giá trị mong đợi chép từ chuẩn)
TS1 = dict(K='465b5ce8b199b49faa5f0a2ee238a6bc', OP='cdc202d5123e20f62b6d676ac72cb318',
           RAND='23553cbe9637a89d218ae64dae47bf35', SQN='ff9bb4d0b607', AMF='b9b9')
EXP = dict(OPc='cd63cb71954a9f4e48a5994e37a02baf', f1='4a9ffac354dfafb3', f1s='01cfaf9ec4e871e9',
           f2='a54211d5e3ba50bf', f3='b40ba9a3c58b2a05bbf0d987b21bf8cb', f4='f769bcd751044604127672711c6d3441',
           f5='aa689c648370', f5s='451e8beca43b')
PLAN = dict(f1='4a911c07d007a650')   # PLAN.md §3.6 ghi "f1 (MAC-A) OK: 4a911c07d007a650"

r = milenage(*(u(TS1[k]) for k in ('K', 'OP', 'RAND', 'SQN', 'AMF')))
print("Milenage TS 35.208 Test Set 1")
for k, v in EXP.items():
    print(f"  {k:4s} tính={h(r[k])}  chuẩn={v}  {'KHỚP' if h(r[k]) == v else 'LỆCH'}"
          + (f"   | PLAN ghi {PLAN[k]} -> {'KHỚP' if PLAN[k] == v else 'SAI'}" if k in PLAN else ''))

# ---- KDF (TS 33.220 Annex B.2): HMAC-SHA-256(Key, FC || P0 || L0 || P1 || L1 ...) ----
def kdf(key, fc, *ps):
    s = bytes([fc]) + b''.join(p + len(p).to_bytes(2, 'big') for p in ps)
    return hmac.new(key, s, hashlib.sha256).digest()

CK, IK = r['f3'], r['f4']
SQNxAK = xor(u(TS1['SQN']), r['f5'])
SNN = b'5G:mnc001.mcc001.3gppnetwork.org'
K_AUSF = kdf(CK + IK, 0x6A, SNN, SQNxAK)                                    # TS 33.501 A.2
RES_star = kdf(CK + IK, 0x6B, SNN, u(TS1['RAND']), r['f2'])[-16:]            # A.4
K_SEAF = kdf(K_AUSF, 0x6C, SNN)                                              # A.6
SUPI = b'001010000000001'
K_AMF = kdf(K_SEAF, 0x6D, SUPI, b'\x00\x00')                                 # A.7 (ABBA 0x0000)
K_NASint = kdf(K_AMF, 0x69, b'\x02', b'\x02')[-16:]                           # A.8 N-NAS-int-alg, NIA2
K_NASenc = kdf(K_AMF, 0x69, b'\x01', b'\x02')[-16:]                           # A.8 N-NAS-enc-alg, NEA2
K_gNB = kdf(K_AMF, 0x6E, (0).to_bytes(4, 'big'), b'\x01')                     # A.9 UL NAS COUNT 0, access type 3GPP
print("\nKDF (đầu vào là Test Set 1, SN name", SNN.decode() + ") - TS 33.501 Annex A KHÔNG có giá trị mong đợi để so")
for n, v in [('K_AUSF', K_AUSF), ('RES*', RES_star), ('K_SEAF', K_SEAF), ('K_AMF', K_AMF),
             ('K_NASint', K_NASint), ('K_NASenc', K_NASenc), ('K_gNB', K_gNB)]:
    print(f"  {n:8s} {h(v)}")

# Tự kiểm KDF bằng vector HMAC-SHA-256 chuẩn RFC 4231 Test Case 2 (KDF = HMAC-SHA-256 nên vector này áp dụng được)
tc2 = hmac.new(b'Jefe', b'what do ya want for nothing?', hashlib.sha256).hexdigest()
print("\nRFC 4231 TC2 HMAC-SHA-256:", 'KHỚP' if tc2 == '5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843' else 'LỆCH')
