"""Review 6 - đo hành vi SimClock/LocalClock ngoài 6 test của Antigravity.
Chạy: review/.venv/Scripts/python.exe review/t02a_probes.py
Mỗi dòng in: [Px] mô tả -> số đo. Không sửa code dự án.
"""
import logging, os, socket, sys, threading, time
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from emu5g.common.simclock import SimClock, LocalClock, SimClockServer, SimClockClient

logging.basicConfig(level=logging.CRITICAL)
H = "127.0.0.100"
def port():
    with socket.socket() as s:
        s.bind((H, 0)); return s.getsockname()[1]
def out(tag, msg): print(f"[{tag}] {msg}", flush=True)

# P1: nhịp TICK có đúng 1:1 không (PLAN §8.3 mục 1)
p = port(); srv = SimClockServer(H, p); srv.start()
t0 = time.monotonic(); s0 = srv.clock.now_ms(); time.sleep(5.0)
real = (time.monotonic() - t0) * 1000; sim = srv.clock.now_ms() - s0
out("P1", f"5 s thật -> sim tăng {sim} ms / thật {real:.0f} ms, tỉ lệ {sim/real:.3f}")
srv.stop()

# P2: callback thấy thời gian đi lùi khi timer đặt vào quá khứ
c = SimClock(5000); seen = []
c.call_at(100, lambda: seen.append(c.now_ms())); c.advance_by(10)
out("P2", f"SimClock now=5000, call_at(100), advance_by(10) -> callback thấy now_ms={seen}, sau đó now={c.now_ms()}")
lc = LocalClock(); lc.on_tick(5000); seen2 = []
lc.call_at(100, lambda: seen2.append(lc.now_ms())); lc.on_tick(5010)
out("P2", f"LocalClock now=5000, call_at(100), TICK 5010 -> callback thấy now_ms={seen2}"); lc.close()

# P3: advance_by số âm
c = SimClock(1000); c.advance_by(-500)
out("P3", f"SimClock(1000).advance_by(-500) -> now_ms={c.now_ms()}")

# P4: biên: timer đúng bằng target
c = SimClock(0); f = []
c.call_at(10, lambda: f.append(c.now_ms())); c.advance_by(10)
out("P4", f"call_at(10), advance_by(10) -> chạy {len(f)} lần")

# P5: GRANT khi đồng hồ đang pause (chế độ từng bước, PLAN §8.4) có tiến giờ không
p = port(); srv = SimClockServer(H, p); srv.start()
cl = SimClockClient(H, p); cl.start(); time.sleep(0.1)
srv.pause(); before = srv.clock.now_ms()
th = threading.Thread(target=lambda: cl.gate_send_sync("m1", timeout=3)); th.start()
t = time.monotonic()
while not srv._pending_requests and time.monotonic() - t < 2: time.sleep(0.01)
ok = srv.grant("m1", delta_ms=10); th.join()
out("P5", f"pause, grant(delta_ms=10) -> grant={ok}, now_ms {before} -> {srv.clock.now_ms()}")
srv.clock.call_at(srv.clock.now_ms() + 500, lambda: None)
th = threading.Thread(target=lambda: cl.gate_send_sync("m2", timeout=3)); th.start()
t = time.monotonic()
while not srv._pending_requests and time.monotonic() - t < 2: time.sleep(0.01)
before = srv.clock.now_ms(); srv.resume(); srv.pause()  # không tác động đáng kể
b2 = srv.clock.now_ms(); srv.grant("m2"); th.join()
out("P5", f"pause, có timer cách 500 ms, grant() mặc định -> now_ms {b2} -> {srv.clock.now_ms()} (PLAN: tiến tới timer gần nhất)")

# P6: chế độ chạy (không pause): gate_send có tự được GRANT không
srv.resume(); t = time.monotonic(); r = cl.gate_send_sync("m3", timeout=2.0)
out("P6", f"không pause, không ai bấm Tiếp -> gate_send_sync trả {r} sau {time.monotonic()-t:.2f} s")
srv._pending_requests.clear()

# P7: 2 luồng cùng gate_send trên 1 client, GRANT cho 1 cái
res = {}
def g(name): res[name] = cl.gate_send_sync(name, timeout=2.0)
srv.pause()
ta = threading.Thread(target=g, args=("A",)); tb = threading.Thread(target=g, args=("B",))
ta.start(); time.sleep(0.05); tb.start()
t = time.monotonic()
while len(srv._pending_requests) < 2 and time.monotonic() - t < 2: time.sleep(0.01)
srv.grant("A"); ta.join(); tb.join()
out("P7", f"2 SEND_REQ (A, B), chỉ grant A -> kết quả {res}, còn chờ ở server: {[h for _, h in srv._pending_requests]}")
cl.close(); srv.stop()

