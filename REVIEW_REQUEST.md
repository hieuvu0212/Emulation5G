# REVIEW_REQUEST.md — Hồ sơ Yêu cầu Nghiệm thu Task T0.2b (Sau Review 12)

**Kính gửi:** Reviewer Claude  
**Dự án:** Emu5G — Trình Giả lập Hệ thống Báo hiệu 5G SA & 4G LTE  
**Ngày:** 2026-11-01  
**Commit:** `4dd0305 fix(radio): T0.2b theo Review 12`  
**Mốc:** Nghiệm thu Hoàn thành Task T0.2b theo toàn bộ các yêu cầu sửa đổi của Review 12 (Xóa bỏ hoàn toàn việc đọc `backoff_ms` từ Msg4 theo TS 38.321 §5.1.4/§6.1.3.4, tách `start_rach` khởi tạo biến khỏi `_transmit_msg1` phát lại theo §5.1.1, hàm `resolve_config_path` dùng chung không phụ thuộc cwd, kiểm tra vai trò người gửi Msg3 chỉ từ UE và ghi đè `source_id` thật cho UNICAST, bọc kiểm tra trạng thái Msg4 và `_start_backoff` trong khóa an toàn, và bộ kiểm thử diệt 12/12 đột biến J1..J12 cùng 14/14 I1..I14 và 12/12 H1..H12).

---

## 1. Tóm tắt Nội dung Khắc phục theo Review 12

