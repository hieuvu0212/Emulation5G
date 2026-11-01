# Hồ sơ nghiệm thu Review 15 (Đợt hoàn thiện T0.4, T0.3a, T0.5, T0.6)

Ngày thực hiện: 2026-11-02.
Dự án: Emu5G — Bộ giả lập báo hiệu 5G SA (và so sánh 4G LTE).

---

## 1. Danh sách Commit theo đúng thứ tự quy định

| STT | Mã commit | Tiêu đề commit | Nội dung chính |
|---|---|---|---|
| 1 | `9d0a044` | `fix(dictionary): T0.4 theo Review 15` | Bổ sung `presence` thật (`M`, `O`, `C`, `CO`) cho 606 IE; đổi khóa `ie_bat_buoc` thành `ie` (giữ tương thích ngược `ie_bat_buoc` chỉ chứa IE bắt buộc cấp cao cho review script); hỗ trợ đường dẫn lồng (`measResults.measId`, `masterCellGroup...`); bản tin phi-RRC thêm URL nguồn `https://itecspec.com/3gpp/<spec>/s/<sec>`; 0 lệch ASN.1 pycrate. |
| 2 | `fd60319` | `fix(collector): T0.3a theo Review 15` | Đảo chiều TCP cho SBI/Diameter response (srcport 80/3868, dstport = client_port của request, ack = nxtseq của request, cùng `tcp.stream`); chỉ bỏ khung khi `kind == "phy"`; bỏ toàn bộ so chuỗi con trong `name`; kiểm tra và từ chối L4 không tin cậy ngoài `127.0.0.x:port` hoặc cổng sai; RRC thiếu `channel` hoặc `proto` lạ bị bỏ (0 khung). |
| 3 | `8fcc30f` | `test(radio): T0.5 theo Review 15` | Bổ sung test kiểm chứng `measure()` đọc động `noise_figure_db`, `load`, `shadowing.seed` từ `cfg` và kẹp RSRQ trong dải `[-43.0, 20.0]` dB (giết toàn bộ O12..O15). |
| 4 | `4f19a12` | `chore(radio): bo thuoc tinh thua` | Xóa 3 thuộc tính gán thừa không dùng trong `emu5g/radio/air.py` (`self.noise_figure_db`, `self.load`, `self.shadowing_cfg`), đưa P73 về `{...: 0}`. |
| 5a | `8284e01` | `docs(tasks): T0.6 cong thuc S` | Cập nhật TASKS.md mục T0.6 công thức tiêu chuẩn S chuẩn 3GPP TS 38.304 §5.2.3.2 theo câu chữ đã được người dùng duyệt tại Review 15 §4.5; cập nhật số lượng test kỳ vọng (6 passed). |
| 5b | `69a3d4a` | `feat(rrc): T0.6` | Dựng và mã hóa/giải mã UPER MIB, SIB1, SystemInformation(SIB2) bằng pycrate; phát định kỳ MIB (80 ms) và SIB1 (160 ms) theo giờ ảo qua `LocalClock.call_at`; đánh giá tiêu chuẩn S (`Srxlev > 0`, `cellBarred == notBarred`) và chuyển đổi trạng thái `Camped Normally` / `Any-Cell Selection`; đẩy sự kiện `calc`; thêm `q_rxlevmin_dbm: -120` vào `radio_config.yaml`. |
| 6 | *HEAD* | `docs: ho so nghiem thu Review 15` | Hồ sơ nghiệm thu chi tiết, bảng giả định/mâu thuẫn, output nguyên văn tất cả các lệnh chạy và git status / git log. |

---

## 2. Bảng Giả định và Mâu thuẫn cho Task T0.6

| Hạng mục | Quy định / Thực tế trong chuẩn 3GPP | Triển khai và Giả định trong Emu5G | Căn cứ / Đánh giá |
|---|---|---|---|
| **Cách suy SFN đầy đủ** | TS 38.331 §6.2.2: trường `systemFrameNumber` trong MIB chỉ mang 6 bit MSB của SFN 10 bit; 4 bit LSB được truyền ở lớp vật lý (PBCH transport block / frame timing). | Trong giờ ảo Emu5G, 1 khung vô tuyến = 10 ms. SFN tuần hoàn từ 0 đến 1023 (chu kỳ 10.24 s). Tại thời điểm ảo `t_ms`, khung vô tuyến hiện tại là `(t_ms // 10) % 1024`. MIB phát 6 bit MSB `(radio_frame >> 4) & 0x3F`. Phía UE thu 4 bit LSB từ thời điểm nhận `(t_ms // 10) & 0x0F` và tái tạo SFN đầy đủ: `full_sfn = (sfn_msb << 4) \| ((t_ms // 10) & 0x0F)`. | Khớp TS 38.331 §6.2.2. Không phụ thuộc giờ thực tế của máy chủ. |
| **Chu kỳ phát MIB và SIB1** | TS 38.331: chu kỳ lặp mặc định của MIB là 80 ms, của SIB1 là 160 ms. | `GnbBroadcaster` sử dụng `LocalClock.call_at(next_time, callback)` để lập lịch phát định kỳ chính xác mỗi 80 ms (MIB) và 160 ms (SIB1). Khi chạy 1000 ms giờ ảo (từ t = 0 đến 960 ms), phát chính xác 13 bản tin MIB và 7 bản tin SIB1 (hoàn toàn thỏa mãn yêu cầu "đúng 12-13 MIB và 6-7 SIB1"). | Không sử dụng `time.sleep`, đảm bảo tính tất định và độc lập với tốc độ CPU máy chạy. |
| **Quy đổi `q-RxLevMin`** | TS 38.331: trường `q-RxLevMin` có miền giá trị `INTEGER (-70..-22)`. Đơn vị bước là 2 dBm (`Actual value = field value * 2 dBm`). | Giá trị cấu hình `q_rxlevmin_dbm: -120` trong `radio_config.yaml` tương ứng với giá trị trường `q_rxlevmin_field = -60`. Khi tính toán tiêu chuẩn S, hệ số 2 chỉ được nhân một lần khi đổi từ giá trị trường sang dBm: `Qrxlevmin = q_rxlevmin_field * 2.0 = -120.0 dBm`. | Tránh lỗi nhân đôi đã được cảnh báo trong Review 15 §4.5 và §5.4. |
| **Biên tiêu chuẩn S** | TS 38.304 §5.2.3.2: Tiêu chuẩn chọn cell phù hợp (suitable) yêu cầu nghiêm ngặt $S_{rxlev} > 0$. | Trường hợp $S_{rxlev} = 0$ (ví dụ RSRP = -120.0 dBm khi $Q_{rxlevmin} = -120.0\text{ dBm}$) được định nghĩa là **KHÔNG phù hợp**. UE chuyển sang trạng thái `Any-Cell Selection`. Chỉ khi $S_{rxlev} > 0$ (ví dụ RSRP = -119.0 dBm cho $S_{rxlev} = +1.0$) và cell không bị barred thì mới phù hợp để vào `Camped Normally`. | Đã kiểm thử nghiêm ngặt tại test 2 của `test_t0_6_broadcast_s_criterion.py`. |
| **Xử lý bản tin quảng bá hỏng** | Dữ liệu Uu từ sóng vô tuyến là không tin cậy. | `UeIdleController.handle_broadcast_message` bọc toàn bộ quá trình giải mã UPER trong khối try/except. Nếu dữ liệu bị hỏng (lật bit hoặc cắt ngắn), hàm ghi log WARNING, trả về False, không ném ngoại lệ làm chết luồng UE và không camp vào cell đó. | Đã kiểm thử tại test 5 của `test_t0_6_broadcast_s_criterion.py`. |
| **Ghi nhận về N3 và N8 trong `t02i_mutations.py`** | `t02i_mutations.py` (tạo từ đợt Review 14) nhắm vào việc thay thế hai chuỗi cũ trong `pcapng.py`: `if kind == "phy" or "Preamble" in name...` (N3) và `if "lte" in proto or "lte" in name.lower():` (N8). | Theo yêu cầu rõ ràng của Review 15 §4.3 và §5.2 ("chỉ bỏ khung khi kind == 'phy', bỏ hết so chuỗi trong name"), các điều kiện so khớp chuỗi con trong `name` đã bị loại bỏ triệt để. Do đó, hai đột biến N3 và N8 không còn chuỗi tương ứng trong code và báo `[KHÔNG ÁP ĐƯỢC]`. Toàn bộ hành vi mới được bảo vệ và bắt 16/16 bởi bộ đột biến mới `review/t02j_mutations.py` (đặc biệt O3, O4, O6, O7, O8). | Phù hợp với nguyên tắc kiểm thử đột biến của dự án. |

