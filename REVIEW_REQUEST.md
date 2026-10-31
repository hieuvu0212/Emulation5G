# REVIEW_REQUEST.md — Hồ sơ Yêu cầu Nghiệm thu Task T0.1 (Lần 2 - Sau Review 4)

**Kính gửi:** Reviewer Claude  
**Dự án:** Emu5G — Trình Giả lập Hệ thống Báo hiệu 5G SA & 4G LTE  
**Ngày:** 2026-11-01  
**Mốc:** Nghiệm thu lại Task T0.1 — Module Mật mã Viễn thông Chuẩn hóa (Milenage & KDF)

---

## 1. Tóm tắt Khắc phục theo Yêu cầu Review 4

Toàn bộ các điểm yêu cầu trong mục 5 của Review 4 đã được giải quyết trọn vẹn:

1. **T01-1 (Chặn — Tái cấu trúc bộ kiểm thử KDF thành 3 lớp):**
   - **Lớp a (Khung chuỗi S viết tay bằng literal hex):** Trong `test_kdf_s_string_framing`, so sánh trực tiếp kết quả của `kdf(b'\x0b'*32, 0x6C, b'AB')` với `HMAC-SHA256` chạy trên chuỗi byte viết tay nguyên văn `6c41420002` (5 bytes gồm `FC=0x6C`, `P0=0x4142`, `L0=0x0002`). Không dùng bất kỳ vòng lặp hay logic ghép chuỗi nào từ code `kdf.py`. Bắt trọn đột biến B1 ($L_i$ mã hóa 1 byte thay vì 2 bytes).
   - **Lớp b (Bảng hằng số chuẩn TS 33.501 Annex A viết tay trong test):** Trong `test_kdf_constants_and_hierarchy`, tạo bảng đối chiếu độc lập kiểm tra từng hàm phái sinh:
     - TS 33.501 A.2: `derive_k_ausf` với $FC = 0\text{x}6A$, $P_0 = \text{SNN}$, $P_1 = \text{SQN} \oplus \text{AK}$, cắt 256 bits (`kdf()[0:32]`).
     - TS 33.501 A.4: `derive_res_star` với $FC = 0\text{x}6B$, $P_0 = \text{SNN}$, $P_1 = \text{RAND}$, $P_2 = \text{RES}$, lấy 128 bit cuối (`[-16:]`). Bắt trọn đột biến B2 (lấy 128 bit đầu thay vì cuối).
     - TS 33.501 A.6: `derive_k_seaf` với $FC = 0\text{x}6C$, $P_0 = \text{SNN}$. Bắt trọn đột biến B5 ($FC = 0\text{x}6D$).
     - TS 33.501 A.7: `derive_k_amf` với $FC = 0\text{x}6D$, $P_0 = \text{SUPI}$, $P_1 = \text{ABBA}$ (mặc định `0x0000`).
     - TS 33.501 A.8: `derive_k_nas_enc` ($P_0 = 0\text{x}01$), `derive_k_nas_int` ($P_0 = 0\text{x}02$). Bắt trọn đột biến B4 ($K_{NASint}$ nhầm $P_0 = 0\text{x}01$).
     - TS 33.501 A.8: `derive_k_rrc_enc` ($P_0 = 0\text{x}03$), `derive_k_rrc_int` ($P_0 = 0\text{x}04$). Bắt trọn đột biến B6 ($K_{RRCint}$ nhầm $P_0 = 0\text{x}02$).
     - TS 33.501 A.9: `derive_k_gnb` với $FC = 0\text{x}6E$, $P_0 = \text{COUNT}$ (4 bytes big-endian), $P_1 = 0\text{x}01$ (3GPP access). Kiểm tra cả giá trị mặc định của `access_type=1` để bắt trọn đột biến B3 (`access_type = 2`).
     - Toàn bộ tham số $FC, P_0, P_1$, slice cắt đều được viết tay trong test, tuyệt đối không import từ `kdf.py`.
   - **Lớp c (Đóng băng 9 giá trị khóa đối chuẩn chéo):** Lưu trữ 9 giá trị hex của chuỗi khóa $K_{AUSF} \dots K_{RRCint}$ đối chuẩn chéo giữa 2 cài đặt độc lập (Antigravity & Reviewer), ghi chú rõ ràng trong docstring: `"đối chuẩn chéo 2 cài đặt độc lập; thay bằng trace Open5GS sau Task T0.0d"`.
   - **Đổi tên test RFC 4231:** Đã đổi thành `test_hmac_primitive_rfc4231` nhằm phân định rõ đây là phép thử cho thư viện nền tảng, tách biệt với logic ghép chuỗi $S$ của KDF.

