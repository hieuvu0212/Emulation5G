# Hồ sơ nghiệm thu Review 31 (Task T2.4 — InitialContextSetupRequest và AS Security Mode)

Ngày thực hiện: 2026-11-12.
Dự án: Emu5G — Bộ giả lập báo hiệu 5G SA (và so sánh 4G LTE).
Nhánh: `main`.
Người thực hiện: Antigravity.
Trạng thái: **Hoàn thành khắc phục toàn bộ 6 mục (5.1–5.6) của Review 31**. Bắt được 16/16 đột biến trong `review/t31_mutations.py`, 8/8 probe trong `review/t31_probes.py` (P185–P191) đạt chuẩn.

Toàn bộ số liệu dưới đây do chính các lần chạy thực tế in ra, dán nguyên văn (verbatim), ghi nhận trung thực mọi kết quả đo kiểm, không chọn lọc lần xanh.

---

## 1. Danh sách Commit và các File Thay đổi

### 1.1 Danh sách Commit (theo thứ tự mục 6 Review 31, không `--amend`)

| STT | Mã commit | Tiêu đề commit | Nội dung chính |
|---|---|---|---|
| 1 | `dfe7585` | `fix(ngap): bitmap UESecurityCapabilities theo TS 38.413 9.3.1.86` | Dùng hàm chung `nas_security_capabilities_to_ngap` chuẩn hóa bitmap APER 16-bit (0x8000=NEA1/NIA1, 0x4000=NEA2/NIA2, 0x2000=NEA3/NIA3, NEA0/NIA0 không có bit). AMF abort nếu capabilities rỗng. gNB chọn thuật toán theo bit đúng chuẩn. |
| 2 | `9c46ede` | `fix(rrc): SecurityModeFailure ve cau hinh cu, gNB nhan Failure khi cho SMC` | UE khi gửi Failure tắt bảo mật SRB1, truyền MAC-I `b"\x00\x00\x00\x00"`, chuyển về cấu hình trước SMC. gNB đặt `smc_pending`, tiếp nhận Failure không bảo vệ từ UE, chuyển về cấu hình cũ và đặt `as_security_failed=True`. |
| 3 | `385eeb1` | `fix(rrc): UE chi bat integrity khi nhan SMC hop le` | UE không cấu hình trước khóa hoặc bật toàn vẹn khi chưa giải mã SMC; nhận `DLInformationTransfer` trước SMC chuyển lên NAS bình thường. Chỉ bật toàn vẹn sau khi kiểm tra MAC-I của SMC khớp NIA2. MAC-I sai ngoài SMC chỉ ghi log WARNING và bỏ PDU. Bỏ gán đè `require_ciphering`. Cập nhật `last_tx_ul_count` ở mọi UL NAS bảo vệ. |
| 4 | `6e37425` | `fix(rrc): gNB chi nhan SMC Complete khi dang cho SMC` | gNB chỉ xử lý `SecurityModeComplete` hoặc `SecurityModeFailure` khi cờ `smc_pending` bật và `tx_id` khớp với SMC đã gửi. Không gán đè trực tiếp `rx_ciphering_enabled`. Complete giả mạo trước ICS bị loại bỏ. |
| 5 | `f80a40b` | `test(as): bo kiem thu va bat dot bien F1 F9 F10 F11 F15` | Cập nhật `tests/test_t2_4_as_security.py`: sửa tshark kiểm tra "128-NEA2: Supported"; `test_5` lật bit MAC-I trên SMC thật dựng từ gNB; thêm kiểm thử từ chối NEA0 khi đòi mã hóa (F9) và từ chối NIA1 (F10); thay `test_6` giả bằng kiểm thử DL sau SMC mã hóa (F1), gNB giữ NAS-PDU của ICS (F11), và K_gNB phái sinh với UL NAS COUNT $\ne 0$ (F15). Bắt trọn 16/16 đột biến. |
| 6 | *HEAD* | `docs: ho so nghiem thu Review 31` | Hồ sơ nghiệm thu Review 31 chứa bảng giả định và kết quả đo kiểm nguyên văn. Commit này CHỈ chứa file `REVIEW_REQUEST.md`. |

---

### 1.2 Bảng các File Thay đổi Thực tế trong Đợt Sửa Review 31

*(Chỉ liệt kê các file thực sự có thay đổi trong mã nguồn/test)*

