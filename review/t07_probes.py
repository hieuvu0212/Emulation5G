"""Review 17 - đo T0.6 (phần sửa) và T0.7 (tiêu chuẩn R). P83..P95.
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t07_probes.py
"""
import os, sys, inspect, logging
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); os.chdir(ROOT)
logging.disable(logging.CRITICAL)
from emu5g.common.simclock import LocalClock
from emu5g.gnb.broadcast import GnbBroadcaster
from emu5g.ue.idle import UeIdleController
from emu5g.rrc import nr_broadcast as nb
from emu5g.rrc.cell_reselection import CellReselectionManager

MIB = nb.encode_mib(nb.build_default_mib()).hex()


def sib1_hex(**kw):
    return nb.encode_sib1(nb.build_default_sib1(**kw)).hex()


def feed(u, cell, pci, sib1=None, mib=MIB, barred=None):
    if barred:
        mib = nb.encode_mib(nb.build_default_mib(cell_barred=barred)).hex()
    u.handle_broadcast_message({"source_id": cell, "pci": pci, "channel": "nr-rrc.bcch.bch", "name": "NR MIB", "raw_hex": mib})
    u.handle_broadcast_message({"source_id": cell, "pci": pci, "channel": "nr-rrc.bcch.dl.sch", "name": "NR SIB1", "raw_hex": sib1 or sib1_hex()})


def world(ms, pos, cells=("gnb1", "gnb2"), barred=None, step=10, mover=None, q=-60):
    """gNB phát thật trên cùng đồng hồ, Air giả chuyển mọi bản tin cho UE. mover(t, ue) đổi vị trí."""
    clock = LocalClock(); clock.on_tick(0)
    calc, state = [], []
    def tr(e):
        (calc if e.get('kind') == 'calc' else state).append(e)
    ue = UeIdleController(ue_id="ue1", clock=clock, position=pos, trace_callback=tr)
    bs = [GnbBroadcaster(cell_id=c, clock=clock, broadcast_callback=ue.handle_broadcast_message, q_rxlevmin_field=q,
                         cell_barred=(barred.get(c, "notBarred") if barred else "notBarred")) for c in cells]
    hist = []
    for b in bs:
        b.start()
    for t in range(0, ms + step, step):
        if mover:
            mover(t, ue)
        clock.on_tick(t)
        if not hist or hist[-1][1:] != (ue.state, ue.camped_cell_id):
            hist.append((t, ue.state, ue.camped_cell_id))
    return ue, hist, calc, state, bs


# P83: chưa camp, nghe gnb1 (yếu, vẫn phù hợp) trước rồi gnb2 (mạnh)
clock = LocalClock(); clock.on_tick(0)
u = UeIdleController(ue_id="u83", clock=clock, position=(700.0, 0.0))
feed(u, "gnb1", 1, sib1=sib1_hex(q_rxlevmin=-65, q_qualmin=-43)); a = (u.state, u.camped_cell_id)
feed(u, "gnb2", 2, sib1=sib1_hex(q_rxlevmin=-65, q_qualmin=-43)); b = (u.state, u.camped_cell_id)
print(f"[P83] x=700 m (gnb1 RSRP -122.0, gnb2 -116.3), q-RxLevMin=-130 dBm, q-QualMin=-43 (cả hai phù hợp); SIB1 gnb1 đến trước -> {a}; sau SIB1 gnb2 -> {b} "
      f"(đúng theo Review 16 §5.2 mục 5: chọn cell phù hợp mạnh nhất trong cửa sổ, tức gnb2)")

# P84: Pcompensation từ p-Max
clock = LocalClock(); clock.on_tick(0); ev = []
u = UeIdleController(ue_id="u84", clock=clock, position=(50.0, 0.0), trace_callback=ev.append)
s1 = nb.build_default_sib1()
s1['message'][1][1]['servingCellConfigCommon']['uplinkConfigCommon']['frequencyInfoUL']['p-Max'] = 26
feed(u, "gnb1", 1, sib1=nb.encode_sib1(s1).hex())
c = [e['calc'] for e in ev if e.get('kind') == 'calc'][-1]
print(f"[P84] SIB1 p-Max=26, PPowerClass 23 -> calc Pcompensation_db={c.get('Pcompensation_db')} (đúng: 3, TS 38.304 §5.2.3.2); "
      f"số chỗ idle.py đọc 'p-Max': {open('emu5g/ue/idle.py', encoding='utf8').read().count('p-Max')}")

