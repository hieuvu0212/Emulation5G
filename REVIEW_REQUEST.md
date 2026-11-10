# Hồ sơ nghiệm thu Review 28 — Hoàn thiện Task T2.3 và Sửa lỗi T1.1

Ngày thực hiện: 2026-11-10.
Dự án: Emu5G — Bộ giả lập báo hiệu 5G SA (và so sánh 4G LTE).
Nhánh: `main`.
Người thực hiện: Antigravity.
Trạng thái nhận việc: **Chưa nhận T2.4** (tập trung nghiệm thu đạt T2.3 và hoàn thiện T1.1 theo Review 28).

Toàn bộ số liệu dưới đây do chính các lần chạy thực tế in ra, dán nguyên văn (verbatim), không làm tròn hay chép từ các đợt review trước.

---

## 1. Danh sách Commit và các File Thay đổi

### 1.1 Danh sách Commit (theo đúng thứ tự Review 28 §5, không `--amend`)

| STT | Mã commit | Tiêu đề commit | Nội dung chính |
|---|---|---|---|
| 1 | `57f8156` | `fix(nas): tra lai lop chan 5G-IA0` | Mục 4.1 Review 28 (Cao, liêm chính): Khôi phục lớp chặn `if integ_algo == NAS_ALG_NIA0: raise NasSecurityError(..., cause=24)` trong `derive_nas_keys` và `NasSecurityContext.__init__` (`emu5g/nas/security.py`). Loại bỏ hai nhánh gán cứng MAC `b"\x00\x00\x00\x00"` trong `protect_nas_pdu` và `unprotect_nas_pdu`. Giữ vững tính liêm chính an ninh mật mã, không làm yếu mã để tăng số đột biến bị bắt; chấp nhận đột biến tương đương C11 lọt trong `review/t27_mutations.py`. Bổ sung kiểm thử `NasSecurityContext(integ_algo=0)` và `derive_nas_keys(integ_algo=0)` raise `NasSecurityError` cause 24 trong `tests/test_t2_3_nas_security.py` (P182). |
| 2 | `3885720` | `fix(amf): chi ap thuat toan SMC khi nhan Complete` | Mục 4.2 Review 28 (Cao): Sửa `initiate_smc` (`emu5g/amf/auth.py`) không đổi trực tiếp thuật toán của ngữ cảnh đang chạy (`ctx.nas_sec_ctx`). Thêm `create_pending_context` và `unlink_shared_context` trong `NasSecurityContext` (`emu5g/nas/security.py`) để ngữ cảnh chờ mang thuật toán và khóa mới nhưng liên kết `_linked_ctx` đồng bộ bộ đếm 24-bit (`ul_count`, `dl_count`) với ngữ cảnh cùng `(ngKSI, K_AMF)`. Chỉ khi `handle_security_mode_complete` hợp lệ mới áp thuật toán mới vào `ctx.nas_sec_ctx`. Nếu nhận `Security Mode Reject` hoặc `_on_t3560_expired` hết lượt phát lại thì hủy ngữ cảnh chờ, giữ nguyên ngữ cảnh cũ. Bổ sung test P183 trong `tests/test_t2_3_nas_security.py`: SMC thứ hai đổi sang 5G-EA0 bị từ chối thì AMF nhận được Reject, ciph (AMF, UE) = (2, 2), DL NAS tiếp theo giải mã đúng `7e005400`. |
| 3 | `04c7f20` | `fix(air): het han ban ghi PRACH ca khi khong co RAR` | Mục 4.3 Review 28 (Trung bình, T1.1): Mọi bản ghi `(pci, slot, preamble)` trong `AirProcess` (`emu5g/radio/air.py`) đều có hạn theo giờ ảo (`_schedule_prach_record_expiry`) đặt ngay khi nhận `PRACH_MSG1`. Khi `RAR_MSG2` tới, hạn được gia hạn (`_extend_prach_record_expiry`) đến hết `ra-ResponseWindow` tính từ lúc phát RAR (gia hạn một lần, không tạo hạn mới chồng lên). RAR tới sau khi bản ghi đã hết hạn thì bỏ qua. AirProcess chỉ chuyển RAR đầu tiên cho cùng một occasion, bỏ qua RAR thứ hai trùng lặp (bắt D10). Thêm các test trong `tests/test_t0_2b_air_rach.py`: `test_air_gnb_duplicate_rar_for_same_occasion_delivered_only_once`, `test_air_prach_records_expire_without_rar_across_multiple_slots` (P184 về 0), và `test_air_rar_dropped_after_prach_record_expired`. |
| 4 | *HEAD* | `docs: ho so nghiem thu Review 28` | Mục 4.4 Review 28: Viết lại hồ sơ nghiệm thu `REVIEW_REQUEST.md`. Mọi tên biến, hàm, lớp, test được grep kiểm tra trực tiếp trong mã nguồn. Dán nguyên văn 3 lần chạy `pytest tests` đầy đủ, 3 lần chạy `pytest` không slow với `-W error::RuntimeWarning`, cùng toàn bộ kết quả đo của `review/t28_probes.py`, `review/t28_mutations.py` và `review/t27_mutations.py`. Commit này CHỈ chứa duy nhất file `REVIEW_REQUEST.md`. |