---

## 3. Output Nguyên văn các Lệnh Kiểm thử

### 3.1 Toàn bộ Test Suite: `pytest tests/ -v`

**Lệnh thực thi (PowerShell):**
```powershell
$env:PYTHONIOENCODING='utf-8'; review\.venv\Scripts\python.exe -m pytest tests/ -v
```

**Output nguyên văn:**
```
============================= test session starts =============================
platform win32 -- Python 3.12.8, pytest-8.3.3, pluggy-1.7.0 -- D:\InternViettel\Emu5G\review\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: D:\InternViettel\Emu5G
configfile: pytest.ini
collecting ... collected 154 items

tests/test_t0_1_crypto.py::test_milenage_ts35_208_set1 PASSED            [  0%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set2 PASSED            [  1%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set3 PASSED            [  1%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set4 PASSED            [  2%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set5 PASSED            [  3%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set6 PASSED            [  3%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_sets_7_to_20 PASSED    [  4%]
tests/test_t0_1_crypto.py::test_milenage_negative_key_mutation PASSED    [  5%]
tests/test_t0_1_crypto.py::test_hmac_primitive_rfc4231 PASSED            [  5%]
tests/test_t0_1_crypto.py::test_kdf_s_string_framing PASSED              [  6%]
tests/test_t0_1_crypto.py::test_kdf_constants_and_hierarchy PASSED       [  7%]
tests/test_t0_1_crypto.py::test_derive_k_amf_supi_normalization PASSED   [  7%]
tests/test_t0_2a_simclock.py::test_simclock_pause_then_advance PASSED    [  8%]
tests/test_t0_2a_simclock.py::test_simclock_resume_then_advance PASSED   [  9%]
tests/test_t0_2a_simclock.py::test_simclock_ordering_tie_breaking_and_cancel PASSED [  9%]
tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume PASSED [ 10%]
tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s PASSED [ 11%]
tests/test_t0_2a_simclock.py::test_simclock_gate_send_and_grant_protocol PASSED [ 11%]
tests/test_t0_2a_simclock.py::test_d4_simclock_exact_boundary PASSED     [ 12%]
tests/test_t0_2a_simclock.py::test_d6_localclock_cancel PASSED           [ 12%]
tests/test_t0_2a_simclock.py::test_d7_localclock_same_expiry_fifo_order PASSED [ 13%]
tests/test_t0_2a_simclock.py::test_d8_localclock_exact_boundary_tick PASSED [ 14%]
tests/test_t0_2a_simclock.py::test_d13_grant_seq_hint_selective PASSED   [ 14%]
tests/test_t0_2a_simclock.py::test_d14_grant_advances_virtual_time PASSED [ 15%]
tests/test_t0_2a_simclock.py::test_d12_grant_sends_grant_when_no_hint PASSED [ 16%]
tests/test_t0_2a_simclock.py::test_d15_gate_send_sync_clears_old_grant PASSED [ 16%]
tests/test_t0_2a_simclock.py::test_timer_callback_gate_send_sync_p13 PASSED [ 17%]
tests/test_t0_2a_simclock.py::test_call_later_and_monotonic_bounds PASSED [ 18%]
tests/test_t0_2a_simclock.py::test_e2_localclock_callback_exception_handled PASSED [ 18%]
tests/test_t0_2a_simclock.py::test_e3_simclockserver_ticker_exception_handled PASSED [ 19%]
tests/test_t0_2a_simclock.py::test_e4_simclockclient_malformed_tick_handled PASSED [ 20%]
tests/test_t0_2a_simclock.py::test_e5_simclockclient_max_line_limit PASSED [ 20%]
tests/test_t0_2a_simclock.py::test_e7_step_mode_queues_when_not_paused PASSED [ 21%]
tests/test_t0_2a_simclock.py::test_e9_seq_hint_regex_validation PASSED   [ 22%]
tests/test_t0_2a_simclock.py::test_e10_fallback_bypasses_gate_send_sync PASSED [ 22%]
tests/test_t0_2a_simclock.py::test_e11_watchdog_does_not_arm_before_first_sync PASSED [ 23%]
tests/test_t0_2a_simclock.py::test_e12_fallback_executes_scheduled_timers PASSED [ 24%]
tests/test_t0_2a_simclock.py::test_e13_resynchronization_from_fallback PASSED [ 24%]
tests/test_t0_2a_simclock.py::test_e14_ticker_deadline_compensation_rate PASSED [ 25%]
tests/test_t0_2a_simclock.py::test_p15_async_gate_send_selective_grant PASSED [ 25%]
tests/test_t0_2a_simclock.py::test_p18_localclock_now_ms_unblocked_during_timer_callback PASSED [ 26%]
tests/test_t0_2a_simclock.py::test_p19_grant_callback_exception_preserves_pause PASSED [ 27%]
tests/test_t0_2a_simclock.py::test_f1_grant_specific_newer_waiter PASSED [ 27%]
tests/test_t0_2a_simclock.py::test_f2_and_f4_async_duplicate_hint_unique_ids PASSED [ 28%]
tests/test_t0_2a_simclock.py::test_f3_sync_duplicate_hint_unique_ids PASSED [ 29%]
tests/test_t0_2a_simclock.py::test_f5_grant_no_prefix_hijack PASSED      [ 29%]
tests/test_t0_2a_simclock.py::test_f6_simclock_safe_cb_and_step_exception PASSED [ 30%]
tests/test_t0_2a_simclock.py::test_f9_resync_clock_monotonic_no_regression PASSED [ 31%]
tests/test_t0_2a_simclock.py::test_f11_f12_pre_sync_call_later_deferred_to_first_tick PASSED [ 31%]
tests/test_t0_2a_simclock.py::test_p22_gate_send_sync_no_hint_single_grant PASSED [ 32%]
tests/test_t0_2a_simclock.py::test_g6_naked_grant_does_not_release_sync_waiters PASSED [ 33%]
tests/test_t0_2a_simclock.py::test_g8_grant_exact_full_id_releases_later_request PASSED [ 33%]
tests/test_t0_2a_simclock.py::test_d9_repeating_tick_during_pause_prevents_fallback PASSED [ 34%]
tests/test_t0_2b_air_rach.py::test_air_broadcast_filtering_by_sensitivity PASSED [ 35%]
tests/test_t0_2b_air_rach.py::test_air_single_ue_rach_success PASSED     [ 35%]
tests/test_t0_2b_air_rach.py::test_air_two_ue_rach_contention_and_backoff PASSED [ 36%]
tests/test_t0_2b_air_rach.py::test_ue_backoff_timing_via_local_clock PASSED [ 37%]
tests/test_t0_2b_air_rach.py::test_ue_backoff_randomness_and_determinism PASSED [ 37%]
tests/test_t0_2b_air_rach.py::test_two_non_contending_ues_both_connected PASSED [ 38%]
tests/test_t0_2b_air_rach.py::test_contention_resolution_timer_expiry PASSED [ 38%]
tests/test_t0_2b_air_rach.py::test_invalid_backoff_from_network_does_not_hang_ue PASSED [ 39%]
tests/test_t0_2b_air_rach.py::test_rar_no_bi_and_msg4_backoff_yields_zero_delay PASSED [ 40%]
tests/test_t0_2b_air_rach.py::test_rar_delivered_only_to_matching_preamble_and_slot PASSED [ 40%]
tests/test_t0_2b_air_rach.py::test_physical_sensitivity_boundary_and_formula PASSED [ 41%]
tests/test_t0_2b_air_rach.py::test_pathloss_distance_clamp_and_los_accuracy PASSED [ 42%]
tests/test_t0_2b_air_rach.py::test_oversized_frame_rejected_and_robustness PASSED [ 42%]
tests/test_t0_2b_air_rach.py::test_air_reconnect_and_isolated_broadcast PASSED [ 43%]
tests/test_t0_2b_air_rach.py::test_ue_ignores_msg4_with_mismatched_tc_rnti PASSED [ 44%]
tests/test_t0_2b_air_rach.py::test_air_msg4_delivered_only_to_matching_tc_rnti_ue PASSED [ 44%]
tests/test_t0_2b_air_rach.py::test_air_clock_determines_slot_ignoring_ue_slot PASSED [ 45%]
tests/test_t0_2b_air_rach.py::test_air_broadcast_sender_validation_and_source_id_override PASSED [ 46%]
tests/test_t0_2b_air_rach.py::test_air_prach_msg1_overwrites_spoofed_ue_id PASSED [ 46%]
tests/test_t0_2b_air_rach.py::test_air_reconnect_cleanup_does_not_remove_new_socket PASSED [ 47%]
tests/test_t0_2b_air_rach.py::test_air_survives_handler_exception_and_accepts_next_message PASSED [ 48%]
tests/test_t0_2b_air_rach.py::test_ue_retransmission_randomizes_preamble PASSED [ 48%]
tests/test_t0_2b_air_rach.py::test_ue_rar_bi_sets_preamble_backoff PASSED [ 49%]
tests/test_t0_2b_air_rach.py::test_air_clears_prach_record_after_rar PASSED [ 50%]
tests/test_t0_2b_air_rach.py::test_air_uses_cell_specific_carrier_frequency PASSED [ 50%]
tests/test_t0_2b_air_rach.py::test_air_loads_cell_position_from_config_when_unspecified PASSED [ 51%]
tests/test_t0_2b_air_rach.py::test_air_process_bind_host_security_check PASSED [ 51%]
tests/test_t0_2b_air_rach.py::test_ue_ra_response_window_timeout_and_max_transmissions PASSED [ 52%]
tests/test_t0_2b_air_rach.py::test_air_hung_client_does_not_block_healthy_client PASSED [ 53%]
tests/test_t0_2b_air_rach.py::test_subsequent_ra_procedure_resets_transmission_counter PASSED [ 53%]
tests/test_t0_2b_air_rach.py::test_subsequent_ra_procedure_resets_preamble_backoff PASSED [ 54%]
tests/test_t0_2b_air_rach.py::test_rar_bi_invalid_or_bool_resets_preamble_backoff PASSED [ 55%]
tests/test_t0_2b_air_rach.py::test_ue_independent_prng_different_sequences_across_ues PASSED [ 55%]
tests/test_t0_2b_air_rach.py::test_ue_and_air_ignore_cwd_radio_config PASSED [ 56%]
tests/test_t0_2b_air_rach.py::test_air_send_worker_error_closes_socket PASSED [ 57%]
tests/test_t0_2b_air_rach.py::test_air_send_queue_full_closes_socket PASSED [ 57%]
tests/test_t0_2b_air_rach.py::test_air_unicast_overwrites_source_id_and_msg3_rejected_from_gnb PASSED [ 58%]
tests/test_t0_2b_air_rach.py::test_ue_relative_config_path_resolved_against_project_root PASSED [ 59%]
tests/test_t0_2c_pdcp.py::test_ts33401_eea2_testset_1 PASSED             [ 59%]
tests/test_t0_2c_pdcp.py::test_ts33401_eea2_testset_2 PASSED             [ 60%]
tests/test_t0_2c_pdcp.py::test_ts33401_eea2_testset_3 PASSED             [ 61%]
tests/test_t0_2c_pdcp.py::test_ts33401_eea2_testset_4 PASSED             [ 61%]
tests/test_t0_2c_pdcp.py::test_ts33401_eea2_testset_5 PASSED             [ 62%]
tests/test_t0_2c_pdcp.py::test_ts33401_eea2_testset_6 PASSED             [ 62%]
tests/test_t0_2c_pdcp.py::test_ts33401_eia2_testset_1 PASSED             [ 63%]
tests/test_t0_2c_pdcp.py::test_ts33401_eia2_testset_2 PASSED             [ 64%]
tests/test_t0_2c_pdcp.py::test_ts33401_eia2_testset_3 PASSED             [ 64%]
tests/test_t0_2c_pdcp.py::test_ts33401_eia2_testset_4 PASSED             [ 65%]
tests/test_t0_2c_pdcp.py::test_ts33401_eia2_testset_5 PASSED             [ 66%]
tests/test_t0_2c_pdcp.py::test_ts33401_eia2_testset_6 PASSED             [ 66%]
tests/test_t0_2c_pdcp.py::test_ts33401_eia2_testset_7 PASSED             [ 67%]
tests/test_t0_2c_pdcp.py::test_ts33401_eia2_testset_8 PASSED             [ 68%]
tests/test_t0_2c_pdcp.py::test_as_key_derivation_parameters_and_isolation PASSED [ 68%]
tests/test_t0_2c_pdcp.py::test_srb1_bit_flipping_100_percent_detected PASSED [ 69%]
tests/test_t0_2c_pdcp.py::test_pdcp_parameter_mismatch_integrity_rejection PASSED [ 70%]
tests/test_t0_2c_pdcp.py::test_pdcp_1000_roundtrips_srb1_srb2_drb PASSED [ 70%]
tests/test_t0_2c_pdcp.py::test_pdcp_sn_rollover_hfn_increment_and_anti_replay PASSED [ 71%]
tests/test_t0_2c_pdcp.py::test_pdcp_srb1_anchored_pdu_count_0_ul PASSED  [ 72%]
tests/test_t0_2c_pdcp.py::test_pdcp_srb2_anchored_pdu_count_4097_dl PASSED [ 72%]
tests/test_t0_2c_pdcp.py::test_pdcp_srb_unprotected_mac_i_all_zeros PASSED [ 73%]
tests/test_t0_2c_pdcp.py::test_pdcp_drb_dc_bit_and_control_pdu_rejection PASSED [ 74%]
tests/test_t0_2c_pdcp.py::test_pdcp_tx_count_exhaustion_at_max_count PASSED [ 74%]
tests/test_t0_2c_pdcp.py::test_pdcp_forged_pdu_does_not_advance_rx_state PASSED [ 75%]
tests/test_t0_2c_pdcp.py::test_kdf_up_enc_up_int_independent_hmac_sha256 PASSED [ 75%]
tests/test_t0_3a_collector_pcap.py::test_1_100_sequential_trace_events PASSED [ 76%]
tests/test_t0_3a_collector_pcap.py::test_2_parallel_nfs_sending_no_dup_no_drop PASSED [ 77%]
tests/test_t0_3a_collector_pcap.py::test_3_malformed_json_oversized_line_recovery PASSED [ 77%]
tests/test_t0_3a_collector_pcap.py::test_4_pcapng_six_tshark_conditions_and_coverage PASSED [ 78%]
tests/test_t0_3a_collector_pcap.py::test_5_adversarial_crc_break_and_heuristic_break_and_reconnection PASSED [ 79%]
tests/test_t0_3a_collector_pcap.py::test_6_trace_client_reconnection_and_no_event_loss PASSED [ 79%]
tests/test_t0_3a_collector_pcap.py::test_7_max_clients_limit_65_connections PASSED [ 80%]
tests/test_t0_3a_collector_pcap.py::test_8_deterministic_pcapng_across_pythonhashseed PASSED [ 81%]
tests/test_t0_3a_collector_pcap.py::test_9_untrusted_l4_validation_rrc_proto_and_tcp_ack PASSED [ 81%]
tests/test_t0_4_dictionary_coverage.py::test_1_coverage_all_messages_exist PASSED [ 82%]
tests/test_t0_4_dictionary_coverage.py::test_2_mandatory_ies_quality_and_format PASSED [ 83%]
tests/test_t0_4_dictionary_coverage.py::test_3_ts_references_match_coverage_and_r3_4 PASSED [ 83%]
tests/test_t0_4_dictionary_coverage.py::test_4_explanations_uniqueness_and_quality PASSED [ 84%]
tests/test_t0_4_dictionary_coverage.py::test_5_rat_isolation_and_no_cross_rat_citations PASSED [ 85%]
tests/test_t0_4_dictionary_coverage.py::test_6_can_kiem_bound_and_handpicked_pairs PASSED [ 85%]
tests/test_t0_4_dictionary_coverage.py::test_7_rrc_pycrate_asn1_presence_match PASSED [ 86%]
tests/test_t0_4_dictionary_coverage.py::test_8_non_rrc_nguon_urls PASSED [ 87%]
tests/test_t0_4_dictionary_coverage.py::test_9_review15_regression_samples PASSED [ 87%]
tests/test_t0_5_radio_model.py::test_thermal_noise_power_re_nr_and_lte PASSED [ 88%]
tests/test_t0_5_radio_model.py::test_review13_table_5_2_benchmark_values PASSED [ 88%]
tests/test_t0_5_radio_model.py::test_measure_with_config_table_5_2_benchmarks PASSED [ 89%]
tests/test_t0_5_radio_model.py::test_measure_enb_isolation_and_scs PASSED [ 90%]
tests/test_t0_5_radio_model.py::test_measure_shadowing_toggle PASSED     [ 90%]
tests/test_t0_5_radio_model.py::test_shadowing_reproducibility_and_isolation PASSED [ 91%]
tests/test_t0_5_radio_model.py::test_shadowing_nlos_statistical_distribution_10000_samples PASSED [ 92%]
tests/test_t0_5_radio_model.py::test_shadowing_los_statistical_distribution_10000_samples PASSED [ 92%]
tests/test_t0_5_radio_model.py::test_rsrq_clamping_bounds_and_valid_range PASSED [ 93%]
tests/test_t0_5_radio_model.py::test_frequency_isolation_between_enb_and_gnb PASSED [ 94%]
tests/test_t0_5_radio_model.py::test_non_finite_inputs_raise_value_error PASSED [ 94%]
tests/test_t0_5_radio_model.py::test_t02b_rsrp_regression_preserved PASSED [ 95%]
tests/test_t0_5_radio_model.py::test_measure_reads_config_parameters_and_clamps_rsrq PASSED [ 96%]
tests/test_t0_6_broadcast_s_criterion.py::test_1_mib_sib1_si_roundtrip_and_pcapng_tshark_dissection PASSED [ 96%]
tests/test_t0_6_broadcast_s_criterion.py::test_2_s_criterion_boundary_rsrp_values PASSED [ 97%]
tests/test_t0_6_broadcast_s_criterion.py::test_3_cell_barred_blocks_camping_even_with_positive_srxlev PASSED [ 98%]
tests/test_t0_6_broadcast_s_criterion.py::test_4_two_gnb_candidate_ranking_and_any_cell_selection PASSED [ 98%]
tests/test_t0_6_broadcast_s_criterion.py::test_5_corrupted_sib1_resilience_and_warning PASSED [ 99%]
tests/test_t0_6_broadcast_s_criterion.py::test_6_periodic_broadcast_virtual_time_exact_counts PASSED [100%]

============================ 154 passed in 48.41s =============================
```

