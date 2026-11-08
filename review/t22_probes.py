"""Review 22 - đo T1.1 lần 5 và phần sửa Review 21 (P151..P158).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t22_probes.py
Không chạy song song với pytest (cổng 38412/80).
"""
import os, sys, ast, logging, asyncio, socket, threading, time, warnings
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'review')); from _fakeair import FakeAir  # Review 24: air_client bắt buộc
logging.disable(logging.CRITICAL)
from emu5g.common.simclock import LocalClock
from emu5g.radio import air
from emu5g.radio.air import AirProcess, AirClient
from emu5g.ue.idle import UeIdleController
from emu5g.ue.rrc_conn import UeRrcConnController
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.gnb.broadcast import GnbBroadcaster


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait(cond, t=3.0):
    end = time.time() + t
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


# P151: không có AirProcess -> luồng RRC còn tới RRC_CONNECTED bằng send_callback không
clock = LocalClock(); clock.on_tick(0)
u = UeIdleController(ue_id="u151", clock=clock, position=(50.0, 0.0))
GnbBroadcaster(cell_id="gnb1", clock=clock, broadcast_callback=u.handle_broadcast_message, q_rxlevmin_field=-60).start()
for t in range(0, 200, 10):
    clock.on_tick(t)
g = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1)
seen = []
def tx(m):
    seen.append(m.get("msg_type"))
    if m.get("msg_type") == "PRACH_MSG1":
        u.rrc_conn.handle_incoming_message(g._handle_msg1(m))
    elif m.get("msg_type") == "MSG3_RRC_SETUP_REQ":
        r = g.handle_msg3(m)
        if r:
            u.rrc_conn.handle_incoming_message(r)
# Review 24: không có Air thì đo xem start_rrc_setup có raise không (gọi cả kiểu cũ send_callback=tx)
try:
    r = u.start_rrc_setup(send_callback=tx); p151 = f"{r.state}; bản tin qua send_callback: {seen}"
except Exception as e:
    p151 = f"raise {type(e).__name__}; bản tin qua send_callback: {seen}"
print(f"[P151] không có AirProcess: start_rrc_setup(send_callback=tx) -> {p151} "
      f"(đúng: raise, không bản tin nào đi; Review 21 §4.2 Cách code 1 'nhận air_client đã connect', Cách code 4 'bỏ send_callback trong AirClient.send')")

# P152: AirClient chưa connect, có send_callback -> send() đi đâu
ac = AirClient(entity_id="x", entity_type="ue", air_port=free_port(), pci=1)
got = []
ac.send_callback = got.append
try:
    ac.send({"msg_type": "PRACH_MSG1"})
except ConnectionError:
    pass  # Review 24: send khi chưa connect raise ConnectionError (P163); điều P152 đo là callback không nhận gì
print(f"[P152] AirClient.sock=None, có send_callback -> send() giao cho callback: {len(got)} bản tin (đúng: 0; Air là đường duy nhất)")

# P153: chuỗi bị tách để né P147 và hàm gNB phải xóa
src = open(os.path.join("emu5g", "ue", "rrc_conn.py"), encoding="utf8").read()
splits = []
for n in ast.walk(ast.parse(src)):
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add) and isinstance(n.left, ast.Constant) and isinstance(n.right, ast.Constant) \
            and isinstance(n.left.value, str) and isinstance(n.right.value, str):
        splits.append((n.lineno, n.left.value + n.right.value))
print(f"[P153] emu5g/ue/rrc_conn.py nối hai hằng chuỗi: {splits}; GnbRrcConnController.handle_msg1 còn: {hasattr(GnbRrcConnController, 'handle_msg1')} "
      f"(đúng: [] và False; Review 21 §4.2 Cách code 2, 5)")


