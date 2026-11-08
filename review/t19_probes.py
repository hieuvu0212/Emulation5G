"""Review 19 - đo T1.1 (RACH, RRCSetup, SRB1) và cửa sổ chọn cell. P109..P116.
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t19_probes.py
"""
import os, sys, logging, subprocess, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'review')); from _fakeair import FakeAir  # Review 24: air_client bắt buộc
logging.disable(logging.CRITICAL)
from pycrate_asn1dir import RRCNR
from emu5g.common.simclock import LocalClock
from emu5g.ue.idle import UeIdleController
from emu5g.ue.rrc_conn import UeRrcConnController
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.rrc import nr_broadcast as nb
from emu5g.rrc import nr_rrc_ccch as cc
from emu5g.collector.pcapng import PcapNGWriter
from emu5g.radio import air
NR = RRCNR.NR_RRC_Definitions
TSHARK = r"D:\Tools\Wireshark\tshark.exe"
HF = ["--enable-heuristic", "mac_nr_udp", "--enable-heuristic", "mac_lte_udp"]


def feed(u, cell, pci, sib1, mib=None):
    mib = mib or nb.encode_mib(nb.build_default_mib()).hex()
    u.handle_broadcast_message({"source_id": cell, "pci": pci, "channel": "nr-rrc.bcch.bch", "name": "x", "raw_hex": mib})
    if sib1:
        u.handle_broadcast_message({"source_id": cell, "pci": pci, "channel": "nr-rrc.bcch.dl.sch", "name": "x", "raw_hex": sib1})


# P109: T300 lấy từ SIB1
s1 = nb.build_default_sib1()
s1['message'][1][1]['ue-TimersAndConstants']['t300'] = 'ms400'
clock = LocalClock(); clock.on_tick(0)
u = UeIdleController(ue_id="u109", clock=clock, position=(50.0, 0.0))
feed(u, "gnb1", 1, nb.encode_sib1(s1).hex())
for t in range(10, 200, 10):
    clock.on_tick(t)
rrc = u.start_rrc_setup(air_client=FakeAir(lambda m: None))
print(f"[P109] SIB1 t300=ms400 -> UE dùng t300_ms={rrc.t300_ms} (đúng: 400, TS 38.331 §7.1.1; REVIEW_REQUEST §2 ghi 'UE trích xuất t300 từ SIB1')")

# P110: UE thua tranh chấp có thử lại không
clock = LocalClock(); clock.on_tick(0)
sent = []
gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1)
ue1 = UeRrcConnController(air_client=FakeAir(), ue_id="UE#1", clock=clock, pci=1, seed=1)
ue2 = UeRrcConnController(ue_id="UE#2", clock=clock, pci=1, seed=2, air_client=FakeAir(sent.append))
ue1.start_connection(preamble_index=23); ue2.start_connection(preamble_index=23)
rar = gnb._handle_msg1({"preamble_index": 23}); ue1.handle_incoming_message(rar); ue2.handle_incoming_message(rar)
m4 = gnb.handle_msg3({"ue_id": "UE#1", "tc_rnti": ue1.tc_rnti, "raw_hex": ue1.msg3_bytes.hex()})
ue1.handle_incoming_message(m4); ue2.handle_incoming_message(m4)
n0 = len(sent)
for t in range(10, 5010, 10):
    clock.on_tick(t)
print(f"[P110] UE#2 thua tranh chấp -> state={ue2.state}; số bản tin UE#2 gửi thêm trong 5 s giờ ảo sau đó: {len(sent) - n0} "
      f"(đúng: backoff theo BI rồi gửi lại Msg1, TS 38.321 §5.1.5; Review 18 §5.5 'UE kia backoff rồi thử lại thành công')")

# P111: UE có kiểm nội dung RRCSetup không (SRB1)
bad = {"message": ("c1", ("rrcSetup", {"rrc-TransactionIdentifier": 1, "criticalExtensions": ("rrcSetup", {
    "radioBearerConfig": {"srb-ToAddModList": [{"srb-Identity": 2}]}, "masterCellGroup": cc.encode_cell_group_config(0)})}))}
NR.DL_CCCH_Message.set_val(bad); bad_hex = NR.DL_CCCH_Message.to_uper().hex()
clock = LocalClock(); clock.on_tick(0)
ue = UeRrcConnController(air_client=FakeAir(), ue_id="UE#3", clock=clock, pci=1, seed=3)
ue.start_connection(); rar = gnb._handle_msg1({}); ue.handle_incoming_message(rar)
ce = cc.build_contention_resolution_ce(ue.msg3_bytes).hex()
ue.handle_incoming_message({"msg_type": "MSG4_RRC_SETUP", "tc_rnti": ue.tc_rnti, "raw_hex": bad_hex, "mac_ce": {"raw_hex": ce}})
print(f"[P111] RRCSetup chỉ có srb-Identity 2 (không có SRB1) -> state={ue.state}, srb1_pdcp={'có' if ue.srb1_pdcp else 'không'} "
      f"(đúng: không coi là thiết lập SRB1; TS 38.331 §5.3.5.6.3 RRCSetup cấu hình SRB1)")

