# REVIEW_REQUEST.md — Hồ sơ Yêu cầu Nghiệm thu Task T0.2a theo Review 6

**Kính gửi:** Reviewer Claude  
**Dự án:** Emu5G — Trình Giả lập Hệ thống Báo hiệu 5G SA & 4G LTE  
**Ngày:** 2026-11-01  
**Mốc:** Nghiệm thu Khắc phục Toàn diện Task T0.2a theo Review 6 (SimClock, LocalClock, TICK/SEND_REQ/GRANT)  

---

## 1. Tóm tắt Nội dung Thực hiện theo Review 6 (T02-1 đến T02-7)

Toàn bộ 7 hạng mục yêu cầu từ Review 6 đã được triển khai hoàn chỉnh trong `emu5g/common/simclock.py` và `tests/test_t0_2a_simclock.py`:

| # | Hạng mục | Vấn đề & Khắc phục | Kết quả Đo nghiệm thu |
|---|---|---|---|
| **T02-1** | Luồng nhận & Dispatch Timer | Tách biệt luồng nhận socket (`_recv_thread`) và luồng chạy timer (`_dispatch_thread`) trong `SimClockClient`. Luồng nhận chỉ đẩy `TICK` vào hàng đợi `_tick_queue` và giải phóng `_pending_grants`. Luồng dispatch xử lý timer theo thứ tự FIFO và gọi callback không giữ lock socket. Khi callback timer gọi `gate_send_sync`, luồng dispatch tạm dừng trong khi luồng nhận vẫn xử lý `GRANT` bình thường, loại bỏ hoàn toàn bẫy deadlock. | **P13 đạt `True` sau 0.00 s** (< 0.5 s). |
| **T02-2** | Bọc Try/Except & Giới hạn Dòng | Bọc `try/except Exception` quanh mọi lần thực thi callback timer (ở `LocalClock`, fallback loop, và server ticker loop). Giới hạn bộ đệm dòng 1024 byte không có `\n` thì ngắt kết nối an toàn chống phình bộ nhớ. Dòng `TICK` hỏng được bỏ qua và ghi log `WARNING` thay vì làm chết luồng. | **P8 ticker master sống, giờ tăng; P9 NF luồng nhận sống, giờ tăng; P12 `now_ms=200`**. |
| **T02-3** | Cổng phát Thông suốt & Độc lập Hint | 1. **Chế độ chạy thường (`step_mode=False` và không pause):** Server tự động phản hồi `GRANT {hint}\n` ngay lập tức, không gây nghẽn bản tin.<br>2. **Chế độ từng bước (`pause` hoặc `step_mode=True`):** Xếp hàng yêu cầu `_pending_requests`. `grant(seq_hint, delta_ms=1)` gửi `GRANT {hint}\n` và gọi `SimClock.step(delta_ms)` tiến giờ ảo (mặc định +1 ms) ngay cả khi đang pause.<br>3. **Độc lập theo Hint:** Client quản lý `_pending_grants: dict[str, Event]`. GRANT A chỉ đánh thức A, không thả B.<br>4. **Bảo mật & Fallback:** `seq_hint` kiểm tra nghiêm ngặt regex `^[A-Za-z0-9_.-]{1,64}$`. Khi Collector tắt hoặc LocalClock đang fallback, `gate_send` trả `True` ngay lập tức. | **P5 tiến +10 và +1; P6 `True` sau 0.02 s (< 0.1 s); P7 A=`True`, B=`False`, server còn `['B']`; P14 `True` sau 0.00 s**; bắt được D13, D14, D15. |
| **T02-4** | Fallback Watchdog & Tái đồng bộ | 1. Watchdog chỉ vũ trang sau khi nhận `TICK` đầu tiên (`_synced=True`), tránh kích hoạt fallback nhầm khi NF khởi động trước Collector > 3 s.<br>2. Trong chế độ fallback, watchdog định kỳ quét và kích hoạt các timer đến hạn theo thời gian monotonic thực.<br>3. Khi Collector kết nối lại và gửi `TICK` có $t\_ms \ge now\_ms$, LocalClock tự động thoát fallback, cập nhật giờ ảo và ghi log `INFO`. | **P10 timer fallback chạy 1 lần; P11 `fallback=False` khi tạo trước 3.3 s, local == master**. |
| **T02-5** | Giờ ảo Đơn điệu | 1. Trong `SimClock.call_at` và `LocalClock.call_at`: kẹp thời gian đăng ký $t\_sim\_ms \ge now\_ms$ bảo đảm giờ không đi lùi.<br>2. `SimClock.advance_by` bỏ qua delta âm bảo vệ tính đơn điệu.<br>3. Bổ sung API `call_later(delay_ms, cb)` kiểm tra `delay_ms >= 0`. | **P2 callback thấy $\ge 5000$; P3 `now_ms=1000` (không đi lùi)**. |
| **T02-6** | Bổ sung Unit Test Diệt Đột biến Lọt | Bổ sung các unit test chuyên biệt trong `tests/test_t0_2a_simclock.py`: `test_d4` (biên SimClock), `test_d6` (cancel LocalClock), `test_d7` (thứ tự FIFO LocalClock cùng hạn), `test_d8` (biên TICK 5990 vs 6000), `test_d12` (grant không hint), `test_d13` (grant chọn lọc theo hint), `test_d14` (grant tiến giờ ảo), `test_d15` (xóa GRANT cũ tránh ăn thừa), `test_timer_callback_gate_send_sync_p13`, `test_call_later_and_monotonic_bounds`. | **Bắt được 15/15 đột biến trong `review/t02a_mutations.py`** (trước đây 8/15). |
| **T02-7** | Bù trễ Ticker & Đồng bộ Tài liệu | 1. Server ticker bù trễ theo mốc tuyệt đối `next_deadline += interval; sleep_t = next_deadline - time.monotonic()`, đạt tỉ lệ sim/real 1.002 ($\ge 0.99$).<br>2. Cập nhật `TASKS.md` [T0.2a]: ghi rõ 15 passed, pause $\ge 8\text{ s}$ (lý do: 8 s > 2 lần ngưỡng watchdog 3 s để đảm bảo test d không dính fallback và kiểm tra nhịp ổn định), bổ sung 2 lệnh kiểm tra của reviewer.<br>3. Cập nhật `PLAN.md` §8.2 mẫu đồng bộ và §8.3 mục 3 theo đề xuất của Review 6.<br>4. Cập nhật `README.md` trạng thái mới nhất. | **P1 tỉ lệ 1.002 ($\ge 0.99$); 100% tài liệu đồng nhất**. |

