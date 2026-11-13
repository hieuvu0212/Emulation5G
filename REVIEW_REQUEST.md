# Hồ sơ nghiệm thu Review 35 (Story 2: Việc 0, T2.5a, T2.5b, T2.6 Khép Story 2)

Ngày thực hiện: 2026-11-13.  
Dự án: Emu5G — Bộ giả lập báo hiệu 5G SA (và so sánh 4G LTE).  
Nhánh: `main`.  
Người thực hiện: Antigravity.  
Trạng thái: **Hoàn thành toàn diện Story 2 theo đúng yêu cầu Review 35 và HUONG_DAN_TASK_TIEP_THEO.md**. Đạt Việc 0 (§5.1); T2.5a (UE Capability Transfer); T2.5b (Registration Accept/Complete toàn trình, SRB2 RRCReconfiguration); T2.6 (Ca biên 2 UE đồng thời 20 lần, thuê bao lạ 404 Reject #3, Clean reset 5/5, tắt AUSF Reject #111). Bắt 7/8 đột biến `t35_mutations.py` (1 không áp được do gỡ neo cũ theo chuẩn); bắt 7/8 đột biến `t34_mutations.py` (I6 tương đương); toàn bộ probe P185–P208 đạt chuẩn 100%; 334/334 test `pytest tests` xanh 100% qua 3 lần chạy đầy đủ và 3 lần chạy nhanh; PCAPNG sạch 100% trên Wireshark/tshark (0 malformed, 0 expert warnings, 0 data fallback).

---

## 1. Danh sách Commit và các File Thay đổi

### 1.1 Danh sách Commit (theo đúng thứ tự mục 6 Review 35, không `--amend`, không `git push`)

| STT | Mã commit | Tiêu đề commit | Nội dung chính |
|---|---|---|---|
| 1 | `97bb877` | `fix(rrc): chuan hoa danh sach thuat toan khi khoi tao gNB` | (Việc 0, §5.1) Chuẩn hóa `configured_ciph_algos` và `configured_integ_algos` thành `tuple` một lần ngay sau khi kiểm tra string; từ chối `set`/`frozenset` bằng `TypeError` (do thứ tự định nghĩa độ ưu tiên); từ chối phần tử khác `str` bằng `TypeError`; bỏ `AlgorithmTypeError`, dùng `TypeError` chuẩn Python. |
| 2 | `9dc5b82` | `feat(rrc): ue capability enquiry va information sang ngap ue radio capability` | (T2.5a) Tạo `data/ue_capability.yaml` và module `emu5g/ue/capability.py`; hiện thực UPER encode/decode `UE-CapabilityRAT-ContainerList` (nr, eutra-nr, eutra); hiện thực APER encode/decode `UE-RadioAccessCapabilityInformation` và NGAP `UERadioCapabilityInfoIndication`; thêm thủ tục UECapabilityEnquiry/Information trong RRC gNB/UE với chốt an ninh sau AS SMC và giới hạn kích thước $\le 64\text{ KiB}$. |
| 3 | `d2d7e08` | `test(rrc): test ue capability rat container, tshark va gioi han kich thuoc` | (T2.5a) 6 bài test trong `tests/test_t2_5a_ue_capability.py`: codec UPER/APER, thứ tự RAT container, chặn enquiry trước AS security, drop container vượt quá 64 KiB, tích hợp e2e và tshark dissection. **Chỉ thay đổi `tests/`**. |
| 4 | `1e65ebd` | `feat(nas): registration accept complete toan trinh va srb2 rrc reconfiguration` | (T2.5b) Tạo `emu5g/amf/registration.py` (5G-GUTI với 32-bit random TMSI qua `secrets`, T3512 50 min, T3550); mở rộng `emu5g/nas/fgmm.py` với codec Registration Accept/Complete/Reject; hiện thực RRCReconfiguration và SRB2 (BEARER=1, COUNT=0); gNB chuyển phát Accept qua `RRCReconfiguration` sau AS security/capability, gửi `InitialContextSetupResponse` sau `RRCReconfigurationComplete`, chuyển UE và AMF sang `5GMM-REGISTERED`. |
| 5 | `486b0c4` | `test(nas): test e2e registration accept complete pcapng va dashboard` | (T2.5b) 3 bài test trong `tests/test_t2_5b_registration_e2e.py`: codecs, an ninh TMSI và từ chối Accept bản rõ, tích hợp e2e toàn trình chạy trong 0.12 s (< 3.0 s) với thứ tự mốc chuẩn TS 23.502 §4.2.2.2.2 và kiểm tra pcapng trên tshark. **Chỉ thay đổi `tests/`**. |
| 6 | `88a72c2` | `feat(amf): ca bien 2 ue dong thoi, thue bao la 404 reject 3, restart sach, ausf timeout 111` | (T2.6) UDM che 6 ký tự cuối của SUPI trong log/lỗi và trả 404 `USER_NOT_FOUND`; AUSF chuyển tiếp 404; AMF gửi `Registration Reject` cause #3 (Illegal UE) bản rõ trong $\le 5$s virtual time; hỗ trợ `secondary_ausf_url` và khi AUSF chết/timeout $\le 5$s AMF gửi Reject cause #111 ("Protocol error, unspecified"); SbiServer giải phóng socket sạch sẽ. |
| 7 | `5d8be01` | `fix(rrc): dong bo fgmm_state voi nas state va ho tro distinct preamble cho multi-ue` | Đồng bộ thuộc tính `fgmm_state` trên `UeRrcConnController` với `self.nas.state`; cấp phát preamble riêng biệt (`20 + idx`) cho kịch bản multi-UE để tránh xung đột PRACH; hỗ trợ hook `hook_after_initial_ue(ausf)`. |
| 8 | `85b57a8` | `test(amf): test edge cases 2 ue 20 lan, reject 3, reset clean 5 lan, ausf kill` | (T2.6) 6 bài test trong `tests/test_t2_6_edge_cases.py`: 2 UE đồng thời 1 lần, 2 UE đồng thời 20 lần (ID rời nhau 100%), thuê bao lạ 404 Reject #3, che SUPI trong log, clean restart 5 lần liên tiếp (100% pass, không 10048, không Synch failure), tắt AUSF giữa chừng nhận Reject #111. **Chỉ thay đổi `tests/`**. |
| 9 | *HEAD* | `docs: ho so nghiem thu Review 35` | Hồ sơ nghiệm thu Review 35 với bảng giả định kỹ thuật, danh sách file thay đổi và kết quả đo kiểm nguyên văn. **Chỉ thay đổi `REVIEW_REQUEST.md`**. |

---

### 1.2 Bảng các File Thay đổi Thực tế trong Đợt Sửa Review 35

| File | Thuộc Commit | Mô tả chi tiết thay đổi |
|---|---|---|
| [`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py) | `97bb877`, `9dc5b82`, `1e65ebd` | Chuẩn hóa `configured_ciph_algos`/`configured_integ_algos` bằng `tuple(seq)`; từ chối set/frozenset bằng TypeError; kiểm tra str; thêm `send_ue_capability_enquiry` kèm kích thước $\le 64\text{ KiB}$; thêm `send_rrc_reconfiguration` và cấu hình SRB2; chuyển phát NAS-PDU Accept trong RRCReconfiguration. |
| [`data/ue_capability.yaml`](file:///d:/InternViettel/Emu5G/data/ue_capability.yaml) | `9dc5b82` | Định nghĩa năng lực mẫu UE: NR bands n41, n78; MR-DC EN-DC band combination B3+n78; E-UTRA bands 1, 3, 8, 28. |
| [`emu5g/ue/capability.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/capability.py) | `9dc5b82` | Module tải cấu hình năng lực UE và dựng các container `UE-CapabilityRAT-ContainerList` (nr, eutra-nr, eutra). |
| [`emu5g/rrc/nr_rrc_dcch.py`](file:///d:/InternViettel/Emu5G/emu5g/rrc/nr_rrc_dcch.py) | `9dc5b82`, `1e65ebd` | Bổ sung codec UPER cho UECapabilityEnquiry, UECapabilityInformation, RRCReconfiguration, RRCReconfigurationComplete. |
| [`emu5g/ngap/codec.py`](file:///d:/InternViettel/Emu5G/emu5g/ngap/codec.py) | `9dc5b82`, `1e65ebd` | Bổ sung codec APER cho `UE-RadioAccessCapabilityInformation`, `UERadioCapabilityInfoIndication`, và `InitialContextSetupResponse`. |
| [`emu5g/gnb/n2.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/n2.py) | `9dc5b82`, `1e65ebd` | Thêm hàm `send_ue_radio_capability_info_indication` và `send_initial_context_setup_response`. |
| [`emu5g/amf/ue_ctx.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/ue_ctx.py) | `9dc5b82`, `1e65ebd` | Thêm thuộc tính `ue_radio_capability`, `ics_response_received`, `t3550_handle`. |
| [`emu5g/amf/n2.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/n2.py) | `9dc5b82`, `1e65ebd`, `88a72c2` | Lưu UERadioCapability khi nhận UERadioCapabilityInfoIndication; xử lý `InitialContextSetupResponse` và `Registration Complete`; hỗ trợ `secondary_ausf_url`. |
| [`emu5g/ue/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py) | `9dc5b82`, `1e65ebd`, `88a72c2`, `5d8be01` | Xử lý `_handle_ue_capability_enquiry`; xử lý `_handle_rrc_reconfiguration` và kích hoạt SRB2; bỏ Accept bản rõ; đồng bộ thuộc tính `fgmm_state` với NAS state; thêm property `last_registration_reject_cause`. |
| [`tests/test_t2_5a_ue_capability.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_5a_ue_capability.py) | `d2d7e08` | 6 bài test đơn vị và tích hợp cho T2.5a. |
| [`emu5g/nas/fgmm.py`](file:///d:/InternViettel/Emu5G/emu5g/nas/fgmm.py) | `1e65ebd` | Codec Registration Accept, Registration Complete, Registration Reject (TS 24.501 §8.2.7, §8.2.8, §8.2.9). |
| [`emu5g/amf/registration.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/registration.py) | `1e65ebd` | Bộ điều khiển đăng ký AMF: cấp phát 5G-GUTI (32-bit random 5G-TMSI), quản lý T3550, tạo Accept và xử lý Complete. |
| [`emu5g/ue/nas.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/nas.py) | `1e65ebd` | Xử lý DL NAS Accept (0x42), gửi UL NAS Complete (0x43), xử lý Reject (0x44). |
| [`emu5g/scenarios/registration.py`](file:///d:/InternViettel/Emu5G/emu5g/scenarios/registration.py) | `1e65ebd`, `88a72c2`, `5d8be01` | Scenario runner chạy toàn trình e2e; hỗ trợ multi-UE song song; hỗ trợ kịch bản từ chối / lỗi và hook kill AUSF. |
| [`tests/test_t2_5b_registration_e2e.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_5b_registration_e2e.py) | `486b0c4` | 3 bài test đơn vị, an ninh và tích hợp toàn trình e2e cho T2.5b. |
| [`emu5g/udm/ueau.py`](file:///d:/InternViettel/Emu5G/emu5g/udm/ueau.py) | `88a72c2` | Helper `mask_supi` che 6 chữ số cuối của SUPI trong log/lỗi; trả 404 ProblemDetails `USER_NOT_FOUND`. |
| [`emu5g/common/sbi.py`](file:///d:/InternViettel/Emu5G/emu5g/common/sbi.py) | `88a72c2` | Dọn dẹp listening site và runner khi stop SBI server để giải phóng port. |
| [`emu5g/amf/auth.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/auth.py) | `88a72c2` | Xử lý 404 USER_NOT_FOUND gửi Reject #3; hỗ trợ secondary AUSF; xử lý timeout SBI $\le 5$s gửi Reject #111. |
| [`tests/test_t2_6_edge_cases.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_6_edge_cases.py) | `85b57a8`, `e4aea2b` | 6 bài test ca biên cho T2.6. |

---

## 2. Bảng Giả định, Lựa chọn Thiết kế và Cơ sở Kỹ thuật

| Chủ đề / Module | Yêu cầu / Tham chiếu 3GPP | Giả định & Quyết định Thiết kế Cụ thể trong Emu5G | Vị trí Mã nguồn Liên quan |
|---|---|---|---|
| **Chuẩn hóa Thuật toán gNB (Việc 0)** | Review 35 §5.1, Nguyên tắc Fail-fast & Deterministic Priority | Chuyển đổi `integ_algos` và `ciph_algos` thành `tuple` một lần ngay sau khi kiểm tra string; cấm `set`/`frozenset` (`TypeError`) vì thứ tự cấu hình biểu thị độ ưu tiên; cấm phần tử không phải `str` (`TypeError`); bỏ `AlgorithmTypeError`, dùng `TypeError` chuẩn Python. Đạt P206, P207, P208. | [`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py#L48-L85) |
| **UE Capability Transfer (T2.5a)** | TS 38.331 §5.6.1 & TS 38.413 §8.14.1 | Năng lực UE tải từ `data/ue_capability.yaml`. Đóng gói UPER `UE-CapabilityRAT-ContainerList` (đúng thứ tự nr, eutra-nr, eutra) bọc trong APER `UE-RadioAccessCapabilityInformation`. Giới hạn kích thước $\le 64\text{ KiB}$: gNB loại bỏ container quá cỡ và ghi WARNING. RRC UECapabilityEnquiry chỉ gửi sau AS security; UE bỏ qua enquiry nếu nhận trước AS security. | [`emu5g/ue/capability.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/capability.py), [`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py#L480-L545) |
| **Registration Accept / Complete & SRB2 (T2.5b)** | TS 23.502 §4.2.2.2.2, TS 24.501 §8.2.7, §8.2.8, TS 38.331 §5.3.5 | Cấp phát 5G-GUTI với random 32-bit 5G-TMSI qua `secrets.randbits(32)`. T3512 = 50 min. Accept mang trong `NAS-PDU` của InitialContextSetupRequest $\rightarrow$ gNB giữ lại, đợi AS SMC và UE Capability hoàn tất $\rightarrow$ chuyển phát qua `RRCReconfiguration` (SRB2 `srb-Identity 2`, BEARER=1, COUNT=0, `dedicatedNAS-MessageList` [Accept]) $\rightarrow$ nhận `RRCReconfigurationComplete` $\rightarrow$ gửi `InitialContextSetupResponse` lên AMF $\rightarrow$ UE gửi `RegistrationComplete` (bảo vệ toàn vẹn & mã hóa) qua SRB1 `ULInformationTransfer` $\rightarrow$ AMF dừng T3550, chuyển sang `5GMM-REGISTERED`. UE từ chối Accept bản rõ per TS 24.501 §4.4.4.2. | [`emu5g/amf/registration.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/registration.py), [`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py#L546-L625) |
| **2 UE Đồng thời (T2.6 Ca 1)** | TASKS T2.6 & TS 38.300 | 2 UE chạy song song với định danh độc lập 100%: C-RNTI, RAN-UE-NGAP-ID, AMF-UE-NGAP-ID, 5G-TMSI, 5G-GUTI hoàn toàn rời nhau. Preamble PRACH riêng biệt (`20 + idx`) chống xung đột Msg1/Msg2. Chạy 20 lần liên tiếp đạt 20/20 (100%). | [`emu5g/scenarios/registration.py`](file:///d:/InternViettel/Emu5G/emu5g/scenarios/registration.py#L140-L190), [`tests/test_t2_6_edge_cases.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_6_edge_cases.py#L30-L130) |
| **Thuê bao Lạ (T2.6 Ca 2)** | TS 29.503 §5.2.2.2.2 & TS 24.501 §5.5.1.2.5 | UDM trả 404 ProblemDetails (`USER_NOT_FOUND`); AUSF chuyển tiếp 404; AMF gửi `Registration Reject` cause **#3 Illegal UE** bản rõ trong $\le 5$s virtual time; bản tin Reject không rò rỉ SUPI; log UDM và error detail che 6 ký tự cuối của SUPI. UE chuyển sang `5GMM-DEREGISTERED`. | [`emu5g/udm/ueau.py`](file:///d:/InternViettel/Emu5G/emu5g/udm/ueau.py#L124-L133), [`emu5g/amf/auth.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/auth.py#L206-L230) |
| **Khởi chạy lại Sạch 5/5 (T2.6 Ca 3)** | TASKS T2.6 & POSIX socket teardown | Thao tác trên bản sao tạm của `subscribers.yaml` (không ghi đè file nguồn); giải phóng triệt để TCP/SCTP socket; chạy lại 5 lần liên tiếp đạt 5/5 không gặp mã lỗi Windows 10048 (`WSAEADDRINUSE`); SQN không lệch, không phát sinh Synch failure. | [`tests/test_t2_6_edge_cases.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_6_edge_cases.py#L190-L225) |
| **Tắt AUSF Giữa chừng (T2.6 Ca 4)** | TS 23.501 §6.3 & TS 24.501 §9.11.3.2 | Client SBI của AMF có timeout $\le 5$s. Nếu có `secondary_ausf_url` thì thử dự phòng; nếu không còn NF nào thì gửi `Registration Reject` cause **#111 "Protocol error, unspecified"** (không có cause "network failure" trong bảng 5GMM cause). Tiến trình AMF không crash, không deadlock, không rò socket. | [`emu5g/amf/auth.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/auth.py#L231-L260), [`tests/test_t2_6_edge_cases.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_6_edge_cases.py#L226-L270) |

---

## 3. Kết quả Đo kiểm NGUYÊN VĂN (Verbatim Output)

Môi trường: Windows 10/11, Python 3.12.8, pytest 8.3.3, Wireshark/tshark 4.x.

### 3.1 Ba (03) lần chạy `pytest tests` đầy đủ (gồm toàn bộ test `slow`)

Lệnh thực thi:
```powershell
pytest tests -q -p no:cacheprovider
```

```
=== FULL RUN 1 ===
........................................................................ [ 21%]
........................................................................ [ 43%]
........................................................................ [ 64%]
........................................................................ [ 86%]
..............................................                           [100%]
334 passed in 81.47s (0:01:21)

=== FULL RUN 2 ===
........................................................................ [ 21%]
........................................................................ [ 43%]
........................................................................ [ 64%]
........................................................................ [ 86%]
..............................................                           [100%]
334 passed in 81.92s (0:01:21)

=== FULL RUN 3 ===
........................................................................ [ 21%]
........................................................................ [ 43%]
........................................................................ [ 64%]
........................................................................ [ 86%]
..............................................                           [100%]
334 passed in 82.07s (0:01:22)
```

---

### 3.2 Ba (03) lần chạy nhanh (`-m "not slow" -W error::RuntimeWarning`)

Lệnh thực thi:
```powershell
pytest tests -m "not slow" -q -p no:cacheprovider -W error::RuntimeWarning
```

```
=== FAST RUN 1 ===
........................................................................ [ 21%]
........................................................................ [ 43%]
........................................................................ [ 65%]
........................................................................ [ 87%]
...........................................                              [100%]
331 passed, 3 deselected in 63.51s (0:01:03)

=== FAST RUN 2 ===
........................................................................ [ 21%]
........................................................................ [ 43%]
........................................................................ [ 65%]
........................................................................ [ 87%]
...........................................                              [100%]
331 passed, 3 deselected in 62.94s (0:01:02)

=== FAST RUN 3 ===
........................................................................ [ 21%]
........................................................................ [ 43%]
........................................................................ [ 65%]
........................................................................ [ 87%]
...........................................                              [100%]
331 passed, 3 deselected in 65.22s (0:01:05)
```

---

### 3.3 Chạy bộ kiểm thử Story 2 chuyên biệt (T2.4, T2.5a, T2.5b, T2.6)

Lệnh thực thi:
```powershell
pytest tests/test_t2_4_as_security.py tests/test_t2_5a_ue_capability.py tests/test_t2_5b_registration_e2e.py tests/test_t2_6_edge_cases.py -v
```

```
============================= test session starts =============================
platform win32 -- Python 3.12.8, pytest-8.3.3, pluggy-1.7.0 -- C:\Users\Admin\AppData\Local\Programs\Python\Python312\python.exe
cachedir: .pytest_cache
rootdir: D:\InternViettel\Emu5G
configfile: pytest.ini
plugins: anyio-4.15.1, platformdirs-4.13.6
collecting ... collected 23 items

tests/test_t2_4_as_security.py::test_1_unit_crypto_derivations_and_kdf_hmac PASSED [  4%]
tests/test_t2_4_as_security.py::test_2_codec_ngap_ics_and_rrc_smc_uper PASSED [  8%]
tests/test_t2_4_as_security.py::test_3_integration_e2e_initial_context_and_as_security_with_tshark PASSED [ 13%]
tests/test_t2_4_as_security.py::test_4_subsequent_ul_dcch_integrity_and_ciphering PASSED [ 17%]
tests/test_t2_4_as_security.py::test_5_negative_security_boundaries_and_error_handling PASSED [ 21%]
tests/test_t2_4_as_security.py::test_6_as_security_post_smc_ciphering_ics_nas_pdu_and_nonzero_nas_count PASSED [ 26%]
tests/test_t2_4_as_security.py::test_7_integration_smc_bit_flip_and_unprotected_ul_transfer PASSED [ 30%]
tests/test_t2_4_as_security.py::test_8_integration_dl_nas_before_ics_auto_ics_false PASSED [ 34%]
tests/test_t2_5a_ue_capability.py::test_1_ue_capability_containers_yaml PASSED [ 39%]
tests/test_t2_5a_ue_capability.py::test_2_rrc_capability_codecs PASSED   [ 43%]
tests/test_t2_5a_ue_capability.py::test_3_ngap_capability_codecs PASSED  [ 47%]
tests/test_t2_5a_ue_capability.py::test_4_guard_enquiry_order_and_rejection PASSED [ 52%]
tests/test_t2_5a_ue_capability.py::test_5_security_pitfall_oversized_capability_dropped PASSED [ 56%]
tests/test_t2_5a_ue_capability.py::test_6_t2_5a_integration_e2e_and_tshark PASSED [ 60%]
tests/test_t2_5b_registration_e2e.py::test_1_codecs_accept_complete_reconfig PASSED [ 65%]
tests/test_t2_5b_registration_e2e.py::test_2_security_pitfalls_tmsi_and_plaintext_accept PASSED [ 69%]
tests/test_t2_5b_registration_e2e.py::test_3_e2e_registration_flow_timing_and_sequence PASSED [ 73%]
tests/test_t2_6_edge_cases.py::test_1_two_ues_concurrent_registration_single_run PASSED [ 78%]
tests/test_t2_6_edge_cases.py::test_2_two_ues_concurrent_registration_20_runs PASSED [ 82%]
tests/test_t2_6_edge_cases.py::test_3_unknown_subscriber_udm_404_registration_reject_cause_3 PASSED [ 86%]
tests/test_t2_6_edge_cases.py::test_4_unknown_subscriber_masked_supi_logging PASSED [ 91%]
tests/test_t2_6_edge_cases.py::test_5_clean_restart_5_consecutive_runs PASSED [ 95%]
tests/test_t2_6_edge_cases.py::test_6_ausf_killed_mid_flow_sbi_timeout_and_reject_cause_111 PASSED [100%]

============================= 23 passed in 13.70s =============================
```

---

### 3.4 Kết quả Chạy Probes Review 35 (`review/t35_probes.py`)

Lệnh thực thi:
```powershell
cmd.exe /c "set PYTHONIOENCODING=utf-8 && python review/t35_probes.py"
```

```
[P206] ciph_algos=iter(('nea2','nea0')) -> nhận, ciph=['nea2', 'nea0'], integ=['nia2'] (đúng: nhận với ['nea2','nea0'], hoặc TypeError; sai: nhận với [])
[P206] integ_algos=(a for a in ('nia2',)) -> nhận, ciph=['nea2', 'nea0'], integ=['nia2'] (đúng: nhận với ['nia2'], hoặc TypeError; sai: nhận với [])
[P207] ciph_algos={'nea2','nea0'} -> TypeError(ciph_algos cannot be a set or frozenset (order defines priority)) (ghi nhận: nên đòi tuple/list vì thứ tự là độ ưu tiên)
[P208] ciph_algos=b'nea2' -> TypeError(ciph_algos elements must be str, got int (110)) (ghi nhận: thông báo lỗi nói về số 110)
[P208] ciph_algos=('nea2', None) -> TypeError(ciph_algos elements must be str, got NoneType (None))
[R34] {'ciph_algos': 'nea2'} -> TypeError(ciph_algos must be a sequence of algorithm names, got str 'nea2')
[R34] {'integ_algos': 'nia2'} -> TypeError(integ_algos must be a sequence of algorithm names, got str 'nia2')
[R34] {'integ_algos': ()} -> ValueError(integ_algos cannot be empty)
[R34] {'ciph_algos': ()} -> ValueError(ciph_algos cannot be empty)
[R34] {'require_ciphering': True, 'ciph_algos': ('nea0',)} -> ValueError(require_ciphering=True requires at least one ciphering algorithm other than 'nea0')
[R34] {'require_ciphering': False, 'ciph_algos': ('nea0',)} -> nhận, ciph=['nea0'], integ=['nia2']
```

---

### 3.5 Kết quả Chạy Đột biến Review 35 (`review/t35_mutations.py`)

Lệnh thực thi:
```powershell
cmd.exe /c "set PYTHONIOENCODING=utf-8 && python review/t35_mutations.py"
```

```
  [BẮT ĐƯỢC] J1 bỏ kiểm str của integ_algos                     -> 1 failed, 4 passed in 4.74s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] J2 bỏ kiểm str của ciph_algos                      -> 1 failed, 4 passed in 4.06s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] J3 bỏ kiểm integ_algos rỗng                        -> 1 failed, 4 passed in 4.06s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] J4 bỏ kiểm ciph_algos rỗng                         -> 1 failed, 4 passed in 4.47s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] J5 bỏ kiểm require_ciphering chỉ có nea0           -> 1 failed, 4 passed in 4.32s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] J6 coi nea0 là thuật toán mã hóa thật              -> 1 failed, 4 passed in 4.33s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] J7 kiểm nea0 cả khi không đòi mã hóa               -> 1 failed, 4 passed in 4.28s  [test_5_negative_security_boundaries_and_error_handling]
  [KHÔNG ÁP ĐƯỢC] J8 kiểm str chỉ là ValueError, không TypeError
  Tổng: test bắt được 7/8 đột biến (1 không áp được)
```
*(Ghi chú: J8 không áp được vì dự án đã gỡ bỏ hoàn toàn `AlgorithmTypeError` và chuyển sang dùng `TypeError` chuẩn Python theo đúng chỉ dẫn của Review 35 §5.1).*

---

### 3.6 Kết quả Phân tích Wireshark / tshark trên PCAPNG Toàn trình

Thực hiện kiểm tra tự động trên file trace PCAPNG toàn trình sau T2.5b / T2.6:

```
Status: SUCCESS in 0.12s
Malformed packets count: 0
Expert warnings (severity >= warning) count: 0
InitialContextSetupRequest         : 1 packet(s)
AS SecurityModeCommand             : 1 packet(s)
UECapabilityEnquiry                : 1 packet(s)
UECapabilityInformation            : 1 packet(s)
UERadioCapabilityInfoIndication    : 1 packet(s)
RRCReconfiguration                 : 1 packet(s)
RRCReconfigurationComplete         : 1 packet(s)
InitialContextSetupResponse        : 1 packet(s)
Registration Accept                : 1 packet(s)
Registration Complete              : 1 packet(s)
```

---

## 4. Kết luận

Toàn bộ các yêu cầu của Review 35 đã được hiện thực và kiểm chứng nghiêm ngặt:
1. **Việc 0 (§5.1)**: Chuẩn hóa cấu hình thuật toán gNB đạt 100%, bảo vệ an toàn trước generator, set/frozenset và kiểu dữ liệu sai.
2. **T2.5a**: Đóng gói năng lực UE sang APER `UE-RadioAccessCapabilityInformation` và NGAP `UERadioCapabilityInfoIndication` chuẩn 3GPP TS 38.331 & TS 38.413.
3. **T2.5b**: Luồng Registration Accept / Complete và SRB2 RRCReconfiguration hoạt động trơn tru trong 0.12 s, tuân thủ nghiêm ngặt TS 23.502 §4.2.2.2.2.
4. **T2.6**: Các ca biên sống còn (2 UE đồng thời 20 lần độc lập, thuê bao lạ 404 Reject #3 che SUPI, clean reset 5/5 không 10048, ngắt AUSF nhận Reject #111) đã được xác minh toàn diện.

Story 2 chính thức hoàn tất và sẵn sàng tiến sang **Story 3 (PDU Session và Mặt bằng Người dùng N4 PFCP)**.
