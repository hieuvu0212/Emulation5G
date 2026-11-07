"""Review 18 - đột biến cho mã sửa theo Review 17: từ điển (R13..R17), T0.6 (S8..S13), T0.7 (T13..T19), T0.3b (W9..W11).
Mỗi đột biến chạy file test của task đó.
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t18_mutations.py [tiền tố, ví dụ T3]
Đột biến chuỗi: (path, old, new) thay lần đầu, (path, old, new, 'all') thay mọi chỗ.
Đột biến dữ liệu: ('JSON', file, stt, ten_ie, khóa, giá trị mới); khóa '__xoa__' xóa IE.
"""
import json, os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
NL = chr(10)
CS = os.path.join('emu5g', 'rrc', 'cell_selection.py')
CR = os.path.join('emu5g', 'rrc', 'cell_reselection.py')
NB = os.path.join('emu5g', 'rrc', 'nr_broadcast.py')
BC = os.path.join('emu5g', 'gnb', 'broadcast.py')
ID = os.path.join('emu5g', 'ue', 'idle.py')
WA = os.path.join('emu5g', 'web', 'app.py')
D5 = os.path.join('data', 'explanations_5g.json')
D4 = os.path.join('data', 'explanations_4g.json')
T06, T07, T04, T3B = ('tests/test_t0_6_broadcast_s_criterion.py', 'tests/test_t0_7_r_criterion.py',
                      'tests/test_t0_4_dictionary_coverage.py', 'tests/test_t0_3b_web_dashboard.py')
LOST = 'logger.info(f"UE {self.ue_id}: Condition Rn > Rs lost; cancelling timer for {self.active_timer_target}")' + NL + "                self.cancel_timer()"
MUTS = [
 ("R13 GTPv2 Create Session Request 'IMSI' C -> M", T04, [('JSON', D4, '193', 'IMSI', 'presence', 'M')]),
 ("R14 NAS Registration Request xóa IE M '5GS mobile identity'", T04, [('JSON', D5, '22', '5GS mobile identity', '__xoa__', None)]),
 ("R15 S1AP InitialUEMessage 'RRC Establishment Cause' -> §9.2.1.3 (Cause)", T04, [('JSON', D4, '176', 'RRC Establishment Cause', 'ts', 'TS 36.413 §9.2.1.3')]),
 ("R16 NGAP 92 'Cause' -> TS 24.501 §9.11.3.2 (5GMM cause, sai đặc tả)", T04, [('JSON', D5, '92', 'Cause', 'ts', 'TS 24.501 §9.11.3.2')]),
 ("R17 S1AP 213 'UE S1AP ID pair' bỏ asn1", T04, [('JSON', D4, '213', 'UE S1AP ID pair', 'asn1', None)]),
 ("S8 bỏ kiểm pci 0..1007", T06, [(ID, "if not isinstance(pci, int) or not (0 <= pci <= 1007):", "if False:")]),
 ("S9 Pcompensation đảo hiệu", T06, [(ID, "max(float(p_max_val) - float(self.power_class_dbm), 0.0)", "max(float(self.power_class_dbm) - float(p_max_val), 0.0)")]),
 ("S10 cửa sổ chọn cell 0 ms", T06, [(ID, "SELECTION_WINDOW_MS = 160", "SELECTION_WINDOW_MS = 0")]),
 ("S11 SIB3 bỏ lân cận từ config", T06, [(BC, "build_default_sib3(intra_freq_neigh_cell_list=self.neighbors if self.neighbors else None)", "build_default_sib3(intra_freq_neigh_cell_list=None)")]),
 ("S12 cellIdentity lấy từ PCI", T06, [(BC, "self.cell_identity = int(cell_cfg[\"cell_identity\"])", "self.cell_identity = self.pci")]),
 ("S13 SIB1 p-Max luôn 23", T06, [(NB, "\"p-Max\": p_max if p_max is not None else 23,", "\"p-Max\": 23,")]),
 ("T13 xếp hạng lân cận chưa đọc MIB/SIB1", T07, [(CR, "            if q_min_n is None or barred_n is None:" + NL + "                continue", "            if False:" + NL + "                continue")]),
 ("T14 bỏ lọc RAT/nr_arfcn (mọi chỗ)", T07, [(CR, "c_info.get(\"rat\") == serving_rat and c_info.get(\"nr_arfcn\") == serving_arfcn", "True", 'all')]),
 ("T15 cell phục vụ trượt S không hủy timer (mọi chỗ)", T07, [(ID, "self.reselection_mgr.cancel_timer()", "pass", 'all')]),
 ("T16 hết hạn không kiểm lân cận còn thỏa S", T07, [(CR, "        if not n_suitable:" + NL + "            self.cancel_timer()" + NL + "            return", "        if False:" + NL + "            self.cancel_timer()" + NL + "            return")]),
 ("T17 xếp hạng bỏ RSRQ của lân cận", T07, [(CR, "rsrq_meas_db=meas_rsrq.get(neigh_id),", "rsrq_meas_db=None,")]),
 ("T18 UE mặc định luôn đo lân cận", T07, [(ID, "always_measure_intra_freq: bool = False,", "always_measure_intra_freq: bool = True,")]),
 ("T19 bỏ q-OffsetCell theo PCI", T07, [(CR, "pci_offset_map[int(pci)] = parse_q_offset(entry.get(\"q-OffsetCell\", \"dB0\"))", "pci_offset_map[int(pci)] = 0.0")]),
 ("W9 nhận WS khi thiếu Origin", T3B, [(WA, "        if not origin:", "        if False:")]),
 ("W10 không xếp sự kiện theo seq", T3B, [(WA, "self.events.sort(key=lambda x: x.get(\"seq\", 0))", "pass")]),
 ("W11 PNG không vẽ thân mũi tên", T3B, [(WA, "                set_pixel(px, curr_y, r, g, b)" + NL + "                set_pixel(px, curr_y + 1, r, g, b)", "                pass")]),
]


