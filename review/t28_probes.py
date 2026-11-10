"""Review 28 - đo đợt sửa theo Review 27 (P182..P185).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t28_probes.py
"""
import os, sys, logging, asyncio, socket, time
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); os.chdir(ROOT)
logging.disable(logging.CRITICAL)
from emu5g.common.simclock import LocalClock
from emu5g.ue.usim import Usim
from emu5g.ue.nas import UeNas
from emu5g.amf.auth import AmfAuthController
from emu5g.amf.ue_ctx import AmfUeContext
from emu5g.nas.fgmm import build_registration_request
from emu5g.nas.security import NasSecurityContext, NAS_DIR_UPLINK
from emu5g.radio.air import AirProcess, AirClient

K_SEAF = bytes(range(1, 33))
SUPI = "imsi-001010000000001"

# P182: NasSecurityContext với 5G-IA0 (integ_algo=0)
try:
    c = NasSecurityContext(k_amf=bytes(32), ciph_algo=0, integ_algo=0)
    wire = c.protect_nas_pdu(b"\x7e\x00\x41\x01", sec_hdr_type=2, direction=NAS_DIR_UPLINK)
    rx = NasSecurityContext(k_amf=bytes(32), ciph_algo=0, integ_algo=0)
    forged = bytes([0x7E, 0x02, 0, 0, 0, 0, 0x00]) + b"\x7e\x00\x45\x09\x00GIA"
    plain, _, _ = rx.unprotect_nas_pdu(forged, direction=NAS_DIR_UPLINK)
    r182 = f"tạo được; MAC gửi đi = {wire[2:6].hex()}; bản tin giả MAC 00000000 do bất kỳ ai dựng -> nhận, ra {plain.hex()}"
except Exception as e:
    r182 = f"raise {type(e).__name__}: {e}"
print(f"[P182] NasSecurityContext(integ_algo=5G-IA0) -> {r182} "
      f"(đúng: raise như trước commit a8bbdcc; 5G-IA0 cấm ngoài cuộc gọi khẩn, TS 33.501 §5.11.1.1 / TS 24.501 §4.4.4.1)")


async def p183():
    clock = LocalClock(); clock.on_tick(0)
    usim = Usim(supi=SUPI, subscribers_path="data/subscribers.yaml")
    ue = UeNas(usim=usim, clock=clock, send_ul_nas=lambda b: None, allow_nea0=False)
    ue.k_seaf = K_SEAF; ue.ngksi = 0
    ue.record_registration_request(build_registration_request(mcc="001", mnc="01", msin="0000000001"))
    amf = AmfAuthController(clock=clock, allow_nea0=True)
    ctx = AmfUeContext(amf_ue_ngap_id=1, ran_ue_ngap_id=101, supi=SUPI, ngksi=0, k_seaf=K_SEAF,
                       security_capabilities=dict(ue.sent_ue_sec_cap))
    smcp = ue.handle_dl_nas(await amf.initiate_smc(ctx, send_nas_callback=lambda b: None))
    await amf.handle_security_mode_complete(ctx, smcp)
    before = (ctx.nas_sec_ctx.ciph_algo, ue.nas_sec_ctx.ciph_algo)
    # SMC thứ hai đổi sang 5G-EA0; UE cấu hình cấm EA0 nên gửi Reject
    rej = ue.handle_dl_nas(await amf.initiate_smc(ctx, send_nas_callback=lambda b: None, ciph_algo=0))
    res = await amf.handle_security_mode_reject(ctx, rej) if rej else None
    after = (ctx.nas_sec_ctx.ciph_algo, ue.nas_sec_ctx.ciph_algo)
    dl = amf.protect_dl_nas(ctx, b"\x7e\x00\x54\x00")
    got = ue.handle_dl_nas(dl)
    print(f"[P183] ngữ cảnh đang chạy (AMF, UE) ciph={before}; AMF gửi SMC đổi sang EA0, UE từ chối -> {res and res.get('status')} cause {res and res.get('cause')}; "
          f"sau đó ciph (AMF, UE)={after}; DL NAS tiếp theo của AMF có hdr {dl[1]}, UE giải ra {ue.dl_nas_received[-1].hex() if ue.dl_nas_received else None} "
          f"(đúng: AMF giữ nguyên ngữ cảnh cũ (2, 2) khi SMC bị từ chối; chỉ đổi thuật toán khi nhận SMC Complete)")


asyncio.run(p183())


# P184: Msg1 không có RAR (không gNB) ở nhiều slot -> bảng _prach_records có được dọn không
clock = LocalClock(); clock.on_tick(0)
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
ap = AirProcess(host="127.0.0.1", port=port, clock=clock); ap.start()
try:
    u = AirClient(entity_id="ue_x", entity_type="ue", air_port=port, pci=1, local_clock=clock); u.connect()
    time.sleep(0.2)
    for t in range(0, 500, 10):
        clock.on_tick(t)
        u.send({"msg_type": "PRACH_MSG1", "pci": 1, "preamble_index": 5, "slot": t})
    time.sleep(0.3)
    n_mid = len(ap._prach_records)
    clock.on_tick(5000); time.sleep(0.2)
    print(f"[P184] 50 Msg1 ở 50 slot, không gNB trả RAR -> _prach_records còn {n_mid} khóa; sau 5 s giờ ảo còn {len(ap._prach_records)} "
          f"(đúng: về 0 sau ra-ResponseWindow; Review 27 §4.4 'Xóa bản ghi bằng hạn giờ ảo để bảng không phình (T02b-6/P35)')")
    u.close()
finally:
    ap.stop()
