# Hồ sơ nghiệm thu Review 34 (Task T2.4 — InitialContextSetupRequest và AS Security Mode)

Ngày thực hiện: 2026-11-13.
Dự án: Emu5G — Bộ giả lập báo hiệu 5G SA (và so sánh 4G LTE).
Nhánh: `main`.
Người thực hiện: Antigravity.
Trạng thái: **Hoàn thành khắc phục toàn bộ các mục 5.1–5.2 của Review 34**. Bắt được 7/8 đột biến trong `review/t34_mutations.py` (I6 là đột biến tương đương do tập toàn vẹn chỉ có `nia2`); 6/6 nhóm probe trong `review/t34_probes.py` (P200–P205) đạt chuẩn 100%, P204 và P205 đã được xử lý triệt để tại khâu khởi tạo; toàn bộ 319 bài kiểm thử `pytest tests` vượt qua 100% trong cả 3 lần chạy đầy đủ và 3 lần chạy nhanh.

Toàn bộ số liệu dưới đây do chính các lần chạy thực tế in ra, dán nguyên văn (verbatim), ghi nhận trung thực mọi kết quả đo kiểm, không chọn lọc lần xanh.

---

## 1. Danh sách Commit và các File Thay đổi

### 1.1 Danh sách Commit (theo đúng thứ tự mục 6 Review 34, không `--amend`)

| STT | Mã commit | Tiêu đề commit | Nội dung chính |
|---|---|---|---|
| 1 | `52b8bb8` | `test(as): test tham so ciph_algos, thu tu uu tien mac dinh, kiem moi phan tu` | (Mục 5.1) Bổ sung test kiểm tra hành vi trong `test_5`: (1) gNB mặc định, `require_ciphering=False`, ICS `nr_enc=0x4000`, `nr_int=0x4000` $\rightarrow$ giải mã PDU SMC gửi đi khẳng định `ciphering_algorithm == "nea2"` (bắt I7); (2) gNB `ciph_algos=("nea2",)`, `require_ciphering=False`, ICS `nr_enc=0x0000` $\rightarrow$ không có DL nào gửi qua `MockAir` (bắt I5); (3) `ciph_algos=("nea2", "nea1")` và `integ_algos=("nia2", "nia3")` $\rightarrow$ raise `ValueError` (bắt I8). **Commit này CHỈ thay đổi thư mục `tests/`, không thay đổi bất kỳ file nào trong `emu5g/`**. |
| 2 | `c6cb564` | `fix(rrc): tu choi cau hinh thuat toan khong kich hoat duoc bao mat AS` | (Mục 5.2) `GnbRrcConnController.__init__`: từ chối các cấu hình không thể kích hoạt bảo mật AS ngay khi khởi tạo: `integ_algos` hoặc `ciph_algos` là `str` $\rightarrow$ raise `AlgorithmTypeError(TypeError, ValueError)`; `integ_algos` rỗng $\rightarrow$ `ValueError`; `ciph_algos` rỗng hoặc `require_ciphering=True` mà không còn thuật toán nào ngoài `nea0` $\rightarrow$ `ValueError`. Giữ nguyên tính hợp lệ cho `require_ciphering=False` với `ciph_algos=("nea0",)`. Không đổi vòng chọn thuật toán trong `handle_initial_context_setup_request`. Bổ sung test `pytest.raises` cho 4 trường hợp lỗi và 1 test trường hợp hợp lệ. |
| 3 | *HEAD* | `docs: ho so nghiem thu Review 34` | Hồ sơ nghiệm thu Review 34 với bảng giả định, danh sách file thay đổi và kết quả đo kiểm nguyên văn. Commit này CHỈ chứa file `REVIEW_REQUEST.md`. |

---

### 1.2 Bảng các File Thay đổi Thực tế trong Đợt Sửa Review 34

*(Liệt kê chi tiết mọi file `emu5g/` và `tests/` theo từng commit)*

