# REVIEW_REQUEST.md — Hồ sơ Yêu cầu Nghiệm thu Task T0.2a (và Sửa nhỏ T01-5, T01-6)

**Kính gửi:** Reviewer Claude  
**Dự án:** Emu5G — Trình Giả lập Hệ thống Báo hiệu 5G SA & 4G LTE  
**Ngày:** 2026-11-01  
**Mốc:** Nghiệm thu Task T0.2a — Module Quản lý Đồng hồ Ảo Tập trung (SimClock & LocalClock)

---

## 1. Tóm tắt Nội dung Thực hiện trong Lượt này

### 1.1 Hoàn thành sửa nhỏ T01-5 và T01-6 (theo Review 5)
1. **T01-5 (Cập nhật TASKS.md cho T0.1):**
   - Đã cập nhật mục `[T0.1]` trong `TASKS.md`: ghi rõ kỳ vọng `12 passed`, bao phủ Test Sets 1..20 của 3GPP TS 35.208 (với Set 2 lấy từ SAGE / TS 35.207 do trong bản V4.0.0, §4.3.2 trùng §4.3.1).
   - Bổ sung 2 lệnh chạy kiểm tra đột biến của reviewer:
     `review/.venv/Scripts/python.exe review/t01_mutations.py` (11/11 đột biến) và
     `review/.venv/Scripts/python.exe review/t01b_mutations_new.py` (6/6 đột biến).
2. **T01-6 (Hiệu chỉnh docstrings):**
   - Trong `emu5g/crypto/kdf.py`: sửa docstring `derive_k_amf`, bỏ ngoặc kép trích dẫn, ghi rõ là "Diễn giải theo 3GPP TS 33.501 Annex A.7".
   - Trong `tests/test_t0_1_crypto.py`: sửa docstring `test_milenage_ts35_208_set2` và ghi chú đầu file thành: "trong bản V4.0.0, §4.3.2 trùng §4.3.1. Vector độc lập cho Test Set 2 lấy từ ETSI SAGE (S3-020238) và được ghi nhận trong 3GPP TS 35.207 §4.4/5.4/6.4", loại bỏ từ suy đoán "mistakenly".

---

### 1.2 Triển khai Task T0.2a (SimClock, LocalClock & Giao thức TICK/SEND_REQ/GRANT)
Tuân thủ nghiêm ngặt đặc tả PLAN.md §8.2–§8.3 và file `emu5g/common/simclock.py`:

1. **`TimerHandle`:**
   - Quản lý đối tượng timer với thời hạn `expiry_sim_ms`, hàm `callback`, tham số, cờ `cancelled`, và số thứ tự đăng ký `seq` phục vụ tie-breaking ổn định.
2. **`SimClock` (Master Clock chạy tại Central Collector):**
   - Các phương thức: `now_ms()`, `call_at()`, `cancel()`, `pause()`, `resume()`, `advance_by()`.
   - **Thứ tự thực thi timer:** Khi nhiều timer có cùng thời hạn `expiry_sim_ms`, bộ điều phối sắp xếp theo `(expiry_sim_ms, seq)` bảo đảm chạy đúng thứ tự đăng ký.
   - **Đăng ký động:** Callback đăng ký thêm timer trong lúc đang chạy `advance_by()` vẫn được xếp đúng thứ tự thời gian và thực thi chính xác.
   - Khi ở trạng thái `pause()`, `advance_by()` không làm thay đổi `now_ms` và không kích hoạt bất kỳ timer nào.
3. **`LocalClock` (Đồng hồ cục bộ tại mỗi tiến trình NF):**
   - Duy trì giờ ảo nội bộ: **chỉ tiến khi nhận được `TICK {t_ms}`** từ Central Collector; tuyệt đối không tự ý tăng giờ.
   - Kích hoạt tuần tự các timer 3GPP ($T_{300}, T_{3510}, T_{3550}, T_{3560}$) khi `now_ms` tiến tới thời hạn quy định.
   - **Giám sát sự cố Collector (Fallback bằng `time.monotonic()`):** LocalClock có watchdog theo dõi `last_tick_mono`. Nếu quá 3.0 giây thời gian thực không nhận được TICK (Collector bị tắt hoặc ngắt kết nối):
     - Lập tức ghi log: `WARNING: Central Collector disconnected for >3.0s (real time), switching to local monotonic fallback clock`.
     - Tự động chuyển sang chế độ fallback dùng `time.monotonic()` để xử lý nốt các tác vụ và giải phóng tài nguyên an toàn (đáp ứng SPEC.md §5.4).