| File | Trạng thái | Mô tả chi tiết thay đổi |
|---|---|---|
| [`emu5g/ngap/codec.py`](file:///d:/InternViettel/Emu5G/emu5g/ngap/codec.py) | Chỉnh sửa | Bổ sung hàm dùng chung [`nas_security_capabilities_to_ngap`](file:///d:/InternViettel/Emu5G/emu5g/ngap/codec.py) chuyển đổi bitmap năng lực an ninh sang chuẩn TS 38.413 §9.3.1.86. |
| [`emu5g/amf/n2.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/n2.py) | Chỉnh sửa | Dùng `nas_security_capabilities_to_ngap` khi đóng gói `InitialContextSetupRequest`, hủy thủ tục và ghi WARNING nếu capabilities trống hoặc không hợp lệ. |
| [`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py) | Chỉnh sửa | Ánh xạ bit UESecurityCapabilities (bit 1: NEA1/NIA1, bit 2: NEA2/NIA2, bit 3: NEA3/NIA3); lưu `smc_pending`, `smc_tx_id`; chỉ nhận Complete/Failure khi đang chờ SMC; xử lý Failure MAC-I=0 về cấu hình cũ; giữ lại `nas_pdu` từ ICS; không gán thẳng `rx_ciphering_enabled`. |
| [`emu5g/ue/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py) | Chỉnh sửa | Bỏ gán đè `require_ciphering=True`; tiếp nhận `DLInformationTransfer` trước SMC; chỉ dựng candidate keys và bật integrity sau khi kiểm tra MAC-I của SMC đúng; SMC sai MAC-I phát `SecurityModeFailure` không bảo vệ; MAC-I sai ngoài SMC bỏ qua và ghi WARNING; bật ciphering sau khi gửi Complete. |
| [`emu5g/ue/nas.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/nas.py) | Chỉnh sửa | Cập nhật `last_tx_ul_count` ở mọi bản tin UL NAS được bảo vệ ([`send_protected_ul_nas`](file:///d:/InternViettel/Emu5G/emu5g/ue/nas.py) và [`_send_security_mode_reject`](file:///d:/InternViettel/Emu5G/emu5g/ue/nas.py)). |
| [`tests/test_t2_4_as_security.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_4_as_security.py) | Chỉnh sửa | Kiểm tra tshark "128-NEA2: Supported"; `test_5` lật bit trên SMC thật, kiểm tra UE từ chối NEA0 (F9) và NIA1 (F10); thay `test_6` giả bằng kiểm thử DL sau SMC mã hóa (F1), gNB giữ NAS-PDU của ICS (F11), và K_gNB phái sinh với UL NAS COUNT $\ne 0$ từ SecurityModeComplete (F15). |

---

## 2. Bảng Giả định, Lựa chọn Thiết kế và Cơ sở Kỹ thuật (Review 31)

| Chủ đề / Module | Yêu cầu / Tham chiếu 3GPP | Giả định & Quyết định Thiết kế Cụ thể trong Emu5G | Vị trí Mã nguồn Liên quan |
|---|---|---|---|
| **Bitmap UESecurityCapabilities** | TS 38.413 §9.3.1.86: `nRencryptionAlgorithms` và `nRintegrityProtectionAlgorithms` là bitmap 16 bit. Bit 1 (`0x8000`) là NEA1/NIA1, Bit 2 (`0x4000`) là NEA2/NIA2, Bit 3 (`0x2000`) là NEA3/NIA3. NEA0/NIA0 không có bit ("all bits equal to 0" nghĩa là chỉ hỗ trợ NEA0/NIA0). | Dùng chung một hàm [`nas_security_capabilities_to_ngap`](file:///d:/InternViettel/Emu5G/emu5g/ngap/codec.py) tại codec NGAP để ánh xạ từ dict `security_capabilities` của NAS sang cặp tuple bitmap `(int, 16)`. AMF và gNB sử dụng chung quy ước bitmap này. AMF kiểm tra nếu UE không có năng lực an ninh thì từ chối gửi ICS. | [`emu5g/ngap/codec.py`](file:///d:/InternViettel/Emu5G/emu5g/ngap/codec.py)<br>[`emu5g/amf/n2.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/n2.py)<br>[`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py) |
| **Bảo vệ an ninh khi gửi SecurityModeFailure** | TS 38.331 §5.3.4.3: "continue using the configuration used prior to the reception of the SecurityModeCommand". Trước SMC, SRB1 chưa bật integrity/ciphering. Bản tin `SecurityModeFailure` phải truyền **không bảo vệ** (unprotected, MAC-I = `0x00000000`, không mã hóa). | Hàm [`_send_security_mode_failure`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py) tắt toàn bộ cờ `integrity_enabled`, `ciphering_enabled`, `tx_ciphering_enabled`, `rx_ciphering_enabled`, xóa các candidate keys, truyền `SecurityModeFailure` với MAC-I 0 và không phục hồi trạng thái kích hoạt AS. | [`emu5g/ue/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py) |
| **Tiếp nhận SecurityModeFailure tại gNB** | TS 38.331 §5.3.4.3: gNB nhận Failure từ UE khi đang chờ SMC. | Khi phát SMC, gNB đánh dấu `smc_pending = True` và ghi nhớ `smc_tx_id`. Khi nhận được PDU giải ra Failure từ UE qua SRB1 với MAC-I 0, gNB kiểm tra `smc_pending`, chuyển cấu hình SRB1 về không bảo vệ, xóa `smc_pending` và đặt `as_security_failed = True`. | [`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py) |
| **Thời điểm kích hoạt Integrity tại UE** | TS 38.331 §5.3.4.3: UE chỉ áp dụng thuật toán và khóa toàn vẹn khi PDU nhận được giải ra đúng `SecurityModeCommand` và kiểm tra MAC-I hợp lệ. | UE không bật integrity trên PDCP SRB1 trước khi có SMC. Mọi bản tin `DLInformationTransfer` thông thường nhận trước SMC đều được chuyển tiếp lên NAS mà không bị chặn integrity. Khi nhận SMC, UE tính candidate keys và tự xác thực MAC-I trước khi bật `integrity_enabled = True` trên PDCP entity. | [`emu5g/ue/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py) |
| **Xử lý lỗi MAC-I ngoài thủ tục SMC** | TS 38.331 §5.3.4.3: Gửi `SecurityModeFailure` chỉ áp dụng khi SMC thất bại. Với các PDU DL khác ngoài SMC bị sai MAC-I khi AS security đang bật: bỏ bản tin, ghi log cảnh báo, không gửi Failure và không đổi trạng thái bảo mật. | Trong [`handle_incoming_message`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py), khi bắt được `PdcpIntegrityError` trên DL-DCCH ngoài SMC: ghi log WARNING, tăng bộ đếm lỗi integrity, bỏ PDU và giữ nguyên `as_security_active = True`. | [`emu5g/ue/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py) |
| **Điều kiện nhận SecurityModeComplete tại gNB** | gNB chỉ chấp nhận `SecurityModeComplete` khi đang chờ SMC (`smc_pending = True`) và `tx_id` khớp với SMC đã phát. | Nếu nhận Complete khi `smc_pending` không bật hoặc `tx_id` không khớp: gNB ghi log WARNING và bỏ qua bản tin, tuyệt đối không kích hoạt trạng thái bảo mật hay bật `rx_ciphering_enabled`. Các bản tin `ULInformationTransfer` tiếp theo vẫn được tiếp nhận bình thường. | [`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py) |
| **Giữ lại NAS-PDU của InitialContextSetupRequest** | TS 38.413 §9.2.2.1: InitialContextSetupRequest có thể chứa IE `NAS-PDU`. | gNB lưu trữ `named_ies["nas_pdu"]` vào `ctx["nas_pdu"]` để sử dụng cho thủ tục `RRCReconfiguration` ở Task T2.5b. | [`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py) |
| **Đồng bộ UL NAS COUNT cho K_gNB** | TS 33.501 Annex A.9: $K_{gNB}$ phái sinh từ $K_{AMF}$ và UL NAS COUNT của bản tin UL NAS mới nhất. | Cả AMF (khi tiếp nhận mọi bản tin UL NAS bảo vệ) và UE ([`send_protected_ul_nas`](file:///d:/InternViettel/Emu5G/emu5g/ue/nas.py) và [`_send_security_mode_reject`](file:///d:/InternViettel/Emu5G/emu5g/ue/nas.py)) đều đồng bộ cập nhật `last_rx_ul_count` và `last_tx_ul_count`, bảo đảm $K_{gNB}$ tính toán tại hai phía luôn đồng nhất kể cả khi UL COUNT $\ne 0$. | [`emu5g/ue/nas.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/nas.py)<br>[`emu5g/amf/auth.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/auth.py)<br>[`emu5g/amf/n2.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/n2.py) |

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
........................................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 68%]
........................................................................ [ 90%]
.............................                                            [100%]
============================= slowest 5 durations =============================
14.19s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.05s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
1.98s call     tests/test_t2_1_ngap_setup_init.py::test_6_r20_p124_to_p128_validation
1.73s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
1.71s call     tests/test_t0_2a_simclock.py::test_e14_ticker_deadline_compensation_rate
317 passed in 69.11s (0:01:09)

=== FULL RUN 2 ===
........................................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 68%]
........................................................................ [ 90%]
.............................                                            [100%]
============================= slowest 5 durations =============================
14.20s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.05s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
1.86s call     tests/test_t2_1_ngap_setup_init.py::test_6_r20_p124_to_p128_validation
1.71s call     tests/test_t0_2a_simclock.py::test_e14_ticker_deadline_compensation_rate
1.69s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
317 passed in 67.48s (0:01:07)

=== FULL RUN 3 ===
........................................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 68%]
........................................................................ [ 90%]
.............................                                            [100%]
============================= slowest 5 durations =============================
14.18s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.07s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
2.03s call     tests/test_t2_1_ngap_setup_init.py::test_6_r20_p124_to_p128_validation
1.71s call     tests/test_t0_2a_simclock.py::test_e14_ticker_deadline_compensation_rate
1.65s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
317 passed in 67.89s (0:01:07)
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
........................................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 68%]
........................................................................ [ 91%]
..........................                                               [100%]
314 passed, 3 deselected in 48.72s

