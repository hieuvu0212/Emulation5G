"""Review 38 - đo T3.1 PFCP (P223..P230).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t38_probes.py
Dùng IP riêng (SMF 127.0.0.44, UPF 127.0.0.77, kẻ lạ 127.0.0.99) nên chạy song song với pytest được.
"""
import asyncio, os, socket, struct, subprocess, sys, tempfile, time, logging
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); os.chdir(ROOT)
logging.disable(logging.CRITICAL)
from emu5g.smf.n4 import SmfN4Client
from emu5g.upf.n4 import UpfN4Server
from emu5g.pfcp.codec import decode_pfcp, get_header_info, get_ies, unix_to_ntp

SMF_IP, UPF_IP, EVIL_IP = "127.0.0.44", "127.0.0.77", "127.0.0.99"
TS = r"D:\Tools\Wireshark\tshark.exe"


def tlvs(b, off):
    out = []
    while off + 4 <= len(b):
        t, l = struct.unpack(">HH", b[off:off + 4]); out.append((t, b[off + 4:off + 4 + l])); off += 4 + l
    return out


def rebuild(hdr16, ies, seq=None):
    body = b"".join(struct.pack(">HH", t, len(v)) + v for t, v in ies)
    h = bytearray(hdr16)
    struct.pack_into(">H", h, 2, len(h) - 4 + len(body))
    if seq is not None:
        h[12:15] = seq.to_bytes(3, "big")
    return bytes(h) + body


def cause_of(b):
    m, e = decode_pfcp(b)
    if e:
        return f"lỗi giải mã {e}"
    hd = get_header_info(m)
    c = [i["data"] for i in get_ies(m) if i["type"] == 19]
    cv = None
    if c:
        try:
            cv = c[0]["Val"].get_val()
        except Exception:
            cv = c[0].get_val()
    return f"type {hd['msg_type']}, SEID {hd.get('seid')}, cause {cv}"


async def ask(raw, src_ip, wait=0.5):
    loop = asyncio.get_running_loop()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind((src_ip, 0)); s.setblocking(False)
    s.sendto(raw, (UPF_IP, 8805))
    try:
        data = await asyncio.wait_for(loop.sock_recv(s, 4096), wait)
    except asyncio.TimeoutError:
        data = None
    s.close()
    return data