---

## 2. Kết quả Thực thi Các Lệnh Đo lường & Kiểm chứng (Verbatim Output)

### 2.1 Lệnh 1: `review/.venv/Scripts/python.exe review/t02a_mutations.py` (Đạt 15/15 Đột biến)
```text
  [BẮT ĐƯỢC] D1 SimClock bỏ kiểm pause                        -> 1 failed in 0.23s
  [BẮT ĐƯỢC] D2 SimClock bỏ kiểm cancelled                    -> 1 failed, 2 passed in 0.21s
  [BẮT ĐƯỢC] D3 SimClock cùng hạn: đăng ký sau chạy trước     -> 1 failed, 2 passed in 0.21s
  [BẮT ĐƯỢC] D4 SimClock timer đúng hạn biên trễ 1 lượt       -> 1 failed, 6 passed in 17.68s
  [BẮT ĐƯỢC] D5 LocalClock tự tăng giờ theo monotonic         -> 1 failed, 3 passed in 14.64s
  [BẮT ĐƯỢC] D6 LocalClock bỏ kiểm cancelled                  -> 1 failed, 7 passed in 17.66s
  [BẮT ĐƯỢC] D7 LocalClock cùng hạn: đăng ký sau chạy trước   -> 1 failed, 8 passed in 17.74s
  [BẮT ĐƯỢC] D8 LocalClock chạy timer trễ 1 TICK              -> 1 failed, 9 passed in 17.76s
  [BẮT ĐƯỢC] D9 LocalClock: TICK lặp lại không tính là còn sống -> 1 failed, 3 passed in 9.54s
  [BẮT ĐƯỢC] D10 watchdog ngưỡng 3.0 -> 3.6 s                 -> 1 failed, 4 passed in 18.26s
  [BẮT ĐƯỢC] D11 master ngừng heartbeat lúc pause             -> 1 failed, 3 passed in 9.86s
  [BẮT ĐƯỢC] D12 grant không gửi GRANT                        -> 1 failed, 12 passed in 19.81s
  [BẮT ĐƯỢC] D13 grant bỏ qua seq_hint (luôn lấy đầu)         -> 1 failed, 10 passed in 17.77s
  [BẮT ĐƯỢC] D14 grant không tiến giờ                         -> 1 failed, 11 passed in 17.76s
  [BẮT ĐƯỢC] D15 gate_send_sync không xóa GRANT cũ            -> 1 failed, 13 passed in 18.10s
  Tổng: test bắt được 15/15 đột biến
```

