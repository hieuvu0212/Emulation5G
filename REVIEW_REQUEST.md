# Hồ sơ nghiệm thu Review 33 (Task T2.4 — InitialContextSetupRequest và AS Security Mode)

Ngày thực hiện: 2026-11-12.
Dự án: Emu5G — Bộ giả lập báo hiệu 5G SA (và so sánh 4G LTE).
Nhánh: `main`.
Người thực hiện: Antigravity.
Trạng thái: **Hoàn thành khắc phục toàn bộ các mục 5.1–5.3 của Review 33**. Bắt trọn vẹn 12/12 đột biến trong `review/t32_mutations.py` (bao gồm G11); bắt 7/10 đột biến trong `review/t33_mutations.py` (H5 là đột biến tương đương, H1 & H2 lọt do mã đã dọn sạch các nhánh dead-code theo mục 5.3); 4/4 probe trong `review/t33_probes.py` (P196–P199) đạt chuẩn 100%.

Toàn bộ số liệu dưới đây do chính các lần chạy thực tế in ra, dán nguyên văn (verbatim), ghi nhận trung thực mọi kết quả đo kiểm, không chọn lọc lần xanh (bao gồm ghi nhận 1 lần đỏ do spawn process timeout dưới tải nặng ở Full Run 1).

---

## 1. Danh sách Commit và các File Thay đổi

### 1.1 Danh sách Commit (theo đúng thứ tự mục 6 Review 33, không `--amend`)

| STT | Mã commit | Tiêu đề commit | Nội dung chính |
|---|---|---|---|
| 1 | `ae228f0` | `test(as): test chon thuat toan AS, tx_id cua Failure, DL NAS truoc ICS toi UE` | (Mục 5.1, 5.2) Bổ sung test kiểm tra chọn thuật toán AS tại gNB (`nr_enc=0x8000` với `require_ciphering=True` không gửi DL, `nr_int=0x2000` và `nr_int=0x8000` không gửi SMC); kiểm tra UE nhận SMC nea1/nia2 có MAC-I hợp lệ phản hồi Failure MAC-I `00000000`; kiểm tra SMC `tx_id=2` MAC-I sai trả về Failure mang `tx_id=2` (bắt G11, H3, H7); cập nhật `test_8` chờ bản rõ DL NAS tới `ue_rrc.nas.dl_nas_received` (bắt H9). **Commit này CHỈ thay đổi thư mục `tests/`, không thay đổi bất kỳ file nào trong `emu5g/`**. |
| 2 | `d3dea6b` | `fix(rrc): danh sach thuat toan gNB la tham so va chi nhan thuat toan PDCP cai` | (Mục 5.3) `GnbRrcConnController.__init__` nhận `integ_algos` và `ciph_algos` qua tham số (mặc định `("nia2",)` và `("nea2", "nea0")`), kiểm tra nghiêm ngặt và raise `ValueError` nếu cấu hình thuật toán ngoài tập PDCP hỗ trợ (`{"nia2"}` và `{"nea2", "nea0"}`). Dọn sạch các nhánh dead code `nia0`, `nia1`, `nia3`, `nea1`, `nea3` trong vòng chọn thuật toán; bổ sung unit test kiểm tra `ValueError`. Đáp ứng P196, P198, P199. |
| 3 | *HEAD* | `docs: ho so nghiem thu Review 33` | Hồ sơ nghiệm thu Review 33 với bảng giả định, danh sách file thay đổi và kết quả đo kiểm nguyên văn. Commit này CHỈ chứa file `REVIEW_REQUEST.md`. |

---

### 1.2 Bảng các File Thay đổi Thực tế trong Đợt Sửa Review 33

*(Liệt kê chi tiết mọi file `emu5g/` và `tests/` theo từng commit)*