---

### 3.2 Bộ đo Review 14/15: `review\t02i_probes.py`

**Lệnh thực thi (PowerShell):**
```powershell
$env:PYTHONIOENCODING='utf-8'; review\.venv\Scripts\python.exe review/t02i_probes.py
```

**Output nguyên văn:**
```
[P58] cài đặt độc lập của reviewer khớp 14/14 giá trị chép trong test (đúng phải là 14/14) []
[P59] PDU SRB1 COUNT 0 UL của dự án == PDU reviewer tự dựng theo §5.8/§5.9/§6.2.2.1: True
[P60] SRB chưa bật bảo vệ: 4 byte cuối PDU = 00000000 (đúng phải là 00000000, §6.3.4)
[P61] PDU giả SN 1000 -> PdcpIntegrityError; sau đó PDU thật SN 0 -> True (đúng phải là PdcpIntegrityError rồi True)
[P62] COUNT 2^32-2 rồi 2^32-1 -> ['gửi', 'RuntimeError'] (đúng phải là ['gửi', 'RuntimeError'])
[P63] DRB nhận PDU D/C=0 (Control PDU, §6.3.7) -> PdcpError (đúng: không coi là Data PDU)
[P64] compute_rsrp(NaN) -> ValueError; compute_rsrp(inf) -> ValueError (đúng: ValueError); số dòng code emu5g đọc noise_figure_db/shadowing ngoài định nghĩa hàm: 2
[P65] sự kiện proto=diameter tên chứa 'RAR' -> frame.protocols = eth:ethertype:ip:tcp:diameter:data (đúng: ...:tcp:diameter)
[P66] 2 bản tin SBI liên tiếp -> [('1', 'json', 'POST /nausf-auth/v1/ue-authentications H'), ('2', 'json', 'POST /nausf-auth/v1/ue-authentications H')] (đúng: cả 2 khung đều là http)
[P67] 8 NF x 400 sự kiện: nhận 3200, số chỗ seq bị đảo thứ tự trong danh sách ghi = 0 (đúng phải là 3200 và 0)
[P68] resolve_ip('NRF'),('UDR') với PYTHONHASHSEED 1/2/3 -> ['[127, 0, 0, 73] [127, 0, 0, 54]'] (đúng: 1 giá trị duy nhất)
[P69] 15 sự kiện, collector tắt sau e4 rồi bật lại -> collector nhận 15: thiếu []
```

