"""Review 10 - đo T0.2b Air Process và RACH (P29..P40). Không sửa code dự án.
Chạy: review/.venv/Scripts/python.exe review/t02e_probes.py   (~15 s)
"""
import json, logging, math, os, socket, struct, sys, threading, time
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from emu5g.common.simclock import LocalClock
from emu5g.radio.air import AirClient, AirProcess, UeRachController, send_framed_msg
from emu5g.radio import channel as ch

logging.basicConfig(level=logging.CRITICAL)
H = "127.0.0.1"
def port():
    with socket.socket() as s:
        s.bind((H, 0)); return s.getsockname()[1]
def out(tag, msg): print(f"[{tag}] {msg}", flush=True)
def wait(cond, t=2.0):
    t0 = time.monotonic()
    while not cond() and time.monotonic() - t0 < t: time.sleep(0.01)
    return cond()

class FakeAir:
    """Thay AirClient: ghi lại bản tin UE gửi, không cần mạng."""
    def __init__(self): self.sent = []; self.on_message_callback = None
    def send(self, m): self.sent.append(m)

def synced_clock(t=0):
    c = LocalClock(timeout_s=1000.0); c.on_tick(t); return c

def mismatch_msg4(**kw):
    m = {"msg_type": "MSG4_RRC_SETUP", "pci": 1, "tc_rnti": 1, "contention_resolution_id": "nguoi_khac"}
    m.update(kw); return m

def ue_in_wait_msg4(clk, preamble=23, slot=0):
    fa = FakeAir(); ue = UeRachController("ueX", fa, clk, pci=1)
    ue.start_rach(preamble_index=preamble, slot=slot, ue_identity="id_X")
    ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 1})
    return fa, ue

# P29: backoff có ngẫu nhiên không (TS 38.321 §5.1.5: chọn ngẫu nhiên đều trong [0, PREAMBLE_BACKOFF])
delays = []
for i in range(20):
    clk = synced_clock()
    orig = clk.call_later
    clk.call_later = lambda d, cb, *a, _o=orig, **k: (delays.append(d), _o(d, cb, *a, **k))[1]
    fa, ue = ue_in_wait_msg4(clk)
    ue._handle_incoming_message(mismatch_msg4(backoff_ms=60))
    clk.close()
out("P29", f"20 lần thua tranh chấp, mạng báo backoff 60 ms -> độ trễ UE chọn: {sorted(set(delays))} (đúng: ngẫu nhiên trong [0, 60])")

# P30: Msg4 không mang backoff_ms -> UE dùng gì
clk = synced_clock(); d = []
orig = clk.call_later
clk.call_later = lambda x, cb, *a, **k: (d.append(x), orig(x, cb, *a, **k))[1]
fa, ue = ue_in_wait_msg4(clk); ue._handle_incoming_message(mismatch_msg4())
out("P30", f"Msg4 không có backoff_ms -> UE lùi {d} ms (hằng số trong code)")
clk.close()

# P31: giá trị backoff_ms xấu từ mạng -> UE có kẹt ở BACKOFF không
res = {}
for bad in ("abc", -5, None):
    clk = synced_clock(); fa, ue = ue_in_wait_msg4(clk)
    try:
        ue._handle_incoming_message(mismatch_msg4(backoff_ms=bad)); err = "không"
    except Exception as e:
        err = type(e).__name__
    clk.on_tick(10_000)
    res[repr(bad)] = (err, ue.state, len(fa.sent))
    clk.close()
out("P31", f"backoff_ms xấu -> (ngoại lệ, state sau 10 s ảo, số bản tin đã gửi): {res}")

# P32: phát lại đúng sau backoff theo giờ ảo, và preamble/slot của lần phát lại
clk = synced_clock(0); fa, ue = ue_in_wait_msg4(clk, preamble=5, slot=7)
ue._handle_incoming_message(mismatch_msg4(backoff_ms=40))
n0 = len(fa.sent); clk.on_tick(39); n39 = len(fa.sent); clk.on_tick(40); n40 = len(fa.sent)
re = fa.sent[-1] if len(fa.sent) > n0 else {}
out("P32", f"backoff 40 ms: số Msg1 phát lại ở t=39: {n39 - n0}, ở t=40: {n40 - n0}; "
           f"lần đầu preamble=5 slot=7 -> phát lại preamble={re.get('preamble_index')} slot={re.get('slot')}")
clk.close()

# P33: không có ra-ContentionResolutionTimer: Msg4 không bao giờ tới
clk = synced_clock(0); fa, ue = ue_in_wait_msg4(clk); clk.on_tick(5000)
out("P33", f"đã gửi Msg3, không có Msg4, sau 5000 ms ảo -> state={ue.state}, số bản tin gửi thêm={len(fa.sent) - 2} "
           f"(TS 38.321 §5.1.5: ra-ContentionResolutionTimer tối đa 64 ms)")
clk.close()

# ---- các phép đo qua AirProcess thật ----
def mk_air():
    p = port(); a = AirProcess(H, p); a.start(); return a, p