---

### 2.2 Lệnh 2: `review/.venv/Scripts/python.exe review/t02a_probes.py` (Đạt 14/14 Phép đo P1..P14)
```text
[P1] 5 s thật -> sim tăng 5010 ms / thật 5000 ms, tỉ lệ 1.002
[P2] SimClock now=5000, call_at(100), advance_by(10) -> callback thấy now_ms=[5000], sau đó now=5010
[P2] LocalClock now=5000, call_at(100), TICK 5010 -> callback thấy now_ms=[5000]
[P3] SimClock(1000).advance_by(-500) -> now_ms=1000
[P4] call_at(10), advance_by(10) -> chạy 1 lần
[P5] pause, grant(delta_ms=10) -> grant=True, now_ms 110 -> 120
[P5] pause, có timer cách 500 ms, grant() mặc định -> now_ms 120 -> 121 (PLAN: tiến tới timer gần nhất)
[P6] không pause, không ai bấm Tiếp -> gate_send_sync trả True sau 0.02 s
[P7] 2 SEND_REQ (A, B), chỉ grant A -> kết quả {'A': True, 'B': False}, còn chờ ở server: ['B']
[P8] master: 1 callback ném lỗi -> ticker còn sống=True, now_ms 310 -> 820 trong 0.5 s
[P9] NF: 1 callback ném lỗi -> luồng nhận còn sống=True, local now_ms 410 -> 910, master 910
[P10] tắt master, chờ 5 s: fallback=True, local now_ms=2093, timer +1000 ms đã chạy 1 lần
[P11] LocalClock tạo trước collector 3.3 s -> fallback=False, local now_ms=1000, master now_ms=1000
[P12] gửi 'TICK 100', 'TICK abc', 'TICK 200' -> luồng nhận sống=True, local now_ms=200
[P13] callback timer gọi gate_send_sync, collector tự GRANT -> trả True sau 0.00 s (server đã nhận/grant: True)
[P14] collector đã tắt, fallback=True -> gate_send_sync trả True sau 0.00 s
```

---