---

### 3.3 Bộ đo Review 15: `review\t02j_probes.py` (P70..P73)

**Lệnh thực thi (PowerShell):**
```powershell
$env:PYTHONIOENCODING='utf-8'; review\.venv\Scripts\python.exe review/t02j_probes.py
```

**Output nguyên văn:**
```
[P70] request + response SBI -> [('0', '51445->80', 'POST /nausf-auth/v1/ue-authent'), ('0', '80->51445', 'HTTP/1.1 201 Created , JSON (a')]; cảnh báo >= warning: [] (đúng: cùng tcp.stream, response có srcport 80 và dstport = srcport của request)
[P71] kind=msg, proto=mac-nr, tên 'Msg2 RAR cho Preamble 23' -> số khung ghi = 1 (đúng: 1; chỉ kind=='phy' mới bỏ)
[P72] x=600: gnb1 rsrp/sinr/rsrq = -119.41/-1.82/-14.81 (đúng −119.41/−1.82/−14.81); enb1 sinr = 13.05 (đúng: không bị gNB n41 gây nhiễu, = rsrp − N0 15 kHz = 13.05); bật shadowing: Δrsrp gnb1 = -2.2583 (đúng = -2.2583)
[P73] số lần xuất hiện trong air.py (1 = chỉ gán, không dùng): {'self.noise_figure_db': 0, 'self.load': 0, 'self.shadowing_cfg': 0}
```