=== FAST RUN 2 ===
........................................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 68%]
........................................................................ [ 91%]
..........................                                               [100%]
314 passed, 3 deselected in 48.76s
WARNING: Central Collector disconnected for >3.0s (real time), switching to local monotonic fallback clock

=== FAST RUN 3 ===
........................................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 68%]
........................................................................ [ 91%]
..........................                                               [100%]
314 passed, 3 deselected in 48.16s
```

---

### 3.3 Kết quả Thực thi `review/t31_probes.py` (P185–P191)

Lệnh thực thi:
```powershell
$env:PYTHONIOENCODING='utf-8'
review\.venv\Scripts\python.exe review/t31_probes.py
```

```
[P185] ICS nRencryption=0x4000, nRintegrity=0x4000 (TS 38.413 §9.3.1.86: bit 1=128-NEA1, bit 2=128-NEA2, bit 3=128-NEA3; NEA0 không có bit) -> gNB chọn ciph=nea2, integ=nia2 (đúng: nea2, nia2)
       UE nhận SMC đó -> as_security_active=True, as_security_failed=False
[P185b] ICS 0xA000 (tshark: 128-NEA1 Supported, 128-NEA2 Not supported, 128-NEA3 Supported) -> gNB chọn ciph=nea1, integ=nia1 (đúng theo chuẩn: không chọn nea2/nia2 vì UE không báo hỗ trợ)
[P185c] ICS nRencryption=0x0000 (chỉ NEA0) -> gNB as_ciph_algo=None, số DL gửi=0 (đúng: không kích hoạt)
[P186] SMC gốc giải ra {'message_type': 'securityModeCommand', 'tx_id': 1, 'ciphering_algorithm': 'nea2', 'integrity_algorithm': 'nia2'}
       UE: as_security_failed=True, gửi 1 UL, MAC-I=00000000; PDCP UE sau Failure: integrity_enabled=False (đúng: False, TS 38.331 §5.3.4.3 'continue using the configuration used prior to the reception of the SecurityModeCommand')
       gNB nhận Failure đó -> {'status': 'FAILURE', 'c_rnti': 66, 'message_type': 'securityModeFailure'}; as_security_failed=True (đúng: gNB nhận ra securityModeFailure)
