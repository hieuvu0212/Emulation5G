# Hồ sơ nghiệm thu Task T2.3 (cập nhật sau Review 27) — NAS Security Mode Command / Complete / Reject

Ngày thực hiện: 2026-11-09.
Dự án: Emu5G — Bộ giả lập báo hiệu 5G SA (và so sánh 4G LTE).
Nhánh: `main`.
Người thực hiện: Antigravity (Gemini 3.8 Flash).

Toàn bộ số liệu dưới đây do chính lần chạy này in ra, dán nguyên văn, không chép từ hồ sơ trước.

---

## 1. Danh sách Commit và các File Thay đổi

### 1.1 Danh sách Commit (theo đúng thứ tự Review 27 §5, không `--amend`)

| STT | Mã commit | Tiêu đề commit | Nội dung chính |
|---|---|---|---|
| 1 | `e40053d` | `fix(nas): bo ban tin tron sau khi lap bao mat` | Mục 4.1 Review 27: Thêm hàm quyết định chung `is_plain_nas_allowed(msg_type, security_active)` trong `emu5g/nas/security.py`, dùng chung tại `emu5g/ue/nas.py`, `emu5g/amf/auth.py`, `emu5g/amf/n2.py`. Sau khi đã lập bảo mật NAS (`security_active=True`), bỏ mọi bản tin 5GMM không bảo vệ (`sec_hdr == 0`) ở cả hai phía UE và AMF; danh sách miễn trừ chỉ áp dụng trước khi lập bảo mật. Bổ sung test `test_6_r27_4_1_drop_all_plain_5gmm_after_security_active_p176_p177` trong `tests/test_t2_3_nas_security.py`. |
| 2 | `998e1c2` | `fix(nas): khong reset NAS COUNT khi SMC phat lai` | Mục 4.2 Review 27: Thêm `NasSecurityContext.update_algorithms(...)` để đổi thuật toán `128-NEA2`/`128-NIA2` mà không đặt lại `ul_count`, `dl_count`, `max_rx_ul_count`, `max_rx_dl_count`. Phía UE (`UeNas`) giữ bảng ngữ cảnh theo `(ngksi, k_amf)` (`_ctx_by_ksi_kamf`); khi nhận `Security Mode Command` cùng `(ngksi, k_amf)`, dùng tiếp ngữ cảnh đó để xác thực MAC và kiểm tra chống phát lại `dl_count` (SMC phát lại có `COUNT <= max_rx_dl_count` bị bỏ ngay trước khi đụng trạng thái UE, không reset `ul_count`). Phía AMF (`AmfUeContext`, `AmfAuthController`) giữ ngữ cảnh theo `(ngksi, k_amf)` và khi `T3560` hết hạn thì bảo vệ lại SMC bằng `protect_dl_nas` để mỗi lần gửi lại mang `SQN` DL mới tăng dần. Bổ sung test trong `tests/test_t2_3_nas_security.py`. |
| 3 | `b9e0385` | `fix: bo gia tri go cung T2.3` | Mục 4.3 Review 27: Bỏ các giá trị gõ cứng trong T2.3: (1) `AmfAuthController._derive_and_setup_nas_security` và `initiate_smc` kiểm tra `if not ctx.supi: raise ValueError(...)`; (2) `UeNas.__init__` yêu cầu `supi` và `imeisv` hợp lệ (hoặc đọc từ `usim`), thiếu thì `raise ValueError`; khi `RINMR == 1` mà `self.last_reg_request_pdu is None` thì `logger.error(...)` và gửi `Security Mode Reject` cause `#24`, không tự dựng `Registration Request` mới; (3) `Usim.__init__` đọc `imeisv` từ `subscribers.yaml`, thiếu thì `raise ValueError`. |
| 4 | `a0fbf04` | `fix(air): mot RAR cho moi RACH occasion` | Mục 4.4 Review 27 (T1.1): `AirProcess` giữ bản ghi `(pci, slot, preamble)` cùng RAR đã phát (`_rar_cache`) tới hết `ra-ResponseWindow` theo giờ ảo (`clock.call_at`); nếu một `PRACH_MSG1` cùng `(pci, slot, preamble)` tới sau khi RAR đã phát nhưng vẫn trong cửa sổ `ra-ResponseWindow`, `AirProcess` gửi lại đúng RAR đó cho UE vừa gửi mà không chuyển `Msg1` sang `gNB` lần thứ hai. Bổ sung test tích hợp qua `AirProcess` thật trong `tests/test_t0_2b_air_rach.py`. |
| 5 | *HEAD* | `docs: ho so nghiem thu T2.3` | Mục 4.5 Review 27: Tinh chỉnh kiểm tra `5G-IA0` / header type `Security Mode Complete` để bắt đủ `18/18` đột biến của `review/t27_mutations.py`, đặt hẹn giờ hết hạn `_prach_records` tại thời điểm `RAR_MSG2` tới `AirProcess`, và cập nhật hồ sơ nghiệm thu `REVIEW_REQUEST.md`. |

### 1.2 Bảng tổng hợp các File Tạo mới / Chỉnh sửa trong T2.3 và Review 27