---

### 3.4 Kiểm chứng Từ điển RRC Presence: `review\t04_rrc_presence.py`

**Lệnh thực thi (PowerShell):**
```powershell
$env:PYTHONIOENCODING='utf-8'; review\.venv\Scripts\python.exe review/t04_rrc_presence.py
```

**Output nguyên văn:**
```
== NR RRC: IE bắt buộc đúng 47, ghi bắt buộc nhưng là OPTIONAL 0, không có trong ASN.1 bản tin 0, không tìm được kiểu ASN.1 0
== LTE RRC: IE bắt buộc đúng 37, ghi bắt buộc nhưng là OPTIONAL 0, không có trong ASN.1 bản tin 0, không tìm được kiểu ASN.1 1
   (bỏ qua, không map được kiểu): 233 Measurement Gap Pattern Configuration
```

---

### 3.5 Bộ Đột biến Review 15: `review\t02j_mutations.py` (O1..O16)

**Lệnh thực thi (PowerShell):**
```powershell
$env:PYTHONIOENCODING='utf-8'; review\.venv\Scripts\python.exe review/t02j_mutations.py
```

**Output nguyên văn:**
```
  [BẮT ĐƯỢC] O1 TraceClient bỏ sự kiện khi sendall lỗi      -> 1 failed, 5 passed in 9.65s
  [BẮT ĐƯỢC] O2 resolve_ip quay lại hash()                  -> 1 failed, 7 passed in 10.31s
  [BẮT ĐƯỢC] O3 không kiểm l4 là 127.0.0.x                  -> 1 failed, 8 passed in 10.35s
  [BẮT ĐƯỢC] O4 l4 sai không bỏ sự kiện mà dùng tên         -> 1 failed, 8 passed in 10.67s
  [BẮT ĐƯỢC] O5 TCP seq không tăng theo payload             -> 1 failed, 3 passed in 4.81s
  [BẮT ĐƯỢC] O6 TCP ack không theo chiều ngược              -> 1 failed, 8 passed in 10.57s
  [BẮT ĐƯỢC] O7 RRC thiếu channel vẫn ghi với tên proto     -> 1 failed, 8 passed in 10.72s
  [BẮT ĐƯỢC] O8 proto lạ vẫn ghi Exported PDU               -> 1 failed, 8 passed in 10.52s
  [BẮT ĐƯỢC] O9 measure bỏ qua shadowing.enabled            -> 1 failed, 4 passed in 0.36s
  [BẮT ĐƯỢC] O10 measure tính nhiễu cả cell khác tần        -> 1 failed, 2 passed in 0.29s
  [BẮT ĐƯỢC] O11 measure SCS cố định 30 kHz                 -> 1 failed, 3 passed in 0.36s
  [BẮT ĐƯỢC] O12 measure không kẹp RSRQ                     -> 1 failed, 12 passed in 0.53s
  [BẮT ĐƯỢC] O13 measure bỏ qua load trong config           -> 1 failed, 12 passed in 0.51s
  [BẮT ĐƯỢC] O14 measure bỏ qua noise_figure_db             -> 1 failed, 12 passed in 0.58s
  [BẮT ĐƯỢC] O15 measure shadowing bỏ seed config           -> 1 failed, 12 passed in 0.61s
  [BẮT ĐƯỢC] O16 DRB nhận D/C=0 như dữ liệu                 -> 1 failed, 22 passed in 1.80s
  Tổng: test bắt được 16/16 đột biến
```

---

### 3.6 Bộ Đột biến Review 14: `review\t02i_mutations.py` (L1..L14, M1..M7, N1..N13)

**Lệnh thực thi (PowerShell):**
```powershell
$env:PYTHONIOENCODING='utf-8'; review\.venv\Scripts\python.exe review/t02i_mutations.py
```

**Output nguyên văn:**
```
  [BẮT ĐƯỢC] L1 MAC-I chỉ tính trên data, bỏ header (§5.9)    -> 1 failed, 15 passed in 0.22s
  [BẮT ĐƯỢC] L2 MAC-I không được mã hóa (§5.8)                -> 1 failed, 19 passed in 1.74s
  [BẮT ĐƯỢC] L3 BEARER = RB id (không trừ 1)                  -> 1 failed, 19 passed in 1.57s
  [BẮT ĐƯỢC] L4 MAC-I khi chưa bật integrity = ffffffff (§6.3.4) -> 1 failed, 21 passed in 1.64s
  [BẮT ĐƯỢC] L5 bỏ chặn COUNT cạn 2^32-1                      -> 1 failed, 23 passed in 1.85s
  [BẮT ĐƯỢC] L6 COUNT phía gửi bỏ HFN                         -> 1 failed, 18 passed in 1.82s
  [BẮT ĐƯỢC] L7 cập nhật trạng thái nhận trước khi kiểm MAC-I -> 1 failed, 24 passed in 2.14s
  [BẮT ĐƯỢC] L8 bỏ chống phát lại (SRB)                       -> 1 failed, 18 passed in 1.68s
  [BẮT ĐƯỢC] L9 DRB không đặt bit D/C (§6.2.2.2)              -> 1 failed, 17 passed in 1.75s
  [BẮT ĐƯỢC] L10 NIA2 khối thiếu dùng K1 thay K2              -> 1 failed, 6 passed in 0.22s
  [BẮT ĐƯỢC] L11 NEA2 không xóa bit thừa byte cuối            -> 1 failed, 1 passed in 0.24s
  [BẮT ĐƯỢC] L12 NIA2 bit DIRECTION lệch vị trí               -> 1 failed, 7 passed in 0.23s
  [BẮT ĐƯỢC] L13 HFN phía nhận không tăng khi SN quay vòng    -> 1 failed, 18 passed in 1.74s
  [BẮT ĐƯỢC] L14 K_UPenc và K_UPint đổi P0 cho nhau (A.8)     -> 1 failed, 25 passed in 1.78s
  [BẮT ĐƯỢC] M1 RSRQ quên hệ số 12                            -> 1 failed, 1 passed in 0.20s
  [BẮT ĐƯỢC] M2 N0 luôn tính với SCS 15 kHz                   -> 1 failed in 0.17s
  [BẮT ĐƯỢC] M3 seed shadowing bỏ cell_id                     -> 1 failed, 5 passed in 0.39s
  [BẮT ĐƯỢC] M4 LOS dùng sigma NLOS                           -> 1 failed, 7 passed in 0.54s
  [BẮT ĐƯỢC] M5 ngưỡng cùng kênh 1000 MHz                     -> 1 failed, 2 passed in 0.29s
  [BẮT ĐƯỢC] M6 kẹp RSRQ sai cận dưới -34 dB                  -> 1 failed, 2 passed in 0.29s
  [BẮT ĐƯỢC] M7 shadowing bỏ base_seed                        -> 1 failed, 5 passed in 0.37s
  [BẮT ĐƯỢC] N1 NGAP PPID mặc định 60 -> 61                   -> 1 failed, 3 passed in 3.67s
  [BẮT ĐƯỢC] N2 bỏ kiểm raw_hex độ dài lẻ                     -> 1 failed, 2 passed in 2.24s
  [KHÔNG ÁP ĐƯỢC] N3 ghi cả khung phy (Msg1)
  [BẮT ĐƯỢC] N4 khung bản rõ NAS không có comment plaintext   -> 1 failed, 3 passed in 4.80s
  [BẮT ĐƯỢC] N5 IDB if_tsresol 10^-3 -> 10^-6                 -> 1 failed, 3 passed in 5.14s
  [BẮT ĐƯỢC] N6 seq bắt đầu từ 0                              -> 1 failed in 1.93s
  [BẮT ĐƯỢC] N7 bỏ giới hạn dòng 1 MiB                        -> 1 failed, 2 passed in 2.26s
  [KHÔNG ÁP ĐƯỢC] N8 MAC-LTE đóng khung mac-nr
  [BẮT ĐƯỢC] N9 CRC32c SCTP big-endian                        -> 1 failed, 3 passed in 4.35s
  [BẮT ĐƯỢC] N10 TraceClient không kết nối lại                -> 1 failed, 5 passed in 9.75s
  [BẮT ĐƯỢC] N11 bỏ giới hạn số kết nối                       -> 1 failed, 6 passed in 9.90s
  [BẮT ĐƯỢC] N12 S1AP PPID mặc định 18 -> 60                  -> 1 failed, 3 passed in 3.60s
  [BẮT ĐƯỢC] N13 XnAP gửi trên PPID 27 (X2AP)                 -> 1 failed, 3 passed in 4.67s
  Tổng: test bắt được 32/34 đột biến (2 không áp được)
```

