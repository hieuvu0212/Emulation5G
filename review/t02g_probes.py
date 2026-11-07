"""Review 12 - đo code T0.2b sau commit 4713e0f (P51..P57). Không sửa code dự án.
Chạy: review/.venv/Scripts/python.exe review/t02g_probes.py   (~15 s)
"""
import json, logging, os, shutil, socket, struct, subprocess, sys, tempfile, threading, time
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); os.chdir(ROOT)
from emu5g.common.simclock import LocalClock
from emu5g.radio.air import AirClient, AirProcess, UeRachController, BI_TABLE_MS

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
    def __init__(self): self.sent = []; self.on_message_callback = None
    def send(self, m): self.sent.append(m)

def synced_clock(t=0):
    c = LocalClock(timeout_s=1000.0); c.on_tick(t); return c

def spy_backoff(clk):
    ds = []; orig = clk.call_later
    def cl(d, cb, *a, **k):
        if getattr(cb, "__name__", "") == "_on_backoff_expired": ds.append(d)
        return orig(d, cb, *a, **k)
    clk.call_later = cl
    return ds

def n_msg1(fa): return sum(m["msg_type"] == "PRACH_MSG1" for m in fa.sent)

# P51: RAR không có BI, Msg4 thua mang backoff_ms=5000 -> UE còn đọc backoff_ms của Msg4 không (Review 11 mục 1; TS 38.321 §5.1.4)
ds = []
for i in range(50):
    clk = synced_clock(); d = spy_backoff(clk); fa = FakeAir()
    ue = UeRachController(f"ue51_{i}", fa, clk, pci=1)
    ue.start_rach(preamble_index=1, ue_identity="me")
    ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 7})
    ue._handle_incoming_message({"msg_type": "MSG4_RRC_SETUP", "tc_rnti": 7, "contention_resolution_id": "khac", "backoff_ms": 5000})
    ds += d; clk.close()
out("P51", f"RAR không có BI, Msg4 thua mang backoff_ms=5000, 50 UE -> lùi trong [{min(ds)}, {max(ds)}] ms (đúng: 0, Msg4 không có trường backoff)")

# P52: thủ tục RA mới sau RA_PROBLEM -> PREAMBLE_TRANSMISSION_COUNTER có về 1 không (TS 38.321 §5.1.1)
clk = synced_clock(); fa = FakeAir(); ue = UeRachController("ue52", fa, clk, pci=1)
ue.start_rach(preamble_index=3, ue_identity="a"); clk.on_tick(5000); first = n_msg1(fa); st1 = ue.state
ue.start_rach(preamble_index=4, ue_identity="a"); clk.on_tick(10000); second = n_msg1(fa) - first
out("P52", f"lần 1 không có RAR -> {st1} sau {first} Msg1; bắt đầu RA lần 2 -> {ue.state} sau {second} Msg1 "
           f"(đúng: lần 2 cũng {ue.preamble_trans_max} Msg1, vì khởi tạo RA đặt PREAMBLE_TRANSMISSION_COUNTER = 1)")
clk.close()

# P53: RA lần 1 nhận BI=13 (1920 ms) rồi CONNECTED; RA lần 2 mất RAR -> PREAMBLE_BACKOFF có về 0 không (TS 38.321 §5.1.1)
clk = synced_clock(); fa = FakeAir(); ue = UeRachController("ue53", fa, clk, pci=1)
ue.start_rach(preamble_index=3, ue_identity="b")
ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 5, "bi": 13})
ue._handle_incoming_message({"msg_type": "MSG4_RRC_SETUP", "tc_rnti": 5, "contention_resolution_id": "b"})
st1 = ue.state; d = spy_backoff(clk)
ue.start_rach(preamble_index=4, ue_identity="b"); clk.on_tick(clk.now_ms() + ue.ra_response_window_ms)
out("P53", f"RA lần 1 bi=13 -> {st1}; RA lần 2 hết ra-ResponseWindow -> lùi {d} ms (đúng: [0], PREAMBLE_BACKOFF khởi tạo 0 ms)")
clk.close()

# P54: RNG theo ue_id: các UE khác nhau, cùng seed cấu hình, có chọn backoff khác nhau không
ds = []
for i in range(50):
    clk = synced_clock(); d = spy_backoff(clk)
    ue = UeRachController(f"ue54_{i}", FakeAir(), clk, pci=1)
    ue.start_rach(preamble_index=1, ue_identity="me")
    ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 7, "bi": 10})
    ue._handle_incoming_message({"msg_type": "MSG4_RRC_SETUP", "tc_rnti": 7, "contention_resolution_id": "khac"})
    ds += d; clk.close()
