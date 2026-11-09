"""Review 27 - đo T2.3 (NAS Security Mode) bằng hành vi và bằng cài đặt độc lập (P175..P181).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t27_probes.py
"""
import os, sys, logging, asyncio, hashlib, hmac, struct
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); os.chdir(ROOT)
logging.disable(logging.CRITICAL)
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.cmac import CMAC
from emu5g.common.simclock import LocalClock
from emu5g.ue.usim import Usim
from emu5g.ue.nas import UeNas
from emu5g.amf.auth import AmfAuthController
from emu5g.amf.ue_ctx import AmfUeContext
from emu5g.nas.fgmm import (build_registration_request, decode_security_mode_complete, decode_registration_request,
                            build_authentication_reject)
from emu5g.nas.security import NasSecurityContext

K_SEAF = bytes(range(1, 33))
SUPI = "imsi-001010000000001"


# ---------- cài đặt độc lập theo TS 33.220 B.2, TS 33.501 A.7/A.8/D.3.1 ----------
def kdf(key, fc, *ps):
    s = bytes([fc]) + b"".join(p + struct.pack(">H", len(p)) for p in ps)
    return hmac.new(key, s, hashlib.sha256).digest()


def nia2(key, count, bearer, direction, msg):
    c = CMAC(algorithms.AES(key)); c.update(struct.pack(">I", count) + bytes([(bearer << 3) | (direction << 2), 0, 0, 0]) + msg)
    return c.finalize()[:4]


def nea2(key, count, bearer, direction, data):
    iv = struct.pack(">I", count) + bytes([(bearer << 3) | (direction << 2), 0, 0, 0]) + b"\x00" * 8
    e = Cipher(algorithms.AES(key), modes.CTR(iv)).encryptor()
    return e.update(data) + e.finalize()


def new_pair(record_reg=True, supi=SUPI):
    clock = LocalClock(); clock.on_tick(0)
    usim = Usim(supi=supi, subscribers_path="data/subscribers.yaml")
    ul = []
    ue = UeNas(usim=usim, clock=clock, send_ul_nas=ul.append)
    ue.k_seaf = K_SEAF; ue.ngksi = 0
    if record_reg:
        ue.record_registration_request(build_registration_request(mcc="001", mnc="01", msin=supi[-10:]))
    amf = AmfAuthController(clock=clock)
    ctx = AmfUeContext(amf_ue_ngap_id=1, ran_ue_ngap_id=101, supi=supi, ngksi=0, k_seaf=K_SEAF,
                       security_capabilities=dict(ue.sent_ue_sec_cap))
    return ue, ul, amf, ctx


