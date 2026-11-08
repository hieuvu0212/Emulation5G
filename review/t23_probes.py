"""Review 23 - đo phần sửa của Review 22 bằng hành vi (P159..P165).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t23_probes.py
Không chạy song song với pytest (cổng 38412/80).
"""
import os, sys, logging, socket, time
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'review')); from _fakeair import FakeAir  # Review 24: air_client bắt buộc
logging.disable(logging.CRITICAL)
from emu5g.common.simclock import LocalClock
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


def close_all(cs, ap):
    for c in cs:
        try:
            c.close()
        except Exception:
            pass
    ap.stop()


# P159: AirProcess định tuyến DL-DCCH không có ue_id theo tên thực thể đoán từ C-RNTI
def p159(names, rntis):
    clock = LocalClock(); clock.on_tick(0)
    port = free_port()
    ap = AirProcess(host="127.0.0.1", port=port, clock=clock); ap.start()
    got = {n: [] for n in names}
    cs = []
    try:
        ga = AirClient(entity_id="gnb1", entity_type="gnb", air_port=port, pci=1, position=(0.0, 0.0)); ga.connect(); cs.append(ga)
        for n in names:
            ua = AirClient(entity_id=n, entity_type="ue", air_port=port, pci=1, position=(50.0, 0.0))
            ua.on_message_callback = got[n].append
            ua.connect(); cs.append(ua)
        time.sleep(0.2)
        for r in rntis:
            ga.send({"msg_type": "DL_DCCH_MESSAGE", "pci": 1, "c_rnti": r, "pdcp_pdu": "00"})
        time.sleep(0.3)
        return {n: [m.get("c_rnti") for m in v if m.get("msg_type") == "DL_DCCH_MESSAGE"] for n, v in got.items()}
    finally:
        close_all(cs, ap)

print(f"[P159] chưa UE nào làm RACH (không ai có C-RNTI); gNB gửi DL-DCCH không ue_id cho C-RNTI 21, 12, 31 "
      f"-> UE tên ue_1/ue_2 nhận: {p159(['ue_1', 'ue_2'], [21, 12, 31])}; UE tên alpha/beta nhận: {p159(['alpha', 'beta'], [21, 12, 31])} "
      f"(đúng: không UE nào nhận, ở cả hai bộ tên; định tuyến không được phụ thuộc tên thực thể)")


# P160: sau RACH thật (hai UE tranh chấp), DL-DCCH không ue_id cho C-RNTI của từng UE tới đâu
def p160(names):
    clock = LocalClock(); clock.on_tick(0)
    port = free_port()
    ap = AirProcess(host="127.0.0.1", port=port, clock=clock); ap.start()
    cs = []
    try:
        ga = AirClient(entity_id="gnb1", entity_type="gnb", air_port=port, pci=1, local_clock=clock, position=(0.0, 0.0)); ga.connect(); cs.append(ga)
        GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, air_client=ga)
        ues, got = [], {n: [] for n in names}
        for i, n in enumerate(names):
            ua = AirClient(entity_id=n, entity_type="ue", air_port=port, pci=1, local_clock=clock, position=(50.0, 0.0)); ua.connect(); cs.append(ua)
            ue = UeRrcConnController(ue_id=n, clock=clock, pci=1, seed=100 + i, air_client=ua)
            inner = ua.on_message_callback
            ua.on_message_callback = (lambda inner, lst: lambda m: (lst.append(m) if m.get("msg_type") == "DL_DCCH_MESSAGE" else None, inner(m)))(inner, got[n])
            ues.append(ue)
        time.sleep(0.2)
        for ue in ues:
            ue.start_connection(preamble_index=23, slot=0)
        wait(lambda: all(ue.state != "WAIT_RAR" for ue in ues), 1.5)
        for t in range(10, 4000, 10):
            clock.on_tick(t); time.sleep(0.002)
            if all(ue.state == "RRC_CONNECTED" for ue in ues):
                break
        owners = {ue.c_rnti: ue.ue_id for ue in ues}
        mapping = {k[1]: v for k, v in dict(getattr(ap, '_crnti_to_ue', {})).items()} if hasattr(ap, '_crnti_to_ue') else 'không có bảng'  # Review 24: bảng đã xóa
        for r in owners:
            ga.send({"msg_type": "DL_DCCH_MESSAGE", "pci": 1, "c_rnti": r, "pdcp_pdu": "00"})
        time.sleep(0.3)
        return owners, mapping, {n: [m.get("c_rnti") for m in v] for n, v in got.items()}
    finally:
        close_all(cs, ap)

for names in (["ue_1", "ue_2"], ["alpha", "beta"]):
    owners, mapping, rx = p160(names)
    print(f"[P160] hai UE {names} tranh chấp rồi cùng RRC_CONNECTED; chủ C-RNTI={owners}; AirProcess._crnti_to_ue={mapping}; "
          f"DL-DCCH không ue_id cho từng C-RNTI -> socket nhận: {rx} (đúng: mỗi C-RNTI chỉ tới socket của chủ nó)")