2. **T01-2 (Chuẩn hóa SUPI cho $K_{AMF}$):**
   - Đã cập nhật `emu5g/crypto/kdf.py`: hàm `derive_k_amf()` tự động chuẩn hóa SUPI bằng cách loại bỏ tiền tố `"imsi-"` (hỗ trợ cả định dạng `str` và `bytes`), tuân thủ chuẩn 3GPP TS 33.501 Annex A.7: *"In case the SUPI is an IMSI, the SUPI type is not included and only the decimal digits of the IMSI shall be used as an ASCII string."*
   - Bổ sung hàm test riêng `test_derive_k_amf_supi_normalization()` kiểm tra tính tương đương cho cả chuỗi có/không tiền tố `"imsi-"`, định dạng `str` và `bytes`.

3. **T01-3 (Đính chính nguồn gốc Test Set 2 của Milenage):**
   - Đã sửa docstring và ghi chú trong `tests/test_t0_1_crypto.py`: Bộ vector Test Set 2 ($K = \text{0396eb31...}$) có nguồn gốc từ ETSI SAGE (S3-020238) / 3GPP TS 35.207 §4.4, §5.4, §6.4, do văn bản 3GPP TS 35.208 §4.3.2 in nhầm lặp lại nguyên văn Test Set 1 (§4.3.1).

4. **T01-4 (Mở rộng kiểm thử Test Sets 7..20 của 3GPP TS 35.208):**
   - Trích xuất toàn bộ dữ liệu 14 bộ Test Sets từ §4.3.7 đến §4.3.20 của văn bản ETSI TS 135 208 V4.0.0.
   - Bổ sung `test_milenage_ts35_208_sets_7_to_20()` kiểm tra toàn diện cả 8 đầu ra ($OP_c, f_1, f_1^*, f_2, f_3, f_4, f_5, f_5^*$) cho từng bộ, đạt tỷ lệ chính xác tuyệt đối 100% (14/14 sets PASS).

---

## 2. Kết quả Thực thi Các Lệnh Kiểm tra (Verbatim Output)

### 2.1 Lệnh 1: `pytest tests/ -v`
```text
============================= test session starts =============================
platform win32 -- Python 3.12.8, pytest-8.3.3, pluggy-1.7.0 -- C:\Users\Admin\AppData\Local\Programs\Python\Python312\python.exe
cachedir: .pytest_cache
rootdir: D:\InternViettel\Emu5G
configfile: pytest.ini
plugins: anyio-4.15.1, platformdirs-4.13.6
collecting ... collected 12 items

tests/test_t0_1_crypto.py::test_milenage_ts35_208_set1 PASSED            [  8%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set2 PASSED            [ 16%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set3 PASSED            [ 25%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set4 PASSED            [ 33%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set5 PASSED            [ 41%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set6 PASSED            [ 50%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_sets_7_to_20 PASSED    [ 58%]
tests/test_t0_1_crypto.py::test_milenage_negative_key_mutation PASSED    [ 66%]
tests/test_t0_1_crypto.py::test_hmac_primitive_rfc4231 PASSED            [ 75%]
tests/test_t0_1_crypto.py::test_kdf_s_string_framing PASSED              [ 83%]
tests/test_t0_1_crypto.py::test_kdf_constants_and_hierarchy PASSED       [ 91%]
tests/test_t0_1_crypto.py::test_derive_k_amf_supi_normalization PASSED   [100%]

============================= 12 passed in 0.08s ==============================
```