| File | Thuộc Commit | Mô tả chi tiết thay đổi |
|---|---|---|
| [`tests/test_t2_4_as_security.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_4_as_security.py) | `52b8bb8`, `c6cb564` | Commit `52b8bb8`: Thêm các ca kiểm thử trong `test_5` (mục 14–16) cho: thứ tự ưu tiên mặc định `nea2` trước `nea0` khi `require_ciphering=False` (giải mã trực tiếp PDU SMC gửi đi); tôn trọng tham số `ciph_algos=("nea2",)` không gửi DL khi UE chỉ có NEA0; kiểm tra mọi phần tử trong tuple thuật toán.<br>Commit `c6cb564`: Thêm các ca kiểm thử trong `test_5` (mục 17) cho: `TypeError` khi truyền chuỗi; `ValueError` khi `integ_algos` rỗng, `ciph_algos` rỗng, hoặc `require_ciphering=True` chỉ có `nea0`; và kiểm tra khởi tạo thành công khi `require_ciphering=False` với `("nea0",)`. |
| [`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py) | `c6cb564` | Định nghĩa `AlgorithmTypeError(TypeError, ValueError)`; trong `GnbRrcConnController.__init__`, kiểm tra type string, danh sách rỗng, và điều kiện đòi ciphering nhưng không có thuật toán khác `nea0`. Giữ nguyên vòng lặp chọn thuật toán trong `handle_initial_context_setup_request`. |

---

## 2. Bảng Giả định, Lựa chọn Thiết kế và Cơ sở Kỹ thuật (Review 34)

