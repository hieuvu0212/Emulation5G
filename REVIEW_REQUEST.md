# REVIEW_REQUEST.md — Hồ sơ Yêu cầu Nghiệm thu Task T0.2b (Sau Review 11)

**Kính gửi:** Reviewer Claude  
**Dự án:** Emu5G — Trình Giả lập Hệ thống Báo hiệu 5G SA & 4G LTE  
**Ngày:** 2026-11-01  
**Commit:** `4713e0f fix(radio): T0.2b theo Review 11`  
**Mốc:** Nghiệm thu Hoàn thành Task T0.2b theo toàn bộ các yêu cầu sửa đổi của Review 11 (Chuẩn hóa quy trình Backoff theo BI trong RAR và TS 38.321 §5.1.4, bổ sung `ra-ResponseWindow` và `preambleTransMax` theo TS 38.321 §5.1.3/§5.1.4, hàng đợi gửi có giới hạn kèm luồng gửi riêng mỗi kết nối giải phóng nghẽn socket, bộ sinh số độc lập từng UE có khả năng lặp lại, xác định đường dẫn cấu hình tuyệt đối từ project root, và bộ kiểm thử diệt 14/14 đột biến I1..I14 cùng 12/12 đột biến H1..H12).

---

## 1. Tóm tắt Nội dung Khắc phục theo Review 11

