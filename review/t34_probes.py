"""Review 34 - đo đợt sửa theo Review 33 (P200..P205).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t34_probes.py
"""
import os, sys, logging
from binascii import unhexlify
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); sys.path.insert(0, os.path.dirname(__file__)); os.chdir(ROOT)
logging.disable(logging.CRITICAL)
from _fakeair import FakeAir
from emu5g.common.simclock import LocalClock
from emu5g.crypto.kdf import derive_k_gnb
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.ngap.codec import encode_initial_context_setup_request, decode_ngap_pdu
from emu5g.rrc.nr_rrc_dcch import decode_rrc_security_mode_command

K_AMF = bytes(range(32))
C_RNTI = 0x0042


def gnb_with(req=True, **kw):
    clock = LocalClock(); clock.on_tick(0)
    gair = FakeAir(entity_id="gnb")
    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=gair, require_ciphering=req, **kw)
    gnb.ue_contexts[C_RNTI] = {"c_rnti": C_RNTI, "ue_id": "1", "srb1_pdcp": PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb"),
                               "state": "RRC_CONNECTED"}
    return gnb, gair


def ics(nr_enc, nr_int):
    pdu = encode_initial_context_setup_request(amf_ue_ngap_id=1, ran_ue_ngap_id=1, k_gnb=derive_k_gnb(K_AMF, 0, 1),
                                               mcc="001", mnc="01", region_id=1, set_id=1, pointer=0, sst=1,
                                               nr_enc=nr_enc, nr_int=nr_int)
    return decode_ngap_pdu(pdu)


def run(gnb, gair, nr_enc, nr_int):
    gnb.handle_initial_context_setup_request(C_RNTI, ics(nr_enc, nr_int))
    if not gair.sent:
        return None
    raw = unhexlify(gair.sent[-1]["pdcp_pdu"])
    d = decode_rrc_security_mode_command(raw[2:-4])
    return f"{d.get('ciphering_algorithm')}/{d.get('integrity_algorithm')}"


def ctor(**kw):
    try:
        gnb_with(**kw)
        return "nhận"
    except (TypeError, ValueError) as e:  # Review 35: P205 đòi TypeError, trước đây chỉ bắt ValueError
        return f"{type(e).__name__}({e})"


# P200: mọi thuật toán PDCP không cài đều bị từ chối khi khởi tạo (thay P196/P198 cũ)
for kw in ({"ciph_algos": ("nea1",)}, {"ciph_algos": ("nea3",)}, {"ciph_algos": ("nea2", "nea1")},
           {"integ_algos": ("nia0",)}, {"integ_algos": ("nia1",)}, {"integ_algos": ("nia2", "nia3")}):
    print(f"[P200] {kw} -> {ctor(**kw)} (đúng: ValueError)")

# P201: gán thẳng thuộc tính sau khởi tạo (đường P196/P198 cũ) không còn làm gNB chọn thuật toán không cài
gnb, gair = gnb_with(); gnb.configured_ciph_algos = ["nea1"]
print(f"[P201] configured_ciph_algos=['nea1'], ICS 0x8000/0x4000 -> SMC {run(gnb, gair, 0x8000, 0x4000)} (đúng: None)")
gnb, gair = gnb_with(); gnb.configured_integ_algos = ["nia0"]
print(f"[P201] configured_integ_algos=['nia0'], ICS 0x4000/0x0000 -> SMC {run(gnb, gair, 0x4000, 0x0000)} (đúng: None)")

# P202: tham số ciph_algos thật sự được dùng
gnb, gair = gnb_with(req=False, ciph_algos=("nea2",))
print(f"[P202] ciph_algos=('nea2',), không đòi mã hóa, UE NEA 0x0000 -> SMC {run(gnb, gair, 0x0000, 0x4000)} (đúng: None, vì nea0 không cấu hình)")
gnb, gair = gnb_with(req=False, ciph_algos=("nea0", "nea2"))
print(f"[P202] ciph_algos=('nea0','nea2'), không đòi mã hóa, UE NEA 0x4000 -> SMC {run(gnb, gair, 0x4000, 0x4000)} (đúng: nea0/nia2, theo thứ tự ưu tiên cấu hình)")

# P203: mặc định không đổi
gnb, gair = gnb_with()
print(f"[P203] mặc định, UE 0xE000/0xE000 -> SMC {run(gnb, gair, 0xE000, 0xE000)} (đúng: nea2/nia2)")
gnb, gair = gnb_with(req=False)
print(f"[P203] mặc định, không đòi mã hóa, UE NEA 0x4000 -> SMC {run(gnb, gair, 0x4000, 0x4000)} (đúng: nea2/nia2)")

# P204: cấu hình không bao giờ kích hoạt được bảo mật AS
for req, kw in ((True, {"integ_algos": ()}), (True, {"ciph_algos": ()}), (True, {"ciph_algos": ("nea0",)})):
    r = ctor(req=req, **kw)
    s = run(*gnb_with(req=req, **kw), 0xE000, 0xE000) if r == "nhận" else "-"
    print(f"[P204] require_ciphering={req}, {kw} -> {r}, SMC {s} (ghi nhận: cấu hình chết, nên báo lỗi khi khởi tạo)")

# P205: truyền chuỗi thay vì tuple
print(f"[P205] ciph_algos='nea2' -> {ctor(ciph_algos='nea2')} (ghi nhận: thông báo lỗi nói về ký tự 'n')")
