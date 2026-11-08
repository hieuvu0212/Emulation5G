"""Review 24 - đo phần sửa của Review 23 bằng hành vi (P165..P169).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t24_probes.py
Không chạy song song với pytest (cổng 38412/80).
"""
import os, sys, logging, socket, time, warnings
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'review')); from _fakeair import FakeAir
logging.disable(logging.CRITICAL)
warnings.filterwarnings("ignore")
from emu5g.common.simclock import LocalClock
from emu5g.radio.air import AirProcess, AirClient
from emu5g.ue.rrc_conn import UeRrcConnController
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.rrc.nr_rrc_dcch import encode_dl_information_transfer, encode_ul_information_transfer


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait(cond, t=3.0):
    end = time.time() + t
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


class SpyN2:
    """n2_client giả của gNB: ghi lại NAS gNB chuyển lên AMF theo C-RNTI."""
    _loop = None

    def __init__(self):
        self.calls = []

    async def _noop(self):
        return None

    def send_initial_ue_message(self, c_rnti, nas_pdu, **kw):
        self.calls.append(("InitialUE", c_rnti, nas_pdu)); return self._noop()

    def send_uplink_nas_transport(self, c_rnti, nas_pdu, **kw):
        self.calls.append(("UplinkNAS", c_rnti, nas_pdu)); return self._noop()


class SpyNas:
    def __init__(self):
        self.dl = []

    def handle_dl_nas(self, b):
        self.dl.append(b)


def pdcp_pdu(side, rrc, sn):
    p = PdcpEntity(rb_id=1, is_srb=True, entity_side=side)
    p.tx_sn = sn
    return p.send(rrc).hex()


# Dựng mạng: AirProcess, gNB pci 1 (có SpyN2), hai UE ue_1, ue_2 làm RACH thật tới RRC_CONNECTED, gNB thứ hai pci 2
clock = LocalClock(); clock.on_tick(0)
port = free_port()
ap = AirProcess(host="127.0.0.1", port=port, clock=clock); ap.start()
cs = []
try:
    ga = AirClient(entity_id="gnb1", entity_type="gnb", air_port=port, pci=1, local_clock=clock, position=(0.0, 0.0)); ga.connect(); cs.append(ga)
    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=ga)
    spy_n2 = SpyN2(); gnb.n2_client = spy_n2
    g2 = AirClient(entity_id="gnb2", entity_type="gnb", air_port=port, pci=2, local_clock=clock, position=(9000.0, 0.0)); g2.connect(); cs.append(g2)
    ues, uas = [], []
    for i, n in enumerate(["ue_1", "ue_2"]):
        ua = AirClient(entity_id=n, entity_type="ue", air_port=port, pci=1, local_clock=clock, position=(50.0, 0.0)); ua.connect(); cs.append(ua)
        ues.append(UeRrcConnController(ue_id=n, clock=clock, pci=1, seed=100 + i, air_client=ua)); uas.append(ua)
    time.sleep(0.2)
    for ue in ues:
        ue.start_connection(preamble_index=23 + ues.index(ue), slot=0)
    for t in range(10, 4000, 10):
        clock.on_tick(t); time.sleep(0.002)
        if all(ue.state == "RRC_CONNECTED" for ue in ues):
            break
    time.sleep(0.3)
    ue1, ue2 = ues
    ua2 = uas[1]
    c1 = ue1.c_rnti
    print(f"[mạng] (state, C-RNTI) ue_1={(ue1.state, ue1.c_rnti)}, ue_2={(ue2.state, ue2.c_rnti)}; NAS gNB đã chuyển lên AMF: {[(k, c) for k, c, _ in spy_n2.calls]}")

    # P165: UE ue_2 gửi DL-DCCH (ue_id=ue_1, C-RNTI của ue_1) lên Air -> ue_1 có nhận NAS giả không
    spy_nas = SpyNas(); ue1.nas = spy_nas
    ua2.send({"msg_type": "DL_DCCH_MESSAGE", "ue_id": "ue_1", "pci": 1, "c_rnti": c1, "channel": "nr-rrc.dl.dcch",
              "pdcp_pdu": pdcp_pdu("gnb", encode_dl_information_transfer(dedicated_nas_bytes=b"\x7e\x00GIA_TU_UE2"), 20)})
    time.sleep(0.3)
    from_ue = list(spy_nas.dl)
    # cùng việc đó nhưng từ gNB khác cell (pci 2) ghi pci=1 trong bản tin
    g2.send({"msg_type": "DL_DCCH_MESSAGE", "ue_id": "ue_1", "pci": 1, "c_rnti": c1, "channel": "nr-rrc.dl.dcch",
             "pdcp_pdu": pdcp_pdu("gnb", encode_dl_information_transfer(dedicated_nas_bytes=b"\x7e\x00GIA_TU_GNB2"), 21)})
    time.sleep(0.3)
    from_gnb2 = [b for b in spy_nas.dl if b not in from_ue]
    print(f"[P165] UE ue_2 gửi DL_DCCH_MESSAGE (ue_id=ue_1, C-RNTI {c1}) qua Air -> NAS tới UeNas của ue_1: {from_ue}; "
          f"gNB pci 2 gửi DL-DCCH ghi pci=1 cho ue_1 -> {from_gnb2} "
          f"(đúng: [] và []; AirProcess chỉ nhận DL-DCCH từ gnb/enb và lấy pci theo thực thể gửi, như RAR/Msg4/BROADCAST đã làm)")

    # P166: UE ue_2 gửi UL-DCCH mang C-RNTI của ue_1 -> gNB có chuyển NAS lên AMF dưới tên ue_1 không
    n0 = len(spy_n2.calls)
    ua2.send({"msg_type": "UL_DCCH_MESSAGE", "ue_id": "ue_1", "pci": 1, "c_rnti": c1, "channel": "nr-rrc.ul.dcch",
              "pdcp_pdu": pdcp_pdu("ue", encode_ul_information_transfer(dedicated_nas_bytes=b"\x7e\x00GIA_UL_UE2"), 20)})
    time.sleep(0.3)
    print(f"[P166] UE ue_2 gửi UL_DCCH_MESSAGE với C-RNTI {c1} của ue_1 -> gNB chuyển lên AMF: {[(k, c, n) for k, c, n in spy_n2.calls[n0:]]} "
          f"(đúng: []; AirProcess ghi ue_id = thực thể gửi như với Msg3, gNB so ue_id đó với ngữ cảnh của C-RNTI)")
