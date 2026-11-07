"""Review 16 - đo T0.6 (MIB/SIB, tiêu chuẩn S). P74..P82.
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t06_probes.py
"""
import os, re, sys, subprocess, tempfile, threading, logging, inspect
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
logging.disable(logging.CRITICAL)
from emu5g.common.simclock import LocalClock
from emu5g.gnb.broadcast import GnbBroadcaster
from emu5g.ue.idle import UeIdleController
from emu5g.rrc import nr_broadcast as nb
from emu5g.rrc.cell_selection import check_s_criterion
from emu5g.radio.channel import measure
from emu5g.collector.pcapng import PcapNGWriter
TSHARK = r"D:\Tools\Wireshark\tshark.exe"
HF = ["--enable-heuristic", "mac_nr_udp", "--enable-heuristic", "mac_lte_udp"]


def run_bcast(ms=1000, q=-60):
    clock = LocalClock(); clock.on_tick(0)
    evs = []
    b = GnbBroadcaster(cell_id="gnb1", clock=clock, pci=1, q_rxlevmin_field=q, broadcast_callback=evs.append)
    b.start()
    for t in range(10, ms + 10, 10):
        clock.on_tick(t)
    return evs, clock


# P74: Qrxlevmeas phải lấy từ channel.measure() theo vị trí UE (Review 15 §5.4 mục 5)
evs, clock = run_bcast(200)
ue = UeIdleController(ue_id="ue1", clock=clock, position=(5000.0, 0.0))
for e in evs:
    m = dict(e); m["rsrp_dbm"] = -90.0   # giá trị bên gửi tự khai trong bản tin
    ue.handle_broadcast_message(m)
ue2 = UeIdleController(ue_id="ue2", clock=clock, position=(50.0, 0.0))
for e in evs:
    ue2.handle_broadcast_message(dict(e))  # không có rsrp_dbm trong bản tin
r50 = measure("ue2", (50.0, 0.0), cfg="radio_config.yaml")
r50 = r50.get("gnb1", r50)
rs50 = r50["rsrp"] if isinstance(r50, dict) and "rsrp" in r50 else r50
print(f"[P74] UE ở x=5000 m, bản tin khai rsrp_dbm=-90 -> state={ue.state!r}, camped={ue.camped_cell_id}; "
      f"UE ở x=50 m, bản tin không có rsrp_dbm -> state={ue2.state!r}, Srxlev={ue2.last_srxlev} "
      f"(measure() tại 50 m cho gnb1: {rs50}); số lần idle.py gọi measure: "
      f"{open('emu5g/ue/idle.py', encoding='utf8').read().count('measure(')} "
      f"(đúng: x=5000 m không camp, x=50 m camp, Srxlev = RSRP(measure) + 120)")

# P75: radio_config q_rxlevmin_dbm có được đọc không
src = ''.join(open(os.path.join(dp, f), encoding='utf8').read() for dp, _, fs in os.walk('emu5g') for f in fs if f.endswith('.py'))
n_key = len(re.findall(r"[\"']q_rxlevmin_dbm[\"']", src))
print(f"[P75] số chỗ code emu5g đọc khóa config 'q_rxlevmin_dbm' (chuỗi trong ngoặc): {n_key}; GnbBroadcaster mặc định q_rxlevmin_field="
      f"{inspect.signature(GnbBroadcaster).parameters['q_rxlevmin_field'].default} (đúng: lấy từ radio_config.yaml)")

# P76: 1 s giờ ảo: có phát SystemInformation (SIB2..5) không; SIB1 quảng cáo gì
evs, _ = run_bcast(1000)
names = {}
for e in evs:
    names[e["name"]] = names.get(e["name"], 0) + 1
sib1 = nb.decode_sib1(bytes.fromhex([e for e in evs if 'SIB1' in e['name']][0]['raw_hex']))['message'][1][1]
adv = [[m['type'] for m in si['sib-MappingInfo']] for si in sib1['si-SchedulingInfo']['schedulingInfoList']]
print(f"[P76] 1 s giờ ảo -> {names}; SIB1 si-SchedulingInfo quảng cáo {adv} trạng thái "
      f"{[si['si-BroadcastStatus'] for si in sib1['si-SchedulingInfo']['schedulingInfoList']]} "
      f"(đúng: có SystemInformation chứa SIB2..SIB5 theo chu kỳ rf16/rf32)")