# P85: pci lạ trong bản tin từ Air
res = []
for p in (5000, -1, "abc"):
    clock = LocalClock(); clock.on_tick(0)
    u = UeIdleController(ue_id="u85", clock=clock, position=(50.0, 0.0))
    try:
        feed(u, "gnb1", p); res.append((p, 'nhận', u.state, u.camped_pci))
    except Exception as e:
        res.append((p, type(e).__name__))
print(f"[P85] pci ngoài 0..1007 -> {res} (đúng: bỏ bản tin, ghi cảnh báo, không camp, không văng ngoại lệ; Review 16 §5.2 Bẫy bảo mật)")

# P86: phân loại theo tên (Review 16 §5.2 mục 6)
clock = LocalClock(); clock.on_tick(0)
u = UeIdleController(ue_id="u86", clock=clock, position=(50.0, 0.0))
r1 = u.handle_broadcast_message({"source_id": "gnb1", "pci": 1, "channel": "nr-rrc.ul.ccch", "name": "NR MIB", "raw_hex": MIB})
r2 = u.handle_broadcast_message({"source_id": "gnb1", "pci": 1, "channel": "nr-rrc.ul.dcch", "name": "fake SIB", "raw_hex": sib1_hex()})
print(f"[P86] channel=nr-rrc.ul.ccch tên 'NR MIB' -> nhận={r1}; channel=nr-rrc.ul.dcch tên 'fake SIB' mang SIB1 -> nhận={r2}, "
      f"state={(u.state, u.camped_cell_id)} (đúng: cả hai bị bỏ vì channel không phải BCCH)")


# P87: chọn lại sang cell chưa từng đọc MIB/SIB1
def mv87(t, ue):
    if t == 1500:
        ue.set_position((1150.0, 0.0))


ue, hist, calc, _, _ = world(4000, (50.0, 0.0), cells=("gnb1",), mover=mv87)
print(f"[P87] chỉ gnb1 phát; UE chuyển tới x=1150 m (gần gnb2) ở t=1500 -> lịch sử {hist} "
      f"(đúng: không camp gnb2 vì chưa đọc MIB/SIB1 của nó; timer chọn lại phải hủy khi cell phục vụ mất)")

# P88: gnb2 bị cấm
ue, hist, calc, _, _ = world(4000, (50.0, 0.0), barred={"gnb2": "barred"}, mover=mv87)
print(f"[P88] gnb2 phát MIB cellBarred=barred; UE chuyển tới x=1150 m ở t=1500 -> lịch sử {hist} (đúng: không camp gnb2)")


# P89: đường thật, q-RxLevMin -130 dBm: x=660 từ t=1500 (gnb1 vẫn phù hợp, Rs=-119.02 < Rn=-117.62), đo thời điểm chọn lại
def mv89(t, ue):
    if t == 1500:
        ue.set_position((660.0, 0.0))


ue, hist, calc, _, _ = world(5000, (50.0, 0.0), mover=mv89, q=-65)
rc = [e['calc'] for e in calc if e['name'] == 'R-Criterion Evaluation']
first = next((c for c in rc if c['Rn'] > c['Rs'] and c['neighbor_suitable']), None)
print(f"[P89] lịch sử {hist}; lần đầu Rn>Rs với lân cận phù hợp ở t={first and first['ts_sim_ms']} "
      f"(Rs={first and first['Rs']}, Rn={first and first['Rn']}, Srxlev_n={first and first['Srxlev_n']}); "
      f"đúng: chọn lại = lần đầu + Treselection 1000 ms, ±1 tick 10 ms")

# P90: Squal trong xếp hạng
src = inspect.getsource(CellReselectionManager.evaluate)
print(f"[P90] check_s_criterion trong evaluate() có truyền rsrq_meas_db: {'rsrq_meas_db' in src}; "
      f"q_qualmin_db: {'q_qualmin_db' in src} (đúng: có, §5.2.4.6 chỉ xếp hạng cell thỏa S, gồm Squal)")