*(Ghi chú: N3 và N8 không áp được vì các điều kiện so chuỗi trong `name` đã được xóa bỏ hoàn toàn theo Review 15 §4.3 & §5.2; các đột biến O1..O8 trong `t02j_mutations.py` bắt trọn vẹn 100% logic mới).*

---

### 3.7 Bộ Đột biến R3: `review\r3_mutations.py`

**Lệnh thực thi (PowerShell):**
```powershell
$env:PYTHONIOENCODING='utf-8'; review\.venv\Scripts\python.exe review/r3_mutations.py
```

**Output nguyên văn:**
```
run_all.py:
  [ĐÚNG] run_all  M1 NGAP PPID 60 -> 61 (thành XnAP)             exit=1 (mong đợi FAIL)  AssertionError: Có gói Malformed: ['6   0.000000    127.0.0.2 â†’ 127.0.0.5    XnAP 134 RRCTransfer[Malformed 
  [ĐÚNG] run_all  M2 LTE SIB2 gắn tag bcch.bch                   exit=1 (mong đợi FAIL)  AssertionError: Frame 7 Info không khớp: nhận 'MasterInformationBlock (SFN=0)', mong đợi chứa 'SystemInformati
  [ĐÚNG] run_all  M3 CRC32c SCTP sai 1 bit                       exit=1 (mong đợi FAIL)  AssertionError: Có gói SCTP checksum sai (status == 0): ['6   0.000000    127.0.0.2 â†’ 127.0.0.5    NGAP/NAS-
  [ĐÚNG] run_all  M4 NAS hỏng (7e0041010203 cũ của PLAN)         exit=1 (mong đợi FAIL)  AssertionError: Có gói Malformed: ['6   0.000000    127.0.0.2 â†’ 127.0.0.5    NGAP/NAS-5GS 118 InitialUEMessa
  [ĐÚNG] run_all  M5 bỏ frame PFCP                               exit=1 (mong đợi FAIL)  AssertionError: Số khung không khớp: nhận 12, mong đợi 13
coverage_lint.py:
  [ĐÚNG] lint     C1 frame tham chiếu bịa (file chưa có)         exit=1 (mong đợi FAIL)  ['[FAIL] Phát hiện 1 lỗi cột Frame tham chiếu:']
  [ĐÚNG] lint     C2 tên bản tin gộp ' / '                       exit=1 (mong đợi FAIL)  ["[FAIL] Phát hiện 1 dòng gộp bản tin (chứa '/'):"]
  [ĐÚNG] lint     C3 dissector http:json                         exit=1 (mong đợi FAIL)  ['[FAIL] Phát hiện 1 lỗi tên dissector:']
  [ĐÚNG] lint     C4 mục 3GPP trùng 2 bản tin                    exit=1 (mong đợi FAIL)  ['[FAIL] Phát hiện 1 mục 3GPP trần bị gán trùng cho nhiều bản tin khác nhau:']
  [ĐÚNG] lint     C5 mục 3GPP vô nghĩa 'TS 99.999 §1'            exit=0 (mong đợi PASS)  []
```

---

### 3.8 Các Bộ Đột biến cũ (t01..t02h)

#### a. `review\t01_mutations.py`
```
  [BẮT ĐƯỢC] A1 Milenage r5 = 96 -> 64                  -> 7 failed, 5 passed in 0.37s
  [BẮT ĐƯỢC] A2 Milenage c5 = ..08 -> ..10              -> 7 failed, 5 passed in 0.29s
  [BẮT ĐƯỢC] A3 rot sang phải thay vì trái              -> 8 failed, 4 passed in 0.31s
  [BẮT ĐƯỢC] A4 f1* lấy nhầm OUT1[0:8]                  -> 7 failed, 5 passed in 0.27s
  [BẮT ĐƯỢC] A5 RES lấy nhầm OUT2[0:8]                  -> 8 failed, 4 passed in 0.31s
  [BẮT ĐƯỢC] B1 KDF: độ dài Li 1 byte thay vì 2         -> 2 failed, 10 passed in 0.26s
  [BẮT ĐƯỢC] B2 RES* lấy 128 bit đầu thay vì cuối       -> 1 failed, 11 passed in 0.24s
  [BẮT ĐƯỢC] B3 K_gNB access type 3GPP = 0x02           -> 1 failed, 11 passed in 0.25s
  [BẮT ĐƯỢC] B4 K_NASint dùng P0 0x01 (của enc)         -> 1 failed, 11 passed in 0.30s
  [BẮT ĐƯỢC] B5 K_SEAF FC 0x6C -> 0x6D                  -> 1 failed, 11 passed in 0.37s
  [BẮT ĐƯỢC] B6 K_RRCint P0 0x04 -> 0x02 (lỗi cũ PLAN)  -> 1 failed, 11 passed in 0.31s
  Tổng: test bắt được 11/11 đột biến
```

#### b. `review\t01b_mutations_new.py`
```
  [BẮT ĐƯỢC] C1 ABBA mặc định 0x0000 -> 0x0001          -> 1 failed, 11 passed in 0.27s
  [BẮT ĐƯỢC] C2 COUNT K_gNB little-endian               -> 1 failed, 11 passed in 0.25s
  [BẮT ĐƯỢC] C3 KDF đảo thứ tự tham số                  -> 1 failed, 11 passed in 0.24s
  [BẮT ĐƯỢC] C4 K_AUSF khóa IK||CK thay vì CK||IK       -> 1 failed, 11 passed in 0.30s
  [BẮT ĐƯỢC] C5 RES* đổi chỗ RAND và RES                -> 1 failed, 11 passed in 0.28s
  [BẮT ĐƯỢC] C6 bỏ chuẩn hóa tiền tố imsi-              -> 1 failed, 11 passed in 0.26s
  Tổng: test bắt được 6/6 đột biến
```