[P187] UE có K_AMF, chưa AS SMC, nhận DLInformationTransfer thường -> NAS nhận 1 bản; UE gửi 0 UL (-); PDCP UE integrity_enabled=False (đúng: NAS nhận 1 bản, không gửi gì, integrity tắt)
[P188] AS đã bật (UE, gNB) = (True, True); DLInformationTransfer MAC-I sai -> UE gửi thêm 0 UL, as_security_active=True, as_security_failed=False (đúng: bỏ PDU, không gửi SecurityModeFailure vì không có thủ tục SMC đang chạy; TS 38.331 §5.3.4.3 chỉ áp cho SMC)
[P189] UeRrcConnController(require_ciphering=False).require_ciphering = False (đúng: False)
[P190] gNB chưa gửi SMC, nhận SecurityModeComplete không bảo vệ -> None; as_security_active=None, rx_ciphering_enabled=False (đúng: bỏ, không đổi trạng thái)
       ULInformationTransfer kế tiếp -> {'status': 'OK', 'c_rnti': 66, 'dedicated_nas': b'~\x00C\x00'} (đúng: chuyển NAS lên AMF)
[P191] gNB gửi SMC {'message_type': 'securityModeCommand', 'tx_id': 1, 'ciphering_algorithm': 'nea2', 'integrity_algorithm': 'nia2'}
       UE: as_security_failed=False, UL gửi 1
