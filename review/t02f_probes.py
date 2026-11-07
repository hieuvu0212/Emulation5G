"""Review 11 - đo code T0.2b sau commit 1efb78d (P42..P50). Không sửa code dự án.
Chạy: review/.venv/Scripts/python.exe review/t02f_probes.py   (~15 s)
"""
import json, logging, os, socket, struct, sys, threading, time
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

def backoff_delays(rar_extra, msg4_extra, n=50, seed=None):
    """Chỉ ghi độ trễ của timer backoff (callback _on_backoff_expired), bỏ qua timer khác."""
    ds = []
    for i in range(n):
        clk = synced_clock(); orig = clk.call_later
        def cl(d, cb, *a, _o=orig, **k):
            if getattr(cb, "__name__", "") == "_on_backoff_expired": ds.append(d)
            return _o(d, cb, *a, **k)
        clk.call_later = cl
        fa = FakeAir(); ue = UeRachController(f"ueX{i}", fa, clk, pci=1, seed=None if seed is None else seed + i)  # Review 12: mỗi lần một ue_id (RNG theo ue_id)
        ue.start_rach(preamble_index=1, slot=0, ue_identity="id_X")
        ue._handle_incoming_message(dict({"msg_type": "RAR_MSG2", "tc_rnti": 7}, **rar_extra))
        ue._handle_incoming_message(dict({"msg_type": "MSG4_RRC_SETUP", "tc_rnti": 7, "contention_resolution_id": "khac"}, **msg4_extra))
        clk.close()
    return ds

# P42: BI trong RAR có được dùng khi thua ở Msg4 không (TS 38.321 §5.1.4, §5.1.5)
for bi in (0, 10):
    ds = backoff_delays({"bi": bi}, {})
    out("P42", f"RAR bi={bi} (PREAMBLE_BACKOFF={BI_TABLE_MS[bi]} ms), Msg4 sai identity không có backoff_ms -> "
               f"50 lần lùi trong [{min(ds)}, {max(ds)}] ms (đúng: trong [0, {BI_TABLE_MS[bi]}], trải rộng)")

# P43: RAR không có BI -> PREAMBLE_BACKOFF phải là 0 (TS 38.321 §5.1.4 "else set PREAMBLE_BACKOFF to 0 ms")
ds = backoff_delays({}, {})
out("P43", f"RAR không có BI, Msg4 thua -> 50 lần lùi trong [{min(ds)}, {max(ds)}] ms (đúng: 0)")
# đường hết ra-ContentionResolutionTimer
clk = synced_clock(); ds2 = []; orig = clk.call_later
def cl(d, cb, *a, **k):
    if getattr(cb, "__name__", "") == "_on_backoff_expired": ds2.append(d)
    return orig(d, cb, *a, **k)
clk.call_later = cl
for i in range(20):
    fa = FakeAir(); ue = UeRachController("ueY", fa, clk, pci=1)
    ue.start_rach(preamble_index=1, ue_identity="y"); ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 9})
    clk.on_tick(clk.now_ms() + 64)
out("P43", f"RAR không có BI, hết ra-ContentionResolutionTimer -> 20 lần lùi trong [{min(ds2)}, {max(ds2)}] ms (đúng: 0)")
clk.close()

# P44: Msg4 mang backoff_ms do gNB tự đặt -> UE có dùng giá trị ngoài chuẩn này không
ds = backoff_delays({"bi": 0}, {"backoff_ms": 5000})
out("P44", f"RAR bi=0 (5 ms) nhưng Msg4 mang backoff_ms=5000 -> lùi tới {max(ds)} ms (đúng: Msg4 không có trường backoff, tối đa 5)")

# P45: lặp lại được không: 2 lượt tạo UE mặc định (không truyền seed) trong cùng tiến trình
def seq():
    r = []
    for i in range(5):
        ue = UeRachController(f"u{i}", FakeAir(), synced_clock(), pci=1)
        r.append(ue._rng.randint(0, 1000))
    return r
a, b = seq(), seq()
out("P45", f"2 lượt tạo 5 UE mặc định (seed từ radio_config) -> lượt 1 {a}, lượt 2 {b}; giống nhau: {a == b} "
           f"(_rng dùng chung cả lớp: {UeRachController('z', FakeAir(), synced_clock())._rng is UeRachController._shared_rng})")

# P46: Msg1 gửi đi, không có RAR -> UE có kẹt WAIT_RAR không (TS 38.321 §5.1.4 ra-ResponseWindow)
clk = synced_clock(); fa = FakeAir(); ue = UeRachController("ueR", fa, clk, pci=1)
ue.start_rach(preamble_index=3, ue_identity="r"); clk.on_tick(5000)
out("P46", f"Msg1 không có RAR, sau 5000 ms ảo -> state={ue.state}, số Msg1 đã gửi={sum(m['msg_type']=='PRACH_MSG1' for m in fa.sent)} "
           f"(đúng: hết ra-ResponseWindow thì backoff và phát lại, tới preambleTransMax thì báo lỗi)")
clk.close()

