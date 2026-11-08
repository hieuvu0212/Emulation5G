"""Review 20 - kiểm pcapng bằng tshark cho T1.2, T2.1, T2.2a, T2.2c (P143..P146).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t20_tshark.py
Cần cổng 127.0.0.8:80 và 127.0.0.9:80 rảnh.
"""
import os, sys, logging, asyncio, subprocess, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'review')); from _fakeair import FakeAir  # Review 24: air_client bắt buộc
logging.disable(logging.CRITICAL)
from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.trace import make_trace_event
from emu5g.common.simclock import LocalClock
from emu5g.nas.fgmm import build_registration_request, build_authentication_request
from emu5g.ngap.codec import encode_initial_ue_message, encode_ng_setup_request, encode_downlink_nas_transport
from emu5g.ue.rrc_conn import UeRrcConnController
from emu5g.rrc import nr_rrc_ccch as cc
from emu5g.amf.auth import AmfAuthController
from emu5g.amf.ue_ctx import AmfUeContext
from emu5g.ausf.ue_auth import AusfServer
from emu5g.udm.ueau import UdmServer
TSHARK = r"D:\Tools\Wireshark\tshark.exe"
HF = ["--enable-heuristic", "mac_nr_udp"]
d = tempfile.mkdtemp()


def ts(pc, fields, flt=None, extra=()):
    cmd = [TSHARK, *HF, *extra, "-r", pc, "-T", "fields", *sum((["-e", f] for f in fields), [])]
    if flt:
        cmd += ["-Y", flt]
    return subprocess.run(cmd, capture_output=True, text=True).stdout.strip().splitlines()


def ev(name, proto, raw, l4=None, **kw):
    return make_trace_event(run_id="r20", ts_sim_ms=0, src="gNB#1", dst="AMF", iface="N2", proto=proto, name=name, kind="msg",
                            raw_hex=raw.hex(), plain_hex=raw.hex(), l4=l4, **kw)


# P143: NGAP qua collector
L4 = {"proto": "sctp", "src": "127.0.0.2:40000", "dst": "127.0.0.5:38412", "ppid": 60}
nas = build_registration_request(mcc="001", mnc="01", msin="0000000001")
pc = os.path.join(d, "ngap.pcapng"); w = PcapNGWriter(pc)
w.write_event(ev("NGSetupRequest", "ngap", encode_ng_setup_request(gnb_id=1, mcc="001", mnc="01", tac=b"\x00\x00\x01", default_paging_drx="v128"), L4))
w.write_event(ev("InitialUEMessage", "ngap", encode_initial_ue_message(ran_ue_ngap_id=7, nas_pdu=nas, cell_identity=0x123456789), L4))
w.write_event(ev("DownlinkNASTransport", "ngap", encode_downlink_nas_transport(amf_ue_ngap_id=(1 << 40) - 1, ran_ue_ngap_id=7, nas_pdu=build_authentication_request(ngksi=0, rand=bytes(16), autn=bytes(16), abba=b"\x00\x00")),
                 {"proto": "sctp", "src": "127.0.0.5:38412", "dst": "127.0.0.2:40000", "ppid": 60}))
w.close()
rows = ts(pc, ["frame.number", "sctp.data_payload_proto_id", "sctp.checksum.status", "ngap.procedureCode", "ngap.RAN_UE_NGAP_ID", "ngap.AMF_UE_NGAP_ID",
               "ngap.NRCellIdentity", "nas-5gs.mm.suci.msin", "_ws.malformed", "_ws.expert.severity"], extra=("-o", "sctp.checksum:CRC-32C"))
print(f"[P143] tshark NGAP (frame, ppid, crc, procCode, RAN id, AMF id, nRCellIdentity, msin, malformed, expert): {rows} "
      f"(đúng: ppid 60, CRC đúng, 21/15/4, RAN 7, AMF 1099511627775, cell 0x123456789, msin 0000000001, 0 malformed)")

# P144: RRCSetupComplete qua collector
clock = LocalClock(); clock.on_tick(0); evs = []
ue = UeRrcConnController(air_client=FakeAir(), ue_id="UE#144", clock=clock, pci=1, seed=5, trace_callback=evs.append)
ue.start_connection(); ue.handle_incoming_message({"msg_type": "RAR_MSG2", "pci": 1, "tc_rnti": 70, "bi": 0})
ue.handle_incoming_message({"msg_type": "MSG4_RRC_SETUP", "tc_rnti": 70, "raw_hex": cc.encode_rrc_setup(tx_id=2, srb_id=1, cell_group_id=0).hex(),
                            "mac_ce": {"raw_hex": cc.build_contention_resolution_ce(ue.msg3_bytes).hex()}})
pc = os.path.join(d, "rrc.pcapng"); w = PcapNGWriter(pc)
for e in evs:
    if e.get("kind") == "msg":
        w.write_event(e)
w.close()
rows = ts(pc, ["frame.number", "frame.protocols", "_ws.col.Info", "nr-rrc.rrc_TransactionIdentifier", "nr-rrc.selectedPLMN_Identity", "_ws.malformed"])
print(f"[P144] tshark luồng UE (frame, protocols, info, tx, selectedPLMN, malformed): {rows} "
      f"(đúng: RRCSetupComplete tx 2, selectedPLMN 1, 0 malformed; Registration request chỉ xuất hiện trong RRCSetupComplete, không thành khung riêng 'iface N1' vì UE chưa gửi nó trên N1)")


# P145: HTTP SBI một lần 5G-AKA qua collector
async def aka():
    tr = []
    udm = UdmServer(trace_callback=tr.append); ausf = AusfServer(udm_url="http://127.0.0.9:80", trace_callback=tr.append)
    await udm.start(); await ausf.start()
    try:
        clock = LocalClock(); clock.on_tick(0)
        a = AmfAuthController(clock=clock, ausf_url="http://127.0.0.8:80", trace_callback=tr.append)
        await a.initiate_aka(AmfUeContext(amf_ue_ngap_id=1, ran_ue_ngap_id=1, supi="imsi-001010000000001"), lambda b: None)
    finally:
        await ausf.stop(); await udm.stop()
    return tr
tr = asyncio.run(aka())
pc = os.path.join(d, "sbi.pcapng"); w = PcapNGWriter(pc)
for e in tr:
    if e.get("kind") == "msg":
        w.write_event(e)
w.close()
rows = ts(pc, ["frame.number", "ip.src", "tcp.srcport", "ip.dst", "tcp.dstport", "tcp.stream", "_ws.col.Info", "frame.time_relative"])
print(f"[P145] tshark SBI (frame, ip.src, sport, ip.dst, dport, stream, info, time): {rows} "
      f"(đúng: AMF->AUSF và AUSF->UDM dùng cổng nguồn tạm của client, response trả về đúng cổng đó và cùng tcp.stream; thời gian theo giờ ảo, đúng thứ tự: "
      f"POST AUSF trước POST UDM, 200 UDM trước 201 AUSF)")
print(f"[P145b] thứ tự sự kiện trace: {[(e['name'], e['src'], e['ts_sim_ms']) for e in tr if e.get('kind') == 'msg']}")