# P161: handle_msg1 bị "xóa" khỏi lớp nhưng gắn lại vào từng đối tượng
g = GnbRrcConnController(cell_id="gnb1", clock=LocalClock(), pci=1, air_client=FakeAir())  # Review 25: gNB gửi qua Air phải có air_client
calls = []
g.handle_msg1 = lambda m: (calls.append(m.get("slot")), {"msg_type": "RAR_MSG2"})[1]
g._handle_air_message({"msg_type": "PRACH_MSG1", "pci": 1, "preamble_index": 23, "slot": 7})
print(f"[P161] GnbRrcConnController: lớp có handle_msg1={hasattr(GnbRrcConnController, 'handle_msg1')}; đối tượng có handle_msg1="
      f"{'handle_msg1' in vars(GnbRrcConnController(cell_id='g', clock=LocalClock(), pci=1, air_client=FakeAir()))}; "
      f"_handle_air_message gọi thuộc tính handle_msg1 của đối tượng: {len(calls)} lần "
      f"(đúng: không còn handle_msg1 ở cả lớp lẫn đối tượng; Review 22 §4.2 Cách code 1 'hàm riêng, không công khai handle_msg1'; hồ sơ §1 khai 'xóa')")


# P162: tham số RACH chép sang UeRrcConnController ở idle.py: ai đọc, có theo kịp UeRachController không
clock = LocalClock(); clock.on_tick(0)
u = UeIdleController(ue_id="u162", clock=clock, position=(50.0, 0.0))
GnbBroadcaster(cell_id="gnb1", clock=clock, broadcast_callback=u.handle_broadcast_message, q_rxlevmin_field=-60).start()
for t in range(0, 200, 10):
    clock.on_tick(t)
r = u.start_rrc_setup(air_client=FakeAir())
r.rach_controller.ra_response_window_ms = 77
r.rach_controller.preamble_trans_max = 3
direct = UeRrcConnController(ue_id="u162b", clock=LocalClock(), pci=1, air_client=FakeAir())
print(f"[P162] qua UeIdleController.start_rrc_setup rồi đổi UeRachController thành (77, 3) -> UeRrcConnController đọc "
      f"({getattr(r, 'ra_response_window_ms', 'không có')}, {getattr(r, 'preamble_trans_max', 'không có')}); UeRrcConnController tạo trực tiếp có ra_response_window_ms: "
      f"{hasattr(direct, 'ra_response_window_ms')} (đúng: không có bản chép; Review 22 §4.1 Cách code 2 'Ai cần tham số RACH thì đọc ue.rach_controller.<tên>')")


# P163: UeRrcConnController không có Air: có raise không, Msg1 đi đâu
def p163(listen):
    srv = None
    if listen:
        srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            srv.bind(("127.0.0.1", 38400)); srv.listen(1)
        except OSError:
            srv.close(); return "cổng 38400 bận"
    try:
        c = LocalClock(); c.on_tick(0)
        try:
            ue = UeRrcConnController(ue_id="u163", clock=c, pci=1)
        except Exception as e:
            return f"raise {type(e).__name__}"
        ue.start_connection()
        res = (ue.state, ue.air_client.sock is not None, getattr(ue.air_client.sock, "getpeername", lambda: None)() if ue.air_client.sock else None)
        ue.air_client.close()
        return res
    finally:
        if srv:
            srv.close()

ac = AirClient(entity_id="x", entity_type="ue", air_port=free_port())
try:
    ac.send({"msg_type": "PRACH_MSG1"}); sres = "không raise, bản tin mất"
except Exception as e:
    sres = f"raise {type(e).__name__}"
print(f"[P163] tạo UeRrcConnController không air_client, không có gì nghe 38400 -> (state, có socket, nối tới) = {p163(False)}; "
      f"có tiến trình lạ nghe 127.0.0.1:38400 -> {p163(True)}; AirClient.send khi chưa connect -> {sres} "
      f"(đúng: raise ở cả hai; Review 22 §4.2 Cách code 2, 3 'Chưa connect thì raise', 'raise nếu None hoặc sock is None. Bỏ khối tự tạo AirClient')")


# P164: RRC ghi đè trạng thái MAC: RRC ở WAIT_MSG4 còn UeRachController đã IDLE (vd sau reset), Msg4 của UE khác tới
c = LocalClock(); c.on_tick(0)
ue = UeRrcConnController(ue_id="u164", clock=c, pci=1, seed=3, air_client=FakeAir())
ue.start_connection()
ue.rach_controller.handle_incoming_message({"msg_type": "RAR_MSG2", "pci": 1, "rapid": ue.rach_controller.preamble_index if hasattr(ue.rach_controller, 'preamble_index') else 23, "tc_rnti": 40, "bi": 0})
st1 = (ue.state, ue.rach_controller.state)
ue.rach_controller.reset()
st2 = (ue.state, ue.rach_controller.state)
ue.handle_incoming_message({"msg_type": "MSG4_RRC_SETUP", "tc_rnti": 40, "mac_pdu": "00"})
print(f"[P164] sau RAR (RRC, MAC)={st1}; MAC reset -> {st2}; RRC nhận Msg4 -> MAC state={ue.rach_controller.state} "
      f"(đúng: MAC giữ IDLE; tầng RRC không đặt state của UeRachController)")
