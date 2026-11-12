"""Review 33 - đo đợt sửa theo Review 32 (P196..P199).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t33_probes.py
"""
import os, sys, logging, inspect
from binascii import unhexlify
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); sys.path.insert(0, os.path.dirname(__file__)); os.chdir(ROOT)
logging.disable(logging.CRITICAL)
from _fakeair import FakeAir
from emu5g.common.simclock import LocalClock
from emu5g.crypto.kdf import derive_k_gnb
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.ue.rrc_conn import UeRrcConnController, STATE_RRC_CONNECTED
from emu5g.ngap.codec import encode_initial_context_setup_request, decode_ngap_pdu
from emu5g.rrc.nr_rrc_dcch import decode_rrc_security_mode_command, decode_rrc_security_mode_failure

K_AMF = bytes(range(32))
C_RNTI = 0x0042


class MockNas:
    def __init__(self):
        self.k_amf = K_AMF
        self.last_tx_ul_count = 0
        self.dl = []

    def handle_dl_nas(self, b):
        self.dl.append(b)


def pair(req=True):
    clock = LocalClock(); clock.on_tick(0)
    gair, uair = FakeAir(entity_id="gnb"), FakeAir(entity_id="ue")
    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=gair, require_ciphering=req)
    gnb.ue_contexts[C_RNTI] = {"c_rnti": C_RNTI, "ue_id": "1", "srb1_pdcp": PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb"),
                               "state": "RRC_CONNECTED"}
    ue = UeRrcConnController(ue_id="1", clock=clock, pci=1, air_client=uair, require_ciphering=req)
    ue.c_rnti = C_RNTI; ue.state = STATE_RRC_CONNECTED
    ue.srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
    ue.nas = MockNas()
    return gnb, ue, gair, uair


def ics(nr_enc, nr_int):
    pdu = encode_initial_context_setup_request(amf_ue_ngap_id=1, ran_ue_ngap_id=1, k_gnb=derive_k_gnb(K_AMF, 0, 1),
                                               mcc="001", mnc="01", region_id=1, set_id=1, pointer=0, sst=1,
                                               nr_enc=nr_enc, nr_int=nr_int)
    return decode_ngap_pdu(pdu)


def smc_of(gair):
    raw = unhexlify(gair.sent[-1]["pdcp_pdu"])
    return decode_rrc_security_mode_command(raw[2:-4])


# P196: gNB cấu hình chỉ nea1, UE báo NEA1 -> SMC nea1 MAC-I hợp lệ tới UE
gnb, ue, gair, uair = pair()
gnb.configured_ciph_algos = ["nea1"]
gnb.handle_initial_context_setup_request(C_RNTI, ics(0x8000, 0x4000))
print(f"[P196] gNB cấu hình ['nea1'], ICS 0x8000 -> SMC {smc_of(gair) if gair.sent else None}")
if gair.sent:
    ue.handle_incoming_message({"msg_type": "DL_DCCH_MESSAGE", "c_rnti": C_RNTI, "pdcp_pdu": gair.sent[-1]["pdcp_pdu"]})
    f = unhexlify(uair.sent[-1]["pdcp_pdu"]) if uair.sent else None
    fail = decode_rrc_security_mode_failure(f[2:-4]) if f and f[-4:] == b"\x00" * 4 else None
    print(f"       UE -> as_security_active={ue.as_security_active}, Failure={fail} (đúng: Failure tx_id=1, UE không báo NEA1)")
    if uair.sent:
        r = gnb.handle_ul_dcch({"c_rnti": C_RNTI, "ue_id": "1", "pdcp_pdu": uair.sent[-1]["pdcp_pdu"]})
        print(f"       gNB nhận -> {r and r.get('status')}, as_security_failed={gnb.ue_contexts[C_RNTI].get('as_security_failed')} (đúng: FAILURE, True)")

# P197: không đòi mã hóa, UE chỉ có NEA0 (bitmap 0) -> gNB chọn nea0, UE nhận
gnb, ue, gair, uair = pair(req=False)
gnb.handle_initial_context_setup_request(C_RNTI, ics(0x0000, 0x4000))
print(f"[P197] require_ciphering=False, ICS NEA 0x0000 -> SMC {smc_of(gair) if gair.sent else None} (đúng: nea0, nia2)")
if gair.sent:
    ue.handle_incoming_message({"msg_type": "DL_DCCH_MESSAGE", "c_rnti": C_RNTI, "pdcp_pdu": gair.sent[-1]["pdcp_pdu"]})
    print(f"       UE -> as_security_active={ue.as_security_active}, as_ciph_algo={ue.as_ciph_algo} (đúng: True, nea0)")

# P198: nhánh nia0 trong vòng chọn toàn vẹn
gnb, ue, gair, uair = pair()
gnb.configured_integ_algos = ["nia0"]
gnb.handle_initial_context_setup_request(C_RNTI, ics(0x4000, 0x0000))
print(f"[P198] gNB cấu hình ['nia0'], UE NIA 0x0000 -> gNB chọn integ={gnb.ue_contexts[C_RNTI].get('as_integ_algo')}, SMC gửi={len(gair.sent)} "
      f"(ghi nhận: TS 33.501 §5.11.1.1 chỉ cho NIA0 ở phiên khẩn cấp chưa xác thực; PDCP dự án không có NIA0)")

# P199: danh sách thuật toán có cấu hình được từ ngoài không
sig = inspect.signature(GnbRrcConnController.__init__)
print(f"[P199] tham số __init__ gNB có danh sách thuật toán: {[p for p in sig.parameters if 'algo' in p]} "
      f"(ghi nhận: chỉ gán cứng trong __init__, đổi được bằng thuộc tính)")
