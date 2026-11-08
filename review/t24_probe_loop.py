"""Review 24 - P170: vòng lặp RRC <-> UeRachController khi bản tin RACH tới sai state.
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t24_probe_loop.py
"""
import os, sys, logging
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'review')); from _fakeair import FakeAir
logging.disable(logging.CRITICAL)
from emu5g.common.simclock import LocalClock
from emu5g.ue.rrc_conn import UeRrcConnController


def run(label, msgs, via):
    c = LocalClock(); c.on_tick(0)
    ue = UeRrcConnController(ue_id="u170", clock=c, pci=1, seed=3, air_client=FakeAir())
    ue.start_connection(preamble_index=5)
    out = []
    for m in msgs:
        try:
            (ue.handle_incoming_message if via == "rrc" else ue.rach_controller.handle_incoming_message)(dict(m))
            out.append(f"{m['msg_type']}->ok({ue.state}/{ue.rach_controller.state})")
        except RecursionError:
            out.append(f"{m['msg_type']}->RecursionError")
    return f"{label} [{via}]: {out}"


RAR = {"msg_type": "RAR_MSG2", "pci": 1, "rapid": 5, "tc_rnti": 10, "slot": 0, "bi": 2}
M4 = {"msg_type": "MSG4_RRC_SETUP", "tc_rnti": 99, "mac_pdu": "00"}
for via in ("rrc", "mac"):
    print("[P170]", run("RAR rồi RAR lần hai (UE đã WAIT_MSG4, vd RAR cho lần thử lại của UE khác)", [RAR, RAR], via))
    print("[P170]", run("Msg4 tới khi MAC còn WAIT_RAR", [M4], via))
print("[P170] (đúng: không RecursionError; bản tin RACH tới sai state thì MAC bỏ và ghi log, không đẩy lên RRC để RRC đẩy ngược lại. "
      "Trên Air thật, AirClient gọi MAC trước, nên nhánh [mac] là đường test_6 gặp)")
