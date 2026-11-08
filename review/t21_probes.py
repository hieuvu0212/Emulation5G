"""Review 21 - đo T1.1 lần 4 và các điểm mới (P146..P152).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t21_probes.py
Không chạy song song với pytest (cổng 38412/80).
"""
import os, sys, logging, asyncio, inspect
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'review')); from _fakeair import FakeAir  # Review 24: air_client bắt buộc
logging.disable(logging.CRITICAL)
from emu5g.common.simclock import LocalClock
from emu5g.radio import air
from emu5g.ue.idle import UeIdleController
from emu5g.ue.rrc_conn import UeRrcConnController
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.gnb.broadcast import GnbBroadcaster

# P146: trong luồng RRC thật, UeRachController có xử lý bản tin nào không, AirClient có nối Air không
calls = {}
def wrap(cls, name):
    orig = getattr(cls, name)
    def f(self, *a, **k):
        calls[name] = calls.get(name, 0) + 1
        return orig(self, *a, **k)
    setattr(cls, name, f)
    return orig
origs = {n: wrap(air.UeRachController, n) for n in ("start_rach", "_transmit_msg1", "_handle_incoming_message", "_on_rar_timeout",
                                                     "_start_backoff", "_on_backoff_expired", "_cancel_rar_window_timer")}
origs_ac = {n: wrap(air.AirClient, n) for n in ("connect", "send")}
clock = LocalClock(); clock.on_tick(0)
u = UeIdleController(ue_id="u146", clock=clock, position=(50.0, 0.0))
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
            seen.append(r.get("msg_type"))
            u.rrc_conn.handle_incoming_message(r)
r = u.start_rrc_setup(air_client=FakeAir(tx))
for n, o in origs.items():
    setattr(air.UeRachController, n, o)
for n, o in origs_ac.items():
    setattr(air.AirClient, n, o)
print(f"[P146] start_rrc_setup -> {r.state}; lần gọi UeRachController/AirClient: {calls}; AirClient.sock={r.air_client.sock}; "
      f"bản tin qua send_callback: {seen}; state của UeRachController={r.rach_controller.state} "
      f"(đúng: RAR, Msg4 do UeRachController._handle_incoming_message xử lý qua AirClient đã connect tới AirProcess; "
      f"UeRrcConnController không tự xử lý RAR_MSG2/MSG3, không gọi hàm riêng _transmit_msg1/_cancel_rar_window_timer của controller)")

# P147: UeRrcConnController còn những nhánh RACH riêng nào
src = inspect.getsource(UeRrcConnController)
keys = ['msg_type == "RAR_MSG2"', '"MSG3_RRC_SETUP_REQ"', "def _start_backoff_retry", "def _on_rar_window_expired",
        "self.preamble_trans_max", "rach_controller._transmit_msg1", "rach_controller._cancel_rar_window_timer", "ra_response_window_ms"]
print(f"[P147] trong UeRrcConnController: {[(k, src.count(k)) for k in keys]} "
      f"(đúng: 0 cho mọi mục; Review 20 §4.2 Cách code 1 'Xóa khối Msg1/RAR/Msg3/Msg4 ... _start_backoff_retry, _on_backoff_expired')")

# P148: tham số gắn cứng ResponseWindow, preambleTransMax của máy thứ hai khác T0.2b
rc = air.UeRachController.__init__
print(f"[P148] UeRrcConnController.ra_response_window_ms={getattr(r, 'ra_response_window_ms', 'không có')}, preamble_trans_max={getattr(r, 'preamble_trans_max', 'không có')}; "
      f"UeRachController (T0.2b) ra_response_window={getattr(r.rach_controller, 'ra_response_window_ms', None) or getattr(r.rach_controller, 'response_window_ms', None)}, "
      f"preamble_trans_max={getattr(r.rach_controller, 'preamble_trans_max', None)} (đúng: một bộ tham số duy nhất, của UeRachController)")


# P149: run_id mặc định của NF
async def p149():
    from emu5g.amf.n2 import AmfN2Server
    from emu5g.gnb.n2 import GnbN2Client
    from emu5g.amf.auth import AmfAuthController
    a1, a2 = AmfN2Server(), AmfN2Server()
    g1 = GnbN2Client()
    return a1.run_id, a2.run_id, g1.run_id, AmfAuthController().run_id
print(f"[P149] run_id mặc định (AMF lần 1, AMF lần 2, gNB, AmfAuth): {asyncio.run(p149())} "
      f"(đúng: UUID mới cho mỗi lần chạy, PLAN §5; không gõ cứng)")


# P150: T3560 hết hạn trong AMF thật (đồng hồ được tick từ luồng khác, như SimClock client)
async def p150():
    import threading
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
    g = GnbN2Client(clock=clock, dl_nas_callback=lambda c, n: dl.append(n[2] if len(n) > 2 else None))
    try:
        await g.setup()
        await g.send_initial_ue_message(c_rnti=0x21, nas_pdu=build_registration_request(mcc="001", mnc="01", msin="0000000001"))
        for _ in range(20):
            await asyncio.sleep(0.05)
            if dl:
                break
        n0 = len(dl)
        def ticker():
            for t in range(10, 13000, 10):
                clock.on_tick(t)
        th = threading.Thread(target=ticker); th.start()
        while th.is_alive():
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.5)
        return n0, dl
    finally:
        await g.disconnect(); await amf.stop(); await ausf.stop(); await udm.stop()
n0, dl = asyncio.run(p150())
print(f"[P150] AMF thật: Authentication Request đầu={n0}; sau 13 s giờ ảo (tick từ luồng khác như SimClock client), gNB nhận DL NAS (loại 5GMM): "
      f"{[hex(x) for x in dl if x is not None]} (đúng: 0x56 ở t=0, 6000, 12000; TS 24.501 §5.4.1.3.7 b; P135 chỉ đúng với callback đồng bộ)")
