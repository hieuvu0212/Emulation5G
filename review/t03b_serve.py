"""Review 18 - mở dashboard với 5 bản tin giả để xem bằng trình duyệt (chế độ từng bước). Dừng bằng Ctrl+C.
Chạy: review/.venv/Scripts/python.exe review/t03b_serve.py [port]
"""
import os, sys, time, logging
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); os.chdir(ROOT)
logging.basicConfig(level=logging.WARNING)
from emu5g.web.app import EmuWebApp

port = int(sys.argv[1]) if len(sys.argv) > 1 else 8181
evs = [
    {"seq": 1, "run_id": "r", "kind": "msg", "src": "gNB#1", "dst": "Broadcast", "iface": "Uu", "proto": "nr-rrc", "name": "NR MIB", "raw_hex": "4b6604"},
    {"seq": 2, "run_id": "r", "kind": "calc", "src": "UE#1", "dst": "gNB#1", "iface": "Uu", "proto": "nr-rrc", "name": "S-Criterion Evaluation"},
    {"seq": 3, "run_id": "r", "kind": "msg", "src": "UE#1", "dst": "gNB#1", "iface": "Uu", "proto": "nr-rrc", "name": "RRCSetupRequest", "raw_hex": "1a2b"},
    {"seq": 4, "run_id": "r", "kind": "msg", "src": "gNB#1", "dst": "AMF", "iface": "N2", "proto": "ngap", "name": "<img src=x onerror=alert(1)>", "raw_hex": "00"},
    {"seq": 5, "run_id": "r", "kind": "msg", "src": "AMF", "dst": "AUSF", "iface": "SBI", "proto": "http", "name": "Nausf_UEAuthentication", "raw_hex": "00"},
    {"seq": 6, "run_id": "r", "kind": "msg", "src": "AUSF", "dst": "AMF", "iface": "SBI", "proto": "http", "name": "201 Created", "raw_hex": "00"},
]
app = EmuWebApp(host="127.0.0.100", port=port, mock_events=evs)
app.start()
print(f"http://127.0.0.100:{port}", flush=True)
while True:
    time.sleep(1)
