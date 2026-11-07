"""Review 14 - đột biến cho đợt T0.2c (L), T0.5 (M), T0.3a (N). Mỗi đột biến chạy đúng file test của task đó.
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t02i_mutations.py [tiền tố, ví dụ N3]   (~6 phút)
Một đột biến có thể gồm nhiều cặp (cũ, mới) để giữ hai đầu gửi/nhận nhất quán.
Chuỗi không còn trong code -> in "KHÔNG ÁP ĐƯỢC", không tính là bắt được.
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
NL = chr(10)
PD = os.path.join('emu5g', 'protocols', 'pdcp.py')
IA = os.path.join('emu5g', 'crypto', 'nia2.py')
EA = os.path.join('emu5g', 'crypto', 'nea2.py')
KD = os.path.join('emu5g', 'crypto', 'kdf.py')
CH = os.path.join('emu5g', 'radio', 'channel.py')
CO = os.path.join('emu5g', 'collector', 'collector.py')
PC = os.path.join('emu5g', 'collector', 'pcapng.py')
T2C, T05, T3A = 'tests/test_t0_2c_pdcp.py', 'tests/test_t0_5_radio_model.py', 'tests/test_t0_3a_collector_pcap.py'
MUTS = [
 # ---- T0.2c: TS 38.323 §5.8, §5.9, §6.2.2, §6.3.4; TS 33.401 Annex B ----
 ("L1 MAC-I chỉ tính trên data, bỏ header (§5.9)", T2C, [
   (PD, "                    header + sdu_bytes," + NL, "                    sdu_bytes," + NL),
   (PD, "                    header + sdu," + NL, "                    sdu," + NL)]),
 ("L2 MAC-I không được mã hóa (§5.8)", T2C, [
   (PD, "payload_to_cipher = sdu_bytes + mac_i", "payload_to_cipher = sdu_bytes"),
   (PD, "pdu = header + ciphered_payload" + NL, "pdu = header + ciphered_payload + mac_i" + NL),
   (PD, "                    raw_payload," + NL + "                )", "                    raw_payload[:-4]," + NL + "                ) + raw_payload[-4:]")]),
 ("L3 BEARER = RB id (không trừ 1)", T2C, [(PD, "self.bearer = rb_id - 1", "self.bearer = rb_id")]),
 ("L4 MAC-I khi chưa bật integrity = ffffffff (§6.3.4)", T2C, [(PD, 'mac_i = b"\\x00\\x00\\x00\\x00"', 'mac_i = b"\\xff\\xff\\xff\\xff"')]),
 ("L5 bỏ chặn COUNT cạn 2^32-1", T2C, [(PD, "if count >= MAX_COUNT:", "if False:")]),
 ("L6 COUNT phía gửi bỏ HFN", T2C, [(PD, "return (self.tx_hfn << 12) | self.tx_sn", "return self.tx_sn")]),
 ("L7 cập nhật trạng thái nhận trước khi kiểm MAC-I", T2C, [
   (PD, "            # Deciphering: Decipher Data + MAC-I", "            self.last_rx_count = rx_count" + NL + "            # Deciphering: Decipher Data + MAC-I")]),
 ("L8 bỏ chống phát lại (SRB)", T2C, [(PD, "if rx_count in self._received_counts or rx_count <= self.last_rx_count:", "if False:")]),
 ("L9 DRB không đặt bit D/C (§6.2.2.2)", T2C, [(PD, "w = (1 << 15) | (sn & 0x0FFF)", "w = sn & 0x0FFF")]),
 ("L10 NIA2 khối thiếu dùng K1 thay K2", T2C, [(IA, "        sub_k = k2", "        sub_k = k1")]),
 ("L11 NEA2 không xóa bit thừa byte cuối", T2C, [(EA, "if rem_bits != 0:", "if False:")]),
 ("L12 NIA2 bit DIRECTION lệch vị trí", T2C, [(IA, "((direction & 1) << 26)", "((direction & 1) << 25)")]),
 ("L13 HFN phía nhận không tăng khi SN quay vòng", T2C, [(PD, "rx_hfn = last_hfn + 1", "rx_hfn = last_hfn")]),
 ("L14 K_UPenc và K_UPint đổi P0 cho nhau (A.8)", T2C, [
   (KD, "    p0 = bytes([0x05])", "    p0 = bytes([0x66])"),
   (KD, "    p0 = bytes([0x06])", "    p0 = bytes([0x05])"),
   (KD, "    p0 = bytes([0x66])", "    p0 = bytes([0x06])")]),
 # ---- T0.5: TS 38.215 §5.1.3, TR 38.901 Table 7.4.1-1, TS 38.133 ----
 ("M1 RSRQ quên hệ số 12", T05, [(CH, "rsrq_linear = s_mw / (12.0 * rssi_per_re_mw)", "rsrq_linear = s_mw / rssi_per_re_mw")]),
 ("M2 N0 luôn tính với SCS 15 kHz", T05, [(CH, "scs_hz = scs_khz * 1000.0", "scs_hz = 15000.0")]),
 ("M3 seed shadowing bỏ cell_id", T05, [(CH, 'key_bytes = f"{ue_id}|{cell_id}"', 'key_bytes = f"{ue_id}"')]),
 ("M4 LOS dùng sigma NLOS", T05, [(CH, "sigma = sigma_los_db if los else sigma_nlos_db", "sigma = sigma_nlos_db")]),
 ("M5 ngưỡng cùng kênh 1000 MHz", T05, [(CH, "threshold_mhz: float = 10.0", "threshold_mhz: float = 1000.0")]),
 ("M6 kẹp RSRQ sai cận dưới -34 dB", T05, [(CH, "max(-43.0, min(20.0, rsrq_db))", "max(-34.0, min(20.0, rsrq_db))")]),
 ("M7 shadowing bỏ base_seed", T05, [(CH, "pair_seed = (base_seed ^ (", "pair_seed = (0 ^ (")]),
 # ---- T0.3a: PLAN §2.2, §2.3, §5 ----
 ("N1 NGAP PPID mặc định 60 -> 61", T3A, [(PC, "ppid = l4_ppid if l4_ppid is not None else 60", "ppid = l4_ppid if l4_ppid is not None else 61")]),
 ("N2 bỏ kiểm raw_hex độ dài lẻ", T3A, [(CO, "if len(raw_hex) % 2 != 0:", "if False:")]),
 ("N3 ghi cả khung phy (Msg1)", T3A, [(PC, 'if kind == "phy" or "Preamble" in name or name == "PRACH Msg1" or name.startswith("Msg1"):', 'if False:')]),
 ("N4 khung bản rõ NAS không có comment plaintext", T3A, [(PC, 'comment="plaintext",', 'comment=None,')]),
 ("N5 IDB if_tsresol 10^-3 -> 10^-6", T3A, [(PC, 'b"\\x03\\x00\\x00\\x00"', 'b"\\x06\\x00\\x00\\x00"')]),
 ("N6 seq bắt đầu từ 0", T3A, [(CO, "self._next_seq = 1", "self._next_seq = 0")]),
 ("N7 bỏ giới hạn dòng 1 MiB", T3A, [(CO, "if len(buf) > MAX_LINE_BYTES:", "if False:")]),
 ("N8 MAC-LTE đóng khung mac-nr", T3A, [(PC, 'if "lte" in proto or "lte" in name.lower():', 'if False:')]),
 ("N9 CRC32c SCTP big-endian", T3A, [(PC, 'common = common[:8] + struct.pack("<I", crc)', 'common = common[:8] + struct.pack(">I", crc)')]),
 ("N10 TraceClient không kết nối lại", T3A, [(CO, "            if self._sock is None:" + NL + "                if not self._connect():",
                                              "            if self._sock is None:" + NL + "                if True:")]),
 ("N11 bỏ giới hạn số kết nối", T3A, [(CO, "if len(self._clients) >= self.max_clients:", "if False:")]),
 ("N12 S1AP PPID mặc định 18 -> 60", T3A, [(PC, "ppid = l4_ppid if l4_ppid is not None else 18", "ppid = l4_ppid if l4_ppid is not None else 60")]),
 ("N13 XnAP gửi trên PPID 27 (X2AP)", T3A, [(PC, "ppid = l4_ppid if l4_ppid is not None else 61", "ppid = l4_ppid if l4_ppid is not None else 27")]),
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
    print(f"  [{'BẮT ĐƯỢC' if ok else 'LỌT    '}] {name:48s} -> {last}", flush=True)
    shutil.rmtree(d, ignore_errors=True)
print(f"  Tổng: test bắt được {caught}/{len(MUTS)} đột biến" + (f" ({skipped} không áp được)" if skipped else ""))
