"""Review 1 - dựng pcapng nhỏ theo cách PLAN.md §2 mô tả rồi để tshark kiểm.

Tạo 4 file trong review/out/:
  r1_ok.pcapng      bản tin dựng đúng trong r1_codec_check.py:
                    RRC/NAS qua Exported PDU (linktype 252), NGAP/S1AP qua Eth+IPv4+SCTP DATA (PPID 60/18),
                    PFCP UDP 8805, GTP-U G-PDU có PDU Session Container (QFI) UDP 2152, LTE RRC qua GSMTAP.
  r1_plan_hex.pcapng  nguyên văn các hex PLAN.md §3 ghi (Test 3..10), đóng gói cùng cách.
  r1_nr_gsmtap.pcapng NR RRC qua GSMTAP như phương án 1 của PLAN §2.2.
  r1_ngap_tcp.pcapng  NGAP thẳng trên TCP 38412 với tiền tố độ dài 4 byte (đúng như runtime PLAN §1.2).

Chạy:  review/.venv/Scripts/python.exe review/r1_pcap.py
"""
import json, os, struct, time
from binascii import unhexlify

HERE = os.path.dirname(os.path.abspath(__file__))
OUTD = os.path.join(HERE, 'out'); os.makedirs(OUTD, exist_ok=True)

# ---------- pcapng ----------
def _blk(t, body):
    body += b'\x00' * (-len(body) % 4)
    L = 12 + len(body)
    return struct.pack('<II', t, L) + body + struct.pack('<I', L)

class PcapNG:
    def __init__(self, path):
        self.f = open(path, 'wb'); self.ifs = {}
        self.f.write(_blk(0x0A0D0D0A, struct.pack('<IHHq', 0x1A2B3C4D, 1, 0, -1)))
    def _if(self, lt):
        if lt not in self.ifs:
            self.ifs[lt] = len(self.ifs)
            self.f.write(_blk(1, struct.pack('<HHI', lt, 0, 65535)))
        return self.ifs[lt]
    def pkt(self, lt, data):
        ts = int(time.time() * 1e6)
        self.f.write(_blk(6, struct.pack('<IIIII', self._if(lt), ts >> 32, ts & 0xffffffff, len(data), len(data)) + data))
    def close(self): self.f.close()

# ---------- Exported PDU (LINKTYPE_WIRESHARK_UPPER_PDU = 252) ----------
def exported_pdu(dissector, payload):
    name = dissector.encode() + b'\x00'
    name += b'\x00' * (-len(name) % 4)
    return struct.pack('>HH', 12, len(name)) + name + struct.pack('>HH', 0, 0) + payload   # tag 12 = DISSECTOR_NAME

