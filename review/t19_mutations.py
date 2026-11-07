"""Review 19 - đột biến cho T1.1 (U1..U12) và nối web-collector (W12).
Mỗi đột biến chạy file test của task đó.
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t19_mutations.py [tiền tố, ví dụ T3]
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
T11 = 'tests/test_t1_1_rach_rrc_setup.py'
UR = os.path.join('emu5g', 'ue', 'rrc_conn.py')
GR = os.path.join('emu5g', 'gnb', 'rrc_conn.py')
CC = os.path.join('emu5g', 'rrc', 'nr_rrc_ccch.py')
MUTS = [
 ("U1 UE bỏ kiểm MAC CE Contention Resolution", T11, [(UR, "if not verify_contention_resolution_ce(ce_bytes, self.msg3_bytes or b\"\"):", "if False:")]),
 ("U2 T300 dài gấp đôi", T11, [(UR, "now_ms + self.t300_ms,", "now_ms + 2 * self.t300_ms,")]),
 ("U3 bỏ waitTime của RRCReject", T11, [(UR, "wait_ms = wait_time_s * 1000", "wait_ms = 0")]),
 ("U4 randomValue cố định", T11, [(CC, "    return secrets.randbits(39)", "    return 12345"), (CC, "        return rng.getrandbits(39)", "        return 12345")]),
 ("U5 CE lấy sai byte (5 byte + 00)", T11, [(CC, "return bytes(msg3_sdu[:6])", "return bytes(msg3_sdu[:5]) + b'\\x00'")]),
 ("U6 establishmentCause luôn mo-Data", T11, [(CC, "\"establishmentCause\": establishment_cause,", "\"establishmentCause\": \"mo-Data\",")]),
 ("U7 gNB RRCReject waitTime luôn 2", T11, [(GR, "encode_rrc_reject(wait_time_s=self.reject_wait_time_s)", "encode_rrc_reject(wait_time_s=2)")]),
 ("U8 UE nhận Msg4 thiếu MAC CE", T11, [(UR, "            if not ce_hex:" + NL + "                logger.warning(f\"UE {self.ue_id}: Msg4 lacks", "            if False:" + NL + "                logger.warning(f\"UE {self.ue_id}: Msg4 lacks")]),
 ("U9 UE nhận RAR của PCI khác", T11, [(UR, "if rx_pci is not None and rx_pci != self.pci:", "if False:")]),
 ("U10 UE nhận Msg4 khác TC-RNTI (mọi chỗ)", T11, [(UR, "if rx_tc is not None and self.tc_rnti is not None and rx_tc != self.tc_rnti:", "if False:", 'all')]),
 ("U11 gNB không tạo PDCP SRB1", T11, [(GR, "srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side=\"gnb\")", "srb1_pdcp = None")]),
 ("U12 T300 hết hạn không về RRC_IDLE", T11, [(UR, "            self._t300_timer_handle = None" + NL + "            self.state = STATE_RRC_IDLE", "            self._t300_timer_handle = None")]),
 ("W12 web không đăng ký listener collector", T3B, [(WA, "self.collector.add_listener(self.add_event)", "pass")]),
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