async def main():
    # P175: SMC và SMC Complete trên dây so với cài đặt độc lập
    ue, ul, amf, ctx = new_pair()
    dl = []
    smc = await amf.initiate_smc(ctx, send_nas_callback=dl.append)
    smcp = ue.handle_dl_nas(smc)
    k_amf = kdf(K_SEAF, 0x6D, SUPI[5:].encode(), b"\x00\x00")
    k_int = kdf(k_amf, 0x69, b"\x02", b"\x02")[16:]
    k_enc = kdf(k_amf, 0x69, b"\x01", b"\x02")[16:]
    smc_mac_ok = smc[0] == 0x7E and smc[1] == 3 and smc[2:6] == nia2(k_int, 0, 0, 1, smc[6:]) and smc[6] == 0
    cp_mac_ok = smcp[1] == 4 and smcp[2:6] == nia2(k_int, 0, 0, 0, smcp[6:]) and smcp[6] == 0
    cp_plain = nea2(k_enc, 0, 0, 0, smcp[7:])
    dec = decode_security_mode_complete(cp_plain)
    ok_amf = await amf.handle_security_mode_complete(ctx, smcp)
    print(f"[P175] cài đặt độc lập (HMAC-SHA256 KDF, CMAC, AES-CTR): K_AMF khớp {ctx.k_amf == k_amf}; SMC hdr 3, SQN 0, MAC khớp {smc_mac_ok}; "
          f"SMC Complete hdr 4, SQN 0, MAC khớp {cp_mac_ok}; giải mã độc lập ra 0x{cp_plain[2]:02x}, IMEISV {dec['imeisv']}, "
          f"container {len(dec['nas_container'] or b'')} byte; AMF nhận Complete {ok_amf} (đúng: True cho mọi mục)")

    # P176: sau khi bảo mật đã kích hoạt, DL Authentication Reject KHÔNG bảo vệ
    usim_valid0 = ue.usim.is_valid
    ue.handle_dl_nas(build_authentication_reject())
    print(f"[P176] UE đã kích hoạt bảo mật NAS (active={ue.nas_security_active}); nhận Authentication Reject không bảo vệ (header 0) -> "
          f"USIM hợp lệ {usim_valid0} -> {ue.usim.is_valid}, state={ue.state} (đúng: bỏ bản tin, USIM vẫn hợp lệ; TS 24.501 §4.4.4.2 "
          f"'once the secure exchange ... has been established ... shall not process any NAS signalling messages unless ... integrity checked')")

    # P177: AMF đã kích hoạt bảo mật nhận Security Mode Reject / Authentication Response không bảo vệ
    r = amf.unprotect_ul_nas(ctx, bytes([0x7E, 0x00, 0x5F, 0x18]))
    r2 = amf.unprotect_ul_nas(ctx, bytes([0x7E, 0x00, 0x57, 0x2D, 0x10]) + b"\x00" * 16)
    print(f"[P177] AMF active={ctx.nas_security_active}; unprotect_ul_nas(Security Mode Reject hdr 0) -> {'nhận' if r else 'bỏ'}; "
          f"(Authentication Response hdr 0) -> {'nhận' if r2 else 'bỏ'} (đúng: bỏ cả hai; TS 24.501 §4.4.4.3 sau khi secure exchange đã lập)")

    # P178: phát lại SMC đã bắt được sau khi bảo mật đã chạy (UE đã gửi thêm UL)
    ue.send_protected_ul_nas(build_registration_request(mcc="001", mnc="01", msin="0000000001"))
    ue.send_protected_ul_nas(build_registration_request(mcc="001", mnc="01", msin="0000000001"))
    before = ue.nas_sec_ctx.ul_count
    n0 = len(ul)
    resp = ue.handle_dl_nas(smc)
    after = ue.nas_sec_ctx.ul_count
    same_ks = resp is not None and resp[1] == 4 and resp[6] == smcp[6]
    print(f"[P178] UE đã gửi UL tới NAS COUNT {before}; nhận lại đúng SMC cũ (phát lại) -> UE trả {'SMC Complete' if resp and resp[1] == 4 else resp and resp.hex()}, "
          f"UL COUNT {before} -> {after}; Complete mới cùng SQN {resp[6] if resp else None} với Complete đầu: {same_ks} "
          f"(đúng: bỏ SMC phát lại; nếu chấp nhận thì NAS COUNT về 0, cùng K_NASenc → lặp keystream NEA2)")

    # P179: AMF thiếu SUPI trong ngữ cảnh -> K_AMF lấy SUPI nào
    clock = LocalClock(); clock.on_tick(0)
    amf2 = AmfAuthController(clock=clock)
    ctx2 = AmfUeContext(amf_ue_ngap_id=2, ran_ue_ngap_id=102, supi=None, ngksi=0, k_seaf=K_SEAF, security_capabilities=None)
    try:
        await amf2.initiate_smc(ctx2, send_nas_callback=lambda b: None)
        r179 = f"không raise; K_AMF = KDF(..., SUPI '001010000000001'): {ctx2.k_amf == k_amf}"
    except Exception as e:
        r179 = f"raise {type(e).__name__}"
    print(f"[P179] AmfUeContext supi=None -> initiate_smc {r179} (đúng: raise; không tự lấy một SUPI gõ cứng)")

    # P180: UE chưa ghi Registration Request (record_registration_request chưa gọi), SUPI ...0002 -> container trong SMC Complete
    ue3, ul3, amf3, ctx3 = new_pair(record_reg=False, supi="imsi-001010000000002")
    smc3 = await amf3.initiate_smc(ctx3, send_nas_callback=lambda b: None)
    cp3 = ue3.handle_dl_nas(smc3)
    cont = None
    if cp3 is not None and cp3[1] == 4:
        k_amf3 = kdf(K_SEAF, 0x6D, b"001010000000002", b"\x00\x00")
        d3 = decode_security_mode_complete(nea2(kdf(k_amf3, 0x69, b"\x01", b"\x02")[16:], 0, 0, 0, cp3[7:]))
        cont = d3["nas_container"]
    reg = decode_registration_request(cont) if cont else None
    print(f"[P180] UE chưa ghi Registration Request đã gửi -> SMC Complete vẫn mang container: {cont is not None}; "
          f"container tự dựng: {({k: reg.get(k) for k in ('msin', 'ngksi', 'mcc', 'mnc') if k in reg} if reg else None)} "
          f"(đúng: container là đúng bản Registration Request UE đã gửi; không có thì không dựng bản mới, ghi lỗi hoặc gửi Reject)")


asyncio.run(main())

# P181: chuỗi gõ cứng trong mã T2.3
src = {p: open(p, encoding="utf8").read() for p in ("emu5g/amf/auth.py", "emu5g/ue/nas.py")}
print(f"[P181] 'ctx.supi or \"001010000000001\"' trong amf/auth.py: {'ctx.supi or \"001010000000001\"' in src['emu5g/amf/auth.py']}; "
      f"'\"imsi-001010000000001\"' trong ue/nas.py: {src['emu5g/ue/nas.py'].count(chr(34) + 'imsi-001010000000001' + chr(34))} lần (đúng: không có)")
