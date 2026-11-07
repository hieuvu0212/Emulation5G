"""Review 11 - đột biến nhắm vào code T0.2b mới của commit 1efb78d (I1..I14), chạy tests/test_t0_2b_air_rach.py.
Chạy: review/.venv/Scripts/python.exe review/t02f_mutations.py   (~1 phút)
Chuỗi không còn trong code -> in "KHÔNG ÁP ĐƯỢC", không tính là bắt được.
"""
import os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
A = os.path.join('emu5g', 'radio', 'air.py')
MUTS = [
 ("I1 UE bỏ kiểm tc_rnti của Msg4",
  "rx_tc_rnti is not None and self.tc_rnti is not None and rx_tc_rnti != self.tc_rnti:", "False:"),
 ("I2 Air gửi Msg4 cho cả cell, bỏ bảng TC-RNTI",
  "                target_ues = self._tc_rnti_to_ues.pop((pci, int(tc_rnti)), None)",
  "                target_ues = None"),
 ("I3 Air có clock vẫn tin slot UE khai",
  "            slot = int(self.clock.now_ms() // 1)", "            slot = int(msg.get(\"slot\", 0))"),
 ("I4 bỏ kiểm vai trò khi BROADCAST",
  "            if sender_type not in (\"gnb\", \"enb\"):\n                logger.warning(f\"Rejecting BROADCAST",
  "            if False:\n                logger.warning(f\"Rejecting BROADCAST"),
 ("I5 BROADCAST tin source_id tự khai",
  "            msg[\"source_id\"] = sender_id\n", "            pass\n"),
 ("I6 PRACH tin ue_id tự khai",
  "        ue_id = self._sock_to_entity.get(sock) or msg.get(\"ue_id\")", "        ue_id = msg.get(\"ue_id\")"),
 ("I7 dọn kết nối cũ xóa cả bản ghi mới",
  "                if curr and curr.get(\"sock\") is sock:", "                if curr:"),
 ("I8 bản tin lỗi làm chết luồng Air",
  "            try:\n                self._handle_message(sock, msg)\n            except Exception as e:\n                logger.warning(f\"Error handling message from {addr}: {e}\")",
  "            self._handle_message(sock, msg)"),
 ("I9 phát lại luôn preamble 23",
  "            new_preamble = self._rng.randint(0, 63)", "            new_preamble = 23"),
 ("I10 UE bỏ qua BI trong RAR",
  "                    self.preamble_backoff_ms = BI_TABLE_MS[bi]", "                    pass"),
 ("I11 không dọn _prach_records sau RAR",
  "            self._prach_records.pop(key, None)", "            pass"),
 ("I12 RSRP dùng fc chung, bỏ fc của cell",
  "        cell_fc = float(cell_cfg.get(\"fc_ghz\", self.fc_ghz))", "        cell_fc = self.fc_ghz"),
 ("I13 không lấy vị trí cell từ radio_config",
  "                pos = cells[entity_id].get(\"position\", [0.0, 0.0])", "                pos = [0.0, 0.0]"),
 ("I14 bỏ kiểm host 127.0.0.x",
  "        if not host.startswith(\"127.0.0.\"):", "        if False:"),
]
caught = skipped = 0
for name, old, new in MUTS:
    d = tempfile.mkdtemp()
    for x in ('emu5g', 'tests'): shutil.copytree(os.path.join(ROOT, x), os.path.join(d, x), ignore=shutil.ignore_patterns('__pycache__'))
    for f in ('pytest.ini', 'radio_config.yaml'): shutil.copy(os.path.join(ROOT, f), d)
    p = os.path.join(d, A); s = open(p, encoding='utf8').read()
    if old not in s:
        skipped += 1
        print(f"  [KHÔNG ÁP ĐƯỢC] {name}", flush=True)
        shutil.rmtree(d, ignore_errors=True); continue
    open(p, 'w', encoding='utf8').write(s.replace(old, new, 1))
    try:
        r = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-x', '-p', 'no:cacheprovider', 'tests/test_t0_2b_air_rach.py'],
                           cwd=d, capture_output=True, text=True, encoding='utf8', env=dict(os.environ, PYTHONIOENCODING='utf-8'), timeout=120)
        last = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-200:]
        ok = r.returncode != 0
    except subprocess.TimeoutExpired:
        last, ok = "treo > 120 s", True
    caught += ok
    print(f"  [{'BẮT ĐƯỢC' if ok else 'LỌT    '}] {name:44s} -> {last}", flush=True)
    shutil.rmtree(d, ignore_errors=True)
print(f"  Tổng: test bắt được {caught}/{len(MUTS)} đột biến" + (f" ({skipped} không áp được)" if skipped else ""))