### 2.3 Lệnh 3: `pytest tests/ -v` (Đạt 28/28 tests PASSED)
```text
============================= test session starts =============================
platform win32 -- Python 3.12.8, pytest-8.3.3, pluggy-1.7.0 -- D:\InternViettel\Emu5G\review\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: D:\InternViettel\Emu5G
configfile: pytest.ini
collecting ... collected 28 items

tests/test_t0_1_crypto.py::test_milenage_ts35_208_set1 PASSED            [  3%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set2 PASSED            [  7%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set3 PASSED            [ 10%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set4 PASSED            [ 14%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set5 PASSED            [ 17%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set6 PASSED            [ 21%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_sets_7_to_20 PASSED    [ 25%]
tests/test_t0_1_crypto.py::test_milenage_negative_key_mutation PASSED    [ 28%]
tests/test_t0_1_crypto.py::test_hmac_primitive_rfc4231 PASSED            [ 32%]
tests/test_t0_1_crypto.py::test_kdf_s_string_framing PASSED              [ 35%]
tests/test_t0_1_crypto.py::test_kdf_constants_and_hierarchy PASSED       [ 39%]
tests/test_t0_1_crypto.py::test_derive_k_amf_supi_normalization PASSED   [ 42%]
tests/test_t0_2a_simclock.py::test_simclock_pause_then_advance PASSED    [ 46%]
tests/test_t0_2a_simclock.py::test_simclock_resume_then_advance PASSED   [ 50%]
tests/test_t0_2a_simclock.py::test_simclock_ordering_tie_breaking_and_cancel PASSED [ 53%]
tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume PASSED [ 57%]
tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s PASSED [ 60%]
tests/test_t0_2a_simclock.py::test_simclock_gate_send_and_grant_protocol PASSED [ 64%]
tests/test_t0_2a_simclock.py::test_d4_simclock_exact_boundary PASSED     [ 67%]
tests/test_t0_2a_simclock.py::test_d6_localclock_cancel PASSED           [ 71%]
tests/test_t0_2a_simclock.py::test_d7_localclock_same_expiry_fifo_order PASSED [ 75%]
tests/test_t0_2a_simclock.py::test_d8_localclock_exact_boundary_tick PASSED [ 78%]
tests/test_t0_2a_simclock.py::test_d13_grant_seq_hint_selective PASSED   [ 82%]
tests/test_t0_2a_simclock.py::test_d14_grant_advances_virtual_time PASSED [ 85%]
tests/test_t0_2a_simclock.py::test_d12_grant_sends_grant_when_no_hint PASSED [ 89%]
tests/test_t0_2a_simclock.py::test_d15_gate_send_sync_clears_old_grant PASSED [ 92%]
tests/test_t0_2a_simclock.py::test_timer_callback_gate_send_sync_p13 PASSED [ 96%]
tests/test_t0_2a_simclock.py::test_call_later_and_monotonic_bounds PASSED [100%]

============================= 28 passed in 18.87s =============================
```

---

### 2.4 Lệnh 4: `review/.venv/Scripts/python.exe review/t01_mutations.py` (Đạt 11/11 Đột biến)
```text
  [BẮT ĐƯỢC] A1 Milenage r5 = 96 -> 64                  -> 7 failed, 5 passed in 0.70s
  [BẮT ĐƯỢC] A2 Milenage c5 = ..08 -> ..10              -> 7 failed, 5 passed in 0.33s
  [BẮT ĐƯỢC] A3 rot sang phải thay vì trái              -> 8 failed, 4 passed in 0.35s
  [BẮT ĐƯỢC] A4 f1* lấy nhầm OUT1[0:8]                  -> 7 failed, 5 passed in 0.37s
  [BẮT ĐƯỢC] A5 RES lấy nhầm OUT2[0:8]                  -> 8 failed, 4 passed in 0.34s
  [BẮT ĐƯỢC] B1 KDF: độ dài Li 1 byte thay vì 2         -> 2 failed, 10 passed in 0.28s
  [BẮT ĐƯỢC] B2 RES* lấy 128 bit đầu thay vì cuối       -> 1 failed, 11 passed in 0.30s
  [BẮT ĐƯỢC] B3 K_gNB access type 3GPP = 0x02           -> 1 failed, 11 passed in 0.23s
  [BẮT ĐƯỢC] B4 K_NASint dùng P0 0x01 (của enc)         -> 1 failed, 11 passed in 0.26s
  [BẮT ĐƯỢC] B5 K_SEAF FC 0x6C -> 0x6D                  -> 1 failed, 11 passed in 0.25s
  [BẮT ĐƯỢC] B6 K_RRCint P0 0x04 -> 0x02 (lỗi cũ PLAN)  -> 1 failed, 11 passed in 0.28s
  Tổng: test bắt được 11/11 đột biến
```

---

### 2.5 Lệnh 5: `review/.venv/Scripts/python.exe review/t01b_mutations_new.py` (Đạt 6/6 Đột biến)
```text
  [BẮT ĐƯỢC] C1 ABBA mặc định 0x0000 -> 0x0001          -> 1 failed, 11 passed in 0.25s
  [BẮT ĐƯỢC] C2 COUNT K_gNB little-endian               -> 1 failed, 11 passed in 0.26s
  [BẮT ĐƯỢC] C3 KDF đảo thứ tự tham số                  -> 1 failed, 11 passed in 0.28s
  [BẮT ĐƯỢC] C4 K_AUSF khóa IK||CK thay vì CK||IK       -> 1 failed, 11 passed in 0.24s
  [BẮT ĐƯỢC] C5 RES* đổi chỗ RAND và RES                -> 1 failed, 11 passed in 0.26s
  [BẮT ĐƯỢC] C6 bỏ chuẩn hóa tiền tố imsi-              -> 1 failed, 11 passed in 0.26s
  Tổng: test bắt được 6/6 đột biến
```

