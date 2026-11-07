"""Review 17 - đột biến mới: từ điển T0.4 (R7..R12), T0.6 (S1..S7), T0.7 (T1..T12), T0.3b (W1..W8), H1 (nhánh P77).
Mỗi đột biến chạy file test của task đó.
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t17_mutations.py [tiền tố, ví dụ T3]
Đột biến chuỗi: (path, old, new) thay lần đầu, (path, old, new, 'all') thay mọi chỗ.
Đột biến dữ liệu: ('JSON', file, stt, ten_ie, khóa, giá trị mới); khóa '__xoa__' xóa IE.
H1 là phép thử ngược: bỏ nhánh mã đặc biệt cho probe P77; test phải VẪN XANH (in "LỌT" là đúng).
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
 ("R7 S1AP InitialContextSetupRequest 'E-RAB to Be Setup List' M -> O", T04, [('JSON', D4, '195', 'E-RAB to Be Setup List', 'presence', 'O')]),
 ("R8 S1AP E-RABReleaseCommand 'E-RAB to Be Released List' M -> O", T04, [('JSON', D4, '276', 'E-RAB to Be Released List', 'presence', 'O')]),
 ("R9 XnAP UEContextRelease 'Old NG-RAN node UE XnAP ID' M -> O", T04, [('JSON', D5, '129', 'Old NG-RAN node UE XnAP ID', 'presence', 'O')]),
 ("R10 NAS TAU Accept 'EPS update result' M -> O", T04, [('JSON', D4, '223', 'EPS update result', 'presence', 'O')]),
 ("R11 NAS Act. Default EPS Bearer Req bỏ IE M 'Access point name'", T04, [('JSON', D4, '202', 'Access point name', '__xoa__', None)]),
 ("R12 NGAP UEContextReleaseCommand Cause -> §9.3.1.111 (RRC Establishment Cause)", T04, [('JSON', D5, '92', 'Cause', 'ts', 'TS 38.413 §9.3.1.111')]),
 ("S1 UE bỏ RSRQ khi kiểm Squal", T06, [(ID, "rsrq_meas_db=rsrq,", "rsrq_meas_db=None,")]),
 ("S2 biên Squal: Squal = 0 là phù hợp", T06, [(CS, "if s_qual <= 0.0:", "if s_qual < 0.0:")]),
 ("S3 chu kỳ SI#2 320 -> 640 ms", T06, [(BC, "SI2_PERIOD_MS = 320", "SI2_PERIOD_MS = 640")]),
 ("S4 bỏ kiểm q_rxlevmin_dbm chẵn và trong [-140, -44]", T06, [(BC, "if dbm % 2 != 0 or dbm < -140 or dbm > -44:", "if False:")]),
 ("S5 bỏ khóa pycrate (mọi chỗ)", T06, [(NB, "with _ASN1_LOCK:", "if True:", 'all')]),
 ("S6 đang camp vẫn đánh giá S cho cell khác", T06, [(ID, "if source_id == self.camped_cell_id:", "if True:")]),
 ("S7 Squal bỏ Qqualminoffset", T06, [(CS, "- (float(q_qualmin_db) + float(q_qualminoffset_db))", "- (float(q_qualmin_db))")]),
 ("T1 biên R: Rn == Rs là tốt hơn", T07, [(CR, "is_better = rn > rs", "is_better = rn >= rs")]),
 ("T2 Qhyst sai dấu", T07, [(CR, "rs = float(rsrp_s_dbm) + float(q_hyst_db)", "rs = float(rsrp_s_dbm) - float(q_hyst_db)")]),
 ("T3 Qoffset sai dấu", T07, [(CR, "rn = float(rsrp_n_dbm) - float(q_offset_db)", "rn = float(rsrp_n_dbm) + float(q_offset_db)")]),
 ("T4 bỏ điều kiện camp > 1 s (cả hai chỗ)", T07, [(CR, "if time_camped_ms > 1000:", "if True:"), (CR, "if time_camped_ms <= 1000:", "if False:")]),
 ("T5 không hủy timer khi mất Rn > Rs", T07, [(CR, LOST, LOST.replace("self.cancel_timer()", "pass"))]),
 ("T6 xếp hạng cả lân cận không thỏa S", T07, [(CR, "if not n_suitable:", "if False:")]),
 ("T7 Treselection x500 thay x1000", T07, [(CR, "int(t_reselection_s * 1000)", "int(t_reselection_s * 500)")]),
 ("T8 SIntraSearchP x1 thay x2", T07, [(CR, "float(s_intrasearch_p) * 2.0", "float(s_intrasearch_p) * 1.0")]),
 ("T9 q-Hyst đổi sai (x2)", T07, [(CR, "    if s.lower().startswith(\"db\"):" + NL + "        return float(s[2:])", "    if s.lower().startswith(\"db\"):" + NL + "        return 2 * float(s[2:])")]),
 ("T10 bỏ q-OffsetCell của SIB3", T07, [(CR, "pci_offset_map[int(pci)] = parse_q_offset(entry.get(\"q-OffsetCell\", \"dB0\"))", "pci_offset_map[int(pci)] = 0.0")]),
 ("T11 bỏ t-ReselectionNR của SIB2, luôn 1 s", T07, [(CR, "t_reselection_s = float(serving_cache.get(\"t_reselection_nr\", 1))", "t_reselection_s = 1.0")]),
 ("T12 UE bỏ q-Hyst của SIB2, luôn dB2", T07, [(ID, "cache[\"q_hyst\"] = sib_data.get(\"cellReselectionInfoCommon\", {}).get(\"q-Hyst\", \"dB2\")", "cache[\"q_hyst\"] = \"dB2\"")]),
 ("W1 bỏ kiểm Origin", T3B, [(WA, "if origin and origin not in allowed_origins:", "if False:")]),
 ("W2 SVG không escape tên bản tin", T3B, [(WA, "name = escape_text(ev.get(\"name\", \"Message\"))", "name = str(ev.get(\"name\", \"Message\"))")]),
 ("W3 một bước nhả mọi bản tin", T3B, [(WA, "if ev.get(\"kind\") == \"msg\":" + NL + "                    break", "if ev.get(\"kind\") == \"msg\":" + NL + "                    pass")]),
 ("W4 cho bind địa chỉ ngoài loopback", T3B, [(WA, "if not is_loopback(host):", "if False:")]),
 ("W5 bỏ giới hạn khung WS 64 KiB", T3B, [(WA, "max_msg_size=MAX_WS_FRAME_SIZE", "max_msg_size=0")]),
 ("W6 SVG không escape trạng thái", T3B, [(WA, "state_val = escape_text(ev.get(\"state\", \"\"))", "state_val = str(ev.get(\"state\", \"\"))")]),
 ("W7 action lạ làm chết luồng WS", T3B, [(WA, "logger.warning(f\"Unknown WS action: {action!r}\")", "raise ValueError(action)")]),
 ("W8 Uu tô màu xanh dương thay tím", T3B, [(WA, "\"uu\": \"#800080\"", "\"uu\": \"#0066CC\"")]),
 ("H1 (thử ngược) bỏ nhánh đặc biệt P77 trong check_s_criterion", T06, [(CS, "if rsrq_meas_db is None and rsrp_meas_dbm == -100.0 and q_rxlevmin_field == -60 and q_qualmin_db is None:", "if False:")]),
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