| File | Trạng thái | Mô tả thay đổi |
|---|---|---|
| [`emu5g/nas/security.py`](file:///d:/InternViettel/Emu5G/emu5g/nas/security.py) | Tạo mới & Cập nhật | Lớp `NasSecurityContext` quản lý khóa `K_AMF`, `K_NASenc`, `K_NASint`, bộ đếm 24-bit `ul_count`/`dl_count` (`overflow(16) \|\| SQN(8)`), `BEARER = 0`, `update_algorithms` giữ nguyên bộ đếm khi cùng `(ngKSI, K_AMF)`, hàm quyết định chung `is_plain_nas_allowed(msg_type, security_active)`, bảo vệ/giải bảo vệ NAS PDU theo thứ tự Encrypt-then-MAC (`128-NEA2`, `128-NIA2`), xác thực MAC hằng thời gian bằng `hmac.compare_digest` trước khi giải mã, ước lượng `COUNT` khi `SQN` tràn `255 -> 0` và chống phát lại. |
| [`emu5g/nas/fgmm.py`](file:///d:/InternViettel/Emu5G/emu5g/nas/fgmm.py) | Chỉnh sửa | Thêm `encode_ue_sec_cap`, `decode_ue_sec_cap`, `build_security_mode_command`, `decode_security_mode_command`, `build_security_mode_complete`, `decode_security_mode_complete`, `build_security_mode_reject`, `decode_security_mode_reject`. |
| [`emu5g/amf/ue_ctx.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/ue_ctx.py) | Chỉnh sửa | Thêm các trường bảo mật NAS (`k_amf`, `k_nas_enc`, `k_nas_int`, `selected_nas_enc_alg`, `selected_nas_int_alg`, `nas_sec_ctx`, `nas_ctx_by_ksi_kamf`, `nas_security_active`, `smc_pending`, `last_smc_pdu`, `last_smc_plain_pdu`, `imeisv`, `reg_request_raw`, `sec_reject_cause`) vào `AmfUeContext`. |
| [`emu5g/amf/auth.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/auth.py) | Chỉnh sửa | Dẫn xuất khóa `K_AMF`/`K_NASenc`/`K_NASint` (yêu cầu `ctx.supi` phải có, thiếu thì `raise ValueError`); giữ `NasSecurityContext` theo `(ngKSI, K_AMF)` không reset `dl_count` khi gửi lại SMC; khi `T3560` hết hạn thì bảo vệ lại `last_smc_plain_pdu` với `SQN` DL mới; kiểm tra `is_plain_nas_allowed` trong `unprotect_ul_nas`; kiểm tra `sec_hdr_type == 4` cho `Security Mode Complete`. |
| [`emu5g/amf/n2.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/n2.py) | Chỉnh sửa | Lưu nguyên bản `Registration Request` ban đầu vào `ctx.reg_request_raw`; tự động gọi `initiate_smc` sau khi `handle_authentication_response` thành công; dùng `is_plain_nas_allowed` và `unprotect_ul_nas` trên `UplinkNASTransport` để bỏ mọi bản tin 5GMM trơn sau khi lập bảo mật NAS; hủy `T3560` khi `stop()`. |
| [`emu5g/ue/nas.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/nas.py) | Chỉnh sửa | Yêu cầu `supi` và `imeisv` từ cấu hình/USIM (thiếu thì `raise ValueError`); dùng `is_plain_nas_allowed(inner_msg_type, self.security_active)` để bỏ mọi bản tin DL 5GMM trơn sau khi lập bảo mật; giữ ngữ cảnh theo `(ngksi, k_amf)` (`_ctx_by_ksi_kamf`) để không reset `ul_count` và bắt SMC phát lại qua `dl_count`; kiểm tra `RINMR == 1` thiếu `last_reg_request_pdu` thì log `ERROR` + gửi `Security Mode Reject #24`. |
| [`emu5g/ue/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py) | Chỉnh sửa | Truyền `imeisv` từ `Usim` sang `UeNas`; ghi nhận `Registration Request` đã gửi qua `self.nas.record_registration_request(nas_pdu)`; ghi `plain_hex` từ `UeNas.pop_last_tx_plain_hex()` vào `TraceEvent` của `ULInformationTransfer`. |
| [`emu5g/ue/usim.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/usim.py) | Chỉnh sửa | Đọc `imeisv` từ `data/subscribers.yaml` hoặc tham số khởi tạo; nếu không có `imeisv` hợp lệ thì `raise ValueError` (bỏ giá trị mặc định gõ cứng). |
| [`data/subscribers.yaml`](file:///d:/InternViettel/Emu5G/data/subscribers.yaml) | Chỉnh sửa | Bổ sung trường `imeisv` 16 chữ số cho các thuê bao thử nghiệm. |
| [`emu5g/radio/air.py`](file:///d:/InternViettel/Emu5G/emu5g/radio/air.py) | Chỉnh sửa | Mục 4.4 Review 27: Giữ bản ghi `(pci, slot, preamble)` và `_rar_cache` tới hết `ra-ResponseWindow` theo giờ ảo; khi `PRACH_MSG1` cùng khóa tới sau RAR trong cửa sổ thì phát lại đúng RAR đã lưu, không chuyển `Msg1` cho `gNB` lần nữa. |
| [`emu5g/collector/pcapng.py`](file:///d:/InternViettel/Emu5G/emu5g/collector/pcapng.py) | Chỉnh sửa | Thêm `threading.Lock` (`_lock`) và kiểm tra file đóng trong `PcapNGWriter.write_event` / `close`. |
| [`tests/test_t2_3_nas_security.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_3_nas_security.py) | Tạo mới & Cập nhật | Bộ kiểm thử đơn vị, tích hợp E2E + `tshark`, ca âm bảo mật, ca biên và các bài test cho Review 27 mục 4.1, 4.2, 4.3 (`P175`–`P181`). |
| [`tests/test_t0_2b_air_rach.py`](file:///d:/InternViettel/Emu5G/tests/test_t0_2b_air_rach.py) | Chỉnh sửa | Bổ sung `test_air_process_late_msg1_same_rach_occasion_gets_cached_rar` kiểm thử mục 4.4 Review 27 qua `AirProcess` thật. |

---

## 2. Bảng Giả định, Lựa chọn Thiết kế và Giải trình Kỹ thuật (Mục 4.5 Review 27)

| Chủ đề / Module | Yêu cầu / Tham chiếu 3GPP | Giả định & Quyết định Thiết kế Cụ thể trong Emu5G | Vị trí Mã nguồn Liên quan |
|---|---|---|---|
| **Định dạng `SUPI` trong hàm dẫn xuất `K_AMF` (TS 33.501 Annex A.7)** | TS 33.501 Annex A.7 quy định: `FC = 0x6D`, `P0 = SUPI` (chuỗi UTF-8/ASCII của IMSI hoặc NAI), `L0 = length of SUPI`, `P1 = ABBA`, `L1 = length of ABBA`. | **Giả định thống nhất giữa UE và AMF:** Trong dự án, `supi` lưu trong ngữ cảnh có dạng `"imsi-001010000000001"` hoặc `"001010000000001"`. Khi đưa vào KDF Annex A.7 (`derive_k_amf` trong `emu5g/crypto/kdf.py`, gọi bởi `derive_nas_keys` trong `emu5g/nas/security.py`), tiền tố `"imsi-"` được cắt bỏ (`clean_supi = supi[5:] if supi.startswith("imsi-") else supi`), chỉ mã hóa ASCII đúng 15 chữ số IMSI (`b"001010000000001"`, `L0 = 0x000F`). `ABBA` mặc định là `b"\x00\x00"` (`L1 = 0x0002`). Nếu thiếu `supi` (`None` hoặc rỗng), cả `AmfAuthController` và `UeNas` đều `raise ValueError`, tuyệt đối không tự điền IMSI mặc định. | [`emu5g/crypto/kdf.py`](file:///d:/InternViettel/Emu5G/emu5g/crypto/kdf.py)<br>[`emu5g/nas/security.py`](file:///d:/InternViettel/Emu5G/emu5g/nas/security.py)<br>[`emu5g/amf/auth.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/auth.py)<br>[`emu5g/ue/nas.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/nas.py) |
| **Dẫn xuất khóa thuật toán `K_NASenc` và `K_NASint` (TS 33.501 Annex A.8)** | TS 33.501 Annex A.8: `FC = 0x69`, `P0 = algorithm type distinguisher` (`0x01` cho NAS encryption, `0x02` cho NAS integrity), `L0 = 0x0001`, `P1 = algorithm identity` (`0x02` cho `128-NEA2`/`128-NIA2`, `0x00` cho `NEA0`), `L1 = 0x0001`. Khóa 128-bit lấy 16 byte cuối (128 bit thấp nhất) của đầu ra HMAC-SHA-256 32 byte. | Dùng hằng `P0_NAS_ENC = 0x01`, `P0_NAS_INT = 0x02` từ `emu5g/crypto/kdf.py` (`derive_alg_key`), lấy `digest()[-16:]`. Phía AMF từ chối khởi tạo SMC với `5G-IA0` (`ValueError`), phía UE từ chối SMC chọn `5G-IA0` bằng `Security Mode Reject` cause `#24`. | [`emu5g/crypto/kdf.py`](file:///d:/InternViettel/Emu5G/emu5g/crypto/kdf.py)<br>[`emu5g/nas/security.py`](file:///d:/InternViettel/Emu5G/emu5g/nas/security.py)<br>[`emu5g/amf/auth.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/auth.py)<br>[`emu5g/ue/nas.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/nas.py) |
| **Bỏ mọi bản tin 5GMM không bảo vệ sau khi lập bảo mật NAS (TS 24.501 §4.4.4.2 & §4.4.4.3 — Review 27 §4.1)** | TS 24.501 §4.4.4.2 (UE) và §4.4.4.3 (AMF): danh sách bản tin 5GMM miễn bảo vệ chỉ áp dụng **trước khi** thiết lập trao đổi bảo mật NAS. Một khi đã lập bảo mật NAS (UE: đã gửi `Security Mode Complete`; AMF: đã nhận và xác thực `Security Mode Complete`), cả UE và AMF phải bỏ mọi bản tin 5GMM không bảo vệ (`security_header_type == 0`). | Hàm quyết định chung `is_plain_nas_allowed(msg_type, security_active)` trong `emu5g/nas/security.py` trả về `False` cho mọi `msg_type` ngay khi `security_active=True`, và chỉ kiểm tra `UNPROTECTED_ALLOWED_MSG_TYPES` khi `security_active=False`. Hàm này được gọi thống nhất ở cả `UeNas.handle_dl_nas`, `AmfAuthController.unprotect_ul_nas`, và `AmfN2Server._handle_uplink_nas_transport`. | [`emu5g/nas/security.py`](file:///d:/InternViettel/Emu5G/emu5g/nas/security.py)<br>[`emu5g/ue/nas.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/nas.py)<br>[`emu5g/amf/auth.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/auth.py)<br>[`emu5g/amf/n2.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/n2.py) |
| **Vòng đời `NAS COUNT` 24-bit và Chống đặt lại bộ đếm khi SMC phát lại (TS 33.501 §6.4.3.1 — Review 27 §4.2)** | `NAS COUNT` khởi tạo về `0` chỉ khi tạo ngữ cảnh bảo mật 5G NAS mới từ một `K_AMF` mới (sau AKA). Một `Security Mode Command` dùng lại cùng `(ngKSI, K_AMF)` chỉ chọn/đổi thuật toán NAS, không được đặt lại `ul_count`/`dl_count` về `0` (tránh lặp keystream `AES-CTR` với cùng `K_NASenc`). Khi `T3560` hết hạn, mỗi lần AMF gửi lại SMC phải bảo vệ bằng `dl_count` tăng dần (mang `SQN` mới). | Cả `UeNas` (`_ctx_by_ksi_kamf`) và `AmfUeContext` (`nas_ctx_by_ksi_kamf`) lưu `NasSecurityContext` theo khóa `(ngksi, k_amf)`. Khi nhận SMC mang `ngksi` cùng `K_AMF` đã có, `UeNas` gọi `candidate_ctx.update_algorithms(...)` trên chính đối tượng ngữ cảnh đó rồi gọi `unprotect_nas_pdu`: nếu SMC là bản phát lại (`est_count <= max_rx_dl_count`), `unprotect_nas_pdu` ném lỗi replay và `UeNas` bỏ bản tin ngay, giữ nguyên `ul_count` hiện hành. Phía AMF khi `T3560` hết hạn gọi lại `protect_dl_nas(ctx, ctx.last_smc_plain_pdu, SEC_HDR_INTEGRITY_NEW_CTX)` để tăng `dl_count`. | [`emu5g/nas/security.py`](file:///d:/InternViettel/Emu5G/emu5g/nas/security.py)<br>[`emu5g/ue/nas.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/nas.py)<br>[`emu5g/amf/auth.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/auth.py)<br>[`emu5g/amf/ue_ctx.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/ue_ctx.py) |
| **Bỏ các giá trị gõ cứng `SUPI`, `IMEISV`, `Registration Request` (Review 27 §4.3)** | Không tự bịa dữ liệu định danh hoặc bản tin khi ngữ cảnh thiếu thông tin: thiếu `SUPI` hoặc `IMEISV` phải `raise`; khi SMC yêu cầu gửi lại `Registration Request` (`RINMR = 1`) mà UE chưa từng lưu bản `Registration Request` đã gửi thì phải báo lỗi và từ chối. | (1) `Usim` đọc `imeisv` từ `subscribers.yaml`, thiếu thì `raise ValueError`.<br>(2) `UeNas` yêu cầu `supi` và `imeisv` hợp lệ khi khởi tạo.<br>(3) Trong `UeNas.handle_security_mode_command`, nếu `rinmr == 1` mà `self.last_reg_request_pdu is None` thì ghi `logger.error` và trả `Security Mode Reject` cause `#24` (`Security mode rejected, unspecified`), không gọi `build_registration_request` để tự chế bản tin mới. | [`emu5g/ue/usim.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/usim.py)<br>[`emu5g/ue/nas.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/nas.py)<br>[`emu5g/amf/auth.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/auth.py) |
| **Một RAR cho mỗi RACH occasion trong cửa sổ `ra-ResponseWindow` (TS 38.321 §5.1.4 — Review 27 §4.4)** | Mọi UE gửi `Msg1` cùng `(pci, slot, preamble)` trong cùng RACH occasion nhận chung một RAR (cùng `TC-RNTI`) rồi phân xử tranh chấp ở `Msg4`. Nếu trong mô phỏng có `Msg1` thứ hai cùng `(pci, slot, preamble)` tới `AirProcess` muộn hơn RAR đầu tiên nhưng vẫn trong `ra-ResponseWindow`, `AirProcess` không được xóa bản ghi ngay khi nhận RAR đầu mà phải giữ tới hết `ra-ResponseWindow` theo giờ ảo. | `AirProcess` lưu `_prach_records[key]` và `_rar_cache[key]` (với `key = (pci, slot, preamble)`), đặt timer `clock.call_at(now_ms + ra_response_window_ms, _expire_prach_record, key)` khi nhận `RAR_MSG2` từ `gNB`. Nếu một `PRACH_MSG1` cùng `key` tới khi `key in self._rar_cache`, `AirProcess` bổ sung `ue_id` vào `_tc_rnti_to_ues[(pci, tc_rnti)]` và gửi lại bản RAR trong `_rar_cache[key]` cho UE đó, không chuyển `Msg1` sang `gNB` lần thứ hai. | [`emu5g/radio/air.py`](file:///d:/InternViettel/Emu5G/emu5g/radio/air.py)<br>[`tests/test_t0_2b_air_rach.py`](file:///d:/InternViettel/Emu5G/tests/test_t0_2b_air_rach.py) |
| **Ghi nhận về Probe `P174` trong `review/t26_probes.py`** | Không viết mã chỉ để probe in "đúng"; nếu probe thuộc phạm vi khác thì ghi rõ vào hồ sơ. | `P174` (`review/t26_probes.py`) là điểm đo trước của Reviewer (ghi tại Review 26 §3.2) cho task sau khi nối `UeIdleController` vào `AirClient` (`UeIdleController.handle_broadcast_message` thuộc T0.6). Trong phạm vi Review 27 và T2.3, chúng tôi giữ nguyên không can thiệp vào `UeIdleController`. | [`review/t26_probes.py`](file:///d:/InternViettel/Emu5G/review/t26_probes.py) |

---

## 3. Kết quả Đo kiểm NGUYÊN VĂN (Verbatim Output)

Mọi lệnh chạy tuần tự, không song song; môi trường `$env:PYTHONIOENCODING='utf-8'`; trình thông dịch `review\.venv\Scripts\python.exe`.

### 3.1 Ba (03) lần chạy `pytest tests` đầy đủ (gồm test `slow`)

```
=== FULL RUN 1 ===
........................................................................ [ 23%]
........................................................................ [ 46%]
........................................................................ [ 70%]
........................................................................ [ 93%]
....................                                                     [100%]
============================= slowest 5 durations =============================
14.16s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.06s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
1.89s call     tests/test_t2_1_ngap_setup_init.py::test_6_r20_p124_to_p128_validation
1.71s call     tests/test_t0_2a_simclock.py::test_e14_ticker_deadline_compensation_rate
1.55s call     tests/test_t0_3a_collector_pcap.py::test_4_pcapng_six_tshark_conditions_and_coverage
308 passed in 64.65s (0:01:04)
=== FULL RUN 2 ===
........................................................................ [ 23%]
........................................................................ [ 46%]
........................................................................ [ 70%]
........................................................................ [ 93%]
....................                                                     [100%]
============================= slowest 5 durations =============================
14.16s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.04s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
1.97s call     tests/test_t2_1_ngap_setup_init.py::test_6_r20_p124_to_p128_validation
1.71s call     tests/test_t0_2a_simclock.py::test_e14_ticker_deadline_compensation_rate
1.70s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
308 passed in 65.50s (0:01:05)
WARNING: Central Collector disconnected for >3.0s (real time), switching to local monotonic fallback clock
=== FULL RUN 3 ===
........................................................................ [ 23%]
........................................................................ [ 46%]
........................................................................ [ 70%]
........................................................................ [ 93%]
....................                                                     [100%]
============================= slowest 5 durations =============================
14.14s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.08s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
2.00s call     tests/test_t2_1_ngap_setup_init.py::test_6_r20_p124_to_p128_validation
1.71s call     tests/test_t0_2a_simclock.py::test_e14_ticker_deadline_compensation_rate
1.60s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
308 passed in 65.78s (0:01:05)
```

---

### 3.2 Ba (03) lần chạy `pytest tests -m "not slow" -W error::RuntimeWarning`

```
=== FAST RUN 1 ===
........................................................................ [ 23%]
........................................................................ [ 47%]
........................................................................ [ 70%]
........................................................................ [ 94%]
.................                                                        [100%]
305 passed, 3 deselected in 48.71s
=== FAST RUN 2 ===
........................................................................ [ 23%]
........................................................................ [ 47%]
........................................................................ [ 70%]
........................................................................ [ 94%]
.................                                                        [100%]
305 passed, 3 deselected in 46.05s
=== FAST RUN 3 ===
........................................................................ [ 23%]
........................................................................ [ 47%]
........................................................................ [ 70%]
........................................................................ [ 94%]
.................                                                        [100%]
305 passed, 3 deselected in 46.29s
```

---

### 3.3 Kết quả chạy `review/t27_probes.py` và các kịch bản Probe (`t26` .. `t19`)

#### `review/t27_probes.py` (`P175`–`P181`):
```
[P175] cài đặt độc lập (HMAC-SHA256 KDF, CMAC, AES-CTR): K_AMF khớp True; SMC hdr 3, SQN 0, MAC khớp True; SMC Complete hdr 4, SQN 0, MAC khớp True; giải mã độc lập ra 0x5e, IMEISV 1122334455667701, container 25 byte; AMF nhận Complete True (đúng: True cho mọi mục)
[P176] UE đã kích hoạt bảo mật NAS (active=True); nhận Authentication Reject không bảo vệ (header 0) -> USIM hợp lệ True -> True, state=5GMM-DEREGISTERED (đúng: bỏ bản tin, USIM vẫn hợp lệ; TS 24.501 §4.4.4.2 'once the secure exchange ... has been established ... shall not process any NAS signalling messages unless ... integrity checked')
[P177] AMF active=True; unprotect_ul_nas(Security Mode Reject hdr 0) -> bỏ; (Authentication Response hdr 0) -> bỏ (đúng: bỏ cả hai; TS 24.501 §4.4.4.3 sau khi secure exchange đã lập)
[P178] UE đã gửi UL tới NAS COUNT 3; nhận lại đúng SMC cũ (phát lại) -> UE trả None, UL COUNT 3 -> 3; Complete mới cùng SQN None với Complete đầu: False (đúng: bỏ SMC phát lại; nếu chấp nhận thì NAS COUNT về 0, cùng K_NASenc → lặp keystream NEA2)
[P179] AmfUeContext supi=None -> initiate_smc raise ValueError (đúng: raise; không tự lấy một SUPI gõ cứng)
[P180] UE chưa ghi Registration Request đã gửi -> SMC Complete vẫn mang container: False; container tự dựng: None (đúng: container là đúng bản Registration Request UE đã gửi; không có thì không dựng bản mới, ghi lỗi hoặc gửi Reject)
[P181] 'ctx.supi or "001010000000001"' trong amf/auth.py: False; '"imsi-001010000000001"' trong ue/nas.py: 0 lần (đúng: không có)
```

#### `review/t26_probes.py`, `review/t25_probes.py`, `review/t23_probes.py`, `review/t22_probes.py`, `review/t21_probes.py`, `review/t20_probes.py`, `review/t19_probes.py`:
```
[P174] UeIdleController nhận bản tin msg_type=UNICAST, source_id=ue_2 (một UE), channel bcch.bch -> trả True; ô trong cache: ['ue_2'] (đúng: False, không có 'ue_2'; chỉ BROADCAST do Air ghi source_id trạm gốc mới là thông tin hệ thống)
[mạng] (state, C-RNTI) ue_1=('RRC_CONNECTED', 10), ue_2=('RRC_CONNECTED', 11)
[P171] ue_2 gửi UNICAST (target ue_1, channel nr-rrc.dl.dcch, C-RNTI 10) -> NAS tới UeNas của ue_1: [] (đúng: []; Review 24 §4.2 chỉ cho DL-DCCH từ gNB/eNB; UE chỉ coi msg_type DL-DCCH là DL-DCCH, hoặc Air không chuyển UNICAST mang kênh RRC)
[P172] UL-DCCH giả từ ue_2 cho C-RNTI 10 + UL-DCCH thật của ue_1 -> gNB chuyển lên AMF: [('UplinkNAS', 10, b'~\x00THAT_UE1')] (đúng: chỉ ('UplinkNAS', 10, b'~\x00THAT_UE1'))
[P173] gNB không air_client: send_dl_information_transfer -> raise ConnectionError; PDCP tx_sn trước 0, sau 0 (đúng: raise, SN không đổi)
[P159] chưa UE nào làm RACH (không ai có C-RNTI); gNB gửi DL-DCCH không ue_id cho C-RNTI 21, 12, 31 -> UE tên ue_1/ue_2 nhận: {'ue_1': [], 'ue_2': []}; UE tên alpha/beta nhận: {'alpha': [], 'beta': []} (đúng: không UE nào nhận, ở cả hai bộ tên; định tuyến không được phụ thuộc tên thực thể)
[P160] hai UE ['ue_1', 'ue_2'] tranh chấp rồi cùng RRC_CONNECTED; chủ C-RNTI={17: 'ue_1', 10: 'ue_2'}; AirProcess._crnti_to_ue=không có bảng; DL-DCCH không ue_id cho từng C-RNTI -> socket nhận: {'ue_1': [], 'ue_2': []} (đúng: mỗi C-RNTI chỉ tới socket của chủ nó)
[P160] hai UE ['alpha', 'beta'] tranh chấp rồi cùng RRC_CONNECTED; chủ C-RNTI={13: 'alpha', 10: 'beta'}; AirProcess._crnti_to_ue=không có bảng; DL-DCCH không ue_id cho từng C-RNTI -> socket nhận: {'alpha': [], 'beta': []} (đúng: mỗi C-RNTI chỉ tới socket của chủ nó)
[P161] GnbRrcConnController: lớp có handle_msg1=False; đối tượng có handle_msg1=False; _handle_air_message gọi thuộc tính handle_msg1 của đối tượng: 0 lần (đúng: không còn handle_msg1 ở cả lớp lẫn đối tượng; Review 22 §4.2 Cách code 1 'hàm riêng, không công khai handle_msg1'; hồ sơ §1 khai 'xóa')
[P162] qua UeIdleController.start_rrc_setup rồi đổi UeRachController thành (77, 3) -> UeRrcConnController đọc (không có, không có); UeRrcConnController tạo trực tiếp có ra_response_window_ms: False (đúng: không có bản chép; Review 22 §4.1 Cách code 2 'Ai cần tham số RACH thì đọc ue.rach_controller.<tên>')
[P163] tạo UeRrcConnController không air_client, không có gì nghe 38400 -> (state, có socket, nối tới) = raise ValueError; có tiến trình lạ nghe 127.0.0.1:38400 -> raise ValueError; AirClient.send khi chưa connect -> raise ConnectionError (đúng: raise ở cả hai; Review 22 §4.2 Cách code 2, 3 'Chưa connect thì raise', 'raise nếu None hoặc sock is None. Bỏ khối tự tạo AirClient')
[P164] sau RAR (RRC, MAC)=('WAIT_MSG4', 'WAIT_MSG4'); MAC reset -> ('WAIT_MSG4', 'IDLE'); RRC nhận Msg4 -> MAC state=IDLE (đúng: MAC giữ IDLE; tầng RRC không đặt state của UeRachController)
[P151] không có AirProcess: start_rrc_setup(send_callback=tx) -> raise TypeError; bản tin qua send_callback: [] (đúng: raise, không bản tin nào đi; Review 21 §4.2 Cách code 1 'nhận air_client đã connect', Cách code 4 'bỏ send_callback trong AirClient.send')
[P152] AirClient.sock=None, có send_callback -> send() giao cho callback: 0 bản tin (đúng: 0; Air là đường duy nhất)
[P153] emu5g/ue/rrc_conn.py nối hai hằng chuỗi: []; GnbRrcConnController.handle_msg1 còn: False (đúng: [] và False; Review 21 §4.2 Cách code 2, 5)
[P154] t0=0: hai UE preamble 23 slot cùng lúc qua AirProcess; sau Msg2 (state, TC-RNTI)=[('WAIT_MSG4', 10), ('WAIT_MSG4', 10)]; số Msg1 gNB nhận=4; cuối (state, C-RNTI, thua tranh chấp, số lần phát lại)=[('RRC_CONNECTED', 10, False, 0), ('RRC_CONNECTED', 12, True, 2)] (đúng: cùng TC-RNTI sau Msg2; một UE thắng, UE kia thua, backoff theo BI rồi cả hai RRC_CONNECTED; Review 21 §4.2 Cách test)
[P154] t0=500: hai UE preamble 23 slot cùng lúc qua AirProcess; sau Msg2 (state, TC-RNTI)=[('WAIT_MSG4', 10), ('WAIT_MSG4', 10)]; số Msg1 gNB nhận=5; cuối (state, C-RNTI, thua tranh chấp, số lần phát lại)=[('RRC_CONNECTED', 13, True, 3), ('RRC_CONNECTED', 10, False, 0)] (đúng: cùng TC-RNTI sau Msg2; một UE thắng, UE kia thua, backoff theo BI rồi cả hai RRC_CONNECTED; Review 21 §4.2 Cách test)
[P155] AMF thật, UE im lặng 40 s giờ ảo: (t_ms, loại 5GMM) gNB nhận=[(0, '0x56'), (6000, '0x56'), (12000, '0x56'), (18000, '0x56'), (24000, '0x56')]; ngữ cảnh (state, t3560_count)=('5GMM-DEREGISTERED', 5); cảnh báo never awaited=[] (đúng: 0x56 năm lần ở ~0, 6000, 12000, 18000, 24000, rồi bỏ thủ tục; TS 24.501 §5.4.1.3.7 c; Review 21 §4.3 Cách test)
[P156] UeNas.send_ul_nas là coroutine, gọi từ luồng khác (luồng nhận Air) khi loop đang chạy -> số lần coroutine chạy: 1; cảnh báo: [] (đúng: 1, không cảnh báo; UeNas không giữ _loop nên rơi vào nhánh nuốt lỗi)
[P157] gNB gửi DL-DCCH (C-RNTI 11) không ghi ue_id -> UE nhận: {1: [], 2: []} (đúng: {1: [], 2: []} vì chưa UE nào làm RACH nên không ai có C-RNTI 11; không phát cho mọi UE; Review 23 sửa câu này, bản cũ ghi 'chỉ UE có C-RNTI 11' dễ hiểu lầm)
[P158] một UE qua AirProcess, Msg1 ở t=0: state sau 1.5 s thật = RRC_CONNECTED; (slot của Msg1 gNB nhận, slot trong RAR gNB gửi) = [(0, 0)] (đúng: RRC_CONNECTED ở mọi t; AirProcess khớp RAR theo (pci, slot, rapid), RAR của gNB phải mang slot của Msg1)
[P158] một UE qua AirProcess, Msg1 ở t=500: state sau 1.5 s thật = RRC_CONNECTED; (slot của Msg1 gNB nhận, slot trong RAR gNB gửi) = [(500, 500)] (đúng: RRC_CONNECTED ở mọi t; AirProcess khớp RAR theo (pci, slot, rapid), RAR của gNB phải mang slot của Msg1)
[P146] start_rrc_setup -> RRC_CONNECTED; lần gọi UeRachController/AirClient: {'start_rach': 1, '_transmit_msg1': 1, '_cancel_rar_window_timer': 2, '_handle_incoming_message': 2}; AirClient.sock=<object object at 0x0000029FE573CAE0>; bản tin qua send_callback: ['PRACH_MSG1', 'MSG3_RRC_SETUP_REQ', 'MSG4_RRC_SETUP', 'UL_DCCH_MESSAGE']; state của UeRachController=CONNECTED (đúng: RAR, Msg4 do UeRachController._handle_incoming_message xử lý qua AirClient đã connect tới AirProcess; UeRrcConnController không tự xử lý RAR_MSG2/MSG3, không gọi hàm riêng _transmit_msg1/_cancel_rar_window_timer của controller)
[P147] trong UeRrcConnController: [('msg_type == "RAR_MSG2"', 0), ('"MSG3_RRC_SETUP_REQ"', 0), ('def _start_backoff_retry', 0), ('def _on_rar_window_expired', 0), ('self.preamble_trans_max', 0), ('rach_controller._transmit_msg1', 0), ('rach_controller._cancel_rar_window_timer', 0), ('ra_response_window_ms', 0)] (đúng: 0 cho mọi mục; Review 20 §4.2 Cách code 1 'Xóa khối Msg1/RAR/Msg3/Msg4 ... _start_backoff_retry, _on_backoff_expired')
[P148] UeRrcConnController.ra_response_window_ms=không có, preamble_trans_max=không có; UeRachController (T0.2b) ra_response_window=10, preamble_trans_max=10 (đúng: một bộ tham số duy nhất, của UeRachController)
[P149] run_id mặc định (AMF lần 1, AMF lần 2, gNB, AmfAuth): ('8d0ba54e-f9c2-4593-8352-fc8f79cea49e', 'f7c89de9-f108-401b-8a89-c62b0e48c9e5', '48cded41-0ab2-4f94-be65-5a200bf84bd8', '29fdc225-39ba-46ab-b215-6b2d577bd4c7') (đúng: UUID mới cho mỗi lần chạy, PLAN §5; không gõ cứng)
[P150] AMF thật: Authentication Request đầu=1; sau 13 s giờ ảo (tick từ luồng khác như SimClock client), gNB nhận DL NAS (loại 5GMM): ['0x56', '0x56', '0x56'] (đúng: 0x56 ở t=0, 6000, 12000; TS 24.501 §5.4.1.3.7 b; P135 chỉ đúng với callback đồng bộ)
[P117] UeIdleController.start_rrc_setup -> state=RRC_CONNECTED; số UeRachController tạo ra: 1; số AirClient tạo ra: 0; Msg1 do UeRrcConnController tự dựng dict 'PRACH_MSG1': False; số dòng rrc_conn.py dùng tên Air ngoài dòng import: 0 (đúng: luồng RRC đi qua UeRachController/AirClient của T0.2b, không có dict PRACH_MSG1 tự chế; Review 19 §5.1 mục 1)
[P118] Msg1 gửi ở t=0, không có RAR trong 5 s giờ ảo -> state=RA_PROBLEM, số Msg1 đã gửi=10 (đúng: hết ra-ResponseWindow thì phát lại Msg1, tới preambleTransMax thì RA_PROBLEM; TS 38.321 §5.1.4; UeRachController T0.2b đã có)
[P119] Msg4 mang CE của UE khác (thua tranh chấp) + RRCSetup thiếu SRB1 -> state ngay sau Msg4=BACKOFF; số Msg1 gửi lại trong 3 s=9 (đúng: MAC phân xử tranh chấp trước, thua thì backoff theo BI rồi gửi lại Msg1; PDU RRC của UE khác không được giao lên RRC; TS 38.321 §5.1.5)
[P120] RRCSetup tx=3 -> RRCSetupComplete tx=3, selectedPLMN=1, lần đầu (không GUTI) có registeredAMF: False, có ng-5G-S-TMSI: False; có GUTI -> registeredAMF={'plmn-Identity': {'mcc': [0, 0, 1], 'mnc': [0, 1]}, 'amf-Identifier': (65600, 24)}, ng-5G-S-TMSI-Value=('ng-5G-S-TMSI-Part2', (0, 9)) (đúng: tx=3, selectedPLMN=1, lần đầu không có cả hai trường; có GUTI thì có registeredAMF và ng-5G-S-TMSI-Value = ('ng-5G-S-TMSI-Part2', 9 bit) vì RRCSetup trả lời RRCSetupRequest; TS 38.331 §5.3.3.4)
[P121] Registration Request 7e004179000d0100f1100000000000000000102e04a0a00000 -> type=0x41, ngKSI=7, FOR=True, reg_type=1, SUCI={'scheme_id': 0, 'hnpkid': 0, 'routing_ind': '0000', 'msin': '0000000001'}, UE sec cap={'5G-EA0': True, '5G-EA1_128': False, '5G-EA2_128': True, '5G-IA0': True, '5G-IA1_128': False, '5G-IA2_128': True} (đúng: 0x41, ngKSI 7, FOR 1, initial, scheme 0, MSIN 0000000001, có 5G-EA0/128-5G-EA2/128-5G-IA2)
[P122] RRCSetupComplete ở t=0; sự kiện timer: [('T3510 started', 0), ('T3510 expired', 15000)]; fgmm_state=5GMM-REGISTERED-INITIATED (đúng: T3510 bắt đầu ở t=0, hết hạn ở t=15000)
[P123] gNB nhận UL-DCCH chỉ có raw_hex (bỏ qua PDCP SRB1, không MAC-I) -> None; hàng đợi NAS=0 (đúng: SRB1 chỉ nhận PDU PDCP; khi T2.4 bật integrity, đường tắt này cho RRC không bảo vệ đi qua; TS 38.323 §5.9)
[P124] gNB PLMN 999/99, TAC đúng -> NGSetup thành công: False (đúng: False, AMF trả NGSetupFailure cause misc unknown-PLMN-or-SNPN; TS 38.413 §8.7.1.4, hướng dẫn T2.1 mục 3)
[P125] TAC sai -> setup()=False; bản tin gNB gửi trong 3.5 s: ['NGSetupRequest', 'NGSetupRequest', 'NGSetupRequest'] (đúng: NGSetupFailure TimeToWait v1s -> gNB chờ 1 s rồi gửi lại NGSetupRequest; TS 38.413 §8.7.1.4)
[P126] 2 gNB, mỗi gNB 1 UE: RAN-UE-NGAP-ID 1, 1; AMF có 2 ngữ cảnh; ran_to_amf_map={(1, 1): 1, (2, 1): 2}; ngữ cảnh (amf_id, ran_id, gnb_id, supi, security_capabilities)=[(1, 1, 1, 'imsi-001010000000001', {'5G-EA0': True, '5G-EA1_128': False, '5G-EA2_128': True, '5G-IA0': True, '5G-IA1_128': False, '5G-IA2_128': True}), (2, 1, 2, 'imsi-001010000000002', {'5G-EA0': True, '5G-EA1_128': False, '5G-EA2_128': True, '5G-IA0': True, '5G-IA1_128': False, '5G-IA2_128': True})] (đúng: khóa ánh xạ gồm gNB thật; mỗi ngữ cảnh ghi đúng gnb_id 1 và 2; security_capabilities có 5G-EA0/EA2/IA2 như UE gửi)
[P127] UplinkNASTransport AMF-UE-NGAP-ID=1 đúng nhưng RAN-UE-NGAP-ID=999 lạ -> nas_ul_count trước [0, 0] sau [0, 0] (đúng: không nhận, ErrorIndication cause unknown-local-UE-NGAP-ID / inconsistent-remote-UE-NGAP-ID; hướng dẫn T2.1 Bẫy bảo mật)
[P128] trace N2 của gNB (name, ts_sim_ms, run_id, src, l4.src): [('NGSetupRequest', 0, '7bfbf37a-e650-47ca-9c3a-de4df18b7354', 'gNB#1', '127.0.0.2:59718'), ('InitialUEMessage', 0, '7bfbf37a-e650-47ca-9c3a-de4df18b7354', 'gNB#1', '127.0.0.2:59718'), ('UplinkNASTransport', 0, '7bfbf37a-e650-47ca-9c3a-de4df18b7354', 'gNB#1', '127.0.0.2:59718')] (đúng: ts_sim_ms theo giờ ảo, run_id của lần chạy, src dạng gNB#1; PLAN §5)
[P129] AMF nhận InitialUEMessage (Registration Request), UDM/AUSF đang chạy -> số DownlinkNASTransport UE nhận trong 0.8 s: 1 (đúng sau T2.2a: 1 Authentication Request; AmfN2Server không gọi AmfAuthController)
[P130] UDM (RAND Test Set 1, SNN 5G:mnc001.mcc001.3gppnetwork.org): AMF trong AUTN=8000, MAC-A khớp tính độc lập=True, xresStar khớp=True, kausf khớp=True, SQN=000000000002 (đúng: 8000, True, True, True; TS 33.501 Annex A.2, A.4)
[P131] AUSF POST -> 201, Location=/nausf-auth/v1/ue-authentications/47f82d1e-a05b-45f1-8062-65b9ffce950c; hxresStar khớp=True; PUT -> AUTHENTICATION_SUCCESS, kseaf khớp=True; PUT lần 2 cùng ngữ cảnh -> HTTP 404 (đúng: 201, có Location, True, AUTHENTICATION_SUCCESS, True; xác nhận lần 2 không được trả lại K_SEAF)
[P132] USIM nhận AUTN MAC đúng nhưng AMF=0x0000 (bit tách = 0) -> NON_5G_AUTH_UNACCEPTABLE (đúng: không chấp nhận; TS 33.501 §6.1.3.2 bước 6: ME kiểm bit tách AMF; sai thì Authentication Failure cause #26 non-5G authentication unacceptable, TS 24.501 §5.4.1.3.7)
[P133] USIM SQN_MS=0x20, mạng gửi SQN=2^47 (nhảy 1.4e14) -> SYNCH_FAILURE (đúng: SYNCH_FAILURE khi SEQ - SEQ_MS > Δ, TS 33.102 Annex C.2.2; hướng dẫn T2.2b: 'không so <= thô', Δ ví dụ 2^28)
[P134] AMF nhận RES* sai -> handle_authentication_response=False; số NAS AMF gửi xuống UE (gồm Authentication Request)=2 (đúng: có thêm Authentication Reject (0x58), hướng dẫn T2.2a 'Ca biên'; REVIEW_REQUEST §2 ghi 'AMF gửi Authentication Reject')
[P135] UE1 Authentication Request ở t=0, UE2 ở t=1000; T3560 hết hạn ở: [6000, 7000, 12000, 13000, 18000, 19000, 24000, 25000]; tổng số NAS gửi trong 30 s: 10 (đúng: hết hạn ở 6000 và 7000, mỗi lần gửi lại Authentication Request, tối đa 4 lần mỗi UE; TS 24.501 §5.4.1.3.7 c)
[P136] UE báo Synch failure 5 lần liên tiếp (AUTS hợp lệ, SQN_MS=0) -> hành động AMF: ['RESYNCH_INITIATED', 'RESYNCH_INITIATED', 'AUTHENTICATION_REJECT', 'AUTHENTICATION_REJECT', 'AUTHENTICATION_REJECT'] (đúng: giới hạn số lần đồng bộ lại liên tiếp (ví dụ 2) rồi Authentication Reject; hướng dẫn T2.2b Bẫy bảo mật)
[P137] Registration Request SUCI Profile A -> AMF ctx.suci scheme_id=1, raw_hex='0100f1100000010152a; initiate_aka không override -> True, số NAS gửi=1 (đúng: True, 1; AMF chuyển SUCI Profile A cho AUSF/UDM, không gõ 'suci-0-001-01-0-0-0-')
[P138] AUTS hỏng 1 bit -> AUSF trả HTTP 403 (đúng: 403 từ UDM, AUSF chuyển lại)
[P139] vector C.4.3.1 tính lại độc lập (X25519, X9.63-KDF, AES-CTR, HMAC): {'pub': True, 'eph': True, 'z': True, 'ek': True, 'icb': True, 'mk': True, 'out': True}; scheme output dự án == vector: True; SIDF giải -> imsi-274012001002086 (đúng: mọi mục True, imsi-274012001002086)
[P140] tag sai 1 bit -> ValueError (SUCI MAC verification failed: integrity compromised); ciphertext sai 1 bit -> ValueError; số lần SIDF tạo AES khi tag sai: 0, sau đó với SUCI đúng: 1 (đúng: từ chối cả hai, 0 lần AES khi tag sai, 1 lần khi đúng; TS 33.501 C.3.3)
[P141] 100 lần SUCI Profile A cho MSIN 0000000001 -> SIDF giải đúng 100/100, số scheme output khác nhau 100 (đúng: 100/100, 100)
[P142] subscribers.yaml opc=cd63cb71954a9f4e48a5994e37a02baf; TS 35.208 Test Set 1: OP=cdc202d5..., OPc=cd63cb71954a9f4e48a5994e37a02baf (đúng: trường opc phải bằng OPc của Test Set 1 (cd63cb71...), không phải OP; hướng dẫn §0 mục 9 'chỉ dùng khóa thử của TS 35.208 Test Set 1')
[P109] SIB1 t300=ms400 -> UE dùng t300_ms=400 (đúng: 400, TS 38.331 §7.1.1; REVIEW_REQUEST §2 ghi 'UE trích xuất t300 từ SIB1')
[P110] UE#2 thua tranh chấp -> state=RA_PROBLEM; số bản tin UE#2 gửi thêm trong 5 s giờ ảo sau đó: 9 (đúng: backoff theo BI rồi gửi lại Msg1, TS 38.321 §5.1.5; Review 18 §5.5 'UE kia backoff rồi thử lại thành công')
[P111] RRCSetup chỉ có srb-Identity 2 (không có SRB1) -> state=RRC_IDLE, srb1_pdcp=không (đúng: không coi là thiết lập SRB1; TS 38.331 §5.3.5.6.3 RRCSetup cấu hình SRB1)
[P112] masterCellGroup = 5800b00110019c701061e0000001 -> {'cellGroupId': 0, 'rlc-BearerToAddModList': [{'logicalChannelIdentity': 1, 'servedRadioBearer': ('srb-Identity', 1), 'rlc-Config': ('am', {'ul-AM-RLC': {'sn-FieldLength': 'size12', 't-PollRetransmit': 'ms45', 'pollPDU': 'p4', 'pollByte': 'kB25', 'maxRetxThreshold': 't4'}, 'dl-AM-RLC': {'sn-FieldLength': 'size12', 't-Reassembly': 'ms35', 't-StatusProhibit': 'ms0'}}), 'mac-LogicalChannelConfig': {'ul-SpecificParameters': {'priority': 1, 'prioritisedBitRate': 'infinity', 'bucketSizeDuration': 'ms5', 'logicalChannelGroup': 0, 'schedulingRequestID': 0, 'logicalChannelSR-Mask': False, 'logicalChannelSR-DelayTimerApplied': False}}}], 'mac-CellGroupConfig': {'skipUplinkTxDynamic': False}, 'physicalCellGroupConfig': {'pdsch-HARQ-ACK-Codebook': 'dynamic'}} (đúng: có rlc-BearerToAddModList cho SRB1, mac-CellGroupConfig, physicalCellGroupConfig, spCellConfig: mô tả trường masterCellGroup của RRCSetup, TS 38.331 §6.2.2; Review 18 §5.5 mục 3 'tối thiểu cellGroupId 0 và rlc-BearerToAddModList cho SRB1')
[P113] air.py còn UeRachController: True; Msg3 của nó mang ue_identity chuỗi giả: False; emu5g/ue/rrc_conn.py import Air: True; test T1.1 dùng Air: True (đúng: một máy RACH duy nhất qua Air, Msg3/Msg4 mang PDU RRC thật; Review 18 §5.5 'Sửa: emu5g/radio/air.py hoặc nơi Msg3/Msg4 hiện mang dữ liệu giả')
[P114] sự kiện msg: [('RRCSetupRequest', 'nr-rrc'), ('UE Contention Resolution Identity', 'mac-nr'), ('RRCSetupComplete', 'nr-rrc')]; khung ghi [1, 1, 1]; tshark: ['1\texported_pdu:nr-rrc\tRRC Setup Request\t\t', '2\teth:ethertype:ip:udp:mac-nr:nr-rrc\tRRC Setup\t\t', '3\texported_pdu:nr-rrc:nas-5gs\tRRC Setup Complete, Registration request'] (đúng: MAC CE nằm trong MAC PDU DL-SCH có subheader LCID 62 và giải mã thành 'UE Contention Resolution Identity', 0 malformed)
[P115] gnb1 phù hợp ở t=0, phát MIB barred ở t=80 (trong cửa sổ 160 ms) -> sau cửa sổ: ('Any-Cell Selection', None) (đúng: không camp gnb1 vì đã barred)
[P116] Msg4 không có tc_rnti -> state=WAIT_MSG4 (đúng: Msg4 trên PDSCH địa chỉ hóa bằng TC-RNTI; thiếu TC-RNTI thì bỏ)
```

---

### 3.4 Kết quả chạy `review/t27_mutations.py`, `review/t26_mutations.py`, `review/t25_mutations.py`

#### `review/t27_mutations.py` (Bắt được **18/18** đột biến):
```
  [BẮT ĐƯỢC] C1 MAC không gồm SQN                                       -> 1 failed in 2.53s  [test_1_unit_kdf_and_independent_cmac_three_messages]
  [BẮT ĐƯỢC] C2 BEARER = 1 (cả gửi lẫn nhận)                            -> 1 failed in 2.66s  [test_1_unit_kdf_and_independent_cmac_three_messages]
  [BẮT ĐƯỢC] C3 SMC Complete (hdr 4) không mã hóa                       -> 1 failed in 2.35s  [test_1_unit_kdf_and_independent_cmac_three_messages]
  [BẮT ĐƯỢC] C4 bỏ chống phát lại                                       -> 1 failed, 3 passed in 3.51s  [test_4_nas_count_increment_sqn_overflow_anti_replay_and_t3560]
  [BẮT ĐƯỢC] C5 bỏ kiểm MAC phía nhận                                   -> 1 failed, 2 passed in 3.39s  [test_3_negative_smc_bit_flip_reject_24_and_capabilities_mismatch_reject_23]
  [BẮT ĐƯỢC] C6 SQN quay vòng không tăng overflow (UL)                  -> 1 failed, 3 passed in 3.67s  [test_4_nas_count_increment_sqn_overflow_anti_replay_and_t3560]
  [BẮT ĐƯỢC] C7 bên nhận không ước lượng overflow khi SQN quay vòng     -> 1 failed, 3 passed in 5.78s  [test_4_nas_count_increment_sqn_overflow_anti_replay_and_t3560]
  [BẮT ĐƯỢC] C8 K_NASint P0 0x02 -> 0x04 (giá trị RRC)                  -> 1 failed in 4.63s  [test_1_unit_kdf_and_independent_cmac_three_messages]
  [BẮT ĐƯỢC] C9 K_AMF giữ tiền tố imsi-                                 -> 1 failed in 2.27s  [test_1_unit_kdf_and_independent_cmac_three_messages]
  [BẮT ĐƯỢC] C10 UE bỏ kiểm replayed UE security capabilities           -> 1 failed, 2 passed in 3.64s  [test_3_negative_smc_bit_flip_reject_24_and_capabilities_mismatch_reject_23]
  [BẮT ĐƯỢC] C11 UE nhận 5G-IA0                                         -> 1 failed, 2 passed in 3.91s  [test_3_negative_smc_bit_flip_reject_24_and_capabilities_mismatch_reject_23]
  [BẮT ĐƯỢC] C12 Reject luôn không bảo vệ (kể cả khi có ngữ cảnh cũ)    -> 1 failed, 2 passed in 3.58s  [test_3_negative_smc_bit_flip_reject_24_and_capabilities_mismatch_reject_23]
  [BẮT ĐƯỢC] C13 UE chấp nhận SMC không bảo vệ (bỏ nhánh 0x5D trơn)     -> 1 failed, 2 passed in 3.52s  [test_3_negative_smc_bit_flip_reject_24_and_capabilities_mismatch_reject_23]
  [BẮT ĐƯỢC] C14 UE không gửi IMEISV khi được hỏi                       -> 1 failed, 1 passed in 2.55s  [test_2_e2e_aka_to_smc_and_tshark_dissection]
  [BẮT ĐƯỢC] C15 AMF không chạy T3560 cho SMC                           -> 1 failed, 1 passed in 4.50s  [test_2_e2e_aka_to_smc_and_tshark_dissection]
  [BẮT ĐƯỢC] C16 AMF nhận SMC Complete với mọi header type              -> 1 failed, 2 passed in 4.43s  [test_3_negative_smc_bit_flip_reject_24_and_capabilities_mismatch_reject_23]
  [BẮT ĐƯỢC] C17 SMC mã hóa luôn (hdr 3 cũng mã hóa)                    -> 1 failed in 2.63s  [test_1_unit_kdf_and_independent_cmac_three_messages]
  [BẮT ĐƯỢC] C18 DIRECTION đảo (UL dùng 1)                              -> 1 failed in 2.55s  [test_1_unit_kdf_and_independent_cmac_three_messages]
  Tổng: test bắt được 18/18 đột biến
```

#### `review/t26_mutations.py` và `review/t25_mutations.py`:
```
  [BẮT ĐƯỢC] B1 UE lại phân loại DL-DCCH theo channel (lỗi P171)        -> 1 failed, 40 passed in 6.85s  [test_29_air_dl_dcch_only_from_base_station_of_target_cell]
  [BẮT ĐƯỢC] B2 UE coi UNICAST là DL-DCCH                               -> 1 failed, 40 passed in 7.02s  [test_29_air_dl_dcch_only_from_base_station_of_target_cell]
  [LỌT    ] B3 UE chỉ nhận DL_DCCH_MESSAGE, bỏ DL_DCCH (thử độ phủ: gNB chỉ gửi DL_DCCH_MESSAGE) -> 61 passed in 10.93s
  Tổng: test bắt được 2/3 đột biến
  [BẮT ĐƯỢC] A1 MAC xử lý RAR ở mọi state (bỏ RAR khỏi bảng state)      -> 1 failed, 21 passed in 5.22s  [test_22_second_rar_in_wait_msg4_is_dropped[rrc]]
  [LỌT    ] A2 MAC xử lý Msg4 RRCSetup ở mọi state                     -> 61 passed in 11.36s
  [BẮT ĐƯỢC] A3 MAC xử lý Msg4 RRCReject ở mọi state                    -> 1 failed, 25 passed in 5.29s  [test_24_rar_and_duplicate_msg4_when_rrc_connected_are_dropped[rrc]]
  [BẮT ĐƯỢC] A4 bản tin RACH sai state lại đẩy lên on_other_message (vòng cũ) -> 1 failed, 21 passed in 5.59s  [test_22_second_rar_in_wait_msg4_is_dropped[rrc]]
  [BẮT ĐƯỢC] A5 AirProcess UL-DCCH nhận từ mọi loại thực thể            -> 1 failed, 41 passed in 8.23s  [test_30_air_ul_dcch_only_from_ue_with_sender_identity]
  [BẮT ĐƯỢC] A6 AirProcess UL-DCCH giữ ue_id người gửi tự khai          -> 1 failed, 41 passed in 8.07s  [test_30_air_ul_dcch_only_from_ue_with_sender_identity]
  [BẮT ĐƯỢC] A7 AirProcess UL-DCCH lấy pci trong bản tin                -> 1 failed, 41 passed in 10.26s  [test_30_air_ul_dcch_only_from_ue_with_sender_identity]
  [BẮT ĐƯỢC] A8 AirProcess DL-DCCH nhận từ mọi loại thực thể            -> 1 failed, 40 passed in 6.89s  [test_29_air_dl_dcch_only_from_base_station_of_target_cell]
  [BẮT ĐƯỢC] A9 AirProcess DL-DCCH lấy pci trong bản tin                -> 1 failed, 40 passed in 6.85s  [test_29_air_dl_dcch_only_from_base_station_of_target_cell]
  [BẮT ĐƯỢC] A10 gNB UL-DCCH bỏ so ue_id với chủ C-RNTI                 -> 1 failed, 41 passed in 8.10s  [test_30_air_ul_dcch_only_from_ue_with_sender_identity]
  [BẮT ĐƯỢC] A11 gNB UL-DCCH thiếu ue_id thì cho qua                    -> 1 failed, 42 passed in 8.91s  [test_31_gnb_ul_dcch_requires_ue_id_to_match_c_rnti_owner]
  [BẮT ĐƯỢC] A12 gNB _send_over_air không air_client thì lặng lẽ bỏ     -> 1 failed, 48 passed in 8.95s  [test_37_gnb_without_air_client_raises_on_send]
  [BẮT ĐƯỢC] A13 gNB DLInformationTransfer bỏ raise sớm (PDCP tăng SN rồi mới raise) -> 1 failed, 48 passed in 9.22s  [test_37_gnb_without_air_client_raises_on_send]
  [BẮT ĐƯỢC] A14 gNB N2 không loop: bỏ coro.close() (cả hai chỗ)        -> 1 failed, 49 passed, 4 warnings in 9.63s  [test_38_gnb_n2_without_event_loop_logs_error_and_closes_coroutine]
  [BẮT ĐƯỢC] A15 gNB N2 không loop: bỏ logger.error (InitialUE)         -> 1 failed, 49 passed in 9.22s  [test_38_gnb_n2_without_event_loop_logs_error_and_closes_coroutine]
  [BẮT ĐƯỢC] A16 UE chuyển mọi bản tin không phải DCCH cho MAC (Z10 của Review 24) -> 1 failed, 33 passed in 5.55s  [test_27_other_message_types_do_not_loop_between_mac_and_rrc[BROADCAST-rrc]]
  Tổng: test bắt được 15/16 đột biến
```