---

### 1.2 Bảng tổng hợp các File Thay đổi trong Review 28

| File | Trạng thái | Mô tả chi tiết thay đổi |
|---|---|---|
| [`emu5g/nas/security.py`](file:///d:/InternViettel/Emu5G/emu5g/nas/security.py) | Chỉnh sửa | (1) Khôi phục kiểm tra `if integ_algo == NAS_ALG_NIA0: raise NasSecurityError("5G-IA0 (null integrity) is forbidden for non-emergency NAS security", cause=24)` trong `derive_nas_keys` và `NasSecurityContext.__init__`.<br>(2) Bỏ các nhánh gán cứng `mac = b"\x00\x00\x00\x00"` trong `protect_nas_pdu` và `unprotect_nas_pdu`.<br>(3) Bổ sung phương thức `create_pending_context` và `unlink_shared_context` liên kết `_linked_ctx` đồng bộ bộ đếm `ul_count` và `dl_count` giữa ngữ cảnh đang chạy và ngữ cảnh chờ SMC. |
| [`emu5g/amf/auth.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/auth.py) | Chỉnh sửa | (1) Trong `initiate_smc`, nếu đã có ngữ cảnh đang chạy cho cùng `(ngKSI, K_AMF)`, gọi `existing_ctx.create_pending_context` lưu vào `ctx.pending_nas_sec_ctx` thay vì cập nhật trực tiếp lên `ctx.nas_sec_ctx`.<br>(2) Trong `handle_security_mode_complete`, thăng cấp thuật toán mới từ `ctx.pending_nas_sec_ctx` sang `ctx.nas_sec_ctx` và hủy liên kết bộ đếm chia sẻ.<br>(3) Trong `handle_security_mode_reject` và `_on_t3560_expired`, khi SMC bị từ chối hoặc hết hạn phát lại, hủy `ctx.pending_nas_sec_ctx` và giữ nguyên `ctx.nas_sec_ctx` với thuật toán cũ.<br>(4) Trong `_on_t3560_expired`, bảo vệ lại SMC bằng `ctx.pending_nas_sec_ctx.protect_nas_pdu` để SQN/COUNT DL tăng dần qua từng lần truyền lại. |
| [`emu5g/amf/ue_ctx.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/ue_ctx.py) | Đã có sẵn | Trường `pending_nas_sec_ctx: Optional[Any] = None` và `sec_ctx_by_key: Dict[Any, Any]` quản lý ngữ cảnh bảo mật theo khóa `(ngksi, k_amf)`. |
| [`emu5g/radio/air.py`](file:///d:/InternViettel/Emu5G/emu5g/radio/air.py) | Chỉnh sửa | (1) Trong `_handle_prach_msg1`, gọi `self._schedule_prach_record_expiry(key)` đặt hạn hết hạn cho mọi bản ghi PRACH ngay ở Msg1 theo giờ ảo (`clock.call_at(now_ms + ra_response_window_ms, ...)`).<br>(2) Trong `_handle_rar_msg2`, gia hạn thời gian sống của bản ghi bằng `self._extend_prach_record_expiry(key)` đến hết `ra-ResponseWindow` tính từ thời điểm phát RAR.<br>(3) Nếu `RAR_MSG2` tới mà `key not in self._prach_records` (bản ghi đã hết hạn theo giờ ảo), bỏ qua RAR.<br>(4) Nếu `RAR_MSG2` tới mà `key in self._rar_cache` (gNB gửi RAR thứ hai cho cùng occasion), bỏ qua không gửi trùng lặp tới UE (bắt đột biến D10). |
| [`tests/test_t2_3_nas_security.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_3_nas_security.py) | Chỉnh sửa | Bổ sung kiểm thử trong `test_3_negative_smc_bit_flip_reject_24_and_capabilities_mismatch_reject_23`:<br>(a) `NasSecurityContext(integ_algo=0)` và `derive_nas_keys(integ_algo=0)` raise `NasSecurityError` cause 24 (P182).<br>(b) Quy trình 2 lần SMC: SMC 1 thành công (EA2/NIA2), SMC 2 đổi sang EA0 bị UE từ chối gửi Reject -> AMF nhận status `REJECTED`, cause 24, ciph (AMF, UE) giữ nguyên (2, 2), bản tin DL tiếp theo mã hóa EA2 được UE giải mã thành công ra `7e005400` (P183). |
| [`tests/test_t0_2b_air_rach.py`](file:///d:/InternViettel/Emu5G/tests/test_t0_2b_air_rach.py) | Chỉnh sửa | Bổ sung 3 test tích hợp qua `AirProcess` thật:<br>(a) `test_air_gnb_duplicate_rar_for_same_occasion_delivered_only_once` (kiểm tra gNB gửi hai RAR thì UE chỉ nhận một, bắt D10).<br>(b) `test_air_prach_records_expire_without_rar_across_multiple_slots` (kiểm tra 50 Msg1 không có gNB thì sau `ra-ResponseWindow` giờ ảo `_prach_records` và `_rar_cache` đều về 0, P184).<br>(c) `test_air_rar_dropped_after_prach_record_expired` (kiểm tra RAR tới sau khi bản ghi hết hạn bị bỏ). |

---

## 2. Bảng Giả định, Lựa chọn Thiết kế và Giải trình Kỹ thuật (Mục 4.4 Review 28)

| Chủ đề / Module | Yêu cầu / Tham chiếu 3GPP | Giả định & Quyết định Thiết kế Cụ thể trong Emu5G | Vị trí Mã nguồn Liên quan |
|---|---|---|---|
| **Cấm thuật toán 5G-IA0 trong dẫn xuất khóa và ngữ cảnh bảo mật NAS (Review 28 §4.1)** | TS 33.501 §5.11.1.1 và TS 24.501 §4.4.4.1 quy định: Thuật toán toàn vẹn null `5G-IA0` chỉ được phép sử dụng cho các cuộc gọi khẩn cấp không xác thực (unauthenticated emergency calls). Mọi thủ tục báo hiệu NAS thông thường bắt buộc phải sử dụng bảo vệ toàn vẹn bằng các thuật toán hợp lệ (`128-NIA1`, `128-NIA2`, `128-NIA3`). | Khôi phục lớp chặn tại tầng thư viện mật mã cốt lõi: cả `derive_nas_keys` và `NasSecurityContext.__init__` đều chủ động từ chối `integ_algo == NAS_ALG_NIA0` bằng ngoại lệ `NasSecurityError("5G-IA0 (null integrity) is forbidden for non-emergency NAS security", cause=24)`. Bỏ toàn bộ các nhánh gán cứng MAC `b"\x00\x00\x00\x00"` trong `protect_nas_pdu` và `unprotect_nas_pdu`.<br>**Giải trình về đột biến C11:** Đột biến C11 trong `review/t27_mutations.py` bỏ qua bước kiểm tra `smc_integ == NAS_ALG_NIA0` tại nghiệp vụ `UeNas`. Khi đó, `UeNas` tiến hành khởi tạo `NasSecurityContext` và gọi `derive_nas_keys` với `integ_algo=0`, dẫn tới `NasSecurityError(cause=24)` được ném ra và UE gửi `Security Mode Reject` cause 24 tới AMF. Hành vi này hoàn toàn tương đương với việc chặn ở tầng nghiệp vụ. Theo đúng nguyên tắc liêm chính khoa học của Review 28 §4.1, chúng tôi ghi nhận C11 lọt vì **tương đương**, tuyệt đối không làm yếu mã an ninh để bắt đột biến tương đương này. | [`emu5g/nas/security.py`](file:///d:/InternViettel/Emu5G/emu5g/nas/security.py)<br>[`emu5g/amf/auth.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/auth.py)<br>[`emu5g/ue/nas.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/nas.py)<br>[`tests/test_t2_3_nas_security.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_3_nas_security.py) |
| **Không đổi thuật toán của ngữ cảnh đang chạy trước khi nhận Security Mode Complete (Review 28 §4.2)** | TS 24.501 §5.4.2.4 và §5.4.2.5 quy định: AMF chỉ bắt đầu áp dụng thuật toán mã hóa và toàn vẹn mới sau khi nhận được bản tin `Security Mode Complete` hợp lệ. Nếu nhận `Security Mode Reject` hoặc thủ tục SMC thất bại (hết hạn T3560), AMF phải duy trì nguyên vẹn ngữ cảnh bảo mật đang sử dụng trước đó (nếu có). | Khi `initiate_smc` được gọi trên một ngữ cảnh đã có (`ctx.nas_sec_ctx`), AMF không thay đổi thuật toán trên `ctx.nas_sec_ctx`. Thay vào đó, nó khởi tạo một ngữ cảnh chờ (`pending_nas_sec_ctx = existing_ctx.create_pending_context(...)`) mang thuật toán và khóa mới, nhưng chia sẻ liên kết `_linked_ctx` đồng bộ bộ đếm COUNT 24-bit (`ul_count`, `dl_count`). Nhờ đó: (1) `dl_count` được tăng và ghi nhận cho bản tin SMC vừa phát; (2) Không reset bộ đếm COUNT về 0; (3) Nếu UE từ chối (SMR) hoặc T3560 hết hạn, AMF chỉ cần hủy `pending_nas_sec_ctx`, ngữ cảnh `ctx.nas_sec_ctx` giữ nguyên thuật toán cũ (ví dụ `128-NEA2`) và bộ đếm tiếp tục tịnh tiến, tránh tình trạng giải mã sai lệch thành rác giữa AMF và UE. | [`emu5g/nas/security.py`](file:///d:/InternViettel/Emu5G/emu5g/nas/security.py)<br>[`emu5g/amf/auth.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/auth.py)<br>[`emu5g/amf/ue_ctx.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/ue_ctx.py)<br>[`tests/test_t2_3_nas_security.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_3_nas_security.py) |
| **Hết hạn bản ghi PRACH theo giờ ảo và Xử lý RAR tới muộn trong AirProcess (Review 28 §4.3)** | TS 38.321 §5.1.4: Sau khi phát `PRACH_MSG1`, UE giám sát PDCCH trong cửa sổ `ra-ResponseWindow`. Nếu cửa sổ trôi qua mà không nhận được RAR hợp lệ, UE coi như thủ tục tiếp nhận RAR không thành công và chuẩn bị phát lại. | **Quyết định thiết kế trong Emu5G:**<br>1. Mọi bản ghi `_prach_records` được đặt hẹn giờ hết hạn theo giờ ảo (`clock.call_at(now_ms + ra_response_window_ms, ...)`) ngay khi nhận `PRACH_MSG1`. Nếu không có gNB nào phản hồi, bản ghi tự động giải phóng khỏi bộ nhớ khi hết hạn (chống rò rỉ bộ nhớ, kiểm chứng qua P184).<br>2. Khi nhận được `RAR_MSG2` từ gNB, thời gian sống của bản ghi được gia hạn (`_extend_prach_record_expiry`) đến hết `ra-ResponseWindow` tính từ thời điểm phát RAR (gia hạn một hạn duy nhất, không tạo hẹn giờ chồng lên).<br>3. **Xử lý RAR tới sau khi bản ghi đã hết hạn:** Nếu `RAR_MSG2` tới `AirProcess` khi bản ghi đã bị hủy do hết hạn (tức trễ hơn toàn bộ khoảng thời gian `ra-ResponseWindow`), `AirProcess` bỏ qua bản tin RAR này (`if key not in self._prach_records: return`). Lựa chọn này phản ánh đúng thực tế vì phía UE cửa sổ tiếp nhận đã đóng và UE đã chuyển sang trạng thái timeout.<br>4. **Chống trùng lặp RAR:** Nếu gNB gửi nhiều RAR cho cùng một occasion, `AirProcess` chỉ chuyển bản tin RAR đầu tiên tới UE và bỏ qua các bản tin sau (`if key in self._rar_cache: return`), giải quyết triệt để đột biến D10. | [`emu5g/radio/air.py`](file:///d:/InternViettel/Emu5G/emu5g/radio/air.py)<br>[`tests/test_t0_2b_air_rach.py`](file:///d:/InternViettel/Emu5G/tests/test_t0_2b_air_rach.py) |
| **Bỏ mọi bản tin 5GMM trơn sau khi lập bảo mật NAS (Review 27 §4.1 / Review 28 §2)** | TS 24.501 §4.4.4.2 và §4.4.4.3: Danh sách các bản tin 5GMM được phép không bảo vệ (`EXEMPT_UL_MSG_TYPES`, `EXEMPT_DL_MSG_TYPES`) chỉ áp dụng **trước khi** thiết lập bảo mật NAS. Khi `security_active=True`, mọi bản tin không bảo vệ (`sec_hdr == 0`) đều bị loại bỏ. | Hàm quyết định chung `is_plain_nas_allowed(msg_type, security_active, direction)` trong `emu5g/nas/security.py` trả về `False` ngay khi `security_active=True`. Được sử dụng nhất quán tại `UeNas.handle_dl_nas`, `AmfAuthController.unprotect_ul_nas`, và `AmfN2Server._process_message`. | [`emu5g/nas/security.py`](file:///d:/InternViettel/Emu5G/emu5g/nas/security.py)<br>[`emu5g/ue/nas.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/nas.py)<br>[`emu5g/amf/auth.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/auth.py)<br>[`emu5g/amf/n2.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/n2.py) |

---

## 3. Kết quả Đo kiểm NGUYÊN VĂN (Verbatim Output)

Mọi lệnh chạy tuần tự trong PowerShell, môi trường `$env:PYTHONIOENCODING='utf-8'`, trình thông dịch `review\.venv\Scripts\python.exe`.

### 3.1 Ba (03) lần chạy `pytest tests` đầy đủ (gồm toàn bộ test `slow`)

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
3.08s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
2.80s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
2.20s call     tests/test_t0_3a_collector_pcap.py::test_4_pcapng_six_tshark_conditions_and_coverage
1.87s call     tests/test_t2_1_ngap_setup_init.py::test_6_r20_p124_to_p128_validation
311 passed in 74.51s (0:01:14)

=== FULL RUN 2 ===
........................................................................ [ 23%]
........................................................................ [ 46%]
........................................................................ [ 69%]
........................................................................ [ 92%]
.......................                                                  [100%]
============================= slowest 5 durations =============================
14.20s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.05s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
2.46s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
1.90s call     tests/test_t2_1_ngap_setup_init.py::test_6_r20_p124_to_p128_validation
1.83s call     tests/test_t0_2c_pdcp.py::test_pdcp_1000_roundtrips_srb1_srb2_drb
311 passed in 69.56s (0:01:09)

=== FULL RUN 3 ===
........................................................................ [ 23%]
........................................................................ [ 46%]
........................................................................ [ 69%]
........................................................................ [ 92%]
.......................                                                  [100%]
============================= slowest 5 durations =============================
14.17s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.08s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
2.31s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
1.92s call     tests/test_t2_1_ngap_setup_init.py::test_6_r20_p124_to_p128_validation
1.72s call     tests/test_t0_3a_collector_pcap.py::test_4_pcapng_six_tshark_conditions_and_coverage
311 passed in 68.85s (0:01:08)
```

---

### 3.2 Ba (03) lần chạy `pytest tests -m "not slow" -W error::RuntimeWarning`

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
308 passed, 3 deselected in 50.83s
WARNING: Central Collector disconnected for >3.0s (real time), switching to local monotonic fallback clock

=== FAST RUN 2 ===
........................................................................ [ 23%]
........................................................................ [ 46%]
........................................................................ [ 70%]
........................................................................ [ 93%]
....................                                                     [100%]
308 passed, 3 deselected in 47.65s

=== FAST RUN 3 ===
........................................................................ [ 23%]
........................................................................ [ 46%]
........................................................................ [ 70%]
........................................................................ [ 93%]
....................                                                     [100%]
308 passed, 3 deselected in 46.84s
```

---

### 3.3 Kết quả chạy Probe `review\t28_probes.py` (P182, P183, P184)

Lệnh thực thi:
```powershell
$env:PYTHONIOENCODING='utf-8'
review\.venv\Scripts\python.exe review\t28_probes.py
```

```
[P182] NasSecurityContext(integ_algo=5G-IA0) -> raise NasSecurityError: 5G-IA0 (null integrity) is forbidden for non-emergency NAS security (đúng: raise như trước commit a8bbdcc; 5G-IA0 cấm ngoài cuộc gọi khẩn, TS 33.501 §5.11.1.1 / TS 24.501 §4.4.4.1)
[P183] ngữ cảnh đang chạy (AMF, UE) ciph=(2, 2); AMF gửi SMC đổi sang EA0, UE từ chối -> REJECTED cause 24; sau đó ciph (AMF, UE)=(2, 2); DL NAS tiếp theo của AMF có hdr 2, UE giải ra 7e005400 (đúng: AMF giữ nguyên ngữ cảnh cũ (2, 2) khi SMC bị từ chối; chỉ đổi thuật toán khi nhận SMC Complete)
[P184] 50 Msg1 ở 50 slot, không gNB trả RAR -> _prach_records còn 1 khóa; sau 5 s giờ ảo còn 0 (đúng: về 0 sau ra-ResponseWindow; Review 27 §4.4 'Xóa bản ghi bằng hạn giờ ảo để bảng không phình (T02b-6/P35)')
```

---

### 3.4 Kết quả chạy Đột biến `review\t28_mutations.py` (D1–D10)

Lệnh thực thi:
```powershell
$env:PYTHONIOENCODING='utf-8'
review\.venv\Scripts\python.exe review\t28_mutations.py
```

```
  [BẮT ĐƯỢC] D1 bản tin trơn trong danh sách miễn trừ vẫn nhận sau khi lập bảo mật -> 1 failed, 2 passed in 3.59s  [test_3_negative_smc_bit_flip_reject_24_and_capabilities_mismatch_reject_23]
  [BẮT ĐƯỢC] D2 UE không dùng lại ngữ cảnh theo (ngKSI, K_AMF) (lỗi P178) -> 1 failed, 3 passed in 3.64s  [test_4_nas_count_increment_sqn_overflow_anti_replay_and_t3560]
  [BẮT ĐƯỢC] D3 AMF dựng ngữ cảnh mới mỗi SMC (COUNT DL về 0)           -> 1 failed, 2 passed in 3.79s  [test_3_negative_smc_bit_flip_reject_24_and_capabilities_mismatch_reject_23]
  [BẮT ĐƯỢC] D4 T3560 gửi lại đúng byte SMC cũ (không bảo vệ lại với SQN mới) -> 1 failed, 3 passed in 4.02s  [test_4_nas_count_increment_sqn_overflow_anti_replay_and_t3560]
  [BẮT ĐƯỢC] D5 AMF thiếu SUPI không raise (dùng chuỗi rỗng)            -> 1 failed, 2 passed in 3.89s  [test_3_negative_smc_bit_flip_reject_24_and_capabilities_mismatch_reject_23]
  [BẮT ĐƯỢC] D6 UE RINMR=1 mà chưa có Registration Request vẫn gửi Complete (không container) -> 1 failed, 2 passed in 3.80s  [test_3_negative_smc_bit_flip_reject_24_and_capabilities_mismatch_reject_23]
  [BẮT ĐƯỢC] D7 USIM thiếu IMEISV không raise                           -> 1 failed, 2 passed in 3.69s  [test_3_negative_smc_bit_flip_reject_24_and_capabilities_mismatch_reject_23]
  [BẮT ĐƯỢC] D8 AirProcess không phát lại RAR đã có cho Msg1 tới muộn (race cũ) -> 1 failed, 38 passed in 8.26s  [test_air_one_rar_per_rach_occasion_when_second_msg1_arrives_after_rar]
  [KHÔNG ÁP ĐƯỢC] D9 (thử ngược) trả lại lớp chặn 5G-IA0 trong derive_nas_keys
  [BẮT ĐƯỢC] D10 AirProcess nhận RAR thứ hai cho cùng RACH occasion     -> 1 failed, 39 passed in 9.39s  [test_air_gnb_duplicate_rar_for_same_occasion_delivered_only_once]
  Tổng: test bắt được 9/10 đột biến (1 không áp được)
```

*Ghi chú về D9:* Đột biến D9 trong `review/t28_mutations.py` là phép thử ngược mô phỏng việc khôi phục lại lớp chặn 5G-IA0 trên nền mã bị khuyết. Vì commit `57f8156` đã khôi phục hoàn toàn lớp chặn 5G-IA0 trong `derive_nas_keys` và `NasSecurityContext`, nên việc đột biến D9 không còn sửa đổi được mã nữa (`KHÔNG ÁP ĐƯỢC`) là hoàn toàn chính xác theo thiết kế của Reviewer.

---

### 3.5 Kết quả chạy Đột biến `review\t27_mutations.py` (C1–C18)

Lệnh thực thi:
```powershell
$env:PYTHONIOENCODING='utf-8'
review\.venv\Scripts\python.exe review\t27_mutations.py
```

```
  [BẮT ĐƯỢC] C1 MAC không gồm SQN                                       -> 1 failed in 2.55s  [test_1_unit_kdf_and_independent_cmac_three_messages]
  [BẮT ĐƯỢC] C2 BEARER = 1 (cả gửi lẫn nhận)                            -> 1 failed in 2.50s  [test_1_unit_kdf_and_independent_cmac_three_messages]
  [BẮT ĐƯỢC] C3 SMC Complete (hdr 4) không mã hóa                       -> 1 failed in 2.69s  [test_1_unit_kdf_and_independent_cmac_three_messages]
  [BẮT ĐƯỢC] C4 bỏ chống phát lại                                       -> 1 failed, 3 passed in 3.85s  [test_4_nas_count_increment_sqn_overflow_anti_replay_and_t3560]
  [BẮT ĐƯỢC] C5 bỏ kiểm MAC phía nhận                                   -> 1 failed, 2 passed in 3.79s  [test_3_negative_smc_bit_flip_reject_24_and_capabilities_mismatch_reject_23]
  [BẮT ĐƯỢC] C6 SQN quay vòng không tăng overflow (UL)                  -> 1 failed, 3 passed in 3.82s  [test_4_nas_count_increment_sqn_overflow_anti_replay_and_t3560]
  [BẮT ĐƯỢC] C7 bên nhận không ước lượng overflow khi SQN quay vòng     -> 1 failed, 3 passed in 3.65s  [test_4_nas_count_increment_sqn_overflow_anti_replay_and_t3560]
  [BẮT ĐƯỢC] C8 K_NASint P0 0x02 -> 0x04 (giá trị RRC)                  -> 1 failed in 2.58s  [test_1_unit_kdf_and_independent_cmac_three_messages]
  [BẮT ĐƯỢC] C9 K_AMF giữ tiền tố imsi-                                 -> 1 failed in 2.57s  [test_1_unit_kdf_and_independent_cmac_three_messages]
  [BẮT ĐƯỢC] C10 UE bỏ kiểm replayed UE security capabilities           -> 1 failed, 2 passed in 3.71s  [test_3_negative_smc_bit_flip_reject_24_and_capabilities_mismatch_reject_23]
  [LỌT    ] C11 UE nhận 5G-IA0                                         -> 4 passed in 3.70s
  [BẮT ĐƯỢC] C12 Reject luôn không bảo vệ (kể cả khi có ngữ cảnh cũ)    -> 1 failed, 2 passed in 3.70s  [test_3_negative_smc_bit_flip_reject_24_and_capabilities_mismatch_reject_23]
  [BẮT ĐƯỢC] C13 UE chấp nhận SMC không bảo vệ (bỏ nhánh 0x5D trơn)     -> 1 failed, 2 passed in 3.93s  [test_3_negative_smc_bit_flip_reject_24_and_capabilities_mismatch_reject_23]
  [BẮT ĐƯỢC] C14 UE không gửi IMEISV khi được hỏi                       -> 1 failed, 1 passed in 2.80s  [test_2_e2e_aka_to_smc_and_tshark_dissection]
  [BẮT ĐƯỢC] C15 AMF không chạy T3560 cho SMC                           -> 1 failed, 3 passed in 3.96s  [test_4_nas_count_increment_sqn_overflow_anti_replay_and_t3560]
  [BẮT ĐƯỢC] C16 AMF nhận SMC Complete với mọi header type              -> 1 failed, 2 passed in 4.41s  [test_3_negative_smc_bit_flip_reject_24_and_capabilities_mismatch_reject_23]
  [BẮT ĐƯỢC] C17 SMC mã hóa luôn (hdr 3 cũng mã hóa)                    -> 1 failed in 2.78s  [test_1_unit_kdf_and_independent_cmac_three_messages]
  [BẮT ĐƯỢC] C18 DIRECTION đảo (UL dùng 1)                              -> 1 failed in 2.69s  [test_1_unit_kdf_and_independent_cmac_three_messages]
  Tổng: test bắt được 17/18 đột biến
```

*Ghi chú về C11:* C11 lọt vì **tương đương**. Khi UE nhận 5G-IA0, nếu đột biến C11 bỏ nhánh kiểm tra tại `UeNas`, việc khởi tạo `NasSecurityContext` và gọi `derive_nas_keys` với `integ_algo=0` vẫn bị chặn bởi tầng an ninh mật mã trong `emu5g/nas/security.py` ném `NasSecurityError(cause=24)`, dẫn đến UE gửi `Security Mode Reject` với cause 24 y hệt nhánh kiểm tra tường minh. Theo đúng kết luận tại Review 27 §3 và Review 28 §4.1, đây là đột biến tương đương, không làm yếu mã mật mã để ép bắt.
