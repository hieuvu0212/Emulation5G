"""Review 3 - thử đóng gói MAC-NR / MAC-LTE RAR theo framing UDP heuristic mà PLAN §2.2 chọn.
Chạy: review/.venv/Scripts/python.exe review/r3_mac_framing.py
"""
import os, subprocess, sys
sys.path.insert(0, os.path.dirname(__file__))
from r1_pcap import PcapNG, udp
T = r"D:\Tools\Wireshark\tshark.exe"
out = os.path.join(os.path.dirname(__file__), "out", "r3_mac.pcapng")
# MAC-NR: "mac-nr" | radioType 2=TDD | direction 1=DL | rntiType 2=RA-RNTI | tag 0x02 RNTI(2B) | tag 0x01 payload
rar_nr = bytes([0x57]) + bytes.fromhex("00800a1b2c4601")         # E=0 T=1 RAPID=23 + MAC RAR 7 byte
nr = b"mac-nr" + bytes([2, 1, 2]) + b"\x02" + (0x0010).to_bytes(2, "big") + b"\x01" + rar_nr
# MAC-LTE: "mac-lte" | radioType 1=FDD | direction 1=DL | rntiType 2=RA-RNTI | tag 0x02 RNTI | tag 0x01 payload
rar_lte = bytes([0x40 | 23]) + bytes.fromhex("00a0123446ab")      # E=0 T=1 RAPID=23 + MAC RAR 6 byte
lte = b"mac-lte" + bytes([1, 1, 2]) + b"\x02" + (0x0002).to_bytes(2, "big") + b"\x01" + rar_lte
p = PcapNG(out)
p.pkt(1, udp([127, 0, 0, 2], [127, 0, 0, 11], 40000, 9999, nr))
p.pkt(1, udp([127, 0, 0, 20], [127, 0, 0, 11], 40000, 9999, lte))
p.close()
for label, extra in [("mặc định (không bật heuristic)", []),
                     ("--enable-heuristic mac_nr_udp + mac_lte_udp", ["--enable-heuristic", "mac_nr_udp", "--enable-heuristic", "mac_lte_udp"])]:
    r = subprocess.run([T, "-r", out, *extra, "-T", "fields", "-e", "frame.number", "-e", "frame.protocols", "-e", "_ws.col.Info"],
                       capture_output=True, text=True, encoding="utf8")
    print(f"  {label}:")
    for l in (r.stdout + r.stderr).strip().splitlines(): print("     ", l)
    m = subprocess.run([T, "-r", out, *extra, "-Y", "_ws.malformed || _ws.expert.severity >= 6291456"], capture_output=True, text=True)
    print("      malformed/expert>=warning:", len([x for x in m.stdout.splitlines() if x.strip()]))