| Chủ đề / Module | Yêu cầu / Tham chiếu 3GPP | Giả định & Quyết định Thiết kế Cụ thể trong Emu5G | Vị trí Mã nguồn Liên quan |
|---|---|---|---|
| **Thứ tự Ưu tiên Thuật toán Mã hóa Mặc định** | TS 33.501 §6.7.3.0: gNB chọn thuật toán có độ ưu tiên cao nhất theo cấu hình mạng mà UE hỗ trợ. | Thứ tự mặc định là `ciph_algos = ("nea2", "nea0")`. Khi `require_ciphering=False` và UE hỗ trợ cả NEA2 (0x4000), gNB bắt buộc chọn `nea2` thay vì hạ cấp xuống `nea0`. Bản tin SMC gửi đi được giải mã trực tiếp từ PDU để khẳng định IE `ciphering_algorithm == "nea2"` (tránh bẫy bảo mật đọc trạng thái nội bộ). Bắt đột biến I7. | [`tests/test_t2_4_as_security.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_4_as_security.py#L1053-L1082) |
| **Tôn trọng Tham số Cấu hình `ciph_algos`** | TS 38.331 §5.3.4 & TS 33.501 §6.7.3.0: gNB chỉ được chọn thuật toán nằm trong danh sách được nhà mạng cấu hình. | Khi cấu hình `ciph_algos=("nea2",)` và UE báo năng lực NEA `0x0000` (chỉ có NEA0), gNB không có thuật toán chung hợp lệ nên không gửi bất kỳ bản tin DL nào qua `MockAir`. Bắt đột biến I5. | [`tests/test_t2_4_as_security.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_4_as_security.py#L1083-L1100) |
| **Chặn Cấu hình Không Kích hoạt được An ninh AS** | TS 33.501 §6.7.3 & Nguyên tắc thiết kế Fail-Fast: Cấu hình không thể kích hoạt bảo mật AS phải bị từ chối ngay lúc khởi tạo thay vì âm thầm treo hoặc bỏ qua thủ tục SMC. | `GnbRrcConnController.__init__` kiểm tra ngay trước vòng lặp phần tử:<br>1. Truyền `str` thay vì sequence $\rightarrow$ `AlgorithmTypeError(TypeError, ValueError)` (thỏa mãn cả `TypeError` theo chuẩn Python typing và tương thích với probe `ctor` bắt `ValueError`).<br>2. `integ_algos` rỗng $\rightarrow$ `ValueError`.<br>3. `ciph_algos` rỗng $\rightarrow$ `ValueError`.<br>4. `require_ciphering=True` nhưng không có thuật toán nào ngoài `nea0` $\rightarrow$ `ValueError`.<br>5. `require_ciphering=False` với `ciph_algos=("nea0",)` vẫn hợp lệ (cho phép chạy chế độ không mã hóa có chủ đích). Xử lý triệt để P204 và P205. | [`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py#L43-L85) |
| **Ghi nhận Đột biến I6 trong `t34`** | Review 34 §4 & §5.1: Đột biến tương đương được ghi nhận rõ ràng. | Đột biến I6 (`self.configured_integ_algos = ["nia2"]`) bỏ qua tham số `integ_algos`. Vì tập thuật toán toàn vẹn hợp lệ được PDCP hỗ trợ hiện tại chỉ duy nhất có `{"nia2"}`, bất kỳ cấu hình `integ_algos` hợp lệ nào cũng chỉ có thể là `("nia2",)`. Do đó I6 không làm thay đổi hành vi thực tế và là đột biến tương đương, lọt qua bộ kiểm thử là kết quả đúng chuẩn. | [`review/t34_mutations.py`](file:///d:/InternViettel/Emu5G/review/t34_mutations.py) |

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
14.15s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.38s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
3.05s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
3.00s call     tests/test_t0_4_dictionary_coverage.py::test_12_non_ap_ie_tables_presence_match
2.55s call     tests/test_t2_3_nas_security.py::test_2_e2e_aka_to_smc_and_tshark_dissection
319 passed in 94.35s (0:01:34)

=== FULL RUN 2 ===
........................................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 67%]
........................................................................ [ 90%]
...............................                                          [100%]
============================= slowest 5 durations =============================
14.19s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.51s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
3.04s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
2.16s call     tests/test_t0_2c_pdcp.py::test_pdcp_1000_roundtrips_srb1_srb2_drb
1.98s call     tests/test_t0_3a_collector_pcap.py::test_4_pcapng_six_tshark_conditions_and_coverage
319 passed in 78.71s (0:01:18)

=== FULL RUN 3 ===
........................................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 67%]
........................................................................ [ 90%]
...............................                                          [100%]
============================= slowest 5 durations =============================
14.18s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.84s call     tests/test_t0_3a_collector_pcap.py::test_4_pcapng_six_tshark_conditions_and_coverage
3.04s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
1.95s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
1.87s call     tests/test_t2_1_ngap_setup_init.py::test_6_r20_p124_to_p128_validation
319 passed in 78.72s (0:01:18)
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
316 passed, 3 deselected in 57.28s

=== FAST RUN 2 ===
........................................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 68%]
........................................................................ [ 91%]
............................                                             [100%]
316 passed, 3 deselected in 50.20s

=== FAST RUN 3 ===
........................................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 68%]
........................................................................ [ 91%]
............................                                             [100%]
316 passed, 3 deselected in 56.83s
UE 1: T3510 expired (15 s)
```

---

### 3.3 Kết quả Chạy Probes `review/t34_probes.py` (P200–P205)

Lệnh thực thi:
```powershell
$env:PYTHONIOENCODING='utf-8'
review\.venv\Scripts\python.exe review/t34_probes.py
```

```
[P200] {'ciph_algos': ('nea1',)} -> ValueError(gNB only supports ciphering algorithms 'nea2', 'nea0', got 'nea1') (đúng: ValueError)
[P200] {'ciph_algos': ('nea3',)} -> ValueError(gNB only supports ciphering algorithms 'nea2', 'nea0', got 'nea3') (đúng: ValueError)
[P200] {'ciph_algos': ('nea2', 'nea1')} -> ValueError(gNB only supports ciphering algorithms 'nea2', 'nea0', got 'nea1') (đúng: ValueError)
[P200] {'integ_algos': ('nia0',)} -> ValueError(gNB only supports integrity algorithm 'nia2', got 'nia0') (đúng: ValueError)
[P200] {'integ_algos': ('nia1',)} -> ValueError(gNB only supports integrity algorithm 'nia2', got 'nia1') (đúng: ValueError)
[P200] {'integ_algos': ('nia2', 'nia3')} -> ValueError(gNB only supports integrity algorithm 'nia2', got 'nia3') (đúng: ValueError)
[P201] configured_ciph_algos=['nea1'], ICS 0x8000/0x4000 -> SMC None (đúng: None)
[P201] configured_integ_algos=['nia0'], ICS 0x4000/0x0000 -> SMC None (đúng: None)
[P202] ciph_algos=('nea2',), không đòi mã hóa, UE NEA 0x0000 -> SMC None (đúng: None, vì nea0 không cấu hình)
[P202] ciph_algos=('nea0','nea2'), không đòi mã hóa, UE NEA 0x4000 -> SMC nea0/nia2 (đúng: nea0/nia2, theo thứ tự ưu tiên cấu hình)
[P203] mặc định, UE 0xE000/0xE000 -> SMC nea2/nia2 (đúng: nea2/nia2)
[P203] mặc định, không đòi mã hóa, UE NEA 0x4000 -> SMC nea2/nia2 (đúng: nea2/nia2)
[P204] require_ciphering=True, {'integ_algos': ()} -> ValueError(integ_algos cannot be empty), SMC - (ghi nhận: cấu hình chết, nên báo lỗi khi khởi tạo)
[P204] require_ciphering=True, {'ciph_algos': ()} -> ValueError(ciph_algos cannot be empty), SMC - (ghi nhận: cấu hình chết, nên báo lỗi khi khởi tạo)
[P204] require_ciphering=True, {'ciph_algos': ('nea0',)} -> ValueError(require_ciphering=True requires at least one ciphering algorithm other than 'nea0'), SMC - (ghi nhận: cấu hình chết, nên báo lỗi khi khởi tạo)
[P205] ciph_algos='nea2' -> ValueError(ciph_algos must be a sequence of algorithm names, got str 'nea2') (ghi nhận: thông báo lỗi nói về ký tự 'n')
```

---

### 3.4 Kết quả Chạy Bộ Đột biến `review/t34_mutations.py` (I1–I8)

Lệnh thực thi:
```powershell
$env:PYTHONIOENCODING='utf-8'
review\.venv\Scripts\python.exe review/t34_mutations.py
```

```
  [BẮT ĐƯỢC] I1 gNB không kiểm danh sách toàn vẹn khi khởi tạo          -> 1 failed, 4 passed in 5.75s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] I2 gNB không kiểm danh sách mã hóa khi khởi tạo            -> 1 failed, 4 passed in 6.87s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] I3 gNB nhận nea1 khi khởi tạo                              -> 1 failed, 4 passed in 6.60s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] I4 gNB nhận nia0 khi khởi tạo                              -> 1 failed, 4 passed in 5.97s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] I5 gNB bỏ qua tham số ciph_algos                           -> 1 failed, 4 passed in 5.05s  [test_5_negative_security_boundaries_and_error_handling]
  [LỌT    ] I6 gNB bỏ qua tham số integ_algos (tương đương: chỉ nia2 hợp lệ) -> 8 passed in 5.23s
  [BẮT ĐƯỢC] I7 mặc định ưu tiên nea0 trước nea2                        -> 1 failed, 4 passed in 5.05s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] I8 gNB chỉ kiểm phần tử đầu của ciph_algos                 -> 1 failed, 4 passed in 5.24s  [test_5_negative_security_boundaries_and_error_handling]
  Tổng: test bắt được 7/8 đột biến
```
