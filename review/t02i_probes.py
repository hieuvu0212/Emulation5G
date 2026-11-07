"""Review 14 - phép đo độc lập cho đợt T0.2c, T0.5, T0.3a (P58..P69).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t02i_probes.py   (~20 s, cần tshark)
Mỗi dòng in giá trị đo được và giá trị đúng theo chuẩn để tự so.
"""
import os, re, socket, struct, subprocess, sys, tempfile, threading, time, json
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT)
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")
def out(tag, msg): print(f"[{tag}] {msg}", flush=True)

# ---------- Cài đặt độc lập của reviewer (TS 33.401 Annex B.1.3 / B.2.3), không dùng code dự án ----------
def aes_ecb(k, b):
    e = Cipher(algorithms.AES(k), modes.ECB()).encryptor(); return e.update(b) + e.finalize()

def my_eia2(key, count, bearer, direction, msg, nbits):
    # M = COUNT||BEARER||DIRECTION||0^26||MESSAGE, độ dài 64+nbits bit; CMAC NIST SP 800-38B làm trên số nguyên
    m = (count << 32 | bearer << 27 | direction << 26)
    mint = int.from_bytes(msg, 'big') >> (len(msg) * 8 - nbits) if nbits else 0
    m = (m << nbits) | mint
    tot = 64 + nbits
    L = int.from_bytes(aes_ecb(key, bytes(16)), 'big'); M128 = (1 << 128) - 1
    k1 = ((L << 1) & M128) ^ (0x87 if L >> 127 else 0)
    k2 = ((k1 << 1) & M128) ^ (0x87 if k1 >> 127 else 0)
    n = max(1, -(-tot // 128))
    if tot and tot % 128 == 0:
        bits = m; last_key = k1
    else:
        pad = n * 128 - tot
        bits = ((m << 1) | 1) << (pad - 1); last_key = k2
    blocks = [(bits >> (128 * (n - 1 - i))) & M128 for i in range(n)]
    blocks[-1] ^= last_key
    c = 0
    for b in blocks:
        c = int.from_bytes(aes_ecb(key, (c ^ b).to_bytes(16, 'big')), 'big')
    return (c >> 96).to_bytes(4, 'big')

def my_eea2(key, count, bearer, direction, data, nbits):
    t = (count << 96 | bearer << 91 | direction << 90)
    nbytes = (nbits + 7) // 8
    ks = b""; i = 0
    while len(ks) < nbytes:
        ks += aes_ecb(key, ((t & ~((1 << 64) - 1)) | ((t + i) & ((1 << 64) - 1))).to_bytes(16, 'big')); i += 1
    o = bytearray(a ^ b for a, b in zip(data[:nbytes], ks))
    if nbits % 8: o[-1] &= (0xFF << (8 - nbits % 8)) & 0xFF
    return bytes(o)

# ---------- P58: tính lại 14 test vector bằng cài đặt độc lập, so với giá trị chép trong test ----------
src = open(os.path.join(ROOT, 'tests', 'test_t0_2c_pdcp.py'), encoding='utf8').read()
def H(s): return bytes.fromhex("".join(re.findall(r'"([0-9a-fA-F]*)"', s)))
ok = tot = 0; bad = []
for fn, body in re.findall(r'def (test_ts33401_e[ei]a2_testset_\d)\(\):(.*?)(?=\ndef |\Z)', src, re.S):
    g = lambda k: re.search(k + r'\s*=\s*(.*?)\n\s*\n|' + k + r'\s*=\s*(.*?)\n', body, re.S)
    key = bytes.fromhex(re.search(r'key = bytes.fromhex\("(\w+)"\)', body).group(1))
    count = int(re.search(r'count = (0x\w+)', body).group(1), 16)
    bearer = int(re.search(r'bearer = (0x\w+)', body).group(1), 16)
    direction = int(re.search(r'direction = (\d)', body).group(1))
    length = int(re.search(r'length = (\d+)', body).group(1))
    if 'eea2' in fn:
        pt = H(re.search(r'plaintext = bytes.fromhex\((.*?)\)\n', body, re.S).group(1))
        exp = H(re.search(r'expected_ct = bytes.fromhex\((.*?)\)\n', body, re.S).group(1))
        got = my_eea2(key, count, bearer, direction, pt, length)
    else:
        msg = H(re.search(r'message = bytes.fromhex\((.*?)\)\n', body, re.S).group(1))
        exp = H(re.search(r'expected_mac = bytes.fromhex\((.*?)\)\n', body, re.S).group(1))
        got = my_eia2(key, count, bearer, direction, msg, length)
    tot += 1; ok += got == exp
    if got != exp: bad.append(fn)
out("P58", f"cài đặt độc lập của reviewer khớp {ok}/{tot} giá trị chép trong test (đúng phải là 14/14) {bad}")

# ---------- P59..P63: PDCP ----------
from emu5g.protocols.pdcp import PdcpEntity, PdcpIntegrityError, PdcpDuplicateError, PdcpError
kint = bytes(range(16)); kenc = bytes(range(16, 32)); sdu = b"RRC-UL-DCCH-payload"
tx = PdcpEntity(rb_id=1, entity_side="ue"); tx.set_security(kint, kenc, True, True)
pdu = tx.send(sdu)
hdr = struct.pack(">H", 0)                                   # TS 38.323 §6.2.2.1: R R R R + SN 12 bit
mac = my_eia2(kint, 0, 0, 0, hdr + sdu, (len(hdr) + len(sdu)) * 8)   # §5.9: integrity trên header + data
ref = hdr + my_eea2(kenc, 0, 0, 0, sdu + mac, (len(sdu) + 4) * 8)    # §5.8: ciphering data + MAC-I
out("P59", f"PDU SRB1 COUNT 0 UL của dự án == PDU reviewer tự dựng theo §5.8/§5.9/§6.2.2.1: {pdu == ref}")

tx0 = PdcpEntity(rb_id=1, entity_side="ue")
out("P60", f"SRB chưa bật bảo vệ: 4 byte cuối PDU = {tx0.send(b'abc')[-4:].hex()} (đúng phải là 00000000, §6.3.4)")

rx = PdcpEntity(rb_id=1, entity_side="gnb"); rx.set_security(kint, kenc, True, True)
forged = struct.pack(">H", 1000) + os.urandom(len(sdu) + 4)
try: rx.receive(forged); r1 = "nhận"
except PdcpError as e: r1 = type(e).__name__
try: r2 = rx.receive(pdu) == sdu
except PdcpError as e: r2 = type(e).__name__
out("P61", f"PDU giả SN 1000 -> {r1}; sau đó PDU thật SN 0 -> {r2} (đúng phải là PdcpIntegrityError rồi True)")

tx2 = PdcpEntity(rb_id=1, entity_side="ue"); tx2.tx_hfn = 0xFFFFF; tx2.tx_sn = 4094
res = []
for _ in range(2):
    try: tx2.send(b"x"); res.append("gửi")
    except Exception as e: res.append(type(e).__name__)
out("P62", f"COUNT 2^32-2 rồi 2^32-1 -> {res} (đúng phải là ['gửi', 'RuntimeError'])")

drb_rx = PdcpEntity(rb_id=3, entity_side="gnb")
try: v = drb_rx.receive(struct.pack(">H", 0x0005) + b"ctrl"); r = f"trả SDU {v!r}"
except PdcpError as e: r = type(e).__name__
out("P63", f"DRB nhận PDU D/C=0 (Control PDU, §6.3.7) -> {r} (đúng: không coi là Data PDU)")

# ---------- P64: T0.5 ----------
from emu5g.radio import channel as ch
try: v = ch.compute_rsrp(float('nan')); r = f"trả {v}"
except Exception as e: r = type(e).__name__
try: v2 = ch.compute_rsrp(float('inf')); r2 = f"trả {v2}"
except Exception as e: r2 = type(e).__name__
cfg_keys = subprocess.run(['git', 'grep', '-n', '-e', 'noise_figure_db', '-e', "shadowing", '--', 'emu5g'], cwd=ROOT, capture_output=True, text=True).stdout.count('\n')
out("P64", f"compute_rsrp(NaN) -> {r}; compute_rsrp(inf) -> {r2} (đúng: ValueError); số dòng code emu5g đọc noise_figure_db/shadowing ngoài định nghĩa hàm: "
           f"{len([l for l in subprocess.run(['git','grep','-n','-e','noise_figure_db','-e','shadowing','--','emu5g'],cwd=ROOT,capture_output=True,text=True).stdout.splitlines() if 'channel.py' not in l])}")

# ---------- P65..P66: pcapng qua tshark ----------
from emu5g.collector.pcapng import PcapNGWriter
def tshark_fields(path):
    r = subprocess.run([TSHARK, '--enable-heuristic', 'mac_nr_udp', '--enable-heuristic', 'mac_lte_udp', '-r', path,
                        '-T', 'fields', '-e', 'frame.number', '-e', 'frame.protocols', '-e', '_ws.col.Info'],
                       capture_output=True, text=True, encoding='utf8')
    return [l.split('\t') for l in r.stdout.strip().splitlines()]
d = tempfile.mkdtemp()
p = os.path.join(d, 'p65.pcapng'); w = PcapNGWriter(p)
# Diameter Gx RAR (COVERAGE dòng 256): header Diameter tối thiểu, cmd 258 Re-Auth, flags R
dia = struct.pack(">I", (1 << 24) | 20) + struct.pack(">I", (0x80 << 24) | 258) + struct.pack(">III", 16777238, 1, 1)
w.write_event({"run_id": "r", "ts_sim_ms": 1, "src": "PCF", "dst": "PGW", "iface": "Gx", "proto": "diameter",
               "name": "Diameter Gx Re-Auth-Request (RAR)", "raw_hex": dia.hex(), "kind": "msg"})
w.close()
f = tshark_fields(p)
out("P65", f"sự kiện proto=diameter tên chứa 'RAR' -> frame.protocols = {f[0][1] if f else None} (đúng: ...:tcp:diameter)")

p = os.path.join(d, 'p66.pcapng'); w = PcapNGWriter(p)
for i in range(2):
    body = json.dumps({"i": i}).encode()
    req = b"POST /nausf-auth/v1/ue-authentications HTTP/1.1\r\nHost: ausf\r\nContent-Type: application/json\r\nContent-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body
    w.write_event({"run_id": "r", "ts_sim_ms": 1 + i, "src": "AMF", "dst": "AUSF", "iface": "SBI", "proto": "http",
                   "name": "Nausf_UEAuthentication_Authenticate Request", "raw_hex": req.hex(), "kind": "msg"})
w.close()
f = tshark_fields(p)
out("P66", f"2 bản tin SBI liên tiếp -> {[(x[0], x[1].split(':')[-1], x[2][:40]) for x in f]} (đúng: cả 2 khung đều là http)")

# ---------- P67: seq ghi theo thứ tự ----------
from emu5g.collector.collector import CollectorServer
port = 19000 + os.getpid() % 500
p = os.path.join(d, 'p67.pcapng')
srv = CollectorServer(host="127.0.0.100", port=port, pcapng_path=p); srv.start()
def nf(k):
    s = socket.create_connection(("127.0.0.100", port))
    for j in range(400):
        ev = {"run_id": "r", "ts_sim_ms": k * 100000 + j, "src": "AMF", "dst": "SMF", "iface": "N4", "proto": "pfcp",
              "name": "x", "raw_hex": "2005000c0000000100003c0005000a000001", "kind": "msg"}
        s.sendall((json.dumps(ev) + "\n").encode())
    time.sleep(0.5); s.close()
ths = [threading.Thread(target=nf, args=(k,)) for k in range(8)]
[t.start() for t in ths]; [t.join() for t in ths]
time.sleep(1.0)
seqs = [e["seq"] for e in srv.get_events()]
srv.stop()
inv = sum(1 for a, b in zip(seqs, seqs[1:]) if b < a)
out("P67", f"8 NF x 400 sự kiện: nhận {len(seqs)}, số chỗ seq bị đảo thứ tự trong danh sách ghi = {inv} (đúng phải là 3200 và 0)")

# ---------- P68: IP của tên NF chưa có trong bảng có tái lập được không ----------
code = "from emu5g.collector.pcapng import resolve_ip; print(resolve_ip('NRF'), resolve_ip('UDR'))"
ips = set()
for seed in ("1", "2", "3"):
    ips.add(subprocess.run([sys.executable, '-c', code], cwd=ROOT, capture_output=True, text=True,
                           env=dict(os.environ, PYTHONHASHSEED=seed)).stdout.strip())
out("P68", f"resolve_ip('NRF'),('UDR') với PYTHONHASHSEED 1/2/3 -> {sorted(ips)} (đúng: 1 giá trị duy nhất)")

# ---------- P69: TraceClient mất sự kiện khi collector chết ----------
from emu5g.collector.collector import TraceClient
port2 = port + 1
srv = CollectorServer(host="127.0.0.100", port=port2); srv.start()
tc = TraceClient(host="127.0.0.100", port=port2); tc.start()
ev = lambda j: {"run_id": "r", "ts_sim_ms": j, "src": "AMF", "dst": "SMF", "iface": "N4", "proto": "pfcp",
                "name": f"e{j}", "raw_hex": "00", "kind": "msg"}
for j in range(5): tc.emit(ev(j))
time.sleep(0.5); srv.stop(); time.sleep(0.3)
for j in range(5, 10): tc.emit(ev(j))
time.sleep(0.5)
srv2 = CollectorServer(host="127.0.0.100", port=port2); srv2.start()
time.sleep(2.0)
for j in range(10, 15): tc.emit(ev(j))
time.sleep(1.0)
got = [e["name"] for e in srv.get_events()] + [e["name"] for e in srv2.get_events()]
tc.close(); srv2.stop()
out("P69", f"15 sự kiện, collector tắt sau e4 rồi bật lại -> collector nhận {len(got)}: thiếu {[f'e{j}' for j in range(15) if f'e{j}' not in got]}")
