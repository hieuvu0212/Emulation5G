# Hồ sơ nghiệm thu Task T2.3 — NAS Security Mode Command / Complete / Reject

Ngày thực hiện: 2026-11-08.
Dự án: Emu5G — Bộ giả lập báo hiệu 5G SA (và so sánh 4G LTE).
Nhánh: `main`.
Người thực hiện: Antigravity (Gemini 3.8 Flash).

Toàn bộ số liệu dưới đây do chính lần chạy này in ra, dán nguyên văn, không chép từ hồ sơ trước.

---

## 1. Danh sách Commit và các File Thay đổi trong Task T2.3

### 1.1 Danh sách Commit (theo từng bước nhỏ, không `--amend`)

| STT | Mã commit | Tiêu đề commit | Nội dung chính |
|---|---|---|---|
| 1 | `e48fed4` | `feat(nas): NAS security context va codec SMC/Complete/Reject (T2.3)` | Tạo `emu5g/nas/security.py` (`NasSecurityContext`, `NasSecurityError`, `derive_nas_keys`, hằng thuật toán và security header type, danh sách bản tin miễn bảo vệ). Cập nhật `emu5g/nas/fgmm.py` thêm hàm mã hóa/giải mã `UESecCap`, `SecurityModeCommand` (`0x5D`), `SecurityModeComplete` (`0x5E`), `SecurityModeReject` (`0x5F`). |
| 2 | `bd6b1e7` | `feat(amf,ue): tich hop thu tuc NAS Security Mode (T2.3)` | Bổ sung `imeisv` vào `data/subscribers.yaml` và `emu5g/ue/usim.py`; khóa luồng và kiểm đóng file trong `emu5g/collector/pcapng.py`; bổ sung trường bảo mật NAS trong `emu5g/amf/ue_ctx.py`; cài đặt `initiate_smc`, `handle_security_mode_complete`, `handle_security_mode_reject`, `protect_dl_nas`, `unprotect_ul_nas` trong `emu5g/amf/auth.py`; tích hợp tự động khởi phát SMC sau `Authentication Response` và giải bảo vệ UL NAS trong `emu5g/amf/n2.py`; cài đặt xử lý SMC, kiểm tra capabilities/MAC/thuật toán, gửi `Security Mode Complete` (type 4, kèm `IMEISV` và `NASContainer` chứa lại `Registration Request`) hoặc `Security Mode Reject` (`#23` / `#24`) và chống phát lại trong `emu5g/ue/nas.py` và `emu5g/ue/rrc_conn.py`. |
| 3 | `1a1166f` | `test(nas): kiem thu don vi, tich hop va ca bien cho T2.3` | Tạo `tests/test_t2_3_nas_security.py` kiểm thử KDF & CMAC/AES-CTR độc lập trên 3 bản tin, tích hợp E2E UDM + AUSF + AMF + gNB + AirProcess + UE + giải mã `tshark`, kiểm thử ca âm (`#24`, `#23`, ngữ cảnh cũ active vs chưa active), NAS COUNT UL/DL độc lập, tràn `SQN 255 -> 0`, chống phát lại và bộ định thời `T3560`. |
| 4 | `e031ca4` | `fix(amf): huy T3560 khi dung N2 server va thu lai bind cong khi OS chua nha` | Hủy timer `T3560` của các ngữ cảnh UE khi gọi `AmfN2Server.stop()` và thử lại bind cổng N2 tối đa 10 lần (cách 50 ms) nếu hệ điều hành chưa kịp nhả cổng từ test trước. |
| 5 | *HEAD* | `docs: ho so nghiem thu T2.3` | Hồ sơ nghiệm thu Task T2.3 này. |

### 1.2 Bảng tổng hợp các File Tạo mới / Chỉnh sửa

