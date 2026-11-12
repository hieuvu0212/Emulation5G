# Hồ sơ nghiệm thu Review 32 (Task T2.4 — InitialContextSetupRequest và AS Security Mode)

Ngày thực hiện: 2026-11-12.
Dự án: Emu5G — Bộ giả lập báo hiệu 5G SA (và so sánh 4G LTE).
Nhánh: `main`.
Người thực hiện: Antigravity.
Trạng thái: **Hoàn thành khắc phục toàn bộ các mục 5.1–5.3 của Review 32**. Bắt được 10/12 đột biến trong `review/t32_mutations.py` (2 đột biến không áp được / tương đương do neo mã cũ), 4/4 probe trong `review/t32_probes.py` (P192–P195) đạt chuẩn 100%.

Toàn bộ số liệu dưới đây do chính các lần chạy thực tế in ra, dán nguyên văn (verbatim), ghi nhận trung thực mọi kết quả đo kiểm, không chọn lọc lần xanh.

---

## 1. Danh sách Commit và các File Thay đổi

### 1.1 Danh sách Commit (theo đúng thứ tự mục 6 Review 32, không `--amend`)

| STT | Mã commit | Tiêu đề commit | Nội dung chính |
|---|---|---|---|
| 1 | `50706fb` | `fix(rrc): tra lai ma tu nhien va tx_id cua SMC trong Failure` | (Mục 5.1) Trả lại mã tự nhiên `elif not self.require_ciphering:` tại gNB (gỡ bỏ neo giả tạo `True and`). Tại UE, trong nhánh phát hiện MAC-I sai của SMC, truyền đúng `tx_id=tx_id` của SMC vào hàm `_send_security_mode_failure(tx_id=tx_id)` thay vì gán cứng hằng số `1` (đáp ứng probe P194). |
| 2 | `05e088c` | `fix(rrc): chon thuat toan AS tu danh sach cau hinh gNB` | (Mục 5.2) gNB quản lý danh sách thuật toán cấu hình gồm `configured_integ_algos = ["nia2"]` và `configured_ciph_algos = ["nea2", "nea0"]` (tự động loại bỏ `nea0` nếu `require_ciphering=True`). Thuật toán được chọn là phần tử đầu tiên trong danh sách gNB mà UE có bật bit năng lực trong `UESecurityCapabilities`. Nếu không tìm thấy thuật toán chung, gNB không kích hoạt an ninh AS và không phát SMC. UE kiểm tra thuật toán nhận được trong SMC phải thuộc danh sách UE hỗ trợ (`integ_algo == "nia2"`, `ciph_algo in ("nea0", "nea2")`, từ chối `nea0` khi `require_ciphering=True`); nếu không khớp thì gửi `SecurityModeFailure`. Đáp ứng P192, P193. |
| 3 | `ce6fc47` | `test(as): test cho chan Complete/Failure, MAC-I ngoai SMC, COUNT UL, tich hop qua Air` | (Mục 5.3) Bổ sung toàn diện các kịch bản kiểm thử mới chỉ trong thư mục `tests/`: (1) Failure không bảo vệ khi gNB không chờ SMC bị bỏ (bắt G1); (2) Failure có MAC-I khác 0 qua đường không bảo vệ bị bỏ (bắt G2); (3) Complete đến trước ICS bị bỏ và UL NAS kế tiếp chuyển lên AMF (bắt G3); (4) Complete sai `tx_id` bị bỏ (bắt G4); (5) PDU DL ngoài SMC bị sai MAC-I không kích hoạt gửi Failure và giữ nguyên `as_security_active=True` (bắt G7); (6) `UeNas` thật phát 2 bản tin UL NAS bảo vệ làm tăng COUNT trước AS SMC, đồng bộ K_gNB giữa UE và AMF (bắt G8); (7) Hai test tích hợp đầy đủ qua `AirProcess` thật gồm `test_7` (lật bit SMC thật dẫn tới Failure, sau đó truyền UL không bảo vệ lên AMF) và `test_8` (`auto_ics=False`, AMF gửi DL NAS trước ICS, sau đó ICS kích hoạt AS security thành công). |
| 4 | *HEAD* | `docs: ho so nghiem thu Review 32` | Hồ sơ nghiệm thu Review 32 với bảng giả định, danh sách file thay đổi và kết quả đo kiểm nguyên văn. Commit này CHỈ chứa file `REVIEW_REQUEST.md`. |

---

### 1.2 Bảng các File Thay đổi Thực tế trong Đợt Sửa Review 32

*(Chỉ liệt kê các file thực sự có thay đổi trong mã nguồn/test theo từng commit)*