# ---------- Eth/IPv4/UDP/SCTP ----------
def _csum(b):
    if len(b) % 2: b += b'\x00'
    s = sum(struct.unpack('>%dH' % (len(b) // 2), b)); s = (s >> 16) + (s & 0xffff); s += s >> 16
    return ~s & 0xffff

def _crc32c(data):
    crc = 0xffffffff
    for x in data:
        crc ^= x
        for _ in range(8):
            crc = (crc >> 1) ^ (0x82F63B78 if crc & 1 else 0)
    return crc ^ 0xffffffff

def ipv4(proto, src, dst, payload):
    hdr = struct.pack('>BBHHHBBH4s4s', 0x45, 0, 20 + len(payload), 0, 0x4000, 64, proto, 0, bytes(src), bytes(dst))
    hdr = hdr[:10] + struct.pack('>H', _csum(hdr)) + hdr[12:]
    return b'\x00\x00\x00\x00\x00\x02' + b'\x00\x00\x00\x00\x00\x01' + b'\x08\x00' + hdr + payload

def udp(src, dst, sport, dport, payload):
    return ipv4(17, src, dst, struct.pack('>HHHH', sport, dport, 8 + len(payload), 0) + payload)

_tsn = [1]
def sctp(src, dst, sport, dport, ppid, payload):
    chunk_len = 16 + len(payload)
    chunk = struct.pack('>BBHIHHI', 0, 0x03, chunk_len, _tsn[0], 0, 0, ppid) + payload
    chunk += b'\x00' * (-len(chunk) % 4)
    _tsn[0] += 1
    common = struct.pack('>HHII', sport, dport, 1, 0)
    crc = _crc32c(common + chunk)
    common = common[:8] + struct.pack('<I', crc)          # CRC32c ghi little-endian (RFC 4960 App. B)
    return ipv4(132, src, dst, common + chunk)

def tcp(src, dst, sport, dport, seq, payload):
    hdr = struct.pack('>HHIIBBHHH', sport, dport, seq, 1, 0x50, 0x18, 65535, 0, 0)
    pseudo = bytes(src) + bytes(dst) + struct.pack('>BBH', 0, 6, len(hdr) + len(payload))
    hdr = hdr[:16] + struct.pack('>H', _csum(pseudo + hdr + payload)) + hdr[18:]
    return ipv4(6, src, dst, hdr + payload)

GNB, AMF, UPF, SMF = [127, 0, 0, 2], [127, 0, 0, 5], [127, 0, 0, 7], [127, 0, 0, 4]

# ---------- GSMTAP ----------
def gsmtap(gtype, subtype, payload):
    return udp([127, 0, 0, 1], [127, 0, 0, 1], 4729, 4729,
               struct.pack('>BBBBHbbIBBBB', 2, 4, gtype, 0, 0, 0, 0, 0, subtype, 0, 0, 0) + payload)

# ---------- GTP-U G-PDU + PDU Session Container (TS 29.281 §5.2, TS 38.415 §5.5.2) ----------
def gtpu_gpdu(teid, qfi, ul, inner):
    ext = struct.pack('>BBB', 1, (1 if ul else 0) << 4, qfi & 0x3f) + b'\x00'   # len=1 (4 byte), PDU type, QFI, next=0
    opt = struct.pack('>HBB', 0, 0, 0x85)                                        # seq, N-PDU, next ext = 0x85
    body = opt + ext + inner
    return struct.pack('>BBHI', 0x34, 0xff, len(body), teid) + body

def icmp_echo(src, dst):
    icmp = struct.pack('>BBHHH', 8, 0, 0, 1, 1) + b'emu5g-review'
    icmp = icmp[:2] + struct.pack('>H', _csum(icmp)) + icmp[4:]
    ip = ipv4(1, src, dst, icmp)
    return ip[14:]   # bỏ Ethernet, chỉ còn IP

def pfcp_assoc_setup_req():
    # TS 29.244 §7.4.4.1: Node ID (60) M, Recovery Time Stamp (96) M
    ies = struct.pack('>HHB4s', 60, 5, 0, bytes(SMF)) + struct.pack('>HHI', 96, 4, 0xEB000000)
    return struct.pack('>BBHI', 0x20, 5, 4 + len(ies), 1 << 8) + ies   # S=0: seq(3)+spare(1)

def main():
    msgs = json.load(open(os.path.join(HERE, 'r1_msgs.json')))

    # 1) file "đúng"
    p = PcapNG(os.path.join(OUTD, 'r1_ok.pcapng'))
    for name, m in msgs.items():
        b = unhexlify(m['hex'])
        if m['channel'] == 'ngap':
            p.pkt(1, sctp(GNB, AMF, 38412, 38412, 60, b))
        elif m['channel'] == 's1ap':
            p.pkt(1, sctp(GNB, AMF, 36412, 36412, 18, b))
        else:
            p.pkt(252, exported_pdu(m['channel'], b))
    p.pkt(1, gsmtap(13, 5, unhexlify(msgs['LTE SIB2']['hex'])))           # LTE RRC BCCH-DL-SCH qua GSMTAP
    p.pkt(1, udp(SMF, UPF, 8805, 8805, pfcp_assoc_setup_req()))
    p.pkt(1, udp(GNB, UPF, 2152, 2152, gtpu_gpdu(0x00000001, 1, True, icmp_echo([10, 45, 0, 2], [8, 8, 8, 8]))))
    p.close()

    # 2) nguyên văn hex của PLAN §3
    plan = [
        ('exp', 'nr-rrc.ul.ccch', '12468acf1346'),                      # Test 1 RRCSetupRequest
        ('exp', 'nr-rrc.dl.ccch', '284000100000'),                      # Test 2 RRCSetup
        ('exp', 'nr-rrc.ul.dcch', '1200019f8010404080c0'),              # Test 3 RRCSetupComplete
        ('exp', 'nr-rrc.bcch.bch', '2a0004'),                           # Test 4 MIB
        ('ngap', None, '00150026000003001b00090000f11050000123450052000d00000000010000f110000000080066400140'),  # Test 5
        ('ngap', None, '000f402c00000400550002000100260007067e00410102030079000f4000f110000000001000f110000001005a400118'),  # Test 6
        ('exp', 'nas-5gs', '7e004170000400000000'),                     # Test 7 RegReq
        ('exp', 'nas-5gs', '7e0056070200002111111111111111111111111111111111201022222222222222222222222222222222'),  # Test 8
        ('pfcp', None, '2132004f112233445566778800000000003900090000000000000000000003000e006c000400000000002c00020000003c0005000000000000010017003800020000001d000400000000000200050014000100'),  # Test 9
        ('gtpu', None, '30010000aabbccdd'),                             # Test 10
        ('exp', 'lte-rrc.bcch.bch', '68c010'),                          # Test 11
    ]
    p = PcapNG(os.path.join(OUTD, 'r1_plan_hex.pcapng'))
    for kind, diss, hx in plan:
        b = unhexlify(hx)
        if kind == 'exp': p.pkt(252, exported_pdu(diss, b))
        elif kind == 'ngap': p.pkt(1, sctp(GNB, AMF, 38412, 38412, 60, b))
        elif kind == 'pfcp': p.pkt(1, udp(SMF, UPF, 8805, 8805, b))
        elif kind == 'gtpu': p.pkt(1, udp(GNB, UPF, 2152, 2152, b))
    p.close()

    # 3) NR RRC qua GSMTAP: Wireshark 4.6 không có GSMTAP type cho NR RRC -> thử type 13 (LTE RRC) và 0x18
    p = PcapNG(os.path.join(OUTD, 'r1_nr_gsmtap.pcapng'))
    p.pkt(1, gsmtap(13, 4, unhexlify(msgs['NR MIB']['hex'])))
    p.pkt(1, gsmtap(0x18, 0, unhexlify(msgs['NR MIB']['hex'])))
    p.close()

    # 4) NGAP thẳng trên TCP có tiền tố độ dài 4 byte
    p = PcapNG(os.path.join(OUTD, 'r1_ngap_tcp.pcapng'))
    b = unhexlify(msgs['NGAP InitialUEMessage']['hex'])
    p.pkt(1, tcp(GNB, AMF, 50000, 38412, 1, struct.pack('>I', len(b)) + b))
    p.close()
    print('đã ghi', sorted(os.listdir(OUTD)))

if __name__ == '__main__':
    main()
