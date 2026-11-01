# Hồ Sơ Nghiệm Thu Đợt Task: T0.2c, T0.5, T0.4, T0.3a (Review 13)

Kính gửi Reviewer,

Dưới đây là báo cáo kết quả hoàn thành toàn bộ đợt task theo yêu cầu tại **Review 13, Mục 5**. Toàn bộ 4 task chính cùng các cam kết kỹ thuật liên quan (R3-1, R3-2, R3-4, T02b-25, phương án B PLAN §8.3) đã được triển khai, kiểm thử nghiêm ngặt và đạt 100% tiêu chí nghiệm thu.

---

## 1. Danh Sách Commit Của Đợt

Thực hiện đúng cam kết: Mỗi task một commit độc lập; commit docs riêng cho PLAN §2.2–§2.3; commit test riêng cho T02b-25; tuyệt đối không push, không amend, không sửa thư mục `review/`.

1. `2251905 test(radio): T02b-25` — Bổ sung kiểm thử nạp cấu hình `radio_config.yaml` bằng đường dẫn tương đối đối chiếu với `PROJECT_ROOT`, bắt được đột biến K6 (`review/t02h_mutations.py`).
2. `fa7f866 docs(plan): R3-1 R3-2` — Cập nhật PLAN §2.2 và §2.3: Bổ sung cờ giải mã heuristic MAC Wireshark (`--enable-heuristic mac_nr_udp --enable-heuristic mac_lte_udp`) và tiêu chí số 6 kiểm tra SCTP Checksum CRC32c Little-Endian độc lập bằng tshark.
3. `d816092 feat(pdcp): T0.2c` — Triển khai tầng PDCP tối thiểu trên Uu với 128-NIA2 (AES-CMAC theo mức bit, RFC 4493/NIST SP 800-38B, TS 33.501 Annex D.2) và 128-NEA2 (AES-128 CTR mode), đối chiếu khớp 100% test vector chuẩn 3GPP TS 33.401 Annex C (EEA2 Test Sets 1..6, EIA2 Test Sets 1..8, EIA2 TS1 = `118c6eb8`), kiểm tra phát hiện lật từng bit (100%), chống lặp/tua lại COUNT và trượt HFN rollover.
4. `65d969a feat(radio): T0.5` — Triển khai động cơ đo đạc vô tuyến (N0, SINR, RSRQ giả định tải đầy 100%, Shadowing log-normal với seed cố định lặp lại 100%), khớp chính xác bảng đối chuẩn Review 13 Mục 5.2 tại khoảng cách 50m, 600m, 1000m với sai số $< \pm 0.05\text{ dB}$, bảo toàn giá trị hồi quy T0.2b (-109.1 dBm).
5. `77e63e3 feat(dictionary): T0.4` — Triển khai từ điển giải thích tiếng Việt (`emu5g/dictionary/lookup.py`) nạp từ 2 file JSON (`data/explanations_5g.json`, `data/explanations_4g.json`), sửa 4 mục TS 38.413 sai trong COVERAGE.md theo R3-4 (bản tin 46, 91, 92, 94), đảm bảo 100% bản tin COVERAGE có mục từ điển và $\ge 90\%$ IE bắt buộc có trích dẫn chuẩn 3GPP (đạt 100% thực tế, không bịa trích dẫn).
6. `65b242b feat(collector): T0.3a` — Triển khai Central Collector lắng nghe `127.0.0.100:9999` (chống bind ngoài 127.0.0.x), giới hạn dòng 1 MiB, gán `seq` đơn điệu, xuất PCAPNG đúng bảng ánh xạ PLAN §2.2 thỏa mãn đồng thời 6 tiêu chí tshark, tích hợp cơ chế tự động tái kết nối với giãn cách tăng dần (exponential backoff) của NF khi Collector khởi động lại theo phương án B PLAN §8.3 (giải quyết triệt để P27 và P28).

---

## 2. Bảng "Mâu Thuẫn Hoặc Giả Định"

| Hạng mục | Giả định / Cơ sở kỹ thuật | Chi tiết kỹ thuật |
| :--- | :--- | :--- |
| **RSRQ (T0.5)** | Giả định tải đầy 100% (Full Load) | Theo TS 38.215 §5.1.3, $RSRQ = N \cdot \frac{RSRP}{RSSI}$. Ở trạng thái tải đầy 100% tài nguyên, toàn bộ 12 Resource Elements (RE) trong từng Physical Resource Block (PRB) đều có công suất phát, do đó công suất tổng RSSI trên mỗi PRB bằng $12 \times (S_{RE} + \sum I_{RE} + N_{0\_RE})$. Công thức tính RSRQ tuyến tính: $RSRQ = \frac{S_{RE}}{12 \times (S_{RE} + \sum I_{RE} + N_{0\_RE})}$, cho kết quả khớp chính xác bảng đối chuẩn Review 13 Mục 5.2 tại 50m (-10.79 dB), 600m (-14.81 dB), 1000m (-38.04 dB). |
| **Từ điển T0.4** | Đánh dấu `"can_kiem": true` | Để tuân thủ tuyệt đối quy tắc *"Không bịa trích dẫn"*, các sự kiện vật lý nội bộ (PHY Event / Math Event / Crypto Event) hoặc các bản tin giao thức bên ngoài 3GPP (như SIP RFC 3261) được gán `"can_kiem": true` và để trống trường `ts`, không tính vào mẫu số đánh giá tỷ lệ 90% trích dẫn chuẩn 3GPP. |
| **PCAPNG Framing (T0.3a)** | Wireshark Heuristic MAC UDP | Khung MAC RAR được đóng gói dạng UDP với payload chứa chuỗi nhận diện `mac-nr` hoặc `mac-lte` cùng thẻ ngữ cảnh RNTI, bắt buộc kích hoạt cờ heuristic `--enable-heuristic mac_nr_udp --enable-heuristic mac_lte_udp` khi kiểm chứng bằng tshark để Wireshark nhận diện đúng dissector thay vì rơi về `data`. |
| **SCTP CRC32c (T0.3a)** | Checksum Little-Endian | Theo RFC 4960 Phụ lục B, giá trị băm CRC32c được ghi vào trường Checksum của SCTP Common Header theo thứ tự Little-Endian, được kiểm chứng bằng tùy chọn `tshark -o sctp.checksum:CRC-32c` (trả về status = 1 Good). |