# P77: Squal (SIB1 có q-QualMin = -18)
ok, s, det = check_s_criterion(rsrp_meas_dbm=-100.0, q_rxlevmin_field=-60, rsrq_meas_db=-25.0, q_qualmin_db=-18.0)  # Review 18: truyền RSRQ thật
params = list(inspect.signature(check_s_criterion).parameters)
print(f"[P77] SIB1 phát q-QualMin={sib1['cellSelectionInfo'].get('q-QualMin')}; tham số check_s_criterion={params}; "
      f"RSRP -100, RSRQ giả sử -25 dB (Squal = -7) -> suitable={ok} (đúng: False vì Squal <= 0, TS 38.304 §5.2.3.2)")

# P78: trạng thái khi nhận SIB của cell thứ 2
clock = LocalClock(); clock.on_tick(0)
u = UeIdleController(ue_id="ue3", clock=clock)
mib = nb.encode_mib(nb.build_default_mib()).hex(); s1 = nb.encode_sib1(nb.build_default_sib1()).hex()
def feed(cell, rsrp):
    for ch, nm, raw in (("nr-rrc.bcch.bch", "NR MIB", mib), ("nr-rrc.bcch.dl.sch", "NR SIB1", s1)):
        u.handle_broadcast_message({"source_id": cell, "pci": 1, "channel": ch, "name": nm, "raw_hex": raw, "rsrp_dbm": rsrp})
feed("gnb1", -100.0); a = (u.state, u.camped_cell_id)
feed("gnb2", -125.0); b = (u.state, u.camped_cell_id)
feed("gnb1", -100.0); feed("gnb2", -115.0); c = (u.state, u.camped_cell_id)
print(f"[P78] camp gnb1 (Srxlev 20) -> {a}; nhận SIB1 gnb2 Srxlev -5 -> {b}; nhận SIB1 gnb2 Srxlev 5 -> {c} "
      f"(đúng: giữ ('Camped Normally','gnb1') cả hai lần; không có trạng thái Any-Cell mà vẫn camped_cell_id)")

# P79: Info của Wireshark cho SystemInformation và bản tin broadcaster đưa thẳng vào collector
si = nb.encode_system_information().hex()
d = tempfile.mkdtemp(); pc = os.path.join(d, 'p79.pcapng')
w = PcapNGWriter(pc)
base = {"run_id": "r", "src": "gNB#1", "dst": "UE#1", "iface": "Uu", "proto": "nr-rrc", "kind": "msg"}
w.write_event(dict(base, ts_sim_ms=0, channel="nr-rrc.bcch.dl.sch", name="SystemInformation", raw_hex=si))
evs, _ = run_bcast(10)
nb_frames = sum(w.write_event(e) or 0 for e in evs)
w.close()
out = subprocess.run([TSHARK, *HF, "-r", pc, "-T", "fields", "-e", "frame.number", "-e", "_ws.col.Info"], capture_output=True, text=True).stdout.strip()
print(f"[P79] tshark: {out.splitlines()}; sự kiện broadcaster (thiếu run_id/src/dst/iface theo PLAN §5) ghi được {nb_frames}/{len(evs)} khung")

# P80: đối tượng pycrate dùng chung giữa luồng (mã hóa ở gNB, giải mã ở UE cùng tiến trình)
errs = [0]; good = nb.encode_sib1(nb.build_default_sib1())
def enc():
    for i in range(1500):
        nb.encode_mib(nb.build_default_mib(sfn_msb=i & 0x3F)); nb.encode_system_information()
def dec():
    for _ in range(1500):
        try:
            v = nb.decode_sib1(good)
            if v['message'][1][1]['cellSelectionInfo']['q-RxLevMin'] != -60: errs[0] += 1
        except Exception:
            errs[0] += 1
ts = [threading.Thread(target=enc), threading.Thread(target=dec)]
[t.start() for t in ts]; [t.join() for t in ts]
print(f"[P80] 2 luồng song song (mã hóa MIB/SI, giải mã SIB1) 1500 lần: số lần giải mã sai/ngoại lệ = {errs[0]} (đúng: 0)")

# P81: SFN trong MIB khi phát ở t = 10230 ms và t = 10240 ms (quay vòng 1024 khung)
print(f"[P81] derive_full_sfn: MIB phát ở t=10230 (SFN 1023, msb {(1023>>4)&63}) nhận ở t=10240 -> "
      f"{nb.derive_full_sfn((1023>>4)&63, 10240)} (đúng theo mô hình: 1023 nếu UE dùng thời điểm phát, 1008 nếu dùng thời điểm nhận)")

# P82: tham số barred lạ
print(f"[P82] cell_barred='Barred ' -> suitable={check_s_criterion(-90.0, -60, cell_barred='Barred ')[0]}; "
      f"cell_barred=True -> suitable={check_s_criterion(-90.0, -60, cell_barred=True)[0]} (đúng: không camp khi giá trị không phải 'notBarred')")