| File | Trạng thái | Mô tả thay đổi |
|---|---|---|
| [`emu5g/nas/security.py`](file:///d:/InternViettel/Emu5G/emu5g/nas/security.py) | Tạo mới | Lớp `NasSecurityContext` quản lý khóa `K_AMF`, `K_NASenc`, `K_NASint`, bộ đếm 24-bit `ul_count`/`dl_count` (`overflow(16) \|\| SQN(8)`), `BEARER = 0`, bảo vệ/giải bảo vệ NAS PDU theo thứ tự Encrypt-then-MAC (`128-NEA2` trên phần thông điệp NAS bên trong, `128-NIA2` trên `SQN \|\| payload`), xác thực MAC hằng thời gian bằng `hmac.compare_digest` trước khi giải mã, ước lượng `COUNT` khi `SQN` tràn `255 -> 0` và chống phát lại (`max_rx_ul_count` / `max_rx_dl_count`). |
| [`emu5g/nas/fgmm.py`](file:///d:/InternViettel/Emu5G/emu5g/nas/fgmm.py) | Chỉnh sửa | Thêm `encode_ue_sec_cap`, `decode_ue_sec_cap`, `build_security_mode_command`, `decode_security_mode_command`, `build_security_mode_complete`, `decode_security_mode_complete`, `build_security_mode_reject`, `decode_security_mode_reject`. |
| [`emu5g/amf/ue_ctx.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/ue_ctx.py) | Chỉnh sửa | Thêm các trường `k_amf`, `k_nas_enc`, `k_nas_int`, `selected_nas_enc_alg`, `selected_nas_int_alg`, `nas_sec_ctx`, `nas_security_active`, `smc_pending`, `last_smc_pdu`, `imeisv`, `reg_request_raw`, `sec_reject_cause` vào `AmfUeContext`. |
| [`emu5g/amf/auth.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/auth.py) | Chỉnh sửa | Bổ sung dẫn xuất khóa `K_AMF`/`K_NASenc`/`K_NASint` khi xác nhận `5G-AKA` thành công; cài đặt `initiate_smc` (gửi SMC header type `3`, bật `T3560` phát lại tối đa 4 lần mỗi 6 s giờ ảo), `handle_security_mode_complete`, `handle_security_mode_reject`, `protect_dl_nas`, `unprotect_ul_nas`; phát `TraceEvent` có cả `raw_hex` (bản tin bảo vệ trên đường truyền) và `plain_hex` (bản tin NAS bên trong sau giải mã). |
| [`emu5g/amf/n2.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/n2.py) | Chỉnh sửa | Lưu nguyên bản `Registration Request` ban đầu vào `ctx.reg_request_raw`; tự động gọi `initiate_smc` sau khi `handle_authentication_response` thành công (`auto_smc=True`); kiểm tra và giải bảo vệ UL NAS PDU trên `UplinkNASTransport` (chặn bản tin không bảo vệ sau khi ngữ cảnh bảo mật đã kích hoạt trừ các bản tin được miễn theo TS 24.501 §4.4.4.3); hủy `T3560` khi `stop()`. |
| [`emu5g/ue/nas.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/nas.py) | Chỉnh sửa | Cài đặt `handle_security_mode_command` và luồng bảo vệ/giải bảo vệ NAS phía UE: kiểm tra header type `3`, kiểm tra khớp `Replayed UE security capabilities` (sai -> `Security Mode Reject #23`), từ chối `5G-IA0` hoặc thuật toán không hỗ trợ (`#24`), xác thực MAC-I bằng `hmac.compare_digest` (sai -> `#24`), bảo vệ `Security Mode Reject` bằng ngữ cảnh cũ nếu đã có ngữ cảnh bảo mật NAS kích hoạt từ trước hoặc gửi không bảo vệ (`sec_hdr = 0`) nếu chưa có; khi hợp lệ thì kích hoạt ngữ cảnh mới và gửi `Security Mode Complete` (`0x5E`, header type `4`) mang `IMEISV` và `NASContainer` (chứa lại toàn bộ `Registration Request`). |
| [`emu5g/ue/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py) | Chỉnh sửa | Truyền `imeisv` từ `Usim` sang `UeNas`; ghi `plain_hex` từ `UeNas.pop_last_tx_plain_hex()` vào `TraceEvent` của `ULInformationTransfer` để `PcapNGWriter` xuất kèm khung giải mã cho Wireshark/`tshark`. |
| [`emu5g/ue/usim.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/usim.py) | Chỉnh sửa | Bổ sung thuộc tính `imeisv` (mặc định `"1122334455667701"`, đọc từ `data/subscribers.yaml` nếu có). |
| [`data/subscribers.yaml`](file:///d:/InternViettel/Emu5G/data/subscribers.yaml) | Chỉnh sửa | Bổ sung trường `imeisv` 16 chữ số cho các thuê bao thử nghiệm. |
| [`emu5g/collector/pcapng.py`](file:///d:/InternViettel/Emu5G/emu5g/collector/pcapng.py) | Chỉnh sửa | Thêm `threading.Lock` (`_lock`) và kiểm tra file đóng trong `PcapNGWriter.write_event` / `close` để tránh tranh chấp ghi từ nhiều luồng. |
| [`tests/test_t2_3_nas_security.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_3_nas_security.py) | Tạo mới | Bộ kiểm thử đơn vị, tích hợp E2E + `tshark`, ca âm bảo mật và ca biên cho T2.3. |

---

## 2. Bảng Giả định, Lựa chọn Thiết kế và Giải trình Kỹ thuật (Ghi rõ theo yêu cầu đề bài)

| Chủ đề / Module | Yêu cầu / Tham chiếu 3GPP | Giả định & Quyết định Thiết kế Cụ thể trong Emu5G | Vị trí Mã nguồn Liên quan |
|---|---|---|---|
| **Định dạng `SUPI` trong hàm dẫn xuất `K_AMF` (TS 33.501 Annex A.7)** | TS 33.501 Annex A.7 quy định: `FC = 0x6D`, `P0 = SUPI` (chuỗi UTF-8/ASCII của IMSI hoặc NAI), `L0 = length of SUPI`, `P1 = ABBA`, `L1 = length of ABBA`. | **Giả định thống nhất giữa UE và AMF:** Trong dự án, `supi` lưu trong ngữ cảnh có dạng `"imsi-001010000000001"` hoặc `"001010000000001"`. Khi đưa vào KDF Annex A.7 (`derive_k_amf` trong `emu5g/crypto/kdf.py`, gọi bởi `derive_nas_keys` trong `emu5g/nas/security.py`), tiền tố `"imsi-"` được cắt bỏ (`clean_supi = supi[5:] if supi.startswith("imsi-") else supi`), chỉ mã hóa ASCII đúng 15 chữ số IMSI (`b"001010000000001"`, `L0 = 0x000F`). `ABBA` mặc định là `b"\x00\x00"` (`L1 = 0x0002`). Cả UE (`UeNas`), AMF (`AmfAuthController`) và hàm đối chiếu độc lập trong `tests/test_t2_3_nas_security.py` đều dùng cùng quy ước này. | [`emu5g/crypto/kdf.py`](file:///d:/InternViettel/Emu5G/emu5g/crypto/kdf.py)<br>[`emu5g/nas/security.py`](file:///d:/InternViettel/Emu5G/emu5g/nas/security.py) |
| **Dẫn xuất khóa thuật toán `K_NASenc` và `K_NASint` (TS 33.501 Annex A.8)** | TS 33.501 Annex A.8: `FC = 0x69`, `P0 = algorithm type distinguisher` (`0x01` cho NAS encryption, `0x02` cho NAS integrity), `L0 = 0x0001`, `P1 = algorithm identity` (`0x02` cho `128-NEA2`/`128-NIA2`, `0x00` cho `NEA0`), `L1 = 0x0001`. Khóa 128-bit lấy 16 byte cuối (128 bit thấp nhất) của đầu ra HMAC-SHA-256 32 byte. | Dùng hằng `P0_NAS_ENC = 0x01`, `P0_NAS_INT = 0x02` từ `emu5g/crypto/kdf.py` (`derive_alg_key`), lấy `digest()[-16:]`. Không bao giờ dùng chung khóa hoặc tráo `P0` giữa mã hóa và toàn vẹn. | [`emu5g/crypto/kdf.py`](file:///d:/InternViettel/Emu5G/emu5g/crypto/kdf.py)<br>[`emu5g/nas/security.py`](file:///d:/InternViettel/Emu5G/emu5g/nas/security.py) |
| **Cấu trúc `NAS COUNT` 24-bit, `BEARER`, `DIRECTION` (TS 33.501 §6.4.3.1, Annex D)** | `NAS COUNT` dài 24 bit (đặt trong trường 32-bit big-endian với 8 bit cao bằng `0`): `COUNT = (overflow_16bit << 8) \| sqn_8bit`. Hai chiều độc lập: Uplink (`DIRECTION = 0`) và Downlink (`DIRECTION = 1`). `BEARER = 0` (5 bit `00000`) cho kết nối 3GPP access. | `NasSecurityContext` duy trì hai bộ đếm độc lập `ul_count` và `dl_count` (khởi tạo bằng `0` khi tạo ngữ cảnh mới). Khi `SQN` trên đường truyền quay vòng từ `255 -> 0` (`rx_sqn < last_sqn`), phía nhận ước lượng `est_overflow = last_overflow + 1`; nếu tại `est_count` đó MAC không khớp nhưng ngữ cảnh vừa ở đầu phiên (`last_count >= 0`) thì chỉ chấp nhận khi `est_count > last_count` và MAC khớp tuyệt đối, nhờ đó phân biệt chính xác giữa tràn `SQN 255 -> 0` hợp lệ và bản tin phát lại cùng epoch. | [`emu5g/nas/security.py`](file:///d:/InternViettel/Emu5G/emu5g/nas/security.py) |
| **Thứ tự Bảo vệ (Encrypt-then-MAC) và Phạm vi Mã hóa / Tính MAC (TS 24.501 §4.4.3, TS 33.501 §D.2/D.3)** | Khung NAS bảo vệ gồm: `EPD (1B, 0x7E) \|\| SecHdrType (1B) \|\| MAC (4B) \|\| SQN (1B) \|\| InnerNAS`. `128-NEA2` chỉ mã hóa `InnerNAS` (không mã hóa byte `SQN`), và **không** mã hóa khi `SecHdrType == 3` (`Security Mode Command`) hoặc `SecHdrType == 1`. `128-NIA2` tính CMAC trên `SQN (1B) \|\| CipheredOrPlainInnerNAS`. | Khi bảo vệ (`protect_nas_pdu`): nếu `sec_hdr_type in (2, 4)` và `enc_alg != 0` thì mã hóa `plain_pdu` trước, sau đó tính `MAC = compute_nia2(k_nas_int, count, bearer=0, direction, bytes([sqn]) + payload)`. Khi giải bảo vệ (`unprotect_nas_pdu`): tính `expected_mac` trên `bytes([sqn]) + wire_payload`, so sánh hằng thời gian bằng `hmac.compare_digest(rx_mac, expected_mac)` **trước** khi giải mã `wire_payload` và **trước** khi cập nhật `max_rx_count`. | [`emu5g/nas/security.py`](file:///d:/InternViettel/Emu5G/emu5g/nas/security.py) |
| **Xử lý `Security Mode Reject` (`0x5F`) và Ngữ cảnh Bảo mật Cũ (TS 24.501 §5.4.2.5)** | Nếu UE từ chối SMC: (1) `Replayed UE security capabilities` khác bản UE đã gửi trong `Registration Request` -> cause `#23` (`UE security capabilities mismatch`); (2) Sai MAC, bản tin SMC không bảo vệ (header type khác `3`), chọn `5G-IA0`, hoặc chọn thuật toán UE không hỗ trợ -> cause `#24` (`Security mode rejected, unspecified`). Nếu UE chưa có ngữ cảnh bảo mật 5G NAS hiện hành thì gửi `Security Mode Reject` không bảo vệ (`sec_hdr = 0`); nếu đã có ngữ cảnh bảo mật cũ đang kích hoạt thì giữ nguyên ngữ cảnh cũ và gửi `Security Mode Reject` được bảo vệ bằng ngữ cảnh cũ (`sec_hdr = 2`). | `UeNas.handle_security_mode_command` xây dựng ngữ cảnh ứng viên (`candidate_ctx`) để kiểm tra SMC mà không ghi đè `self.sec_ctx` hiện hành cho tới khi toàn bộ kiểm tra capabilities, thuật toán và MAC đều thành công. Nếu thất bại, `self.sec_ctx` cũ (nếu có) vẫn nguyên vẹn và được dùng để bảo vệ `Security Mode Reject` với `SEC_HDR_INTEGRITY_CIPHERED` (`2`); nếu chưa có `self.sec_ctx` thì gửi `Security Mode Reject` dạng plain (`0`). | [`emu5g/ue/nas.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/nas.py) |
| **Ghi hai khung PCAPNG (Ciphered + Plaintext) cho `Security Mode Complete` (Phụ lục B & PLAN §5.2)** | `Security Mode Complete` (`0x5E`) dùng `security_header_type == 4` (đã mã hóa phần thông điệp NAS bên trong). Theo `PcapNGWriter.write_event`, khi `plain_hex != raw_hex`, collector ghi khung thứ nhất là bản tin trên đường truyền (`raw_hex`, `tshark` thấy `nas-5gs.security_header_type == 4`) và khung thứ hai có `comment="plaintext"` chứa bản tin rõ (`plain_hex`, `tshark` giải được `nas-5gs.mm.message_type == 0x5e`, `nas-5gs.mm.imeisv`, và `Registration Request` `0x41` trong `NAS message container`). | Cả phía UE (`UeRrcConnController.send_ul_information_transfer`) và phía AMF (`AmfAuthController.handle_security_mode_complete` / `unprotect_ul_nas`) đều điền `raw_hex` là PDU bảo vệ trên đường truyền và `plain_hex` là PDU NAS bên trong sau giải mã. `tshark` kiểm tra trên file PCAPNG đạt 0 malformed, 0 expert warnings, thấy cả `0x5d` (header type `3`), `security_header_type == 4`, và `0x5e` kèm `imeisv`. | [`emu5g/collector/pcapng.py`](file:///d:/InternViettel/Emu5G/emu5g/collector/pcapng.py)<br>[`emu5g/amf/auth.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/auth.py)<br>[`emu5g/ue/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py) |
| **Ghi nhận về Probe `P174` trong `review/t26_probes.py` và `P169` trong `review/t24_probes.py`** | Không viết mã chỉ để probe in "đúng"; nếu probe mâu thuẫn thì ghi rõ vào hồ sơ. | - `P174` (`review/t26_probes.py`): Như chính docstring của `review/t26_probes.py` và Review 26 §3.2 ghi rõ, đây là điểm đo trước của Reviewer cho task sau khi nối `UeIdleController` vào `AirClient` (`UeIdleController.handle_broadcast_message` thuộc T0.6 không nằm trong phạm vi T2.3). Chúng tôi giữ nguyên không can thiệp.<br>- `P169` (`review/t24_probes.py`): Ghi nhận lịch sử từ Review 23 về tên hàm `test_7` trong `tests/test_t1_1_rach_rrc_setup.py`. | [`review/t26_probes.py`](file:///d:/InternViettel/Emu5G/review/t26_probes.py)<br>[`review/t24_probes.py`](file:///d:/InternViettel/Emu5G/review/t24_probes.py) |

---

## 3. Kiểm kê các Nhánh Bảo mật và Ca biên Đã Cài đặt

1. **Chống suy giảm thuật toán (Downgrade Attack):**
   - UE lưu chính xác byte `UESecCap` đã gửi trong `Registration Request` (`self.sent_ue_sec_cap_bytes`). Khi nhận `Security Mode Command`, UE so sánh byte-for-byte với trường `UESecCap` được AMF phát lại; nếu khác nhau dù chỉ 1 bit, UE từ chối ngay với `Security Mode Reject` cause `#23` (`UE security capabilities mismatch`).
   - UE từ chối `Security Mode Command` chọn `5G-IA0` (`0x00`) cho bảo vệ toàn vẹn hoặc chọn thuật toán không nằm trong tập hỗ trợ của UE (`128-5G-EA2`, `128-5G-IA2`, và `5G-EA0` chỉ khi `allow_nea0=True`), gửi `Security Mode Reject` cause `#24`.
2. **Xác thực MAC trước khi giải mã (Verify-then-Decrypt) & So sánh hằng thời gian:**
   - `NasSecurityContext.unprotect_nas_pdu` kiểm tra `hmac.compare_digest(rx_mac, expected_mac)` trước khi gọi `compute_nea2` để giải mã. Nếu MAC sai, hàm ném `NasSecurityError(..., cause=24)` ngay lập tức, không giải mã và không cập nhật `max_rx_ul_count` / `max_rx_dl_count`.
3. **Chống phát lại (Anti-Replay) và Tràn `SQN 255 -> 0`:**
   - Mỗi chiều UL và DL lưu `max_rx_ul_count` / `max_rx_dl_count` (khởi tạo `-1`). Bản tin có `est_count <= max_rx_count` bị từ chối với `NasSecurityError("Replayed NAS message detected ...")` và bị tầng NAS bỏ lặng lẽ.
   - Khi `SQN` tăng đến `255` rồi quay về `0`, byte `SQN` trên đường truyền là `0x00 < 0xFF`, phía nhận tự động cộng `1` vào `overflow` 16-bit (`est_count = ((last_overflow + 1) << 8) | 0 = 256`), xác thực MAC với `COUNT = 256` và cập nhật `max_rx_count = 256`.
4. **Bộ định thời `T3560` phía AMF cho `Security Mode Command`:**
   - Khi gửi `Security Mode Command`, AMF khởi động `T3560` (6000 ms giờ ảo). Mỗi lần hết hạn, AMF gửi lại đúng PDU `Security Mode Command` đã bảo vệ trước đó (`ctx.last_smc_pdu`), tối đa 4 lần phát lại (tổng cộng 5 lần gửi). Ở lần hết hạn thứ 5, AMF hủy thủ tục SMC (`ctx.smc_pending = False`, `ctx.state = "5GMM-DEREGISTERED"`). Khi nhận `Security Mode Complete` hoặc `Security Mode Reject`, `T3560` được hủy ngay lập tức.
5. **Không lộ khóa mật mã ở mức log `INFO`:**
   - Mọi log tại `emu5g/nas/security.py`, `emu5g/amf/auth.py`, `emu5g/ue/nas.py`, `emu5g/ue/usim.py` không ghi giá trị hex của `K`, `OPc`, `K_AUSF`, `K_SEAF`, `K_AMF`, `K_NASenc`, `K_NASint` ở mức `INFO` (được kiểm tra tự động bằng `caplog` trong `test_2_e2e_aka_to_smc_and_tshark_dissection`).

---

## 4. Kết quả Đo kiểm NGUYÊN VĂN (Verbatim Output)

Mọi lệnh chạy tuần tự, không song song; môi trường `$env:PYTHONIOENCODING='utf-8'`; trình thông dịch `review\.venv\Scripts\python.exe`.

### 4.1 Ba (03) lần chạy `pytest tests` đầy đủ (gồm test `slow`)

#### Lần 1:
```
> review\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider --durations=5
........................................................................ [ 23%]
........................................................................ [ 46%]
........................................................................ [ 70%]
........................................................................ [ 93%]
...................                                                      [100%]
============================= slowest 5 durations =============================
14.15s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
4.34s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
3.07s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
2.24s call     tests/test_t0_6_broadcast_s_criterion.py::test_24_mutations_s5_and_s6_and_s7
2.23s call     tests/test_t1_1_rach_rrc_setup.py::test_5_successful_4step_rach_rrc_connected_and_tshark
307 passed in 79.73s (0:01:19)
```

#### Lần 2:
```
> review\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider --durations=5
........................................................................ [ 23%]
........................................................................ [ 46%]
........................................................................ [ 70%]
........................................................................ [ 93%]
...................                                                      [100%]
============================= slowest 5 durations =============================
14.17s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.64s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
3.07s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
2.10s call     tests/test_t0_2c_pdcp.py::test_pdcp_1000_roundtrips_srb1_srb2_drb
1.91s call     tests/test_t2_1_ngap_setup_init.py::test_6_r20_p124_to_p128_validation
307 passed in 75.57s (0:01:15)
```

#### Lần 3:
```
> review\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider --durations=5
........................................................................ [ 23%]
........................................................................ [ 46%]
........................................................................ [ 70%]
........................................................................ [ 93%]
...................                                                      [100%]
============================= slowest 5 durations =============================
14.15s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
4.32s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
3.07s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
2.59s call     tests/test_t0_2c_pdcp.py::test_pdcp_1000_roundtrips_srb1_srb2_drb
1.85s call     tests/test_t2_3_nas_security.py::test_2_e2e_aka_to_smc_and_tshark_dissection
307 passed in 76.42s (0:01:16)
```

---

### 4.2 Ba (03) lần chạy `pytest tests -m "not slow" -W error::RuntimeWarning`

#### Lần 1:
```
> review\.venv\Scripts\python.exe -m pytest tests -m "not slow" -q -p no:cacheprovider -W error::RuntimeWarning
........................................................................ [ 23%]
........................................................................ [ 47%]
........................................................................ [ 71%]
........................................................................ [ 94%]
................                                                         [100%]
304 passed, 3 deselected in 51.05s
```

#### Lần 2:
```
> review\.venv\Scripts\python.exe -m pytest tests -m "not slow" -q -p no:cacheprovider -W error::RuntimeWarning
........................................................................ [ 23%]
........................................................................ [ 47%]
........................................................................ [ 71%]
........................................................................ [ 94%]
................                                                         [100%]
304 passed, 3 deselected in 52.00s
```

#### Lần 3:
```
> review\.venv\Scripts\python.exe -m pytest tests -m "not slow" -q -p no:cacheprovider -W error::RuntimeWarning
........................................................................ [ 23%]
........................................................................ [ 47%]
........................................................................ [ 71%]
........................................................................ [ 94%]
................                                                         [100%]
304 passed, 3 deselected in 51.53s
```

---

### 4.3 Kết quả chạy các kịch bản Probe (`t26_probes.py` .. `t19_probes.py`)

```
=== review/t26_probes.py ===
[P174] UeIdleController nhận bản tin msg_type=UNICAST, source_id=ue_2 (một UE), channel bcch.bch -> trả True; ô trong cache: ['ue_2'] (đúng: False, không có 'ue_2'; chỉ BROADCAST do Air ghi source_id trạm gốc mới là thông tin hệ thống)
=== review/t25_probes.py ===
[mạng] (state, C-RNTI) ue_1=('RRC_CONNECTED', 10), ue_2=('RRC_CONNECTED', 11)
[P171] ue_2 gửi UNICAST (target ue_1, channel nr-rrc.dl.dcch, C-RNTI 10) -> NAS tới UeNas của ue_1: [] (đúng: []; Review 24 §4.2 chỉ cho DL-DCCH từ gNB/eNB; UE chỉ coi msg_type DL-DCCH là DL-DCCH, hoặc Air không chuyển UNICAST mang kênh RRC)
[P172] UL-DCCH giả từ ue_2 cho C-RNTI 10 + UL-DCCH thật của ue_1 -> gNB chuyển lên AMF: [('UplinkNAS', 10, b'~\x00THAT_UE1')] (đúng: chỉ ('UplinkNAS', 10, b'~\x00THAT_UE1'))
[P173] gNB không air_client: send_dl_information_transfer -> raise ConnectionError; PDCP tx_sn trước 0, sau 0 (đúng: raise, SN không đổi)
=== review/t24_probes.py ===
[mạng] (state, C-RNTI) ue_1=('RRC_CONNECTED', 10), ue_2=('RRC_CONNECTED', 11); NAS gNB đã chuyển lên AMF: [('InitialUE', 10), ('InitialUE', 11)]
[P165] UE ue_2 gửi DL_DCCH_MESSAGE (ue_id=ue_1, C-RNTI 10) qua Air -> NAS tới UeNas của ue_1: []; gNB pci 2 gửi DL-DCCH ghi pci=1 cho ue_1 -> [] (đúng: [] và []; AirProcess chỉ nhận DL-DCCH từ gnb/enb và lấy pci theo thực thể gửi, như RAR/Msg4/BROADCAST đã làm)
[P166] UE ue_2 gửi UL_DCCH_MESSAGE với C-RNTI 10 của ue_1 -> gNB chuyển lên AMF: [] (đúng: []; AirProcess ghi ue_id = thực thể gửi như với Msg3, gNB so ue_id đó với ngữ cảnh của C-RNTI)
[P167] GnbRrcConnController không air_client: send_dl_information_transfer -> raise ConnectionError (đúng: raise như phía UE; Review 23 §4.2 chỉ yêu cầu phía UE, đây là mục mới)
[P168] UeRrcConnController(..., send_callback=...) -> TypeError (UeRrcConnController.__init__() got an unexpected keyword argument 'send_callback') (đúng: TypeError; nhận rồi bỏ lặng lẽ làm người gọi tưởng bản tin đi qua callback)
[P169] test_t1_1 có test_7a: False; test_7b: False; test_7 cũ: True (hồ sơ §2 khai 'tách thành 2 test riêng biệt test_7a_... và test_7b_...')
=== review/t23_probes.py ===
[P159] chưa UE nào làm RACH (không ai có C-RNTI); gNB gửi DL-DCCH không ue_id cho C-RNTI 21, 12, 31 -> UE tên ue_1/ue_2 nhận: {'ue_1': [], 'ue_2': []}; UE tên alpha/beta nhận: {'alpha': [], 'beta': []} (đúng: không UE nào nhận, ở cả hai bộ tên; định tuyến không được phụ thuộc tên thực thể)
[P160] hai UE ['ue_1', 'ue_2'] tranh chấp rồi cùng RRC_CONNECTED; chủ C-RNTI={17: 'ue_1', 10: 'ue_2'}; AirProcess._crnti_to_ue=không có bảng; DL-DCCH không ue_id cho từng C-RNTI -> socket nhận: {'ue_1': [], 'ue_2': []} (đúng: mỗi C-RNTI chỉ tới socket của chủ nó)
[P160] hai UE ['alpha', 'beta'] tranh chấp rồi cùng RRC_CONNECTED; chủ C-RNTI={10: 'alpha', 17: 'beta'}; AirProcess._crnti_to_ue=không có bảng; DL-DCCH không ue_id cho từng C-RNTI -> socket nhận: {'alpha': [], 'beta': []} (đúng: mỗi C-RNTI chỉ tới socket của chủ nó)
[P161] GnbRrcConnController: lớp có handle_msg1=False; đối tượng có handle_msg1=False; _handle_air_message gọi thuộc tính handle_msg1 của đối tượng: 0 lần (đúng: không còn handle_msg1 ở cả lớp lẫn đối tượng; Review 22 §4.2 Cách code 1 'hàm riêng, không công khai handle_msg1'; hồ sơ §1 khai 'xóa')
[P162] qua UeIdleController.start_rrc_setup rồi đổi UeRachController thành (77, 3) -> UeRrcConnController đọc (không có, không có); UeRrcConnController tạo trực tiếp có ra_response_window_ms: False (đúng: không có bản chép; Review 22 §4.1 Cách code 2 'Ai cần tham số RACH thì đọc ue.rach_controller.<tên>')
[P163] tạo UeRrcConnController không air_client, không có gì nghe 38400 -> (state, có socket, nối tới) = raise ValueError; có tiến trình lạ nghe 127.0.0.1:38400 -> raise ValueError; AirClient.send khi chưa connect -> raise ConnectionError (đúng: raise ở cả hai; Review 22 §4.2 Cách code 2, 3 'Chưa connect thì raise', 'raise nếu None hoặc sock is None. Bỏ khối tự tạo AirClient')
[P164] sau RAR (RRC, MAC)=('WAIT_MSG4', 'WAIT_MSG4'); MAC reset -> ('WAIT_MSG4', 'IDLE'); RRC nhận Msg4 -> MAC state=IDLE (đúng: MAC giữ IDLE; tầng RRC không đặt state của UeRachController)
=== review/t22_probes.py ===
[P151] không có AirProcess: start_rrc_setup(send_callback=tx) -> raise TypeError; bản tin qua send_callback: [] (đúng: raise, không bản tin nào đi; Review 21 §4.2 Cách code 1 'nhận air_client đã connect', Cách code 4 'bỏ send_callback trong AirClient.send')
[P152] AirClient.sock=None, có send_callback -> send() giao cho callback: 0 bản tin (đúng: 0; Air là đường duy nhất)
[P153] emu5g/ue/rrc_conn.py nối hai hằng chuỗi: []; GnbRrcConnController.handle_msg1 còn: False (đúng: [] và False; Review 21 §4.2 Cách code 2, 5)
[P154] t0=0: hai UE preamble 23 slot cùng lúc qua AirProcess; sau Msg2 (state, TC-RNTI)=[('WAIT_MSG4', 10), ('WAIT_MSG4', 10)]; số Msg1 gNB nhận=4; cuối (state, C-RNTI, thua tranh chấp, số lần phát lại)=[('RRC_CONNECTED', 10, False, 0), ('RRC_CONNECTED', 12, True, 2)] (đúng: cùng TC-RNTI sau Msg2; một UE thắng, UE kia thua, backoff theo BI rồi cả hai RRC_CONNECTED; Review 21 §4.2 Cách test)
[P154] t0=500: hai UE preamble 23 slot cùng lúc qua AirProcess; sau Msg2 (state, TC-RNTI)=[('WAIT_MSG4', 10), ('WAIT_MSG4', 10)]; số Msg1 gNB nhận=4; cuối (state, C-RNTI, thua tranh chấp, số lần phát lại)=[('RRC_CONNECTED', 10, False, 0), ('RRC_CONNECTED', 12, True, 2)] (đúng: cùng TC-RNTI sau Msg2; một UE thắng, UE kia thua, backoff theo BI rồi cả hai RRC_CONNECTED; Review 21 §4.2 Cách test)
[P155] AMF thật, UE im lặng 40 s giờ ảo: (t_ms, loại 5GMM) gNB nhận=[(0, '0x56'), (6000, '0x56'), (12000, '0x56'), (18000, '0x56'), (24000, '0x56')]; ngữ cảnh (state, t3560_count)=('5GMM-DEREGISTERED', 5); cảnh báo never awaited=[] (đúng: 0x56 năm lần ở ~0, 6000, 12000, 18000, 24000, rồi bỏ thủ tục; TS 24.501 §5.4.1.3.7 c; Review 21 §4.3 Cách test)
[P156] UeNas.send_ul_nas là coroutine, gọi từ luồng khác (luồng nhận Air) khi loop đang chạy -> số lần coroutine chạy: 1; cảnh báo: [] (đúng: 1, không cảnh báo; UeNas không giữ _loop nên rơi vào nhánh nuốt lỗi)
[P157] gNB gửi DL-DCCH (C-RNTI 11) không ghi ue_id -> UE nhận: {1: [], 2: []} (đúng: {1: [], 2: []} vì chưa UE nào làm RACH nên không ai có C-RNTI 11; không phát cho mọi UE; Review 23 sửa câu này, bản cũ ghi 'chỉ UE có C-RNTI 11' dễ hiểu lầm)
[P158] một UE qua AirProcess, Msg1 ở t=0: state sau 1.5 s thật = RRC_CONNECTED; (slot của Msg1 gNB nhận, slot trong RAR gNB gửi) = [(0, 0)] (đúng: RRC_CONNECTED ở mọi t; AirProcess khớp RAR theo (pci, slot, rapid), RAR của gNB phải mang slot của Msg1)
[P158] một UE qua AirProcess, Msg1 ở t=500: state sau 1.5 s thật = RRC_CONNECTED; (slot của Msg1 gNB nhận, slot trong RAR gNB gửi) = [(500, 500)] (đúng: RRC_CONNECTED ở mọi t; AirProcess khớp RAR theo (pci, slot, rapid), RAR của gNB phải mang slot của Msg1)
=== review/t21_probes.py ===
[P146] start_rrc_setup -> RRC_CONNECTED; lần gọi UeRachController/AirClient: {'start_rach': 1, '_transmit_msg1': 1, '_cancel_rar_window_timer': 2, '_handle_incoming_message': 2}; AirClient.sock=<object object at 0x000001A157918AE0>; bản tin qua send_callback: ['PRACH_MSG1', 'MSG3_RRC_SETUP_REQ', 'MSG4_RRC_SETUP', 'UL_DCCH_MESSAGE']; state của UeRachController=CONNECTED (đúng: RAR, Msg4 do UeRachController._handle_incoming_message xử lý qua AirClient đã connect tới AirProcess; UeRrcConnController không tự xử lý RAR_MSG2/MSG3, không gọi hàm riêng _transmit_msg1/_cancel_rar_window_timer của controller)
[P147] trong UeRrcConnController: [('msg_type == "RAR_MSG2"', 0), ('"MSG3_RRC_SETUP_REQ"', 0), ('def _start_backoff_retry', 0), ('def _on_rar_window_expired', 0), ('self.preamble_trans_max', 0), ('rach_controller._transmit_msg1', 0), ('rach_controller._cancel_rar_window_timer', 0), ('ra_response_window_ms', 0)] (đúng: 0 cho mọi mục; Review 20 §4.2 Cách code 1 'Xóa khối Msg1/RAR/Msg3/Msg4 ... _start_backoff_retry, _on_backoff_expired')
[P148] UeRrcConnController.ra_response_window_ms=không có, preamble_trans_max=không có; UeRachController (T0.2b) ra_response_window=10, preamble_trans_max=10 (đúng: một bộ tham số duy nhất, của UeRachController)
[P149] run_id mặc định (AMF lần 1, AMF lần 2, gNB, AmfAuth): ('f755434f-ad18-4d5e-9a92-a245d2d8b36a', '53817fbd-1257-4841-a227-1b1d10bf7d22', 'ecbde31b-3a31-456e-b152-a53a7a7463cb', '0b03dc55-d5af-4c6d-9d86-ef65a1cb58d4') (đúng: UUID mới cho mỗi lần chạy, PLAN §5; không gõ cứng)
[P150] AMF thật: Authentication Request đầu=1; sau 13 s giờ ảo (tick từ luồng khác như SimClock client), gNB nhận DL NAS (loại 5GMM): ['0x56', '0x56', '0x56'] (đúng: 0x56 ở t=0, 6000, 12000; TS 24.501 §5.4.1.3.7 b; P135 chỉ đúng với callback đồng bộ)
=== review/t20_probes.py ===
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
[P128] trace N2 của gNB (name, ts_sim_ms, run_id, src, l4.src): [('NGSetupRequest', 0, '73e8e8ba-3358-49d1-8dc3-084bfbf52311', 'gNB#1', '127.0.0.2:56599'), ('InitialUEMessage', 0, '73e8e8ba-3358-49d1-8dc3-084bfbf52311', 'gNB#1', '127.0.0.2:56599'), ('UplinkNASTransport', 0, '73e8e8ba-3358-49d1-8dc3-084bfbf52311', 'gNB#1', '127.0.0.2:56599')] (đúng: ts_sim_ms theo giờ ảo, run_id của lần chạy, src dạng gNB#1; PLAN §5)
[P129] AMF nhận InitialUEMessage (Registration Request), UDM/AUSF đang chạy -> số DownlinkNASTransport UE nhận trong 0.8 s: 1 (đúng sau T2.2a: 1 Authentication Request; AmfN2Server không gọi AmfAuthController)
[P130] UDM (RAND Test Set 1, SNN 5G:mnc001.mcc001.3gppnetwork.org): AMF trong AUTN=8000, MAC-A khớp tính độc lập=True, xresStar khớp=True, kausf khớp=True, SQN=000000000002 (đúng: 8000, True, True, True; TS 33.501 Annex A.2, A.4)
[P131] AUSF POST -> 201, Location=/nausf-auth/v1/ue-authentications/69015bae-3ccb-4e9f-a96d-fa473dc643bd; hxresStar khớp=True; PUT -> AUTHENTICATION_SUCCESS, kseaf khớp=True; PUT lần 2 cùng ngữ cảnh -> HTTP 404 (đúng: 201, có Location, True, AUTHENTICATION_SUCCESS, True; xác nhận lần 2 không được trả lại K_SEAF)
[P132] USIM nhận AUTN MAC đúng nhưng AMF=0x0000 (bit tách = 0) -> NON_5G_AUTH_UNACCEPTABLE (đúng: không chấp nhận; TS 33.501 §6.1.3.2 bước 6: ME kiểm bit tách AMF; sai thì Authentication Failure cause #26 non-5G authentication unacceptable, TS 24.501 §5.4.1.3.7)
[P133] USIM SQN_MS=0x20, mạng gửi SQN=2^47 (nhảy 1.4e14) -> SYNCH_FAILURE (đúng: SYNCH_FAILURE khi SEQ - SEQ_MS > Δ, TS 33.102 Annex C.2.2; hướng dẫn T2.2b: 'không so <= thô', Δ ví dụ 2^28)
[P134] AMF nhận RES* sai -> handle_authentication_response=False; số NAS AMF gửi xuống UE (gồm Authentication Request)=2 (đúng: có thêm Authentication Reject (0x58), hướng dẫn T2.2a 'Ca biên'; REVIEW_REQUEST §2 ghi 'AMF gửi Authentication Reject')
[P135] UE1 Authentication Request ở t=0, UE2 ở t=1000; T3560 hết hạn ở: [6000, 7000, 12000, 13000, 18000, 19000, 24000, 25000]; tổng số NAS gửi trong 30 s: 10 (đúng: hết hạn ở 6000 và 7000, mỗi lần gửi lại Authentication Request, tối đa 4 lần mỗi UE; TS 24.501 §5.4.1.3.7 c)
[P136] UE báo Synch failure 5 lần liên tiếp (AUTS hợp lệ, SQN_MS=0) -> hành động AMF: ['RESYNCH_INITIATED', 'RESYNCH_INITIATED', 'AUTHENTICATION_REJECT', 'AUTHENTICATION_REJECT', 'AUTHENTICATION_REJECT'] (đúng: giới hạn số lần đồng bộ lại liên tiếp (ví dụ 2) rồi Authentication Reject; hướng dẫn T2.2b Bẫy bảo mật)
[P137] Registration Request SUCI Profile A -> AMF ctx.suci scheme_id=1, raw_hex='0100f11000000101cbd; initiate_aka không override -> True, số NAS gửi=1 (đúng: True, 1; AMF chuyển SUCI Profile A cho AUSF/UDM, không gõ 'suci-0-001-01-0-0-0-')
[P138] AUTS hỏng 1 bit -> AUSF trả HTTP 403 (đúng: 403 từ UDM, AUSF chuyển lại)
[P139] vector C.4.3.1 tính lại độc lập (X25519, X9.63-KDF, AES-CTR, HMAC): {'pub': True, 'eph': True, 'z': True, 'ek': True, 'icb': True, 'mk': True, 'out': True}; scheme output dự án == vector: True; SIDF giải -> imsi-274012001002086 (đúng: mọi mục True, imsi-274012001002086)
[P140] tag sai 1 bit -> ValueError (SUCI MAC verification failed: integrity compromised); ciphertext sai 1 bit -> ValueError; số lần SIDF tạo AES khi tag sai: 0, sau đó với SUCI đúng: 1 (đúng: từ chối cả hai, 0 lần AES khi tag sai, 1 lần khi đúng; TS 33.501 C.3.3)
[P141] 100 lần SUCI Profile A cho MSIN 0000000001 -> SIDF giải đúng 100/100, số scheme output khác nhau 100 (đúng: 100/100, 100)
[P142] subscribers.yaml opc=cd63cb71954a9f4e48a5994e37a02baf; TS 35.208 Test Set 1: OP=cdc202d5..., OPc=cd63cb71954a9f4e48a5994e37a02baf (đúng: trường opc phải bằng OPc của Test Set 1 (cd63cb71...), không phải OP; hướng dẫn §0 mục 9 'chỉ dùng khóa thử của TS 35.208 Test Set 1')
=== review/t20_tshark.py ===
[P143] tshark NGAP (frame, ppid, crc, procCode, RAN id, AMF id, nRCellIdentity, msin, malformed, expert): ['1\t60\t1\t21\t\t\t\t\t\t', '2\t60\t1\t15\t7\t\t0x0000000123456789\t0000000001\t\t', '3\t60\t1\t4\t7\t1099511627775'] (đúng: ppid 60, CRC đúng, 21/15/4, RAN 7, AMF 1099511627775, cell 0x123456789, msin 0000000001, 0 malformed)
[P144] tshark luồng UE (frame, protocols, info, tx, selectedPLMN, malformed): ['1\texported_pdu:nr-rrc\tRRC Setup Request\t\t\t', '2\texported_pdu:nr-rrc:nas-5gs\tRRC Setup Complete, Registration request\t2\t1'] (đúng: RRCSetupComplete tx 2, selectedPLMN 1, 0 malformed; Registration request chỉ xuất hiện trong RRCSetupComplete, không thành khung riêng 'iface N1' vì UE chưa gửi nó trên N1)
[P145] tshark SBI (frame, ip.src, sport, ip.dst, dport, stream, info, time): ['1\t127.0.0.5\t56628\t127.0.0.8\t80\t0\tPOST /nausf-auth/v1/ue-authentications HTTP/1.1 , JSON (application/json)\t0.000000000', '2\t127.0.0.8\t56629\t127.0.0.9\t80\t1\tPOST /nudm-ueau/v1/imsi-001010000000001/security-information/generate-auth-data HTTP/1.1 , JSON (application/json)\t0.000000000', '3\t127.0.0.9\t80\t127.0.0.8\t56629\t1\tHTTP/1.1 200 OK , JSON (application/json)\t0.000000000', '4\t127.0.0.8\t80\t127.0.0.5\t56628\t0\tHTTP/1.1 201 Created , JSON (application/json)\t0.000000000'] (đúng: AMF->AUSF và AUSF->UDM dùng cổng nguồn tạm của client, response trả về đúng cổng đó và cùng tcp.stream; thời gian theo giờ ảo, đúng thứ tự: POST AUSF trước POST UDM, 200 UDM trước 201 AUSF)
[P145b] thứ tự sự kiện trace: [('POST ue-authentications', 'AMF', 0), ('POST generate-auth-data', 'AUSF', 0), ('HTTP/1.1 200 OK', 'UDM', 0), ('HTTP/1.1 201 Created', 'AUSF', 0)]
=== review/t19_probes.py ===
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

### 4.4 Kết quả chạy các kịch bản Đột biến (`t26_mutations.py` .. `t20_mutations.py`)

```
=== review\t26_mutations.py ===
  [BẮT ĐƯỢC] B1 UE lại phân loại DL-DCCH theo channel (lỗi P171)        -> 1 failed, 40 passed in 7.08s  [test_29_air_dl_dcch_only_from_base_station_of_target_cell]
  [BẮT ĐƯỢC] B2 UE coi UNICAST là DL-DCCH                               -> 1 failed, 40 passed in 7.31s  [test_29_air_dl_dcch_only_from_base_station_of_target_cell]
  [LỌT    ] B3 UE chỉ nhận DL_DCCH_MESSAGE, bỏ DL_DCCH (thử độ phủ: gNB chỉ gửi DL_DCCH_MESSAGE) -> 61 passed in 11.35s
  Tổng: test bắt được 2/3 đột biến
=== review\t25_mutations.py ===
  [BẮT ĐƯỢC] A1 MAC xử lý RAR ở mọi state (bỏ RAR khỏi bảng state)      -> 1 failed, 21 passed in 5.47s  [test_22_second_rar_in_wait_msg4_is_dropped[rrc]]
  [LỌT    ] A2 MAC xử lý Msg4 RRCSetup ở mọi state                     -> 61 passed in 11.63s
  [BẮT ĐƯỢC] A3 MAC xử lý Msg4 RRCReject ở mọi state                    -> 1 failed, 25 passed in 5.86s  [test_24_rar_and_duplicate_msg4_when_rrc_connected_are_dropped[rrc]]
  [BẮT ĐƯỢC] A4 bản tin RACH sai state lại đẩy lên on_other_message (vòng cũ) -> 1 failed, 21 passed in 6.15s  [test_22_second_rar_in_wait_msg4_is_dropped[rrc]]
  [BẮT ĐƯỢC] A5 AirProcess UL-DCCH nhận từ mọi loại thực thể            -> 1 failed, 41 passed in 8.56s  [test_30_air_ul_dcch_only_from_ue_with_sender_identity]
  [BẮT ĐƯỢC] A6 AirProcess UL-DCCH giữ ue_id người gửi tự khai          -> 1 failed, 41 passed in 8.29s  [test_30_air_ul_dcch_only_from_ue_with_sender_identity]
  [BẮT ĐƯỢC] A7 AirProcess UL-DCCH lấy pci trong bản tin                -> 1 failed, 41 passed in 10.64s  [test_30_air_ul_dcch_only_from_ue_with_sender_identity]
  [BẮT ĐƯỢC] A8 AirProcess DL-DCCH nhận từ mọi loại thực thể            -> 1 failed, 40 passed in 7.03s  [test_29_air_dl_dcch_only_from_base_station_of_target_cell]
  [BẮT ĐƯỢC] A9 AirProcess DL-DCCH lấy pci trong bản tin                -> 1 failed, 40 passed in 7.25s  [test_29_air_dl_dcch_only_from_base_station_of_target_cell]
  [BẮT ĐƯỢC] A10 gNB UL-DCCH bỏ so ue_id với chủ C-RNTI                 -> 1 failed, 41 passed in 8.19s  [test_30_air_ul_dcch_only_from_ue_with_sender_identity]
  [BẮT ĐƯỢC] A11 gNB UL-DCCH thiếu ue_id thì cho qua                    -> 1 failed, 42 passed in 9.46s  [test_31_gnb_ul_dcch_requires_ue_id_to_match_c_rnti_owner]
  [BẮT ĐƯỢC] A12 gNB _send_over_air không air_client thì lặng lẽ bỏ     -> 1 failed, 48 passed in 9.76s  [test_37_gnb_without_air_client_raises_on_send]
  [BẮT ĐƯỢC] A13 gNB DLInformationTransfer bỏ raise sớm (PDCP tăng SN rồi mới raise) -> 1 failed, 48 passed in 8.96s  [test_37_gnb_without_air_client_raises_on_send]
  [BẮT ĐƯỢC] A14 gNB N2 không loop: bỏ coro.close() (cả hai chỗ)        -> 1 failed, 49 passed, 4 warnings in 9.57s  [test_38_gnb_n2_without_event_loop_logs_error_and_closes_coroutine]
  [BẮT ĐƯỢC] A15 gNB N2 không loop: bỏ logger.error (InitialUE)         -> 1 failed, 49 passed in 11.35s  [test_38_gnb_n2_without_event_loop_logs_error_and_closes_coroutine]
  [BẮT ĐƯỢC] A16 UE chuyển mọi bản tin không phải DCCH cho MAC (Z10 của Review 24) -> 1 failed, 33 passed in 6.07s  [test_27_other_message_types_do_not_loop_between_mac_and_rrc[BROADCAST-rrc]]
  Tổng: test bắt được 15/16 đột biến
=== review\t24_mutations.py ===
  [BẮT ĐƯỢC] Z1 UeRrcConnController nhận air_client chưa connect (bỏ kiểm sock) -> 1 failed, 43 passed in 11.07s  [test_32_ue_requires_connected_air_client]
  [BẮT ĐƯỢC] Z2 UeRrcConnController không raise khi thiếu air_client    -> 1 failed, 43 passed in 9.32s  [test_32_ue_requires_connected_air_client]
  [BẮT ĐƯỢC] Z3 AirClient.send chưa connect thì bỏ lặng lẽ              -> 1 failed, 44 passed in 9.39s  [test_33_air_client_send_before_connect_raises]
  [BẮT ĐƯỢC] Z4 AirProcess DL-DCCH bỏ so pci                            -> 1 failed, 40 passed in 7.18s  [test_29_air_dl_dcch_only_from_base_station_of_target_cell]
  [BẮT ĐƯỢC] Z5 AirProcess DL-DCCH bỏ so loại thực thể đích             -> 1 failed, 40 passed in 7.08s  [test_29_air_dl_dcch_only_from_base_station_of_target_cell]
  [BẮT ĐƯỢC] Z6 UL-DCCH (RRCSetupComplete) mang lại NAS rõ              -> 1 failed, 46 passed in 8.95s  [test_35_ul_dcch_messages_carry_only_pdcp_pdu]
  [BẮT ĐƯỢC] Z7 cả hai UL-DCCH (SetupComplete, ULInfoTransfer) mang lại NAS rõ -> 1 failed, 46 passed in 9.18s  [test_35_ul_dcch_messages_carry_only_pdcp_pdu]
  [BẮT ĐƯỢC] Z8 UE nhận DL-DCCH của C-RNTI khác                         -> 1 failed, 47 passed in 9.23s  [test_36_ue_discards_dl_dcch_for_other_c_rnti]
  [BẮT ĐƯỢC] Z9 gNB RAR lấy slot của Msg1 cộng 1                        -> 1 failed, 4 passed in 4.77s  [test_5_successful_4step_rach_rrc_connected_and_tshark]
  [BẮT ĐƯỢC] Z10 UE chuyển mọi bản tin không phải DCCH cho MAC          -> 1 failed, 33 passed in 5.71s  [test_27_other_message_types_do_not_loop_between_mac_and_rrc[BROADCAST-rrc]]
  Tổng: test bắt được 10/10 đột biến
=== review\t23_mutations.py ===
  [KHÔNG ÁP ĐƯỢC] Y1 (thử ngược) AirProcess bỏ đoán tên ue_{c_rnti % 10}
  [KHÔNG ÁP ĐƯỢC] Y2 (thử ngược) bỏ bí danh đối tượng handle_msg1
  [KHÔNG ÁP ĐƯỢC] Y3 (thử ngược) idle.py bỏ chép ra_response_window_ms/preamble_trans_max
  [KHÔNG ÁP ĐƯỢC] Y4 (thử ngược) RRC không ghi đè state của UeRachController
  [BẮT ĐƯỢC] Y5 RAR luôn slot 0 (lỗi Review 22)                         -> 1 failed, 4 passed in 4.88s  [test_5_successful_4step_rach_rrc_connected_and_tshark]
  [BẮT ĐƯỢC] Y6 gNB tự tính slot theo giờ của nó                        -> 1 failed, 18 passed in 8.28s  [test_19_gnb_uses_msg1_slot_not_local_time]
  [BẮT ĐƯỢC] Y7 AirProcess thiếu ue_id thì phát DL-DCCH cho mọi UE      -> 1 failed, 19 passed in 5.45s  [test_20_air_process_dl_dcch_without_ue_id_is_not_broadcast]
  [BẮT ĐƯỢC] Y8 UE chưa có C-RNTI vẫn nhận DL-DCCH                      -> 1 failed, 20 passed in 5.53s  [test_21_ue_without_c_rnti_discards_dl_dcch]
  [BẮT ĐƯỢC] Y9 gNB DL-DCCH bỏ ue_id                                    -> 1 failed, 15 passed in 4.90s  [test_16_two_ues_dl_information_transfer_isolation]
  [KHÔNG ÁP ĐƯỢC] Y10 AirProcess không ghi C-RNTI khi chuyển Msg4
  [BẮT ĐƯỢC] Y11 UE RRC không nhận bản tin khác từ UeRachController     -> 1 failed, 40 passed in 9.08s  [test_29_air_dl_dcch_only_from_base_station_of_target_cell]
  [BẮT ĐƯỢC] Y12 UeNas bỏ loop đã giữ                                   -> 1 failed, 7 passed in 4.74s  [test_8_ue_nas_coroutine_dispatch_from_background_thread]
  [BẮT ĐƯỢC] Y13 UeNas gọi coroutine từ luồng khác: bỏ coroutine        -> 1 failed, 7 passed in 4.94s  [test_8_ue_nas_coroutine_dispatch_from_background_thread]
  [KHÔNG ÁP ĐƯỢC] Y14 AirProcess ghi C-RNTI khi RAR cho UE đầu tiên thay vì cuối
  [BẮT ĐƯỢC] Y15 UeRachController không chuyển bản tin khác lên RRC     -> 1 failed, 31 passed in 5.95s  [test_26_stray_rach_message_not_sent_to_on_other_message[rrc]]
  [BẮT ĐƯỢC] Y16 T300 hết hạn không về RRC_IDLE                         -> 1 failed, 8 passed in 3.12s  [test_9_t300_timer_expiry_returns_to_idle]
  Tổng: test bắt được 10/16 đột biến (6 không áp được)
=== review\t22_mutations.py ===
  [BẮT ĐƯỢC] X1 RAR khác PCI vẫn nhận                                   -> 1 failed, 12 passed in 4.57s  [test_13_defensive_tc_rnti_and_pci_and_srb1]
  [BẮT ĐƯỢC] X2 RAR thiếu TC-RNTI vẫn nhận                              -> 1 failed, 16 passed in 5.12s  [test_17_rar_missing_tc_rnti_discarded]
  [BẮT ĐƯỢC] X3 Msg4 thiếu TC-RNTI vẫn nhận (P116)                      -> 1 failed, 17 passed in 5.27s  [test_18_msg4_missing_tc_rnti_discarded]
  [BẮT ĐƯỢC] X4 Msg4 TC-RNTI khác vẫn nhận                              -> 1 failed, 12 passed in 4.28s  [test_13_defensive_tc_rnti_and_pci_and_srb1]
  [BẮT ĐƯỢC] X5 UeRachController coi mọi CE khác rỗng là khớp           -> 1 failed, 5 passed in 5.99s  [test_6_contention_between_two_ues]
  [BẮT ĐƯỢC] X6 thua tranh chấp không backoff                           -> 1 failed, 5 passed in 7.24s  [test_6_contention_between_two_ues]
  [BẮT ĐƯỢC] X7 RRCReject bỏ waitTime trong PDU                         -> 1 failed, 7 passed in 2.99s  [test_8_rrc_reject_wait_time]
  [BẮT ĐƯỢC] X8 T300 hết hạn không reset UeRachController               -> 1 failed, 8 passed in 3.27s  [test_9_t300_timer_expiry_returns_to_idle]
  [BẮT ĐƯỢC] X9 AMF T3560 không gửi coroutine về loop                   -> 1 failed, 6 passed in 4.49s  [test_7_t3560_retransmissions_from_background_thread]
  [BẮT ĐƯỢC] X10 gNB TimeToWait timer không gửi về loop                 -> 1 failed, 6 passed in 6.37s  [test_7_ngsetup_failure_time_to_wait_retry_from_background_thread]
  [BẮT ĐƯỢC] X11 AMF client SBI bỏ IP nguồn 127.0.0.5                   -> 1 failed, 8 passed in 4.92s  [test_9_sbi_source_ips_ausf_and_udm]
  [BẮT ĐƯỢC] X12 AUSF client SBI bỏ IP nguồn 127.0.0.8                  -> 1 failed, 8 passed in 4.87s  [test_9_sbi_source_ips_ausf_and_udm]
  [BẮT ĐƯỢC] X13 AMF run_id gõ cứng r20                                 -> 1 failed, 7 passed in 6.29s  [test_8_amf_default_run_id_is_unique_uuid]
  [BẮT ĐƯỢC] X14 T3520 hết hạn không về DEREGISTERED                    -> 1 failed, 14 passed in 5.07s  [test_6_ue_nas_t3520_timer_lifecycle]
  [LỌT    ] X15 UE nhận RRCSetup không qua callback CE (bỏ verify_ce_callback) -> 54 passed in 10.46s
  [BẮT ĐƯỢC] X16 gNB bỏ BI trong RAR (luôn 0)                           -> 1 failed, 5 passed in 4.02s  [test_6_contention_between_two_ues]
  [BẮT ĐƯỢC] X17 (thay I1 t02f) Msg4 khác TC-RNTI vẫn nhận, test T0.2b  -> 1 failed, 14 passed in 3.86s  [test_ue_ignores_msg4_with_mismatched_tc_rnti]
  [BẮT ĐƯỢC] X18 (thay H8 t02e) UeRachController coi mọi Msg4 là thắng, test T0.2b -> 1 failed, 2 passed in 1.18s  [test_air_two_ue_rach_contention_and_backoff]
  Tổng: test bắt được 17/18 đột biến
=== review\t21_mutations.py ===
  [BẮT ĐƯỢC] W1 T3560 không bao giờ gửi lại                             -> 1 failed, 4 passed in 3.40s  [test_5_edge_case_t3560_timer_lifecycle]
  [BẮT ĐƯỢC] W2 USIM bỏ giới hạn Δ                                      -> 1 failed, 13 passed in 5.35s  [test_5_usim_separation_bit_and_sqn_checks]
  [BẮT ĐƯỢC] W3 bỏ giới hạn đồng bộ lại                                 -> 1 failed, 13 passed in 5.07s  [test_5_usim_separation_bit_and_sqn_checks]
  [BẮT ĐƯỢC] W4 AUSF giữ ngữ cảnh sau PUT                               -> 1 failed, 5 passed in 3.51s  [test_6_ausf_confirmation_single_use_context]
  [BẮT ĐƯỢC] W5 AMF bỏ so gNB trong UL NAS                              -> 1 failed, 5 passed in 6.13s  [test_6_r20_p124_to_p128_validation]
  [BẮT ĐƯỢC] W6 gNB không thử lại sau TimeToWait                        -> 1 failed, 5 passed in 5.37s  [test_6_r20_p124_to_p128_validation]
  [BẮT ĐƯỢC] W7 AMF bỏ kiểm PLMN NGSetup                                -> 1 failed, 3 passed in 4.85s  [test_4_defensive_and_edge_cases]
  [BẮT ĐƯỢC] W8 UE nhận Reject không vô hiệu USIM                       -> 1 failed, 19 passed in 11.53s  [test_2_e2e_mac_failure_causes_authentication_reject]
  [BẮT ĐƯỢC] W9 UE không chạy T3520                                     -> 1 failed, 14 passed in 4.92s  [test_6_ue_nas_t3520_timer_lifecycle]
  [BẮT ĐƯỢC] W10 gNB DLInformationTransfer bỏ PDCP                      -> 1 failed in 7.77s  [test_1_full_e2e_aka_success]
  [BẮT ĐƯỢC] W11 RES* sai: AMF không gửi Reject                         -> 1 failed, 3 passed in 3.47s  [test_4_edge_case_res_star_mismatch_reject]
  [BẮT ĐƯỢC] W12 USIM bỏ kiểm bit tách                                  -> 1 failed, 13 passed in 4.87s  [test_5_usim_separation_bit_and_sqn_checks]
  [BẮT ĐƯỢC] W13 (thay U1) UE bỏ kiểm CE trong Msg4                     -> 1 failed, 5 passed in 6.17s  [test_6_contention_between_two_ues]
  Tổng: test bắt được 13/13 đột biến
=== review\t20_mutations.py ===
  [KHÔNG ÁP ĐƯỢC] V1 UE thua tranh chấp không gửi lại Msg1
  [KHÔNG ÁP ĐƯỢC] V2 backoff bỏ BI của RAR (luôn 0 ms)
  [BẮT ĐƯỢC] V3 UE không kiểm SRB1 trong RRCSetup                       -> 1 failed, 12 passed in 3.29s
  [BẮT ĐƯỢC] V4 SIB1 t300 bị bỏ, dùng ms1000                            -> 1 failed, 13 passed in 3.32s
  [BẮT ĐƯỢC] V5 collector đóng CE với RNTI type RA (2)                  -> 1 failed, 4 passed in 2.57s
  [BẮT ĐƯỢC] V6 RRCSetupComplete luôn tx=1                              -> 1 failed, 56 passed in 9.94s
  [BẮT ĐƯỢC] V7 registeredAMF có cả khi chưa có GUTI                    -> 1 failed, 2 passed in 3.68s
  [BẮT ĐƯỢC] V8 T3510 15 s -> 10 s                                      -> 1 failed, 3 passed in 1.88s
  [BẮT ĐƯỢC] V9 UE gửi RRCSetupComplete không qua PDCP                  -> 1 failed, 2 passed in 3.78s
  [BẮT ĐƯỢC] V10 gNB bỏ giới hạn 9000 byte dedicatedNAS                 -> 1 failed, 4 passed in 2.15s
  [BẮT ĐƯỢC] V11 Registration Request bỏ 128-5G-IA2                     -> 1 failed in 2.55s
  [BẮT ĐƯỢC] V12 Registration Request ngKSI 7 -> 0                      -> 1 failed, 5 passed in 2.11s
  [BẮT ĐƯỢC] V13 AMF bỏ kiểm TAC trong NGSetup                          -> 1 failed, 3 passed in 3.29s
  [BẮT ĐƯỢC] V14 AMF nhận N2 từ IP lạ                                   -> 1 failed, 3 passed in 4.66s
  [BẮT ĐƯỢC] V15 gNB gửi InitialUE trước khi NGSetup xong               -> 1 failed, 4 passed in 3.93s
  [BẮT ĐƯỢC] V16 bỏ giới hạn kích thước khung                           -> 1 failed, 3 passed in 3.86s
  [BẮT ĐƯỢC] V17 AMF nhận UL NAS với AMF-UE-NGAP-ID lạ                  -> 1 failed, 3 passed in 3.66s
  [BẮT ĐƯỢC] V18 InitialUE luôn mo-Data                                 -> 1 failed, 1 passed in 3.62s
  [BẮT ĐƯỢC] V19 HXRES* lấy 16 byte đầu (AUSF và AMF)                   -> 1 failed, 1 passed in 2.59s
  [BẮT ĐƯỢC] V20 AUSF bỏ so RES* với XRES*                              -> 1 failed, 3 passed in 3.39s
  [BẮT ĐƯỢC] V21 K_SEAF FC 0x6C -> 0x6D                                 -> 1 failed in 2.58s
  [BẮT ĐƯỢC] V22 SNN MNC 2 chữ số                                       -> 1 failed in 2.52s
  [BẮT ĐƯỢC] V23 UDM AMF field 8000 -> 0000 (bit tách 0)                -> 1 failed, 1 passed in 2.70s
  [BẮT ĐƯỢC] V24 T3560 6 s -> 60 s                                      -> 1 failed, 4 passed in 3.35s
  [BẮT ĐƯỢC] V25 Authentication Request giữ ngKSI 7                     -> 1 failed, 1 passed in 2.57s
  [BẮT ĐƯỢC] V26 USIM nhận SQN = SQN_MS (phát lại)                      -> 1 failed, 13 passed in 4.98s
  [BẮT ĐƯỢC] V27 AMF* = 8000 ở cả USIM và UDM                           -> 1 failed, 11 passed in 4.98s
  [BẮT ĐƯỢC] V28 AUTS dùng AK (f5) thay AK* (f5*) ở cả hai phía         -> 1 failed, 11 passed in 5.13s
  [BẮT ĐƯỢC] V29 UDM bỏ kiểm MAC-S                                      -> 1 failed, 12 passed in 4.99s
  [BẮT ĐƯỢC] V30 UDM không đặt SQN_HE = SQN_MS                          -> 1 failed, 11 passed in 4.96s
  [BẮT ĐƯỢC] V31 MAC failure với SUCI -> Identity Request               -> 1 failed, 10 passed in 4.95s
  [BẮT ĐƯỢC] V32 X9.63-KDF counter bắt đầu 0                            -> 1 failed, 15 passed in 5.02s
  [BẮT ĐƯỢC] V33 tag ECIES tính trên eph_pub || ciphertext (cả hai phía) -> 1 failed, 15 passed in 5.16s
  [BẮT ĐƯỢC] V34 SIDF bỏ kiểm tag                                       -> 1 failed, 16 passed in 6.07s
  [BẮT ĐƯỢC] V35 khóa tạm ECIES cố định                                 -> 1 failed, 15 passed in 5.47s
  [BẮT ĐƯỢC] V36 BCD số lẻ đệm 0 thay F                                 -> 1 failed, 15 passed in 8.03s
  [BẮT ĐƯỢC] V37 đóng cửa sổ không đánh giá lại (giữ mọi ứng viên)      -> 1 failed, 26 passed in 4.49s
  [BẮT ĐƯỢC] V38 cell trượt trong cửa sổ không bị xóa                   -> 1 failed, 25 passed in 4.17s
  [BẮT ĐƯỢC] V39 P115: bỏ cả xóa khi barred lẫn đánh giá lại            -> 1 failed, 25 passed in 5.51s
  Tổng: test bắt được 37/39 đột biến (2 không áp được)
```

---

### 4.5 Lịch sử Git và Toàn vẹn các File của Reviewer

```
> git log --oneline -7
e031ca4 fix(amf): huy T3560 khi dung N2 server va thu lai bind cong khi OS chua nha
1a1166f test(nas): kiem thu don vi, tich hop va ca bien cho T2.3
bd6b1e7 feat(amf,ue): tich hop thu tuc NAS Security Mode (T2.3)
e48fed4 feat(nas): NAS security context va codec SMC/Complete/Reject (T2.3)
267ca77 docs(review): Review 26 va script do t26
7e9852d docs: ho so nghiem thu Review 25
a639957 test: e14 do toc do, khong do tong

> git diff 267ca77 HEAD --stat -- REVIEW_LOG.md review/ SPEC.md PLAN.md TASKS.md COVERAGE.md
(rỗng)
```
