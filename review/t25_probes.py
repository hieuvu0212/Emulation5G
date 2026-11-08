"""Review 25 - đo phần sửa của Review 24 (P171..P173).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t25_probes.py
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


class SpyN2:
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


clock = LocalClock(); clock.on_tick(0)
port = free_port()
ap = AirProcess(host="127.0.0.1", port=port, clock=clock); ap.start()
cs = []
try:
    ga = AirClient(entity_id="gnb1", entity_type="gnb", air_port=port, pci=1, local_clock=clock, position=(0.0, 0.0)); ga.connect(); cs.append(ga)
    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=ga)
    spy_n2 = SpyN2(); gnb.n2_client = spy_n2
    ues, uas = [], []
    for i, n in enumerate(["ue_1", "ue_2"]):
        ua = AirClient(entity_id=n, entity_type="ue", air_port=port, pci=1, local_clock=clock, position=(50.0, 0.0)); ua.connect(); cs.append(ua)
        ues.append(UeRrcConnController(ue_id=n, clock=clock, pci=1, seed=100 + i, air_client=ua)); uas.append(ua)
    time.sleep(0.2)
    for k, ue in enumerate(ues):
        ue.start_connection(preamble_index=23 + k, slot=0)
    for t in range(10, 4000, 10):
        clock.on_tick(t); time.sleep(0.002)
        if all(ue.state == "RRC_CONNECTED" for ue in ues):
            break
    time.sleep(0.3)
    ue1, ue2 = ues
    ua2 = uas[1]
    c1 = ue1.c_rnti
    print(f"[mạng] (state, C-RNTI) ue_1={(ue1.state, ue1.c_rnti)}, ue_2={(ue2.state, ue2.c_rnti)}")

    # P171: ue_2 gói DL-DCCH giả trong UNICAST (msg_type UNICAST, channel nr-rrc.dl.dcch) gửi tới ue_1
    spy_nas = SpyNas(); ue1.nas = spy_nas
    ua2.send({"msg_type": "UNICAST", "target_id": "ue_1", "channel": "nr-rrc.dl.dcch", "c_rnti": c1,
              "pdcp_pdu": pdcp_pdu("gnb", encode_dl_information_transfer(dedicated_nas_bytes=b"\x7e\x00GIA_UNICAST"), 30)})
    time.sleep(0.3)
    print(f"[P171] ue_2 gửi UNICAST (target ue_1, channel nr-rrc.dl.dcch, C-RNTI {c1}) -> NAS tới UeNas của ue_1: {spy_nas.dl} "
          f"(đúng: []; Review 24 §4.2 chỉ cho DL-DCCH từ gNB/eNB; UE chỉ coi msg_type DL-DCCH là DL-DCCH, hoặc Air không chuyển UNICAST mang kênh RRC)")

    # P172: ue_2 gửi UL-DCCH giả với C-RNTI của ue_1 (kiểm lại P166 bằng PDCP SN mới)
    n0 = len(spy_n2.calls)
    ua2.send({"msg_type": "UL_DCCH_MESSAGE", "ue_id": "ue_1", "pci": 1, "c_rnti": c1, "channel": "nr-rrc.ul.dcch",
              "pdcp_pdu": pdcp_pdu("ue", encode_ul_information_transfer(dedicated_nas_bytes=b"\x7e\x00GIA_UL"), 31)})
    # và UL-DCCH thật của ue_1 vẫn tới
    ue1.send_ul_information_transfer(b"\x7e\x00THAT_UE1")
    time.sleep(0.3)
    print(f"[P172] UL-DCCH giả từ ue_2 cho C-RNTI {c1} + UL-DCCH thật của ue_1 -> gNB chuyển lên AMF: {[(k, c, n) for k, c, n in spy_n2.calls[n0:]]} "
          f"(đúng: chỉ ('UplinkNAS', {c1}, b'~\\x00THAT_UE1'))")
finally:
    for c in cs:
        try:
            c.close()
        except Exception:
            pass
    ap.stop()


# P173: gNB không air_client, send_dl_information_transfer raise; PDCP SN của ngữ cảnh có bị tiêu không
c = LocalClock(); c.on_tick(0)
g = GnbRrcConnController(cell_id="gnb1", clock=c, pci=1)
u = UeRrcConnController(ue_id="u173", clock=c, pci=1, seed=4, air_client=FakeAir())
u.start_connection(preamble_index=5)
u.handle_incoming_message(g._handle_msg1({"preamble_index": 5, "slot": 0, "pci": 1}))
m4 = g.handle_msg3({"ue_id": "u173", "tc_rnti": u.tc_rnti, "raw_hex": u.msg3_bytes.hex()})
ctx = g.ue_contexts[m4["tc_rnti"]]
sn0 = getattr(ctx.get("srb1_pdcp"), "tx_sn", None)
try:
    g.send_dl_information_transfer(m4["tc_rnti"], b"\x7e\x00\x56"); r = "không raise"
except ConnectionError as e:
    r = "raise ConnectionError"
print(f"[P173] gNB không air_client: send_dl_information_transfer -> {r}; PDCP tx_sn trước {sn0}, sau {getattr(ctx.get('srb1_pdcp'), 'tx_sn', None)} "
      f"(đúng: raise, SN không đổi)")
