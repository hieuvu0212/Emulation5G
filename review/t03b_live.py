"""Review 18 - T0.3b chạy thật: collector + web như emu5g/web/__main__.py, gửi sự kiện vào collector qua TCP. P101..P103.
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t03b_live.py
"""
import asyncio, json, os, socket, sys, time, logging, zlib, struct
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); os.chdir(ROOT)
logging.disable(logging.CRITICAL)
import aiohttp
from emu5g.collector.collector import CollectorServer
from emu5g.web.app import EmuWebApp, generate_png_diagram


def free_port():
    s = socket.socket(); s.bind(("127.0.0.100", 0)); p = s.getsockname()[1]; s.close(); return p


cport, wport = free_port(), free_port()
col = CollectorServer(host="127.0.0.100", port=cport); col.start()
app = EmuWebApp(host="127.0.0.100", port=wport, collector=col); app.start()
ev = {"run_id": "r18", "ts_sim_ms": 0, "src": "gNB#1", "dst": "UE#1", "ue": "UE#1", "iface": "Uu", "proto": "nr-rrc",
      "channel": "nr-rrc.bcch.bch", "name": "NR MIB", "raw_hex": "4b6604", "plain_hex": None, "kind": "msg", "l4": None, "schema_version": 1}
s = socket.create_connection(("127.0.0.100", cport), timeout=2.0)
s.sendall((json.dumps(ev) + "\n").encode())
deadline = time.monotonic() + 3.0
while time.monotonic() < deadline and not col.get_events():
    time.sleep(0.02)
time.sleep(0.5)


async def get_api():
    async with aiohttp.ClientSession() as ss:
        async with ss.get(f"http://127.0.0.100:{wport}/api/events") as r:
            return await r.json()

web_events = asyncio.run(get_api())
print(f"[P101] gửi 1 sự kiện vào collector :{cport}: collector có {len(col.get_events())} sự kiện "
      f"(seq={[e.get('seq') for e in col.get_events()]}); web /api/events có {len(web_events)} "
      f"(đúng: web có 1 sự kiện, cùng seq; Review 17 §5.6 mục 4)")


# P102: WS với Origin đúng có kết nối được không
async def ws_ok():
    async with aiohttp.ClientSession() as ss:
        try:
            async with ss.ws_connect(f"http://127.0.0.100:{wport}/ws", headers={"Origin": f"http://127.0.0.100:{wport}"}) as ws:
                await ws.close(); return 'nhận'
        except aiohttp.WSServerHandshakeError as e:
            return e.status
print(f"[P102] Origin đúng http://127.0.0.100:{wport} -> {asyncio.run(ws_ok())} (đúng: nhận)")
app.stop(); col.stop(); s.close()


# P103: PNG có vẽ mũi tên đúng màu ở đúng hàng không
def decode_png(b):
    pos, w, h, idat = 8, 0, 0, b''
    while pos < len(b):
        n = struct.unpack('>I', b[pos:pos + 4])[0]; t = b[pos + 4:pos + 8]; d = b[pos + 8:pos + 8 + n]; pos += 12 + n
        if t == b'IHDR': w, h, depth, ctype = struct.unpack('>IIBB', d[:10])
        if t == b'IDAT': idat += d
    raw = zlib.decompress(idat); bpp = 3; stride = w * bpp + 1
    assert all(raw[y * stride] == 0 for y in range(h)), 'chỉ đọc filter 0'
    return w, h, lambda x, y: tuple(raw[y * stride + 1 + x * bpp: y * stride + 1 + x * bpp + 3])


evs = [{"kind": "msg", "src": "UE#1", "dst": "gNB#1", "iface": "Uu", "name": "a", "seq": 1},
       {"kind": "msg", "src": "AMF", "dst": "AUSF", "iface": "SBI", "name": "b", "seq": 2}]
w, h, px = decode_png(generate_png_diagram(evs))
colors = {}
for y in range(h):
    row = {px(x, y) for x in range(0, w, 3)}
    for c in row:
        if c not in ((255, 255, 255),) and c[0] != c[1] or c[1] != c[2]:
            colors.setdefault(c, []).append(y)
summary = {f"#{c[0]:02X}{c[1]:02X}{c[2]:02X}": (min(ys), max(ys), len(ys)) for c, ys in colors.items()}
print(f"[P103] PNG {w}x{h}, 2 sự kiện (Uu, SBI): màu không xám -> (hàng đầu, hàng cuối, số hàng) {summary} "
      f"(đúng: một vạch ngang #800080 và một vạch xanh lá ở hai hàng khác nhau)")