---

### 2.6 Lệnh 6: `review/.venv/Scripts/python.exe tools/feasibility/run_all.py` (Đạt 11/11 Khung tin PASS)
```text
=== PHẦN 1: KIỂM THỬ MÃ HÓA / GIẢI MÃ BẢN TIN (pycrate) ===
[OK ] NR MIB: 3 byte, re-encode == 4b6604...
[OK ] NR SIB1: 74 byte, re-encode == 6c8115901040040200000200000020300884001208206490828018000031...
[OK ] NR RRCSetupRequest: 6 byte, re-encode == 1b4b4b4b4b46...
[OK ] NR UECapabilityInformation: 18 byte, re-encode == 4c8203800000e0100001001014400004d000...
[OK ] 5GS Registration Request: 23 byte, parse err=0, hex=7e004179000d0100f1100000000000000000102e02f0f0
[OK ] NGAP InitialUEMessage: 70 byte, re-encode == 000f404200000500550002000100260018177e004179000d0100f1100000...
[OK ] LTE SIB2: 25 byte, re-encode == 00000c61bf6c8160ca0a700200000801817f65ab96d0c2c1c0...
[OK ] S1AP InitialContextSetupRequest: 101 byte, re-encode == 000900610000060000000200010008000200010042000a1805f5e1006002...

=== PHẦN 2: KIỂM THỬ THUẬT TOÁN MẬT MÃ (TS 35.208 & KDF) ===
[OK ] Milenage TS 35.208 Test Set 1: OPc, f1, f1*, f2, f3, f4, f5, f5* (KHỚP 100%)
[OK ] RFC 4231 TC2 HMAC-SHA-256: (KHỚP)
[INFO] Chuỗi phái sinh 5G KDF (TS 33.501 Annex A - công thức chuẩn, chờ đối chuẩn trace Open5GS sau T0.0a)

=== PHẦN 3: ĐÓNG GÓI PCAPNG VÀ KIỂM CHỨNG TSHARK ===
[OK ] Đã ghi 11 gói tin chuẩn vào D:\InternViettel\Emu5G\out\feasibility.pcapng
[OK ] tshark _ws.malformed: 0 gói (PASS)
[OK ] tshark expert severity >= warning: 0 cảnh báo (PASS)
[OK ] tshark data fallback: 0 gói (PASS)
[OK ] tshark frame protocols & info: 11/11 khung khớp chuẩn (PASS)
=======================================================
  TOÀN BỘ KIỂM THỬ KHẢ THI (FEASIBILITY) ĐẠT 100%!
=======================================================
```

---

### 2.7 Lệnh 7: `review/.venv/Scripts/python.exe tools/coverage_lint.py` (Đạt 285/285 Dòng COVERAGE)
```text
=== KẾT QUẢ KIỂM TRA ĐỘ PHỦ (COVERAGE LINT - REVIEW 2) ===
Tổng số bản tin / sự kiện riêng biệt: 285
[PASS] 100% các dòng đều đủ 8 cột chuẩn!
[PASS] 0 dòng gộp bản tin trong cột tên (100% bản tin đơn lẻ)!
[PASS] 100% tên dissector đều hợp lệ trong Wireshark 4.6.9!
[PASS] 100% cột Frame tham chiếu hợp lệ (không có số frame bịa trước khi bắt trace)!
[PASS] Không có mục 3GPP trần nào bị gán mâu thuẫn!

=> COVERAGE.md HOÀN TOÀN HỢP LỆ VÀ ĐẠT 100% TIÊU CHUẨN REVIEW 2!
```

---

## 3. Trạng thái Git & Commit

- **Tên commit MỚI (không amend):** `fix(clock): T0.2a theo Review 6`
- **Quy tắc tuân thủ:** Tuyệt đối **KHÔNG PUSH** lên remote. Dừng chờ Reviewer Claude nghiệm thu tại Review 7.