# P8: callback ném ngoại lệ trong ticker của master
p = port(); srv = SimClockServer(H, p); srv.start()
def boom(): raise RuntimeError("callback lỗi")
srv.clock.call_at(srv.clock.now_ms() + 50, boom)
time.sleep(0.3); a = srv.clock.now_ms(); time.sleep(0.5); b = srv.clock.now_ms()
out("P8", f"master: 1 callback ném lỗi -> ticker còn sống={srv._ticker_thread.is_alive()}, now_ms {a} -> {b} trong 0.5 s")
srv.stop()

# P9: callback ném ngoại lệ trong LocalClock (luồng nhận TICK)
p = port(); srv = SimClockServer(H, p); srv.start()
cl = SimClockClient(H, p, LocalClock(timeout_s=3.0)); cl.start(); time.sleep(0.1)
cl.local_clock.call_at(cl.local_clock.now_ms() + 50, boom)
time.sleep(0.3); a = cl.local_clock.now_ms(); time.sleep(0.5); b = cl.local_clock.now_ms()
out("P9", f"NF: 1 callback ném lỗi -> luồng nhận còn sống={cl._recv_thread.is_alive()}, local now_ms {a} -> {b}, master {srv.clock.now_ms()}")
cl.close(); srv.stop()

# P10: sau fallback, timer cục bộ có chạy không; master quay lại thì có đồng bộ lại không
p = port(); srv = SimClockServer(H, p); srv.start()
cl = SimClockClient(H, p, LocalClock(timeout_s=3.0)); cl.start(); time.sleep(0.1)
fired = []
cl.local_clock.call_at(cl.local_clock.now_ms() + 1000, lambda: fired.append(cl.local_clock.now_ms()))
srv.stop(); time.sleep(5.0)
out("P10", f"tắt master, chờ 5 s: fallback={cl.local_clock.is_fallback_mode()}, local now_ms={cl.local_clock.now_ms()}, timer +1000 ms đã chạy {len(fired)} lần")
cl.close()

# P11: NF khởi động trước collector > 3 s
lc = LocalClock(timeout_s=3.0); time.sleep(3.3)
p = port(); srv = SimClockServer(H, p); srv.start()
cl = SimClockClient(H, p, lc); cl.start(); time.sleep(1.0)
out("P11", f"LocalClock tạo trước collector 3.3 s -> fallback={lc.is_fallback_mode()}, local now_ms={lc.now_ms()}, master now_ms={srv.clock.now_ms()}")
cl.close(); srv.stop()

# P12: TICK hỏng làm chết luồng nhận
p = port(); ls = socket.socket(); ls.bind((H, p)); ls.listen(1)
cl = SimClockClient(H, p, LocalClock(timeout_s=3.0)); cl.start(); conn, _ = ls.accept()
conn.sendall(b"TICK 100\nTICK abc\nTICK 200\n"); time.sleep(0.3)
out("P12", f"gửi 'TICK 100', 'TICK abc', 'TICK 200' -> luồng nhận sống={cl._recv_thread.is_alive()}, local now_ms={cl.local_clock.now_ms()}")
cl.close(); conn.close(); ls.close()

# P13: timer hết hạn -> phát lại -> gate_send (ca dùng tự nhiên: T3510 hết hạn thì phát lại Registration Request)
p = port(); srv = SimClockServer(H, p); srv.start()
stop = threading.Event()
def auto_grant():
    while not stop.is_set():
        if srv._pending_requests: srv.grant()
        time.sleep(0.01)
threading.Thread(target=auto_grant, daemon=True).start()
cl = SimClockClient(H, p, LocalClock(timeout_s=3.0)); cl.start(); time.sleep(0.1)
r13 = {}
def on_expiry():
    t = time.monotonic(); r13["ok"] = cl.gate_send_sync("retx", timeout=2.0); r13["s"] = time.monotonic() - t
cl.local_clock.call_at(cl.local_clock.now_ms() + 50, on_expiry)
time.sleep(3.0)
out("P13", f"callback timer gọi gate_send_sync, collector tự GRANT -> trả {r13.get('ok')} sau {r13.get('s', 0):.2f} s (server đã nhận/grant: {not srv._pending_requests})")
stop.set(); cl.close(); srv.stop()

# P14: collector chết -> NF còn gửi được bản tin không (SPEC §5 mục 4: NF vẫn vận hành thông suốt)
p = port(); srv = SimClockServer(H, p); srv.start()
cl = SimClockClient(H, p, LocalClock(timeout_s=3.0)); cl.start(); time.sleep(0.1)
srv.stop(); time.sleep(3.5)
t = time.monotonic(); r = cl.gate_send_sync("after_crash", timeout=2.0)
out("P14", f"collector đã tắt, fallback={cl.local_clock.is_fallback_mode()} -> gate_send_sync trả {r} sau {time.monotonic()-t:.2f} s")
cl.close()