```

---

### 3.4 Kết quả Thực thi `review/t31_mutations.py` (F1–F16)

Lệnh thực thi:
```powershell
$env:PYTHONIOENCODING='utf-8'
review\.venv\Scripts\python.exe review/t31_mutations.py
```

```
  [BẮT ĐƯỢC] F1 gNB không bật mã hóa DL sau khi gửi SMC                 -> 1 failed, 5 passed in 3.90s  [test_6_as_security_post_smc_ciphering_ics_nas_pdu_and_nonzero_nas_count]
  [BẮT ĐƯỢC] F2 gNB bật giải mã UL ngay từ SMC (trước Complete)         -> 1 failed, 2 passed in 8.60s  [test_3_integration_e2e_initial_context_and_as_security_with_tshark]
  [BẮT ĐƯỢC] F3 UE mã hóa SecurityModeComplete                          -> 1 failed, 2 passed in 8.62s  [test_3_integration_e2e_initial_context_and_as_security_with_tshark]
  [BẮT ĐƯỢC] F4 AMF dùng UL NAS COUNT + 1 cho K_gNB                     -> 1 failed, 2 passed in 8.70s  [test_3_integration_e2e_initial_context_and_as_security_with_tshark]
  [BẮT ĐƯỢC] F5 K_gNB với access type 0x02 ở cả AMF và UE               -> 1 failed, 2 passed in 2.61s  [test_3_integration_e2e_initial_context_and_as_security_with_tshark]
  [BẮT ĐƯỢC] F6 PDCP đặt lại COUNT gửi khi bật bảo mật                  -> 1 failed, 308 passed, 3 deselected in 49.49s  [test_1_unit_crypto_derivations_and_kdf_hmac]
  [BẮT ĐƯỢC] F7 UE gửi SecurityModeFailure có bảo vệ toàn vẹn           -> 1 failed, 4 passed in 4.13s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] F8 gNB nhận NEA0 khi đòi mã hóa                            -> 1 failed, 4 passed in 3.79s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] F9 UE nhận NEA0 khi đòi mã hóa                             -> 1 failed, 4 passed in 4.16s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] F10 UE nhận mọi thuật toán toàn vẹn                        -> 1 failed, 4 passed in 3.92s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] F11 gNB không giữ NAS-PDU của ICS                          -> 1 failed, 5 passed in 3.84s  [test_6_as_security_post_smc_ciphering_ics_nas_pdu_and_nonzero_nas_count]
  [BẮT ĐƯỢC] F12 UE không bật mã hóa sau Complete                       -> 1 failed, 5 passed in 3.96s  [test_6_as_security_post_smc_ciphering_ics_nas_pdu_and_nonzero_nas_count]
  [BẮT ĐƯỢC] F13 gNB không bật giải mã UL sau Complete                  -> 1 failed, 3 passed in 3.78s  [test_4_subsequent_ul_dcch_integrity_and_ciphering]
  [BẮT ĐƯỢC] F14 UE MAC-I sai ở SMC thì bỏ lặng lẽ, không gửi Failure   -> 1 failed, 4 passed in 4.16s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] F15 AMF không lưu UL COUNT của SMC Complete                -> 1 failed, 5 passed in 4.32s  [test_6_as_security_post_smc_ciphering_ics_nas_pdu_and_nonzero_nas_count]
  [BẮT ĐƯỢC] F16 gNB gửi SMC đã mã hóa                                  -> 1 failed, 2 passed in 8.73s  [test_3_integration_e2e_initial_context_and_as_security_with_tshark]
  Tổng: test bắt được 16/16 đột biến
```
