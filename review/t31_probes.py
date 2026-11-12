"""Review 31 - đo T2.4 (P185..P191).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t31_probes.py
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
from emu5g.ue.rrc_conn import UeRrcConnController, STATE_RRC_CONNECTED
from emu5g.ngap.codec import encode_initial_context_setup_request, decode_ngap_pdu
from emu5g.rrc.nr_rrc_dcch import encode_dl_information_transfer, decode_rrc_security_mode_command

K_AMF = bytes(range(32))
C_RNTI = 0x0042


class MockNas:
    def __init__(self, k_amf=K_AMF):
        self.k_amf = k_amf
        self.last_tx_ul_count = 0
        self.dl = []

    def handle_dl_nas(self, b):
        self.dl.append(b)


def pair(ue_k_amf=K_AMF):
    """gNB và UE nối tay qua FakeAir, cùng SRB1 COUNT như sau RRCSetup."""
    clock = LocalClock(); clock.on_tick(0)
    gair, uair = FakeAir(entity_id="gnb"), FakeAir(entity_id="ue")
    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=gair, require_ciphering=True)
    gnb.ue_contexts[C_RNTI] = {"c_rnti": C_RNTI, "ue_id": "1", "srb1_pdcp": PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb"),
                               "state": "RRC_CONNECTED"}
    ue = UeRrcConnController(ue_id="1", clock=clock, pci=1, air_client=uair, require_ciphering=True)
    ue.c_rnti = C_RNTI; ue.state = STATE_RRC_CONNECTED
    ue.srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
    ue.nas = MockNas(ue_k_amf)
    return gnb, ue, gair, uair


def ics(nr_enc, nr_int, k_amf=K_AMF):
    pdu = encode_initial_context_setup_request(amf_ue_ngap_id=1, ran_ue_ngap_id=1, k_gnb=derive_k_gnb(k_amf, 0, 1),
                                               mcc="001", mnc="01", region_id=1, set_id=1, pointer=0, sst=1,
                                               nr_enc=nr_enc, nr_int=nr_int)
    return decode_ngap_pdu(pdu)


def dl_to_ue(ue, m):
    ue.handle_incoming_message({"msg_type": "DL_DCCH_MESSAGE", "c_rnti": C_RNTI, "pdcp_pdu": m["pdcp_pdu"]})


def names(sent):
    out = []
    for m in sent:
        b = unhexlify(m["pdcp_pdu"])[2:-4]
        out.append(b[:1].hex())
    return out


# P185: ICS mang bitmap đúng TS 38.413 §9.3.1.86 cho UE chỉ có 128-NEA2/128-NIA2 (bit thứ hai = 0x4000)
gnb, ue, gair, uair = pair()
gnb.handle_initial_context_setup_request(C_RNTI, ics(0x4000, 0x4000))
ctx = gnb.ue_contexts[C_RNTI]
print(f"[P185] ICS nRencryption=0x4000, nRintegrity=0x4000 (TS 38.413 §9.3.1.86: bit 1=128-NEA1, bit 2=128-NEA2, bit 3=128-NEA3; "
      f"NEA0 không có bit) -> gNB chọn ciph={ctx.get('as_ciph_algo')}, integ={ctx.get('as_integ_algo')} "
      f"(đúng: nea2, nia2)")
if gair.sent:
    dl_to_ue(ue, gair.sent[-1])
    print(f"       UE nhận SMC đó -> as_security_active={ue.as_security_active}, as_security_failed={ue.as_security_failed}")

# P185b: bitmap mà AMF đang gửi với caps mặc định (0xA000) -> theo chuẩn là NEA1+NEA3, không có NEA2
gnb, ue, gair, uair = pair()
gnb.handle_initial_context_setup_request(C_RNTI, ics(0xA000, 0xA000))
ctx = gnb.ue_contexts[C_RNTI]
print(f"[P185b] ICS 0xA000 (tshark: 128-NEA1 Supported, 128-NEA2 Not supported, 128-NEA3 Supported) -> gNB chọn "
      f"ciph={ctx.get('as_ciph_algo')}, integ={ctx.get('as_integ_algo')} (đúng theo chuẩn: không chọn nea2/nia2 vì UE không báo hỗ trợ)")

# P185c: ICS 0x0000 = UE chỉ có NEA0 (TS 38.413 'all bits equal to 0'); gNB cấu hình đòi mã hóa
gnb, ue, gair, uair = pair()
gnb.handle_initial_context_setup_request(C_RNTI, ics(0x0000, 0x4000))
print(f"[P185c] ICS nRencryption=0x0000 (chỉ NEA0) -> gNB as_ciph_algo={gnb.ue_contexts[C_RNTI].get('as_ciph_algo')}, "
      f"số DL gửi={len(gair.sent)} (đúng: không kích hoạt)")

# P186: SMC thật lật 1 bit trong phần RRC -> UE gửi SecurityModeFailure -> gNB có nhận ra Failure không
gnb, ue, gair, uair = pair()
gnb.handle_initial_context_setup_request(C_RNTI, ics(0xE000, 0xE000))
smc = unhexlify(gair.sent[-1]["pdcp_pdu"])
print(f"[P186] SMC gốc giải ra {decode_rrc_security_mode_command(smc[2:-4])}")
bad = bytearray(smc); bad[2] ^= 0x01
dl_to_ue(ue, {"pdcp_pdu": bytes(bad).hex()})
fail = uair.sent[-1] if uair.sent else None
print(f"       UE: as_security_failed={ue.as_security_failed}, gửi {len(uair.sent)} UL, MAC-I={unhexlify(fail['pdcp_pdu'])[-4:].hex() if fail else None}; "
      f"PDCP UE sau Failure: integrity_enabled={ue.srb1_pdcp.integrity_enabled} "
      f"(đúng: False, TS 38.331 §5.3.4.3 'continue using the configuration used prior to the reception of the SecurityModeCommand')")
r = gnb.handle_ul_dcch({"c_rnti": C_RNTI, "ue_id": "1", "pdcp_pdu": fail["pdcp_pdu"]}) if fail else None
print(f"       gNB nhận Failure đó -> {r}; as_security_failed={gnb.ue_contexts[C_RNTI].get('as_security_failed')} "
      f"(đúng: gNB nhận ra securityModeFailure)")

# P187: UE đã có K_AMF (sau NAS SMC) nhưng chưa có AS SMC, nhận DLInformationTransfer không bảo vệ (gNB chưa bật bảo mật)
gnb, ue, gair, uair = pair()
nas_pdu = bytes.fromhex("7e005b")  # bất kỳ DL NAS
gnb.send_dl_information_transfer(C_RNTI, nas_pdu)
dl_to_ue(ue, gair.sent[-1])
print(f"[P187] UE có K_AMF, chưa AS SMC, nhận DLInformationTransfer thường -> NAS nhận {len(ue.nas.dl)} bản; "
      f"UE gửi {len(uair.sent)} UL ({'SecurityModeFailure' if ue.as_security_failed else '-'}); "
      f"PDCP UE integrity_enabled={ue.srb1_pdcp.integrity_enabled} (đúng: NAS nhận 1 bản, không gửi gì, integrity tắt)")

# P188: sau khi AS đã bật, DLInformationTransfer có MAC-I sai -> UE phản ứng thế nào
gnb, ue, gair, uair = pair()
gnb.handle_initial_context_setup_request(C_RNTI, ics(0xE000, 0xE000))
dl_to_ue(ue, gair.sent[-1])
gnb.handle_ul_dcch({"c_rnti": C_RNTI, "ue_id": "1", "pdcp_pdu": uair.sent[-1]["pdcp_pdu"]})
n_ul = len(uair.sent); before = (ue.as_security_active, gnb.ue_contexts[C_RNTI].get('as_security_active'))
gnb.send_dl_information_transfer(C_RNTI, nas_pdu)
bad = bytearray(unhexlify(gair.sent[-1]["pdcp_pdu"])); bad[-1] ^= 0x01
dl_to_ue(ue, {"pdcp_pdu": bytes(bad).hex()})
print(f"[P188] AS đã bật (UE, gNB) = {before}; DLInformationTransfer MAC-I sai -> "
      f"UE gửi thêm {len(uair.sent) - n_ul} UL, as_security_active={ue.as_security_active}, as_security_failed={ue.as_security_failed} "
      f"(đúng: bỏ PDU, không gửi SecurityModeFailure vì không có thủ tục SMC đang chạy; TS 38.331 §5.3.4.3 chỉ áp cho SMC)")

# P189: tham số require_ciphering của UE
u = UeRrcConnController(ue_id="9", clock=LocalClock(), pci=1, air_client=FakeAir(), require_ciphering=False)
print(f"[P189] UeRrcConnController(require_ciphering=False).require_ciphering = {u.require_ciphering} (đúng: False)")

# P190: gNB nhận SecurityModeComplete khi chưa gửi SMC (chưa có ICS)
from emu5g.rrc.nr_rrc_dcch import encode_rrc_security_mode_complete, encode_ul_information_transfer
gnb, ue, gair, uair = pair()
forged = ue.srb1_pdcp.send(encode_rrc_security_mode_complete(tx_id=1))
r = gnb.handle_ul_dcch({"c_rnti": C_RNTI, "ue_id": "1", "pdcp_pdu": forged.hex()})
ctx = gnb.ue_contexts[C_RNTI]
print(f"[P190] gNB chưa gửi SMC, nhận SecurityModeComplete không bảo vệ -> {r}; as_security_active={ctx.get('as_security_active')}, "
      f"rx_ciphering_enabled={ctx['srb1_pdcp'].rx_ciphering_enabled} (đúng: bỏ, không đổi trạng thái)")
nxt = ue.srb1_pdcp.send(encode_ul_information_transfer(dedicated_nas_bytes=bytes.fromhex("7e004300")))
try:
    r2 = gnb.handle_ul_dcch({"c_rnti": C_RNTI, "ue_id": "1", "pdcp_pdu": nxt.hex()})
except Exception as e:
    r2 = f"raise {type(e).__name__}: {e}"
print(f"       ULInformationTransfer kế tiếp -> {r2} (đúng: chuyển NAS lên AMF)")

# P191: SMC chọn nia1 (UE chỉ hỗ trợ nia2) -> UE phản ứng
gnb, ue, gair, uair = pair()
gnb.handle_initial_context_setup_request(C_RNTI, ics(0xE000, 0x4000))  # theo ánh xạ của gNB: 0x4000 = nia1
smc = unhexlify(gair.sent[-1]["pdcp_pdu"]) if gair.sent else None
if smc:
    print(f"[P191] gNB gửi SMC {decode_rrc_security_mode_command(smc[2:-4])}")
    dl_to_ue(ue, gair.sent[-1])
    print(f"       UE: as_security_failed={ue.as_security_failed}, UL gửi {len(uair.sent)}")