def client(p, eid, typ="ue", pos=(50.0, 0.0), pci=1, **kw):
    box = []; c = AirClient(eid, typ, air_port=p, pci=pci, position=pos, **kw)
    c.on_message_callback = box.append; c.connect(); return c, box

# P34: 2 UE không tranh chấp (preamble khác, TC-RNTI khác). Msg4 của UE1 có làm UE2 tưởng thua không
air, p = mk_air()
g = AirClient("gnb1", "gnb", air_port=p, pci=1); msg3 = []
def gh(m):
    t = m.get("msg_type")
    if t == "PRACH_MSG1":
        g.send({"msg_type": "RAR_MSG2", "pci": 1, "slot": m["slot"], "rapid": m["preamble_index"],
                "tc_rnti": 100 + m["preamble_index"]})
    elif t == "MSG3_RRC_SETUP_REQ":
        msg3.append(m)
        if len(msg3) == 2:  # gNB trả Msg4 cho từng UE, mỗi bản đúng TC-RNTI và đúng identity của UE đó
            for x in msg3:
                g.send({"msg_type": "MSG4_RRC_SETUP", "pci": 1, "tc_rnti": x["tc_rnti"],
                        "contention_resolution_id": x["ue_identity"]})
g.on_message_callback = gh; g.connect()
clks = [synced_clock(), synced_clock()]; ues = []
for i, clk in enumerate(clks):
    c = AirClient(f"ue{i+1}", "ue", air_port=p, pci=1, position=(50.0 + i, 0.0), local_clock=clk)
    ues.append((c, UeRachController(f"ue{i+1}", c, clk, pci=1))); c.connect()
time.sleep(0.1)
ues[0][1].start_rach(preamble_index=10, slot=0, ue_identity="id_1")
ues[1][1].start_rach(preamble_index=20, slot=0, ue_identity="id_2")
time.sleep(0.3)
out("P34", f"UE1 preamble 10 (TC-RNTI 110), UE2 preamble 20 (TC-RNTI 120), gNB trả Msg4 đúng cho cả hai -> "
           f"state={[u.state for _, u in ues]}, had_contention_failure={[u.had_contention_failure for _, u in ues]} "
           f"(đúng: cả hai CONNECTED, không ai thua)")
for c, _ in ues: c.close()
for c in clks: c.close()
g.close(); air.stop()

# P35: bảng _prach_records không bao giờ xóa: UE3 RACH một mình về sau, cùng preamble/slot với lần cũ
air, p = mk_air()
g, gbox = client(p, "gnb1", "gnb", (0.0, 0.0))
u1, b1 = client(p, "ue1"); u2, b2 = client(p, "ue2"); u3, b3 = client(p, "ue3")
time.sleep(0.1)
for u in ("ue1", "ue2"):
    u1.send({"msg_type": "PRACH_MSG1", "ue_id": u, "pci": 1, "preamble_index": 23, "slot": 0})
time.sleep(0.1)
g.send({"msg_type": "RAR_MSG2", "pci": 1, "slot": 0, "rapid": 23, "tc_rnti": 1})
time.sleep(0.1); before = (len(b1), len(b2))
u3.send({"msg_type": "PRACH_MSG1", "ue_id": "ue3", "pci": 1, "preamble_index": 23, "slot": 0})
time.sleep(0.1)
g.send({"msg_type": "RAR_MSG2", "pci": 1, "slot": 0, "rapid": 23, "tc_rnti": 2})
time.sleep(0.1)
out("P35", f"sau lần RACH của ue1/ue2, ue3 RACH một mình (slot 0, preamble 23): RAR thứ hai tới ue1={len(b1)-before[0]}, "
           f"ue2={len(b2)-before[1]}, ue3={len(b3)}; _prach_records[(1,0,23)]={air._prach_records.get((1,0,23))}")
print("       Air có dùng đồng hồ để tính slot không: self.clock =", air.clock)
for c in (u1, u2, u3, g): c.close()
air.stop()

# P36: bản tin hỏng trên 1 kết nối -> luồng xử lý chết, kết nối treo
dead_threads = []; threading.excepthook = lambda a: dead_threads.append(a.exc_type.__name__)
air, p = mk_air()
s = socket.create_connection((H, p))
def raw(o):
    b = json.dumps(o).encode(); s.sendall(struct.pack(">I", len(b)) + b)
raw({"msg_type": "REGISTER"})                     # thiếu entity_id
time.sleep(0.1)
raw({"msg_type": "REGISTER", "entity_id": "ueZ", "entity_type": "ue", "pci": 1, "position": [50, 0]})
time.sleep(0.1); reg_after = "ueZ" in air._entities
s2 = socket.create_connection((H, p)); b = json.dumps([1, 2]).encode(); s2.sendall(struct.pack(">I", len(b)) + b)
time.sleep(0.1)
b = json.dumps({"msg_type": "REGISTER", "entity_id": "ueY", "entity_type": "ue"}).encode(); s2.sendall(struct.pack(">I", len(b)) + b)
time.sleep(0.1)
out("P36", f"REGISTER thiếu entity_id rồi REGISTER đúng trên cùng kết nối -> đăng ký được: {reg_after}; "
           f"khung JSON là mảng [1,2] rồi REGISTER đúng -> đăng ký được: {'ueY' in air._entities}; "
           f"luồng Air chết vì: {dead_threads}")
