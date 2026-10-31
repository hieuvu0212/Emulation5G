"""Review 2 - kiểm các khối mã và con số trong PLAN.md bản sửa.
Chạy: review/.venv/Scripts/python.exe review/r2_plan_checks.py
"""
import math, re, socket, textwrap, os
PLAN = open(os.path.join(os.path.dirname(__file__), '..', 'PLAN.md'), encoding='utf8').read()

print("(1) Chạy nguyên văn khối TraceEvent của PLAN §5:")
blk = re.search(r"```python\n(from dataclasses import dataclass.*?)```", PLAN, re.S).group(1)
try:
    exec(blk, {}); print("    OK - định nghĩa được")
except Exception as e:
    print("    LỖI:", type(e).__name__, e)

print("(2) RSRP theo đúng PLAN §4.1-4.2 (fc = 3.5 GHz, Ptx_RE = 46 - 10log10(3276)):")
p_re = 46 - 10 * math.log10(3276)
for fc in (3.5, 2.55):
    for d2 in (50, 1000):
        d3 = math.hypot(d2, 23.5)
        nlos = 13.54 + 39.08 * math.log10(d3) + 20 * math.log10(fc)
        print(f"    fc={fc} GHz d2D={d2:4d} m: 20log10(fc)={20*math.log10(fc):.3f}  PL_NLOS'={nlos:.2f} dB  RSRP={p_re - nlos:.2f} dBm")
print("    PLAN ghi: PL(50)=13.54+68.087+10.881 = 89.8 ; PL(1000)=13.54+117.245+10.881 = 138.9")
print("    cộng lại đúng:", round(13.54 + 68.087 + 10.881, 3), round(13.54 + 117.245 + 10.881, 3))

print("(3) Bind cổng 80 (SBI) trên IP loopback của PLAN §1.2, không quyền admin:")
for ip in ("127.0.0.4", "127.0.0.5", "127.0.0.8"):
    s = socket.socket()
    try:
        s.bind((ip, 80)); s.listen(); print(f"    {ip}:80 bind OK")
    except OSError as e:
        print(f"    {ip}:80 LỖI {e.errno} {e.strerror}")
    finally:
        s.close()

print("(4) SimClock PLAN §8.2: chạy thử nguyên văn")
blk = re.search(r"```python\n(import asyncio\nfrom typing import Callable, Any.*?)```", PLAN, re.S).group(1)
g = {}; exec(blk, g)
import asyncio
c = g['SimClock'](); fired = []
c.call_at(6000, lambda: fired.append(('T3560', c.now_ms())))
c.pause(); asyncio.run(c.advance_by(10000)); print("    pause rồi advance 10 s -> now =", c.now_ms(), "fired =", fired)
c.resume(); asyncio.run(c.advance_by(10000)); print("    resume rồi advance 10 s -> now =", c.now_ms(), "fired =", fired)
print("    SimClock giữ callback Python trong RAM của 1 tiến trình; PLAN không mô tả NF ở tiến trình khác đăng ký/nhận timer thế nào:",
      'tick' in PLAN.lower() or 'đồng bộ đồng hồ' in PLAN.lower())