finally:
    for c in cs:
        try:
            c.close()
        except Exception:
            pass
    ap.stop()


# P167: gNB không có air_client: DL-DCCH đi đâu
c = LocalClock(); c.on_tick(0)
g = GnbRrcConnController(cell_id="gnb1", clock=c, pci=1)
u = UeRrcConnController(ue_id="u167", clock=c, pci=1, seed=4, air_client=FakeAir())
u.start_connection(preamble_index=5)
rar = g._handle_msg1({"preamble_index": 5, "slot": 0, "pci": 1}); u.handle_incoming_message(rar)
m4 = g.handle_msg3({"ue_id": "u167", "tc_rnti": u.tc_rnti, "raw_hex": u.msg3_bytes.hex()})
try:
    out = g.send_dl_information_transfer(m4["tc_rnti"], b"\x7e\x00\x56")
    r167 = f"không raise, trả {type(out).__name__}, bản tin không đi đâu"
except Exception as e:
    r167 = f"raise {type(e).__name__}"
print(f"[P167] GnbRrcConnController không air_client: send_dl_information_transfer -> {r167} "
      f"(đúng: raise như phía UE; Review 23 §4.2 chỉ yêu cầu phía UE, đây là mục mới)")


# P168: tham số send_callback của UeRrcConnController/start_rrc_setup còn không, có ai gọi không
called = []
try:  # Review 25: bỏ tham số thì truyền vào phải TypeError; bắt để probe chạy tiếp
    u = UeRrcConnController(ue_id="u168", clock=LocalClock(), pci=1, seed=4, air_client=FakeAir(), send_callback=called.append)
    u.start_connection(preamble_index=5)
    r168 = f"nhận; sau start_connection số lần gọi: {len(called)}; UE còn thuộc tính send_callback: {hasattr(u, 'send_callback')}"
except TypeError as e:
    r168 = f"TypeError ({e})"
print(f"[P168] UeRrcConnController(..., send_callback=...) -> {r168} (đúng: TypeError; nhận rồi bỏ lặng lẽ làm người gọi tưởng bản tin đi qua callback)")


# P169: hồ sơ khai tách test_7 thành test_7a/test_7b
src = open("tests/test_t1_1_rach_rrc_setup.py", encoding="utf8").read()
print(f"[P169] test_t1_1 có test_7a: {'def test_7a' in src}; test_7b: {'def test_7b' in src}; test_7 cũ: {'def test_7_missing_mac_ce_or_ce_mismatch_prevents_connected' in src} "
      f"(hồ sơ §2 khai 'tách thành 2 test riêng biệt test_7a_... và test_7b_...')")
