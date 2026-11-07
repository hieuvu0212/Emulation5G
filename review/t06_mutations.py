"""Review 16 - đột biến cho T0.6 (Q1..Q18) và dữ liệu từ điển T0.4 (R1..R6), mỗi cái chạy file test của task đó.
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t06_mutations.py [tiền tố, ví dụ Q3]
Đột biến chuỗi: (path, old, new). Đột biến dữ liệu: ('JSON', file, stt, ten_ie hoặc None, khóa, giá trị mới).
Chuỗi/IE không còn -> "KHÔNG ÁP ĐƯỢC", không tính là bắt được.
"""
import json, os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
NL = chr(10)
CS = os.path.join('emu5g', 'rrc', 'cell_selection.py')
NB = os.path.join('emu5g', 'rrc', 'nr_broadcast.py')
BC = os.path.join('emu5g', 'gnb', 'broadcast.py')
ID = os.path.join('emu5g', 'ue', 'idle.py')
D5 = os.path.join('data', 'explanations_5g.json')
D4 = os.path.join('data', 'explanations_4g.json')
PC = os.path.join('emu5g', 'collector', 'pcapng.py')
T06, T04, T3A = 'tests/test_t0_6_broadcast_s_criterion.py', 'tests/test_t0_4_dictionary_coverage.py', 'tests/test_t0_3a_collector_pcap.py'
MUTS = [
 ("Q1 biên S: Srxlev >= 0 là phù hợp", T06, [(CS, "is_suitable = (s_rxlev > 0.0) and (not is_barred)", "is_suitable = (s_rxlev >= 0.0) and (not is_barred)")]),
 ("Q2 Qrxlevmin quên nhân 2", T06, [(CS, "q_rxlevmin_dbm = float(q_rxlevmin_field * 2.0)", "q_rxlevmin_dbm = float(q_rxlevmin_field * 1.0)")]),
 ("Q3 Qrxlevmin nhân 2 hai lần", T06, [(CS, "q_rxlevmin_dbm = float(q_rxlevmin_field * 2.0)", "q_rxlevmin_dbm = float(q_rxlevmin_field * 4.0)")]),
 ("Q4 bỏ kiểm cellBarred", T06, [(CS, "is_suitable = (s_rxlev > 0.0) and (not is_barred)", "is_suitable = (s_rxlev > 0.0)")]),
 ("Q5 Qrxlevminoffset sai dấu", T06, [(CS, "- (q_rxlevmin_dbm + float(q_rxlevminoffset_db))", "- (q_rxlevmin_dbm - float(q_rxlevminoffset_db))")]),
 ("Q6 Pcompensation sai dấu", T06, [(CS, "        - float(p_compensation_db)" + NL, "        + float(p_compensation_db)" + NL)]),
 ("Q7 Qoffsettemp bị bỏ", T06, [(CS, "        - float(q_offsettemp_db)" + NL, NL)]),
 ("Q8 xếp hạng chọn Srxlev nhỏ nhất", T06, [(CS, "suitable_cells.sort(key=lambda x: x.s_rxlev, reverse=True)", "suitable_cells.sort(key=lambda x: x.s_rxlev, reverse=False)")]),
 ("Q9 MIB mang 6 bit thấp của SFN", T06, [(BC, "sfn_msb = (radio_frame >> 4) & 0x3F", "sfn_msb = radio_frame & 0x3F")]),
 ("Q10 UE bỏ 4 bit LSB khi suy SFN", T06, [(NB, "full_sfn = ((sfn_msb_6bit & 0x3F) << 4) | sfn_lsb_4bit", "full_sfn = (sfn_msb_6bit & 0x3F) << 4")]),
 ("Q11 chu kỳ MIB 80 -> 100 ms", T06, [(BC, "MIB_PERIOD_MS = 80", "MIB_PERIOD_MS = 100")]),
 ("Q12 chu kỳ SIB1 160 -> 200 ms", T06, [(BC, "SIB1_PERIOD_MS = 160", "SIB1_PERIOD_MS = 200")]),
 ("Q13 SIB1 hỏng làm văng ngoại lệ", T06, [(ID, 'logger.warning(f"UE {self.ue_id}: Failed to decode SIB1 from {source_id}: {e}")' + NL + "                return False",
                                            "raise")]),
 ("Q14 UE bỏ cellBarred trong MIB", T06, [(ID, 'cache["cell_barred"] = cell_barred', 'cache["cell_barred"] = "notBarred"')]),
 ("Q15 UE bỏ q-RxLevMin giải mã được, dùng -60", T06, [(ID, 'cache["q_rxlevmin_field"] = q_rxlevmin', 'cache["q_rxlevmin_field"] = -60')]),
 ("Q16 gNB bỏ q_rxlevmin_field cấu hình", T06, [(BC, "q_rxlevmin=self.q_rxlevmin_field,", "q_rxlevmin=-60,")]),
 ("Q17 gNB phát MIB luôn notBarred", T06, [(BC, "mib_val = build_default_mib(sfn_msb=sfn_msb, cell_barred=self.cell_barred)", "mib_val = build_default_mib(sfn_msb=sfn_msb)")]),
 ("Q18 UE không phát sự kiện calc", T06, [(ID, "        if self.trace_callback:" + NL + "            trace_ev = {", "        if False:" + NL + "            trace_ev = {")]),
 ("N3b (thay N3) ghi cả khung kind=phy", T3A, [(PC, '        if kind == "phy":' + NL + "            return 0", '        if False:' + NL + "            return 0")]),
 ("N8b (thay N8) mac-lte đóng khung mac-nr", T3A, [(PC, "            if proto == \"mac-lte\":" + NL + "                framed = mac_lte_rar_frame(raw_bytes)",
                                                   "            if proto == \"mac-lte\":" + NL + "                framed = mac_nr_rar_frame(raw_bytes)")]),
 ("N14 proto 'mac' không rõ RAT vẫn ghi mac-nr", T3A, [(PC, "                logger.warning(\"Ambiguous MAC protocol '%s' in TraceEvent '%s'; discarding\", proto, name)" + NL + "                return 0",
                                                      "                framed = mac_nr_rar_frame(raw_bytes)")]),
 ("R1 RRC: SIB1 cellSelectionInfo O -> M", T04, [('JSON', D5, '5', 'cellSelectionInfo', 'presence', 'M')]),
 ("R2 NGAP: UEContextReleaseCommand Cause M -> O", T04, [('JSON', D5, '92', 'Cause', 'presence', 'O')]),
 ("R3 NAS: Attach Accept TAI list M -> O", T04, [('JSON', D4, '201', 'TAI list', 'presence', 'O')]),
 ("R4 NAS: Registration Reject 5GMM cause §9.11.3.2 -> §9.11.3.99", T04, [('JSON', D5, '144', '5GMM cause', 'ts', 'TS 24.501 §9.11.3.99')]),
 ("R5 PFCP: Session Report Response Cause -> §8.2.99", T04, [('JSON', D5, '104', 'Cause', 'ts', 'TS 29.244 §8.2.99')]),
 ("R6 S1AP: E-RABSetupRequest bỏ IE MME UE S1AP ID", T04, [('JSON', D4, '259', 'MME UE S1AP ID', '__xoa__', None)]),
]


def apply_json(d, fn, stt, ie, key, val):
    p = os.path.join(d, fn); data = json.load(open(p, encoding='utf8'))
    e = data.get(stt)
    if e is None:
        return False
    if ie is None:
        e[key] = val
    else:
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
    for f in ('pytest.ini', 'radio_config.yaml', 'COVERAGE.md'): shutil.copy(os.path.join(ROOT, f), d)
    applied = True
    for m in pairs:
        if m[0] == 'JSON':
            applied = apply_json(d, *m[1:])
        else:
            path, old, new = m
            p = os.path.join(d, path); s = open(p, encoding='utf8').read()
            if old not in s: applied = False
            else: open(p, 'w', encoding='utf8').write(s.replace(old, new, 1))
        if not applied: break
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
    print(f"  [{'BẮT ĐƯỢC' if ok else 'LỌT    '}] {name:46s} -> {last}", flush=True)
    shutil.rmtree(d, ignore_errors=True)
print(f"  Tổng: test bắt được {caught}/{len(MUTS)} đột biến" + (f" ({skipped} không áp được)" if skipped else ""))