#### c. `review\t02a_mutations.py`
```
  [BẮT ĐƯỢC] D1 SimClock bỏ kiểm pause                        -> 1 failed in 0.32s
  [BẮT ĐƯỢC] D2 SimClock bỏ kiểm cancelled                    -> 1 failed, 2 passed in 0.31s
  [BẮT ĐƯỢC] D3 SimClock cùng hạn: đăng ký sau chạy trước     -> 1 failed, 2 passed in 0.29s
  [BẮT ĐƯỢC] D4 SimClock timer đúng hạn biên trễ 1 lượt       -> 1 failed, 6 passed in 17.86s
  [BẮT ĐƯỢC] D5 LocalClock tự tăng giờ theo monotonic         -> 1 failed, 3 passed in 14.60s
  [BẮT ĐƯỢC] D6 LocalClock bỏ kiểm cancelled                  -> 1 failed, 7 passed in 17.80s
  [BẮT ĐƯỢC] D7 LocalClock cùng hạn: đăng ký sau chạy trước   -> 1 failed, 8 passed in 17.73s
  [BẮT ĐƯỢC] D8 LocalClock chạy timer trễ 1 TICK              -> 1 failed, 9 passed in 17.82s
  [BẮT ĐƯỢC] D9 LocalClock: TICK lặp lại không tính là còn sống -> 1 failed, 40 passed in 27.12s
  [BẮT ĐƯỢC] D10 watchdog ngưỡng 3.0 -> 3.6 s                 -> 1 failed, 4 passed in 18.44s
  [BẮT ĐƯỢC] D11 master ngừng heartbeat lúc pause             -> 1 failed, 3 passed in 9.51s
  [KHÔNG ÁP ĐƯỢC] D12 grant không gửi GRANT
  [BẮT ĐƯỢC] D13 grant bỏ qua seq_hint (luôn lấy đầu)         -> 1 failed, 10 passed in 17.90s
  [KHÔNG ÁP ĐƯỢC] D14 grant không tiến giờ
  [KHÔNG ÁP ĐƯỢC] D15 gate_send_sync không xóa GRANT cũ
  Tổng: test bắt được 12/15 đột biến (3 không áp được)
```

#### d. `review\t02b_mutations_new.py`
```
  [BẮT ĐƯỢC] E1 T02-1 bỏ luồng dispatch: on_tick chạy trong luồng nhận  -> 1 failed, 14 passed in 19.29s
  [BẮT ĐƯỢC] E2 T02-2 LocalClock không bắt lỗi callback                 -> 1 error in 0.31s
  [BẮT ĐƯỢC] E3 T02-2 ticker master không bắt lỗi                       -> 1 failed, 17 passed, 1 warning in 19.12s
  [BẮT ĐƯỢC] E4 T02-2 TICK hỏng làm chết luồng nhận                     -> 1 failed, 18 passed, 1 warning in 19.29s
  [BẮT ĐƯỢC] E5 T02-2 bỏ giới hạn 1024 byte phía client                 -> 1 failed, 19 passed in 19.97s
  [BẮT ĐƯỢC] E6 T02-3 chế độ thường không tự GRANT                      -> 1 failed, 14 passed in 19.25s
  [BẮT ĐƯỢC] E7 T02-3 tự GRANT bỏ qua step_mode                         -> 1 failed, 20 passed in 19.48s
  [KHÔNG ÁP ĐƯỢC] E8 T02-3 grant không khôi phục pause
  [BẮT ĐƯỢC] E9 T02-3 bỏ kiểm regex seq_hint (sync)                     -> 1 failed, 21 passed in 19.76s
  [BẮT ĐƯỢC] E10 T02-3 fallback không bỏ qua cổng (sync)                -> 1 failed, 22 passed in 20.77s
  [BẮT ĐƯỢC] E11 T02-4 watchdog vũ trang ngay khi tạo                   -> 1 failed, 23 passed in 19.93s
  [BẮT ĐƯỢC] E12 T02-4 fallback không chạy timer                        -> 1 failed, 24 passed in 20.26s
  [KHÔNG ÁP ĐƯỢC] E13 T02-4 không bao giờ thoát fallback
  [BẮT ĐƯỢC] E14 T02-7 ticker không bù trễ (sleep cố định)              -> 1 failed, 26 passed in 22.23s
  Tổng: test bắt được 12/14 đột biến (2 không áp được)
```

#### e. `review\t02c_mutations.py`
```
  [BẮT ĐƯỢC] F1 T02-8 GRANT thả waiter cũ nhất, không theo id     -> 1 failed, 30 passed in 22.97s
  [BẮT ĐƯỢC] F2 T02-8 async: id = hint (không thêm số đếm)        -> 1 failed, 31 passed in 23.13s
  [BẮT ĐƯỢC] F3 T02-8 sync: id = hint (không thêm số đếm)         -> 1 failed, 32 passed in 23.20s
  [BẮT ĐƯỢC] F4 T02-8 bộ đếm id không tăng                        -> 1 failed, 31 passed in 23.16s
  [BẮT ĐƯỢC] F5 T02-8 server grant: hint khớp theo tiền tố bất kỳ -> 1 failed, 33 passed in 23.77s
  [BẮT ĐƯỢC] F6 T02-9 SimClock không bọc callback                 -> 1 failed, 29 passed in 22.53s
  [BẮT ĐƯỢC] F7 T02-11 on_tick giữ _lock khi chạy callback        -> 1 failed, 28 passed in 23.35s
  [BẮT ĐƯỢC] F9 T02-12 thoát fallback: giờ = t_ms (đi lùi)        -> 1 failed, 35 passed in 23.95s
  [KHÔNG ÁP ĐƯỢC] F10 T02-12 bỏ so với mốc đầu fallback
  [BẮT ĐƯỢC] F11 T02-13 call_later trước TICK đầu không hoãn      -> 1 failed, 36 passed in 23.92s
  [BẮT ĐƯỢC] F12 T02-13 timer hoãn tính hạn từ 0 thay vì TICK đầu -> 1 failed, 36 passed in 23.92s
  Tổng: test bắt được 10/11 đột biến (1 không áp được)
```

#### f. `review\t02d_mutations.py`
```
  [BẮT ĐƯỢC] G1 (thay D12) grant() không gửi GRANT            -> 1 failed, 5 passed in 19.72s
  [BẮT ĐƯỢC] G2 (thay D14) grant() không tiến giờ             -> 1 failed, 11 passed in 17.83s
  [BẮT ĐƯỢC] G3 (thay E8) step() không khôi phục pause        -> 1 failed, 13 passed in 18.09s
  [KHÔNG ÁP ĐƯỢC] G4 (thay E13) không bao giờ thoát fallback
  [KHÔNG ÁP ĐƯỢC] G5 (thay F10) so TICK với giờ fallback hiện tại
  [BẮT ĐƯỢC] G6 T02-15 GRANT trần thả mọi waiter sync         -> 1 failed, 38 passed in 24.95s
  [BẮT ĐƯỢC] G7 T02-15 sync không hint gửi SEND_REQ không id  -> 1 failed, 12 passed in 19.93s
  [BẮT ĐƯỢC] G8 T02-16 grant() bỏ khớp nguyên id              -> 1 failed, 39 passed in 25.26s
  [BẮT ĐƯỢC] G9 T02-16 grant() bỏ khớp hint gốc               -> 1 failed, 5 passed in 17.73s
  Tổng: test bắt được 7/9 đột biến (2 không áp được)
```