# P112: nội dung masterCellGroup
cg = cc.encode_cell_group_config(0)
NR.CellGroupConfig.from_uper(cg); v = NR.CellGroupConfig.get_val()
print(f"[P112] masterCellGroup = {cg.hex()} -> {v} (đúng: có rlc-BearerToAddModList cho SRB1, mac-CellGroupConfig, physicalCellGroupConfig, spCellConfig: "
      f"mô tả trường masterCellGroup của RRCSetup, TS 38.331 §6.2.2; Review 18 §5.5 mục 3 'tối thiểu cellGroupId 0 và rlc-BearerToAddModList cho SRB1')")

# P113: hai cài đặt RACH song song
src_air = open('emu5g/radio/air.py', encoding='utf8').read()
print(f"[P113] air.py còn UeRachController: {'class UeRachController' in src_air}; Msg3 của nó mang ue_identity chuỗi giả: "
      f"{'ue_rand_' in src_air}; emu5g/ue/rrc_conn.py import Air: {'emu5g.radio.air' in open('emu5g/ue/rrc_conn.py', encoding='utf8').read()}; "
      f"test T1.1 dùng Air: {'Air' in open('tests/test_t1_1_rach_rrc_setup.py', encoding='utf8').read()} "
      f"(đúng: một máy RACH duy nhất qua Air, Msg3/Msg4 mang PDU RRC thật; Review 18 §5.5 'Sửa: emu5g/radio/air.py hoặc nơi Msg3/Msg4 hiện mang dữ liệu giả')")

# P114: sự kiện MAC CE trong pcapng
clock = LocalClock(); clock.on_tick(0); evs = []
gnb2 = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, trace_callback=evs.append)
ue = UeRrcConnController(air_client=FakeAir(), ue_id="UE#4", clock=clock, pci=1, seed=4, trace_callback=evs.append)
ue.start_connection(); r = gnb2._handle_msg1({}); ue.handle_incoming_message(r)
m4 = gnb2.handle_msg3({"ue_id": "UE#4", "tc_rnti": ue.tc_rnti, "raw_hex": ue.msg3_bytes.hex()}); ue.handle_incoming_message(m4)
d = tempfile.mkdtemp(); pc = os.path.join(d, 'p114.pcapng'); w = PcapNGWriter(pc)
n = [w.write_event(e) or 0 for e in evs if e.get('kind') == 'msg']; w.close()
out = subprocess.run([TSHARK, *HF, "-r", pc, "-T", "fields", "-e", "frame.number", "-e", "frame.protocols", "-e", "_ws.col.Info", "-e", "_ws.malformed", "-e", "_ws.expert.severity"],
                     capture_output=True, text=True).stdout.strip().splitlines()
print(f"[P114] sự kiện msg: {[(e['name'], e['proto']) for e in evs if e.get('kind') == 'msg']}; khung ghi {n}; tshark: {out} "
      f"(đúng: MAC CE nằm trong MAC PDU DL-SCH có subheader LCID 62 và giải mã thành 'UE Contention Resolution Identity', 0 malformed)")

# P115: cửa sổ chọn cell giữ ứng viên đã hết phù hợp
clock = LocalClock(); clock.on_tick(0)
u = UeIdleController(ue_id="u115", clock=clock, position=(50.0, 0.0))
feed(u, "gnb1", 1, nb.encode_sib1(nb.build_default_sib1()).hex())
clock.on_tick(80)
feed(u, "gnb1", 1, nb.encode_sib1(nb.build_default_sib1()).hex(), mib=nb.encode_mib(nb.build_default_mib(cell_barred="barred")).hex())
for t in range(90, 400, 10):
    clock.on_tick(t)
print(f"[P115] gnb1 phù hợp ở t=0, phát MIB barred ở t=80 (trong cửa sổ 160 ms) -> sau cửa sổ: {(u.state, u.camped_cell_id)} "
      f"(đúng: không camp gnb1 vì đã barred)")

# P116: UE nhận Msg4 thiếu tc_rnti
clock = LocalClock(); clock.on_tick(0)
ue = UeRrcConnController(air_client=FakeAir(), ue_id="UE#5", clock=clock, pci=1, seed=5)
ue.start_connection(); r = gnb._handle_msg1({}); ue.handle_incoming_message(r)
m4 = gnb.handle_msg3({"ue_id": "UE#5", "tc_rnti": ue.tc_rnti, "raw_hex": ue.msg3_bytes.hex()}); m4 = dict(m4); m4.pop("tc_rnti")
ue.handle_incoming_message(m4)
print(f"[P116] Msg4 không có tc_rnti -> state={ue.state} (đúng: Msg4 trên PDSCH địa chỉ hóa bằng TC-RNTI; thiếu TC-RNTI thì bỏ)")