async def main():
    upf = UpfN4Server(ip=UPF_IP, port=8805); await upf.start()
    sent = []
    smf1 = SmfN4Client(smf_ip=SMF_IP, smf_port=8805, upf_ip=UPF_IP, upf_port=8805, t1_ms=300, n1=1, real_timeout_s=2.0)
    o_send = smf1._send
    smf1._send = lambda data, name: (sent.append((name, data)), o_send(data, name))[1]
    await smf1.start()
    ok = await smf1.setup_association()
    s1 = await smf1.establish_session(ue_ip="10.45.0.2")
    est_req = [d for n, d in sent if "Establishment" in n][0]

    # P229: Recovery Time Stamp là NTP
    now_ntp = unix_to_ntp(time.time())
    print(f"[P229] assoc={ok}; UPF RTS={upf.recovery_time_stamp}, NTP bây giờ={now_ntp}, lệch {now_ntp - upf.recovery_time_stamp} s "
          "(đúng: lệch vài giây, giá trị > 2208988800)")

    # P228: tshark giải Session Establishment Request/Response
    resp_b = None
    tmp = tempfile.mkdtemp(); pc = os.path.join(tmp, "p228.pcap")
    def pkt(b, src, dst):
        ip_len = 20 + 8 + len(b)
        iph = struct.pack(">BBHHHBBH4s4s", 0x45, 0, ip_len, 0, 0, 64, 17, 0, socket.inet_aton(src), socket.inet_aton(dst))
        return iph + struct.pack(">HHHH", 8805, 8805, 8 + len(b), 0) + b
    with open(pc, "wb") as f:
        f.write(struct.pack("<IHHiIII", 0xa1b2c3d4, 2, 4, 0, 0, 65535, 101))
        for p in (pkt(est_req, SMF_IP, UPF_IP),):
            f.write(struct.pack("<IIII", 0, 0, len(p), len(p)) + p)
    v = subprocess.run([TS, "-r", pc, "-V"], capture_output=True, text=True, encoding="utf8").stdout
    open(os.path.join(ROOT, "review", "out", "r38_p228_tshark.txt"), "w", encoding="utf8").write(v)
    cnt = {k: v.count(k) for k in ("Create PDR : ", "Create FAR : ", "Create QER : ")}
    flags = {k: (k in v) for k in ("BUFF (Buffer): True", "CH (CHOOSE): True", "Precedence", "Outer Header Removal", "Gate Status", "QFI")}
    mal = subprocess.run([TS, "-r", pc, "-Y", "_ws.malformed || _ws.expert.severity >= warning"], capture_output=True, text=True, encoding="utf8").stdout
    seid0 = est_req[4:12]
    print(f"[P228] Request: {cnt}, {flags}, SEID header {seid0.hex()}, malformed/warning {len(mal.splitlines())} "
          "(đúng: 2/2/1, đủ cờ, SEID 0)")

    hdr16 = est_req[:16]; ies = tlvs(est_req, 16)

    # P224: kẻ lạ 127.0.0.99 gửi lại Request hợp lệ (Node ID của SMF) với seq mới
    r = await ask(rebuild(hdr16, ies, seq=0x7000), EVIL_IP)
    print(f"[P224] từ {EVIL_IP} (không association), Node ID IE = {SMF_IP}: -> {cause_of(r) if r else 'không trả lời'}; "
          f"UPF có {len(upf.sessions)} phiên (đúng: cause 72 hoặc bỏ; nguồn gói không phải peer đã association)")

    # P225: thiếu CP F-SEID; Create PDR thiếu PDR ID; 17 PDR
    r = await ask(rebuild(hdr16, [x for x in ies if x[0] != 57], seq=0x7001), SMF_IP)
    print(f"[P225] thiếu CP F-SEID -> {cause_of(r) if r else 'không trả lời'} (đúng: cause 66 Mandatory IE missing, TS 29.244 §7.2.3.3)")
    pdr1 = [x for x in ies if x[0] == 1][0][1]
    pdr_no_id = b"".join(struct.pack(">HH", t, len(vv)) + vv for t, vv in tlvs(pdr1, 0) if t != 56)
    bad = [(t, pdr_no_id if t == 1 and vv == pdr1 else vv) for t, vv in ies]
    n0 = len(upf.sessions)
    r = await ask(rebuild(hdr16, bad, seq=0x7002), SMF_IP)
    print(f"[P225] Create PDR thiếu PDR ID -> {cause_of(r) if r else 'không trả lời'}; phiên {n0}->{len(upf.sessions)} (đúng: cause 66, có trả lời)")
    many = []
    for i in range(17):
        sub = [(t, (100 + i).to_bytes(2, "big") if t == 56 else vv) for t, vv in tlvs(pdr1, 0)]
        many.append((1, b"".join(struct.pack(">HH", t, len(vv)) + vv for t, vv in sub)))
    r = await ask(rebuild(hdr16, [x for x in ies if x[0] != 1] + many, seq=0x7003), SMF_IP)
    print(f"[P225] 17 Create PDR -> {cause_of(r) if r else 'không trả lời'} (đúng: từ chối với cause 73/75 + Offending IE, không phải 72)")

    # P226: Session Modification Request (52) với SEID lạ
    mod = bytearray(rebuild(hdr16, [x for x in ies if x[0] == 60], seq=0x7004)); mod[1] = 52; mod[4:12] = (0xDEAD).to_bytes(8, "big")
    r = await ask(bytes(mod), SMF_IP)
    print(f"[P226] Modification Request SEID lạ -> {cause_of(r) if r else 'không trả lời'} (đúng: type 53 Modification Response, cause 65)")

    # P227: độ dài header lệch độ dài thật (thêm 8 byte rác cuối)
    r = await ask(rebuild(hdr16, ies, seq=0x7005) + b"\x00" * 8, SMF_IP)
    print(f"[P227] thêm 8 byte sau bản tin (độ dài header lệch) -> {cause_of(r) if r else 'không trả lời'} (đúng: bỏ hoặc từ chối, không tạo phiên)")

    # P223: SMF khởi động lại (seq đếm lại từ 1) -> UPF có trả response cũ trong bộ đệm?
    up1 = s1.get("up_seid"); await smf1.stop(); await asyncio.sleep(0.3)
    n_before = len(upf.sessions)
    smf2 = SmfN4Client(smf_ip=SMF_IP, smf_port=8805, upf_ip=UPF_IP, upf_port=8805, t1_ms=300, n1=1, real_timeout_s=2.0)
    await smf2.start(); await smf2.setup_association()
    s2 = await smf2.establish_session(ue_ip="10.45.0.3")
    ue_ips = sorted({p.pdi.ue_ip for ss in upf.sessions.values() for p in ss.pdrs.values()} if upf.sessions and hasattr(next(iter(upf.sessions.values())).pdrs, "values") else [])
    print(f"[P223] SMF#1 UP SEID {up1}; SMF#2 (khởi động lại, UE 10.45.0.3) nhận UP SEID {s2.get('up_seid')}; "
          f"phiên UPF {n_before}->{len(upf.sessions)}; UE IP trong UPF {ue_ips} "
          "(đúng: SMF#2 có phiên mới chứa 10.45.0.3; TS 29.244 §6.4 trùng lặp chỉ trong cửa sổ truyền lại, Recovery Time Stamp mới = peer khởi động lại)")
    await smf2.stop(); await upf.stop()

asyncio.run(main())