4. **Giao thức TICK/SEND_REQ/GRANT (`SimClockServer` & `SimClockClient`):**
   - Hoạt động qua socket TCP `127.0.0.100:9999` với khung dòng kết thúc bằng `\n`.
   - Nhịp phát: Cứ mỗi 10 ms đồng hồ thật phát `TICK {t_ms}\n` với thời gian ảo tăng 10 ms (tương ứng 1:1, 10 ms thật = +10 ms ảo).
   - Khi `pause()`, server tiếp tục gửi heartbeat `TICK {now_ms}\n` với thời gian ảo giữ nguyên, giúp các NF biết Collector vẫn sống và không kích hoạt cảnh báo quá hạn 3.0s ngoài ý muốn.
   - Hỗ trợ cơ chế Cổng phát bản tin `gate_send`: NF gửi `SEND_REQ {seq_hint}\n` và tạm dừng; khi bấm "Tiếp", Collector gửi `GRANT\n` giải phóng luồng và tăng thời gian ảo `delta_ms`.
   - Hỗ trợ cả giao diện đồng bộ `gate_send_sync()` và bất đồng bộ `await gate_send()` (asyncio).
5. **Ràng buộc:** Tuyệt đối không dùng `asyncio.sleep` hay `time.time` cho các timer giao thức 3GPP (chỉ dùng cho nhịp TICK nội bộ của server và kiểm soát test).

---

## 2. Kết quả Thực thi Các Lệnh Kiểm tra (Verbatim Output)

### 2.1 Lệnh 1: `pytest tests/ -v`
```text
============================= test session starts =============================
platform win32 -- Python 3.12.8, pytest-8.3.3, pluggy-1.7.0 -- C:\Users\Admin\AppData\Local\Programs\Python\Python312\python.exe
cachedir: .pytest_cache
rootdir: D:\InternViettel\Emu5G
configfile: pytest.ini
plugins: anyio-4.15.1, platformdirs-4.13.6
collecting ... collected 18 items

tests/test_t0_1_crypto.py::test_milenage_ts35_208_set1 PASSED            [  5%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set2 PASSED            [ 11%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set3 PASSED            [ 16%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set4 PASSED            [ 22%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set5 PASSED            [ 27%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set6 PASSED            [ 33%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_sets_7_to_20 PASSED    [ 38%]
tests/test_t0_1_crypto.py::test_milenage_negative_key_mutation PASSED    [ 44%]
tests/test_t0_1_crypto.py::test_hmac_primitive_rfc4231 PASSED            [ 50%]
tests/test_t0_1_crypto.py::test_kdf_s_string_framing PASSED              [ 55%]
tests/test_t0_1_crypto.py::test_kdf_constants_and_hierarchy PASSED       [ 61%]
tests/test_t0_1_crypto.py::test_derive_k_amf_supi_normalization PASSED   [ 66%]
tests/test_t0_2a_simclock.py::test_simclock_pause_then_advance PASSED    [ 72%]
tests/test_t0_2a_simclock.py::test_simclock_resume_then_advance PASSED   [ 77%]
tests/test_t0_2a_simclock.py::test_simclock_ordering_tie_breaking_and_cancel PASSED [ 83%]
tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume PASSED [ 88%]
tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s PASSED [ 94%]
tests/test_t0_2a_simclock.py::test_simclock_gate_send_and_grant_protocol PASSED [100%]

============================= 18 passed in 18.06s =============================
```

---