s.close(); s2.close(); air.stop()

# P37: UE kết nối lại (cùng entity_id), kết nối cũ đóng sau -> Air xóa luôn bản ghi mới
air, p = mk_air()
g, _ = client(p, "gnb1", "gnb", (0.0, 0.0))
old, _ = client(p, "ue1"); time.sleep(0.1)
new, nbox = client(p, "ue1"); time.sleep(0.1)
old.close(); time.sleep(0.2)
g.send({"msg_type": "BROADCAST", "source_id": "gnb1", "pci": 1, "payload": {"type": "MIB"}}); time.sleep(0.2)
out("P37", f"ue1 kết nối lại rồi kết nối cũ đóng -> 'ue1' còn trong Air: {'ue1' in air._entities}; kết nối mới nhận MIB: {len(nbox)}")
for c in (new, g): c.close()
air.stop()

# P38: 1 UE treo không đọc socket -> Air có bị đứng toàn bộ không (gửi socket trong lúc giữ _lock)
air, p = mk_air()
g, _ = client(p, "gnb1", "gnb", (0.0, 0.0))
dead = socket.create_connection((H, p))
b = json.dumps({"msg_type": "REGISTER", "entity_id": "ue_treo", "entity_type": "ue", "pci": 1, "position": [50, 0]}).encode()
dead.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096); dead.sendall(struct.pack(">I", len(b)) + b)
time.sleep(0.1)
big = {"msg_type": "BROADCAST", "source_id": "gnb1", "pci": 1, "payload": {"type": "SIB1", "pad": "x" * 1_000_000}}
def flood():
    try:
        for _ in range(200): g.send(big)
    except OSError:
        pass
threading.Thread(target=flood, daemon=True).start(); time.sleep(2.0)
gnb_rx = []; g.on_message_callback = gnb_rx.append
u, _ = client(p, "ue_ok"); t0 = time.monotonic()
u.send({"msg_type": "PRACH_MSG1", "ue_id": "ue_ok", "pci": 1, "preamble_index": 3, "slot": 0})
got = bool(wait(lambda: gnb_rx, 3.0))
out("P38", f"ue_treo không đọc socket, gNB phát 200 khung 1 MB -> UE khác gửi Msg1: gNB nhận được trong 3 s: {got}; "
           f"Air._lock đang bị giữ: {air._lock.locked()} (đúng: nhận được True, lock không bị giữ)")
dead.close(); time.sleep(0.3); u.close(); g.close(); air.stop()

# P39: eNB (LTE band 3, 1.835 GHz, 100 PRB) -> Air tính RSRP bằng thông số nào
air, p = mk_air()
e, _ = client(p, "enb1", "enb", (0.0, 0.0), pci=101); u, ub = client(p, "ue1", pos=(500.0, 0.0), pci=101)
time.sleep(0.1); e.send({"msg_type": "BROADCAST", "source_id": "enb1", "pci": 101, "payload": {"type": "MIB"}})
wait(lambda: ub)
exp = ch.compute_rsrp(500.0, p_tx_dbm=46.0, n_re=100 * 12, fc_ghz=1.835)
out("P39", f"eNB1 cách 500 m -> Air báo RSRP {ub[0]['rsrp_dbm'] if ub else None} dBm; theo radio_config (1.835 GHz, 1200 RE): "
           f"{exp:.2f} dBm; theo n41: {ch.compute_rsrp(500.0):.2f} dBm")
e.close(); u.close(); air.stop()

# P40: gNB2 đăng ký không truyền position -> có lấy tọa độ (1200, 0) trong radio_config không
air, p = mk_air()
g2 = AirClient("gnb2", "gnb", air_port=p, pci=2); g2.connect(); time.sleep(0.1)
out("P40", f"AirClient('gnb2') không truyền position -> Air ghi vị trí {air._entities['gnb2']['position']} "
           f"(radio_config: {air.config['cells']['gnb2']['position']})")
g2.close(); air.stop()

# P41: UE giả danh gNB phát quảng bá
air, p = mk_air()
g, _ = client(p, "gnb1", "gnb", (0.0, 0.0)); a, _ = client(p, "ue_gia"); v, vb = client(p, "ue_nan")
time.sleep(0.1)
a.send({"msg_type": "BROADCAST", "source_id": "gnb1", "pci": 1, "payload": {"type": "SIB1", "gia": True}}); time.sleep(0.2)
out("P41", f"UE gửi BROADCAST với source_id='gnb1' -> UE khác nhận: {len(vb)} bản (đúng: Air chỉ nhận quảng bá từ gNB/eNB)")
for c in (g, a, v): c.close()
air.stop()