def apply_json(d, fn, stt, ie, key, val):
    p = os.path.join(d, fn); data = json.load(open(p, encoding='utf8'))
    e = data.get(stt)
    if e is None:
        return False
    hit = [i for i in e['ie'] if i['ten'] == ie]
    if not hit:
        return False
    if key == '__xoa__':
        e['ie'] = [i for i in e['ie'] if i['ten'] != ie]
        e['ie_bat_buoc'] = [i for i in e.get('ie_bat_buoc', []) if i['ten'] != ie]
    else:
        hit[0][key] = val
        for i in e.get('ie_bat_buoc', []):
            if i['ten'] == ie:
                i[key] = val
    json.dump(data, open(p, 'w', encoding='utf8'), ensure_ascii=False, indent=2)
    return True


if len(sys.argv) > 1:
    MUTS = [m for m in MUTS if m[0].split()[0] in sys.argv[1:]]
caught = skipped = 0
for name, test, pairs in MUTS:
    d = tempfile.mkdtemp()
    for x in ('emu5g', 'tests', 'data', 'tools'):
        if os.path.isdir(os.path.join(ROOT, x)):
            shutil.copytree(os.path.join(ROOT, x), os.path.join(d, x), ignore=shutil.ignore_patterns('__pycache__'))
    for f in ('pytest.ini', 'radio_config.yaml', 'COVERAGE.md'):
        shutil.copy(os.path.join(ROOT, f), d)
    applied = True
    for m in pairs:
        if m[0] == 'JSON':
            applied = apply_json(d, *m[1:])
        else:
            path, old, new = m[:3]
            p = os.path.join(d, path); s = open(p, encoding='utf8').read()
            if old not in s:
                applied = False
            else:
                open(p, 'w', encoding='utf8').write(s.replace(old, new) if len(m) > 3 else s.replace(old, new, 1))
        if not applied:
            break
    if not applied:
        skipped += 1
        print(f"  [KHÔNG ÁP ĐƯỢC] {name}", flush=True)
        shutil.rmtree(d, ignore_errors=True); continue
    try:
        r = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-x', '-p', 'no:cacheprovider', test],
                           cwd=d, capture_output=True, text=True, encoding='utf8', env=dict(os.environ, PYTHONIOENCODING='utf-8'), timeout=300)
        last = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-200:]
        ok = r.returncode != 0
    except subprocess.TimeoutExpired:
        last, ok = "treo > 300 s", True
    caught += ok
    print(f"  [{'BẮT ĐƯỢC' if ok else 'LỌT    '}] {name:62s} -> {last}", flush=True)
    shutil.rmtree(d, ignore_errors=True)
print(f"  Tổng: test bắt được {caught}/{len(MUTS)} đột biến" + (f" ({skipped} không áp được)" if skipped else ""))