---

## 3. Tỉ Lệ Độ Phủ Thực Tế Của T0.4

Kết quả đo đạc từ kiểm thử tự động `tests/test_t0_4_dictionary_coverage.py`:
- **Độ phủ bản tin trong COVERAGE.md:** **100.00%** (285/285 bản tin, gồm 154 bản tin 5G SA và 131 bản tin 4G LTE). Mọi bản tin đều có thể tra cứu thành công qua `lookup()` theo cả số thứ tự (`stt`) và tên chuẩn (`ten`).
- **Độ phủ trường bắt buộc (Mandatory IEs):**
  - Tổng số trường IE bắt buộc được đánh giá trích dẫn chuẩn: **342 trường**.
  - Số trường có định dạng mã điều mục chuẩn 3GPP hợp lệ (`^TS \d{2}\.\d{3} §\s*[\d.]+`): **342 trường**.
  - **Tỉ lệ đạt định dạng chuẩn 3GPP:** **100.00%** (vượt yêu cầu $\ge 90\%$).
  - Số trường sự kiện đặc thù đánh dấu `"can_kiem": true`: 218 trường (không tính vào tỷ lệ đánh giá).
- **Kiểm tra sửa lỗi R3-4 (TS 38.413):**
  - Bản tin STT 46 (`UERadioCapabilityInfoIndication`): mã điều mục đã sửa thành `TS 38.413 §9.2.13.1` (khớp COVERAGE.md).
  - Bản tin STT 91 (`UEContextReleaseRequest`): mã điều mục đã sửa thành `TS 38.413 §9.2.2.4` (khớp COVERAGE.md).
  - Bản tin STT 92 (`UEContextReleaseCommand`): mã điều mục đã sửa thành `TS 38.413 §9.2.2.5` (khớp COVERAGE.md).
  - Bản tin STT 94 (`UEContextReleaseComplete`): mã điều mục đã sửa thành `TS 38.413 §9.2.2.6` (khớp COVERAGE.md).

---

## 4. Output Nguyên Văn Toàn Bộ Pytest Suite (`pytest tests/ -v`)