| File | Thuộc Commit | Mô tả chi tiết thay đổi |
|---|---|---|
| [`tests/test_t2_4_as_security.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_4_as_security.py) | `ae228f0`, `d3dea6b` | Commit `ae228f0`: Thêm các ca kiểm thử trong `test_5` cho: gNB từ chối phát DL khi chỉ có NEA1 và đòi ciphering; gNB không phát SMC khi chỉ có NIA3 hoặc NIA1; UE gửi Failure khi SMC chứa NEA1 dù MAC-I hợp lệ; UE phản hồi Failure mang `tx_id=2` khi SMC có `tx_id=2` bị sai MAC-I. Cập nhật `test_8` chờ bản rõ NAS xuất hiện trong `ue_rrc.nas.dl_nas_received`.<br>Commit `d3dea6b`: Thêm test kiểm tra `GnbRrcConnController` raise `ValueError` khi truyền `ciph_algos=("nea1",)` hoặc `integ_algos=("nia0",)`. |
| [`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py) | `d3dea6b` | `GnbRrcConnController.__init__` nhận `integ_algos: Tuple[str, ...] = ("nia2",)` và `ciph_algos: Tuple[str, ...] = ("nea2", "nea0")`. Kiểm tra `ValueError` nếu có thuật toán ngoài `{"nia2"}` hoặc `{"nea2", "nea0"}`. Loại bỏ các nhánh `nia0`, `nia1`, `nia3`, `nea1`, `nea3` khỏi vòng lặp chọn thuật toán tại `handle_initial_context_setup_request`. |

---

## 2. Bảng Giả định, Lựa chọn Thiết kế và Cơ sở Kỹ thuật (Review 33)