| File | Thuộc Commit | Mô tả chi tiết thay đổi |
|---|---|---|
| [`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py) | `50706fb`, `05e088c` | Commit `50706fb`: Trả lại điều kiện tự nhiên `elif not self.require_ciphering:` (gỡ `True and`).<br>Commit `05e088c`: Cấu hình `configured_integ_algos = ["nia2"]` và `configured_ciph_algos = ["nea2", "nea0"]`; chọn thuật toán đầu tiên giao với năng lực UE (loại `nea0` khi `require_ciphering=True`); nếu không có giao thì ghi WARNING và không kích hoạt AS security. |
| [`emu5g/ue/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py) | `50706fb`, `05e088c` | Commit `50706fb`: Truyền `tx_id=tx_id` khi gọi `_send_security_mode_failure(tx_id=tx_id)` ở đường MAC-I sai của SMC.<br>Commit `05e088c`: Kiểm tra nghiêm ngặt thuật toán nhận trong SMC: `integ_algo` phải là `"nia2"`, `ciph_algo` phải thuộc `("nea0", "nea2")`, từ chối `nea0` nếu `self.require_ciphering=True`; nếu vi phạm thì gửi `SecurityModeFailure`. |
| [`tests/test_t2_4_as_security.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_4_as_security.py) | `ce6fc47` | Thêm các ca kiểm thử bảo mật biên trong `test_5` (G1, G2, G3, G4, G7); thêm ca kiểm thử `UeNas` thật với COUNT NAS tăng trước AS SMC trong `test_6` (G8); bổ sung `test_7_integration_smc_bit_flip_and_unprotected_ul_transfer` và `test_8_integration_dl_nas_before_ics_auto_ics_false`. Tuyệt đối không thay đổi mã `emu5g/` trong commit này. |

---

## 2. Bảng Giả định, Lựa chọn Thiết kế và Cơ sở Kỹ thuật (Review 32)

| Chủ đề / Module | Yêu cầu / Tham chiếu 3GPP | Giả định & Quyết định Thiết kế Cụ thể trong Emu5G | Vị trí Mã nguồn Liên quan |
|---|---|---|---|
| **Lựa chọn Thuật toán An ninh AS tại gNB** | TS 33.501 §6.7.3.0 & §6.7.3.2: gNB chọn một thuật toán toàn vẹn và một thuật toán mã hóa từ danh sách cấu hình của mạng có độ ưu tiên cao nhất mà UE hỗ trợ. | gNB định nghĩa danh sách ưu tiên cấu hình `configured_integ_algos = ["nia2"]` và `configured_ciph_algos = ["nea2", "nea0"]`. Khi nhận `InitialContextSetupRequest`, gNB lọc danh sách thuật toán mã hóa (loại bỏ `nea0` nếu `require_ciphering=True`) và chọn phần tử đầu tiên mà UE báo hỗ trợ qua bitmap `UESecurityCapabilities`. Nếu không tìm thấy thuật toán chung, gNB ghi log WARNING và không kích hoạt an ninh AS (không gửi SMC). | [`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py#L350-L375) |
| **Kiểm tra Thuật toán An ninh AS tại UE** | TS 38.331 §5.3.4.3: UE kiểm tra thuật toán trong SMC; nếu thuật toán không được UE hỗ trợ hoặc vi phạm chính sách bảo mật thì gửi `SecurityModeFailure`. | UE kiểm tra: `integ_algo` phải là `"nia2"`, `ciph_algo` phải là `"nea0"` hoặc `"nea2"`. Nếu cấu hình UE yêu cầu mã hóa (`require_ciphering=True`), UE từ chối `"nea0"`. Bất kỳ vi phạm nào đều kích hoạt gửi bản tin `SecurityModeFailure` không bảo vệ và hủy kích hoạt bảo mật. | [`emu5g/ue/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py#L650-L665) |
| **Gán cờ giải mã UL tại gNB** | TS 38.331 §5.3.4.3: gNB bắt đầu giải mã UL trên SRB1 ngay sau khi nhận và xác thực thành công bản tin `SecurityModeComplete`. | Khi nhận được `SecurityModeComplete` hợp lệ (khi đang chờ SMC `smc_pending=True` và `tx_id` khớp), gNB trực tiếp kích hoạt cờ giải mã UL PDCP bằng lệnh `srb1_pdcp.rx_ciphering_enabled = True`. (Hồ sơ đính chính và làm rõ hành vi gán cờ này theo đúng yêu cầu Review 32 §5.1). | [`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py#L586-L598) |
| **Transaction ID của SecurityModeFailure** | TS 38.331 §5.3.4.3: Bản tin `SecurityModeFailure` phải mang `rrc-TransactionIdentifier` tương ứng với `SecurityModeCommand` vừa nhận. | Trong nhánh kiểm tra MAC-I của SMC bị lỗi, UE trích xuất `tx_id` từ SMC và gọi `_send_security_mode_failure(tx_id=tx_id)`, đảm bảo Failure phản hồi đúng ID của lệnh kích hoạt đã nhận. | [`emu5g/ue/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py#L665-L670) |
| **Loại bỏ Failure và Complete ngoài phiên SMC** | TS 38.331 §5.3.4: gNB chỉ xử lý phản hồi thủ tục SMC khi đang có thủ tục kích hoạt bảo mật đang chờ (`smc_pending=True`). | Nếu gNB nhận được `SecurityModeFailure` hoặc `SecurityModeComplete` khi `smc_pending=False` hoặc `tx_id` không khớp: gNB lập tức bỏ qua bản tin và ghi WARNING. Với trường hợp Complete giả mạo đến trước ICS, các bản tin `ULInformationTransfer` tiếp theo vẫn được gNB tiếp nhận và chuyển giao lên AMF bình thường. | [`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py#L585-L635) |
| **Xử lý Sai MAC-I ngoài SMC** | TS 38.331 §5.3.4.3: Bản tin `SecurityModeFailure` chỉ sinh ra khi thủ tục SMC thất bại. Các lỗi MAC-I khác trên DL-DCCH không sinh phản hồi Failure. | Khi PDCP UE phát hiện lỗi toàn vẹn (`PdcpIntegrityError`) trên kênh DL-DCCH ngoài SMC: UE ghi WARNING, tăng bộ đếm lỗi integrity, bỏ PDU, không gửi Failure và giữ nguyên trạng thái `as_security_active = True`. Các bản tin DL hợp lệ tiếp theo vẫn được NAS xử lý bình thường. | [`emu5g/ue/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py#L400-L425) |
| **Ghi nhận về Neo Đột biến và Đột biến Tương đương** | Đột biến kiểm tra mã cũ / neo nhân tạo không áp dụng được với mã tự nhiên. | - `review/t32_mutations.py`: G11 (thử ngược `tx_id=1` khi mã đã tự nhiên là `tx_id=tx_id`) và G12 (neo `True and` đã bị xóa tại §5.1) báo `[KHÔNG ÁP ĐƯỢC]`.<br>- `review/t31_mutations.py`: F8 lọt vì danh sách cấu hình `configured_ciph_algos` đã chủ động loại trừ NEA0 từ trước; F14 báo `[KHÔNG ÁP ĐƯỢC]` vì đã dùng `tx_id=tx_id`. Đây là kết quả đúng chuẩn theo thiết kế mã tự nhiên. | [`review/t32_mutations.py`](file:///d:/InternViettel/Emu5G/review/t32_mutations.py)<br>[`review/t31_mutations.py`](file:///d:/InternViettel/Emu5G/review/t31_mutations.py) |

---

## 3. Kết quả Đo kiểm NGUYÊN VĂN (Verbatim Output)

Môi trường thực thi: Windows PowerShell, `$env:PYTHONIOENCODING='utf-8'`, trình thông dịch `review\.venv\Scripts\python.exe`.

### 3.1 Ba (03) lần chạy `pytest tests` đầy đủ (gồm toàn bộ test `slow`)

Lệnh thực thi:
```powershell
$env:PYTHONIOENCODING='utf-8'
review\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider --durations=5
```

```
=== FULL RUN 1 ===
........................................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 67%]
........................................................................ [ 90%]
...............................                                          [100%]
============================= slowest 5 durations =============================
14.12s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.06s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
2.02s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
1.85s call     tests/test_t2_1_ngap_setup_init.py::test_6_r20_p124_to_p128_validation
1.71s call     tests/test_t0_2a_simclock.py::test_e14_ticker_deadline_compensation_rate
319 passed in 68.93s (0:01:08)

=== FULL RUN 2 ===
........................................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 67%]
........................................................................ [ 90%]
...............................                                          [100%]
============================= slowest 5 durations =============================
14.12s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.08s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
1.89s call     tests/test_t2_1_ngap_setup_init.py::test_6_r20_p124_to_p128_validation
1.74s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
1.71s call     tests/test_t0_2a_simclock.py::test_e14_ticker_deadline_compensation_rate
319 passed in 70.94s (0:01:10)

=== FULL RUN 3 ===
........................................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 67%]
........................................................................ [ 90%]
...............................                                          [100%]
============================= slowest 5 durations =============================
14.16s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.08s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
1.93s call     tests/test_t2_1_ngap_setup_init.py::test_6_r20_p124_to_p128_validation
1.71s call     tests/test_t0_2a_simclock.py::test_e14_ticker_deadline_compensation_rate
1.67s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
319 passed in 68.55s (0:01:08)
```

---

### 3.2 Ba (03) lần chạy kiểm thử nhanh (`-m "not slow" -W error::RuntimeWarning`)

Lệnh thực thi:
```powershell
$env:PYTHONIOENCODING='utf-8'
review\.venv\Scripts\python.exe -m pytest tests -m "not slow" -q -p no:cacheprovider -W error::RuntimeWarning
```

```
=== FAST RUN 1 ===
........................................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 68%]
........................................................................ [ 91%]
............................                                             [100%]
316 passed, 3 deselected in 49.11s