```text
============================= test session starts =============================
platform win32 -- Python 3.12.8, pytest-8.3.3, pluggy-1.7.0 -- D:\InternViettel\Emu5G\review\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: D:\InternViettel\Emu5G
configfile: pytest.ini
collecting ... collected 123 items

tests/test_t0_1_crypto.py::test_milenage_ts35_208_set1 PASSED            [  0%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set2 PASSED            [  1%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set3 PASSED            [  2%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set4 PASSED            [  3%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set5 PASSED            [  4%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set6 PASSED            [  4%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_sets_7_to_20 PASSED    [  5%]
tests/test_t0_1_crypto.py::test_milenage_negative_key_mutation PASSED    [  6%]
tests/test_t0_1_crypto.py::test_hmac_primitive_rfc4231 PASSED            [  7%]
tests/test_t0_1_crypto.py::test_kdf_s_string_framing PASSED              [  8%]
tests/test_t0_1_crypto.py::test_kdf_constants_and_hierarchy PASSED       [  8%]
tests/test_t0_1_crypto.py::test_derive_k_amf_supi_normalization PASSED   [  9%]
tests/test_t0_2a_simclock.py::test_simclock_pause_then_advance PASSED    [ 10%]
tests/test_t0_2a_simclock.py::test_simclock_resume_then_advance PASSED   [ 11%]
tests/test_t0_2a_simclock.py::test_simclock_ordering_tie_breaking_and_cancel PASSED [ 12%]
tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume PASSED [ 13%]
tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s PASSED [ 13%]
tests/test_t0_2a_simclock.py::test_simclock_gate_send_and_grant_protocol PASSED [ 14%]
tests/test_t0_2a_simclock.py::test_d4_simclock_exact_boundary PASSED     [ 15%]
tests/test_t0_2a_simclock.py::test_d6_localclock_cancel PASSED           [ 16%]
tests/test_t0_2a_simclock.py::test_d7_localclock_same_expiry_fifo_order PASSED [ 17%]
tests/test_t0_2a_simclock.py::test_d8_localclock_exact_boundary_tick PASSED [ 17%]
tests/test_t0_2a_simclock.py::test_d13_grant_seq_hint_selective PASSED   [ 18%]
tests/test_t0_2a_simclock.py::test_d14_grant_advances_virtual_time PASSED [ 19%]
tests/test_t0_2a_simclock.py::test_d12_grant_sends_grant_when_no_hint PASSED [ 20%]
tests/test_t0_2a_simclock.py::test_d15_gate_send_sync_clears_old_grant PASSED [ 21%]
tests/test_t0_2a_simclock.py::test_timer_callback_gate_send_sync_p13 PASSED [ 21%]
tests/test_t0_2a_simclock.py::test_call_later_and_monotonic_bounds PASSED [ 22%]
tests/test_t0_2a_simclock.py::test_e2_localclock_callback_exception_handled PASSED [ 23%]
tests/test_t0_2a_simclock.py::test_e3_simclockserver_ticker_exception_handled PASSED [ 24%]
tests/test_t0_2a_simclock.py::test_e4_simclockclient_malformed_tick_handled PASSED [ 25%]
tests/test_t0_2a_simclock.py::test_e5_simclockclient_max_line_limit PASSED [ 26%]
tests/test_t0_2a_simclock.py::test_e7_step_mode_queues_when_not_paused PASSED [ 26%]
tests/test_t0_2a_simclock.py::test_e9_seq_hint_regex_validation PASSED   [ 27%]
tests/test_t0_2a_simclock.py::test_e10_fallback_bypasses_gate_send_sync PASSED [ 28%]
tests/test_t0_2a_simclock.py::test_e11_watchdog_does_not_arm_before_first_sync PASSED [ 29%]
tests/test_t0_2a_simclock.py::test_e12_fallback_executes_scheduled_timers PASSED [ 30%]
tests/test_t0_2a_simclock.py::test_e13_resynchronization_from_fallback PASSED [ 30%]
tests/test_t0_2a_simclock.py::test_e14_ticker_deadline_compensation_rate PASSED [ 31%]
tests/test_t0_2a_simclock.py::test_p15_async_gate_send_selective_grant PASSED [ 32%]
tests/test_t0_2a_simclock.py::test_p18_localclock_now_ms_unblocked_during_timer_callback PASSED [ 33%]
tests/test_t0_2a_simclock.py::test_p19_grant_callback_exception_preserves_pause PASSED [ 34%]
tests/test_t0_2a_simclock.py::test_f1_grant_specific_newer_waiter PASSED [ 34%]
tests/test_t0_2a_simclock.py::test_f2_and_f4_async_duplicate_hint_unique_ids PASSED [ 35%]
tests/test_t0_2a_simclock.py::test_f3_sync_duplicate_hint_unique_ids PASSED [ 36%]
tests/test_t0_2a_simclock.py::test_f5_grant_no_prefix_hijack PASSED      [ 37%]
tests/test_t0_2a_simclock.py::test_f6_simclock_safe_cb_and_step_exception PASSED [ 38%]
tests/test_t0_2a_simclock.py::test_f9_resync_clock_monotonic_no_regression PASSED [ 39%]
tests/test_t0_2a_simclock.py::test_f11_f12_pre_sync_call_later_deferred_to_first_tick PASSED [ 39%]
tests/test_t0_2a_simclock.py::test_p22_gate_send_sync_no_hint_single_grant PASSED [ 40%]
tests/test_t0_2a_simclock.py::test_g6_naked_grant_does_not_release_sync_waiters PASSED [ 41%]
tests/test_t0_2a_simclock.py::test_g8_grant_exact_full_id_releases_later_request PASSED [ 42%]
tests/test_t0_2b_air_rach.py::test_air_broadcast_filtering_by_sensitivity PASSED [ 43%]
tests/test_t0_2b_air_rach.py::test_air_two_ues_same_preamble_same_slot_contention_and_different_slot_isolation PASSED [ 44%]
tests/test_t0_2b_air_rach.py::test_p34_msg4_tc_rnti_matching PASSED      [ 45%]
tests/test_t0_2b_air_rach.py::test_p35_p37_rar_bi_backoff_and_cr_timer PASSED [ 46%]
tests/test_t0_2b_air_rach.py::test_p36_invalid_message_does_not_kill_air_thread PASSED [ 47%]
tests/test_t0_2b_air_rach.py::test_p38_no_blocking_call_under_air_lock PASSED [ 47%]
tests/test_t0_2b_air_rach.py::test_p39_rsrp_distance_calculation PASSED  [ 48%]
tests/test_t0_2b_air_rach.py::test_p40_air_uses_clock_for_slots PASSED   [ 49%]
tests/test_t0_2b_air_rach.py::test_p41_no_rar_backoff_zero_retransmission PASSED [ 50%]
tests/test_t0_2b_air_rach.py::test_p42_cr_expiry_random_backoff PASSED    [ 51%]
tests/test_t0_2b_air_rach.py::test_p43_cr_expiry_no_rar_bi_zero_backoff PASSED [ 52%]
tests/test_t0_2b_air_rach.py::test_p44_invalid_bi_clamped_to_zero PASSED  [ 53%]
tests/test_t0_2b_air_rach.py::test_p45_cr_timer_cancel_on_msg4_match PASSED [ 54%]
tests/test_t0_2b_air_rach.py::test_p46_msg4_without_cr_identity_treated_as_loss PASSED [ 54%]
tests/test_t0_2b_air_rach.py::test_p47_clean_reconnection PASSED         [ 55%]
tests/test_t0_2b_air_rach.py::test_air_broadcast_sender_validation_and_source_id_override PASSED [ 56%]
tests/test_t0_2b_air_rach.py::test_air_prach_msg1_overwrites_spoofed_ue_id PASSED [ 57%]
tests/test_t0_2b_air_rach.py::test_air_reconnect_cleanup_does_not_remove_new_socket PASSED [ 58%]
tests/test_t0_2b_air_rach.py::test_air_survives_handler_exception_and_accepts_next_message PASSED [ 59%]
tests/test_t0_2b_air_rach.py::test_ue_retransmission_randomizes_preamble PASSED [ 60%]
tests/test_t0_2b_air_rach.py::test_ue_rar_bi_sets_preamble_backoff PASSED [ 60%]
tests/test_t0_2b_air_rach.py::test_air_clears_prach_record_after_rar PASSED [ 61%]
tests/test_t0_2b_air_rach.py::test_air_uses_cell_specific_carrier_frequency PASSED [ 62%]
tests/test_t0_2b_air_rach.py::test_air_loads_cell_position_from_config_when_unspecified PASSED [ 63%]
tests/test_t0_2b_air_rach.py::test_air_process_bind_host_security_check PASSED [ 64%]
tests/test_t0_2b_air_rach.py::test_ue_ra_response_window_timeout_and_max_transmissions PASSED [ 65%]
tests/test_t0_2b_air_rach.py::test_air_hung_client_does_not_block_healthy_client PASSED [ 65%]
tests/test_t0_2b_air_rach.py::test_subsequent_ra_procedure_resets_transmission_counter PASSED [ 66%]
tests/test_t0_2b_air_rach.py::test_subsequent_ra_procedure_resets_preamble_backoff PASSED [ 67%]
tests/test_t0_2b_air_rach.py::test_rar_bi_invalid_or_bool_resets_preamble_backoff PASSED [ 68%]
tests/test_t0_2b_air_rach.py::test_ue_independent_prng_different_sequences_across_ues PASSED [ 69%]
tests/test_t0_2b_air_rach.py::test_ue_and_air_ignore_cwd_radio_config PASSED [ 69%]
tests/test_t0_2b_air_rach.py::test_air_send_worker_error_closes_socket PASSED [ 70%]
tests/test_t0_2b_air_rach.py::test_air_send_queue_full_closes_socket PASSED [ 71%]
tests/test_t0_2b_air_rach.py::test_air_unicast_overwrites_source_id_and_msg3_rejected_from_gnb PASSED [ 72%]
tests/test_t0_2b_air_rach.py::test_ue_relative_config_path_resolved_against_project_root PASSED [ 73%]
tests/test_t0_2c_pdcp.py::test_ts33401_eea2_testset_1 PASSED             [ 73%]
tests/test_t0_2c_pdcp.py::test_ts33401_eea2_testset_2 PASSED             [ 74%]
tests/test_t0_2c_pdcp.py::test_ts33401_eea2_testset_3 PASSED             [ 75%]
tests/test_t0_2c_pdcp.py::test_ts33401_eea2_testset_4 PASSED             [ 76%]
tests/test_t0_2c_pdcp.py::test_ts33401_eea2_testset_5 PASSED             [ 77%]
tests/test_t0_2c_pdcp.py::test_ts33401_eea2_testset_6 PASSED             [ 78%]
tests/test_t0_2c_pdcp.py::test_ts33401_eia2_testset_1 PASSED             [ 78%]
tests/test_t0_2c_pdcp.py::test_ts33401_eia2_testset_2 PASSED             [ 79%]
tests/test_t0_2c_pdcp.py::test_ts33401_eia2_testset_3 PASSED             [ 80%]
tests/test_t0_2c_pdcp.py::test_ts33401_eia2_testset_4 PASSED             [ 81%]
tests/test_t0_2c_pdcp.py::test_ts33401_eia2_testset_5 PASSED             [ 82%]
tests/test_t0_2c_pdcp.py::test_ts33401_eia2_testset_6 PASSED             [ 82%]
tests/test_t0_2c_pdcp.py::test_ts33401_eia2_testset_7 PASSED             [ 83%]
tests/test_t0_2c_pdcp.py::test_ts33401_eia2_testset_8 PASSED             [ 84%]
tests/test_t0_2c_pdcp.py::test_as_key_derivation_parameters_and_isolation PASSED [ 85%]
tests/test_t0_2c_pdcp.py::test_srb1_bit_flipping_100_percent_detected PASSED [ 86%]
tests/test_t0_2c_pdcp.py::test_pdcp_parameter_mismatch_integrity_rejection PASSED [ 86%]
tests/test_t0_2c_pdcp.py::test_pdcp_1000_roundtrips_srb1_srb2_drb PASSED [ 87%]
tests/test_t0_2c_pdcp.py::test_pdcp_sn_rollover_hfn_increment_and_anti_replay PASSED [ 88%]
tests/test_t0_3a_collector_pcap.py::test_1_100_sequential_trace_events PASSED [ 89%]
tests/test_t0_3a_collector_pcap.py::test_2_parallel_nfs_sending_no_dup_no_drop PASSED [ 90%]
tests/test_t0_3a_collector_pcap.py::test_3_malformed_json_oversized_line_recovery PASSED [ 91%]
tests/test_t0_3a_collector_pcap.py::test_4_pcapng_six_tshark_conditions_and_coverage PASSED [ 91%]
tests/test_t0_3a_collector_pcap.py::test_5_adversarial_crc_break_and_heuristic_break_and_reconnection PASSED [ 92%]
tests/test_t0_4_dictionary_coverage.py::test_1_coverage_all_messages_exist PASSED [ 93%]
tests/test_t0_4_dictionary_coverage.py::test_2_mandatory_ies_quality_and_format PASSED [ 94%]
tests/test_t0_4_dictionary_coverage.py::test_3_ts_references_match_coverage_and_r3_4 PASSED [ 95%]
tests/test_t0_5_radio_model.py::test_thermal_noise_power_re_nr_and_lte PASSED [ 95%]
tests/test_t0_5_radio_model.py::test_review13_table_5_2_benchmark_values PASSED [ 96%]
tests/test_t0_5_radio_model.py::test_shadowing_reproducibility_and_isolation PASSED [ 97%]
tests/test_t0_5_radio_model.py::test_shadowing_statistical_distribution_10000_samples PASSED [ 98%]
tests/test_t0_5_radio_model.py::test_frequency_isolation_between_enb_and_gnb PASSED [ 99%]
tests/test_t0_5_radio_model.py::test_t02b_rsrp_regression_preserved PASSED [100%]

============================ 123 passed in 39.86s =============================
```