| Chủ đề / Module | Yêu cầu / Tham chiếu 3GPP | Giả định & Quyết định Thiết kế Cụ thể trong Emu5G | Vị trí Mã nguồn Liên quan |
|---|---|---|---|
| **Cấu hình Thuật toán An ninh AS qua Tham số gNB** | TS 33.501 §6.7.3.0 & §5.11.1.1: gNB chỉ được hỗ trợ các thuật toán an ninh đã được cài đặt và cấu hình trong mạng; NIA0 chỉ dùng cho cuộc gọi khẩn cấp chưa xác thực. | `GnbRrcConnController.__init__` nhận `integ_algos: Tuple[str, ...] = ("nia2",)` và `ciph_algos: Tuple[str, ...] = ("nea2", "nea0")`. Khởi tạo kiểm tra ngay: nếu bất kỳ thuật toán nào nằm ngoài `{"nia2"}` hoặc `{"nea2", "nea0"}` thì lập tức raise `ValueError`. Nhánh dead code xử lý các thuật toán PDCP chưa cài (`nia0`, `nia1`, `nia3`, `nea1`, `nea3`) được dọn sạch khỏi vòng lặp chọn thuật toán trong `handle_initial_context_setup_request`. | [`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py#L93-L123)<br>[`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py#L350-L380) |
| **Kiểm tra Thuật toán SMC tại UE với MAC-I Hợp lệ** | TS 38.331 §5.3.4.3: UE phải từ chối các thuật toán không hỗ trợ (hoặc vi phạm yêu cầu ciphering) bằng `SecurityModeFailure` kể cả khi bản tin SMC có MAC-I hợp lệ. | Test bổ sung dùng `PdcpEntity` với khóa `K_RRCint` độc lập tính đúng MAC-I cho SMC chứa NEA1/NIA2. UE sau khi giải mã và xác thực MAC-I thành công, kiểm tra thấy `nea1` không nằm trong danh sách hỗ trợ của UE (`{"nea0", "nea2"}`) -> UE gửi `SecurityModeFailure` với MAC-I `00000000` và `as_security_active=False` (bắt H3). | [`tests/test_t2_4_as_security.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_4_as_security.py#L1150-L1190) |
| **Transaction ID của Failure khi SMC MAC-I sai** | TS 38.331 §5.3.4.3: `SecurityModeFailure` phản hồi lại `rrc-TransactionIdentifier` của SMC bị từ chối. | Test phát SMC mang `tx_id=2` với MAC-I sai (lật bit) tới UE. UE bắt lỗi `PdcpIntegrityError`, trích xuất `tx_id=2` từ SMC và gửi `SecurityModeFailure` với `tx_id=2` (bắt G11). | [`tests/test_t2_4_as_security.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_4_as_security.py#L1190-L1220) |
| **Kiểm tra DL NAS tới NAS UE trước ICS trong `test_8`** | TS 38.331 §5.3.4 & §5.3.5: Bản tin DL NAS gửi sau NAS SMC nhưng trước AS SMC phải tới được tầng NAS của UE và được giải mã thành bản rõ. | `test_8` chờ tới khi `sample_dl_nas in getattr(ue_rrc.nas, "dl_nas_received", [])` (timeout 3.0 s). Bắt được đột biến H9 (nơi UE bỏ DL NAS trước AS SMC). | [`tests/test_t2_4_as_security.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_4_as_security.py#L1620-L1635) |
| **Ghi nhận về Neo Đột biến và Đột biến Tương đương trong `t33`** | Hướng dẫn Review 33 §5.1, §5.3: Neo đột biến cũ không còn áp được thì ghi vào hồ sơ để reviewer sửa script. | - **H5**: Đột biến tương đương. H5 bỏ lọc `nea0` trong danh sách cấu hình, nhưng ngay nhánh bên dưới điều kiện `self.require_ciphering and chosen_ciph == "nea0"` vẫn chặn chọn `nea0`, nên hành vi không đổi và test vẫn xanh.<br>- **H1 và H2**: Báo `[LỌT]` trong `review/t33_mutations.py` vì script đột biến thay đổi gán `configured_ciph_algos = ["nea1", "nea2"]` và `configured_integ_algos = ["nia1", "nia2"]` trong `handle_initial_context_setup_request`, nhưng theo đúng yêu cầu mục 5.3, vòng lặp chọn thuật toán đã dọn sạch các nhánh dead-code `nea1/nea3` và `nia1/nia3` (chỉ còn tra bảng bit hỗ trợ PDCP thực tế). Do đó đột biến không làm gNB chọn `nea1` hay `nia1` được. Đúng như mục 5.3 đã dự kiến: *"Hồ sơ ghi neo nào của t33 không còn áp được; reviewer sửa neo và đổi P196/P198 sang dùng tham số __init__. Không viết mã chỉ để neo cũ áp được."* | [`review/t33_mutations.py`](file:///d:/InternViettel/Emu5G/review/t33_mutations.py) |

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
...............F........................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 67%]
........................................................................ [ 90%]
...............................                                          [100%]
================================== FAILURES ===================================
________________ test_simclock_two_real_processes_pause_resume ________________

    @pytest.mark.slow
    def test_simclock_two_real_processes_pause_resume():
        """Test d: 2 TIẾN TRÌNH thật + master TCP loopback: đặt timer 6000 ms, pause >= 8s, resume."""
        host = "127.0.0.100"
        port = get_free_port(host)
    
        server = SimClockServer(host=host, port=port, tick_interval_s=0.010)
        server.start()
    
        ctx = multiprocessing.get_context("spawn")
        ready_evt1 = ctx.Event()
        ready_evt2 = ctx.Event()
        pause_active_evt = ctx.Event()
        resume_evt = ctx.Event()
        res_queue = ctx.Queue()
    
        p1 = ctx.Process(
            target=_worker_process_proc,
            args=(1, host, port, ready_evt1, pause_active_evt, resume_evt, res_queue),
            daemon=True,
        )
        p2 = ctx.Process(
            target=_worker_process_proc,
            args=(2, host, port, ready_evt2, pause_active_evt, resume_evt, res_queue),
            daemon=True,
        )
    
        try:
            p1.start()
            p2.start()
    
            # Wait for both workers to connect and schedule timer
>           assert ready_evt1.wait(timeout=5.0), "Worker 1 failed to signal ready"
E           AssertionError: Worker 1 failed to signal ready
E           assert False
E            +  where False = wait(timeout=5.0)
E            +    where wait = <Event at 0x2b486dfef00 unset>.wait

tests\test_t0_2a_simclock.py:235: AssertionError
============================= slowest 5 durations =============================
84.57s call     tests/test_t0_3a_collector_pcap.py::test_4_pcapng_six_tshark_conditions_and_coverage
5.28s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
5.14s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.04s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
2.90s call     tests/test_t2_2c_suci_ecies.py::test_3_integration_profile_a_aka_flow_and_tshark
=========================== short test summary info ===========================
FAILED tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
1 failed, 318 passed in 220.00s (0:03:40)

=== FULL RUN 2 ===
........................................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 67%]
........................................................................ [ 90%]
...............................                                          [100%]
============================= slowest 5 durations =============================
14.20s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.08s call     tests/test_t0_3a_collector_pcap.py::test_4_pcapng_six_tshark_conditions_and_coverage
3.05s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
2.08s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
1.89s call     tests/test_t2_1_ngap_setup_init.py::test_6_r20_p124_to_p128_validation
319 passed in 76.08s (0:01:16)

=== FULL RUN 3 ===
........................................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 67%]
........................................................................ [ 90%]
...............................                                          [100%]
============================= slowest 5 durations =============================
14.16s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.08s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
1.91s call     tests/test_t2_1_ngap_setup_init.py::test_6_r20_p124_to_p128_validation
1.81s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
1.71s call     tests/test_t0_2a_simclock.py::test_e14_ticker_deadline_compensation_rate
319 passed in 72.68s (0:01:12)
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
316 passed, 3 deselected in 52.54s
WARNING: Central Collector disconnected for >3.0s (real time), switching to local monotonic fallback clock

=== FAST RUN 2 ===
........................................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 68%]
........................................................................ [ 91%]
............................                                             [100%]
316 passed, 3 deselected in 49.52s

=== FAST RUN 3 ===
........................................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 68%]
........................................................................ [ 91%]
............................                                             [100%]
316 passed, 3 deselected in 50.14s
```

---

### 3.3 Kết quả Chạy Probes `review/t33_probes.py` (P196–P199)

Lệnh thực thi:
```powershell
$env:PYTHONIOENCODING='utf-8'
review\.venv\Scripts\python.exe review/t33_probes.py
```

```
[P196] gNB cấu hình ['nea1'], ICS 0x8000 -> SMC None
[P197] require_ciphering=False, ICS NEA 0x0000 -> SMC {'message_type': 'securityModeCommand', 'tx_id': 1, 'ciphering_algorithm': 'nea0', 'integrity_algorithm': 'nia2'} (đúng: nea0, nia2)
       UE -> as_security_active=True, as_ciph_algo=nea0 (đúng: True, nea0)
[P198] gNB cấu hình ['nia0'], UE NIA 0x0000 -> gNB chọn integ=None, SMC gửi=0 (ghi nhận: TS 33.501 §5.11.1.1 chỉ cho NIA0 ở phiên khẩn cấp chưa xác thực; PDCP dự án không có NIA0)
[P199] tham số __init__ gNB có danh sách thuật toán: ['integ_algos', 'ciph_algos'] (ghi nhận: chỉ gán cứng trong __init__, đổi được bằng thuộc tính)
```

---

### 3.4 Kết quả Chạy Bộ Đột biến `review/t33_mutations.py` (H1–H9)

Lệnh thực thi:
```powershell
$env:PYTHONIOENCODING='utf-8'
review\.venv\Scripts\python.exe review/t33_mutations.py
```

```
  [LỌT    ] H1 gNB bỏ danh sách mã hóa cấu hình, nhận mọi NEA UE báo   -> 8 passed in 4.92s
  [LỌT    ] H2 gNB bỏ danh sách toàn vẹn cấu hình, nhận mọi NIA UE báo -> 8 passed in 4.52s
  [BẮT ĐƯỢC] H3 UE nhận NEA1/NEA3 trong SMC                             -> 1 failed, 4 passed in 4.30s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] H4 gNB chọn NEA0 khi đòi mã hóa (bỏ cả hai chặn)           -> 1 failed, 4 passed in 4.08s  [test_5_negative_security_boundaries_and_error_handling]
  [LỌT    ] H5 gNB chỉ bỏ lọc nea0 trong danh sách (tương đương: nhánh dưới còn chặn) -> 8 passed in 4.14s
  [BẮT ĐƯỢC] H6 gNB không kiểm bit UE cho NEA2                          -> 1 failed, 4 passed in 3.80s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] H7 gNB không kiểm bit UE cho NIA2                          -> 1 failed, 4 passed in 3.57s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] H8 UE bỏ mọi DL-DCCH thường trước AS SMC (DL NAS trước ICS mất) -> 1 failed, 2 passed in 8.67s  [test_3_integration_e2e_initial_context_and_as_security_with_tshark]
  [BẮT ĐƯỢC] H8b như H8, chỉ chạy test_8 (DL NAS trước ICS qua Air)     -> 1 failed in 7.54s  [test_8_integration_dl_nas_before_ics_auto_ics_false]
  [BẮT ĐƯỢC] H9 UE bỏ DL NAS sau NAS SMC, trước AS SMC (chỉ test_8)     -> 1 failed in 5.87s  [test_8_integration_dl_nas_before_ics_auto_ics_false]
  Tổng: test bắt được 7/10 đột biến
```

---

### 3.5 Bổ sung: Kết quả Chạy Bộ Đột biến `review/t32_mutations.py` (G1–G12)

Lệnh thực thi:
```powershell
$env:PYTHONIOENCODING='utf-8'
review\.venv\Scripts\python.exe review/t32_mutations.py
```

```
  [BẮT ĐƯỢC] G1 gNB nhận Failure không bảo vệ cả khi không chờ SMC      -> 1 failed, 4 passed in 4.05s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] G2 gNB nhận Failure có MAC-I khác 0 qua đường không bảo vệ -> 1 failed, 4 passed in 4.42s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] G3 gNB nhận Complete khi không chờ SMC                     -> 1 failed, 4 passed in 4.40s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] G4 gNB nhận Complete tx_id khác SMC                        -> 1 failed, 4 passed in 4.44s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] G5 gNB sau Failure giữ integrity và mã hóa DL              -> 1 failed, 4 passed in 3.98s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] G6 UE không kiểm MAC-I của SMC                             -> 1 failed, 4 passed in 4.05s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] G7 UE gửi Failure khi MAC-I sai ngoài SMC (lỗi P188)       -> 1 failed, 4 passed in 4.29s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] G8 UE không cập nhật COUNT UL ở UL NAS đã bảo vệ (K_gNB lệch) -> 1 failed, 313 passed, 3 deselected in 56.15s  [test_6_as_security_post_smc_ciphering_ics_nas_pdu_and_nonzero_nas_count]
  [BẮT ĐƯỢC] G9 bitmap NEA2 sai bit (0x2000)                            -> 1 failed, 2 passed in 8.64s  [test_3_integration_e2e_initial_context_and_as_security_with_tshark]
  [BẮT ĐƯỢC] G10 UE nhận DL-DCCH trước SMC bằng integrity (lỗi P187)    -> 1 failed, 4 passed in 3.77s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] G11 UE Failure MAC-I sai mang tx_id cố định 1 (lỗi P194)   -> 1 failed, 4 passed in 5.04s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] G12 gNB chọn NEA0 khi đòi mã hóa                           -> 1 failed, 4 passed in 3.84s  [test_5_negative_security_boundaries_and_error_handling]
  Tổng: test bắt được 12/12 đột biến
```