# P47: phát lại đúng lúc hết backoff ngẫu nhiên (thay P32 cũ vốn giả định backoff cố định)
ok = []
for i in range(10):
    clk = synced_clock(); fa = FakeAir(); ue = UeRachController("ueT", fa, clk, pci=1, seed=100 + i)
    got = []; orig = clk.call_later
    clk.call_later = lambda d, cb, *a, _o=orig, **k: (got.append(d) if getattr(cb, "__name__", "") == "_on_backoff_expired" else None, _o(d, cb, *a, **k))[1]
    ue.start_rach(preamble_index=1, ue_identity="t"); ue._handle_incoming_message({"msg_type": "RAR_MSG2", "tc_rnti": 1, "bi": 6})
    ue._handle_incoming_message({"msg_type": "MSG4_RRC_SETUP", "tc_rnti": 1, "contention_resolution_id": "x"})
    d = got[0]; n0 = len(fa.sent)
    if d > 0: clk.on_tick(d - 1)
    early = len(fa.sent) - n0; clk.on_tick(d); on_time = len(fa.sent) - n0
    ok.append((d, early, on_time)); clk.close()
out("P47", f"10 lần (bi=6, 80 ms): (độ trễ, Msg1 trước hạn, Msg1 đúng hạn) = {ok}")

# P48: Air có clock -> slot do Air tính; 2 UE gửi cùng preamble, tự khai slot khác nhau, cùng ms ảo
air_clk = synced_clock(1000); p = port(); air = AirProcess(H, p, clock=air_clk); air.start()
g = AirClient("gnb1", "gnb", air_port=p, pci=1); grx = []; g.on_message_callback = grx.append; g.connect()
us = []
for i, sl in enumerate((5, 99)):
    c = AirClient(f"ue{i}", "ue", air_port=p, pci=1, position=(50.0, 0.0)); c.on_message_callback = lambda m: None; c.connect(); us.append(c)
time.sleep(0.1)
for i, c in enumerate(us): c.send({"msg_type": "PRACH_MSG1", "pci": 1, "preamble_index": 9, "slot": (5, 99)[i]})
wait(lambda: len(grx) >= 2)
out("P48", f"Air clock=1000 ms, 2 UE khai slot 5 và 99 cùng preamble 9 -> slot gNB thấy: {[m['slot'] for m in grx]}, "
           f"Air coi là tranh chấp: {len(air._prach_records.get((1, 1000, 9), [])) == 2}")
for c in us: c.close()
g.close(); air.stop(); air_clk.close()

# P49: SO_SNDTIMEO 500 ms làm sendall bỏ dở giữa khung -> UE treo đọc lại thì luồng khung có hỏng không
p = port(); air = AirProcess(H, p); air.start()
g = AirClient("gnb1", "gnb", air_port=p, pci=1); g.connect()
slow = socket.socket(); slow.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096); slow.connect((H, p))
b = json.dumps({"msg_type": "REGISTER", "entity_id": "ue_cham", "entity_type": "ue", "pci": 1, "position": [50, 0]}).encode()
slow.sendall(struct.pack(">I", len(b)) + b); time.sleep(0.1)
N = 6
for i in range(N): g.send({"msg_type": "BROADCAST", "pci": 1, "payload": {"i": i, "pad": "x" * 3_000_000}})
time.sleep(0.5 * N + 1.5)
slow.settimeout(2.0); frames = []; bad = None
try:
    while True:
        hdr = b""
        while len(hdr) < 4:
            c = slow.recv(4 - len(hdr))
            if not c: raise ConnectionError("đóng")
            hdr += c
        n = struct.unpack(">I", hdr)[0]
        if n > 10 * 1024 * 1024: bad = f"độ dài khung vô lý {n}"; break
        body = b""
        while len(body) < n:
            c = slow.recv(min(65536, n - len(body)))
            if not c: raise ConnectionError("đóng")
            body += c
        try: frames.append(json.loads(body)["payload"]["i"])
        except Exception as e: bad = f"khung {len(frames)+1} không phải JSON ({type(e).__name__})"; break
except (socket.timeout, ConnectionError) as e:
    pass
out("P49", f"UE chậm (RCVBUF 4 KB), gNB phát {N} khung 3 MB -> UE đọc lại được khung i={frames}; lỗi luồng khung: {bad or 'không'} "
           f"(đúng: hoặc nhận đủ khung nguyên vẹn, hoặc Air đóng hẳn kết nối, không để khung cụt)")
slow.close(); g.close(); air.stop()

# P50: 1 UE treo làm chậm quảng bá tới UE khỏe bao lâu (mỗi lần gửi tới UE treo chờ SO_SNDTIMEO 500 ms)
p = port(); air = AirProcess(H, p); air.start()
g = AirClient("gnb1", "gnb", air_port=p, pci=1); g.connect()
dead = socket.socket(); dead.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096); dead.connect((H, p))
b = json.dumps({"msg_type": "REGISTER", "entity_id": "a_treo", "entity_type": "ue", "pci": 1, "position": [50, 0]}).encode()
dead.sendall(struct.pack(">I", len(b)) + b)
ok_box = []; okc = AirClient("z_khoe", "ue", air_port=p, pci=1, position=(60.0, 0.0)); okc.on_message_callback = ok_box.append; okc.connect()
time.sleep(0.1)
g.send({"msg_type": "BROADCAST", "pci": 1, "payload": {"type": "lap_day", "pad": "x" * 3_000_000}})
wait(lambda: ok_box, 3.0); ok_box.clear(); t0 = time.monotonic()
for i in range(10): g.send({"msg_type": "BROADCAST", "pci": 1, "payload": {"type": "SIB1", "i": i}})
wait(lambda: len(ok_box) >= 10, 15.0)
out("P50", f"1 UE treo + 1 UE khỏe, gNB phát 10 SIB1 nhỏ -> UE khỏe nhận {len(ok_box)}/10 sau {time.monotonic() - t0:.2f} s "
           f"(không treo thì ~0.0 s)")
dead.close(); okc.close(); g.close(); air.stop()
