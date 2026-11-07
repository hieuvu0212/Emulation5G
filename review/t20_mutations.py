"""Review 20 - đột biến cho T1.1 (lần 3), T1.2, T2.1, T2.2a, T2.2b, T2.2c (V1..V36).
Mỗi đột biến chạy trên bản sao trong thư mục tạm, với file test của task đó (có thể nhiều file).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t20_mutations.py [tiền tố, ví dụ V3]
Đột biến chuỗi: (path, old, new) thay lần đầu, (path, old, new, 'all') thay mọi chỗ.
Không chạy song song với pytest khác: test T2.x bind 127.0.0.5:38412, 127.0.0.8:80, 127.0.0.9:80.
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
NL = chr(10)
P = lambda *a: os.path.join('emu5g', *a)
UR, GR, ID, PC = P('ue', 'rrc_conn.py'), P('gnb', 'rrc_conn.py'), P('ue', 'idle.py'), P('collector', 'pcapng.py')
DC, FG, SU, SI = P('rrc', 'nr_rrc_dcch.py'), P('nas', 'fgmm.py'), P('nas', 'suci.py'), P('udm', 'sidf.py')
AN, GN, NC, FR = P('amf', 'n2.py'), P('gnb', 'n2.py'), P('ngap', 'codec.py'), P('common', 'framing.py')
US, UD, AU, AA, KD = P('ue', 'usim.py'), P('udm', 'ueau.py'), P('ausf', 'ue_auth.py'), P('amf', 'auth.py'), P('crypto', 'kdf.py')
SUBS = os.path.join('data', 'subscribers.yaml')
T11 = ('tests/test_t1_1_rach_rrc_setup.py',)
T12 = ('tests/test_t1_2_rrc_setup_complete.py',)
T21 = ('tests/test_t2_1_ngap_setup_init.py',)
T2A = ('tests/test_t2_2a_aka_success.py',)
T2B = ('tests/test_t2_2b_auth_failures.py',)
T2C = ('tests/test_t2_2c_suci_ecies.py',)
TAK = T2A + T2B + T2C
T06 = ('tests/test_t0_6_broadcast_s_criterion.py', 'tests/test_t0_7_r_criterion.py')
MUTS = [
 # ---- T1.1 (máy thứ hai) và T0.6
 ("V1 UE thua tranh chấp không gửi lại Msg1", T11, [(UR, "            new_preamble = self._rng.randint(0, 63)" + NL + "            self.start_connection(",
                                                    "            new_preamble = self._rng.randint(0, 63)" + NL + "            return" + NL + "            self.start_connection(")]),
 ("V2 backoff bỏ BI của RAR (luôn 0 ms)", T11, [(UR, "backoff_val = self._rng.randint(0, int(backoff_ms))", "backoff_val = 0")]),
 ("V3 UE không kiểm SRB1 trong RRCSetup", T11, [(UR, "has_srb1 = any(item.get(\"srb-Identity\") == 1 for item in srb_list)", "has_srb1 = True")]),
 ("V4 SIB1 t300 bị bỏ, dùng ms1000", T11, [(ID, "cache[\"t300\"] = sib1_inner.get(\"ue-TimersAndConstants\", {}).get(\"t300\")", "cache[\"t300\"] = \"ms1000\"")]),
 ("V5 collector đóng CE với RNTI type RA (2)", T11 + T12, [(PC, "                        rnti_type = 3", "                        rnti_type = 2")]),
 # ---- T1.2
 ("V6 RRCSetupComplete luôn tx=1", T11 + T12, [(UR, "self.send_rrc_setup_complete(tx_id=setup_decoded.get(\"tx_id\", 1))", "self.send_rrc_setup_complete(tx_id=1)")]),
 ("V7 registeredAMF có cả khi chưa có GUTI", T12, [(UR, "        if self.fiveg_guti is not None:" + NL + "            registered_amf",
                                                     "        if True:" + NL + "            registered_amf"),
                                                    (UR, "registered_amf = self.fiveg_guti.get(\"guami\")", "registered_amf = (self.fiveg_guti or {}).get(\"guami\") or {}"),
                                                    (UR, "s_tmsi = self.fiveg_guti.get(\"5g_s_tmsi\")", "s_tmsi = None")]),
 ("V8 T3510 15 s -> 10 s", T12, [(UR, "self.t3510_ms: int = 15000", "self.t3510_ms: int = 10000")]),
 ("V9 UE gửi RRCSetupComplete không qua PDCP", T12, [(UR, "pdcp_pdu = self.srb1_pdcp.send(rrc_pdu) if self.srb1_pdcp else rrc_pdu", "pdcp_pdu = rrc_pdu")]),
 ("V10 gNB bỏ giới hạn 9000 byte dedicatedNAS", T12, [(GR, "if len(dedicated_nas) > 9000:", "if False:"), (GR, "if len(rrc_bytes) > 9000:", "if False:"),
                                                      (GR, "if len(pdcp_bytes) > 9000:", "if False:"), (DC, "if len(raw_bytes) > 9000:", "if False:", 'all')]),
 ("V11 Registration Request bỏ 128-5G-IA2", T12 + T21, [(FG, "sec_cap[\"5G-IA2_128\"].set_val(1)", "sec_cap[\"5G-IA2_128\"].set_val(0)")]),
 ("V12 Registration Request ngKSI 7 -> 0", T12, [(UR, "            ngksi=7,", "            ngksi=0,")]),
 # ---- T2.1
 ("V13 AMF bỏ kiểm TAC trong NGSetup", T21, [(AN, "            valid_config = False", "            valid_config = True")]),
 ("V14 AMF nhận N2 từ IP lạ", T21, [(AN, "if client_ip not in self.allowed_gnb_ips:", "if False:")]),
 ("V15 gNB gửi InitialUE trước khi NGSetup xong", T21, [(GN, "        if not self.is_ng_setup_complete:" + NL + "            logger.info(f\"gNB: NGSetup pending",
                                                         "        if False:" + NL + "            logger.info(f\"gNB: NGSetup pending")]),
 ("V16 bỏ giới hạn kích thước khung", T21, [(FR, "if frame_len > max_len:", "if False:", 'all')]),
 ("V17 AMF nhận UL NAS với AMF-UE-NGAP-ID lạ", T21, [(AN, "            if amf_ue_id not in self.ue_contexts:", "            if False:")]),
 ("V18 InitialUE luôn mo-Data", T21, [(GN, "establishment_cause=entry.get(\"establishment_cause\", \"mo-Signalling\"),", "establishment_cause=\"mo-Data\",")]),
 # ---- T2.2a
 ("V19 HXRES* lấy 16 byte đầu (AUSF và AMF)", TAK, [(AU, "hashlib.sha256(rand_bytes + xres_star_bytes).digest()[-16:]", "hashlib.sha256(rand_bytes + xres_star_bytes).digest()[:16]"),
                                                     (AA, "hashlib.sha256(ctx.rand + res_star).digest()[-16:]", "hashlib.sha256(ctx.rand + res_star).digest()[:16]")]),
 ("V20 AUSF bỏ so RES* với XRES*", TAK, [(AU, "if not hmac.compare_digest(res_star_bytes, xres_star_bytes):", "if False:")]),
 ("V21 K_SEAF FC 0x6C -> 0x6D", TAK, [(KD, "return kdf(k_ausf, 0x6C, serving_network_name)", "return kdf(k_ausf, 0x6D, serving_network_name)")]),
 ("V22 SNN MNC 2 chữ số", TAK, [(AA, "mnc_3 = str(mnc).zfill(3)", "mnc_3 = str(mnc).zfill(2)")]),
 ("V23 UDM AMF field 8000 -> 0000 (bit tách 0)", TAK, [(SUBS, "amf: \"8000\"", "amf: \"0000\"", 'all')]),
 ("V24 T3560 6 s -> 60 s", TAK, [(AA, "t3560_ms: int = 6000,", "t3560_ms: int = 60000,")]),
 ("V25 Authentication Request giữ ngKSI 7", TAK, [(AA, "ctx.ngksi = (ctx.ngksi + 1) % 7 if ctx.ngksi < 7 else 0", "ctx.ngksi = 7")]),
 ("V26 USIM nhận SQN = SQN_MS (phát lại)", TAK, [(US, "if sqn_int <= self.sqn_ms:", "if sqn_int < self.sqn_ms:")]),
 # ---- T2.2b
 ("V27 AMF* = 8000 ở cả USIM và UDM", TAK, [(US, "amf_star = b\"\\x00\\x00\"", "amf_star = b\"\\x80\\x00\""), (UD, "amf_star = b\"\\x00\\x00\"", "amf_star = b\"\\x80\\x00\"")]),
 ("V28 AUTS dùng AK (f5) thay AK* (f5*) ở cả hai phía", TAK, [(US, "ak_star = f5star(self.k, self.opc, rand)", "ak_star = f2345(self.k, self.opc, rand)[3]"),
                                                               (UD, "ak_star = f5star(k, opc, resync_rand)", "ak_star = f2345(k, opc, resync_rand)[3]")]),
 ("V29 UDM bỏ kiểm MAC-S", TAK, [(UD, "if not hmac.compare_digest(mac_s, xmac_s):", "if False:")]),
 ("V30 UDM không đặt SQN_HE = SQN_MS", TAK, [(UD, "                sub[\"sqn\"] = sqn_ms.hex()", "                pass")]),
 ("V31 MAC failure với SUCI -> Identity Request", TAK, [(AA, "            if ctx.fiveg_guti is not None:", "            if True:")]),
 # ---- T2.2c
 ("V32 X9.63-KDF counter bắt đầu 0", TAK, [(SU, "    counter = 1", "    counter = 0")]),
 ("V33 tag ECIES tính trên eph_pub || ciphertext (cả hai phía)", TAK, [(SU, "mac_tag = hmac.new(mac_key, ciphertext, hashlib.sha256).digest()[:8]", "mac_tag = hmac.new(mac_key, eph_pub_bytes + ciphertext, hashlib.sha256).digest()[:8]"),
                                                                       (SI, "expected_mac = hmac.new(mac_key, ciphertext, hashlib.sha256).digest()[:8]", "expected_mac = hmac.new(mac_key, eph_pub_bytes + ciphertext, hashlib.sha256).digest()[:8]")]),
 ("V34 SIDF bỏ kiểm tag", TAK, [(SI, "if not hmac.compare_digest(mac_tag, expected_mac):", "if False:")]),
 ("V35 khóa tạm ECIES cố định", TAK, [(SU, "eph_priv = X25519PrivateKey.generate()", "eph_priv = X25519PrivateKey.from_private_bytes(bytes(range(32)))")]),
 ("V36 BCD số lẻ đệm 0 thay F", TAK, [(SU, "d2 = int(clean_msin[i + 1], 16) if i + 1 < len(clean_msin) else 0x0F", "d2 = int(clean_msin[i + 1], 16) if i + 1 < len(clean_msin) else 0x00")]),
 # ---- T0.6 cửa sổ 160 ms
 ("V37 đóng cửa sổ không đánh giá lại (giữ mọi ứng viên)", T06, [(ID, "            if suitable:" + NL + "                valid_candidates[cell_id] = ", "            if True:" + NL + "                valid_candidates[cell_id] = ")]),
 ("V38 cell trượt trong cửa sổ không bị xóa", T06, [(ID, "            else:" + NL + "                self._candidate_cells.pop(cell_id, None)", "            else:" + NL + "                pass")]),
 ("V39 P115: bỏ cả xóa khi barred lẫn đánh giá lại", T06, [(ID, "            if suitable:" + NL + "                valid_candidates[cell_id] = ", "            if True:" + NL + "                valid_candidates[cell_id] = "),
                                                          (ID, "                if cell_barred == \"barred\":" + NL + "                    self._candidate_cells.pop(source_id, None)",
                                                           "                if False:" + NL + "                    self._candidate_cells.pop(source_id, None)"),
                                                          (ID, "            else:" + NL + "                self._candidate_cells.pop(cell_id, None)", "            else:" + NL + "                pass")]),
]

if len(sys.argv) > 1:
    MUTS = [m for m in MUTS if m[0].split()[0] in sys.argv[1:]]
caught = skipped = 0
for name, tests, pairs in MUTS:
    d = tempfile.mkdtemp()
    for x in ('emu5g', 'tests', 'data', 'tools'):
        if os.path.isdir(os.path.join(ROOT, x)):
            shutil.copytree(os.path.join(ROOT, x), os.path.join(d, x), ignore=shutil.ignore_patterns('__pycache__'))
    for f in ('pytest.ini', 'radio_config.yaml', 'COVERAGE.md'):
        shutil.copy(os.path.join(ROOT, f), d)
    applied = True
    for m in pairs:
        path, old, new = m[:3]
        p = os.path.join(d, path); s = open(p, encoding='utf8').read()
        if old not in s:
            applied = False; break
        open(p, 'w', encoding='utf8').write(s.replace(old, new) if len(m) > 3 else s.replace(old, new, 1))
    if not applied:
        skipped += 1
        print(f"  [KHÔNG ÁP ĐƯỢC] {name}", flush=True)
        shutil.rmtree(d, ignore_errors=True); continue
    try:
        r = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-x', '-p', 'no:cacheprovider', *tests],
                           cwd=d, capture_output=True, text=True, encoding='utf8', env=dict(os.environ, PYTHONIOENCODING='utf-8'), timeout=300)
        last = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-200:]
        ok = r.returncode != 0
    except subprocess.TimeoutExpired:
        last, ok = "treo > 300 s", True
    caught += ok
    print(f"  [{'BẮT ĐƯỢC' if ok else 'LỌT    '}] {name:58s} -> {last}", flush=True)
    shutil.rmtree(d, ignore_errors=True)
print(f"  Tổng: test bắt được {caught}/{len(MUTS)} đột biến" + (f" ({skipped} không áp được)" if skipped else ""))