# P91: schema PLAN §5
need = ['run_id', 'ts_sim_ms', 'src', 'dst', 'ue', 'iface', 'proto', 'channel', 'name', 'raw_hex', 'plain_hex', 'kind', 'l4', 'schema_version']
ue, hist, calc, state, bs = world(4000, (50.0, 0.0), mover=mv89, q=-65)
clock = LocalClock(); clock.on_tick(0); evs = []
GnbBroadcaster(cell_id="gnb1", clock=clock, broadcast_callback=evs.append).start(); clock.on_tick(10)
kinds = {}
for e in evs[:1] + calc[:1] + [c for c in calc if c['name'] == 'R-Criterion Evaluation'][:1] + state[:1]:
    kinds[f"{e['kind']}:{e['name']}"] = ([k for k in need if k not in e], e.get('run_id'), e.get('src'))
print(f"[P91] khóa PLAN §5 còn thiếu, run_id, src theo loại sự kiện: {kinds} (đúng: không thiếu; run_id là UUID của lần chạy; src dạng 'gNB#1')")

# P92: SIB3 của gnb2
clock = LocalClock(); clock.on_tick(0); evs = []
b = GnbBroadcaster(cell_id="gnb2", clock=clock, broadcast_callback=evs.append); b.start(); clock.on_tick(10)
lst = None
for e in [e for e in evs if e['name'] == 'SystemInformation']:
    v = nb.decode_system_information(bytes.fromhex(e['raw_hex']))
    for it in v['message'][1][1]['criticalExtensions'][1]['sib-TypeAndInfo']:
        if it[0] == 'sib3':
            lst = [(n['physCellId'], n.get('q-OffsetCell')) for n in it[1]['intraFreqNeighCellList']]
s1 = nb.decode_sib1(bytes.fromhex([e for e in evs if e['name'] == 'NR SIB1'][0]['raw_hex']))['message'][1][1]
print(f"[P92] gnb2 (pci={b.pci}) SIB3 intraFreqNeighCellList={lst}; SIB1 cellIdentity={s1['cellAccessRelatedInfo']['plmn-IdentityInfoList'][0]['cellIdentity']} "
      f"(đúng: lân cận của gnb2 là gnb1 pci 1, q-OffsetCell từ config; cellIdentity không lấy từ PCI)")

# P93: cờ đo cùng tần
p = inspect.signature(CellReselectionManager).parameters
print(f"[P93] CellReselectionManager: always_measure_neighbors mặc định={p['always_measure_neighbors'].default}; "
      f"có 'always_measure_intra_freq': {'always_measure_intra_freq' in p}; UeIdleController truyền cờ: "
      f"{'always_measure' in inspect.getsource(UeIdleController.__init__)} (REVIEW_REQUEST §2 ghi 'always_measure_intra_freq: bool = False')")

# P94: timer hết hạn có kiểm lại Rn > Rs không
src = inspect.getsource(CellReselectionManager._on_timer_callback)
clock = LocalClock(); clock.on_tick(0)
u = UeIdleController(ue_id="u94", clock=clock, position=(560.0, 0.0))
feed(u, "gnb1", 1); feed(u, "gnb2", 2)
u.camped_cell_id, u.state, u.camped_start_time_ms = "gnb1", "Camped Normally", -5000
u.evaluate_reselection(measurements_override={"gnb1": -100.0, "gnb2": -90.0})
u.position = (50.0, 0.0)   # điều kiện mất nhưng không có lần đánh giá nào trước khi timer hết
for t in range(10, 1200, 10):
    clock.on_tick(t)
print(f"[P94] Rn>Rs ở t=0, rồi UE về x=50 m (Rn<Rs), không có lần đánh giá trước khi hết Treselection -> camped={u.camped_cell_id}; "
      f"_on_timer_callback gọi measure: {'measure' in src} (đúng: hết hạn phải kiểm lại điều kiện, giữ gnb1)")

# P95: lọc lân cận theo tiền tố tên
n = open('emu5g/rrc/cell_reselection.py', encoding='utf8').read().count('startswith("gnb")')
print(f"[P95] số chỗ cell_reselection.py lọc lân cận theo tiền tố tên 'gnb': {n} (đúng: theo RAT/tần số trong config, không theo tên)")