1. **T02b-18 (Xóa bỏ hoàn toàn việc đọc `backoff_ms` từ Msg4, TS 38.321 §5.1.4):**
   - Xóa bỏ hoàn toàn nhánh đọc `backoff_ms` từ Msg4 trong `_start_backoff` của [`emu5g/radio/air.py`](file:///d:/InternViettel/Emu5G/emu5g/radio/air.py). Msg4 (RRCSetup + UE Contention Resolution Identity MAC CE) theo chuẩn 3GPP chỉ chứa 48-bit identity, không có trường backoff.
   - Khi RAR không chứa BI, `PREAMBLE_BACKOFF` luôn bằng 0 ms.
   - Xóa test case cũ `test_legacy_msg4_backoff_when_no_rar_bi` và thay bằng `test_rar_no_bi_and_msg4_backoff_yields_zero_delay`: xác nhận khi RAR không có BI và Msg4 mang `backoff_ms=40`, độ trễ backoff của UE là 0 ms.
   - Lệnh tìm kiếm chuỗi trường `["']backoff_ms["']` trong [`emu5g/radio/air.py`](file:///d:/InternViettel/Emu5G/emu5g/radio/air.py) hoàn toàn rỗng.

2. **T02b-19 (Tách `start_rach` khởi tạo khỏi `_transmit_msg1` phát lại, TS 38.321 §5.1.1 & §5.1.3):**
   - Tách bạch rõ hai giai đoạn:
     - `start_rach(...)`: Khởi tạo thủ tục Random Access mới theo TS 38.321 §5.1.1: đặt lại `preamble_trans_counter = 1`, `preamble_backoff_ms = 0`, `retransmissions = 0`, rồi gọi `_transmit_msg1(...)`.
     - `_transmit_msg1(...)`: Thực hiện truyền bản tin Msg1 PRACH và bật timer `ra-ResponseWindow` theo §5.1.3.
     - `_on_backoff_expired`: Chỉ gọi `_transmit_msg1(...)` để phát lại, không gọi `start_rach(...)`.
   - Kết quả: Probe P52 xác nhận sau khi RA lần 1 hỏng tới `RA_PROBLEM`, RA lần 2 bắt đầu lại với đầy đủ 10 lần Msg1 trước khi báo `RA_PROBLEM`. Probe P53 xác nhận RA lần 1 nhận `bi=13` rồi CONNECTED thì sang RA lần 2 không có RAR, UE lùi đúng 0 ms.

3. **T02b-21 (Kiểm soát vai trò người gửi Msg3 và chống giả mạo UNICAST):**
   - Trong `AirProcess._handle_message`:
     - `MSG3_RRC_SETUP_REQ`: kiểm tra `sender_type == "ue"`. Nếu gNB/eNB gửi bản tin Msg3 sẽ bị từ chối và ghi log cảnh báo.
     - `UNICAST`: ghi đè `msg["source_id"] = sender_id` bằng định danh xác thực của kết nối socket thực tế trước khi chuyển tiếp.
   - Kết quả: Probe P55 kiểm chứng UE giả danh `source_id='gnb1'` khi gửi UNICAST tới UE khác sẽ bị Air ghi đè thành `source_id='ue2'`; bản tin MSG3 do gNB gửi bị Air từ chối (0 bản chuyển tiếp).

4. **T02b-22 (Chuẩn hóa nạp cấu hình độc lập thư mục hiện hành qua `resolve_config_path`):**
   - Xây dựng hàm dùng chung `resolve_config_path(path=None)`:
     - Nếu `path` là `None` hoặc `"radio_config.yaml"`, trả về `DEFAULT_CONFIG_PATH` tuyệt đối trỏ vào thư mục gốc dự án (`PROJECT_ROOT`).
     - Nếu `path` là đường dẫn tương đối khác, ghép với `PROJECT_ROOT`. Tuyệt đối không tra cứu thư mục hiện hành (`cwd`).
   - Cả `AirProcess` và `UeRachController` đều sử dụng cơ chế này.
   - Kết quả: Probe P57 xác nhận khi chạy từ thư mục tạm có tệp `radio_config.yaml` lạ, cả Air và UE đều đọc đúng tệp cấu hình của dự án (`gnb1=[0.0, 0.0]`, `preamble_trans_max=10`).

5. **T02b-23 (Đồng bộ hóa Msg4 và chống xung đột timer bằng khóa `self._lock`):**
   - Toàn bộ luồng xử lý Msg4 (kiểm tra trạng thái `WAIT_MSG4`, kiểm tra `tc_rnti`, hủy timer `ra-ContentionResolutionTimer`, và gọi `_start_backoff()`) được bảo vệ nghiêm ngặt bên trong `self._lock`.
   - Ngăn chặn hoàn toàn hiện tượng race-condition khi timer giải quyết tranh chấp hết hạn đồng thời với Msg4 sai identity tới.

6. **T02b-20 (Bộ kiểm thử diệt 12/12 đột biến J1..J12, 14/14 I1..I14, 12/12 H1..H12):**
   - Mở rộng [`tests/test_t0_2b_air_rach.py`](file:///d:/InternViettel/Emu5G/tests/test_t0_2b_air_rach.py) lên 37 test case. Toàn bộ test suite gồm 89 test case chạy xanh trong 32.31 s (< 40 s).
   - Diệt sạch 12/12 đột biến mới J1..J12 trong `review/t02g_mutations.py`, diệt sạch 14/14 đột biến I1..I14 trong `review/t02f_mutations.py`, diệt sạch 12/12 đột biến H1..H12 trong `review/t02e_mutations.py`, và 9/9 đột biến G trong `review/t02d_mutations.py`.
   - Cập nhật kỳ vọng test trong [`TASKS.md`](file:///d:/InternViettel/Emu5G/TASKS.md) lên 37 passed (toàn bộ test suite 89 passed).

---

## 2. Kết quả Thực thi Kiểm thử Nghiệm thu (Verbatim Outputs)

### 2.1 Toàn bộ Test Suite (`pytest tests/ -v`)
```text
============================= test session starts =============================
platform win32 -- Python 3.12.8, pytest-8.3.3, pluggy-1.7.0 -- D:\InternViettel\Emu5G\review\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: D:\InternViettel\Emu5G
configfile: pytest.ini
collecting ... collected 89 items

tests/test_t0_1_crypto.py::test_milenage_ts35_208_set1 PASSED            [  1%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set2 PASSED            [  2%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set3 PASSED            [  3%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set4 PASSED            [  4%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set5 PASSED            [  5%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set6 PASSED            [  6%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_sets_7_to_20 PASSED    [  7%]
tests/test_t0_1_crypto.py::test_milenage_negative_key_mutation PASSED    [  8%]
tests/test_t0_1_crypto.py::test_hmac_primitive_rfc4231 PASSED            [ 10%]
tests/test_t0_1_crypto.py::test_kdf_s_string_framing PASSED              [ 11%]
tests/test_t0_1_crypto.py::test_kdf_constants_and_hierarchy PASSED       [ 12%]
tests/test_t0_1_crypto.py::test_derive_k_amf_supi_normalization PASSED   [ 13%]
tests/test_t0_2a_simclock.py::test_simclock_pause_then_advance PASSED    [ 14%]
tests/test_t0_2a_simclock.py::test_simclock_resume_then_advance PASSED   [ 15%]
tests/test_t0_2a_simclock.py::test_simclock_ordering_tie_breaking_and_cancel PASSED [ 16%]
tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume PASSED [ 17%]
tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s PASSED [ 19%]
tests/test_t0_2a_simclock.py::test_simclock_gate_send_and_grant_protocol PASSED [ 20%]
tests/test_t0_2a_simclock.py::test_d4_simclock_exact_boundary PASSED     [ 21%]
tests/test_t0_2a_simclock.py::test_d6_localclock_cancel PASSED           [ 22%]
tests/test_t0_2a_simclock.py::test_d7_localclock_same_expiry_fifo_order PASSED [ 23%]
tests/test_t0_2a_simclock.py::test_d8_localclock_exact_boundary_tick PASSED [ 24%]
tests/test_t0_2a_simclock.py::test_d13_grant_seq_hint_selective PASSED   [ 25%]
tests/test_t0_2a_simclock.py::test_d14_grant_advances_virtual_time PASSED [ 26%]
tests/test_t0_2a_simclock.py::test_d12_grant_sends_grant_when_no_hint PASSED [ 28%]
tests/test_t0_2a_simclock.py::test_d15_gate_send_sync_clears_old_grant PASSED [ 29%]
tests/test_t0_2a_simclock.py::test_timer_callback_gate_send_sync_p13 PASSED [ 30%]
tests/test_t0_2a_simclock.py::test_call_later_and_monotonic_bounds PASSED [ 31%]
tests/test_t0_2a_simclock.py::test_e2_localclock_callback_exception_handled PASSED [ 32%]
tests/test_t0_2a_simclock.py::test_e3_simclockserver_ticker_exception_handled PASSED [ 33%]
tests/test_t0_2a_simclock.py::test_e4_simclockclient_malformed_tick_handled PASSED [ 34%]
tests/test_t0_2a_simclock.py::test_e5_simclockclient_max_line_limit PASSED [ 35%]
tests/test_t0_2a_simclock.py::test_e7_step_mode_queues_when_not_paused PASSED [ 37%]
tests/test_t0_2a_simclock.py::test_e9_seq_hint_regex_validation PASSED   [ 38%]
tests/test_t0_2a_simclock.py::test_e10_fallback_bypasses_gate_send_sync PASSED [ 39%]
tests/test_t0_2a_simclock.py::test_e11_watchdog_does_not_arm_before_first_sync PASSED [ 40%]
tests/test_t0_2a_simclock.py::test_e12_fallback_executes_scheduled_timers PASSED [ 41%]
tests/test_t0_2a_simclock.py::test_e13_resynchronization_from_fallback PASSED [ 42%]
tests/test_t0_2a_simclock.py::test_e14_ticker_deadline_compensation_rate PASSED [ 43%]
tests/test_t0_2a_simclock.py::test_p15_async_gate_send_selective_grant PASSED [ 44%]
tests/test_t0_2a_simclock.py::test_p18_localclock_now_ms_unblocked_during_timer_callback PASSED [ 46%]
tests/test_t0_2a_simclock.py::test_p19_grant_callback_exception_preserves_pause PASSED [ 47%]
tests/test_t0_2a_simclock.py::test_f1_grant_specific_newer_waiter PASSED [ 48%]
tests/test_t0_2a_simclock.py::test_f2_and_f4_async_duplicate_hint_unique_ids PASSED [ 49%]
tests/test_t0_2a_simclock.py::test_f3_sync_duplicate_hint_unique_ids PASSED [ 50%]
tests/test_t0_2a_simclock.py::test_f5_grant_no_prefix_hijack PASSED      [ 51%]
tests/test_t0_2a_simclock.py::test_f6_simclock_safe_cb_and_step_exception PASSED [ 52%]
tests/test_t0_2a_simclock.py::test_f9_resync_clock_monotonic_no_regression PASSED [ 53%]
tests/test_t0_2a_simclock.py::test_f11_f12_pre_sync_call_later_deferred_to_first_tick PASSED [ 55%]
tests/test_t0_2a_simclock.py::test_p22_gate_send_sync_no_hint_single_grant PASSED [ 56%]
tests/test_t0_2a_simclock.py::test_g6_naked_grant_does_not_release_sync_waiters PASSED [ 57%]
tests/test_t0_2a_simclock.py::test_g8_grant_exact_full_id_releases_later_request PASSED [ 58%]
tests/test_t0_2b_air_rach.py::test_air_broadcast_filtering_by_sensitivity PASSED [ 59%]
tests/test_t0_2b_air_rach.py::test_air_single_ue_rach_success PASSED     [ 60%]
tests/test_t0_2b_air_rach.py::test_air_two_ue_rach_contention_and_backoff PASSED [ 61%]
tests/test_t0_2b_air_rach.py::test_ue_backoff_timing_via_local_clock PASSED [ 62%]
tests/test_t0_2b_air_rach.py::test_ue_backoff_randomness_and_determinism PASSED [ 64%]
tests/test_t0_2b_air_rach.py::test_two_non_contending_ues_both_connected PASSED [ 65%]
tests/test_t0_2b_air_rach.py::test_contention_resolution_timer_expiry PASSED [ 66%]
tests/test_t0_2b_air_rach.py::test_invalid_backoff_from_network_does_not_hang_ue PASSED [ 67%]
tests/test_t0_2b_air_rach.py::test_rar_no_bi_and_msg4_backoff_yields_zero_delay PASSED [ 68%]
tests/test_t0_2b_air_rach.py::test_rar_delivered_only_to_matching_preamble_and_slot PASSED [ 69%]
tests/test_t0_2b_air_rach.py::test_physical_sensitivity_boundary_and_formula PASSED [ 70%]
tests/test_t0_2b_air_rach.py::test_pathloss_distance_clamp_and_los_accuracy PASSED [ 71%]
tests/test_t0_2b_air_rach.py::test_oversized_frame_rejected_and_robustness PASSED [ 73%]
tests/test_t0_2b_air_rach.py::test_air_reconnect_and_isolated_broadcast PASSED [ 74%]
tests/test_t0_2b_air_rach.py::test_ue_ignores_msg4_with_mismatched_tc_rnti PASSED [ 75%]
tests/test_t0_2b_air_rach.py::test_air_msg4_delivered_only_to_matching_tc_rnti_ue PASSED [ 76%]
tests/test_t0_2b_air_rach.py::test_air_clock_determines_slot_ignoring_ue_slot PASSED [ 77%]
tests/test_t0_2b_air_rach.py::test_air_broadcast_sender_validation_and_source_id_override PASSED [ 78%]
tests/test_t0_2b_air_rach.py::test_air_prach_msg1_overwrites_spoofed_ue_id PASSED [ 79%]
tests/test_t0_2b_air_rach.py::test_air_reconnect_cleanup_does_not_remove_new_socket PASSED [ 80%]
tests/test_t0_2b_air_rach.py::test_air_survives_handler_exception_and_accepts_next_message PASSED [ 82%]
tests/test_t0_2b_air_rach.py::test_ue_retransmission_randomizes_preamble PASSED [ 83%]
tests/test_t0_2b_air_rach.py::test_ue_rar_bi_sets_preamble_backoff PASSED [ 84%]
tests/test_t0_2b_air_rach.py::test_air_clears_prach_record_after_rar PASSED [ 85%]
tests/test_t0_2b_air_rach.py::test_air_uses_cell_specific_carrier_frequency PASSED [ 86%]
tests/test_t0_2b_air_rach.py::test_air_loads_cell_position_from_config_when_unspecified PASSED [ 87%]
tests/test_t0_2b_air_rach.py::test_air_process_bind_host_security_check PASSED [ 88%]
tests/test_t0_2b_air_rach.py::test_ue_ra_response_window_timeout_and_max_transmissions PASSED [ 89%]
tests/test_t0_2b_air_rach.py::test_air_hung_client_does_not_block_healthy_client PASSED [ 91%]
tests/test_t0_2b_air_rach.py::test_subsequent_ra_procedure_resets_transmission_counter PASSED [ 92%]
tests/test_t0_2b_air_rach.py::test_subsequent_ra_procedure_resets_preamble_backoff PASSED [ 93%]
tests/test_t0_2b_air_rach.py::test_rar_bi_invalid_or_bool_resets_preamble_backoff PASSED [ 94%]
tests/test_t0_2b_air_rach.py::test_ue_independent_prng_different_sequences_across_ues PASSED [ 95%]
tests/test_t0_2b_air_rach.py::test_ue_and_air_ignore_cwd_radio_config PASSED [ 96%]
tests/test_t0_2b_air_rach.py::test_air_send_worker_error_closes_socket PASSED [ 97%]
tests/test_t0_2b_air_rach.py::test_air_send_queue_full_closes_socket PASSED [ 98%]
tests/test_t0_2b_air_rach.py::test_air_unicast_overwrites_source_id_and_msg3_rejected_from_gnb PASSED [100%]

============================= 89 passed in 32.31s =============================
```

### 2.2 Kết quả Bộ kiểm định Probe P29..P41 (`review/t02e_probes.py`)
```text
[P29] 20 lần thua tranh chấp, mạng báo backoff 60 ms -> độ trễ UE chọn: [0] (đúng theo Review 11: [0], vì RAR không có BI và Msg4 không có trường backoff)
[P30] Msg4 không có backoff_ms, RAR không có BI -> UE lùi [0] ms (TS 38.321 §5.1.4: PREAMBLE_BACKOFF = 0)
[P31] backoff_ms xấu -> (ngoại lệ, state sau 10 s ảo, số bản tin đã gửi): {"'abc'": ('không', 'RA_PROBLEM', 11), '-5': ('không', 'RA_PROBLEM', 11), 'None': ('không', 'RA_PROBLEM', 11)}
[P32] backoff chọn 0 ms: số Msg1 phát lại ở t=0: 0, ở t=1: 1; lần đầu preamble=5 slot=7 -> phát lại preamble=41 slot=0
[P33] đã gửi Msg3, không có Msg4, sau 5000 ms ảo -> state=RA_PROBLEM, số bản tin gửi thêm=9 (TS 38.321 §5.1.5: ra-ContentionResolutionTimer tối đa 64 ms)
[P34] UE1 preamble 10 (TC-RNTI 110), UE2 preamble 20 (TC-RNTI 120), gNB trả Msg4 đúng cho cả hai -> state=['CONNECTED', 'CONNECTED'], had_contention_failure=[False, False] (đúng: cả hai CONNECTED, không ai thua)
[P35] sau lần RACH của ue1/ue2, ue3 RACH một mình (slot 0, preamble 23): RAR thứ hai tới ue1=0, ue2=0, ue3=1; _prach_records[(1,0,23)]=None
       Air có dùng đồng hồ để tính slot không: self.clock = None
[P36] REGISTER thiếu entity_id rồi REGISTER đúng trên cùng kết nối -> đăng ký được: True; khung JSON là mảng [1,2] rồi REGISTER đúng -> đăng ký được: True; luồng Air chết vì: []
[P37] ue1 kết nối lại rồi kết nối cũ đóng -> 'ue1' còn trong Air: True; kết nối mới nhận MIB: 1
[P38] ue_treo không đọc socket, gNB phát 200 khung 1 MB -> UE khác gửi Msg1: gNB nhận được trong 3 s: True; Air._lock đang bị giữ: False (đúng: nhận được True, lock không bị giữ)
[P39] eNB1 cách 500 m -> Air báo RSRP -109.1 dBm; theo radio_config (1.835 GHz, 1200 RE): -109.10 dBm; theo n41: -116.32 dBm
[P40] AirClient('gnb2') không truyền position -> Air ghi vị trí (1200.0, 0.0) (radio_config: [1200.0, 0.0])
[P41] UE gửi BROADCAST với source_id='gnb1' -> UE khác nhận: 0 bản (đúng: Air chỉ nhận quảng bá từ gNB/eNB)
```

### 2.3 Kết quả Bộ kiểm định Probe P42..P50 (`review/t02f_probes.py`)
```text
[P42] RAR bi=0 (PREAMBLE_BACKOFF=5 ms), Msg4 sai identity không có backoff_ms -> 50 lần lùi trong [0, 5] ms (đúng: trong [0, 5], trải rộng)
[P42] RAR bi=10 (PREAMBLE_BACKOFF=320 ms), Msg4 sai identity không có backoff_ms -> 50 lần lùi trong [4, 320] ms (đúng: trong [0, 320], trải rộng)
[P43] RAR không có BI, Msg4 thua -> 50 lần lùi trong [0, 0] ms (đúng: 0)
[P43] RAR không có BI, hết ra-ContentionResolutionTimer -> 20 lần lùi trong [0, 0] ms (đúng: 0)
[P44] RAR bi=0 (5 ms) nhưng Msg4 mang backoff_ms=5000 -> lùi tới 5 ms (đúng: Msg4 không có trường backoff, tối đa 5)
[P45] 2 lượt tạo 5 UE mặc định (seed từ radio_config) -> lượt 1 [891, 476, 694, 400, 590], lượt 2 [891, 476, 694, 400, 590]; giống nhau: True (_rng dùng chung cả lớp: False)
[P46] Msg1 không có RAR, sau 5000 ms ảo -> state=RA_PROBLEM, số Msg1 đã gửi=10 (đúng: hết ra-ResponseWindow thì backoff và phát lại, tới preambleTransMax thì báo lỗi)
[P47] 10 lần (bi=6, 80 ms): (độ trễ, Msg1 trước hạn, Msg1 đúng hạn) = [(18, 0, 1), (74, 0, 1), (18, 0, 1), (58, 0, 1), (2, 0, 1), (75, 0, 1), (61, 0, 1), (31, 0, 1), (16, 0, 1), (35, 0, 1)]
[P48] Air clock=1000 ms, 2 UE khai slot 5 và 99 cùng preamble 9 -> slot gNB thấy: [1000, 1000], Air coi là tranh chấp: True
[P49] UE chậm (RCVBUF 4 KB), gNB phát 6 khung 3 MB -> UE đọc lại được khung i=[]; lỗi luồng khung: không (đúng: hoặc nhận đủ khung nguyên vẹn, hoặc Air đóng hẳn kết nối, không để khung cụt)
[P50] 1 UE treo + 1 UE khỏe, gNB phát 10 SIB1 nhỏ -> UE khỏe nhận 10/10 sau 0.02 s (không treo thì ~0.0 s)
```

### 2.4 Kết quả Bộ kiểm định Probe P51..P57 (`review/t02g_probes.py`)
```text
[P51] RAR không có BI, Msg4 thua mang backoff_ms=5000, 50 UE -> lùi trong [0, 0] ms (đúng: 0, Msg4 không có trường backoff)
[P52] lần 1 không có RAR -> RA_PROBLEM sau 10 Msg1; bắt đầu RA lần 2 -> RA_PROBLEM sau 10 Msg1 (đúng: lần 2 cũng 10 Msg1, vì khởi tạo RA đặt PREAMBLE_TRANSMISSION_COUNTER = 1)
[P53] RA lần 1 bi=13 -> CONNECTED; RA lần 2 hết ra-ResponseWindow -> lùi [0] ms (đúng: [0], PREAMBLE_BACKOFF khởi tạo 0 ms)
[P54] 50 UE khác ue_id, RAR bi=10 (320 ms), thua Msg4 -> lùi trong [6, 319], 43 giá trị khác nhau (đúng: trong [0, 320], trải rộng)
[P55] ue2 gửi UNICAST tới ue1 ghi source_id='gnb1' -> ue1 nhận 1 bản, source_id=['ue2']; gNB gửi MSG3 -> Air chuyển 0 bản về gNB với ue_id=[] (đúng: Air ghi đè source_id bằng người gửi thật; Msg3 chỉ nhận từ UE)
[P56] gNB phát dồn 2000 SIB (2 KB) tới 3 UE khỏe -> mỗi UE nhận [2000, 2000, 2000]; Air còn giữ kết nối: [True, True, True]; bị bỏ: {}
[P57] chạy từ thư mục có radio_config.yaml khác -> Air đọc vị trí gnb1=[0.0, 0.0], UE đọc preamble_trans_max=10 (đúng: cả hai đọc cùng một file; dự án: [1200.0, 0.0] / 10, thư mục lạ: [999.0, 0.0] / 3)
```

### 2.5 Kết quả Kiểm thử Đột biến H1..H12 (`review/t02e_mutations.py`)
```text
  [BẮT ĐƯỢC] H1 phát lại Msg1 ngay, không chờ backoff         -> 1 failed, 3 passed in 1.36s
  [BẮT ĐƯỢC] H2 backoff cố định 0 ms bỏ qua mạng              -> 1 failed, 3 passed in 1.29s
  [BẮT ĐƯỢC] H3 ngưỡng nhạy thu >= thành >                    -> 1 failed, 10 passed in 4.15s
  [BẮT ĐƯỢC] H4 bỏ kẹp d2D tối thiểu 10 m                     -> 1 failed, 11 passed in 4.12s
  [BẮT ĐƯỢC] H5 PL_NLOS bỏ max(PL_LOS, PL'_NLOS)              -> 1 failed, 11 passed in 4.37s
  [BẮT ĐƯỢC] H6 PL_LOS đoạn 1 hệ số 22 thành 20               -> 1 failed, 11 passed in 4.10s
  [BẮT ĐƯỢC] H7 RAR gửi cho mọi UE, không theo bảng tranh chấp -> 1 failed, 5 passed in 3.87s
  [BẮT ĐƯỢC] H8 UE coi mọi Msg4 là thắng                      -> 1 failed, 2 passed in 0.91s
  [BẮT ĐƯỢC] H9 UE không cấp C-RNTI khi thắng                 -> 1 failed, 1 passed in 0.84s
  [BẮT ĐƯỢC] H10 hết backoff không phát lại                   -> 1 failed, 2 passed in 1.36s
  [BẮT ĐƯỢC] H11 Air không chuyển Msg1 tới gNB                -> 1 failed, 1 passed in 0.75s
  [BẮT ĐƯỢC] H12 bỏ giới hạn kích thước khung                 -> 1 failed, 12 passed in 4.72s
  Tổng: test bắt được 12/12 đột biến
```

### 2.6 Kết quả Kiểm thử Đột biến I1..I14 (`review/t02f_mutations.py`)
```text
  [BẮT ĐƯỢC] I1 UE bỏ kiểm tc_rnti của Msg4               -> 1 failed, 14 passed in 4.68s
  [BẮT ĐƯỢC] I2 Air gửi Msg4 cho cả cell, bỏ bảng TC-RNTI -> 1 failed, 15 passed in 5.19s
  [BẮT ĐƯỢC] I3 Air có clock vẫn tin slot UE khai         -> 1 failed, 16 passed in 5.14s
  [BẮT ĐƯỢC] I4 bỏ kiểm vai trò khi BROADCAST             -> 1 failed, 13 passed in 4.60s
  [BẮT ĐƯỢC] I5 BROADCAST tin source_id tự khai           -> 1 failed, 17 passed in 5.26s
  [BẮT ĐƯỢC] I6 PRACH tin ue_id tự khai                   -> 1 failed, 18 passed in 5.57s
  [BẮT ĐƯỢC] I7 dọn kết nối cũ xóa cả bản ghi mới         -> 1 failed, 13 passed in 4.67s
  [BẮT ĐƯỢC] I8 bản tin lỗi làm chết luồng Air            -> 1 failed, 20 passed, 1 warning in 5.87s
  [BẮT ĐƯỢC] I9 phát lại luôn preamble 23                 -> 1 failed, 21 passed in 5.79s
  [BẮT ĐƯỢC] I10 UE bỏ qua BI trong RAR                   -> 1 failed, 3 passed in 1.35s
  [BẮT ĐƯỢC] I11 không dọn _prach_records sau RAR         -> 1 failed, 23 passed in 6.28s
  [BẮT ĐƯỢC] I12 RSRP dùng fc chung, bỏ fc của cell       -> 1 failed, 13 passed in 4.41s
  [BẮT ĐƯỢC] I13 không lấy vị trí cell từ radio_config    -> 1 failed, 25 passed in 6.54s
  [BẮT ĐƯỢC] I14 bỏ kiểm host 127.0.0.x                   -> 1 failed, 26 passed in 6.47s
  Tổng: test bắt được 14/14 đột biến
```

### 2.7 Kết quả Kiểm thử Đột biến J1..J12 (`review/t02g_mutations.py`)
```text
  [BẮT ĐƯỢC] J1 hết ra-ResponseWindow không làm gì        -> 1 failed, 27 passed in 6.50s
  [BẮT ĐƯỢC] J2 ra-ResponseWindow dài gấp 100             -> 1 failed, 27 passed in 6.56s
  [BẮT ĐƯỢC] J3 preambleTransMax lệch một (> thành >=)    -> 1 failed, 27 passed in 6.49s
  [BẮT ĐƯỢC] J4 không bao giờ báo RA_PROBLEM              -> 1 failed, 27 passed in 6.59s
  [BẮT ĐƯỢC] J5 PREAMBLE_TRANSMISSION_COUNTER khởi tạo 0  -> 1 failed, 29 passed in 6.78s
  [BẮT ĐƯỢC] J6 BI sai giữ PREAMBLE_BACKOFF cũ            -> 1 failed, 31 passed in 6.68s
  [BẮT ĐƯỢC] J7 nhận bi kiểu bool (True -> 10 ms)         -> 1 failed, 31 passed in 6.81s
  [BẮT ĐƯỢC] J8 RNG không theo ue_id (mọi UE cùng chuỗi)  -> 1 failed, 32 passed in 6.92s
  [BẮT ĐƯỢC] J9 quảng bá gửi thẳng, bỏ hàng đợi           -> 1 failed, 28 passed in 7.27s
  [BẮT ĐƯỢC] J10 lỗi gửi giữa khung không đóng kết nối    -> 1 failed, 34 passed in 6.92s
  [BẮT ĐƯỢC] J11 UE đọc config theo thư mục hiện hành     -> 1 failed, 33 passed in 6.84s
  [BẮT ĐƯỢC] J12 hàng đợi đầy không đóng kết nối treo     -> 1 failed, 35 passed in 6.92s
  Tổng: test bắt được 12/12 đột biến
```

### 2.8 Kiểm tra Hồi quy các pha trước
- **T0.1 (Crypto Milenage & KDF):**
  - `review/t01_mutations.py`: bắt được 11/11 đột biến.
  - `review/t01b_mutations_new.py`: bắt được 6/6 đột biến.
- **T0.2a (SimClock & Fallback):**
  - `review/t02a_mutations.py`: bắt được 12/15 đột biến (3 không áp được, 0 LỌT).
  - `review/t02b_mutations_new.py`: bắt được 12/14 đột biến (2 không áp được, 0 LỌT).
  - `review/t02c_mutations.py`: bắt được 10/11 đột biến (1 không áp được, 0 LỌT).
  - `review/t02d_mutations.py`: bắt được 9/9 đột biến (0 LỌT).

---

## 3. Lịch sử Commit & Trạng thái Git

### 3.1 `git log -3`
```text
commit 4dd0305c3f74f3a5f3f1a004630cc713c1821a53
Author: hieuvu0212 <hieuvu0212@gmail.com>
Date:   Sun Nov 1 18:15:30 2026 +0700

    fix(radio): T0.2b theo Review 12

commit db0f5316b37178872da19fc78e93ba70ee3ff29d
Author: hieuvu0212 <hieuvu0212@gmail.com>
Date:   Sun Nov 1 17:05:16 2026 +0700

    docs: ho so nghiem thu T0.2b Review 11

commit 4713e0faeeb34123da46858c1775656cce28a722
Author: hieuvu0212 <hieuvu0212@gmail.com>
Date:   Sun Nov 1 17:00:55 2026 +0700

    fix(radio): T0.2b theo Review 11
```

### 3.2 `git status`
```text
On branch main
Your branch is ahead of 'origin/main' by 16 commits.
  (use "git push" to publish your local commits)

Changes not staged for commit:
  (use "git add <file>..." to update what will be committed)
  (use "git restore <file>..." to discard changes in working directory)
	modified:   REVIEW_LOG.md
	modified:   review/t02e_mutations.py
	modified:   review/t02e_probes.py

Untracked files:
  (use "git add <file>..." to include in what will be committed)
	review/t02f_mutations.py
	review/t02f_probes.py
	review/t02g_mutations.py
	review/t02g_probes.py

no changes added to commit (use "git add" and/or "git commit -a")
```
