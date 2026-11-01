"""Review 7 - đo các đường code mới sau khi sửa theo Review 6 (P15..P21). Không sửa code dự án.
Chạy: review/.venv/Scripts/python.exe review/t02b_probes_new.py
"""
import asyncio, logging, os, socket, sys, threading, time
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from emu5g.common.simclock import SimClock, LocalClock, SimClockServer, SimClockClient

logging.basicConfig(level=logging.CRITICAL)
H = "127.0.0.100"
def port():
    with socket.socket() as s:
        s.bind((H, 0)); return s.getsockname()[1]
def out(tag, msg): print(f"[{tag}] {msg}", flush=True)
def wait_pending(srv, n, t=2.0):
    t0 = time.monotonic()
    while len(srv._pending_requests) < n and time.monotonic() - t0 < t: time.sleep(0.01)

# P15: API async gate_send (PLAN §8.3 mục 3 dùng "await gate_send") - GRANT A có thả B không
p = port(); srv = SimClockServer(H, p); srv.start(); srv.pause()
cl = SimClockClient(H, p); cl.start(); time.sleep(0.1)
async def main15():
    ta = asyncio.create_task(cl.gate_send("A", timeout=1.5)); await asyncio.sleep(0.05)
    tb = asyncio.create_task(cl.gate_send("B", timeout=1.5))
    await asyncio.get_running_loop().run_in_executor(None, wait_pending, srv, 2)
    srv.grant("A")
    return await ta, await tb
ra, rb = asyncio.run(main15())
out("P15", f"async gate_send A, B; chỉ grant A -> A={ra}, B={rb}, server còn chờ {[h for _, h in srv._pending_requests]}")
srv._pending_requests.clear()

# P16: 2 luồng cùng hint "A" (sync), server grant "A" 2 lần
res = []
def g(): res.append(cl.gate_send_sync("A", timeout=1.5))
t1 = threading.Thread(target=g); t2 = threading.Thread(target=g)
t1.start(); time.sleep(0.05); t2.start(); wait_pending(srv, 2)
srv.grant("A"); time.sleep(0.05); srv.grant("A"); t1.join(); t2.join()
out("P16", f"2 yêu cầu cùng hint 'A', grant 'A' 2 lần -> kết quả {sorted(res)}")

# P17: hint rỗng (mặc định của gate_send_sync) - GRANT cho người khác có thả nó không
res = {}
def g2(h, k): res[k] = cl.gate_send_sync(h, timeout=1.5)
t1 = threading.Thread(target=g2, args=("", "rong")); t2 = threading.Thread(target=g2, args=("X", "X"))
t1.start(); time.sleep(0.05); t2.start(); wait_pending(srv, 2)
srv.grant("X"); t1.join(); t2.join()
out("P17", f"hint rỗng + hint X, chỉ grant X -> {res}, server còn chờ {[repr(h) for _, h in srv._pending_requests]}")
srv._pending_requests.clear()
cl.close(); srv.stop()

# P18: callback timer đang chờ GRANT (chế độ từng bước) -> luồng khác gọi now_ms()/is_fallback_mode() bị chặn bao lâu
p = port(); srv = SimClockServer(H, p); srv.start()
cl = SimClockClient(H, p, LocalClock(timeout_s=3.0)); cl.start(); time.sleep(0.1)
srv.step_mode = True
cl.local_clock.call_later(30, lambda: cl.gate_send_sync("retx", timeout=5.0))
wait_pending(srv, 1)
blk = {}
def reader():
    t = time.monotonic(); cl.local_clock.now_ms(); blk["s"] = time.monotonic() - t
th = threading.Thread(target=reader); th.start(); time.sleep(1.5); srv.grant("retx"); th.join()
out("P18", f"callback chờ GRANT 1.5 s -> now_ms() ở luồng khác bị chặn {blk.get('s', -1):.2f} s")
cl.close(); srv.stop()

# P19: callback timer ném lỗi khi grant() ở chế độ từng bước -> pause có còn không
p = port(); srv = SimClockServer(H, p); srv.start(); srv.pause()
cl = SimClockClient(H, p); cl.start(); time.sleep(0.1)
def boom(): raise RuntimeError("lỗi")
srv.clock.call_later(1, boom)
th = threading.Thread(target=lambda: cl.gate_send_sync("m", timeout=2)); th.start(); wait_pending(srv, 1)
try:
    srv.grant("m", delta_ms=5); err = "không"
except Exception as e:
    err = type(e).__name__
th.join(); a = srv.clock.now_ms(); time.sleep(0.3)
out("P19", f"grant chạy callback lỗi -> ngoại lệ ra ngoài: {err}; is_paused={srv.clock.is_paused()}; now_ms {a} -> {srv.clock.now_ms()} sau 0.3 s")
cl.close(); srv.stop()

# P20: tái đồng bộ sau khi collector "đứng" 3.5 s rồi chạy tiếp (giờ master cũng đứng trong lúc đó)
p = port(); ls = socket.socket(); ls.bind((H, p)); ls.listen(1)
cl = SimClockClient(H, p, LocalClock(timeout_s=3.0)); cl.start(); conn, _ = ls.accept()
conn.sendall(b"TICK 100\n"); time.sleep(3.6); fb = cl.local_clock.is_fallback_mode()
conn.sendall(b"TICK 110\nTICK 120\n"); time.sleep(0.2)
out("P20", f"TICK 100, im 3.6 s (fallback={fb}), rồi TICK 110,120 -> fallback={cl.local_clock.is_fallback_mode()}, local now_ms={cl.local_clock.now_ms()}")
cl.close(); conn.close(); ls.close()

# P21: call_later trước TICK đầu tiên (master đã chạy 2 s)
p = port(); srv = SimClockServer(H, p); srv.start(); time.sleep(2.0)
lc = LocalClock(timeout_s=3.0); f = []
t0 = time.monotonic(); lc.call_later(1000, lambda: f.append(time.monotonic() - t0))
cl = SimClockClient(H, p, lc); cl.start(); time.sleep(1.5)
out("P21", f"master ở {srv.clock.now_ms()} ms; call_later(1000) trước TICK đầu -> chạy sau {f[0] if f else -1:.2f} s thật (kỳ vọng ~1.0)")
cl.close(); srv.stop()
