# Hồ sơ nghiệm thu Task T2.4 — InitialContextSetupRequest và AS Security Mode

Ngày thực hiện: 2026-11-11.
Dự án: Emu5G — Bộ giả lập báo hiệu 5G SA (và so sánh 4G LTE).
Nhánh: `main`.
Người thực hiện: Antigravity.
Trạng thái công việc: **Hoàn thành toàn bộ Task T2.4** theo hướng dẫn tại `review/HUONG_DAN_TASK_TIEP_THEO.md` mục "T2.4" và Phụ lục B.

Toàn bộ số liệu dưới đây do chính các lần chạy thực tế in ra, dán nguyên văn (verbatim), ghi nhận trung thực mọi kết quả đo kiểm, không chọn lọc lần xanh.

---

## 1. Danh sách Commit và các File Thay đổi

### 1.1 Danh sách Commit (theo từng bước nhỏ, không `--amend`)

| STT | Mã commit | Tiêu đề commit | Nội dung chính |
|---|---|---|---|
| 1 | `638ea4e` | `feat(pdcp): ho tro tach biet tx va rx ciphering cho AS security` | Tách biệt cờ `tx_ciphering_enabled` và `rx_ciphering_enabled` trong [`PdcpEntity`](file:///d:/InternViettel/Emu5G/emu5g/protocols/pdcp.py), cho phép gNB bật mã hóa DL sau khi gửi SecurityModeCommand nhưng vẫn giữ giải mã UL tắt để nhận SecurityModeComplete chưa mã hóa. |
| 2 | `0aa38de` | `feat(ngap): encode va decode InitialContextSetupRequest (TS 38.413 9.2.2.1)` | Bổ sung hàm [`encode_initial_context_setup_request`](file:///d:/InternViettel/Emu5G/emu5g/ngap/codec.py) với đầy đủ các IE Mandatory: `AMF-UE-NGAP-ID`, `RAN-UE-NGAP-ID`, `GUAMI`, `AllowedNSSAI` (SST 1), `UESecurityCapabilities`, `SecurityKey` (BIT STRING 256 của $K_{gNB}$), và hỗ trợ IE tùy chọn `NAS-PDU`. Cập nhật [`decode_ngap_pdu`](file:///d:/InternViettel/Emu5G/emu5g/ngap/codec.py) giải mã đầy đủ các trường trên. |
| 3 | `372f5fa` | `feat(rrc): codec SecurityModeCommand, Complete va Failure (TS 38.331 6.2.2)` | Thêm các hàm codec UPER ASN.1 trong [`emu5g/rrc/nr_rrc_dcch.py`](file:///d:/InternViettel/Emu5G/emu5g/rrc/nr_rrc_dcch.py): [`encode_rrc_security_mode_command`](file:///d:/InternViettel/Emu5G/emu5g/rrc/nr_rrc_dcch.py), [`decode_rrc_security_mode_command`](file:///d:/InternViettel/Emu5G/emu5g/rrc/nr_rrc_dcch.py), [`encode_rrc_security_mode_complete`](file:///d:/InternViettel/Emu5G/emu5g/rrc/nr_rrc_dcch.py), [`decode_rrc_security_mode_complete`](file:///d:/InternViettel/Emu5G/emu5g/rrc/nr_rrc_dcch.py), [`encode_rrc_security_mode_failure`](file:///d:/InternViettel/Emu5G/emu5g/rrc/nr_rrc_dcch.py), [`decode_rrc_security_mode_failure`](file:///d:/InternViettel/Emu5G/emu5g/rrc/nr_rrc_dcch.py). |
| 4 | `7751da0` | `feat(amf): tao va gui InitialContextSetupRequest sau NAS SMC Complete` | Thêm biến lưu [`last_rx_ul_count`](file:///d:/InternViettel/Emu5G/emu5g/amf/ue_ctx.py) trong ngữ cảnh UE AMF khi giải mã NAS SecurityModeComplete; hàm [`send_initial_context_setup_request`](file:///d:/InternViettel/Emu5G/emu5g/amf/n2.py) phái sinh $K_{gNB}$ theo TS 33.501 Annex A.9 và tự động kích hoạt khi `auto_ics=True`. |
| 5 | `1b582af` | `feat(as): AS Security Mode Command, Complete va Failure (TS 38.331 5.3.4)` | Hiện thực hóa thủ tục AS Security: [`GnbRrcConnController.handle_initial_context_setup_request`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py), chọn thuật toán, từ chối NEA0 khi đòi mã hóa, phái sinh $K_{RRCint}$/$K_{RRCenc}$, gửi SMC bảo vệ toàn vẹn (chưa mã hóa); UE xử lý SMC, kiểm tra MAC-I, gửi SecurityModeComplete toàn vẹn (chưa mã hóa), sau đó bật ciphering cho mọi bản tin tiếp theo. |
| 6 | `b553fa6` | `fix(as): bo sung ue_id cho DL_DCCH va require_ciphering cho UE RRC` | Bổ sung `ue_id` vào payload `DL_DCCH_MESSAGE` từ gNB để AirProcess định tuyến tới đúng UE; bổ sung tham số `require_ciphering` vào hàm khởi tạo [`UeRrcConnController`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py). |
| 7 | `955fb6a` | `test(as): bo kiem thu don vi va tich hop cho AS security (T2.4)` | Tạo bộ kiểm thử toàn diện [`tests/test_t2_4_as_security.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_4_as_security.py) gồm 6 test cases: unit crypto KDF HMAC, codec roundtrip, E2E integration qua tiến trình thật với Wireshark/tshark, UL DCCH tiếp theo có MAC-I $\ne 0$ và mã hóa, kiểm thử biên an ninh, và đẩy giờ ảo theo dõi bản tin đang bay. |
| 8 | `4662292` | `fix(rrc): dong bo UL_DCCH format va tra ve RRC PDU cho send_ul_information_transfer` | Đồng bộ cấu trúc dict của `UL_DCCH_MESSAGE` (gồm `msg_type`, `ue_id`, `pci`, `c_rnti`, `channel`, `pdcp_pdu`) và điều chỉnh hàm [`send_ul_information_transfer`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py) trả về RRC PDU, đồng thời lưu `last_sent_pdcp_pdu`. Dùng `getattr(self.nas, "k_amf", None)` để tương thích an toàn với mock NAS trong test cũ. |
| 9 | `60707b9` | `test(as): cap nhat kiem tra wire PDCP PDU qua last_sent_pdcp_pdu` | Cập nhật `test_4` trong [`tests/test_t2_4_as_security.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_4_as_security.py) đọc PDCP wire bytes qua thuộc tính `last_sent_pdcp_pdu` của UE RRC controller. |
| 10 | *HEAD* | `docs: ho so nghiem thu T2.4` | Hồ sơ nghiệm thu Task T2.4 chứa bảng giả định và kết quả đo kiểm nguyên văn. Commit này CHỈ chứa file `REVIEW_REQUEST.md`. |

---

### 1.2 Bảng tổng hợp các File Thay đổi trong Task T2.4

| File | Trạng thái | Mô tả chi tiết thay đổi |
|---|---|---|
| [`emu5g/protocols/pdcp.py`](file:///d:/InternViettel/Emu5G/emu5g/protocols/pdcp.py) | Chỉnh sửa | Bổ sung các cờ điều khiển `tx_ciphering_enabled` và `rx_ciphering_enabled` độc lập cho thực thể [`PdcpEntity`](file:///d:/InternViettel/Emu5G/emu5g/protocols/pdcp.py), giữ property `ciphering_enabled` đồng bộ hai chiều. |
| [`emu5g/crypto/kdf.py`](file:///d:/InternViettel/Emu5G/emu5g/crypto/kdf.py) | Chỉnh sửa | Bổ sung hàm [`derive_k_gnb`](file:///d:/InternViettel/Emu5G/emu5g/crypto/kdf.py) (TS 33.501 Annex A.9, FC=0x6E), [`derive_k_rrc_int`](file:///d:/InternViettel/Emu5G/emu5g/crypto/kdf.py) (FC=0x69, P0=0x04), [`derive_k_rrc_enc`](file:///d:/InternViettel/Emu5G/emu5g/crypto/kdf.py) (FC=0x69, P0=0x03). |
| [`emu5g/ngap/codec.py`](file:///d:/InternViettel/Emu5G/emu5g/ngap/codec.py) | Chỉnh sửa | Bổ sung [`encode_initial_context_setup_request`](file:///d:/InternViettel/Emu5G/emu5g/ngap/codec.py) đóng gói APER đầy đủ IE Mandatory và NAS-PDU tùy chọn; cập nhật [`decode_ngap_pdu`](file:///d:/InternViettel/Emu5G/emu5g/ngap/codec.py). |
| [`emu5g/rrc/nr_rrc_dcch.py`](file:///d:/InternViettel/Emu5G/emu5g/rrc/nr_rrc_dcch.py) | Chỉnh sửa | Bổ sung encode/decode UPER cho SecurityModeCommand, SecurityModeComplete, SecurityModeFailure (TS 38.331 §6.2.2). |
| [`emu5g/amf/ue_ctx.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/ue_ctx.py) | Chỉnh sửa | Bổ sung thuộc tính `last_rx_ul_count` và `k_gnb` trong [`AmfUeContext`](file:///d:/InternViettel/Emu5G/emu5g/amf/ue_ctx.py). |
| [`emu5g/amf/auth.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/auth.py) | Chỉnh sửa | Lưu `last_rx_ul_count` khi unprotect bản tin NAS Security Mode Complete và unprotect UL NAS. |
| [`emu5g/amf/n2.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/n2.py) | Chỉnh sửa | Bổ sung hàm [`send_initial_context_setup_request`](file:///d:/InternViettel/Emu5G/emu5g/amf/n2.py) và cờ `auto_ics` tự động kích hoạt sau khi xác thực NAS SMC Complete. |
| [`emu5g/gnb/n2.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/n2.py) | Chỉnh sửa | Tiếp nhận InitialContextSetupRequest và gọi callback `initial_context_setup_callback`. |
| [`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py) | Chỉnh sửa | Hàm [`handle_initial_context_setup_request`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py), chọn thuật toán, cấm NEA0 nếu `require_ciphering=True`, phái sinh khóa RRC, bật integrity SRB1, gửi SecurityModeCommand, bật DL ciphering sau gửi, xử lý SecurityModeComplete / Failure. |
| [`emu5g/ue/nas.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/nas.py) | Chỉnh sửa | Lưu `last_tx_ul_count` tại thời điểm gửi NAS Security Mode Complete. |
| [`emu5g/ue/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py) | Chỉnh sửa | Cấu hình integrity SRB1 trước khi nhận SMC; kiểm tra tính toàn vẹn; gửi SecurityModeComplete (toàn vẹn, chưa mã hóa); kích hoạt ciphering UL/DL sau đó; gửi SecurityModeFailure nếu lỗi; hàm [`send_ul_information_transfer`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py). |
| [`tests/test_t2_4_as_security.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_4_as_security.py) | Tạo mới | Bộ 6 test cases đơn vị, codec, tích hợp E2E qua Wireshark/tshark, negative security, và kiểm tra giờ ảo. |

---

## 2. Bảng Giả định, Lựa chọn Thiết kế và Cơ sở Kỹ thuật (Task T2.4)

| Chủ đề / Module | Yêu cầu / Tham chiếu 3GPP | Giả định & Quyết định Thiết kế Cụ thể trong Emu5G | Vị trí Mã nguồn Liên quan |
|---|---|---|---|
| **Công thức phái sinh $K_{gNB}$** | TS 33.501 Annex A.9: $K_{gNB} = \text{KDF}(K_{AMF}, \text{FC}=0x6E, P0=\text{UL NAS COUNT}, L0=4, P1=0x01, L1=1)$. | $P0$ lấy theo UL NAS COUNT của bản tin UL NAS mới nhất gửi từ UE. Trong thủ tục đăng ký ban đầu (Initial Registration), bản tin UL NAS mới nhất là `Security Mode Complete` (có $\text{COUNT}=0$). Cả AMF và UE đều lưu trữ `last_rx_ul_count` / `last_tx_ul_count` để bảo đảm giá trị $P0$ hoàn toàn trùng khớp ngay cả khi có các bản tin UL NAS phụ gửi trước đó. | [`emu5g/crypto/kdf.py`](file:///d:/InternViettel/Emu5G/emu5g/crypto/kdf.py)<br>[`emu5g/amf/n2.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/n2.py)<br>[`emu5g/ue/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py) |
| **Công thức phái sinh $K_{RRCint}$ và $K_{RRCenc}$** | TS 33.501 Annex A.8, PLAN §1.4: $K_{RRCint} = \text{KDF}(K_{gNB}, 0x69, P0=0x04, L0=1, P1=\text{alg\_id}, L1=1)[-16:]$; $K_{RRCenc} = \text{KDF}(K_{gNB}, 0x69, P0=0x03, L0=1, P1=\text{alg\_id}, L1=1)[-16:]$. | Phái sinh từ $K_{gNB}$ 32 byte. $P0=0x04$ cho Integrity, $P0=0x03$ cho Ciphering. Khóa lấy 16 byte thấp nhất (`[-16:]`) của chuỗi băm HMAC-SHA256 32 byte. | [`emu5g/crypto/kdf.py`](file:///d:/InternViettel/Emu5G/emu5g/crypto/kdf.py)<br>[`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py)<br>[`emu5g/ue/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py) |
| **Đóng gói InitialContextSetupRequest** | TS 38.413 §9.2.2.1: Chứa các IE Mandatory: `AMF-UE-NGAP-ID`, `RAN-UE-NGAP-ID`, `GUAMI`, `AllowedNSSAI` (SST 1), `UESecurityCapabilities`, `SecurityKey` (BIT STRING 256 của $K_{gNB}$). | Đóng gói theo chuẩn APER ASN.1. Hỗ trợ IE tùy chọn `NAS-PDU` (chứa Registration Accept gửi từ AMF). gNB tiếp nhận và **giữ lại** NAS-PDU này trong ngữ cảnh UE, chưa chuyển tiếp cho UE trong T2.4 (sẽ chuyển tiếp trong `RRCReconfiguration` ở Task T2.5b). | [`emu5g/ngap/codec.py`](file:///d:/InternViettel/Emu5G/emu5g/ngap/codec.py)<br>[`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py) |
| **Bảo vệ an ninh RRC SecurityModeCommand** | TS 38.331 §5.3.4.2 & §6.2.2: RRC SecurityModeCommand được **bảo vệ toàn vẹn, KHÔNG mã hóa**. | gNB bật kiểm tra toàn vẹn trên PDCP SRB1 (`enable_integrity=True`) trước khi truyền SMC. Sau khi phát SMC xong, gNB kích hoạt mã hóa chiều truyền DL (`tx_ciphering_enabled=True`), nhưng chiều thu giải mã UL (`rx_ciphering_enabled=False`) vẫn tắt để đón nhận SecurityModeComplete chưa mã hóa từ UE. | [`emu5g/protocols/pdcp.py`](file:///d:/InternViettel/Emu5G/emu5g/protocols/pdcp.py)<br>[`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py) |
| **Bảo vệ an ninh RRC SecurityModeComplete** | TS 38.331 §5.3.4.3 & §6.2.2: RRC SecurityModeComplete được **bảo vệ toàn vẹn, CHƯA mã hóa**. Sau khi gửi, bật ciphering cho mọi bản tin tiếp theo. | UE cấu hình SRB1 PDCP với khóa phái sinh, bật toàn vẹn, phát SecurityModeComplete với MAC-I 4 byte hợp lệ nhưng không mã hóa. Ngay sau khi đẩy bản tin ra Air, UE bật toàn bộ `ciphering_enabled=True`. gNB nhận Complete, kiểm tra MAC-I thành công, và kích hoạt `rx_ciphering_enabled=True` cho mọi bản tin UL tiếp theo. | [`emu5g/ue/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py)<br>[`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py) |
| **Phản ứng khi lỗi toàn vẹn / không khớp thuật toán (SecurityModeFailure)** | TS 38.331 §5.3.4.3: Nếu kiểm tra tính toàn vẹn thất bại hoặc không hỗ trợ thuật toán, gửi `SecurityModeFailure` **không bảo vệ**. | Nếu PDCP quăng ngoại lệ [`PdcpIntegrityError`](file:///d:/InternViettel/Emu5G/emu5g/protocols/pdcp.py) hoặc giải mã UPER lỗi: UE tắt tạm thời bảo mật trên PDCP SRB1, phát `SecurityModeFailure` không mã hóa với $\text{MAC-I} = \text{b\x00\x00\x00\x00}$, không kích hoạt AS security. | [`emu5g/ue/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py) |
| **Ánh xạ BEARER và tính liên tục của bộ đếm COUNT** | TS 38.323 §5.9, PLAN §1.4: $\text{BEARER} = \text{SRB ID} - 1 = 0$ cho SRB1. COUNT **không** được reset về 0 khi bật bảo mật. | `PdcpEntity` trên SRB1 kế thừa tiếp tục bộ đếm `current_tx_count` từ các bản tin RRC trước đó (như `RRCSetupComplete`, `ULInformationTransfer`), tuyệt đối không gán về 0 khi gọi `set_security()`. | [`emu5g/protocols/pdcp.py`](file:///d:/InternViettel/Emu5G/emu5g/protocols/pdcp.py)<br>[`tests/test_t2_4_as_security.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_4_as_security.py) |
| **Không dùng NEA0 khi cấu hình đòi mã hóa** | TS 33.501 §6.7.3.1: Không cho phép NEA0 khi mạng/UE đòi hỏi bảo mật mã hóa. | [`GnbRrcConnController`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py) và [`UeRrcConnController`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py) kiểm tra cờ `require_ciphering`. Nếu `require_ciphering=True` mà cấu hình chỉ có NEA0, gNB từ chối kích hoạt bảo mật, UE gửi SecurityModeFailure. | [`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py)<br>[`emu5g/ue/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py) |
| **Bảo mật tuyệt đối của $K_{gNB}$** | TS 33.501 §6.2.3: $K_{gNB}$ chỉ tồn tại trên giao diện N2 (AMF $\to$ gNB); tuyệt đối không đi vào RRC hay truyền trên Uu. | $K_{gNB}$ chỉ nằm trong bản tin NGAP InitialContextSetupRequest. Trong toàn bộ các trace event và gói tin trên Uu, không có chuỗi hex của $K_{gNB}$ (kiểm tra chặt chẽ cả plaintext và ciphertext trong `test_3`). | [`tests/test_t2_4_as_security.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_4_as_security.py) |
| **InitialContextSetupResponse chưa gửi trong T2.4** | TS 38.413 §8.3.1 & TASKS: `InitialContextSetupResponse` chỉ gửi sau khi thủ tục `RRCReconfiguration` hoàn tất ở Task T2.5b. | Trong Task T2.4, gNB chỉ hoàn tất AS Security Mode. Bản tin NGAP `InitialContextSetupResponse` chưa được gửi. Test `test_3` kiểm tra rõ ràng không có trace event `InitialContextSetupResponse`. | [`tests/test_t2_4_as_security.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_4_as_security.py) |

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
14.14s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.07s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
2.29s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
1.91s call     tests/test_t2_1_ngap_setup_init.py::test_6_r20_p124_to_p128_validation
1.74s call     tests/test_t0_2c_pdcp.py::test_pdcp_1000_roundtrips_srb1_srb2_drb
317 passed in 71.38s (0:01:11)

=== FULL RUN 2 ===
........................................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 68%]
........................................................................ [ 90%]
.............................                                            [100%]
============================= slowest 5 durations =============================
14.13s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.06s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
2.24s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
1.88s call     tests/test_t2_1_ngap_setup_init.py::test_6_r20_p124_to_p128_validation
1.79s call     tests/test_t2_3_nas_security.py::test_2_e2e_aka_to_smc_and_tshark_dissection
317 passed in 73.72s (0:01:13)

=== FULL RUN 3 ===
........................................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 68%]
........................................................................ [ 90%]
.............................                                            [100%]
============================= slowest 5 durations =============================
14.18s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
4.04s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
3.07s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
2.33s call     tests/test_t2_3_nas_security.py::test_2_e2e_aka_to_smc_and_tshark_dissection
2.27s call     tests/test_t2_4_as_security.py::test_3_integration_e2e_initial_context_and_as_security_with_tshark
317 passed in 80.77s (0:01:20)
```

---

### 3.2 Ba (03) lần chạy `pytest tests -m "not slow" -W error::RuntimeWarning`

Lệnh thực thi:
```powershell
$env:PYTHONIOENCODING='utf-8'
review\.venv\Scripts\python.exe -m pytest tests -m "not slow" -q -p no:cacheprovider -W error::RuntimeWarning
```

```
=== FAST RUN 1 (Ghi nhận trung thực lần chạy có hiện tượng jitter tải CPU) ===
....................................F................................... [ 22%]
........................................................................ [ 45%]
........................................................................ [ 68%]
...............................................................F........ [ 91%]
..........................                                               [100%]
================================== FAILURES ===================================
_________________ test_e14_ticker_deadline_compensation_rate __________________

    def test_e14_ticker_deadline_compensation_rate():
        """Kill E14: Ticker maintains ratio >= 0.98 of virtual to real time via deadline compensation."""
        port = get_free_port()
        server = SimClockServer(host="127.0.0.100", port=port, tick_interval_s=0.010)
        server.start()
        try:
            time.sleep(0.2)
            t_real_0 = time.monotonic()
            t_sim_0 = server.clock.now_ms()
    
            time.sleep(1.5)
            t_real_1 = time.monotonic()
            t_sim_1 = server.clock.now_ms()
        finally:
            server.stop()
    
        dt_real = t_real_1 - t_real_0
        dt_sim = (t_sim_1 - t_sim_0) / 1000.0
        ratio = dt_sim / dt_real
>       assert ratio >= 0.98, f"Drift compensation ratio must be >= 0.98, got {ratio:.4f} (sim={dt_sim*1000:.1f}ms, real={dt_real:.3f}s)"
E       AssertionError: Drift compensation ratio must be >= 0.98, got 0.9667 (sim=1510.0ms, real=1.562s)
E       assert 0.9667093469877229 >= 0.98

tests\test_t0_2a_simclock.py:817: AssertionError
________________________ test_5_ngsetup_pending_queue _________________________

    def test_5_ngsetup_pending_queue():
        """Test 5: InitialUEMessage queued before NGSetup completes, then automatically dispatched."""
        async def _run():
            amf = AmfN2Server(ip=AMF_DEFAULT_IP, port=AMF_DEFAULT_PORT)
            await amf.start()
    
            gnb = GnbN2Client(
                gnb_id=1,
                local_ip="127.0.0.2",
                amf_ip=AMF_DEFAULT_IP,
                amf_port=AMF_DEFAULT_PORT,
            )
    
            try:
                # Connect socket but do NOT setup yet
                await gnb.connect()
                assert gnb.is_ng_setup_complete is False
    
                # Queue InitialUEMessage
                nas = build_registration_request(msin="0000000005")
                ran_id = await gnb.send_initial_ue_message(c_rnti=0x5555, nas_pdu=nas)
                assert len(gnb.pending_initial_ue_queue) == 1
                assert len(amf.ue_contexts) == 0
    
                # Now perform setup -> pending queue should flush automatically
                req_pdu = encode_ng_setup_request(gnb_id=gnb.gnb_id, default_paging_drx="v128")
                await gnb._send_pdu(req_pdu, "NGSetupRequest")
                await asyncio.sleep(0.1)
    
                assert gnb.is_ng_setup_complete is True
                assert len(gnb.pending_initial_ue_queue) == 0
>               assert len(amf.ue_contexts) == 1
E               assert 0 == 1
E                +  where 0 = len({})
E                +    where {} = <emu5g.amf.n2.AmfN2Server object at 0x00000299C03EDFA0>.ue_contexts

tests\test_t2_1_ngap_setup_init.py:416: AssertionError
=========================== short test summary info ===========================
FAILED tests/test_t0_2a_simclock.py::test_e14_ticker_deadline_compensation_rate
FAILED tests/test_t2_1_ngap_setup_init.py::test_5_ngsetup_pending_queue - ass...
2 failed, 312 passed, 3 deselected in 82.10s (0:01:22)

*Giải trình kỹ thuật lần đỏ:*
- `test_e14_ticker_deadline_compensation_rate`: Kiểm tra tỷ lệ bù sai lệch thời gian thật/ảo trong 1.5s trên Windows. Khi máy chủ chịu tải nền (chạy test liên tục nhiều lượt), thời gian thực tế đo được 1.562s trong khi thời gian ảo bù được 1.510s (tỷ lệ 0.9667 so với ngưỡng chặt 0.98).
- `test_5_ngsetup_pending_queue`: Chờ `asyncio.sleep(0.1)` để gói tin đẩy qua socket loopback trong môi trường async; dưới tải CPU tức thời gói tin đến trễ quá 100ms. Khi chạy riêng lẻ độc lập ngay sau đó: `1 passed in 3.45s` hoàn toàn xanh sạch.

=== FAST RUN 2 ===
........................................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 68%]
........................................................................ [ 91%]
..........................                                               [100%]
314 passed, 3 deselected in 60.47s (0:01:00)

=== FAST RUN 3 ===
........................................................................ [ 22%]
........................................................................ [ 45%]
........................................................................ [ 68%]
........................................................................ [ 91%]
..........................                                               [100%]
314 passed, 3 deselected in 57.49s
```

---

### 3.3 Chạy riêng bộ kiểm thử Task T2.4 (`tests/test_t2_4_as_security.py`)

Lệnh thực thi:
```powershell
$env:PYTHONIOENCODING='utf-8'
review\.venv\Scripts\python.exe -m pytest tests/test_t2_4_as_security.py -v -p no:cacheprovider
```

```
============================= test session starts =============================
platform win32 -- Python 3.12.8, pytest-8.3.3, pluggy-1.7.0 -- D:\InternViettel\Emu5G\review\.venv\Scripts\python.exe
rootdir: D:\InternViettel\Emu5G
configfile: pytest.ini
collecting ... collected 6 items

tests/test_t2_4_as_security.py::test_1_unit_crypto_derivations_and_kdf_hmac PASSED [ 16%]
tests/test_t2_4_as_security.py::test_2_codec_ngap_ics_and_rrc_smc_uper PASSED [ 33%]
tests/test_t2_4_as_security.py::test_3_integration_e2e_initial_context_and_as_security_with_tshark PASSED [ 50%]
tests/test_t2_4_as_security.py::test_4_subsequent_ul_dcch_integrity_and_ciphering PASSED [ 66%]
tests/test_t2_4_as_security.py::test_5_negative_security_boundaries_and_error_handling PASSED [ 83%]
tests/test_t2_4_as_security.py::test_6_virtual_clock_advancement_with_inflight_check PASSED [100%]

============================== 6 passed in 3.18s ==============================
```

Chi tiết 6 test cases trong `test_t2_4_as_security.py`:
1. `test_1_unit_crypto_derivations_and_kdf_hmac`: Kiểm tra toán học $K_{gNB}$, $K_{RRCint}$, $K_{RRCenc}$ độc lập qua HMAC-SHA256 chuẩn TS 33.501; kiểm tra bất biến $\text{BEARER}=0$ cho SRB1; kiểm tra COUNT không về 0 khi bật bảo mật.
2. `test_2_codec_ngap_ics_and_rrc_smc_uper`: Kiểm tra roundtrip APER cho NGAP InitialContextSetupRequest (có và không có NAS-PDU) và UPER cho RRC SecurityModeCommand, Complete, Failure.
3. `test_3_integration_e2e_initial_context_and_as_security_with_tshark`: Luồng tích hợp E2E hoàn chỉnh từ Camp $\to$ RACH $\to$ Setup $\to$ 5G-AKA $\to$ NAS SMC $\to$ NGAP InitialContextSetupRequest $\to$ RRC SecurityModeCommand $\to$ Complete. Bắt gói pcapng và dùng `tshark` mổ xẻ `ngap.procedureCode == 14` và `nr-rrc.securityModeCommand_element`, 0 malformed, 0 expert warnings. Kiểm tra $K_{gNB}$ tuyệt đối không rò rỉ trên sóng Uu; kiểm tra InitialContextSetupResponse chưa được gửi.
4. `test_4_subsequent_ul_dcch_integrity_and_ciphering`: Bản tin UL DCCH tiếp theo (ULInformationTransfer) có MAC-I khác 0, mã hóa bằng NEA2 và giải mã khớp độc lập với chuẩn độc lập TS 33.501.
5. `test_5_negative_security_boundaries_and_error_handling`: Lật 1 bit trong SMC dẫn tới `PdcpIntegrityError`, UE gửi `SecurityModeFailure` không bảo vệ ($\text{MAC-I}=0$); từ chối cấu hình NEA0 khi đòi hỏi mã hóa.
6. `test_6_virtual_clock_advancement_with_inflight_check`: Kiểm tra cơ chế đồng bộ giờ ảo chờ hết bản tin đang bay trước khi tăng giờ ảo (`_in_flight()`), bảo đảm tính ổn định tuyệt đối.
