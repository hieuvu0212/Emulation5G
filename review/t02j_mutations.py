"""Review 15 - đột biến nhắm vào phần sửa của Review 14 (O1..O16), mỗi cái chạy file test của task đó.
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t02j_mutations.py [tiền tố, ví dụ O3]   (~4 phút)
Chuỗi không còn trong code -> in "KHÔNG ÁP ĐƯỢC", không tính là bắt được.
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
NL = chr(10)
PD = os.path.join('emu5g', 'protocols', 'pdcp.py')
CH = os.path.join('emu5g', 'radio', 'channel.py')
CO = os.path.join('emu5g', 'collector', 'collector.py')
PC = os.path.join('emu5g', 'collector', 'pcapng.py')
T2C, T05, T3A = 'tests/test_t0_2c_pdcp.py', 'tests/test_t0_5_radio_model.py', 'tests/test_t0_3a_collector_pcap.py'
MUTS = [
 ("O1 TraceClient bỏ sự kiện khi sendall lỗi", T3A, [(CO, "                    pending_event = event" + NL, "                    pending_event = None" + NL)]),
 ("O2 resolve_ip quay lại hash()", T3A, [(PC, 'octet = 30 + (zlib.crc32(key.encode("utf-8")) % 60)', 'octet = 30 + (abs(hash(key)) % 60)')]),
 ("O3 không kiểm l4 là 127.0.0.x", T3A, [(PC, 'if len(ip_parts) != 4 or ip_parts[0] != "127" or ip_parts[1] != "0" or ip_parts[2] != "0":', 'if len(ip_parts) != 4:')]),
 ("O4 l4 sai không bỏ sự kiện mà dùng tên", T3A, [(PC, "logger.warning(\"Invalid untrusted l4.src '%s', discarding event\", l4[\"src\"])" + NL + "                    return 0",
                                                  "src_ip = resolve_ip(event.get(\"src\", \"\")); parsed = (src_ip, None)")]),
 ("O5 TCP seq không tăng theo payload", T3A, [(PC, "self._tcp_flows[flow_key] = (seq + payload_len) & 0xFFFFFFFF", "self._tcp_flows[flow_key] = seq")]),
 ("O6 TCP ack không theo chiều ngược", T3A, [(PC, "ack = self._tcp_flows.get(rev_key, 1)", "ack = 1")]),
 ("O7 RRC thiếu channel vẫn ghi với tên proto", T3A, [(PC, "            if not channel:" + NL, "            if False:" + NL),
                                                      (PC, "            dissector = channel" + NL, "            dissector = channel or proto" + NL)]),
 ("O8 proto lạ vẫn ghi Exported PDU", T3A, [(PC, "logger.warning(\"Unrecognized protocol '%s' in TraceEvent '%s'; discarding\", proto, name)" + NL + "        return 0",
                                            "self.write_pkt(LINKTYPE_WIRESHARK_UPPER_PDU, exported_pdu(proto or 'data', raw_bytes), ts_ms=ts_ms)" + NL + "        return 1")]),
 ("O9 measure bỏ qua shadowing.enabled", T05, [(CH, "        if shadowing_enabled:" + NL, "        if False:" + NL)]),
 ("O10 measure tính nhiễu cả cell khác tần", T05, [(CH, 'if is_co_channel(fc, cell_meta[other_id]["fc_ghz"]):', 'if True:')]),
 ("O11 measure SCS cố định 30 kHz", T05, [(CH, 'scs = float(c_data.get("scs_khz", 30.0))', 'scs = 30.0')]),
 ("O12 measure không kẹp RSRQ", T05, [(CH, "            clamp=True," + NL, "            clamp=False," + NL)]),
 ("O13 measure bỏ qua load trong config", T05, [(CH, '    load = float(channel_cfg.get("load", 1.0))', '    load = 1.0')]),
 ("O14 measure bỏ qua noise_figure_db", T05, [(CH, '    noise_figure_db = float(channel_cfg.get("noise_figure_db", 7.0))', '    noise_figure_db = 7.0')]),
 ("O15 measure shadowing bỏ seed config", T05, [(CH, '    seed = int(shadowing_cfg.get("seed", 20261031))', '    seed = 20261031')]),
 ("O16 DRB nhận D/C=0 như dữ liệu", T2C, [(PD, "if not (hdr_val & 0x8000):", "if False:")]),
]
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
    for path, old, new in pairs:
        p = os.path.join(d, path); s = open(p, encoding='utf8').read()
        if old not in s: applied = False; break
        open(p, 'w', encoding='utf8').write(s.replace(old, new, 1))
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
