"""Review 15 - phép đo cho phần sửa của Review 14 (P70..P73).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t02j_probes.py   (~10 s, cần tshark)
"""
import os, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT)
TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")
def out(tag, msg): print(f"[{tag}] {msg}", flush=True)
from emu5g.collector.pcapng import PcapNGWriter

def fields(path, *f, flt=None):
    cmd = [TSHARK, '--enable-heuristic', 'mac_nr_udp', '--enable-heuristic', 'mac_lte_udp', '-r', path, '-T', 'fields']
    for x in f: cmd += ['-e', x]
    if flt: cmd += ['-Y', flt]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf8')
    return [l.split('\t') for l in r.stdout.strip().splitlines() if l.strip()]

d = tempfile.mkdtemp()
# ---------- P70: request rồi response SBI cùng một cặp NF ----------
p = os.path.join(d, 'p70.pcapng'); w = PcapNGWriter(p)
body = b'{"supiOrSuci":"suci-0-001-01-0-0-0-0000000001"}'
req = (b"POST /nausf-auth/v1/ue-authentications HTTP/1.1\r\nHost: ausf\r\nContent-Type: application/json\r\nContent-Length: "
       + str(len(body)).encode() + b"\r\n\r\n" + body)
rbody = b'{"authType":"5G_AKA"}'
resp = (b"HTTP/1.1 201 Created\r\nContent-Type: application/json\r\nContent-Length: " + str(len(rbody)).encode() + b"\r\n\r\n" + rbody)
for i, (s, t, raw) in enumerate([("AMF", "AUSF", req), ("AUSF", "AMF", resp)]):
    w.write_event({"run_id": "r", "ts_sim_ms": i, "src": s, "dst": t, "iface": "SBI", "proto": "http",
                   "name": "Nausf_UEAuthentication_Authenticate", "raw_hex": raw.hex(), "kind": "msg"})
w.close()
f = fields(p, 'frame.number', 'tcp.stream', 'tcp.srcport', 'tcp.dstport', '_ws.col.Info')
warn = fields(p, 'frame.number', '_ws.expert.message', flt='_ws.expert.severity >= 6291456')
out("P70", f"request + response SBI -> {[(x[1], x[2] + '->' + x[3], x[4][:30]) for x in f]}; cảnh báo >= warning: {warn} "
           f"(đúng: cùng tcp.stream, response có srcport 80 và dstport = srcport của request)")

# ---------- P71: bản tin MAC có chữ 'Preamble' trong tên ----------
p = os.path.join(d, 'p71.pcapng'); w = PcapNGWriter(p)
n = w.write_event({"run_id": "r", "ts_sim_ms": 0, "src": "gNB#1", "dst": "UE#1", "iface": "Uu", "proto": "mac-nr",
                   "name": "Msg2 RAR cho Preamble 23", "raw_hex": (bytes([0x57]) + bytes.fromhex("00800a1b2c4601")).hex(), "kind": "msg"})
w.close()
out("P71", f"kind=msg, proto=mac-nr, tên 'Msg2 RAR cho Preamble 23' -> số khung ghi = {n} (đúng: 1; chỉ kind=='phy' mới bỏ)")

# ---------- P72: measure() đọc config ----------
from emu5g.radio import channel as ch
import yaml
cfg = yaml.safe_load(open(os.path.join(ROOT, 'radio_config.yaml'), encoding='utf8'))
m0 = ch.measure("ue1", (600.0, 0.0), cfg=cfg)
cfg['channel']['shadowing']['enabled'] = True
m1 = ch.measure("ue1", (600.0, 0.0), cfg=cfg)
sh = ch.compute_shadowing("ue1", "gnb1", base_seed=cfg['channel']['shadowing']['seed'], los=False)
out("P72", f"x=600: gnb1 rsrp/sinr/rsrq = {m0['gnb1']['rsrp']:.2f}/{m0['gnb1']['sinr']:.2f}/{m0['gnb1']['rsrq']:.2f} (đúng −119.41/−1.82/−14.81); "
           f"enb1 sinr = {m0['enb1']['sinr']:.2f} (đúng: không bị gNB n41 gây nhiễu, = rsrp − N0 15 kHz = {m0['enb1']['rsrp'] - ch.compute_noise_power_re(15, 7):.2f}); "
           f"bật shadowing: Δrsrp gnb1 = {m1['gnb1']['rsrp'] - m0['gnb1']['rsrp']:.4f} (đúng = {sh:.4f})")

# ---------- P73: thuộc tính Air đọc từ config có được dùng không ----------
src = open(os.path.join(ROOT, 'emu5g', 'radio', 'air.py'), encoding='utf8').read()
uses = {a: src.count(a) for a in ('self.noise_figure_db', 'self.load', 'self.shadowing_cfg')}
out("P73", f"số lần xuất hiện trong air.py (1 = chỉ gán, không dùng): {uses}")
