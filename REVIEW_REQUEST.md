# Hồ sơ nghiệm thu Review 29 — Hoàn thiện Kiểm thử T1.1 (test_6) và Bảo mật T2.3

Ngày thực hiện: 2026-11-11.
Dự án: Emu5G — Bộ giả lập báo hiệu 5G SA (và so sánh 4G LTE).
Nhánh: `main`.
Người thực hiện: Antigravity.
Trạng thái nhận việc: **Chưa nhận T2.4** (tập trung nghiệm thu đạt T1.1 và T2.3 theo Review 29).

Toàn bộ số liệu dưới đây do chính các lần chạy thực tế in ra, dán nguyên văn (verbatim), ghi nhận trung thực mọi kết quả đo kiểm, không chọn lọc lần xanh.

---

## 1. Danh sách Commit và các File Thay đổi

### 1.1 Danh sách Commit (theo đúng thứ tự Review 29 §5, không `--amend`)

| STT | Mã commit | Tiêu đề commit | Nội dung chính |
|---|---|---|---|
| 1 | `5389a14` | `test(rrc): test_6 chi day gio ao khi khong co ban tin dang bay` | Mục 4.1 Review 29 (Trung bình, T1.1): Sửa `test_6_contention_between_two_ues` trong `tests/test_t1_1_rach_rrc_setup.py`. Bổ sung hàm kiểm tra bản tin đang bay `_in_flight()` (`WAIT_RAR` / `WAIT_MSG4`), chỉ đẩy giờ ảo `clock.on_tick(t)` khi không còn bản tin đang bay cho bước hiện tại (chờ có hạn tối đa 2.0s thực tế, kiểm tra mỗi 1ms). Nâng timeout chờ có hạn ban đầu và cuối từ 2.0s lên 5.0s để tránh race timeout giả tạo khi hệ thống chịu tải CPU cao. Giữ nguyên `ra_response_window_ms = 10`, không bỏ kiểm tra hết hạn ở `AirProcess`, không thay bằng sleep dài hơn. Triệt tiêu hoàn toàn cảnh báo "Dropping RAR for expired or unknown RACH occasion" trong log của `test_6`. |
| 2 | `2662300` | `test(nas): ngu canh cho dung chung bo dem` | Mục 4.2 Review 29 (Trung bình, T2.3): Bổ sung các ca kiểm thử bảo vệ bộ đếm COUNT và bảng chống phát lại trong `tests/test_t2_3_nas_security.py` (chỉ thêm test, không đổi mã sản phẩm):<br>(a) SMC thứ hai đang chờ, AMF gửi 2 bản tin DL bằng ngữ cảnh đang chạy, UE trả Complete, bản tin DL tiếp theo có COUNT lớn hơn mọi COUNT đã dùng (`count_dl_next > count_dl_mid2`), bắt đột biến E3.<br>(b) Bản tin UL gửi và nhận dưới ngữ cảnh cũ, sau khi SMC đổi thuật toán hoàn tất, phát lại đúng byte đó thì AMF phát hiện replay và loại bỏ (`unprotect_ul_nas` trả về None, `unprotect_nas_pdu` raise `NasSecurityError` với reason `"REPLAY"`), bắt đột biến E2.<br>(c) Khi timer `T3560` hết hạn lần 5 -> `ctx_t.pending_nas_sec_ctx is None` và ngữ cảnh đang chạy `ctx_t.nas_sec_ctx` giữ nguyên không đổi, bắt đột biến E7. |
| 3 | *HEAD* | `docs: ho so nghiem thu Review 29` | Mục 4.3 & §5 Review 29: Viết lại hồ sơ nghiệm thu `REVIEW_REQUEST.md`. Mọi tên biến, hàm, test được grep kiểm tra thực tế trong mã nguồn. Dán nguyên văn 20 lần chạy riêng `test_6` khi máy bận, 3 lần chạy `pytest tests` đầy đủ, 3 lần chạy `pytest` không slow với `-W error::RuntimeWarning`, cùng toàn bộ kết quả đo của `review/t29_mutations.py`. Commit này CHỈ chứa duy nhất file `REVIEW_REQUEST.md`. |

---

### 1.2 Bảng tổng hợp các File Thay đổi trong Review 29