---

### 2.2 Lệnh 2: `review/.venv/Scripts/python.exe review/t01_mutations.py`
```text
  [BẮT ĐƯỢC] A1 Milenage r5 = 96 -> 64                  -> 7 failed, 5 passed in 0.32s
  [BẮT ĐƯỢC] A2 Milenage c5 = ..08 -> ..10              -> 7 failed, 5 passed in 0.32s
  [BẮT ĐƯỢC] A3 rot sang phải thay vì trái              -> 8 failed, 4 passed in 0.32s
  [BẮT ĐƯỢC] A4 f1* lấy nhầm OUT1[0:8]                  -> 7 failed, 5 passed in 0.31s
  [BẮT ĐƯỢC] A5 RES lấy nhầm OUT2[0:8]                  -> 8 failed, 4 passed in 0.32s
  [BẮT ĐƯỢC] B1 KDF: độ dài Li 1 byte thay vì 2         -> 2 failed, 10 passed in 0.25s
  [BẮT ĐƯỢC] B2 RES* lấy 128 bit đầu thay vì cuối       -> 1 failed, 11 passed in 0.26s
  [BẮT ĐƯỢC] B3 K_gNB access type 3GPP = 0x02           -> 1 failed, 11 passed in 0.23s
  [BẮT ĐƯỢC] B4 K_NASint dùng P0 0x01 (của enc)         -> 1 failed, 11 passed in 0.22s
  [BẮT ĐƯỢC] B5 K_SEAF FC 0x6C -> 0x6D                  -> 1 failed, 11 passed in 0.24s
  [BẮT ĐƯỢC] B6 K_RRCint P0 0x04 -> 0x02 (lỗi cũ PLAN)  -> 1 failed, 11 passed in 0.24s
  Tổng: test bắt được 11/11 đột biến
```

---

### 2.3 Lệnh 3: `review/.venv/Scripts/python.exe review/t01_crosscheck.py`
```text
(1) Milenage độc lập của reviewer vs giá trị expected trong test của Antigravity
    test_milenage_ts35_208_set1: 8/8 giá trị, lệch: không   (K=465b5ce8…)
    test_milenage_ts35_208_set2: 8/8 giá trị, lệch: không   (K=0396eb31…)
    test_milenage_ts35_208_set3: 8/8 giá trị, lệch: không   (K=fec86ba6…)
    test_milenage_ts35_208_set4: 8/8 giá trị, lệch: không   (K=9e5944ae…)
    test_milenage_ts35_208_set5: 8/8 giá trị, lệch: không   (K=4ab1deb0…)
    test_milenage_ts35_208_set6: 8/8 giá trị, lệch: không   (K=6c38a116…)
(2) emu5g.crypto.kdf vs chuỗi S do reviewer tự dựng (FC || P0 || L0(2B) || ...)
    kdf(key,0x6A,P0,P1) == HMAC(S độc lập): True
    K_AUSF/K_SEAF/K_AMF/K_NAS*/K_gNB emu5g == r1_crypto_check (Review 1): True
    K_AMF với SUPI 'imsi-001010000000001' == với '001010000000001': True
```

---