out("P54", f"50 UE khác ue_id, RAR bi=10 (320 ms), thua Msg4 -> lùi trong [{min(ds)}, {max(ds)}], {len(set(ds))} giá trị khác nhau "
           f"(đúng: trong [0, 320], trải rộng)")

# P55: vai trò người gửi Msg3/UNICAST (Review 11 T02b-17)
p = port(); air = AirProcess(H, p); air.start()
grx = []; g = AirClient("gnb1", "gnb", air_port=p, pci=1); g.on_message_callback = grx.append; g.connect()
rx1 = []; u1 = AirClient("ue1", "ue", air_port=p, pci=1, position=(50.0, 0.0)); u1.on_message_callback = rx1.append; u1.connect()
u2 = AirClient("ue2", "ue", air_port=p, pci=1, position=(60.0, 0.0)); u2.on_message_callback = lambda m: None; u2.connect()
time.sleep(0.15)
u2.send({"msg_type": "UNICAST", "target_id": "ue1", "source_id": "gnb1", "payload": {"type": "RRCRelease"}})
g.send({"msg_type": "MSG3_RRC_SETUP_REQ", "pci": 1, "tc_rnti": 1, "ue_identity": "gia"})
time.sleep(0.4)
uc = [m for m in rx1 if m.get("msg_type") == "UNICAST"]
m3 = [m for m in grx if m.get("msg_type") == "MSG3_RRC_SETUP_REQ"]
out("P55", f"ue2 gửi UNICAST tới ue1 ghi source_id='gnb1' -> ue1 nhận {len(uc)} bản, source_id={[m.get('source_id') for m in uc]}; "
           f"gNB gửi MSG3 -> Air chuyển {len(m3)} bản về gNB với ue_id={[m.get('ue_id') for m in m3]} "
           f"(đúng: Air ghi đè source_id bằng người gửi thật; Msg3 chỉ nhận từ UE)")
u1.close(); u2.close(); g.close(); air.stop()

# P56: hàng đợi 64 bản tin: gNB phát dồn 2000 SIB nhỏ tới 3 UE khỏe đang đọc đều -> có UE nào bị cắt kết nối oan không
p = port(); air = AirProcess(H, p); air.start()
g = AirClient("gnb1", "gnb", air_port=p, pci=1); g.connect()
boxes = []; ues = []
for i in range(3):
    b = []; boxes.append(b)
    c = AirClient(f"k{i}", "ue", air_port=p, pci=1, position=(50.0 + i, 0.0)); c.on_message_callback = b.append; c.connect(); ues.append(c)
time.sleep(0.15)
N = 2000
for i in range(N): g.send({"msg_type": "BROADCAST", "pci": 1, "payload": {"type": "SIB1", "i": i, "pad": "x" * 2000}})
wait(lambda: all(len(b) >= N for b in boxes), 10.0)
out("P56", f"gNB phát dồn {N} SIB (2 KB) tới 3 UE khỏe -> mỗi UE nhận {[len(b) for b in boxes]}; "
           f"Air còn giữ kết nối: {[f'k{i}' in air._entities for i in range(3)]}; bị bỏ: {dict(air._dropped_count)}")
for c in ues: c.close()
g.close(); air.stop()

# P57: đường dẫn cấu hình chạy từ thư mục khác có radio_config.yaml riêng: Air và UE có đọc cùng một file không
d57 = tempfile.mkdtemp()
with open(os.path.join(d57, "radio_config.yaml"), "w", encoding="utf8") as f:
    f.write("rach:\n  seed: 1\n  preamble_trans_max: 3\ncells:\n  gnb1:\n    pci: 1\n    position: [999.0, 0.0]\n")
code = ("import sys; sys.path.insert(0, %r)\n"
        "from emu5g.radio.air import AirProcess, UeRachController\n"
        "class F:\n    on_message_callback=None\n    def send(self, m): pass\n"
        "a = AirProcess('127.0.0.1', 0)\n"
        "u = UeRachController('u', F(), None)\n"
        "print(a.config.get('cells', {}).get('gnb1', {}).get('position'), u.preamble_trans_max)\n") % ROOT
r = subprocess.run([sys.executable, "-c", code], cwd=d57, capture_output=True, text=True)
res = r.stdout.strip().rsplit(" ", 1) if r.stdout.strip() else [r.stderr[-150:], "?"]
out("P57", f"chạy từ thư mục có radio_config.yaml khác -> Air đọc vị trí gnb1={res[0]}, UE đọc preamble_trans_max={res[-1]} "
           f"(đúng: cả hai đọc file dự án: [0.0, 0.0] / 10; thư mục lạ: [999.0, 0.0] / 3)")
shutil.rmtree(d57, ignore_errors=True)