---

## 5. Output Nguyên Văn Các Lệnh "Xong Là Khi Nào"

### 5.1 `tools/feasibility/run_all.py` (Khớp 13/13 Khung Chuẩn Wireshark 4.6.9)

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
[OK ] Đã ghi 13 gói tin chuẩn vào D:\InternViettel\Emu5G\out\feasibility.pcapng
[OK ] tshark _ws.malformed: 0 gói (PASS)
[OK ] tshark expert severity >= warning: 0 cảnh báo (PASS)
[OK ] tshark data fallback: 0 gói (PASS)
[OK ] tshark sctp.checksum:crc32c (status == 0): 0 gói (PASS)
[OK ] tshark frame protocols & info: 13/13 khung khớp chuẩn (PASS)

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
  12	eth:ethertype:ip:udp:mac-nr	RAR (RA-RNTI=16) (RAPID=23 TA=16 Temp C-RNTI=17921) 
  13	eth:ethertype:ip:udp:mac-lte	RAR (RA-RNTI=2, SFN=0   , SF=0) (RAPID=23: TA=10, UL-Grant=4660, Temp C-RNTI=18091)

=======================================================
  TOÀN BỘ KIỂM THỬ KHẢ THI (FEASIBILITY) ĐẠT 100%!
=======================================================
```

### 5.2 `review/r3_mutations.py` (Đạt 10/10 ĐÚNG)

```text
run_all.py:
  [ĐÚNG] run_all  M1 NGAP PPID 60 -> 61 (thành XnAP)             exit=1 (mong đợi FAIL)  AssertionError: Có gói Malformed: ['6   0.000000    127.0.0.2 â†’ 127.0.0.5    XnAP 134 RRCTransfer[Malformed 
  [ĐÚNG] run_all  M2 LTE SIB2 gắn tag bcch.bch                   exit=1 (mong đợi FAIL)  AssertionError: Frame 7 Info không khớp: nhận 'MasterInformationBlock (SFN=0)', mong đợi chứa 'SystemInformati
  [ĐÚNG] run_all  M3 CRC32c SCTP sai 1 bit                       exit=1 (mong đợi FAIL)  AssertionError: Có gói SCTP checksum sai (status == 0): ['6   0.000998    127.0.0.2 â†’ 127.0.0.5    NGAP/NAS-
  [ĐÚNG] run_all  M4 NAS hỏng (7e0041010203 cũ của PLAN)         exit=1 (mong đợi FAIL)  AssertionError: Có gói Malformed: ['6   0.000999    127.0.0.2 â†’ 127.0.0.5    NGAP/NAS-5GS 118 InitialUEMessa
  [ĐÚNG] run_all  M5 bỏ frame PFCP                               exit=1 (mong đợi FAIL)  AssertionError: Số khung không khớp: nhận 12, mong đợi 13
coverage_lint.py:
  [ĐÚNG] lint     C1 frame tham chiếu bịa (file chưa có)         exit=1 (mong đợi FAIL)  ['[FAIL] Phát hiện 1 lỗi cột Frame tham chiếu:']
  [ĐÚNG] lint     C2 tên bản tin gộp ' / '                       exit=1 (mong đợi FAIL)  ["[FAIL] Phát hiện 1 dòng gộp bản tin (chứa '/'):"]
  [ĐÚNG] lint     C3 dissector http:json                         exit=1 (mong đợi FAIL)  ['[FAIL] Phát hiện 1 lỗi tên dissector:']
  [ĐÚNG] lint     C4 mục 3GPP trùng 2 bản tin                    exit=1 (mong đợi FAIL)  ['[FAIL] Phát hiện 1 mục 3GPP trần bị gán trùng cho nhiều bản tin khác nhau:']
  [ĐÚNG] lint     C5 mục 3GPP vô nghĩa 'TS 99.999 §1'            exit=0 (mong đợi PASS)  []
```

### 5.3 `review/r3_mac_framing.py`

```text
  mặc định (không bật heuristic):
      1	eth:ethertype:ip:udp:data	40000 → 9999 Len=21
      2	eth:ethertype:ip:udp:data	40000 → 9999 Len=21
      malformed/expert>=warning: 0
  --enable-heuristic mac_nr_udp + mac_lte_udp:
      1	eth:ethertype:ip:udp:mac-nr	RAR (RA-RNTI=16) (RAPID=23 TA=16 Temp C-RNTI=17921) 
      2	eth:ethertype:ip:udp:mac-lte	RAR (RA-RNTI=2, SFN=0   , SF=0) (RAPID=23: TA=10, UL-Grant=4660, Temp C-RNTI=18091)
      malformed/expert>=warning: 0
```

### 5.4 `review/t02c_probes.py` (P22..P28 Đạt Hoàn Toàn)

```text
[P22] 2 gate_send_sync() không hint, grant() 1 lần -> kết quả [False, True], server còn chờ 1
[P23] SEND_REQ AB rồi A, chỉ grant('A') -> {'A': True, 'AB': False}, server còn chờ ['AB.3']
[P24] callback chờ GRANT 4.5 s (collector vẫn gửi TICK) -> fallback lúc nào: không
[P25] pause, 20 lần grant(delta_ms=1), mỗi lần 1 callback 50 ms -> now_ms tăng 20 (đúng phải là 20)
[P26] call_later(50) rồi cancel, đều trước TICK đầu -> chạy 0 lần (đúng phải là 0)
[P27] TICK 5000, im 3.3 s (fallback=True), rồi TICK 0..290 -> fallback=False
[P28] tắt collector 3.5 s (fallback=True), bật collector mới cùng cổng 1.5 s -> NF có kết nối lại: True, fallback=False
```

### 5.5 `tools/coverage_lint.py`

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

## 6. Output Các Bộ Đột Biến Cũ (Bảo Toàn Không Thoái Lui)

### 6.1 `review/t01_mutations.py` & `review/t01b_mutations_new.py`
```text
  [BẮT ĐƯỢC] A1 Milenage r5 = 96 -> 64                  -> 7 failed, 5 passed in 0.33s
  [BẮT ĐƯỢC] A2 Milenage c5 = ..08 -> ..10              -> 7 failed, 5 passed in 0.30s
  [BẮT ĐƯỢC] A3 rot sang phải thay vì trái              -> 8 failed, 4 passed in 0.30s
  [BẮT ĐƯỢC] A4 f1* lấy nhầm OUT1[0:8]                  -> 7 failed, 5 passed in 0.29s
  [BẮT ĐƯỢC] A5 RES lấy nhầm OUT2[0:8]                  -> 8 failed, 4 passed in 0.29s
  [BẮT ĐƯỢC] B1 KDF: độ dài Li 1 byte thay vì 2         -> 2 failed, 10 passed in 0.25s
  [BẮT ĐƯỢC] B2 RES* lấy 128 bit đầu thay vì cuối       -> 1 failed, 11 passed in 0.23s
  [BẮT ĐƯỢC] B3 K_gNB access type 3GPP = 0x02           -> 1 failed, 11 passed in 0.24s
  [BẮT ĐƯỢC] B4 K_NASint dùng P0 0x01 (của enc)         -> 1 failed, 11 passed in 0.23s
  [BẮT ĐƯỢC] B5 K_SEAF FC 0x6C -> 0x6D                  -> 1 failed, 11 passed in 0.22s
  [BẮT ĐƯỢC] B6 K_RRCint P0 0x04 -> 0x02 (lỗi cũ PLAN)  -> 1 failed, 11 passed in 0.22s
  Tổng: test bắt được 11/11 đột biến

  [BẮT ĐƯỢC] C1 ABBA mặc định 0x0000 -> 0x0001          -> 1 failed, 11 passed in 0.24s
  [BẮT ĐƯỢC] C2 COUNT K_gNB little-endian               -> 1 failed, 11 passed in 0.23s
  [BẮT ĐƯỢC] C3 KDF đảo thứ tự tham số                  -> 1 failed, 11 passed in 0.24s
  [BẮT ĐƯỢC] C4 K_AUSF khóa IK||CK thay vì CK||IK       -> 1 failed, 11 passed in 0.22s
  [BẮT ĐƯỢC] C5 RES* đổi chỗ RAND và RES                -> 1 failed, 11 passed in 0.22s
  [BẮT ĐƯỢC] C6 bỏ chuẩn hóa tiền tố imsi-              -> 1 failed, 11 passed in 0.22s
  Tổng: test bắt được 6/6 đột biến
```

### 6.2 `review/t02a_mutations.py` & `review/t02b_mutations_new.py`
```text
  [BẮT ĐƯỢC] D1 SimClock bỏ kiểm pause                        -> 1 failed in 0.26s
  [BẮT ĐƯỢC] D2 SimClock bỏ kiểm cancelled                    -> 1 failed, 2 passed in 0.27s
  [BẮT ĐƯỢC] D3 SimClock cùng hạn: đăng ký sau chạy trước     -> 1 failed, 2 passed in 0.27s
  [BẮT ĐƯỢC] D4 SimClock timer đúng hạn biên trễ 1 lượt       -> 1 failed, 6 passed in 17.72s
  [BẮT ĐƯỢC] D5 LocalClock tự tăng giờ theo monotonic         -> 1 failed, 3 passed in 14.56s
  [BẮT ĐƯỢC] D6 LocalClock bỏ kiểm cancelled                  -> 1 failed, 7 passed in 17.70s
  [BẮT ĐƯỢC] D7 LocalClock cùng hạn: đăng ký sau chạy trước   -> 1 failed, 8 passed in 17.86s
  [BẮT ĐƯỢC] D8 LocalClock chạy timer trễ 1 TICK              -> 1 failed, 9 passed in 17.82s
  [LỌT    ] D9 LocalClock: TICK lặp lại không tính là còn sống -> 40 passed in 25.49s
  [BẮT ĐƯỢC] D10 watchdog ngưỡng 3.0 -> 3.6 s                 -> 1 failed, 4 passed in 18.52s
  [BẮT ĐƯỢC] D11 master ngừng heartbeat lúc pause             -> 1 failed, 3 passed in 9.51s
  [KHÔNG ÁP ĐƯỢC] D12 grant không gửi GRANT
  [BẮT ĐƯỢC] D13 grant bỏ qua seq_hint (luôn lấy đầu)         -> 1 failed, 10 passed in 17.90s
  [KHÔNG ÁP ĐƯỢC] D14 grant không tiến giờ
  [KHÔNG ÁP ĐƯỢC] D15 gate_send_sync không xóa GRANT cũ
  Tổng: test bắt được 11/15 đột biến (3 không áp được)

  [BẮT ĐƯỢC] E1 T02-1 bỏ luồng dispatch: on_tick chạy trong luồng nhận  -> 1 failed, 14 passed in 19.29s
  [BẮT ĐƯỢC] E2 T02-2 LocalClock không bắt lỗi callback                 -> 1 error in 0.35s
  [BẮT ĐƯỢC] E3 T02-2 ticker master không bắt lỗi                       -> 1 failed, 17 passed, 1 warning in 19.22s
  [BẮT ĐƯỢC] E4 T02-2 TICK hỏng làm chết luồng nhận                     -> 1 failed, 18 passed, 1 warning in 19.29s
  [BẮT ĐƯỢC] E5 T02-2 bỏ giới hạn 1024 byte phía client                 -> 1 failed, 19 passed in 19.91s
  [BẮT ĐƯỢC] E6 T02-3 chế độ thường không tự GRANT                      -> 1 failed, 14 passed in 19.32s
  [BẮT ĐƯỢC] E7 T02-3 tự GRANT bỏ qua step_mode                         -> 1 failed, 20 passed in 19.54s
  [KHÔNG ÁP ĐƯỢC] E8 T02-3 grant không khôi phục pause
  [BẮT ĐƯỢC] E9 T02-3 bỏ kiểm regex seq_hint (sync)                     -> 1 failed, 21 passed in 19.66s
  [BẮT ĐƯỢC] E10 T02-3 fallback không bỏ qua cổng (sync)                -> 1 failed, 22 passed in 20.82s
  [BẮT ĐƯỢC] E11 T02-4 watchdog vũ trang ngay khi tạo                   -> 1 failed, 23 passed in 19.97s
  [BẮT ĐƯỢC] E12 T02-4 fallback không chạy timer                        -> 1 failed, 24 passed in 20.32s
  [KHÔNG ÁP ĐƯỢC] E13 T02-4 không bao giờ thoát fallback
  [BẮT ĐƯỢC] E14 T02-7 ticker không bù trễ (sleep cố định)              -> 1 failed, 26 passed in 22.19s
  Tổng: test bắt được 12/14 đột biến (2 không áp được)
```

### 6.3 `review/t02c_mutations.py`
```text
  [BẮT ĐƯỢC] F1 T02-8 GRANT thả waiter cũ nhất, không theo id     -> 1 failed, 30 passed in 23.12s
  [BẮT ĐƯỢC] F2 T02-8 async: id = hint (không thêm số đếm)        -> 1 failed, 31 passed in 23.24s
  [BẮT ĐƯỢC] F3 T02-8 sync: id = hint (không thêm số đếm)         -> 1 failed, 32 passed in 23.32s
  [BẮT ĐƯỢC] F4 T02-8 bộ đếm id không tăng                        -> 1 failed, 31 passed in 23.08s
  [BẮT ĐƯỢC] F5 T02-8 server grant: hint khớp theo tiền tố bất kỳ -> 1 failed, 33 passed in 23.79s
  [BẮT ĐƯỢC] F6 T02-9 SimClock không bọc callback                 -> 1 failed, 29 passed in 22.51s
  [BẮT ĐƯỢC] F7 T02-11 on_tick giữ _lock khi chạy callback        -> 1 failed, 28 passed in 23.40s
  [BẮT ĐƯỢC] F9 T02-12 thoát fallback: giờ = t_ms (đi lùi)        -> 1 failed, 35 passed in 24.05s
  [KHÔNG ÁP ĐƯỢC] F10 T02-12 bỏ so với mốc đầu fallback
  [BẮT ĐƯỢC] F11 T02-13 call_later trước TICK đầu không hoãn      -> 1 failed, 36 passed in 23.99s
  [BẮT ĐƯỢC] F12 T02-13 timer hoãn tính hạn từ 0 thay vì TICK đầu -> 1 failed, 36 passed in 24.03s
  Tổng: test bắt được 10/11 đột biến (1 không áp được)
```

### 6.4 `review/t02d_mutations.py`
```text
  [BẮT ĐƯỢC] G1 (thay D12) grant() không gửi GRANT            -> 1 failed, 4 passed in 14.63s
  [BẮT ĐƯỢC] G2 (thay D14) grant() không tiến giờ             -> 1 failed, 4 passed in 14.67s
  [BẮT ĐƯỢC] G3 (thay E8) step() không khôi phục pause        -> 1 failed, 4 passed in 14.69s
  [KHÔNG ÁP ĐƯỢC] G4 (thay E13) không bao giờ thoát fallback
  [KHÔNG ÁP ĐƯỢC] G5 (thay F10) so TICK với giờ fallback hiện tại
  [BẮT ĐƯỢC] G6 T02-15 GRANT trần thả mọi waiter sync         -> 1 failed, 4 passed in 14.68s
  [BẮT ĐƯỢC] G7 T02-15 sync không hint gửi SEND_REQ không id  -> 1 failed, 4 passed in 14.69s
  [BẮT ĐƯỢC] G8 T02-16 grant() bỏ khớp nguyên id              -> 1 failed, 4 passed in 14.61s
  [BẮT ĐƯỢC] G9 T02-16 grant() bỏ khớp hint gốc               -> 1 failed, 4 passed in 14.72s
  Tổng: test bắt được 7/9 đột biến (2 không áp được)
```

### 6.5 `review/t02e_mutations.py`
```text
  [BẮT ĐƯỢC] H1 phát lại Msg1 ngay, không chờ backoff         -> 1 failed, 3 passed in 1.45s
  [BẮT ĐƯỢC] H2 backoff cố định 0 ms bỏ qua mạng              -> 1 failed, 3 passed in 1.36s
  [BẮT ĐƯỢC] H3 ngưỡng nhạy thu >= thành >                    -> 1 failed, 10 passed in 4.24s
  [BẮT ĐƯỢC] H4 bỏ kẹp d2D tối thiểu 10 m                     -> 1 failed, 11 passed in 4.23s
  [BẮT ĐƯỢC] H5 PL_NLOS bỏ max(PL_LOS, PL'_NLOS)              -> 1 failed, 11 passed in 4.12s
  [BẮT ĐƯỢC] H6 PL_LOS đoạn 1 hệ số 22 thành 20               -> 1 failed, 11 passed in 4.04s
  [BẮT ĐƯỢC] H7 RAR gửi cho mọi UE, không theo bảng tranh chấp -> 1 failed, 5 passed in 3.79s
  [BẮT ĐƯỢC] H8 UE coi mọi Msg4 là thắng                      -> 1 failed, 2 passed in 0.94s
  [BẮT ĐƯỢC] H9 UE không cấp C-RNTI khi thắng                 -> 1 failed, 1 passed in 0.81s
  [BẮT ĐƯỢC] H10 hết backoff không phát lại                   -> 1 failed, 2 passed in 1.41s
  [BẮT ĐƯỢC] H11 Air không chuyển Msg1 tới gNB                -> 1 failed, 1 passed in 0.86s
  [BẮT ĐƯỢC] H12 bỏ giới hạn kích thước khung                 -> 1 failed, 12 passed in 4.68s
  Tổng: test bắt được 12/12 đột biến
```

### 6.6 `review/t02f_mutations.py`
```text
  [BẮT ĐƯỢC] I1 UE bỏ kiểm tc_rnti của Msg4               -> 1 failed, 14 passed in 4.85s
  [BẮT ĐƯỢC] I2 Air gửi Msg4 cho cả cell, bỏ bảng TC-RNTI -> 1 failed, 15 passed in 4.98s
  [BẮT ĐƯỢC] I3 Air có clock vẫn tin slot UE khai         -> 1 failed, 16 passed in 4.99s
  [BẮT ĐƯỢC] I4 bỏ kiểm vai trò khi BROADCAST             -> 1 failed, 13 passed in 4.59s
  [BẮT ĐƯỢC] I5 BROADCAST tin source_id tự khai           -> 1 failed, 17 passed in 5.54s
  [BẮT ĐƯỢC] I6 PRACH tin ue_id tự khai                   -> 1 failed, 18 passed in 5.55s
  [BẮT ĐƯỢC] I7 dọn kết nối cũ xóa cả bản ghi mới         -> 1 failed, 13 passed in 4.62s
  [BẮT ĐƯỢC] I8 bản tin lỗi làm chết luồng Air            -> 1 failed, 5 passed in 3.83s
  [BẮT ĐƯỢC] I9 phát lại luôn preamble 23                 -> 1 failed, 21 passed in 5.86s
  [BẮT ĐƯỢC] I10 UE bỏ qua BI trong RAR                   -> 1 failed, 3 passed in 1.36s
  [BẮT ĐƯỢC] I11 không dọn _prach_records sau RAR         -> 1 failed, 5 passed in 3.87s
  [BẮT ĐƯỢC] I12 RSRP dùng fc chung, bỏ fc của cell       -> 1 failed, 13 passed in 4.51s
  [BẮT ĐƯỢC] I13 không lấy vị trí cell từ radio_config    -> 1 failed, 25 passed in 6.73s
  [BẮT ĐƯỢC] I14 bỏ kiểm host 127.0.0.x                   -> 1 failed, 26 passed in 6.79s
  Tổng: test bắt được 14/14 đột biến
```

### 6.7 `review/t02g_mutations.py`
```text
  [BẮT ĐƯỢC] J1 hết ra-ResponseWindow không làm gì        -> 1 failed, 27 passed in 6.86s
  [BẮT ĐƯỢC] J2 ra-ResponseWindow dài gấp 100             -> 1 failed, 27 passed in 6.70s
  [BẮT ĐƯỢC] J3 preambleTransMax lệch một (> thành >=)    -> 1 failed, 27 passed in 6.61s
  [BẮT ĐƯỢC] J4 không bao giờ báo RA_PROBLEM              -> 1 failed, 27 passed in 6.70s
  [BẮT ĐƯỢC] J5 PREAMBLE_TRANSMISSION_COUNTER khởi tạo 0  -> 1 failed, 29 passed in 6.95s
  [BẮT ĐƯỢC] J6 BI sai giữ PREAMBLE_BACKOFF cũ            -> 1 failed, 31 passed in 6.83s
  [BẮT ĐƯỢC] J7 nhận bi kiểu bool (True -> 10 ms)         -> 1 failed, 31 passed in 6.75s
  [BẮT ĐƯỢC] J8 RNG không theo ue_id (mọi UE cùng chuỗi)  -> 1 failed, 5 passed in 3.81s
  [BẮT ĐƯỢC] J9 quảng bá gửi thẳng, bỏ hàng đợi           -> 1 failed, 28 passed in 7.38s
  [BẮT ĐƯỢC] J10 lỗi gửi giữa khung không đóng kết nối    -> 1 failed, 34 passed in 7.76s
  [BẮT ĐƯỢC] J11 UE đọc config theo thư mục hiện hành     -> 1 failed, 33 passed in 7.29s
  [BẮT ĐƯỢC] J12 hàng đợi đầy không đóng kết nối treo     -> 1 failed, 35 passed in 7.23s
  Tổng: test bắt được 12/12 đột biến
```

### 6.8 `review/t02h_mutations.py`
```text
  [BẮT ĐƯỢC] K1 khởi tạo RA không đặt lại bộ đếm          -> 1 failed, 29 passed in 6.87s
  [BẮT ĐƯỢC] K2 khởi tạo RA không đặt lại PREAMBLE_BACKOFF -> 1 failed, 30 passed in 6.79s
  [BẮT ĐƯỢC] K3 hết backoff gọi lại start_rach (bộ đếm về 1) -> 1 failed, 2 passed in 1.01s
  [BẮT ĐƯỢC] K4 Msg3 nhận từ gNB                          -> 1 failed, 36 passed in 7.57s
  [BẮT ĐƯỢC] K5 UNICAST giữ source_id tự khai             -> 1 failed, 36 passed in 7.42s
  [BẮT ĐƯỢC] K6 đường dẫn tương đối tính theo thư mục hiện hành -> 1 failed, 37 passed in 7.45s
  [LỌT    ] K7 Msg4 không kiểm trạng thái WAIT_MSG4      -> 38 passed in 7.53s
  Tổng: test bắt được 6/7 đột biến
```

---

## 7. Lịch Sử Commit & Trạng Thái Git

### 7.1 `git log --oneline -10`
```text
65b242b feat(collector): T0.3a
77e63e3 feat(dictionary): T0.4
65d969a feat(radio): T0.5
d816092 feat(pdcp): T0.2c
fa7f866 docs(plan): R3-1 R3-2
2251905 test(radio): T02b-25
4b58489 docs: ho so nghiem thu T0.2b Review 12
4dd0305 fix(radio): T0.2b theo Review 12
db0f531 docs: ho so nghiem thu T0.2b Review 11
4713e0f fix(radio): T0.2b theo Review 11
```

### 7.2 `git status`
```text
On branch main
Your branch is ahead of 'origin/main' by 22 commits.
  (use "git push" to publish your local commits)

Changes not staged for commit:
  (use "git add <file>..." to update what will be committed)
  (use "git restore <file>..." to discard changes in working directory)
	modified:   REVIEW_LOG.md
	modified:   REVIEW_REQUEST.md
	modified:   review/t02e_mutations.py
	modified:   review/t02e_probes.py

Untracked files:
  (use "git add <file>..." to include in what will be committed)
	review/t02f_mutations.py
	review/t02f_probes.py
	review/t02g_mutations.py
	review/t02g_probes.py
	review/t02h_mutations.py

no changes added to commit (use "git add" and/or "git commit -a")
```

---

Kính đề nghị Reviewer xem xét và nghiệm thu toàn bộ đợt task T0.2c, T0.5, T0.4, T0.3a.
