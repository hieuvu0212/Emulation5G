"""Review 8 - đo đường code mới của commit c1a0270 (P22..P27). Không sửa code dự án.
Chạy: review/.venv/Scripts/python.exe review/t02c_probes.py   (~15 s)
"""
import logging, os, socket, sys, threading, time
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from emu5g.common.simclock import LocalClock, SimClockServer, SimClockClient

logging.basicConfig(level=logging.CRITICAL)
H = "127.0.0.100"
def port():
    with socket.socket() as s:
        s.bind((H, 0)); return s.getsockname()[1]
def out(tag, msg): print(f"[{tag}] {msg}", flush=True)
def wait_pending(srv, n, t=2.0):
    t0 = time.monotonic()
    while len(srv._pending_requests) < n and time.monotonic() - t0 < t: time.sleep(0.01)

# P22: 2 luồng gọi gate_send_sync() mặc định (không hint), server chỉ grant 1 lần
p = port(); srv = SimClockServer(H, p); srv.start(); srv.pause()
cl = SimClockClient(H, p); cl.start(); time.sleep(0.1)
res = []
def g(): res.append(cl.gate_send_sync(timeout=1.5))
t1 = threading.Thread(target=g); t2 = threading.Thread(target=g)
t1.start(); time.sleep(0.05); t2.start(); wait_pending(srv, 2)
srv.grant(); t1.join(); t2.join()
out("P22", f"2 gate_send_sync() không hint, grant() 1 lần -> kết quả {sorted(res)}, server còn chờ {len(srv._pending_requests)}")
srv._pending_requests.clear()

# P23: hint là tiền tố của hint khác: yêu cầu "AB" tới trước "A", grant("A")
res = {}
def g2(h): res[h] = cl.gate_send_sync(h, timeout=1.5)
t1 = threading.Thread(target=g2, args=("AB",)); t2 = threading.Thread(target=g2, args=("A",))
t1.start(); time.sleep(0.05); t2.start(); wait_pending(srv, 2)
srv.grant("A"); t1.join(); t2.join()
out("P23", f"SEND_REQ AB rồi A, chỉ grant('A') -> {res}, server còn chờ {[h for _, h in srv._pending_requests]}")
srv._pending_requests.clear()
cl.close(); srv.stop()

# P24: chế độ từng bước, callback timer chờ GRANT 4.5 s (người học chưa bấm Tiếp) -> có rơi vào fallback giả không
p = port(); srv = SimClockServer(H, p); srv.start()
cl = SimClockClient(H, p, LocalClock(timeout_s=3.0)); cl.start(); time.sleep(0.1)
srv.step_mode = True
cl.local_clock.call_later(30, lambda: cl.gate_send_sync("retx", timeout=10.0))
wait_pending(srv, 1)
seen = []; stop = threading.Event()
def watch():
    while not stop.is_set():
        if cl.local_clock.is_fallback_mode(): seen.append(round(time.monotonic() - t0, 2))
        time.sleep(0.01)
t0 = time.monotonic(); w = threading.Thread(target=watch); w.start()
time.sleep(4.5); srv.grant("retx"); time.sleep(0.5); stop.set(); w.join()
out("P24", f"callback chờ GRANT 4.5 s (collector vẫn gửi TICK) -> fallback lúc nào: "
           f"{'không' if not seen else f'có, từ {seen[0]} s đến {seen[-1]} s'}")
cl.close(); srv.stop()

# P25: grant() tự sửa clock._paused ngoài khóa -> ticker có chen vào tiến giờ khi callback chạy lâu không
p = port(); srv = SimClockServer(H, p); srv.start(); srv.pause()
a, b = socket.socketpair()
n = 20; a0 = srv.clock.now_ms()
for i in range(n):
    srv.clock.call_later(1, time.sleep, 0.05)
    with srv._req_lock: srv._pending_requests.append((a, f"x.{i}"))
    srv.grant(f"x.{i}", delta_ms=1)
out("P25", f"pause, {n} lần grant(delta_ms=1), mỗi lần 1 callback 50 ms -> now_ms tăng {srv.clock.now_ms() - a0} (đúng phải là {n})")
a.close(); b.close(); srv.stop()

# P26: call_later trước TICK đầu rồi cancel trước TICK đầu -> có chạy không
p = port(); srv = SimClockServer(H, p); srv.start()
lc = LocalClock(timeout_s=3.0); f = []
h = lc.call_later(50, lambda: f.append(1)); lc.cancel(h)
cl = SimClockClient(H, p, lc); cl.start(); time.sleep(0.3)
out("P26", f"call_later(50) rồi cancel, đều trước TICK đầu -> chạy {len(f)} lần (đúng phải là 0)")
cl.close(); srv.stop()

# P27: collector khởi động lại từ 0 trong lúc NF đang fallback -> NF có quay lại đồng bộ không
p = port(); ls = socket.socket(); ls.bind((H, p)); ls.listen(1)
cl = SimClockClient(H, p, LocalClock(timeout_s=3.0)); cl.start(); conn, _ = ls.accept()
conn.sendall(b"TICK 5000\n"); time.sleep(3.3); fb = cl.local_clock.is_fallback_mode()
for t in range(0, 300, 10): conn.sendall(f"TICK {t}\n".encode())
time.sleep(0.3)
out("P27", f"TICK 5000, im 3.3 s (fallback={fb}), rồi TICK 0..290 -> fallback={cl.local_clock.is_fallback_mode()}")
cl.close(); conn.close(); ls.close()

# P28: collector thật tắt rồi bật lại trên cùng cổng (PLAN §8.3 mục 4: "Khi Collector kết nối và gửi lại TICK ... thoát fallback")
p = port(); srv = SimClockServer(H, p); srv.start(); time.sleep(0.3)
cl = SimClockClient(H, p, LocalClock(timeout_s=3.0)); cl.start(); time.sleep(0.3)
srv.stop(); time.sleep(3.5); fb = cl.local_clock.is_fallback_mode()
srv2 = SimClockServer(H, p); srv2.start(); time.sleep(1.5)
out("P28", f"tắt collector 3.5 s (fallback={fb}), bật collector mới cùng cổng 1.5 s -> NF có kết nối lại: "
           f"{len(srv2._clients) > 0}, fallback={cl.local_clock.is_fallback_mode()}")
cl.close(); srv2.stop()
