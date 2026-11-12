"""Review 32 - đo đợt sửa theo Review 31 (P192..P195).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t32_probes.py
"""
import os, sys, logging
from binascii import unhexlify
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); sys.path.insert(0, os.path.dirname(__file__)); os.chdir(ROOT)
logging.disable(logging.CRITICAL)
from _fakeair import FakeAir
from emu5g.common.simclock import LocalClock
from emu5g.crypto.kdf import derive_k_gnb, derive_k_rrc_int, derive_k_rrc_enc
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.ue.rrc_conn import UeRrcConnController, STATE_RRC_CONNECTED
from emu5g.ngap.codec import encode_initial_context_setup_request, decode_ngap_pdu
from emu5g.rrc.nr_rrc_dcch import (decode_rrc_security_mode_command, encode_rrc_security_mode_command,
                                   decode_rrc_security_mode_failure)

K_AMF = bytes(range(32))
C_RNTI = 0x0042


class MockNas:
    def __init__(self):
        self.k_amf = K_AMF
        self.last_tx_ul_count = 0
        self.dl = []

    def handle_dl_nas(self, b):
        self.dl.append(b)


def pair():
    clock = LocalClock(); clock.on_tick(0)
    gair, uair = FakeAir(entity_id="gnb"), FakeAir(entity_id="ue")
    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=gair, require_ciphering=True)
    gnb.ue_contexts[C_RNTI] = {"c_rnti": C_RNTI, "ue_id": "1", "srb1_pdcp": PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb"),
                               "state": "RRC_CONNECTED"}
    ue = UeRrcConnController(ue_id="1", clock=clock, pci=1, air_client=uair, require_ciphering=True)
    ue.c_rnti = C_RNTI; ue.state = STATE_RRC_CONNECTED
    ue.srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
    ue.nas = MockNas()
    return gnb, ue, gair, uair


def ics(nr_enc, nr_int):
    pdu = encode_initial_context_setup_request(amf_ue_ngap_id=1, ran_ue_ngap_id=1, k_gnb=derive_k_gnb(K_AMF, 0, 1),
                                               mcc="001", mnc="01", region_id=1, set_id=1, pointer=0, sst=1,
                                               nr_enc=nr_enc, nr_int=nr_int)
    return decode_ngap_pdu(pdu)


def dl_to_ue(ue, hexpdu):
    ue.handle_incoming_message({"msg_type": "DL_DCCH_MESSAGE", "c_rnti": C_RNTI, "pdcp_pdu": hexpdu})


# P192: UE chỉ báo 128-NEA1 (0x8000) và 128-NIA2; PDCP dự án chỉ cài NEA2/NIA2
gnb, ue, gair, uair = pair()
gnb.handle_initial_context_setup_request(C_RNTI, ics(0x8000, 0x4000))
ctx = gnb.ue_contexts[C_RNTI]
print(f"[P192] ICS NEA1-only (0x8000), NIA2 -> gNB chọn ciph={ctx.get('as_ciph_algo')}, số SMC gửi={len(gair.sent)} "
      f"(đúng: không kích hoạt; gNB đòi mã hóa mà chỉ cài NEA2, TS 33.501 §6.7.3.0 chọn từ danh sách của gNB giao với năng lực UE)")
if gair.sent:
    dl_to_ue(ue, gair.sent[-1]["pdcp_pdu"])
    print(f"       UE nhận SMC nea1 -> as_security_active={ue.as_security_active}, as_ciph_algo={ue.as_ciph_algo} "
          f"(đúng: Failure; UE dự án chỉ báo 5G-EA0/EA2)")

# P193: UE chỉ báo 128-NIA3 (0x2000)
gnb, ue, gair, uair = pair()
gnb.handle_initial_context_setup_request(C_RNTI, ics(0x4000, 0x2000))
ctx = gnb.ue_contexts[C_RNTI]
print(f"[P193] ICS NEA2, NIA3-only (0x2000) -> gNB chọn integ={ctx.get('as_integ_algo')}, số SMC gửi={len(gair.sent)} "
      f"(đúng: không kích hoạt; PDCP chỉ tính NIA2)")

# P194: SMC tx_id=2 có MAC-I sai -> Failure mang tx_id nào
gnb, ue, gair, uair = pair()
k_gnb = derive_k_gnb(K_AMF, 0, 1)
tx = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
tx.set_security(key_int=derive_k_rrc_int(k_gnb, 2), key_enc=derive_k_rrc_enc(k_gnb, 2), enable_integrity=True, enable_ciphering=False)
smc = bytearray(tx.send(encode_rrc_security_mode_command(tx_id=2, ciphering_algorithm="nea2", integrity_algorithm="nia2")))
smc[-1] ^= 0x01
dl_to_ue(ue, bytes(smc).hex())
f = unhexlify(uair.sent[-1]["pdcp_pdu"]) if uair.sent else None
print(f"[P194] SMC tx_id=2, MAC-I sai -> UE Failure tx_id={decode_rrc_security_mode_failure(f[2:-4])['tx_id'] if f else None} "
      f"(đúng: 2, TS 38.331 §5.3.4.3 dùng rrc-TransactionIdentifier của SMC)")

# P195: gNB sau khi gửi SMC chưa nhận Complete, UE gửi UL không bảo vệ khác (ULInformationTransfer bay trước SMC)
from emu5g.rrc.nr_rrc_dcch import encode_ul_information_transfer
gnb, ue, gair, uair = pair()
ul = ue.srb1_pdcp.send(encode_ul_information_transfer(dedicated_nas_bytes=bytes.fromhex("7e004300")))
gnb.handle_initial_context_setup_request(C_RNTI, ics(0x4000, 0x4000))
r = gnb.handle_ul_dcch({"c_rnti": C_RNTI, "ue_id": "1", "pdcp_pdu": ul.hex()})
print(f"[P195] UL NAS không bảo vệ gửi trước khi UE nhận SMC, tới gNB sau khi gNB gửi SMC -> {r} "
      f"(ghi nhận: gNB bỏ vì integrity đã bật; mạng thật cũng vậy, NAS tự gửi lại; không chặn)")