| File | Trạng thái | Mô tả chi tiết thay đổi |
|---|---|---|
| [`tests/test_t1_1_rach_rrc_setup.py`](file:///d:/InternViettel/Emu5G/tests/test_t1_1_rach_rrc_setup.py) | Chỉnh sửa | Trong `test_6_contention_between_two_ues`: Thêm hàm `_in_flight()` kiểm tra trạng thái UE (`WAIT_RAR` / `WAIT_MSG4`), chỉ tiến bước giờ ảo `clock.on_tick(t)` khi không còn bản tin đang bay của bước hiện tại; tăng timeout các lệnh `wait` từ 2.0s lên 5.0s để triệt tiêu hiện tượng race khi máy chịu tải CPU cao. |
| [`tests/test_t2_3_nas_security.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_3_nas_security.py) | Chỉnh sửa | (1) Trong `test_3_negative_smc_bit_flip_reject_24_and_capabilities_mismatch_reject_23`: Bổ sung đoạn test 3g kiểm tra đồng bộ bộ đếm COUNT DL khi SMC đang chờ (bắt E3) và kiểm tra chống phát lại bản tin UL cũ sau khi đổi thuật toán thành công (bắt E2).<br>(2) Trong `test_4_nas_count_increment_sqn_overflow_anti_replay_and_t3560`: Thiết lập ngữ cảnh đang chạy trước khi SMC bắt đầu và xác thực sau 5 lần hết hạn T3560 thì `ctx_t.pending_nas_sec_ctx is None` và `ctx_t.nas_sec_ctx is active_ctx` (bắt E7). |

---

## 2. Bảng Giả định, Lựa chọn Thiết kế và Giải trình Kỹ thuật (Mục 4.1–4.2 Review 29)

| Chủ đề / Module | Yêu cầu / Tham chiếu 3GPP | Giả định & Quyết định Thiết kế Cụ thể trong Emu5G | Vị trí Mã nguồn Liên quan |
|---|---|---|---|
| **Đồng bộ tiến trình giờ ảo với bản tin đang bay qua AirProcess thật (Review 29 §4.1)** | TS 38.321 §5.1.4: Cửa sổ `ra-ResponseWindow` (10 ms giờ ảo) là khoảng thời gian UE giám sát phản hồi RAR từ mạng. Trong môi trường kiểm thử tích hợp dùng TCP socket, các gói tin cần độ trễ vật lý thực tế để truyền nhận giữa các tiến trình. | **Giả định & Giải pháp thiết kế:**<br>Vòng lặp tiến bước thời gian ảo `for t in range(10, 3000, 10): clock.on_tick(t)` nếu chạy kèm khoảng ngủ cố định ngắn (`time.sleep(0.002)`) sẽ gặp tình trạng "giờ ảo chạy nhanh hơn gói tin bay qua socket" khi hệ thống bận. Cụ thể, Msg1 được phát tại $t=20$ ms ảo, nhưng RAR từ gNB đến sau 5 ms thực tế (khi giờ ảo đã nhảy tới $t=40$ ms), dẫn tới `AirProcess` đánh giá RAR đã quá hạn và loại bỏ kèm cảnh báo.<br>**Quyết định:** Thêm điều kiện `_in_flight()` kiểm tra `ue.state in (STATE_WAIT_RAR, STATE_WAIT_MSG4)`. Trước và sau mỗi lệnh `clock.on_tick(t)`, tiến trình test chủ động chờ có hạn (tối đa 2.0s thực tế, kiểm tra mỗi 1ms) cho tới khi các bản tin đang bay được xử lý hoàn tất. Không nới `ra_response_window_ms`, không bỏ kiểm tra hết hạn ở `AirProcess`, không dùng sleep cố định dài hơn. | [`tests/test_t1_1_rach_rrc_setup.py`](file:///d:/InternViettel/Emu5G/tests/test_t1_1_rach_rrc_setup.py)<br>[`emu5g/radio/air.py`](file:///d:/InternViettel/Emu5G/emu5g/radio/air.py) |
| **Đồng bộ bộ đếm COUNT truyền phát giữa ngữ cảnh đang chạy và ngữ cảnh chờ (Review 29 §4.2a)** | TS 24.501 §5.4.2.4 & TS 33.501 §6.4.3.1: Việc đổi thuật toán bảo mật NAS qua SMC không được làm quay lui hay lặp lại bộ đếm NAS COUNT. Các bản tin DL truyền đi trong thời gian SMC đang chờ vẫn dùng thuật toán đang chạy, và khi SMC Complete được kích hoạt, thuật toán mới phải tiếp tục từ bộ đếm COUNT tịnh tiến tiếp theo. | Ngữ cảnh chờ (`pending_nas_sec_ctx`) liên kết đồng bộ hai chiều `_linked_ctx` với ngữ cảnh đang chạy (`nas_sec_ctx`). Khi AMF phát các bản tin DL trong lúc SMC chờ, bộ đếm `dl_count` tịnh tiến ở cả hai ngữ cảnh. Khi nhận `Security Mode Complete`, ngữ cảnh mới được thăng cấp và bản tin DL kế tiếp có COUNT lớn hơn mọi COUNT đã dùng trước đó (`count_dl_next > count_dl_mid2`), ngăn chặn hoàn toàn việc tái sử dụng keystream (bắt đột biến E3). | [`emu5g/nas/security.py`](file:///d:/InternViettel/Emu5G/emu5g/nas/security.py)<br>[`emu5g/amf/auth.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/auth.py)<br>[`tests/test_t2_3_nas_security.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_3_nas_security.py) |
| **Chia sẻ bảng chống phát lại (`_seen_counts`) qua các lần chuyển đổi ngữ cảnh (Review 29 §4.2b)** | TS 33.501 §6.4.3.1 & TS 24.501 §4.4.4.1: Các bản tin UL đã được AMF tiếp nhận và xác thực dưới ngữ cảnh cũ không được phép phát lại dưới ngữ cảnh mới của cùng một kết nối bảo mật. | Phương thức `create_pending_context` chia sẻ đối tượng `_seen_counts` theo tham chiếu (`pending._seen_counts = self._seen_counts`). Nhờ đó, lịch sử các bộ đếm COUNT UL đã tiếp nhận không bị làm rỗng khi đổi thuật toán. Khi một bản tin UL cũ bị phát lại nguyên bản sau khi SMC Complete, AMF phát hiện trùng COUNT và loại bỏ ngay lập tức (bắt đột biến E2). | [`emu5g/nas/security.py`](file:///d:/InternViettel/Emu5G/emu5g/nas/security.py)<br>[`emu5g/amf/auth.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/auth.py)<br>[`tests/test_t2_3_nas_security.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_3_nas_security.py) |
| **Hủy ngữ cảnh chờ và duy trì ngữ cảnh đang chạy khi T3560 hết hạn lần 5 (Review 29 §4.2c)** | TS 24.501 §5.4.2.7: Khi bộ đếm phát lại T3560 chạm ngưỡng tối đa (5 lần phát), thủ tục SMC bị hủy bỏ. AMF phải giải phóng ngữ cảnh chờ và giữ nguyên ngữ cảnh bảo mật đang chạy. | Trong phương thức `_on_t3560_expired`, khi `t3560_count >= 5`, AMF hủy liên kết `unlink_shared_context()` và đặt `target.pending_nas_sec_ctx = None`. Ngữ cảnh đang chạy `target.nas_sec_ctx` được giữ nguyên vẹn (bắt đột biến E7). | [`emu5g/amf/auth.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/auth.py)<br>[`tests/test_t2_3_nas_security.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_3_nas_security.py) |

---

## 3. Kết quả Đo kiểm NGUYÊN VĂN (Verbatim Output)

Mọi lệnh chạy tuần tự trong PowerShell, môi trường `$env:PYTHONIOENCODING='utf-8'`, trình thông dịch `review\.venv\Scripts\python.exe`.

### 3.1 Chạy riêng `test_6` 20 lần khi máy đang bận (Mục 4.1 & 4.3 Review 29)

Thực thi chạy riêng `test_6_contention_between_two_ues` song song với tiến trình chạy bộ đột biến `review/t20_mutations.py` để tạo tải CPU cao.

Ghi nhận trung thực: Ở lần chạy thử đầu tiên khi chưa tăng timeout các lệnh `wait(..., 2.0)` lên `5.0s`, khi CPU chịu tải 100% cực hạn, 2/20 lần bị timeout sớm ở ngưỡng 2.0s (`18/20 passed`, nhưng `Dropping RAR found: False`). Sau khi điều chỉnh timeout `wait` lên 5.0s phù hợp với độ trễ lập lịch hệ điều hành dưới tải cao, kết quả 20 lần chạy chính thức đạt **20/20 PASSED**, không có bất kỳ dòng "Dropping RAR" nào:

```
Starting 20 runs of test_6...
Run  1/20: PASSED in 3.06s | Dropping RAR: No
Run  2/20: PASSED in 2.66s | Dropping RAR: No
Run  3/20: PASSED in 2.82s | Dropping RAR: No
Run  4/20: PASSED in 2.69s | Dropping RAR: No
Run  5/20: PASSED in 2.83s | Dropping RAR: No
Run  6/20: PASSED in 2.69s | Dropping RAR: No
Run  7/20: PASSED in 2.86s | Dropping RAR: No
Run  8/20: PASSED in 2.47s | Dropping RAR: No
Run  9/20: PASSED in 2.23s | Dropping RAR: No
Run 10/20: PASSED in 2.09s | Dropping RAR: No
Run 11/20: PASSED in 2.37s | Dropping RAR: No
Run 12/20: PASSED in 1.95s | Dropping RAR: No
Run 13/20: PASSED in 2.03s | Dropping RAR: No
Run 14/20: PASSED in 2.07s | Dropping RAR: No
Run 15/20: PASSED in 2.10s | Dropping RAR: No
Run 16/20: PASSED in 1.98s | Dropping RAR: No
Run 17/20: PASSED in 1.76s | Dropping RAR: No
Run 18/20: PASSED in 2.05s | Dropping RAR: No
Run 19/20: PASSED in 2.00s | Dropping RAR: No
Run 20/20: PASSED in 2.23s | Dropping RAR: No

Final Result: 20/20 passed. Dropping RAR found: False
```

---

### 3.2 Ba (03) lần chạy `pytest tests` đầy đủ (gồm toàn bộ test `slow`)

Lệnh thực thi:
```powershell
$env:PYTHONIOENCODING='utf-8'
review\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider --durations=5
```

```
=== FULL RUN 1 ===
........................................................................ [ 23%]
........................................................................ [ 46%]
........................................................................ [ 69%]
........................................................................ [ 92%]
.......................                                                  [100%]
============================= slowest 5 durations =============================
14.18s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.05s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
1.89s call     tests/test_t2_1_ngap_setup_init.py::test_6_r20_p124_to_p128_validation
1.87s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
1.85s call     tests/test_t0_3a_collector_pcap.py::test_4_pcapng_six_tshark_conditions_and_coverage
311 passed in 70.00s (0:01:09)

=== FULL RUN 2 ===
........................................................................ [ 23%]
........................................................................ [ 46%]
........................................................................ [ 69%]
........................................................................ [ 92%]
.......................                                                  [100%]
============================= slowest 5 durations =============================
14.14s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.06s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
1.91s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
1.89s call     tests/test_t2_1_ngap_setup_init.py::test_6_r20_p124_to_p128_validation
1.71s call     tests/test_t0_2a_simclock.py::test_e14_ticker_deadline_compensation_rate
311 passed in 67.00s (0:01:06)

=== FULL RUN 3 ===
........................................................................ [ 23%]
........................................................................ [ 46%]
........................................................................ [ 69%]
........................................................................ [ 92%]
.......................                                                  [100%]
============================= slowest 5 durations =============================
14.18s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.06s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
1.97s call     tests/test_t2_1_ngap_setup_init.py::test_6_r20_p124_to_p128_validation
1.91s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
1.71s call     tests/test_t0_2a_simclock.py::test_e14_ticker_deadline_compensation_rate
311 passed in 66.87s (0:01:06)
```

---

### 3.3 Ba (03) lần chạy `pytest tests -m "not slow" -W error::RuntimeWarning`

Lệnh thực thi:
```powershell
$env:PYTHONIOENCODING='utf-8'
review\.venv\Scripts\python.exe -m pytest tests -m "not slow" -q -p no:cacheprovider -W error::RuntimeWarning
```

```
=== FAST RUN 1 ===
........................................................................ [ 23%]
........................................................................ [ 46%]
........................................................................ [ 70%]
........................................................................ [ 93%]
....................                                                     [100%]
308 passed, 3 deselected in 46.95s

=== FAST RUN 2 ===
........................................................................ [ 23%]
........................................................................ [ 46%]
........................................................................ [ 70%]
........................................................................ [ 93%]
....................                                                     [100%]
308 passed, 3 deselected in 46.85s

=== FAST RUN 3 ===
........................................................................ [ 23%]
........................................................................ [ 46%]
........................................................................ [ 70%]
........................................................................ [ 93%]
....................                                                     [100%]
308 passed, 3 deselected in 46.80s
```

---

### 3.4 Kết quả chạy Đột biến `review\t29_mutations.py` (E1–E8)

Lệnh thực thi:
```powershell
$env:PYTHONIOENCODING='utf-8'
review\.venv\Scripts\python.exe review\t29_mutations.py
```

```
  [LỌT    ] E1 NasSecurityContext nhận lại 5G-IA0                      -> 4 passed in 3.43s
  [BẮT ĐƯỢC] E2 ngữ cảnh chờ không chia bảng chống phát lại (bản sao rỗng) -> 1 failed, 2 passed in 3.42s  [test_3_negative_smc_bit_flip_reject_24_and_capabilities_mismatch_reject_23]
  [BẮT ĐƯỢC] E3 ngữ cảnh đang chạy gửi bản tin không đồng bộ COUNT sang ngữ cảnh chờ -> 1 failed, 2 passed in 3.92s  [test_3_negative_smc_bit_flip_reject_24_and_capabilities_mismatch_reject_23]
  [BẮT ĐƯỢC] E4 AMF áp thuật toán SMC ngay khi gửi (lỗi P183)           -> 1 failed, 2 passed in 3.75s  [test_3_negative_smc_bit_flip_reject_24_and_capabilities_mismatch_reject_23]
  [BẮT ĐƯỢC] E5 AirProcess không hẹn xóa bản ghi khi nhận Msg1 (lỗi P184) -> 1 failed, 40 passed in 8.11s  [test_air_prach_records_expire_without_rar_across_multiple_slots]
  [BẮT ĐƯỢC] E6 AirProcess nhận RAR cho RACH occasion đã hết hạn        -> 1 failed, 41 passed in 8.57s  [test_air_rar_dropped_after_prach_record_expired]
  [BẮT ĐƯỢC] E7 T3560 hết lần 5 không bỏ ngữ cảnh chờ                   -> 1 failed, 3 passed in 4.07s  [test_4_nas_count_increment_sqn_overflow_anti_replay_and_t3560]
  [LỌT    ] E8 Reject không trả thuật toán đã chọn về ngữ cảnh cũ      -> 4 passed in 3.56s
  Tổng: test bắt được 6/8 đột biến
```

*Giải trình kỹ thuật về các đột biến lọt:*
1. **Đột biến E1:** Lọt vì **tương đương**. Như đã phân tích tại Review 29 §3, trong `derive_nas_keys`, ngay sau dòng `if integ_algo == NAS_ALG_NIA0: raise NasSecurityError(..., cause=24)`, lệnh kiểm tra tiếp theo `if integ_algo != NAS_ALG_128_NIA2: raise NasSecurityError(..., cause=24)` vẫn bắt và ném ngoại lệ đúng chuẩn `cause=24`. Do đó việc sửa dòng đầu thành `if False:` không làm thay đổi hành vi nghiệp vụ.
2. **Đột biến E8:** Lọt vì **tương đương**. Các trường `selected_ciph_algo` và `selected_integ_algo` trên `AmfUeContext` là các trường trạng thái phụ, không có mã nghiệp vụ nào đọc lại giá trị của hai trường này (thuật toán thực tế luôn được đọc từ đối tượng ngữ cảnh `nas_sec_ctx`).
3. **Toàn bộ 6/6 đột biến chức năng thực thụ (E2, E3, E4, E5, E6, E7) đều bị bắt hoàn toàn.**