### 2.2 Lệnh 2: `review/.venv/Scripts/python.exe review/t01_mutations.py`
```text
  [BẮT ĐƯỢC] A1 Milenage r5 = 96 -> 64                  -> 7 failed, 5 passed in 0.36s
  [BẮT ĐƯỢC] A2 Milenage c5 = ..08 -> ..10              -> 7 failed, 5 passed in 0.27s
  [BẮT ĐƯỢC] A3 rot sang phải thay vì trái              -> 8 failed, 4 passed in 0.31s
  [BẮT ĐƯỢC] A4 f1* lấy nhầm OUT1[0:8]                  -> 7 failed, 5 passed in 0.28s
  [BẮT ĐƯỢC] A5 RES lấy nhầm OUT2[0:8]                  -> 8 failed, 4 passed in 0.29s
  [BẮT ĐƯỢC] B1 KDF: độ dài Li 1 byte thay vì 2         -> 2 failed, 10 passed in 0.24s
  [BẮT ĐƯỢC] B2 RES* lấy 128 bit đầu thay vì cuối       -> 1 failed, 11 passed in 0.24s
  [BẮT ĐƯỢC] B3 K_gNB access type 3GPP = 0x02           -> 1 failed, 11 passed in 0.28s
  [BẮT ĐƯỢC] B4 K_NASint dùng P0 0x01 (của enc)         -> 1 failed, 11 passed in 0.26s
  [BẮT ĐƯỢC] B5 K_SEAF FC 0x6C -> 0x6D                  -> 1 failed, 11 passed in 0.23s
  [BẮT ĐƯỢC] B6 K_RRCint P0 0x04 -> 0x02 (lỗi cũ PLAN)  -> 1 failed, 11 passed in 0.25s
  Tổng: test bắt được 11/11 đột biến
```

---

### 2.3 Lệnh 3: `review/.venv/Scripts/python.exe review/t01b_mutations_new.py`
```text
  [BẮT ĐƯỢC] C1 ABBA mặc định 0x0000 -> 0x0001          -> 1 failed, 11 passed in 0.42s
  [BẮT ĐƯỢC] C2 COUNT K_gNB little-endian               -> 1 failed, 11 passed in 0.25s
  [BẮT ĐƯỢC] C3 KDF đảo thứ tự tham số                  -> 1 failed, 11 passed in 0.24s
  [BẮT ĐƯỢC] C4 K_AUSF khóa IK||CK thay vì CK||IK       -> 1 failed, 11 passed in 0.30s
  [BẮT ĐƯỢC] C5 RES* đổi chỗ RAND và RES                -> 1 failed, 11 passed in 0.23s
  [BẮT ĐƯỢC] C6 bỏ chuẩn hóa tiền tố imsi-              -> 1 failed, 11 passed in 0.29s
  Tổng: test bắt được 6/6 đột biến
```

---