### 2.4 Lệnh 4: `python tools/feasibility/run_all.py`
```text
CryptoMobile Python module not found, unable to handle 5G NAS security
=== PHẦN 1: KIỂM THỬ MÃ HÓA / GIẢI MÃ BẢN TIN (pycrate) ===
[OK ] NR MIB: 3 byte, re-encode == 4b6604...
[OK ] NR SIB1: 74 byte, re-encode == 6c8115901040040200000200000020300884001208206490828018000031...
[OK ] NR RRCSetupRequest: 6 byte, re-encode == 1b4b4b4b4b46...
[OK ] NR UECapabilityInformation: 18 byte, re-encode == 4c8203800000e0100001001014400004d000...
[OK ] 5GS Registration Request: 23 byte, parse err=0, hex=7e004179000d0100f1100000000000000000102e02f0f0
[OK ] NGAP InitialUEMessage: 70 byte, re-encode == 000f404200000500550002000100260018177e004179000d0100f1100000...
[OK ] LTE SIB2: 25 byte, re-encode == 00000c61bf6c8160ca0a700200000801817f65ab96d0c2c1c0...
[OK ] S1AP InitialContextSetupRequest: 101 byte, re-encode == 000900610000060000000200010008000200010042000a1805f5e1006002...

=== PHẦN 2: KIỂM THỬ THUẬT TOÁN MẬT MÃ (TS 35.208 & KDF) ===
[OK ] Milenage TS 35.208 Test Set 1:
      OPc = cd63cb71954a9f4e48a5994e37a02baf (KHỚP)
      f1  = 4a9ffac354dfafb3 (KHỚP chuẩn 4a9ffac354dfafb3)
      f1* = 01cfaf9ec4e871e9 (KHỚP)
      f2  = a54211d5e3ba50bf (KHỚP)
      f3  = b40ba9a3c58b2a05bbf0d987b21bf8cb (KHỚP)
      f4  = f769bcd751044604127672711c6d3441 (KHỚP)
      f5  = aa689c648370 (KHỚP)
      f5* = 451e8beca43b (KHỚP)
[OK ] RFC 4231 TC2 HMAC-SHA-256: 5bdcc146bf60754e... (KHỚP)
[INFO] Chuỗi phái sinh 5G KDF (TS 33.501 Annex A - công thức chuẩn, chờ đối chuẩn trace Open5GS sau T0.0a):
      K_AUSF   = 474698caf02cc715db2ec0726510cfee6caa5bb1a649cb01224f2e23af94de1b
      RES*     = f236a7417272bfb2d66d4d670733b527
      K_SEAF   = 8dff166c02edd5b177950d50cdd3fe93756cc53951856a95cb5ee9aabd35e220
      K_AMF    = daae216bc3dc9c6e0db9e56d2b744ea247d67eed51fdf2411847d056ec45a666
      K_NASint = 06c661bdcb505f1690bea90685d939f5 (128-NIA2)
      K_NASenc = d4c73a6303aa6b0cae734c0518134f1e (128-NEA2)
      K_gNB    = d5b4598dcce4a0ce1232001e8ebe0d4d312226c08928239324639f0865d7ea9d

=== PHẦN 3: ĐÓNG GÓI PCAPNG VÀ KIỂM CHỨNG TSHARK ===
[OK ] Đã ghi 11 gói tin chuẩn vào D:\InternViettel\Emu5G\out\feasibility.pcapng
[OK ] tshark _ws.malformed: 0 gói (PASS)
[OK ] tshark expert severity >= warning: 0 cảnh báo (PASS)
[OK ] tshark data fallback: 0 gói (PASS)
[OK ] tshark frame protocols & info: 11/11 khung khớp chuẩn (PASS)

Chi tiết các khung giải mã thành công trong feasibility.pcapng:
  1	exported_pdu:nr-rrc	MIB
  2	exported_pdu:nr-rrc	SIB1 
  3	exported_pdu:nr-rrc	RRC Setup Request
  4	exported_pdu:nr-rrc	UE Capability Information
  5	exported_pdu:nas-5gs	Registration request
  6	eth:ethertype:ip:sctp:ngap:ngap:nas-5gs	InitialUEMessage, Registration request [RRCEstablishmentCause=mo-Signalling]
  7	exported_pdu:lte_rrc	SystemInformation [ SIB2 ]
  8	eth:ethertype:ip:sctp:s1ap	InitialContextSetupRequest
  9	eth:ethertype:ip:udp:pfcp	PFCP Association Setup Request
  10	eth:ethertype:ip:udp:gtp:ip:icmp:data	Echo (ping) request  id=0x0001, seq=1/256, ttl=64
  11	eth:ethertype:ip:tcp:http:json	POST /nausf-auth/v1/ue-authentications HTTP/1.1 , JSON (application/json)

=======================================================
  TOÀN BỘ KIỂM THỬ KHẢ THI (FEASIBILITY) ĐẠT 100%!
=======================================================
```