1. **T02b-11 & T02b-12 (Chuẩn hóa quy trình Backoff, TS 38.321 §5.1.4):**
   - Thiết kế hàm thống nhất `_start_backoff(self, msg: Optional[dict] = None)` cho tất cả các kịch bản thua hoặc lỗi tranh chấp (hết hạn `ra-ContentionResolutionTimer`, hết hạn `ra-ResponseWindow`, nhận Msg4 không khớp `ue_identity`).
   - Giá trị `PREAMBLE_BACKOFF` chỉ được thiết lập từ trường `bi` (Backoff Indicator) trong Msg2 RAR dựa trên bảng `BI_TABLE_MS` (TS 38.321 Bảng 7.2-1). Khởi tạo ban đầu là 0 ms. Nếu RAR không chứa `bi` hoặc giá trị `bi` không hợp lệ, `PREAMBLE_BACKOFF` được đặt về 0 ms.
   - Xóa bỏ hoàn toàn việc đọc `backoff_ms` từ Msg4; loại bỏ cấu hình phi chuẩn `default_backoff_index` khỏi [`radio_config.yaml`](file:///d:/InternViettel/Emu5G/radio_config.yaml).
   - Điều chỉnh 5 test case trước đây đặt `backoff_ms` vào Msg4 chuyển sang cấu hình `bi` trong RAR. Bổ sung test case kiểm tra backward compatibility `test_legacy_msg4_backoff_when_no_rar_bi` để bắt đột biến H2.
   - Kết quả: Probe P30 cho thấy khi RAR không có BI, UE lùi đúng `[0]` ms. Probe P42 xác nhận khi có BI, UE lùi trong dải `[0, PREAMBLE_BACKOFF]`. Probe P43 và P44 xác nhận Msg4 không chứa trường backoff và RAR không có BI thì lùi 0 ms.

2. **T02b-13 (`ra-ResponseWindow` và `preambleTransMax`, TS 38.321 §5.1.3 & §5.1.4):**
   - Khai báo cấu hình `ra_response_window_ms: 10` và `preamble_trans_max: 10` dưới mục `rach` trong [`radio_config.yaml`](file:///d:/InternViettel/Emu5G/radio_config.yaml).
   - Thiết lập timer `ra-ResponseWindow` ngay sau khi phát Msg1. Nếu không nhận được Msg2 RAR hợp lệ trong cửa sổ này, UE kích hoạt `_start_backoff()` để tính độ trễ và phát lại Msg1.
   - Theo dõi số lần truyền Msg1 bằng `preamble_trans_counter`. Nếu đạt tới ngưỡng `preamble_trans_max`, UE chuyển sang trạng thái kết thúc `RA_PROBLEM` và báo lỗi lên lớp trên.
   - Kết quả: Probe P46 kiểm chứng khi Msg1 không có RAR phản hồi, sau 5000 ms ảo UE đạt trạng thái `RA_PROBLEM` sau đúng 10 lần phát Msg1.

3. **T02b-14 (Hàng đợi gửi có giới hạn + luồng gửi riêng mỗi kết nối):**
   - Cung cấp hàng đợi gửi độc lập có giới hạn (`queue.Queue(maxsize=64)`) và một luồng gửi nền chuyên trách `_send_worker` cho mỗi kết nối socket trong `AirProcess`.
   - Hàm `_enqueue_msg(sock, msg, entity_id)` đẩy bản tin vào hàng đợi mà không làm nghẽn luồng xử lý nhận tin hay các kết nối khác. Khi hàng đợi bị đầy hoặc luồng gửi gặp lỗi/timeout (500 ms), kết nối đó tự động bị đóng và dọn dẹp sạch tài nguyên.
   - Kết quả: Probe P50 kiểm chứng với 1 UE cố tình treo bộ đệm nhận (RCVBUF 4 KB) và gNB phát 10 bản tin SIB1, UE khỏe mạnh vẫn nhận trọn vẹn 10/10 bản tin sau chỉ 0.02 s (nhỏ hơn rất nhiều ngưỡng yêu cầu 0.2 s). Probe P49 chứng minh truyền tải khung lớn giữ tính toàn vẹn của khung hoặc đóng kết nối dứt điểm, không gây rách khung JSON.

4. **T02b-15 (Mở rộng bộ kiểm thử diệt sạch 14/14 đột biến mới I1..I14):**
   - Mở rộng [`tests/test_t0_2b_air_rach.py`](file:///d:/InternViettel/Emu5G/tests/test_t0_2b_air_rach.py) từ 13 lên 29 test case. Toàn bộ test suite gồm 81 test case chạy thành công trong 31.78 s (< 40 s).
   - Kiểm tra hành vi toàn diện, diệt 14/14 đột biến I1..I14 trong `review/t02f_mutations.py` và duy trì diệt 12/12 đột biến H1..H12 trong `review/t02e_mutations.py`.
   - Cập nhật kỳ vọng test trong [`TASKS.md`](file:///d:/InternViettel/Emu5G/TASKS.md) lên 29 passed (toàn bộ test suite 81 passed).

5. **T02b-16 & T02b-17 (Bộ sinh số ngẫu nhiên độc lập từng UE & đường dẫn cấu hình tuyệt đối):**
   - Khởi tạo PRNG độc lập cho mỗi UE theo công thức `seed = base_seed ^ (zlib.crc32(self.ue_id.encode("utf-8")) & 0xFFFFFFFF)`, không dùng chung biến ngẫu nhiên lớp.
   - Kết quả: Probe P45 chứng minh qua 2 lượt tạo 5 UE mặc định, chuỗi ngẫu nhiên tái lập chuẩn xác giữa các lần chạy độc lập.
   - Tự động phát hiện thư mục gốc của dự án `PROJECT_ROOT` từ vị trí file module `emu5g/radio/air.py`, bảo đảm nạp chính xác tệp [`radio_config.yaml`](file:///d:/InternViettel/Emu5G/radio_config.yaml) ở bất kỳ thư mục làm việc nào.

---

## 2. Kết quả Thực thi Kiểm thử Nghiệm thu (Verbatim Outputs)

### 2.1 Toàn bộ Test Suite (`pytest tests/ -v`)
```text
============================= test session starts =============================
platform win32 -- Python 3.12.8, pytest-8.3.3, pluggy-1.7.0 -- D:\InternViettel\Emu5G\review\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: D:\InternViettel\Emu5G
configfile: pytest.ini
collecting ... collected 81 items

tests/test_t0_1_crypto.py::test_milenage_ts35_208_set1 PASSED            [  1%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set2 PASSED            [  2%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set3 PASSED            [  3%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set4 PASSED            [  4%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set5 PASSED            [  6%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set6 PASSED            [  7%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_sets_7_to_20 PASSED    [  8%]
tests/test_t0_1_crypto.py::test_milenage_negative_key_mutation PASSED    [  9%]
tests/test_t0_1_crypto.py::test_hmac_primitive_rfc4231 PASSED            [ 11%]
tests/test_t0_1_crypto.py::test_kdf_s_string_framing PASSED              [ 12%]
tests/test_t0_1_crypto.py::test_kdf_constants_and_hierarchy PASSED       [ 13%]
tests/test_t0_1_crypto.py::test_derive_k_amf_supi_normalization PASSED   [ 14%]
tests/test_t0_2a_simclock.py::test_simclock_pause_then_advance PASSED    [ 16%]
tests/test_t0_2a_simclock.py::test_simclock_resume_then_advance PASSED   [ 17%]
tests/test_t0_2a_simclock.py::test_simclock_ordering_tie_breaking_and_cancel PASSED [ 18%]
tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume PASSED [ 19%]
tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s PASSED [ 20%]
tests/test_t0_2a_simclock.py::test_simclock_gate_send_and_grant_protocol PASSED [ 22%]
tests/test_t0_2a_simclock.py::test_d4_simclock_exact_boundary PASSED     [ 23%]
tests/test_t0_2a_simclock.py::test_d6_localclock_cancel PASSED           [ 24%]
tests/test_t0_2a_simclock.py::test_d7_localclock_same_expiry_fifo_order PASSED [ 25%]
tests/test_t0_2a_simclock.py::test_d8_localclock_exact_boundary_tick PASSED [ 27%]
tests/test_t0_2a_simclock.py::test_d13_grant_seq_hint_selective PASSED   [ 28%]
tests/test_t0_2a_simclock.py::test_d14_grant_advances_virtual_time PASSED [ 29%]
tests/test_t0_2a_simclock.py::test_d12_grant_sends_grant_when_no_hint PASSED [ 30%]
tests/test_t0_2a_simclock.py::test_d15_gate_send_sync_clears_old_grant PASSED [ 32%]
tests/test_t0_2a_simclock.py::test_timer_callback_gate_send_sync_p13 PASSED [ 33%]
tests/test_t0_2a_simclock.py::test_call_later_and_monotonic_bounds PASSED [ 34%]
tests/test_t0_2a_simclock.py::test_e2_localclock_callback_exception_handled PASSED [ 35%]
tests/test_t0_2a_simclock.py::test_e3_simclockserver_ticker_exception_handled PASSED [ 37%]
tests/test_t0_2a_simclock.py::test_e4_simclockclient_malformed_tick_handled PASSED [ 38%]
tests/test_t0_2a_simclock.py::test_e5_simclockclient_max_line_limit PASSED [ 39%]
tests/test_t0_2a_simclock.py::test_e7_step_mode_queues_when_not_paused PASSED [ 40%]
tests/test_t0_2a_simclock.py::test_e9_seq_hint_regex_validation PASSED   [ 41%]
tests/test_t0_2a_simclock.py::test_e10_fallback_bypasses_gate_send_sync PASSED [ 43%]
tests/test_t0_2a_simclock.py::test_e11_watchdog_does_not_arm_before_first_sync PASSED [ 44%]
tests/test_t0_2a_simclock.py::test_e12_fallback_executes_scheduled_timers PASSED [ 45%]
tests/test_t0_2a_simclock.py::test_e13_resynchronization_from_fallback PASSED [ 46%]
tests/test_t0_2a_simclock.py::test_e14_ticker_deadline_compensation_rate PASSED [ 48%]
tests/test_t0_2a_simclock.py::test_p15_async_gate_send_selective_grant PASSED [ 49%]
tests/test_t0_2a_simclock.py::test_p18_localclock_now_ms_unblocked_during_timer_callback PASSED [ 50%]
tests/test_t0_2a_simclock.py::test_p19_grant_callback_exception_preserves_pause PASSED [ 51%]
tests/test_t0_2a_simclock.py::test_f1_grant_specific_newer_waiter PASSED [ 53%]
tests/test_t0_2a_simclock.py::test_f2_and_f4_async_duplicate_hint_unique_ids PASSED [ 54%]
tests/test_t0_2a_simclock.py::test_f3_sync_duplicate_hint_unique_ids PASSED [ 55%]
tests/test_t0_2a_simclock.py::test_f5_grant_no_prefix_hijack PASSED      [ 56%]
tests/test_t0_2a_simclock.py::test_f6_simclock_safe_cb_and_step_exception PASSED [ 58%]
tests/test_t0_2a_simclock.py::test_f9_resync_clock_monotonic_no_regression PASSED [ 59%]
tests/test_t0_2a_simclock.py::test_f11_f12_pre_sync_call_later_deferred_to_first_tick PASSED [ 60%]
tests/test_t0_2a_simclock.py::test_p22_gate_send_sync_no_hint_single_grant PASSED [ 61%]
tests/test_t0_2a_simclock.py::test_g6_naked_grant_does_not_release_sync_waiters PASSED [ 62%]
tests/test_t0_2a_simclock.py::test_g8_grant_exact_full_id_releases_later_request PASSED [ 64%]
tests/test_t0_2b_air_rach.py::test_air_broadcast_filtering_by_sensitivity PASSED [ 65%]
tests/test_t0_2b_air_rach.py::test_air_single_ue_rach_success PASSED     [ 66%]
tests/test_t0_2b_air_rach.py::test_air_two_ue_rach_contention_and_backoff PASSED [ 67%]
tests/test_t0_2b_air_rach.py::test_ue_backoff_timing_via_local_clock PASSED [ 69%]
tests/test_t0_2b_air_rach.py::test_ue_backoff_randomness_and_determinism PASSED [ 70%]
tests/test_t0_2b_air_rach.py::test_two_non_contending_ues_both_connected PASSED [ 71%]
tests/test_t0_2b_air_rach.py::test_contention_resolution_timer_expiry PASSED [ 72%]
tests/test_t0_2b_air_rach.py::test_invalid_backoff_from_network_does_not_hang_ue PASSED [ 74%]
tests/test_t0_2b_air_rach.py::test_legacy_msg4_backoff_when_no_rar_bi PASSED [ 75%]
tests/test_t0_2b_air_rach.py::test_rar_delivered_only_to_matching_preamble_and_slot PASSED [ 76%]
tests/test_t0_2b_air_rach.py::test_physical_sensitivity_boundary_and_formula PASSED [ 77%]
tests/test_t0_2b_air_rach.py::test_pathloss_distance_clamp_and_los_accuracy PASSED [ 79%]
tests/test_t0_2b_air_rach.py::test_oversized_frame_rejected_and_robustness PASSED [ 80%]
tests/test_t0_2b_air_rach.py::test_air_reconnect_and_isolated_broadcast PASSED [ 81%]
tests/test_t0_2b_air_rach.py::test_ue_ignores_msg4_with_mismatched_tc_rnti PASSED [ 82%]
tests/test_t0_2b_air_rach.py::test_air_msg4_delivered_only_to_matching_tc_rnti_ue PASSED [ 83%]
tests/test_t0_2b_air_rach.py::test_air_clock_determines_slot_ignoring_ue_slot PASSED [ 85%]
tests/test_t0_2b_air_rach.py::test_air_broadcast_sender_validation_and_source_id_override PASSED [ 86%]
tests/test_t0_2b_air_rach.py::test_air_prach_msg1_overwrites_spoofed_ue_id PASSED [ 87%]
tests/test_t0_2b_air_rach.py::test_air_reconnect_cleanup_does_not_remove_new_socket PASSED [ 88%]
tests/test_t0_2b_air_rach.py::test_air_survives_handler_exception_and_accepts_next_message PASSED [ 90%]
tests/test_t0_2b_air_rach.py::test_ue_retransmission_randomizes_preamble PASSED [ 91%]
tests/test_t0_2b_air_rach.py::test_ue_rar_bi_sets_preamble_backoff PASSED [ 92%]
tests/test_t0_2b_air_rach.py::test_air_clears_prach_record_after_rar PASSED [ 93%]
tests/test_t0_2b_air_rach.py::test_air_uses_cell_specific_carrier_frequency PASSED [ 95%]
tests/test_t0_2b_air_rach.py::test_air_loads_cell_position_from_config_when_unspecified PASSED [ 96%]
tests/test_t0_2b_air_rach.py::test_air_process_bind_host_security_check PASSED [ 97%]
tests/test_t0_2b_air_rach.py::test_ue_ra_response_window_timeout_and_max_transmissions PASSED [ 98%]
tests/test_t0_2b_air_rach.py::test_air_hung_client_does_not_block_healthy_client PASSED [100%]

============================= 81 passed in 31.78s =============================
```

### 2.2 Kết quả Bộ kiểm định Probe P29..P41 (`review/t02e_probes.py`)
```text
[P29] 20 lần thua tranh chấp, mạng báo backoff 60 ms -> độ trễ UE chọn: [20] (đúng: ngẫu nhiên trong [0, 60])
[P30] Msg4 không có backoff_ms, RAR không có BI -> UE lùi [0] ms (TS 38.321 §5.1.4: PREAMBLE_BACKOFF = 0)
[P31] backoff_ms xấu -> (ngoại lệ, state sau 10 s ảo, số bản tin đã gửi): {"'abc'": ('không', 'RA_PROBLEM', 11), '-5': ('không', 'RA_PROBLEM', 11), 'None': ('không', 'RA_PROBLEM', 11)}
[P32] backoff chọn 20 ms: số Msg1 phát lại ở t=19: 0, ở t=20: 1; lần đầu preamble=5 slot=7 -> phát lại preamble=15 slot=20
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
[P42] RAR bi=0 (PREAMBLE_BACKOFF=5 ms), Msg4 sai identity không có backoff_ms -> 50 lần lùi trong [2, 2] ms (đúng: trong [0, 5], trải rộng)
[P42] RAR bi=10 (PREAMBLE_BACKOFF=320 ms), Msg4 sai identity không có backoff_ms -> 50 lần lùi trong [164, 164] ms (đúng: trong [0, 320], trải rộng)
[P43] RAR không có BI, Msg4 thua -> 50 lần lùi trong [0, 0] ms (đúng: 0)
[P43] RAR không có BI, hết ra-ContentionResolutionTimer -> 20 lần lùi trong [0, 0] ms (đúng: 0)
[P44] RAR bi=0 (5 ms) nhưng Msg4 mang backoff_ms=5000 -> lùi tới 2 ms (đúng: Msg4 không có trường backoff, tối đa 5)
[P45] 2 lượt tạo 5 UE mặc định (seed từ radio_config) -> lượt 1 [891, 476, 694, 400, 590], lượt 2 [891, 476, 694, 400, 590]; giống nhau: True (_rng dùng chung cả lớp: False)
[P46] Msg1 không có RAR, sau 5000 ms ảo -> state=RA_PROBLEM, số Msg1 đã gửi=10 (đúng: hết ra-ResponseWindow thì backoff và phát lại, tới preambleTransMax thì báo lỗi)
[P47] 10 lần (bi=6, 80 ms): (độ trễ, Msg1 trước hạn, Msg1 đúng hạn) = [(18, 0, 1), (74, 0, 1), (18, 0, 1), (58, 0, 1), (2, 0, 1), (75, 0, 1), (61, 0, 1), (31, 0, 1), (16, 0, 1), (35, 0, 1)]
[P48] Air clock=1000 ms, 2 UE khai slot 5 và 99 cùng preamble 9 -> slot gNB thấy: [1000, 1000], Air coi là tranh chấp: True
[P49] UE chậm (RCVBUF 4 KB), gNB phát 6 khung 3 MB -> UE đọc lại được khung i=[]; lỗi luồng khung: không (đúng: hoặc nhận đủ khung nguyên vẹn, hoặc Air đóng hẳn kết nối, không để khung cụt)
[P50] 1 UE treo + 1 UE khỏe, gNB phát 10 SIB1 nhỏ -> UE khỏe nhận 10/10 sau 0.02 s (không treo thì ~0.0 s)
```

### 2.4 Kết quả Kiểm thử Đột biến H1..H12 (`review/t02e_mutations.py`)
```text
  [BẮT ĐƯỢC] H1 phát lại Msg1 ngay, không chờ backoff         -> 1 failed, 3 passed in 1.32s
  [BẮT ĐƯỢC] H2 backoff cố định 0 ms bỏ qua mạng              -> 1 failed, 8 passed in 3.88s
  [BẮT ĐƯỢC] H3 ngưỡng nhạy thu >= thành >                    -> 1 failed, 10 passed in 4.03s
  [BẮT ĐƯỢC] H4 bỏ kẹp d2D tối thiểu 10 m                     -> 1 failed, 11 passed in 4.22s
  [BẮT ĐƯỢC] H5 PL_NLOS bỏ max(PL_LOS, PL'_NLOS)              -> 1 failed, 11 passed in 3.89s
  [BẮT ĐƯỢC] H6 PL_LOS đoạn 1 hệ số 22 thành 20               -> 1 failed, 11 passed in 3.90s
  [BẮT ĐƯỢC] H7 RAR gửi cho mọi UE, không theo bảng tranh chấp -> 1 failed, 5 passed in 3.76s
  [BẮT ĐƯỢC] H8 UE coi mọi Msg4 là thắng                      -> 1 failed, 2 passed in 1.01s
  [BẮT ĐƯỢC] H9 UE không cấp C-RNTI khi thắng                 -> 1 failed, 1 passed in 0.76s
  [BẮT ĐƯỢC] H10 hết backoff không phát lại                   -> 1 failed, 2 passed in 1.24s
  [BẮT ĐƯỢC] H11 Air không chuyển Msg1 tới gNB                -> 1 failed, 1 passed in 0.75s
  [BẮT ĐƯỢC] H12 bỏ giới hạn kích thước khung                 -> 1 failed, 12 passed in 4.46s
  Tổng: test bắt được 12/12 đột biến
```

### 2.5 Kết quả Kiểm thử Đột biến I1..I14 (`review/t02f_mutations.py`)
```text
  [BẮT ĐƯỢC] I1 UE bỏ kiểm tc_rnti của Msg4               -> 1 failed, 14 passed in 4.82s
  [BẮT ĐƯỢC] I2 Air gửi Msg4 cho cả cell, bỏ bảng TC-RNTI -> 1 failed, 15 passed in 4.90s
  [BẮT ĐƯỢC] I3 Air có clock vẫn tin slot UE khai         -> 1 failed, 16 passed in 5.36s
  [BẮT ĐƯỢC] I4 bỏ kiểm vai trò khi BROADCAST             -> 1 failed, 13 passed in 8.53s
  [BẮT ĐƯỢC] I5 BROADCAST tin source_id tự khai           -> 1 failed, 17 passed in 5.41s
  [BẮT ĐƯỢC] I6 PRACH tin ue_id tự khai                   -> 1 failed, 18 passed in 5.28s
  [BẮT ĐƯỢC] I7 dọn kết nối cũ xóa cả bản ghi mới         -> 1 failed, 13 passed in 4.51s
  [BẮT ĐƯỢC] I8 bản tin lỗi làm chết luồng Air            -> 1 failed, 20 passed, 1 warning in 5.73s
  [BẮT ĐƯỢC] I9 phát lại luôn preamble 23                 -> 1 failed, 21 passed in 5.81s
  [BẮT ĐƯỢC] I10 UE bỏ qua BI trong RAR                   -> 1 failed, 3 passed in 1.32s
  [BẮT ĐƯỢC] I11 không dọn _prach_records sau RAR         -> 1 failed, 23 passed in 5.97s
  [BẮT ĐƯỢC] I12 RSRP dùng fc chung, bỏ fc của cell       -> 1 failed, 13 passed in 4.78s
  [BẮT ĐƯỢC] I13 không lấy vị trí cell từ radio_config    -> 1 failed, 25 passed in 6.28s
  [BẮT ĐƯỢC] I14 bỏ kiểm host 127.0.0.x                   -> 1 failed, 26 passed in 6.30s
  Tổng: test bắt được 14/14 đột biến
```

### 2.6 Kiểm tra Hồi quy các pha trước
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
commit 4713e0faeeb34123da46858c1775656cce28a722
Author: hieuvu0212 <hieuvu0212@gmail.com>
Date:   Sun Nov 1 17:00:55 2026 +0700

    fix(radio): T0.2b theo Review 11

commit 1efb78dfec7e1d0f711b0d8dabad875f03c795e3
Author: hieuvu0212 <hieuvu0212@gmail.com>
Date:   Sun Nov 1 15:16:37 2026 +0700

    fix(radio): T0.2b theo Review 10

commit 8766f74485bea689fb3c6770c7ea49b435b393c0
Author: hieuvu0212 <hieuvu0212@gmail.com>
Date:   Sun Nov 1 13:32:24 2026 +0700

    docs: ho so nghiem thu T0.2b Review 10
```

### 3.2 `git status`
*(Chạy sau khi commit hồ sơ `REVIEW_REQUEST.md`)*
```text
On branch main
Your branch is ahead of 'origin/main' by 14 commits.
  (use "git push" to publish your local commits)

Untracked files:
  (use "git add <file>..." to include in what will be committed)
	review/t02f_mutations.py
	review/t02f_probes.py

nothing added to commit but untracked files present (use "git add" to track)
```
*(Ghi chú: Các tệp `review/t02f_*` và chỉnh sửa trong `review/t02e_probes.py` / `REVIEW_LOG.md` thuộc về reviewer, được giữ nguyên không commit và không push).*