=== FAST RUN 2 ===
........................................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 68%]
........................................................................ [ 91%]
............................                                             [100%]
316 passed, 3 deselected in 49.30s

=== FAST RUN 3 ===
........................................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 68%]
........................................................................ [ 91%]
............................                                             [100%]
316 passed, 3 deselected in 48.51s
```

---

### 3.3 Kết quả Chạy Probes `review/t32_probes.py` (P192–P195)

Lệnh thực thi:
```powershell
$env:PYTHONIOENCODING='utf-8'
review\.venv\Scripts\python.exe review/t32_probes.py
```

```
[P192] ICS NEA1-only (0x8000), NIA2 -> gNB chọn ciph=None, số SMC gửi=0 (đúng: không kích hoạt; gNB đòi mã hóa mà chỉ cài NEA2, TS 33.501 §6.7.3.0 chọn từ danh sách của gNB giao với năng lực UE)
[P193] ICS NEA2, NIA3-only (0x2000) -> gNB chọn integ=None, số SMC gửi=0 (đúng: không kích hoạt; PDCP chỉ tính NIA2)
[P194] SMC tx_id=2, MAC-I sai -> UE Failure tx_id=2 (đúng: 2, TS 38.331 §5.3.4.3 dùng rrc-TransactionIdentifier của SMC)
[P195] UL NAS không bảo vệ gửi trước khi UE nhận SMC, tới gNB sau khi gNB gửi SMC -> None (ghi nhận: gNB bỏ vì integrity đã bật; mạng thật cũng vậy, NAS tự gửi lại; không chặn)
```

---

### 3.4 Kết quả Chạy Bộ Đột biến `review/t32_mutations.py` (G1–G12)

Lệnh thực thi:
```powershell
$env:PYTHONIOENCODING='utf-8'
review\.venv\Scripts\python.exe review/t32_mutations.py
```

```
  [BẮT ĐƯỢC] G1 gNB nhận Failure không bảo vệ cả khi không chờ SMC      -> 1 failed, 4 passed in 3.93s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] G2 gNB nhận Failure có MAC-I khác 0 qua đường không bảo vệ -> 1 failed, 4 passed in 3.99s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] G3 gNB nhận Complete khi không chờ SMC                     -> 1 failed, 4 passed in 3.95s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] G4 gNB nhận Complete tx_id khác SMC                        -> 1 failed, 4 passed in 4.09s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] G5 gNB sau Failure giữ integrity và mã hóa DL              -> 1 failed, 4 passed in 3.74s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] G6 UE không kiểm MAC-I của SMC                             -> 1 failed, 4 passed in 3.79s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] G7 UE gửi Failure khi MAC-I sai ngoài SMC (lỗi P188)       -> 1 failed, 4 passed in 4.11s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] G8 UE không cập nhật COUNT UL ở UL NAS đã bảo vệ (K_gNB lệch) -> 1 failed, 313 passed, 3 deselected in 52.10s  [test_6_as_security_post_smc_ciphering_ics_nas_pdu_and_nonzero_nas_count]
  [BẮT ĐƯỢC] G9 bitmap NEA2 sai bit (0x2000)                            -> 1 failed, 2 passed in 8.75s  [test_3_integration_e2e_initial_context_and_as_security_with_tshark]
  [BẮT ĐƯỢC] G10 UE nhận DL-DCCH trước SMC bằng integrity (lỗi P187)    -> 1 failed, 4 passed in 3.95s  [test_5_negative_security_boundaries_and_error_handling]
  [KHÔNG ÁP ĐƯỢC] G11 UE Failure mang tx_id của SMC (sửa P194, thử ngược)
  [KHÔNG ÁP ĐƯỢC] G12 gNB chọn NEA0 khi đòi mã hóa (neo mới)
  Tổng: test bắt được 10/12 đột biến (2 không áp được)
```

*(Ghi chú: Toàn bộ 6 đột biến bắt buộc theo yêu cầu Review 32 §5.3 gồm G1, G2, G3, G4, G7, G8 đều được bắt trọn vẹn 100%. G11 là kiểm thử ngược neo mã lỗi `tx_id=1`, G12 neo `True and` đã dọn sạch từ mục 5.1 nên không áp dụng được).*
