"""Review 26 - P174: UeIdleController.handle_broadcast_message phân loại theo channel, không kiểm msg_type.
Hiện emu5g/ chưa nối AirClient vào hàm này (chỉ test nối qua GnbBroadcaster), nên đây là đo trước cho đợt nối Air ở phía idle.
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t26_probes.py
"""
import os, sys, logging
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); os.chdir(ROOT)
logging.disable(logging.CRITICAL)
from emu5g.common.simclock import LocalClock
from emu5g.ue.idle import UeIdleController
from emu5g.rrc import nr_broadcast as nb

clock = LocalClock(); clock.on_tick(0)
u = UeIdleController(ue_id="u174", clock=clock, position=(50.0, 0.0))
mib = nb.encode_mib(nb.build_default_mib()).hex()
r = u.handle_broadcast_message({"msg_type": "UNICAST", "source_id": "ue_2", "pci": 7, "channel": "nr-rrc.bcch.bch",
                                "raw_hex": mib, "rsrp_dbm": -40.0})
print(f"[P174] UeIdleController nhận bản tin msg_type=UNICAST, source_id=ue_2 (một UE), channel bcch.bch -> trả {r}; "
      f"ô trong cache: {sorted(u._cell_cache)} (đúng: False, không có 'ue_2'; chỉ BROADCAST do Air ghi source_id trạm gốc mới là thông tin hệ thống)")