# P154: hai UE cùng preamble cùng slot qua AirProcess thật, ở t=0 và ở t=500
def p154(t0):
    clock = LocalClock(); clock.on_tick(t0)
    port = free_port()
    ap = AirProcess(host="127.0.0.1", port=port, clock=clock); ap.start()
    clients = []
    try:
        ga = AirClient(entity_id="gnb1", entity_type="gnb", air_port=port, pci=1, local_clock=clock, position=(0.0, 0.0))
        ga.connect(); clients.append(ga)
        gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=ga)
        rar_seen = []
        # Review 23: đếm Msg1 ở cửa AirClient của gNB, không dựa vào hàm handle_msg1 (Review 22 yêu cầu bỏ hàm này)
        orig = ga.on_message_callback
        ga.on_message_callback = lambda m: (rar_seen.append(m.get("preamble_index")) if m.get("msg_type") == "PRACH_MSG1" else None, orig(m))[1]
        ues = []
        for i in (1, 2):
            ua = AirClient(entity_id=f"ue_{i}", entity_type="ue", air_port=port, pci=1, local_clock=clock, position=(50.0, 0.0))
            ua.connect(); clients.append(ua)
            ues.append(UeRrcConnController(ue_id=str(i), clock=clock, pci=1, seed=100 + i, air_client=ua))
        time.sleep(0.2)
        for ue in ues:
            ue.start_connection(preamble_index=23, slot=0)
        wait(lambda: all(ue.state != "WAIT_RAR" for ue in ues), 1.0)
        mid = [(ue.state, ue.rach_controller.tc_rnti) for ue in ues]
        for t in range(t0 + 10, t0 + 4000, 10):
            clock.on_tick(t)
            time.sleep(0.002)
            if all(ue.state == "RRC_CONNECTED" for ue in ues):
                break
        wait(lambda: all(ue.state == "RRC_CONNECTED" for ue in ues), 1.0)
        return mid, [(ue.state, ue.c_rnti, ue.had_contention_failure, ue.rach_controller.retransmissions) for ue in ues], len(rar_seen)
    finally:
        for c in clients:
            try:
                c.close()
            except Exception:
                pass
        ap.stop()

for t0 in (0, 500):
    mid, end, n1 = p154(t0)
    print(f"[P154] t0={t0}: hai UE preamble 23 slot cùng lúc qua AirProcess; sau Msg2 (state, TC-RNTI)={mid}; số Msg1 gNB nhận={n1}; "
          f"cuối (state, C-RNTI, thua tranh chấp, số lần phát lại)={end} "
          f"(đúng: cùng TC-RNTI sau Msg2; một UE thắng, UE kia thua, backoff theo BI rồi cả hai RRC_CONNECTED; Review 21 §4.2 Cách test)")


# P155: T3560 đủ vòng đời qua AMF thật (0, 6, 12, 18, 24 s rồi bỏ), tick từ luồng khác
async def p155():
    from emu5g.amf.n2 import AmfN2Server
    from emu5g.gnb.n2 import GnbN2Client
    from emu5g.ausf.ue_auth import AusfServer
    from emu5g.udm.ueau import UdmServer
    from emu5g.nas.fgmm import build_registration_request
    clock = LocalClock(); clock.on_tick(0)
    udm = UdmServer(); ausf = AusfServer(udm_url="http://127.0.0.9:80")
    amf = AmfN2Server(clock=clock)
    await udm.start(); await ausf.start(); await amf.start()
    dl = []
    g = GnbN2Client(clock=clock, dl_nas_callback=lambda c, n: dl.append((clock.now_ms(), n[2] if len(n) > 2 else None)))
    try:
        await g.setup()
        await g.send_initial_ue_message(c_rnti=0x21, nas_pdu=build_registration_request(mcc="001", mnc="01", msin="0000000001"))
        for _ in range(40):
            await asyncio.sleep(0.05)
            if dl:
                break
        def ticker():
            for t in range(10, 40000, 10):
                clock.on_tick(t)
                if t % 6000 == 0:
                    time.sleep(0.15)
        th = threading.Thread(target=ticker); th.start()
        while th.is_alive():
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.5)
        ctx = list(amf.ue_contexts.values())[0] if amf.ue_contexts else None
        return dl, (getattr(ctx, "state", None), getattr(ctx, "t3560_count", None))
    finally:
        await g.disconnect(); await amf.stop(); await ausf.stop(); await udm.stop()

with warnings.catch_warnings(record=True) as wl:
    warnings.simplefilter("always")
    dl, st = asyncio.run(p155())
    import gc; gc.collect()
never = [str(w.message) for w in wl if "never awaited" in str(w.message)]
print(f"[P155] AMF thật, UE im lặng 40 s giờ ảo: (t_ms, loại 5GMM) gNB nhận={[(t, hex(x)) for t, x in dl if x is not None]}; ngữ cảnh (state, t3560_count)={st}; "
      f"cảnh báo never awaited={never} (đúng: 0x56 năm lần ở ~0, 6000, 12000, 18000, 24000, rồi bỏ thủ tục; TS 24.501 §5.4.1.3.7 c; Review 21 §4.3 Cách test)")