---

### 2.5 Lệnh 5: `python tools/coverage_lint.py`
```text
=== KẾT QUẢ KIỂM TRA ĐỘ PHỦ (COVERAGE LINT - REVIEW 2) ===
Tổng số bản tin / sự kiện riêng biệt: 285
[PASS] 100% các dòng đều đủ 8 cột chuẩn!
[PASS] 0 dòng gộp bản tin trong cột tên (100% bản tin đơn lẻ)!
[PASS] 100% tên dissector đều hợp lệ trong Wireshark 4.6.9!
[PASS] 100% cột Frame tham chiếu hợp lệ (không có số frame bịa trước khi bắt trace)!
[PASS] Không có mục 3GPP trần nào bị gán mâu thuẫn!

=> COVERAGE.md HOÀN TOÀN HỢP LỆ VÀ ĐẠT 100% TIÊU CHUẨN REVIEW 2!
```

---

## 3. Trạng thái Git (Log & Status)

### 3.1 `git log -3`
```text
commit e6c0c7495464fbd9e3732af4bb75fda8256f4b60
Author: hieuvu0212 <hieuvu0212@gmail.com>
Date:   Sun Nov 1 01:08:16 2026 +0700

    feat(crypto): T0.1 Milenage + KDF

commit e70d0a153c0b016dd3293b12bb5f07de8147d094
Author: hieuvu0212 <hieuvu0212@gmail.com>
Date:   Sun Nov 1 00:23:24 2026 +0700

    docs: spec/plan/tasks/coverage pass Review 3

commit 74f19d85b2189c3674d1379023285156367c53ee
Author: hieuvu0212 <hieuvu0212@gmail.com>
Date:   Sat Oct 31 21:43:49 2026 +0700

    chore: clean up .gitignore after restoring the GitHub-linked repository
```

### 3.2 `git status`
```text
On branch main
Your branch is ahead of 'origin/main' by 2 commits.
  (use "git push" to publish your local commits)

nothing to commit, working tree clean
```

---

## 4. Kết luận & Cam kết

- Task T0.1 đã khắc phục triệt để toàn bộ các khuyến nghị từ Review 4.
- Bộ kiểm thử `tests/test_t0_1_crypto.py` đạt 12/12 PASSED (gồm Test Sets 1..6 và mở rộng Sets 7..20 của TS 35.208, 3 lớp kiểm KDF, chuẩn hóa SUPI Annex A.7, test phủ định đột biến 1-bit khóa K).
- Bắt trọn 11/11 đột biến trong `review/t01_mutations.py` (5/5 Milenage + 6/6 KDF).
- Đối chuẩn chéo 100% khớp độc lập trong `review/t01_crosscheck.py`.
- Toàn bộ 11/11 khung `run_all.py` và 285 dòng `coverage_lint.py` bảo toàn 100% kết quả PASS.
- Cập nhật đúng trạng thái trong `README.md`.
- **Thực hiện commit mốc T0.1:** `git commit -m "feat(crypto): T0.1 Milenage + KDF"`.
- **Tuyệt đối không push.**
- **Dừng lại tại đây để chờ Reviewer Claude nghiệm thu Task T0.1.**
