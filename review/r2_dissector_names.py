"""Review 2 - tên dissector trong COVERAGE/PLAN có được Wireshark 4.6.9 đăng ký không.
Mỗi tên -> 1 frame Exported PDU (tag 12) với payload 4 byte 0x00. Tên không tồn tại => frame.protocols chỉ là "exported_pdu".
Chạy: review/.venv/Scripts/python.exe review/r2_dissector_names.py
"""
import os, subprocess, sys
sys.path.insert(0, os.path.dirname(__file__))
from r1_pcap import PcapNG, exported_pdu
T = r"D:\Tools\Wireshark\tshark.exe"
names = ["nr-rrc.bcch.bch", "nr-rrc.bcch.dl.sch", "nr-rrc.ul.ccch", "nr-rrc.dl.ccch", "nr-rrc.ul.dcch", "nr-rrc.dl.dcch", "nr-rrc.pcch",
         "lte_rrc.bcch.bch", "lte_rrc.bcch.dl.sch", "lte_rrc.dl.ccch", "lte_rrc.ul.ccch", "lte_rrc.dl.dcch", "lte_rrc.ul.dcch", "lte_rrc.pcch",
         "lte-rrc.bcch.bch", "lte-rrc.bcch.dl.sch", "lte-rrc.dl.ccch", "lte-rrc.ul.ccch", "lte-rrc.dl.dcch", "lte-rrc.ul.dcch", "lte-rrc.pcch",
         "nas-5gs", "nas-eps", "ngap", "s1ap", "xnap", "x2ap", "pfcp", "gtpv2", "gtp", "diameter", "sip", "http", "http:json",
         "mac-nr", "mac-lte", "calc", "exported_pdu:nr-rrc", "exported_pdu:lte_rrc"]
out = os.path.join(os.path.dirname(__file__), "out", "r2_dissector_names.pcapng")
p = PcapNG(out)
for n in names: p.pkt(252, exported_pdu(n, b"\x00\x00\x00\x00"))
p.close()
r = subprocess.run([T, "-r", out, "-T", "fields", "-e", "frame.number", "-e", "frame.protocols"], capture_output=True, text=True).stdout.splitlines()
for n, line in zip(names, r):
    proto = line.split("\t")[1]
    print(f"  {n:24s} -> {proto:40s} {'CÓ' if proto != 'exported_pdu' else 'KHÔNG TỒN TẠI'}")