# P156: UeNas gửi UL NAS (coroutine) từ luồng không có loop, như luồng nhận của AirClient
async def p156():
    from emu5g.ue.nas import UeNas
    from emu5g.ue.usim import Usim
    done = []
    async def send(pdu):
        done.append(pdu)
    n = UeNas(usim=Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml"), clock=LocalClock(), send_ul_nas=send)
    th = threading.Thread(target=lambda: n._dispatch_ul_nas(b"\x7e\x00\x57")); th.start(); th.join()
    await asyncio.sleep(0.2)
    return len(done)
with warnings.catch_warnings(record=True) as wl:
    warnings.simplefilter("always")
    k = asyncio.run(p156())
    import gc; gc.collect()
print(f"[P156] UeNas.send_ul_nas là coroutine, gọi từ luồng khác (luồng nhận Air) khi loop đang chạy -> số lần coroutine chạy: {k}; "
      f"cảnh báo: {[str(w.message)[:60] for w in wl if 'never awaited' in str(w.message)]} (đúng: 1, không cảnh báo; UeNas không giữ _loop nên rơi vào nhánh nuốt lỗi)")


# P157: DL-DCCH thiếu ue_id được AirProcess phát cho mọi UE
def p157():
    clock = LocalClock(); clock.on_tick(0)
    port = free_port()
    ap = AirProcess(host="127.0.0.1", port=port, clock=clock); ap.start()
    got = {1: [], 2: []}
    cs = []
    try:
        ga = AirClient(entity_id="gnb1", entity_type="gnb", air_port=port, pci=1, position=(0.0, 0.0)); ga.connect(); cs.append(ga)
        for i in (1, 2):
            ua = AirClient(entity_id=f"ue_{i}", entity_type="ue", air_port=port, pci=1, position=(50.0, 0.0))
            ua.on_message_callback = got[i].append
            ua.connect(); cs.append(ua)
        time.sleep(0.2)
        ga.send({"msg_type": "DL_DCCH_MESSAGE", "c_rnti": 11, "pdcp_pdu": "00"})
        time.sleep(0.3)
        return {i: [m.get("msg_type") for m in v if m.get("msg_type") == "DL_DCCH_MESSAGE"] for i, v in got.items()}
    finally:
        for c in cs:
            try:
                c.close()
            except Exception:
                pass
        ap.stop()
print(f"[P157] gNB gửi DL-DCCH (C-RNTI 11) không ghi ue_id -> UE nhận: {p157()} "
      f"(đúng: {{1: [], 2: []}} vì chưa UE nào làm RACH nên không ai có C-RNTI 11; không phát cho mọi UE; Review 23 sửa câu này, bản cũ ghi 'chỉ UE có C-RNTI 11' dễ hiểu lầm)")


# P158: một UE qua AirProcess, bắt đầu RACH ở t=0 và ở t=500
def p158(t0):
    clock = LocalClock(); clock.on_tick(t0)
    port = free_port()
    ap = AirProcess(host="127.0.0.1", port=port, clock=clock); ap.start()
    cs = []
    try:
        ga = AirClient(entity_id="gnb1", entity_type="gnb", air_port=port, pci=1, local_clock=clock, position=(0.0, 0.0)); ga.connect(); cs.append(ga)
        gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=ga)
        rars = []
        # Review 23: lấy slot của Msg1 gNB nhận và của RAR gNB gửi ở socket AirClient của gNB, không dựa vào handle_msg1
        msg1_slots = []
        oi, os_ = ga.on_message_callback, ga.send
        ga.on_message_callback = lambda m: (msg1_slots.append(m.get("slot")) if m.get("msg_type") == "PRACH_MSG1" else None, oi(m))[1]
        ga.send = lambda m: (rars.append((msg1_slots[-1] if msg1_slots else None, m.get("slot"))) if m.get("msg_type") == "RAR_MSG2" else None, os_(m))[1]
        ua = AirClient(entity_id="ue_1", entity_type="ue", air_port=port, pci=1, local_clock=clock, position=(50.0, 0.0)); ua.connect(); cs.append(ua)
        ue = UeRrcConnController(ue_id="1", clock=clock, pci=1, seed=5, air_client=ua)
        time.sleep(0.2)
        ue.start_connection(preamble_index=23, slot=0)
        wait(lambda: ue.state == "RRC_CONNECTED", 1.5)
        return ue.state, rars[:2]
    finally:
        for c in cs:
            try:
                c.close()
            except Exception:
                pass
        ap.stop()
for t0 in (0, 500):
    st, rars = p158(t0)
    print(f"[P158] một UE qua AirProcess, Msg1 ở t={t0}: state sau 1.5 s thật = {st}; (slot của Msg1 gNB nhận, slot trong RAR gNB gửi) = {rars} "
          f"(đúng: RRC_CONNECTED ở mọi t; AirProcess khớp RAR theo (pci, slot, rapid), RAR của gNB phải mang slot của Msg1)")
