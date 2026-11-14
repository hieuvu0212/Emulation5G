"""Review 38/39 - đột biến cho Review 37 phần A và T3.1 (L1..L20).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t38_mutations.py [tiền tố, ví dụ L3] [--all] [--root THƯ_MỤC]
--all: chạy cả tests/ (-m "not slow") thay cho test T3.1, T2.6, T1.1, T0.2b.
--root: chạy trên bản sao khác (ví dụ snapshot git archive của một commit).
--deselect NODEID: bỏ một test (Review 37: test luôn đỏ làm mọi đột biến "bị bắt").
Không chạy song song với pytest khác: test T2.x bind 127.0.0.5:38412, 127.0.0.8:80, 127.0.0.9:80.
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if '--root' in sys.argv:
    ROOT = os.path.abspath(sys.argv[sys.argv.index('--root') + 1])
GR = os.path.join('emu5g', 'gnb', 'rrc_conn.py')
T24 = ('tests/test_t3_1_pfcp_session.py', 'tests/test_t2_6_edge_cases.py', 'tests/test_t1_1_rach_rrc_setup.py', 'tests/test_t0_2b_air_rach.py')
SN = os.path.join('emu5g', 'smf', 'n4.py'); UN4 = os.path.join('emu5g', 'upf', 'n4.py'); RU = os.path.join('emu5g', 'upf', 'rules.py')
SC = os.path.join('emu5g', 'scenarios', 'registration.py'); PC = os.path.join('emu5g', 'pfcp', 'codec.py')
UR = os.path.join('emu5g', 'ue', 'rrc_conn.py'); UN = os.path.join('emu5g', 'ue', 'nas.py')
AR = os.path.join('emu5g', 'amf', 'registration.py'); AA = os.path.join('emu5g', 'amf', 'auth.py')
UD = os.path.join('emu5g', 'udm', 'ueau.py'); FG = os.path.join('emu5g', 'nas', 'fgmm.py')
MUTS = [
 ("L1 UPF không kiểm association", [(UN4, 'if sender_id not in self.associated_nodes and peer_ip not in self.associated_nodes:', 'if False:')]),
 ("L2 UPF không trả response cũ khi trùng seq (Session Est)", [(UN4, 'if cache_key in self.retrans_cache:\n            logger.info(\n                "Resending cached Session Establishment', 'if False:\n            logger.info(\n                "Resending cached Session Establishment')]),
 ("L3 SMF gửi lại với seq mới", [(SN, 'self._send(payload, msg_name)', 'self._send(build_payload_func(self._next_seq()), msg_name)')]),
 ("L4 SMF không gửi lại", [(SN, 'for attempt in range(self.n1 + 1):', 'for attempt in range(1):')]),
 ("L5 SEID header của Request khác 0", [(SN, 'seid=0,  # 0 in Request per §7.2.2.4.2', 'seid=cp_seid,')]),
 ("L6 FAR DL là FORW thay BUFF", [(SN, '"apply_action": {"BUFF": 1},', '"apply_action": {"FORW": 1},')]),
 ("L7 PDR UL không đặt CH", [(SN, '"choose_fteid": True,', '"choose_fteid": False,')]),
 ("L8 Recovery Time Stamp theo Unix", [(SN, 'self.recovery_time_stamp = unix_to_ntp(time.time())', 'self.recovery_time_stamp = int(time.time())')]),
 ("L9 bỏ giới hạn PDR", [(RU, 'MAX_PDRS_PER_SESSION = 16', 'MAX_PDRS_PER_SESSION = 10**6')]),
 ("L10 SEID lạ trả cause 1", [(UN4, 'cause=CAUSE_SESSION_CONTEXT_NOT_FOUND,', 'cause=CAUSE_REQUEST_ACCEPTED,')]),
 ("L11 UPF cấp cùng TEID mọi phiên", [(UN4, 'self._next_teid += 1', 'pass')]),
 ("L12 UPF cấp cùng UP SEID mọi phiên", [(UN4, 'self._next_up_seid += 1', 'pass')]),
 ("L13 kịch bản bỏ kiểm bản tin đang bay trên Air", [(SC, 'air_in_flight = air_proc.has_messages_in_flight() if air_proc is not None else False', 'air_in_flight = False')]),
 ("L14 timer tranh chấp trở lại 2000 ms", [(UR, 'self.rach_controller.ra_contention_resolution_timer_ms = rach_timer', 'self.rach_controller.ra_contention_resolution_timer_ms = max(self.t300_ms + 1000, 64)')]),
 ("L15 thử ngược: bỏ nhánh FakeAirClient", [(UR, 'if type(self.air_client).__name__ == "FakeAirClient" and self.t300_ms != 1000:', 'if False:')]),
 ("L16 tắt timeout SBI giờ ảo", [(AA, 'self.clock.now_ms() + 5000,', 'self.clock.now_ms() + 500000,')]),
 ("L17 thử ngược: bỏ lời gọi IdAllocator (Review 39)", [(UN4, 'self.up_seid_allocator.allocate()\n            self.teid_allocator.allocate()', 'pass\n            pass')]),
 ("L18 bộ đệm response hết hạn ngay (Review 39)", [(UN4, 'self.cache_timeout_ms: int = 700', 'self.cache_timeout_ms: int = 0')]),
 ("L19 không xóa phiên khi peer association lại (Review 39)", [(UN4, 'if peer_node_id in self.associated_nodes or peer_ip in self.associated_peers:', 'if False:')]),
 ("L20 nhận datagram dài hơn độ dài header (Review 39)", [(PC, 'if len(data) != expected_len:', 'if len(data) < expected_len:')]),
]

DESEL = [sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == '--deselect']
args = [a for a in sys.argv[1:] if not a.startswith('--') and os.path.abspath(a) != ROOT and a not in DESEL]
tests = ('tests',) if '--all' in sys.argv else T24
if args:
    MUTS = [m for m in MUTS if m[0].split()[0] in args]
caught = skipped = 0
for name, pairs in MUTS:
    d = tempfile.mkdtemp()
    for x in ('emu5g', 'tests', 'data', 'tools'):
        if os.path.isdir(os.path.join(ROOT, x)):
            shutil.copytree(os.path.join(ROOT, x), os.path.join(d, x), ignore=shutil.ignore_patterns('__pycache__'))
    for f in ('pytest.ini', 'radio_config.yaml', 'COVERAGE.md'):
        shutil.copy(os.path.join(ROOT, f), d)
    applied = True
    for path, old, new in pairs:
        p = os.path.join(d, path); s = open(p, encoding='utf8').read()
        if old not in s:
            applied = False; break
        open(p, 'w', encoding='utf8').write(s.replace(old, new, 1))
    if not applied:
        skipped += 1
        print(f"  [KHÔNG ÁP ĐƯỢC] {name}", flush=True)
        shutil.rmtree(d, ignore_errors=True); continue
    try:
        r = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-x', '-rf', '-p', 'no:cacheprovider', '-m', 'not slow', *tests, *[x for d in DESEL for x in ('--deselect', d)]],
                           cwd=d, capture_output=True, text=True, encoding='utf8', env=dict(os.environ, PYTHONIOENCODING='utf-8'), timeout=400)
        last = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-200:]
        failed = [l.split(' ')[1].split('::')[-1] for l in r.stdout.splitlines() if l.startswith('FAILED ')]
        last += f"  [{', '.join(failed)}]" if failed else ''
        ok = r.returncode != 0
    except subprocess.TimeoutExpired:
        last, ok = "treo > 400 s", True
    caught += ok
    print(f"  [{'BẮT ĐƯỢC' if ok else 'LỌT    '}] {name:50s} -> {last}", flush=True)
    shutil.rmtree(d, ignore_errors=True)
print(f"  Tổng: test bắt được {caught}/{len(MUTS)} đột biến" + (f" ({skipped} không áp được)" if skipped else ""))