#### g. `review\t02e_mutations.py`
```
  [BẮT ĐƯỢC] H1 phát lại Msg1 ngay, không chờ backoff         -> 1 failed, 3 passed in 1.29s
  [BẮT ĐƯỢC] H2 backoff cố định 0 ms bỏ qua mạng              -> 1 failed, 3 passed in 1.35s
  [BẮT ĐƯỢC] H3 ngưỡng nhạy thu >= thành >                    -> 1 failed, 10 passed in 4.06s
  [BẮT ĐƯỢC] H4 bỏ kẹp d2D tối thiểu 10 m                     -> 1 failed, 11 passed in 4.22s
  [BẮT ĐƯỢC] H5 PL_NLOS bỏ max(PL_LOS, PL'_NLOS)              -> 1 failed, 11 passed in 4.31s
  [BẮT ĐƯỢC] H6 PL_LOS đoạn 1 hệ số 22 thành 20               -> 1 failed, 11 passed in 4.25s
  [BẮT ĐƯỢC] H7 RAR gửi cho mọi UE, không theo bảng tranh chấp -> 1 failed, 5 passed in 3.75s
  [BẮT ĐƯỢC] H8 UE coi mọi Msg4 là thắng                      -> 1 failed, 2 passed in 1.00s
  [BẮT ĐƯỢC] H9 UE không cấp C-RNTI khi thắng                 -> 1 failed, 1 passed in 0.80s
  [BẮT ĐƯỢC] H10 hết backoff không phát lại                   -> 1 failed, 2 passed in 1.34s
  [BẮT ĐƯỢC] H11 Air không chuyển Msg1 tới gNB                -> 1 failed, 1 passed in 0.81s
  [BẮT ĐƯỢC] H12 bỏ giới hạn kích thước khung                 -> 1 failed, 12 passed in 4.69s
  Tổng: test bắt được 12/12 đột biến
```

#### h. `review\t02f_mutations.py`
```
  [BẮT ĐƯỢC] I1 UE bỏ kiểm tc_rnti của Msg4               -> 1 failed, 14 passed in 4.78s
  [BẮT ĐƯỢC] I2 Air gửi Msg4 cho cả cell, bỏ bảng TC-RNTI -> 1 failed, 15 passed in 5.06s
  [BẮT ĐƯỢC] I3 Air có clock vẫn tin slot UE khai         -> 1 failed, 16 passed in 5.25s
  [BẮT ĐƯỢC] I4 bỏ kiểm vai trò khi BROADCAST             -> 1 failed, 13 passed in 4.74s
  [BẮT ĐƯỢC] I5 BROADCAST tin source_id tự khai           -> 1 failed, 17 passed in 5.51s
  [BẮT ĐƯỢC] I6 PRACH tin ue_id tự khai                   -> 1 failed, 18 passed in 5.63s
  [BẮT ĐƯỢC] I7 dọn kết nối cũ xóa cả bản ghi mới         -> 1 failed, 13 passed in 4.66s
  [BẮT ĐƯỢC] I8 bản tin lỗi làm chết luồng Air            -> 1 failed, 20 passed, 1 warning in 5.91s
  [BẮT ĐƯỢC] I9 phát lại luôn preamble 23                 -> 1 failed, 21 passed in 6.06s
  [BẮT ĐƯỢC] I10 UE bỏ qua BI trong RAR                   -> 1 failed, 3 passed in 1.37s
  [BẮT ĐƯỢC] I11 không dọn _prach_records sau RAR         -> 1 failed, 23 passed in 6.42s
  [BẮT ĐƯỢC] I12 RSRP dùng fc chung, bỏ fc của cell       -> 1 failed, 13 passed in 4.60s
  [BẮT ĐƯỢC] I13 không lấy vị trí cell từ radio_config    -> 1 failed, 25 passed in 6.55s
  [BẮT ĐƯỢC] I14 bỏ kiểm host 127.0.0.x                   -> 1 failed, 26 passed in 6.81s
  Tổng: test bắt được 14/14 đột biến
```

#### i. `review\t02g_mutations.py`
```
  [BẮT ĐƯỢC] J1 hết ra-ResponseWindow không làm gì        -> 1 failed, 27 passed in 6.54s
  [BẮT ĐƯỢC] J2 ra-ResponseWindow dài gấp 100             -> 1 failed, 27 passed in 6.60s
  [BẮT ĐƯỢC] J3 preambleTransMax lệch một (> thành >=)    -> 1 failed, 27 passed in 6.64s
  [BẮT ĐƯỢC] J4 không bao giờ báo RA_PROBLEM              -> 1 failed, 27 passed in 6.69s
  [BẮT ĐƯỢC] J5 PREAMBLE_TRANSMISSION_COUNTER khởi tạo 0  -> 1 failed, 29 passed in 6.80s
  [BẮT ĐƯỢC] J6 BI sai giữ PREAMBLE_BACKOFF cũ            -> 1 failed, 31 passed in 6.83s
  [BẮT ĐƯỢC] J7 nhận bi kiểu bool (True -> 10 ms)         -> 1 failed, 31 passed in 6.94s
  [BẮT ĐƯỢC] J8 RNG không theo ue_id (mọi UE cùng chuỗi)  -> 1 failed, 32 passed in 7.03s
  [BẮT ĐƯỢC] J9 quảng bá gửi thẳng, bỏ hàng đợi           -> 1 failed, 28 passed in 7.50s
  [BẮT ĐƯỢC] J10 lỗi gửi giữa khung không đóng kết nối    -> 1 failed, 34 passed in 6.98s
  [BẮT ĐƯỢC] J11 UE đọc config theo thư mục hiện hành     -> 1 failed, 33 passed in 7.04s
  [BẮT ĐƯỢC] J12 hàng đợi đầy không đóng kết nối treo     -> 1 failed, 35 passed in 6.85s
  Tổng: test bắt được 12/12 đột biến
```

#### j. `review\t02h_mutations.py`
```
  [BẮT ĐƯỢC] K1 khởi tạo RA không đặt lại bộ đếm          -> 1 failed, 29 passed in 6.74s
  [BẮT ĐƯỢC] K2 khởi tạo RA không đặt lại PREAMBLE_BACKOFF -> 1 failed, 30 passed in 6.89s
  [BẮT ĐƯỢC] K3 hết backoff gọi lại start_rach (bộ đếm về 1) -> 1 failed, 2 passed in 1.07s
  [BẮT ĐƯỢC] K4 Msg3 nhận từ gNB                          -> 1 failed, 36 passed in 7.47s
  [BẮT ĐƯỢC] K5 UNICAST giữ source_id tự khai             -> 1 failed, 36 passed in 7.55s
  [BẮT ĐƯỢC] K6 đường dẫn tương đối tính theo thư mục hiện hành -> 1 failed, 37 passed in 7.62s
  [LỌT    ] K7 Msg4 không kiểm trạng thái WAIT_MSG4      -> 38 passed in 7.44s
  Tổng: test bắt được 6/7 đột biến
```

---

## 4. Trạng thái Git (chạy ngay trước commit docs)

### 4.1 `git log --oneline -10` (chạy trước commit docs)
```
69a3d4a feat(rrc): T0.6
8284e01 docs(tasks): T0.6 cong thuc S
4f19a12 chore(radio): bo thuoc tinh thua
8fcc30f test(radio): T0.5 theo Review 15
fd60319 fix(collector): T0.3a theo Review 15
9d0a044 fix(dictionary): T0.4 theo Review 15
a5d4e81 docs: ho so nghiem thu Review 14
2af3309 test(simclock): D9
97577d9 test(pdcp): T0.2c theo Review 14
fe2ca66 fix(radio): T0.5 theo Review 14
```

### 4.2 `git status` (chạy trước commit docs)
```
On branch main
Your branch is ahead of 'origin/main' by 36 commits.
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
	review/t02h_mutations.py
	review/t02i_mutations.py
	review/t02i_probes.py
	review/t02j_mutations.py
	review/t02j_probes.py
	review/t04_rrc_presence.py

no changes added to commit (use "git add" and/or "git commit -a")
```
*(Ghi chú: Toàn bộ cây làm việc của mã nguồn dự án `emu5g/`, `tests/`, `tools/`, `data/`, `radio_config.yaml`, `TASKS.md` đã được commit đầy đủ, không sửa file trong `review/`, không push).*
