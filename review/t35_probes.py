"""Review 35 - đo đợt sửa theo Review 34 (P206..P208): kiểm cấu hình thuật toán khi khởi tạo gNB.
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t35_probes.py
Chỉ gọi hàm khởi tạo, không mở cổng: chạy song song với pytest được.
"""
import os, sys, logging
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); os.chdir(ROOT)
logging.disable(logging.CRITICAL)
from emu5g.common.simclock import LocalClock
from emu5g.gnb.rrc_conn import GnbRrcConnController


def ctor(**kw):
    try:
        g = GnbRrcConnController(cell_id="gnb1", clock=LocalClock(), pci=1, **kw)
        return f"nhận, ciph={g.configured_ciph_algos}, integ={g.configured_integ_algos}"
    except (TypeError, ValueError) as e:
        return f"{type(e).__name__}({e})"


# P206: đối số là iterator một lần (generator): bước kiểm tiêu hết, list() sau đó rỗng
print(f"[P206] ciph_algos=iter(('nea2','nea0')) -> {ctor(ciph_algos=iter(('nea2', 'nea0')))} "
      "(đúng: nhận với ['nea2','nea0'], hoặc TypeError; sai: nhận với [])")
print(f"[P206] integ_algos=(a for a in ('nia2',)) -> {ctor(integ_algos=(a for a in ('nia2',)))} "
      "(đúng: nhận với ['nia2'], hoặc TypeError; sai: nhận với [])")

# P207: set không có thứ tự, thứ tự ưu tiên thành ngẫu nhiên theo hash
print(f"[P207] ciph_algos={{'nea2','nea0'}} -> {ctor(ciph_algos={'nea2', 'nea0'})} "
      "(ghi nhận: nên đòi tuple/list vì thứ tự là độ ưu tiên)")

# P208: phần tử không phải str
print(f"[P208] ciph_algos=b'nea2' -> {ctor(ciph_algos=b'nea2')} (ghi nhận: thông báo lỗi nói về số 110)")
print(f"[P208] ciph_algos=('nea2', None) -> {ctor(ciph_algos=('nea2', None))}")

# Trường hợp đã chốt ở Review 34 (để đối chiếu)
for kw in ({"ciph_algos": "nea2"}, {"integ_algos": "nia2"}, {"integ_algos": ()}, {"ciph_algos": ()},
           {"require_ciphering": True, "ciph_algos": ("nea0",)},
           {"require_ciphering": False, "ciph_algos": ("nea0",)}):
    print(f"[R34] {kw} -> {ctor(**kw)}")