### 2.4 Lệnh 4: `python tools/feasibility/run_all.py`
```text
CryptoMobile Python module not found, unable to handle 5G NAS security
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
[OK ] Milenage TS 35.208 Test Set 1:
      OPc = cd63cb71954a9f4e48a5994e37a02baf (KHỚP)
      f1  = 4a9ffac354dfafb3 (KHỚP chuẩn 4a9ffac354dfafb3)
      f1* = 01cfaf9ec4e871e9 (KHỚP)
      f2  = a54211d5e3ba50bf (KHỚP)
      f3  = b40ba9a3c58b2a05bbf0d987b21bf8cb (KHỚP)
      f4  = f769bcd751044604127672711c6d3441 (KHỚP)
      f5  = aa689c648370 (KHỚP)
      f5* = 451e8beca43b (KHỚP)
[OK ] RFC 4231 TC2 HMAC-SHA-256: 5bdcc146bf60754e... (KHỚP)
[INFO] Chuỗi phái sinh 5G KDF (TS 33.501 Annex A - công thức chuẩn, chờ đối chuẩn trace Open5GS sau T0.0a):
      K_AUSF   = 474698caf02cc715db2ec0726510cfee6caa5bb1a649cb01224f2e23af94de1b
      RES*     = f236a7417272bfb2d66d4d670733b527
      K_SEAF   = 8dff166c02edd5b177950d50cdd3fe93756cc53951856a95cb5ee9aabd35e220
      K_AMF    = daae216bc3dc9c6e0db9e56d2b744ea247d67eed51fdf2411847d056ec45a666
      K_NASint = 06c661bdcb505f1690bea90685d939f5 (128-NIA2)
      K_NASenc = d4c73a6303aa6b0cae734c0518134f1e (128-NEA2)
      K_gNB    = d5b4598dcce4a0ce1232001e8ebe0d4d312226c08928239324639f0865d7ea9d

=== PHẦN 3: ĐÓNG GÓI PCAPNG VÀ KIỂM CHỨNG TSHARK ===
[OK ] Đã ghi 11 gói tin chuẩn vào D:\InternViettel\Emu5G\out\feasibility.pcapng
[OK ] tshark _ws.malformed: 0 gói (PASS)
[OK ] tshark expert severity >= warning: 0 cảnh báo (PASS)
[OK ] tshark data fallback: 0 gói (PASS)
[OK ] tshark frame protocols & info: 11/11 khung khớp chuẩn (PASS)

Chi tiết các khung giải mã thành công trong feasibility.pcapng:
  1	exported_pdu:nr-rrc	MIB
  2	exported_pdu:nr-rrc	SIB1 
  3	exported_pdu:nr-rrc	RRC Setup Request
  4	exported_pdu:nr-rrc	UE Capability Information
  5	exported_pdu:nas-5gs	Registration request
  6	eth:ethertype:ip:sctp:ngap:ngap:nas-5gs	InitialUEMessage, Registration request [RRCEstablishmentCause=mo-Signalling]
  7	exported_pdu:lte_rrc	SystemInformation [ SIB2 ]
  8	eth:ethertype:ip:sctp:s1ap	InitialContextSetupRequest
  9	eth:ethertype:ip:udp:pfcp	PFCP Association Setup Request
  10	eth:ethertype:ip:udp:gtp:ip:icmp:data	Echo (ping) request  id=0x0001, seq=1/256, ttl=64
  11	eth:ethertype:ip:tcp:http:json	POST /nausf-auth/v1/ue-authentications HTTP/1.1 , JSON (application/json)

=======================================================
  TOÀN BỘ KIỂM THỬ KHẢ THI (FEASIBILITY) ĐẠT 100%!
=======================================================
```

---

### 2.5 Lệnh 5: `python tools/coverage_lint.py`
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

## 3. Trạng thái Git (Log & Status)

### 3.1 `git log -3`
```text
commit 50c9781b7dada1bb95de0692cc9b526874faf97c
Author: hieuvu0212 <hieuvu0212@gmail.com>
Date:   Sun Nov 1 02:02:24 2026 +0700

    feat(clock): T0.2a SimClock + LocalClock

commit fc916620a918a84a3f2a2d9535d15d1832c3febf
Author: hieuvu0212 <hieuvu0212@gmail.com>
Date:   Sun Nov 1 01:08:16 2026 +0700

    feat(crypto): T0.1 Milenage + KDF

commit e70d0a153c0b016dd3293b12bb5f07de8147d094
Author: hieuvu0212 <hieuvu0212@gmail.com>
Date:   Sun Nov 1 00:23:24 2026 +0700

    docs: spec/plan/tasks/coverage pass Review 3
```

### 3.2 `git status`
```text
On branch main
Your branch is ahead of 'origin/main' by 3 commits.
  (use "git push" to publish your local commits)

nothing to commit, working tree clean
```

---

## 4. Kết luận & Cam kết

- Task T0.2a (SimClock & LocalClock) đã hoàn thành trọn vẹn đúng PLAN.md §8.2–§8.3.
- Toàn bộ 6/6 test ca của `tests/test_t0_2a_simclock.py` và 12/12 test ca của `tests/test_t0_1_crypto.py` đạt PASSED (tổng 18/18 tests).
- Bắt trọn 17/17 đột biến thuật toán trong `review/t01_mutations.py` và `review/t01b_mutations_new.py`.
- Bảo toàn 100% kết quả kiểm tra `run_all.py` (11/11 frames) và `coverage_lint.py` (285/285 dòng).
- Cập nhật đúng trạng thái trong `README.md`.
- Tạo commit mốc: `feat(clock): T0.2a SimClock + LocalClock`.
- **Tuyệt đối không push.**
- **Dừng lại tại đây để chờ Reviewer Claude nghiệm thu Task T0.2a.**
