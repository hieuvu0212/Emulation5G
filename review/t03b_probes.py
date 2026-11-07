"""Review 17 - đo T0.3b (dashboard). P96..P100.
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t03b_probes.py
"""
import asyncio, hashlib, os, re, socket, sys, logging
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); os.chdir(ROOT)
logging.disable(logging.CRITICAL)
import aiohttp
from emu5g.web.app import EmuWebApp, generate_svg_diagram, generate_png_diagram

# P96: cột thực thể và vị trí mũi tên cho sự kiện thật (PLAN §6.1: UE, gNB, AMF, AUSF, UDM, SMF, UPF; 4G: eNB, MME, SGW, PGW, HSS)
evs = [{"kind": "msg", "src": "AMF", "dst": "AUSF", "iface": "SBI", "name": "Nausf_UEAuthentication"},
       {"kind": "msg", "src": "MME", "dst": "HSS", "iface": "S6a", "name": "ULR"},
       {"kind": "msg", "src": "gNB#gnb1", "dst": "Broadcast", "iface": "Uu", "name": "NR MIB"}]
svg = generate_svg_diagram(evs)
cols = re.findall(r'class="lifeline-title">([^<]+)<', svg)
lines = re.findall(r'<line x1="(\d+)" y1="\d+" x2="(\d+)" y2="\d+" stroke=', svg)
xs = dict(zip(cols, re.findall(r'<text x="(\d+)" y="41"', svg)))
inv = {v: k for k, v in xs.items()}
print(f"[P96] cột SVG: {cols}; mũi tên (từ cột -> tới cột): {[(inv.get(a), inv.get(b)) for a, b in lines]} "
      f"(đúng: AMF->AUSF, MME->HSS, gNB->(phát quảng bá); không có cột thì phải thêm cột, không vẽ về UE/gNB)")

# P97: PNG có phụ thuộc sự kiện không
h0 = hashlib.sha256(generate_png_diagram([])).hexdigest()[:12]
h1 = hashlib.sha256(generate_png_diagram(evs * 20)).hexdigest()[:12]
print(f"[P97] sha256 PNG khi 0 sự kiện = {h0}, khi 60 sự kiện = {h1} (đúng: khác nhau; PNG là ảnh của sơ đồ, TASKS T0.3b 'xuất sơ đồ đồ họa')")

# P98: trình duyệt có vẽ sơ đồ không
js = open('emu5g/web/static/dashboard.js', encoding='utf8').read()
html = open('emu5g/web/static/index.html', encoding='utf8').read()
print(f"[P98] dashboard.js: số chỗ tạo phần tử SVG/canvas = {len(re.findall(r'createElementNS|getContext|<svg|svg', js))}; "
      f"số chỗ gắn sự kiện click lên mũi tên = {js.count('addEventListener') - js.count('DOMContentLoaded') - js.count('btn-step')}; "
      f"index.html có thẻ <svg>/<canvas>: {('<svg' in html) or ('<canvas' in html)} "
      f"(đúng: vẽ mũi tên theo thời gian thực, bấm mũi tên mở panel, TASKS T0.3b, PLAN §6.1)")

# P99: nối collector / cổng gate_send
src = open('emu5g/web/app.py', encoding='utf8').read()
KEYS = (r'\bcollector\b', r':9999\b', r'SEND_REQ', r'\bgrant\b', r'\bpause\b', r'\bseq\b')
print(f"[P99] app.py nhắc tới (từ nguyên): {[k for k in KEYS if re.search(k, src, re.I)]} "
      f"(đúng: nhận sự kiện có seq từ collector, Review 16 §5.5 mục 2; 'grant' chỉ là lời gọi simclock_server.grant())")


# P100: Origin
def free_port():
    s = socket.socket(); s.bind(("127.0.0.100", 0)); p = s.getsockname()[1]; s.close(); return p


port = free_port()
app = EmuWebApp(host="127.0.0.100", port=port); app.start()
res = {}


async def check():
    async with aiohttp.ClientSession() as ss:
        for o in (None, f"http://127.0.0.1:{port}", f"http://localhost:{port}", "http://127.0.0.100:8080", "null"):
            h = {} if o is None else {"Origin": o}
            try:
                async with ss.ws_connect(f"http://127.0.0.100:{port}/ws", headers=h) as ws:
                    res[str(o)] = 'nhận'
                    await ws.close()
            except aiohttp.WSServerHandshakeError as e:
                res[str(o)] = e.status
try:
    asyncio.run(check())
finally:
    app.stop()
print(f"[P100] server ở 127.0.0.100:{port}; Origin -> {res} (đúng: chỉ http://127.0.0.100:{port} được nhận; "
      f"Review 16 §5.5 'WebSocket kiểm Origin là http://127.0.0.100:8080')")
