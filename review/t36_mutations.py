"""Review 36 - đột biến cho T2.5a, T2.5b, T2.6 (K1..K20).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t36_mutations.py [tiền tố, ví dụ K3] [--all] [--root THƯ_MỤC]
--all: chạy cả tests/ (-m "not slow") thay cho test T2.5a, T2.5b, T2.6.
--root: chạy trên bản sao khác (ví dụ snapshot git archive của một commit).
--deselect NODEID: bỏ một test (Review 37: test luôn đỏ làm mọi đột biến "bị bắt").
Không chạy song song với pytest khác: test T2.x bind 127.0.0.5:38412, 127.0.0.8:80, 127.0.0.9:80.
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if '--root' in sys.argv:
    ROOT = os.path.abspath(sys.argv[sys.argv.index('--root') + 1])
GR = os.path.join('emu5g', 'gnb', 'rrc_conn.py')
T24 = ('tests/test_t2_5a_ue_capability.py', 'tests/test_t2_5b_registration_e2e.py', 'tests/test_t2_6_edge_cases.py')
UR = os.path.join('emu5g', 'ue', 'rrc_conn.py'); UN = os.path.join('emu5g', 'ue', 'nas.py')
AR = os.path.join('emu5g', 'amf', 'registration.py'); AA = os.path.join('emu5g', 'amf', 'auth.py')
UD = os.path.join('emu5g', 'udm', 'ueau.py'); FG = os.path.join('emu5g', 'nas', 'fgmm.py')
MUTS = [
 ("K1 gNB gửi Enquiry trước AS SMC", [(GR, 'if not ctx.get("as_security_active"):\n            logger.error(\n                f"gNB {self.cell_id}: Cannot send UECapabilityEnquiry', 'if False:\n            logger.error(\n                f"gNB {self.cell_id}: Cannot send UECapabilityEnquiry')]),
 ("K2 UE trả Enquiry trước AS SMC", [(UR, 'if decoded_enquiry is not None:\n                    logger.warning(', 'if decoded_enquiry is not None:\n                    self._handle_ue_capability_enquiry(decoded_enquiry)\n                    logger.warning(')]),
 ("K3 gNB nhận Information trước AS SMC", [(GR, 'if not ctx.get("as_security_active"):\n                logger.warning(\n                    f"gNB {self.cell_id}: Received UECapabilityInformation before', 'if False:\n                logger.warning(\n                    f"gNB {self.cell_id}: Received UECapabilityInformation before')]),
 ("K4 bỏ giới hạn kích thước năng lực", [(GR, 'if len(pdcp_bytes) > 65600:', 'if len(pdcp_bytes) > 10**9:'), (GR, 'if len(rrc_bytes) > 65536:', 'if len(rrc_bytes) > 10**9:'), (GR, 'if len(rrc_bytes) > 65536:', 'if len(rrc_bytes) > 10**9:')]),
 ("K5 gNB không gửi UERadioCapabilityInfoIndication", [(GR, 'if self.n2_client:\n                loop = getattr(self.n2_client, "_loop", None)\n                coro = self.n2_client.send_ue_radio_capability_info_indication(', 'if False:\n                loop = getattr(self.n2_client, "_loop", None)\n                coro = self.n2_client.send_ue_radio_capability_info_indication(')]),
 ("K6 RRCReconfiguration không mang NAS", [(GR, 'dedicated_nas_list=[ctx["nas_pdu"]],', 'dedicated_nas_list=None,')]),
 ("K7 gNB nhận ReconfigurationComplete không chờ", [(GR, 'if ctx.get("reconfiguration_pending") and decoded_reconf_comp.get("tx_id") == ctx.get("reconfiguration_tx_id", 1):', 'if True:')]),
 ("K8 UE nhận Accept bản rõ ở tầng RRC", [(UR, 'if sec_hdr == 0:', 'if False:')]),
 ("K9 5G-TMSI tuần tự", [(AR, 'val = secrets.randbits(32)', 'val = len(self.allocated_tmsis) + 1')]),
 ("K10 T3512 60 phút", [(FG, 't3512["Value"].set_val(t3512_value)', 't3512["Value"].set_val(t3512_value + 1)')]),
 ("K11 AMF không dừng T3550 khi nhận Complete", [(AR, '                    self.clock.cancel(ctx.t3550_handle)\n                except Exception:\n                    pass\n            ctx.t3550_handle = None', '                    pass\n                except Exception:\n                    pass\n            ctx.t3550_handle = None')]),
 ("K12 AMF không chuyển REGISTERED khi nhận Complete", [(AR, 'ctx.state = "5GMM-REGISTERED"', 'pass')]),
 ("K13 UE không lưu trạng thái REGISTERED", [(UN, '            self.state = "5GMM-REGISTERED"\n', '            pass\n')]),
 ("K14 404 thành cause #111", [(AA, 'build_registration_reject(cause=3)', 'build_registration_reject(cause=111)')]),
 ("K15 AMF không thử AUSF dự phòng", [(AA, 'candidate_urls.append(self.secondary_ausf_url)', 'pass')]),
 ("K16 UDM log SUPI đầy đủ", [(UD, 'logger.info(f"UDM: Subscriber {masked} not found")', 'logger.info(f"UDM: Subscriber {supi} not found")')]),
 ("K17 UE SRB2 dùng BEARER 2", [(UR, 'self.srb2_pdcp = PdcpEntity(rb_id=2, is_srb=True, entity_side="ue")', 'self.srb2_pdcp = PdcpEntity(rb_id=3, is_srb=True, entity_side="ue")')]),
 ("K18 UE bỏ qua Registration Reject cause", [(UN, 'self.last_registration_reject_cause = cause', 'self.last_registration_reject_cause = 3')]),
 ("K19 AUSF timeout 60 s", [(AA, 'timeout_client = aiohttp.ClientTimeout(total=5.0)', 'timeout_client = aiohttp.ClientTimeout(total=60.0)')]),
 ("K20 UE không lập SRB2", [(UR, 'if 2 in srb_ids and getattr(self, "srb2_pdcp", None) is None:', 'if False:')]),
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
