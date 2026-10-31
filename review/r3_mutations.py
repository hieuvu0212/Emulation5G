"""Review 3 - đột biến độc lập (do reviewer chọn, không phải đột biến Antigravity viết sẵn).
Mỗi đột biến: chép script/COVERAGE vào thư mục tạm, sửa 1 chỗ, chạy, ghi exit code.
Mong đợi = 'FAIL' nghĩa là công cụ PHẢI bắt được (exit != 0).
Chạy: review/.venv/Scripts/python.exe review/r3_mutations.py
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
PY = sys.executable
ENV = dict(os.environ, PYTHONIOENCODING='utf-8')

def run_all_mut(name, old, new, expect):
    src = open(os.path.join(ROOT, 'tools', 'feasibility', 'run_all.py'), encoding='utf8').read()
    assert old in src, f"không tìm thấy chuỗi để đột biến: {old!r}"
    d = tempfile.mkdtemp(); os.makedirs(os.path.join(d, 'tools', 'feasibility'))
    p = os.path.join(d, 'tools', 'feasibility', 'run_all.py')
    open(p, 'w', encoding='utf8').write(src.replace(old, new, 1))
    r = subprocess.run([PY, p], capture_output=True, text=True, encoding='utf8', env=ENV)
    last = [l for l in (r.stderr + r.stdout).splitlines() if 'Error' in l or 'ĐẠT' in l][-1:] or ['']
    got = 'FAIL' if r.returncode else 'PASS'
    print(f"  [{'ĐÚNG' if got == expect else 'SAI '}] run_all  {name:46s} exit={r.returncode} (mong đợi {expect})  {last[0][:110]}")
    shutil.rmtree(d, ignore_errors=True)

def lint_mut(name, old, new, expect):
    src = open(os.path.join(ROOT, 'COVERAGE.md'), encoding='utf8').read()
    assert old in src, f"không tìm thấy chuỗi để đột biến: {old!r}"
    d = tempfile.mkdtemp(); p = os.path.join(d, 'COVERAGE.md')
    open(p, 'w', encoding='utf8').write(src.replace(old, new, 1))
    r = subprocess.run([PY, os.path.join(ROOT, 'tools', 'coverage_lint.py'), p], capture_output=True, text=True, encoding='utf8', env=ENV)
    got = 'FAIL' if r.returncode else 'PASS'
    fails = [l.strip() for l in r.stdout.splitlines() if l.strip().startswith('[FAIL]')]
    print(f"  [{'ĐÚNG' if got == expect else 'SAI '}] lint     {name:46s} exit={r.returncode} (mong đợi {expect})  {fails[:1]}")
    shutil.rmtree(d, ignore_errors=True)

print("run_all.py:")
run_all_mut("M1 NGAP PPID 60 -> 61 (thành XnAP)", "38412, 38412, 60,", "38412, 38412, 61,", "FAIL")
run_all_mut("M2 LTE SIB2 gắn tag bcch.bch", 'exported_pdu("lte-rrc.bcch.dl.sch"', 'exported_pdu("lte-rrc.bcch.bch"', "FAIL")
run_all_mut("M3 CRC32c SCTP sai 1 bit", "crc = _crc32c(common + chunk)", "crc = _crc32c(common + chunk) ^ 1", "FAIL")
run_all_mut("M4 NAS hỏng (7e0041010203 cũ của PLAN)", "unhexlify(msgs['5GS Registration Request']['hex'])", "unhexlify('7e0041010203')", "FAIL")
run_all_mut("M5 bỏ frame PFCP", "    writer.write_pkt(1, udp([127, 0, 0, 4], [127, 0, 0, 7], 8805", "    0 and writer.write_pkt(1, udp([127, 0, 0, 4], [127, 0, 0, 7], 8805", "FAIL")
print("coverage_lint.py:")
lint_mut("C1 frame tham chiếu bịa (file chưa có)", "chưa có (chờ T0.0a)", "ref_5g_registration.pcapng#5", "FAIL")
lint_mut("C2 tên bản tin gộp ' / '", "| NGSetupRequest |", "| NGSetupRequest / NGSetupResponse |", "FAIL")
lint_mut("C3 dissector http:json", "`ngap`", "`http:json`", "FAIL")
lint_mut("C4 mục 3GPP trùng 2 bản tin", "TS 38.413 §9.2.6.2", "TS 38.413 §9.2.5.1", "FAIL")
lint_mut("C5 mục 3GPP vô nghĩa 'TS 99.999 §1'", "TS 38.413 §9.2.6.2", "TS 99.999 §1", "PASS")
