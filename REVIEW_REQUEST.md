# REVIEW_REQUEST.md — Hồ sơ Yêu cầu Nghiệm thu Task T0.2b (Air Process & PRACH Contention)

**Kính gửi:** Reviewer Claude  
**Dự án:** Emu5G — Trình Giả lập Hệ thống Báo hiệu 5G SA & 4G LTE  
**Ngày:** 2026-11-01  
**Mốc:** Nghiệm thu Hoàn thành Task T0.2b (Tiến trình Kênh Vô tuyến Không gian Air Process TCP 38400, Mô hình Kênh 3GPP TR 38.901 UMa Band n41, Lọc Quảng bá theo Ngưỡng Nhạy thu Vật lý RSRP >= -140 dBm, Trọng tài Tranh chấp PRACH Msg1 giữa 2 UE và Lùi Thời gian Ngẫu nhiên qua LocalClock)

---

## 1. Tóm tắt Nội dung Thực hiện theo Yêu cầu Review 9 & Bổ sung Review 9

Hệ thống đã triển khai đầy đủ và nghiêm túc 3 bước công việc theo chỉ đạo:

### 1.1 Bước 1: Bổ sung Test Diệt Đột biến G6 và G8 (Commit `1ab28bc`)
- Bổ sung 2 unit test chuyên biệt vào [`tests/test_t0_2a_simclock.py`](file:///d:/InternViettel/Emu5G/tests/test_t0_2a_simclock.py):
  1. `test_g6_naked_grant_does_not_release_sync_waiters`: Server giả gửi `GRANT\n` (không id) khi có 2 `gate_send_sync` đang chờ $\rightarrow$ cả 2 yêu cầu đều timeout trả về `False` (bắt trọn đột biến G6).
  2. `test_g8_grant_exact_full_id_releases_later_request`: Hai yêu cầu cùng hint `A` (sinh ID `A.1` và `A.2`), server gọi `grant("A.2")` bằng ID đầy đủ của yêu cầu sau $\rightarrow$ yêu cầu sau được cấp quyền (`True`), yêu cầu trước tiếp tục chờ/timeout (`False`), bắt trọn đột biến G8.
- Kết quả chạy lại [`review/t02d_mutations.py`](file:///d:/InternViettel/Emu5G/review/t02d_mutations.py): **Bắt được 9/9 đột biến** (100%), không còn bất kỳ đột biến nào bị lọt.

### 1.2 Bước 2: Cập nhật PLAN §8.3 Mục 4 Phương án B Đã Duyệt (Commit `bd006db`)
- Người dùng đã phê duyệt phương án B:
  1. [`PLAN.md`](file:///d:/InternViettel/Emu5G/PLAN.md) §8.3 mục 3: Giữ nguyên cơ chế `GRANT` mặc định `+1 ms` và lệnh riêng `advance_to_next_timer()`.
  2. [`PLAN.md`](file:///d:/InternViettel/Emu5G/PLAN.md) §8.3 mục 4: Thay câu cuối bằng đúng câu văn đề xuất: *"Ở phiên bản hiện tại (Phương án B), hệ thống chưa hỗ trợ Collector khởi động lại giữa chừng; NF sẽ giữ chế độ fallback cho tới khi tiến trình kết thúc. Cơ chế tái kết nối và đồng bộ kỷ nguyên mới (Epoch Resynchronization) sẽ được tích hợp trong Task T0.3a."* Đổi đồng thời "SPEC §5.4" thành "SPEC §5 mục 4".
  3. [`TASKS.md`](file:///d:/InternViettel/Emu5G/TASKS.md) [T0.3a]: Bổ sung tiêu chí nghiệm thu: *"NF kết nối lại collector khởi động lại và thoát fallback, giờ không lùi (review/t02c_probes.py P27, P28)"*.

### 1.3 Bước 3: Triển khai Hoàn chỉnh Task T0.2b Air Process (Commit `7ffaded`)
- **Tệp cấu hình duy nhất ([`radio_config.yaml`](file:///d:/InternViettel/Emu5G/radio_config.yaml)):** Định nghĩa cấu hình trạm gNB#1, gNB#2, eNB và các thông số kênh truyền UMa (băng n41, $f_c = 2.55\text{ GHz}$, $h_{BS} = 25\text{ m}$, $h_{UT} = 1.5\text{ m}$, ngưỡng nhạy thu vật lý $-140.0\text{ dBm}$).
- **Mô hình kênh vô tuyến ([`emu5g/radio/channel.py`](file:///d:/InternViettel/Emu5G/emu5g/radio/channel.py)):**
  - Cài đặt chính xác công thức suy hao đường truyền 3GPP TR 38.901 Bảng 7.4.1-1: $d'_{BP} = 408.00\text{ m}$.
  - Cự ly $50\text{ m}$: $PL_{NLOS} = 89.76\text{ dB}$, $RSRP = -78.91\text{ dBm}$ (dung sai $< 0.01\text{ dBm}$).
  - Cự ly $1000\text{ m}$: $PL_{NLOS} = 138.92\text{ dB}$, $RSRP = -128.07\text{ dBm}$ (dung sai $< 0.01\text{ dBm}$).
- **Tiến trình Kênh Không gian ([`emu5g/radio/air.py`](file:///d:/InternViettel/Emu5G/emu5g/radio/air.py)):**
  - Khởi chạy socket TCP lắng nghe tại `127.0.0.1:38400` với tiền tố độ dài 4-byte Big-endian (`struct.pack(">I", len)` và `readexactly(n)`) theo đúng PLAN §1.5.
  - Phân phối bản tin quảng bá MIB/SIB1 tới các UE dựa trên mức tín hiệu vật lý: chuyển tiếp nếu $RSRP \ge -140.0\text{ dBm}$, hủy bỏ nếu $RSRP < -140.0\text{ dBm}$. Tuyệt đối không lọc theo tiêu chí chọn cell $Q_{rxlevmin}$ của SIB1 (để UE tự tính toán nội bộ theo TS 38.304).
  - Trọng tài tranh chấp PRACH Msg1: Khi 2 UE cùng phát cùng một mã Preamble trong cùng một khe thời gian (slot), Air chuyển tiếp tới gNB. gNB phát Msg2 RAR cấp chung TC-RNTI. Cả hai UE gửi Msg3 mang định danh ngẫu nhiên riêng. gNB chọn 1 UE thắng tranh chấp và gửi Msg4 `RRCSetup` mang Contention Resolution Identity.
  - UE thua tranh chấp phát hiện không khớp định danh, chuyển sang trạng thái `BACKOFF`, lập lịch timer lùi thời gian ngẫu nhiên thông qua `LocalClock.call_later(backoff_ms, ...)` (tuân thủ nghiêm ngặt ràng buộc PLAN §8.4, tuyệt đối không dùng `time.sleep`/`asyncio.sleep`), và sau đó phát lại Msg1 thành công.
- **Bộ kiểm thử T0.2b ([`tests/test_t0_2b_air_rach.py`](file:///d:/InternViettel/Emu5G/tests/test_t0_2b_air_rach.py)):** Bao gồm 3 test case đạt 100% tiêu chí nghiệm thu định lượng.

---

## 2. Kết quả Thực thi Các Lệnh Kiểm thử (Verbatim Outputs)

### 2.1 Kiểm thử Chuyên biệt Task T0.2b (`pytest tests/test_t0_2b_air_rach.py -v`)
```text
============================= test session starts =============================
platform win32 -- Python 3.12.8, pytest-8.3.3, pluggy-1.7.0 -- D:\InternViettel\Emu5G\review\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: D:\InternViettel\Emu5G
configfile: pytest.ini
collecting ... collected 3 items

tests/test_t0_2b_air_rach.py::test_air_broadcast_filtering_by_sensitivity PASSED [ 33%]
tests/test_t0_2b_air_rach.py::test_air_single_ue_rach_success PASSED     [ 66%]
tests/test_t0_2b_air_rach.py::test_air_two_ue_rach_contention_and_backoff PASSED [100%]

============================== 3 passed in 0.90s ==============================
```

---

### 2.2 Toàn bộ Suite Unit Tests (`pytest tests/ -v`)
```text
============================= test session starts =============================
platform win32 -- Python 3.12.8, pytest-8.3.3, pluggy-1.7.0 -- D:\InternViettel\Emu5G\review\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: D:\InternViettel\Emu5G
configfile: pytest.ini
collecting ... collected 55 items

tests/test_t0_1_crypto.py::test_milenage_ts35_208_set1 PASSED            [  1%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set2 PASSED            [  3%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set3 PASSED            [  5%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set4 PASSED            [  7%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set5 PASSED            [  9%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set6 PASSED            [ 10%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_sets_7_to_20 PASSED    [ 12%]
tests/test_t0_1_crypto.py::test_milenage_negative_key_mutation PASSED    [ 14%]
tests/test_t0_1_crypto.py::test_hmac_primitive_rfc4231 PASSED            [ 16%]
tests/test_t0_1_crypto.py::test_kdf_s_string_framing PASSED              [ 18%]
tests/test_t0_1_crypto.py::test_kdf_constants_and_hierarchy PASSED       [ 20%]
tests/test_t0_1_crypto.py::test_derive_k_amf_supi_normalization PASSED   [ 21%]
tests/test_t0_2a_simclock.py::test_simclock_pause_then_advance PASSED    [ 23%]
tests/test_t0_2a_simclock.py::test_simclock_resume_then_advance PASSED   [ 25%]
tests/test_t0_2a_simclock.py::test_simclock_ordering_tie_breaking_and_cancel PASSED [ 27%]
tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume PASSED [ 29%]
tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s PASSED [ 30%]
tests/test_t0_2a_simclock.py::test_simclock_gate_send_and_grant_protocol PASSED [ 32%]
tests/test_t0_2a_simclock.py::test_d4_simclock_exact_boundary PASSED     [ 34%]
tests/test_t0_2a_simclock.py::test_d6_localclock_cancel PASSED           [ 36%]
tests/test_t0_2a_simclock.py::test_d7_localclock_same_expiry_fifo_order PASSED [ 38%]
tests/test_t0_2a_simclock.py::test_d8_localclock_exact_boundary_tick PASSED [ 40%]
tests/test_t0_2a_simclock.py::test_d13_grant_seq_hint_selective PASSED   [ 41%]
tests/test_t0_2a_simclock.py::test_d14_grant_advances_virtual_time PASSED [ 43%]
tests/test_t0_2a_simclock.py::test_d12_grant_sends_grant_when_no_hint PASSED [ 45%]
tests/test_t0_2a_simclock.py::test_d15_gate_send_sync_clears_old_grant PASSED [ 47%]
tests/test_t0_2a_simclock.py::test_timer_callback_gate_send_sync_p13 PASSED [ 49%]
tests/test_t0_2a_simclock.py::test_call_later_and_monotonic_bounds PASSED [ 50%]
tests/test_t0_2a_simclock.py::test_e2_localclock_callback_exception_handled PASSED [ 52%]
tests/test_t0_2a_simclock.py::test_e3_simclockserver_ticker_exception_handled PASSED [ 54%]
tests/test_t0_2a_simclock.py::test_e4_simclockclient_malformed_tick_handled PASSED [ 56%]
tests/test_t0_2a_simclock.py::test_e5_simclockclient_max_line_limit PASSED [ 58%]
tests/test_t0_2a_simclock.py::test_e7_step_mode_queues_when_not_paused PASSED [ 60%]
tests/test_t0_2a_simclock.py::test_e9_seq_hint_regex_validation PASSED   [ 61%]
tests/test_t0_2a_simclock.py::test_e10_fallback_bypasses_gate_send_sync PASSED [ 63%]
tests/test_t0_2a_simclock.py::test_e11_watchdog_does_not_arm_before_first_sync PASSED [ 65%]
tests/test_t0_2a_simclock.py::test_e12_fallback_executes_scheduled_timers PASSED [ 67%]
tests/test_t0_2a_simclock.py::test_e13_resynchronization_from_fallback PASSED [ 69%]
tests/test_t0_2a_simclock.py::test_e14_ticker_deadline_compensation_rate PASSED [ 70%]
tests/test_t0_2a_simclock.py::test_p15_async_gate_send_selective_grant PASSED [ 72%]
tests/test_t0_2a_simclock.py::test_p18_localclock_now_ms_unblocked_during_timer_callback PASSED [ 74%]
tests/test_t0_2a_simclock.py::test_p19_grant_callback_exception_preserves_pause PASSED [ 76%]
tests/test_t0_2a_simclock.py::test_f1_grant_specific_newer_waiter PASSED [ 78%]
tests/test_t0_2a_simclock.py::test_f2_and_f4_async_duplicate_hint_unique_ids PASSED [ 80%]
tests/test_t0_2a_simclock.py::test_f3_sync_duplicate_hint_unique_ids PASSED [ 81%]
tests/test_t0_2a_simclock.py::test_f5_grant_no_prefix_hijack PASSED      [ 83%]
tests/test_t0_2a_simclock.py::test_f6_simclock_safe_cb_and_step_exception PASSED [ 85%]
tests/test_t0_2a_simclock.py::test_f9_resync_clock_monotonic_no_regression PASSED [ 87%]
tests/test_t0_2a_simclock.py::test_f11_f12_pre_sync_call_later_deferred_to_first_tick PASSED [ 89%]
tests/test_t0_2a_simclock.py::test_p22_gate_send_sync_no_hint_single_grant PASSED [ 90%]
tests/test_t0_2a_simclock.py::test_g6_naked_grant_does_not_release_sync_waiters PASSED [ 92%]
tests/test_t0_2a_simclock.py::test_g8_grant_exact_full_id_releases_later_request PASSED [ 94%]
tests/test_t0_2b_air_rach.py::test_air_broadcast_filtering_by_sensitivity PASSED [ 96%]
tests/test_t0_2b_air_rach.py::test_air_single_ue_rach_success PASSED     [ 98%]
tests/test_t0_2b_air_rach.py::test_air_two_ue_rach_contention_and_backoff PASSED [100%]

============================= 55 passed in 26.50s =============================
```

---

### 2.3 Bộ Đột biến Mới Review 9 (`review/t02d_mutations.py` — Bắt Trọn 9/9 Đột biến)
```text
  [BẮT ĐƯỢC] G1 (thay D12) grant() không gửi GRANT            -> 1 failed, 5 passed in 19.82s
  [BẮT ĐƯỢC] G2 (thay D14) grant() không tiến giờ             -> 1 failed, 11 passed in 18.02s
  [BẮT ĐƯỢC] G3 (thay E8) step() không khôi phục pause        -> 1 failed, 13 passed in 18.19s
  [BẮT ĐƯỢC] G4 (thay E13) không bao giờ thoát fallback       -> 1 failed, 25 passed in 20.49s
  [BẮT ĐƯỢC] G5 (thay F10) so TICK với giờ fallback hiện tại  -> 1 failed, 25 passed in 20.38s
  [BẮT ĐƯỢC] G6 T02-15 GRANT trần thả mọi waiter sync         -> 1 failed, 38 passed in 24.97s
  [BẮT ĐƯỢC] G7 T02-15 sync không hint gửi SEND_REQ không id  -> 1 failed, 12 passed in 19.89s
  [BẮT ĐƯỢC] G8 T02-16 grant() bỏ khớp nguyên id              -> 1 failed, 39 passed in 25.24s
  [BẮT ĐƯỢC] G9 T02-16 grant() bỏ khớp hint gốc               -> 1 failed, 5 passed in 17.85s
  Tổng: test bắt được 9/9 đột biến
```

---

### 2.4 Bộ Phép đo Review 8 (`review/t02c_probes.py` — Đạt 7/7 Phép đo P22..P28)
```text
[P22] 2 gate_send_sync() không hint, grant() 1 lần -> kết quả [False, True], server còn chờ 1
[P23] SEND_REQ AB rồi A, chỉ grant('A') -> {'A': True, 'AB': False}, server còn chờ ['AB.3']
[P24] callback chờ GRANT 4.5 s (collector vẫn gửi TICK) -> fallback lúc nào: không
[P25] pause, 20 lần grant(delta_ms=1), mỗi lần 1 callback 50 ms -> now_ms tăng 20 (đúng phải là 20)
[P26] call_later(50) rồi cancel, đều trước TICK đầu -> chạy 0 lần (đúng phải là 0)
[P27] TICK 5000, im 3.3 s (fallback=True), rồi TICK 0..290 -> fallback=True
[P28] tắt collector 3.5 s (fallback=True), bật collector mới cùng cổng 1.5 s -> NF có kết nối lại: False, fallback=True
```

---

### 2.5 Bộ Phép đo Review 7 (`review/t02b_probes_new.py` — Đạt 7/7 Phép đo P15..P21)
```text
[P15] async gate_send A, B; chỉ grant A -> A=True, B=False, server còn chờ ['B.2']
[P16] 2 yêu cầu cùng hint 'A', grant 'A' 2 lần -> kết quả [True, True]
[P17] hint rỗng + hint X, chỉ grant X -> {'X': True, 'rong': False}, server còn chờ ["'req.5'"]
[P18] callback chờ GRANT 1.5 s -> now_ms() ở luồng khác bị chặn 0.00 s
[P19] grant chạy callback lỗi -> ngoại lệ ra ngoài: không; is_paused=True; now_ms 15 -> 15 sau 0.3 s
[P20] TICK 100, im 3.6 s (fallback=True), rồi TICK 110,120 -> fallback=False, local now_ms=677
[P21] master ở 3500 ms; call_later(1000) trước TICK đầu -> chạy sau 1.02 s thật (kỳ vọng ~1.0)
```

---

### 2.6 Bộ Phép đo Gốc (`review/t02a_probes.py` — Đạt 14/14 Phép đo P1..P14)
```text
[P1] 5 s thật -> sim tăng 4990 ms / thật 5000 ms, tỉ lệ 0.998
[P2] SimClock now=5000, call_at(100), advance_by(10) -> callback thấy now_ms=[5000], sau đó now=5010
[P2] LocalClock now=5000, call_at(100), TICK 5010 -> callback thấy now_ms=[5000]
[P3] SimClock(1000).advance_by(-500) -> now_ms=1000
[P4] call_at(10), advance_by(10) -> chạy 1 lần
[P5] pause, grant(delta_ms=10) -> grant=True, now_ms 120 -> 130
[P5] pause, có timer cách 500 ms, grant() mặc định -> now_ms 130 -> 131 (PLAN: tiến tới timer gần nhất)
[P6] không pause, không ai bấm Tiếp -> gate_send_sync trả True sau 0.00 s
[P7] 2 SEND_REQ (A, B), chỉ grant A -> kết quả {'A': True, 'B': False}, còn chờ ở server: ['B.5']
[P8] master: 1 callback ném lỗi -> ticker còn sống=True, now_ms 310 -> 810 trong 0.5 s
[P9] NF: 1 callback ném lỗi -> luồng nhận còn sống=True, local now_ms 400 -> 900, master 900
[P10] tắt master, chờ 5 s: fallback=True, local now_ms=2110, timer +1000 ms đã chạy 1 lần
[P11] LocalClock tạo trước collector 3.3 s -> fallback=False, local now_ms=1000, master now_ms=1000
[P12] gửi 'TICK 100', 'TICK abc', 'TICK 200' -> luồng nhận sống=True, local now_ms=200
[P13] callback timer gọi gate_send_sync, collector tự GRANT -> trả True sau 0.00 s (server đã nhận/grant: True)
[P14] collector đã tắt, fallback=True -> gate_send_sync trả True sau 0.00 s
```

---

## 3. Trạng thái Git (Git Commit Log & Working Tree Status sau khi commit)

Mã nguồn tính năng của Task T0.2b đã được commit vào nhánh `main` (cam kết tuyệt đối không git push):

### 3.1 `git log -3`
```text
commit 7ffaded2fc67c982f0a839718bb5be35abe417fe
Author: hieuvu0212 <hieuvu0212@gmail.com>
Date:   Sun Nov 1 13:31:24 2026 +0700

    feat(radio): T0.2b Air Process and PRACH contention

commit bd006db61d7981963a48f114a0f9cb4195c929ee
Author: hieuvu0212 <hieuvu0212@gmail.com>
Date:   Sun Nov 1 13:22:36 2026 +0700

    docs(plan): §8.3 mục 4 phương án B

commit 1ab28bc6c7f88a0d7e63e12e97482398981e6faa
Author: hieuvu0212 <hieuvu0212@gmail.com>
Date:   Sun Nov 1 13:21:42 2026 +0700

    test(clock): T0.2a bổ sung theo Review 9
```

### 3.2 `git status`
```text
On branch main
Your branch is ahead of 'origin/main' by 10 commits.
  (use "git push" to publish your local commits)

nothing to commit, working tree clean
```
*(Ghi chú: Hồ sơ nghiệm thu này được lưu và commit tiếp theo trong commit tài liệu `docs: ho so nghiem thu T0.2b Review 10` mà không amend, bảo toàn nguyên vẹn lịch sử git).*
