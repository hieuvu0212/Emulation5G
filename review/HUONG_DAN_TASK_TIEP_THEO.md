# Hướng dẫn code các task tiếp theo (T1.2 → T4.2)

Người viết: reviewer (Claude), 2026-11-02. Người làm: Antigravity.
Mỗi task gồm 7 phần: Vấn đề · File cần sửa · Cách code · Bẫy bảo mật · Bẫy dữ liệu và lỗi · Cách test · Xong là khi nào.

**Thứ tự làm.** Trước hết làm hết đợt Review 18 §5 (sửa T0.3b/T0.6/T0.7/T0.4 và làm T1.1, hướng dẫn T1.1 nằm ở REVIEW_LOG.md, Review 18 §5.5). Sau đó làm theo thứ tự trong file này. Đồ thị phụ thuộc lấy từ TASKS.md:

```
T1.1 → T1.2 ──┐
T2.1 (song song được, chỉ cần T0.3a) ──┴→ T2.2a → T2.2b
                                          T2.2a → T2.2c
                                          T2.2a → T2.3 → T2.4 → T2.5a → T2.5b → T2.6
T2.6 → T3.1 → T3.2a → T3.2b
              T3.2a → T3.3
              T3.2a → T4.1 → T4.2
```

Mỗi task một commit `feat(...): Tx.y`. Nghiệm thu từng đợt như các review trước. Mỗi task phải có REVIEW_REQUEST với output nguyên văn.

---

## 0. Quy ước chung cho mọi task (đọc trước)

Các quy ước này rút ra từ Review 14–18. Vi phạm một trong số đó là CHƯA ĐẠT.

1. **Mã chỉ phục vụ hành vi.** Không viết nhánh nhận diện đầu vào của test/probe. Không thêm hằng, tham số, docstring hay biến chỉ để ai đó `grep` thấy. Mọi tham số nhận vào đều phải được dùng.
2. **Dữ liệu không đoán.** Mọi số mục 3GPP, Presence, mã bản tin, mã cause đều phải lấy từ chuẩn (iTecSpec, ASN.1 pycrate) hoặc từ thư viện chuẩn hóa. Đừng gõ tay hằng hex khi pycrate có sẵn builder.
3. **Codec.**
   - RRC: `pycrate_asn1dir.RRCNR` (UPER).
   - NGAP: `pycrate_asn1dir.NGAP` (APER).
   - NAS 5GS: `pycrate_mobile.NAS5G` / `TS24501_*`.
   - PFCP: `pycrate_mobile.TS29244_PFCP`.
   - GTP-U: tự dựng theo TS 29.281, vì header đơn giản; có test so với tshark.
   - Mỗi đối tượng ASN.1 dùng chung có một `threading.Lock`, như `_ASN1_LOCK` ở T0.6.
4. **Tiến trình và địa chỉ** theo PLAN §1.2. Mỗi NF chỉ bind IP của mình, không bao giờ `0.0.0.0` hay `127.0.0.1` chung. TCP nội bộ (N2, Uu-Air) dùng khung có tiền tố độ dài 4 byte big-endian, bên nhận dùng `readexactly` (PLAN §1.5). Giới hạn kích thước khung (ví dụ 1 MiB); quá thì đóng kết nối và ghi WARNING.
5. **Trace.**
   - Mọi bản tin gửi đi phải phát `make_trace_event` (`emu5g/common/trace.py`) đủ khóa PLAN §5: `l4` có `src`/`dst` là IP:port thật, và `ppid` 60 cho NGAP, 61 cho XnAP.
   - Chỉ bên **gửi** phát sự kiện (PLAN §5 mục 1).
   - `raw_hex` là byte thật trên dây (đã mã hóa nếu có bảo mật), `plain_hex` là bản rõ.
6. **Giờ ảo.** Mọi timer 3GPP (T300, T3510, T3520, T3560, T3550, T3591, T3592, timeout HTTP của NF…) dùng `LocalClock.call_at`, không `time.sleep`, không `threading.Timer`. Timeout của client HTTP **giữa** các NF cũng tính bằng giờ ảo. Kèm một giới hạn giờ thật lớn hơn nhiều, chỉ để chống treo test.
7. **Bản tin từ bên ngoài không tin cậy.** Giải mã lỗi thì ghi WARNING, bỏ bản tin, và **không chết luồng**. Kiểm miền mọi trường số trước khi dùng (như `pci` ở T0.6).
8. **Định danh.**
   - C-RNTI, RAN-UE-NGAP-ID, AMF-UE-NGAP-ID, TEID, SEID, 5G-TMSI, PDU session ID được cấp bằng bộ đếm riêng ở từng NF, không trùng giữa 2 UE (PLAN §1.5).
   - Định danh ngẫu nhiên (randomValue, 5G-TMSI) dùng `secrets`. Test được phép bơm seed qua tham số.
9. **Khóa.** Chỉ dùng khóa thử của TS 35.208 Test Set 1 (đã có ở test T0.1), đọc từ file cấu hình thuê bao. Không in K/OPc ra log ở mức INFO.
10. **Test.**
    - Mỗi task: test đơn vị cho codec và phép tính, test tích hợp nhiều NF thật (tiến trình hoặc luồng, có socket thật), và kiểm pcapng bằng tshark 6 điều kiện (PLAN §2.3).
    - Không `sleep` cố định trước `assert`.
    - `pytest tests/` toàn bộ < 55 s; nếu vượt thì đánh dấu test tích hợp dài bằng `@pytest.mark.slow` và ghi vào TASKS.
    - Mọi `skip`/`continue`/nhánh đặc biệt trong test phải khai trong REVIEW_REQUEST.
11. **Cây giải mã** do collector sinh từ `raw_hex` (PLAN §5 mục 3). Mỗi task thêm dissector cho giao thức mới vào collector nếu chưa có, và thêm dòng vào bảng ánh xạ PLAN §2.2 nếu cần. Sửa PLAN thì đề xuất cho reviewer, không tự sửa.
12. **Chỗ TASKS lệch chuẩn** đã được reviewer chốt theo chuẩn (Phụ lục A). Làm theo cột "Chốt" và ghi lại trong bảng "Mâu thuẫn và giả định" của REVIEW_REQUEST.

**Hạ tầng dùng chung nên làm một lần ở task đầu tiên cần đến** (T1.2/T2.1):
- `emu5g/common/framing.py`: `send_frame(writer, bytes)` và `async read_frame(reader, max_len)` với tiền tố 4 byte.
- `emu5g/common/ids.py`: `IdAllocator(name, start, max)` có khóa, cấp và trả ID; hết ID thì ngoại lệ rõ ràng.
- `emu5g/common/sbi.py`: client/server HTTP/1.1 JSON tối giản (aiohttp đã có trong venv), timeout theo giờ ảo, lỗi theo `ProblemDetails` (TS 29.571 §5.2.4.1: `status`, `cause`, `detail`), và phát TraceEvent `proto=http` cho cả request lẫn response (response do server phát vì server là bên gửi response).
- `data/subscribers.yaml`: SUPI, K, OPc, AMF, SQN ban đầu của UDM; UE đọc cùng file (bản sao USIM). Có hàm reset để T2.6 chạy lại sạch.

---

## T1.2 — RRCSetupComplete mang Registration Request

- **Vấn đề.** TASKS T1.2. Sau RRCSetup (T1.1), UE gửi `RRCSetupComplete` trên SRB1 (UL-DCCH), trong đó `dedicatedNAS-Message` chở bản tin NAS đầu tiên (Registration Request). gNB tách NAS-PDU ra để chuyển cho AMF (T2.1).

- **File cần sửa.**
  - Mới: `emu5g/nas/fgmm.py` (dựng và giải mã 5GMM bằng pycrate), `emu5g/nas/suci.py` (SUCI null-scheme; Profile A thêm ở T2.2c), `tests/test_t1_2_rrc_setup_complete.py`.
  - Sửa: `emu5g/ue/rrc_conn.py`, `emu5g/gnb/rrc_conn.py`, `emu5g/rrc/nr_rrc_ccch.py` (hoặc thêm `nr_rrc_dcch.py`).

- **Cách code.**
  1. **Registration Request** (TS 24.501 §8.2.6, Table 8.2.6.1.1), bản tin NAS đầu tiên, gửi bản rõ (security header type 0, vì chưa có ngữ cảnh bảo mật):
     - `5GS registration type`: initial registration, FOR = 1.
     - `ngKSI`: TSC 0, giá trị **7** (không có khóa).
     - `5GS mobile identity`: SUCI (§9.11.3.4) gồm SUPI format IMSI, MCC/MNC từ SUPI, routing indicator `0`, protection scheme `0` (null), home network public key id `0`, scheme output là MSIN dạng BCD.
     - `UE security capability` (IEI 0x2E): 5G-EA0, 128-5G-EA2, 128-5G-IA2 (5G-IA0 tùy chọn).
     - Dựng bằng `pycrate_mobile.NAS5G` (`FGMMRegistrationRequest`), không ghép byte tay.
  2. **RRCSetupComplete** (TS 38.331 §6.2.2, `RRCSetupComplete-IEs`):
     - `rrc-TransactionIdentifier` bằng giá trị trong RRCSetup.
     - `selectedPLMN-Identity = 1` (chỉ số trong danh sách PLMN của SIB1).
     - `dedicatedNAS-Message` là byte NAS ở bước 1.
     - `ng-5G-S-TMSI-Value` và `registeredAMF` chỉ có khi UE đã có 5G-GUTI (xem "Bẫy dữ liệu" bên dưới).
  3. **Đường đi.** RRC PDU (UPER của `UL-DCCH-Message`) → `PdcpEntity` SRB1 (T0.2c) `send()` → Air → gNB `receive()` → giải mã RRC → lấy `dedicatedNAS-Message` → đưa vào hàng đợi "NAS lên AMF" của gNB (T2.1 dùng). Integrity chưa bật nên MAC-I là 4 byte 0 (TS 38.323 §6.3.4; P60 đã kiểm ở T0.2c).
  4. **Trạng thái 5GMM của UE**: `5GMM-DEREGISTERED` → `5GMM-REGISTERED-INITIATED`. Chạy **T3510** (TS 24.501 §10.2, 15 s giờ ảo); hết hạn thì ghi sự kiện `timer`, xử lý lại ở T2.6.
  5. TraceEvent: `proto=nr-rrc`, `channel=nr-rrc.ul.dcch`, `raw_hex` là PDU PDCP. Wireshark: dùng ánh xạ hiện có của collector cho DCCH (PLAN §2.2); nếu khung PDCP không có dissector thì xuất RRC PDU theo channel, và ghi rõ lựa chọn trong REVIEW_REQUEST.

- **Bẫy bảo mật.**
  - Null-scheme lộ MSIN trên vô tuyến. Chỉ dùng cho tới khi T2.2c bật Profile A, và đặt tên cấu hình `suci_protection: null|profileA` để test chọn rõ ràng.
  - gNB không tin `dedicatedNAS-Message`: giới hạn độ dài (OCTET STRING; ví dụ ≤ 9000 byte) và chỉ chuyển tiếp, không giải mã NAS ở gNB.

- **Bẫy dữ liệu và lỗi.**
  - **Đã chốt theo chuẩn (lệch TASKS).** TASKS T1.2 ghi "`registeredAMF: GUAMI`", nhưng TS 38.331 §5.3.3.4 chỉ đặt `registeredAMF` khi tầng trên cung cấp, tức UE đã có 5G-GUTI. Lần đăng ký đầu với SUCI thì không có trường này. Vì vậy chỉ thêm `registeredAMF` (và `ng-5G-S-TMSI-Value`) khi UE có 5G-GUTI từ lần đăng ký trước (T2.5b lưu). Test lần đầu kiểm là **không** có trường này; test lần đăng ký thứ hai (sau T2.5b) kiểm là **có**.
  - MSIN BCD: số chữ số lẻ thì nửa byte cuối là `F`.
  - `rrc-TransactionIdentifier` 0..3 phải khớp RRCSetup.
  - PDCP COUNT của SRB1 bắt đầu từ 0 sau RRCSetup.

- **Cách test.**
  - Đơn vị: Registration Request do dự án sinh giải mã bằng pycrate ra đủ 4 IE; so với tshark `nas-5gs.mm.message_type == 0x41`, `nas-5gs.mm.suci.msin` đúng MSIN.
  - Tích hợp: UE camp (T0.6) → T1.1 → RRCSetupComplete → gNB lấy ra đúng byte NAS (so bằng).
  - tshark: `-Y "nr-rrc.rrcSetupComplete_element"` thấy 1 khung, 0 malformed, 0 warning; `nr-rrc.selectedPLMN_Identity == 1`.
  - Ca biên: `dedicatedNAS-Message` quá dài thì gNB bỏ, WARNING; RRCSetupComplete giải mã lỗi thì gNB không chết.

- **Xong là khi nào.** Test xanh (TASKS ghi 3; được tăng). tshark sạch. gNB có hàng đợi NAS chứa đúng PDU để T2.1 dùng.

---

## T2.1 — N2: NGSetup, InitialUEMessage, chuyển NAS hai chiều

- **Vấn đề.** TASKS T2.1. gNB và AMF lập quan hệ N2 rồi chuyển NAS của UE. Để T2.2a chạy được, task này cần thêm `DownlinkNASTransport` và `UplinkNASTransport` (TS 38.413 §8.6.2, §8.6.3), dù TASKS chưa ghi.

- **File cần sửa.**
  - Mới: `emu5g/ngap/codec.py` (dựng và giải mã NGAP bằng pycrate), `emu5g/amf/` (`__main__.py`, `n2.py`, `ue_ctx.py`), `emu5g/gnb/n2.py`, `tests/test_t2_1_ngap_setup_init.py`.
  - Sửa: collector, nếu khung NGAP chưa được đóng SCTP PPID 60 đúng (đã có ở T0.3a, cần kiểm lại).

- **Cách code.**
  1. **Vận chuyển.** AMF nghe TCP `127.0.0.5:38412`, gNB kết nối từ `127.0.0.2` (bind cổng nguồn tạm thuộc `127.0.0.2`). Một PDU NGAP (APER) là một khung. Collector đóng thành SCTP DATA PPID 60, giữ nguyên cổng (PLAN §2.2).
  2. **NGSetupRequest** (TS 38.413 §9.2.6.1), các IE M:
     - `GlobalRANNodeID` (gNB-ID 22..32 bit từ config);
     - `SupportedTAList` (TAC 3 byte từ config T0.6, `BroadcastPLMNList` có S-NSSAI SST 1);
     - `DefaultPagingDRX` (v128).
     
     `RANNodeName` là O. Lấy `procedureCode` và `id-*` từ `NGAP_Constants`, không gõ số.
  3. **NGSetupResponse** (§9.2.6.2), các IE M: `AMFName`, `ServedGUAMIList` (PLMN 001/01, AMF Region 1, Set 1, Pointer 0), `RelativeAMFCapacity` (255), `PLMNSupportList`. TAC hoặc PLMN không khớp thì AMF trả `NGSetupFailure` với cause `misc unknown-PLMN-or-SNPN`; gNB chờ `TimeToWait` rồi thử lại.
  4. **InitialUEMessage** (§9.2.5.1, M):
     - `RAN-UE-NGAP-ID` (cấp bằng `IdAllocator` của gNB);
     - `NAS-PDU`;
     - `UserLocationInformation` → `userLocationInformationNR` {NR-CGI (PLMN + cellIdentity 36 bit của T0.6), TAI};
     - `RRCEstablishmentCause` (ánh xạ từ establishmentCause của Msg3).
     
     `FiveG-S-TMSI` (O) chỉ có khi RRCSetupComplete có `ng-5G-S-TMSI-Value`.
  5. **AMF** tạo ngữ cảnh UE, cấp `AMF-UE-NGAP-ID` (`IdAllocator`, 40 bit) và giải mã NAS-PDU (5GMM). Trong task này AMF chỉ ghi log Registration Request; T2.2a nối tiếp.
  6. **DownlinkNASTransport / UplinkNASTransport:**
     - gNB nhận DL thì gửi NAS cho UE qua RRC `DLInformationTransfer` (`dedicatedNAS-Message`).
     - UE gửi NAS lên qua `ULInformationTransfer`, gNB đóng `UplinkNASTransport` (kèm `UserLocationInformation`).
  7. gNB giữ bảng `RAN-UE-NGAP-ID ↔ C-RNTI ↔ AMF-UE-NGAP-ID`. AMF-UE-NGAP-ID học từ bản tin DL đầu tiên.

- **Bẫy bảo mật.**
  - AMF chỉ nhận kết nối N2 từ IP có trong cấu hình gNB.
  - Khung > 1 MiB thì đóng.
  - NGAP giải mã lỗi thì AMF gửi `ErrorIndication` (§8.7.5) thay vì chết.
  - Không tin `AMF-UE-NGAP-ID` trong bản tin UL: phải khớp ngữ cảnh đang có (ID lạ thì `ErrorIndication` cause `unknown-local-UE-NGAP-ID`).

- **Bẫy dữ liệu và lỗi.**
  - APER, không phải UPER.
  - `AMF-UE-NGAP-ID` là INTEGER 0..2^40−1, `RAN-UE-NGAP-ID` là 0..2^32−1.
  - `NR-CGI.nRCellIdentity` là BIT STRING 36 bit; dùng đúng `cellIdentity` của SIB1 (T0.6), không dùng PCI.
  - TAC là OCTET STRING 3 byte.
  - gNB gửi InitialUEMessage trước khi NGSetup xong: phải xếp hàng chờ, không gửi.

- **Cách test.**
  - Đơn vị: dựng/giải mã 3 bản tin rồi so pycrate và tshark (`ngap.procedureCode`, `ngap.RAN_UE_NGAP_ID`).
  - Tích hợp: AMF + gNB tiến trình thật → NGSetup → T1.1/T1.2 → InitialUEMessage có đúng NAS-PDU (so byte), ULI có đúng NR-CGI.
  - DL/UL NAS: AMF gửi một DownlinkNASTransport thử, UE nhận đúng byte; UE gửi lại, AMF nhận đúng byte.
  - tshark: SCTP PPID 60, `ngap`, 0 malformed, 0 warning, CRC32c đúng.
  - Ca biên: NGSetupFailure + TimeToWait; khung hỏng thì ErrorIndication; 2 UE thì 2 RAN-UE-NGAP-ID khác nhau.

- **Xong là khi nào.** Test xanh (TASKS ghi 4, được tăng). NAS đi hai chiều được UE ↔ AMF.

---

## T2.2a — 5G-AKA thành công qua SBI

- **Vấn đề.** TASKS T2.2a. Luồng nằm ở TS 33.501 §6.1.3.2; API ở TS 29.509 (Nausf_UEAuthentication) và TS 29.503 (Nudm_UEAU).

- **File cần sửa.**
  - Mới: `emu5g/ausf/`, `emu5g/udm/`, `emu5g/common/sbi.py`, `emu5g/ue/usim.py` (USIM: kiểm AUTN, tính RES*), `emu5g/amf/auth.py`, `data/subscribers.yaml`, `tests/test_t2_2a_aka_success.py`.
  - Dùng lại: `emu5g/crypto/milenage.py`, `emu5g/crypto/kdf.py` (đã có `derive_k_ausf`, `derive_res_star`, `derive_k_seaf`).

- **Cách code.**
  1. **UDM** (`127.0.0.9:80`): `POST /nudm-ueau/v1/{supiOrSuci}/security-information/generate-auth-data`.
     - Thân `AuthenticationInfoRequest`: `servingNetworkName`, `ausfInstanceId`.
     - Giải SUCI (null-scheme ở đây; Profile A ở T2.2c) ra SUPI.
     - Sinh RAND bằng `secrets.token_bytes(16)`; test được bơm RAND.
     - SQN lấy từ `subscribers.yaml` rồi tăng (TS 33.102 Annex C, chế độ không chỉ số: SEQ += 1).
     - Milenage f1..f5 với **AMF có bit tách 1** (`0x8000`, TS 33.501 Annex A.2 / TS 33.102 Annex H).
     - AUTN = (SQN ⊕ AK) ‖ AMF ‖ MAC-A.
     - XRES* theo TS 33.501 Annex A.4 (`derive_res_star`).
     - K_AUSF theo Annex A.2 (`derive_k_ausf`, tham số SQN ⊕ AK).
     - Trả `AuthenticationInfoResult` {`authType: "5G_AKA"`, `authenticationVector`: {`avType: "5G_HE_AKA"`, `rand`, `autn`, `xresStar`, `kausf`}, `supi`}, các giá trị là hex.
  2. **AUSF** (`127.0.0.8:80`): `POST /nausf-auth/v1/ue-authentications`.
     - Thân `AuthenticationInfo`: `supiOrSuci`, `servingNetworkName`.
     - Gọi UDM, giữ XRES* và K_AUSF.
     - HXRES* = SHA-256(RAND ‖ XRES*), lấy 16 byte thấp nhất (Annex A.5).
     - K_SEAF = KDF(K_AUSF, SNN) (Annex A.6).
     - Trả **201 Created**, header `Location: .../ue-authentications/{authCtxId}`, thân `UEAuthenticationCtx` {`authType: "5G_AKA"`, `5gAuthData`: {`rand`, `autn`, `hxresStar`}, `_links`: {`5g-aka`: {`href`: ".../5g-aka-confirmation"}}}.
  3. **AMF:**
     - Từ Registration Request lấy SUCI, gọi AUSF.
     - Gửi NAS **Authentication Request** (TS 24.501 §8.2.1): ngKSI (TSC 0, giá trị cấp mới 0..6), ABBA `0x0000`, RAND (IEI 0x21), AUTN (IEI 0x20).
     - Chạy **T3560** (6 s giờ ảo).
  4. **UE (USIM):**
     - Tính AK, khôi phục SQN, tính XMAC rồi so với MAC.
     - Kiểm SQN mới (TS 33.102 §6.3.3 và Annex C; lưu SQN_MS).
     - Tính RES*, K_AUSF, K_SEAF cùng công thức; gửi **Authentication Response** (§8.2.2, IEI 0x2D RES* 16 byte).
  5. **AMF so HRES*:** HRES* = SHA-256(RAND ‖ RES*)[16 byte thấp], so với HXRES*. Khớp thì `PUT .../5g-aka-confirmation` thân `ConfirmationData` {`resStar`}. AUSF so RES* với XRES* rồi trả 200 `ConfirmationDataResponse` {`authResult: "AUTHENTICATION_SUCCESS"`, `supi`, `kseaf`}.
  6. **Serving network name** (TS 24.501 §9.12.1): `5G:mnc001.mcc001.3gppnetwork.org`, MNC luôn 3 chữ số. Lấy từ PLMN trong config, không gõ cứng.

- **Bẫy bảo mật.**
  - K, OPc không bao giờ rời UDM và USIM: không có trong JSON, log hay trace.
  - `kausf` chỉ đi UDM→AUSF; `kseaf` chỉ đi AUSF→AMF. Hai giá trị này có trong trace vì là lab (PLAN §1.5 cho phép khóa thử); ghi rõ là khóa thử.
  - AUSF so XRES* theo thời gian hằng (`hmac.compare_digest`).
  - `supiOrSuci` trong URL phải qua kiểm định dạng (regex `suci-…|imsi-\d{5,15}`) trước khi tra.

- **Bẫy dữ liệu và lỗi.**
  - KDF dùng tham số có độ dài 2 byte big-endian (TS 33.220 Annex B.2); dùng `kdf()` có sẵn.
  - RES* là 16 byte **cuối** của đầu ra KDF.
  - SNN đi vào KDF là chuỗi UTF-8, không có ký tự kết thúc.
  - AMF dùng trong Milenage là 2 byte; bit tách là bit cao nhất.
  - SQN là 6 byte.
  - HTTP phải là `HTTP/1.1` với `Content-Type: application/json`, để Wireshark mổ được (P66/P70 đã kiểm ở collector).

- **Cách test.**
  - Đơn vị:
    - với Test Set 1 của TS 35.208 và SNN cố định, XRES* của UDM bằng RES* của UE;
    - đối chiếu với vector 5G-AKA đã kiểm ở T0.1 nếu có; nếu không có thì tính độc lập RES* bằng `hashlib`/`hmac` trong test, không gọi `kdf()` của dự án.
  - Tích hợp: UE→gNB→AMF→AUSF→UDM thật → Authentication Request/Response → `AUTHENTICATION_SUCCESS`.
  - Trace: đúng 6 bản tin HTTP (3 cặp) trên cổng 80, response cùng `tcp.stream` với request, và 2 bản tin NAS 5GMM (`0x56`, `0x57`).
  - tshark: `http`, `json`, `nas-5gs`, 0 malformed.
  - Ca biên: AMF nhận RES* sai thì không gửi PUT, gửi Authentication Reject (giữ cho T2.2b); T3560 hết hạn thì gửi lại Authentication Request (tối đa 4 lần, TS 24.501 §5.4.1.3.7).

- **Xong là khi nào.** Test xanh (TASKS ghi 5). AMF có K_SEAF cho T2.3.

---

## T2.2b — Lỗi xác thực: MAC failure, Synch failure (AUTS), Authentication Reject

- **Vấn đề.** TASKS T2.2b. UE xử lý theo TS 24.501 §5.4.1.3.6/§5.4.1.3.7; đồng bộ lại theo TS 33.102 §6.3.5.

- **File cần sửa.** `emu5g/ue/usim.py`, `emu5g/amf/auth.py`, `emu5g/ausf/`, `emu5g/udm/`, `tests/test_t2_2b_auth_failures.py`.

- **Cách code.**
  1. **MAC failure.**
     - UE thấy XMAC ≠ MAC thì **không** tính RES*.
     - Gửi **Authentication Failure** (§8.2.4) với 5GMM cause **#20 "MAC failure"**.
     - Chạy T3520 (15 s giờ ảo).
  2. **Synch failure.**
     - MAC đúng nhưng SQN không mới thì UE tính
       `AUTS = (SQN_MS ⊕ f5*(K, RAND)) ‖ MAC-S`, với `MAC-S = f1*(K, SQN_MS, RAND, AMF*)`.
     - **AMF\* là 2 byte 0x0000** (TS 33.102 §6.3.3: "dummy value of all zeros").
     - Gửi Authentication Failure cause **#21 "Synch failure"**, IE Authentication failure parameter (IEI 0x30) chứa AUTS 14 byte.
  3. **AMF xử lý synch failure.** Gọi lại AUSF với `AuthenticationInfo.resynchronizationInfo` {`rand`, `auts`} (TS 29.509). AUSF chuyển cho UDM (`AuthenticationInfoRequest.resynchronizationInfo`, TS 29.503).
  4. **UDM đồng bộ lại.**
     - SQN_MS = AUTS[0:6] ⊕ f5*(K, RAND).
     - Kiểm MAC-S bằng f1*. Sai thì từ chối (HTTP 403 kèm `ProblemDetails`).
     - Đúng thì SQN_HE = SQN_MS rồi tăng; sinh vector mới; luồng T2.2a chạy lại và thành công.
  5. **AMF xử lý MAC failure** (đã chốt theo TS 24.501 §5.4.1.3.7, cause #20):
     - **UE được định danh bằng 5G-GUTI** (đăng ký lần sau): ở lần MAC failure đầu tiên AMF chạy **Identification** (§5.4.3, Identity Request kiểu SUCI) để kiểm 5G-GUTI có ánh xạ đúng SUPI không.
       - Ánh xạ **sai**: AMF lấy vector mới cho SUPI đúng, gửi **Authentication Request** mới.
       - Ánh xạ **đúng**: AMF kết thúc bằng **Authentication Reject** (§8.2.5).
     - **UE được định danh bằng SUCI** (đăng ký đầu, đúng ca của TASKS): định danh đã là SUCI nên Identification không cho thêm thông tin; AMF gửi **Authentication Reject** ngay (§5.4.1.3.7 cho phép kết thúc, tham chiếu §5.4.1.3.5).
     - Sau Reject, AMF giải phóng ngữ cảnh (NGAP `UEContextReleaseCommand` làm ở T4.1; ở đây dừng xử lý và ghi `state`).
     - Test: ca SUCI → Reject; ca 5G-GUTI → Identity Request rồi Reject.
  6. **UE nhận Authentication Reject.** Về `5GMM-DEREGISTERED`, đặt USIM "không hợp lệ" cho tới khi tắt/bật (§5.4.1.3.5); không tự đăng ký lại trong test.

- **Bẫy bảo mật.**
  - UE không tiết lộ SQN_MS ở dạng rõ: chỉ gửi AUTS.
  - UDM không tin AUTS nếu MAC-S sai.
  - Giới hạn số lần đồng bộ lại liên tiếp (ví dụ 2), để chống vòng lặp.

- **Bẫy dữ liệu và lỗi.**
  - f1* và f5* khác f1 và f5 (hằng c/r khác nhau, TS 35.206); đã có `f1star`, `f5star` trong `milenage.py`.
  - AUTS là 6 + 8 = 14 byte.
  - Synch failure **không** kèm RES*.
  - Tiêu chí "SQN không mới" theo TS 33.102 Annex C.2.2: dùng SEQ và giới hạn Δ (cấu hình, ví dụ 2^28), không so `<=` thô.

- **Cách test.**
  - MAC failure: UE dùng K khác UDM → cause #20 → Authentication Reject; trace không có Security Mode Command nào.
  - Synch failure: SQN của UDM thấp hơn SQN_MS của UE → AUTS → UDM khôi phục SQN_MS khớp từng bit (so với giá trị UE in ra) → lần sau thành công.
  - AUTS hỏng 1 bit → UDM 403, AMF không lặp vô hạn.
  - Đơn vị f1*/f5* so với TS 35.208 Test Set 1 (MAC-S, AK* có trong bảng của chuẩn).

- **Xong là khi nào.** Test xanh (TASKS ghi 4). Không có vòng lặp xác thực vô hạn.

---

## T2.2c — SUCI bằng ECIES Profile A

- **Vấn đề.** TASKS T2.2c; TS 33.501 Annex C.3 (thủ tục ECIES), C.3.4.1 (Profile A), C.4 (vector thử).

- **File cần sửa.** `emu5g/nas/suci.py`, `emu5g/udm/sidf.py` (de-conceal), `data/hn_keys/` (khóa thử của mạng), `tests/test_t2_2c_suci_ecies.py`. Thư viện: `cryptography` (X25519, AES-CTR, HMAC, có sẵn trong venv).

- **Cách code.**
  1. **Profile A:**
     - Curve25519 (X25519) cho khóa tạm của UE và khóa công khai mạng; shared secret = X25519(eph_priv, hn_pub).
     - KDF: ANSI-X9.63-KDF với SHA-256, SharedInfo1 = khóa công khai tạm của UE (32 byte), đầu ra 64 byte, chia thành EncKey 16 ‖ ICB 16 ‖ MACKey 32.
     - Mã hóa: AES-128-CTR với ICB làm bộ đếm khởi đầu.
     - MAC: HMAC-SHA-256(MACKey, ciphertext), cắt 8 byte.
  2. Plaintext = MSIN BCD (Annex C.3.2/C.3.4: theo định dạng scheme input của chuẩn).
  3. **Scheme output** = khóa công khai tạm (32) ‖ ciphertext ‖ MAC tag (8). Đặt vào SUCI với protection scheme id = **1** và Home Network Public Key Identifier từ config.
  4. **UDM (SIDF):** tính lại shared secret bằng khóa bí mật của mạng, kiểm MAC trước, rồi mới giải mã. Sai MAC thì trả lỗi (`ProblemDetails`), không giải.
  5. Cấu hình `suci_protection: profileA` cho UE; UDM giữ map `hn_key_id → private key`.

- **Bẫy bảo mật.**
  - Khóa bí mật mạng chỉ UDM đọc. File khóa thử ghi rõ là khóa vector của TS 33.501 C.4, không dùng ở đâu khác.
  - So MAC bằng `hmac.compare_digest`.
  - Mỗi lần tạo SUCI phải sinh khóa tạm mới (`X25519PrivateKey.generate()`). Không tái dùng, trừ test vector.
  - Giải mã chỉ khi MAC đúng (chống oracle).

- **Bẫy dữ liệu và lỗi.**
  - Thứ tự "ICB" và cách tăng bộ đếm CTR: toàn bộ 16 byte là bộ đếm big-endian.
  - SharedInfo1 là khóa công khai tạm, dạng byte thô 32 byte.
  - **Lấy vector từ chính văn bản TS 33.501 Annex C.4** (Profile A, có khóa bí mật/công khai mạng, khóa tạm, shared key, MSIN, scheme output). Chép nguyên văn vào `tests/data/suci_profile_a.json` kèm số phiên bản chuẩn và URL nguồn. **Không gõ lại từ trí nhớ.**
  - BCD của MSIN số lẻ chữ số: nửa byte cuối là `F`.

- **Cách test.**
  - Vector C.4: với khóa tạm cố định, scheme output khớp từng byte; UDM giải ra đúng MSIN.
  - Ngẫu nhiên: 100 lần sinh SUCI cho `imsi-001010000000001`, UDM giải đúng 100/100, và 100 scheme output khác nhau.
  - Sửa 1 bit ciphertext hoặc MAC → UDM từ chối.
  - Tích hợp: luồng T2.2a với Profile A vẫn thành công.

- **Xong là khi nào.** Test xanh (TASKS ghi 3). tshark hiện `nas-5gs.mm.suci.scheme_id == 1`.

---

## T2.3 — NAS Security Mode Command / Complete / Reject

- **Vấn đề.** TASKS T2.3; TS 24.501 §5.4.2 (thủ tục), §4.4 (bảo vệ NAS), §8.2.25–27 (bản tin); TS 33.501 §6.7.2 và Annex A.7, A.8.

- **File cần sửa.**
  - Mới: `emu5g/nas/security.py` (NAS COUNT, bảo vệ/giải bảo vệ, header type), `tests/test_t2_3_nas_security.py`.
  - Sửa: `emu5g/amf/`, `emu5g/ue/` (thành phần NAS).
  - Dùng lại: `kdf.py` (`derive_k_amf`, `derive_k_nas_int`, `derive_k_nas_enc`), `nia2.py`, `nea2.py`.

- **Cách code.**
  1. **Khóa.**
     - K_AMF = KDF(K_SEAF, SUPI, ABBA) (A.7). SUPI dạng IMSI chữ số, không có tiền tố "imsi-": kiểm lại định dạng trong A.7 và ghi giả định.
     - K_NASint = KDF(K_AMF, 0x69, P0 = 0x02, P1 = alg id)[16 byte cuối]; K_NASenc dùng P0 = 0x01 (A.8).
  2. **NAS COUNT** (TS 24.501 §4.4.3):
     - 24 bit = NAS overflow (16) ‖ NAS SQN (8), mỗi chiều một bộ đếm, bắt đầu 0 khi có ngữ cảnh mới.
     - Bên nhận ước lượng overflow khi SQN quay vòng.
  3. **Tham số 128-NIA2 cho NAS** (TS 33.501 §D.3.1 / TS 24.501 §4.4.3.3):
     - COUNT = NAS COUNT (32 bit, 8 bit cao bằng 0);
     - BEARER = NAS connection identifier = **0** cho truy nhập 3GPP;
     - DIRECTION 0 = UL, 1 = DL;
     - MESSAGE = NAS SQN (1 byte) ‖ bản tin NAS (rõ hoặc đã mã hóa).
     - MAC 4 byte đặt sau header: EPD 0x7E, security header type, MAC, SQN, bản tin.
  4. **Security Mode Command** (§8.2.25):
     - `Selected NAS security algorithms` (5G-EA2 hoặc 5G-EA0, và 5G-IA2);
     - `ngKSI`;
     - `Replayed UE security capabilities` (chép từ Registration Request);
     - `IMEISV request` (IEI 0xE-, "IMEISV requested");
     - `Additional 5G security information` với RINMR = 1 nếu cần bản Registration Request đầy đủ.
     
     Header type **3** (integrity protected with new 5G NAS security context), **không** mã hóa. Chạy T3560.
  5. **UE:**
     - Kiểm replayed capabilities bằng giá trị đã gửi, thuật toán được hỗ trợ, rồi MAC.
     - Đạt thì gửi **Security Mode Complete** (§8.2.26), header type **4** (integrity protected and ciphered with new context): `IMEISV` (5GS mobile identity type IMEISV, từ config), và `NAS message container` chứa Registration Request đầy đủ nếu RINMR = 1.
  6. **Không đạt:**
     - capabilities không khớp → **Security Mode Reject** (§8.2.27) cause **#23**;
     - lỗi khác → cause **#24**.
     - **SMC sai MAC** (đã chốt theo TS 33.501 §6.7.2: UE "shall reply with a NAS Security Mode Reject message"): UE gửi **Security Mode Reject** cause **#24**.
     - **Bảo vệ của bản Reject** (§6.7.2): có ngữ cảnh 5G NAS cũ thì bảo vệ bằng ngữ cảnh cũ; không có ngữ cảnh cũ (đăng ký đầu, ca của TASKS) thì gửi **không bảo vệ** (header type 0).
     - UE không dùng ngữ cảnh mới trong SMC bị từ chối.
  7. Từ đây mọi NAS hai chiều được bảo vệ (header type 2). AMF/UE bỏ bản tin MAC sai (WARNING), trừ các bản tin được miễn ở §4.4.4.

- **Bẫy bảo mật.**
  - So MAC bằng `hmac.compare_digest`.
  - Không chấp nhận NEA0/NIA0 nếu config cấm; 5G-IA0 chỉ cho cuộc gọi khẩn (§4.4.4.1): không dùng.
  - Chống phát lại: bản tin có NAS COUNT đã thấy thì bỏ.
  - Không ghi K_NASint/K_NASenc vào log INFO.

- **Bẫy dữ liệu và lỗi.**
  - P0 của NAS (0x01 enc, 0x02 int) khác của RRC (0x03, 0x04).
  - Alg id: NEA2/NIA2 = 2.
  - NAS SQN quay vòng 255 → 0 thì tăng overflow.
  - Mã hóa NAS (NEA2) chỉ áp lên phần bản tin, không áp lên SQN.
  - MAC tính trên bản đã mã hóa.

- **Cách test.**
  - Đơn vị: MAC NAS của dự án khớp cài đặt độc lập trong test (dùng `cryptography` CMAC trực tiếp theo §D.3.1) cho 3 bản tin.
  - Tích hợp: sau T2.2a → SMC → SMC Complete; tshark giải được SMC (`nas-5gs.mm.message_type == 0x5d`). SMC Complete hiện là bản tin đã bảo vệ; nếu Wireshark không có khóa thì kiểm header type 4.
  - Đổi 1 bit SMC → Security Mode Reject #24; replayed capabilities sai → Reject #23.
  - Bản tin UL sau SMC có NAS COUNT tăng dần; bản tin phát lại bị bỏ.

- **Xong là khi nào.** Test xanh (TASKS ghi 4). AMF và UE có ngữ cảnh NAS bảo mật cho T2.4.

---

## T2.4 — InitialContextSetupRequest và AS Security Mode

- **Vấn đề.** TASKS T2.4; TS 38.413 §8.3.1 (Initial Context Setup), TS 38.331 §5.3.4 (AS security activation), TS 33.501 §6.7.4, A.9 (K_gNB), A.8 (khóa RRC).

- **File cần sửa.** `emu5g/amf/` (gửi ICS), `emu5g/gnb/` (ngữ cảnh UE, khóa, RRC SMC), `emu5g/ue/` (RRC SMC), `emu5g/rrc/nr_rrc_dcch.py`, `tests/test_t2_4_as_security.py`. Dùng lại: `derive_k_gnb`, `derive_k_rrc_int`, `derive_k_rrc_enc`, `PdcpEntity.set_security`.

- **Cách code.**
  1. **K_gNB** = KDF(K_AMF, 0x6E, UL NAS COUNT, access type distinguisher 0x01) (A.9). UL NAS COUNT là COUNT của bản tin NAS UL **mới nhất** khi AMF dựng ICS (Security Mode Complete).
  2. **InitialContextSetupRequest** (TS 38.413 §9.2.2.1), các IE M:
     - `AMF-UE-NGAP-ID`, `RAN-UE-NGAP-ID`;
     - `GUAMI`;
     - `AllowedNSSAI` (SST 1);
     - `UESecurityCapabilities` (NR: NEA2, NIA2 từ Registration Request);
     - `SecurityKey` (K_gNB, BIT STRING 256).
     
     `NAS-PDU` (O): theo luồng chuẩn (TS 23.502 §4.2.2.2.2 bước 21), **Registration Accept đi trong NAS-PDU của InitialContextSetupRequest**. Ở T2.4 hỗ trợ IE này (gNB giữ NAS-PDU lại, chưa gửi); T2.5b mới điền Registration Accept. Test T2.4 chạy ICS không có NAS-PDU.
     `CoreNetworkAssistanceInformationForInactive` (O): AMF điền (DRX, periodic registration update timer, TAI list for RRC Inactive) để T4.1 được phép đưa UE vào RRC_INACTIVE (TS 38.413 §8.3.1.2). Thêm ở task này hoặc ở T4.1.
  3. **gNB:**
     - K_RRCint = KDF(K_gNB, 0x69, 0x04, 0x02)[−16:], K_RRCenc = KDF(K_gNB, 0x69, 0x03, 0x02)[−16:] (PLAN §1.4);
     - chọn thuật toán từ UESecurityCapabilities giao với cấu hình gNB.
  4. **RRC SecurityModeCommand** (DL-DCCH, TS 38.331 §6.2.2): `securityConfigSMC.securityAlgorithmConfig` {`cipheringAlgorithm` nea2 hoặc nea0, `integrityProtAlgorithm` nia2}. Theo §5.3.4.2, bản tin này **được bảo vệ toàn vẹn, không mã hóa**: gNB bật integrity cho SRB1 trước khi gửi, bật ciphering DL sau khi gửi.
  5. **UE:** tính khóa, kiểm MAC-I của SMC (PDCP T0.2c: COUNT, BEARER = 0 cho SRB1, DIRECTION = 1).
     - Đạt thì gửi **SecurityModeComplete**: bảo vệ toàn vẹn, **chưa mã hóa** (§5.3.4.3). Sau đó bật ciphering cho mọi bản tin tiếp theo.
     - Lỗi thì gửi **SecurityModeFailure** (không bảo vệ), tiếp tục với cấu hình cũ.
  6. Từ đây mọi RRC DCCH có MAC-I 4 byte thật, và được mã hóa nếu nea2.
  7. `InitialContextSetupResponse` gửi ở T2.5b, sau khi RRCReconfiguration xong (TASKS). Để T2.4 tự đứng được, ghi rõ trong test là ICS Response chưa gửi.

- **Bẫy bảo mật.**
  - K_gNB chỉ đi AMF → gNB trên N2; không vào RRC.
  - MAC-I sai thì PDCP bỏ PDU (`PdcpIntegrityError`) và báo lên RRC; RRC không xử lý tiếp.
  - Không cho NEA0 khi cấu hình đòi mã hóa.

- **Bẫy dữ liệu và lỗi.**
  - BEARER = SRB ID − 1 (SRB1 → 0; TS 38.323 §5.9, PLAN §1.4).
  - COUNT bắt đầu từ COUNT hiện tại của SRB1 (đã có RRCSetupComplete, ULInformationTransfer…), **không** về 0 khi bật bảo mật.
  - Thứ tự bật integrity, ciphering ở mỗi bên phải đúng §5.3.4, không thì bản tin kế tiếp giải sai.
  - `SecurityKey` là BIT STRING SIZE(256).

- **Cách test.**
  - Đơn vị: K_gNB, K_RRCint của dự án bằng giá trị tính độc lập trong test (dựng KDF bằng `hmac`).
  - Tích hợp: sau T2.3 → ICS → RRC SMC → SMC Complete. tshark: `ngap.procedureCode` của InitialContextSetup và `nr-rrc.securityModeCommand_element`, 0 malformed.
  - Bản tin DCCH UL kế tiếp: 4 byte MAC-I khác 0 và khớp NIA2 tính độc lập.
  - Đổi 1 bit SMC → UE gửi SecurityModeFailure.

- **Xong là khi nào.** Test xanh (TASKS ghi 4). SRB1 hai chiều có bảo vệ.

---

## T2.5a — UE Capability Enquiry / Information, UERadioCapabilityInfoIndication

- **Vấn đề.** TASKS T2.5a; TS 38.331 §5.6.1, TS 38.306 (nội dung năng lực), TS 38.413 §8.14.1.

- **File cần sửa.** `emu5g/rrc/nr_rrc_dcch.py`, `emu5g/ue/capability.py`, `data/ue_capability.yaml`, `emu5g/gnb/`, `tests/test_t2_5a_ue_capability.py`.

- **Cách code.**
  1. gNB gửi **UECapabilityEnquiry** (chỉ sau T2.4, §5.6.1.1): `ue-CapabilityRAT-RequestList` = [{`rat-Type: nr`}, {`rat-Type: eutra-nr`}, {`rat-Type: eutra`}]. `RAT-Type` trong ASN.1 có `nr`, `eutra-nr`, `eutra`; reviewer đã kiểm bằng pycrate. Có thể thêm `capabilityRequestFilterCommon` (`frequencyBandListFilter` n41, n78).
  2. UE trả **UECapabilityInformation**: `ue-CapabilityRAT-ContainerList`, mỗi phần tử `ue-CapabilityRAT-Container` là OCTET STRING chứa:
     - với `nr`: `UE-NR-Capability`. Tối thiểu có `accessStratumRelease rel15`, `pdcp-Parameters` (`supportedROHC-Profiles` toàn false, `maxNumberROHC-ContextSessions cs2`), `phy-Parameters {}`, `rf-Parameters.supportedBandListNR` = [n41, n78], mỗi băng `bandNR` (và `ue-PowerClass pc3` nếu khai).
     - với `eutra-nr`: `UE-MRDC-Capability` có `rf-ParametersMRDC.supportedBandCombinationList`. Ví dụ tổ hợp EN-DC b3 + n78.
     - với `eutra`: `UE-EUTRA-Capability` (ASN.1 của TS 36.331, `pycrate_asn1dir.RRCLTE`) có `rf-Parameters.supportedBandListEUTRA` gồm b1, b3, b8, b28. Đây là chỗ chuẩn của băng LTE.
     
     Nội dung lấy từ `data/ue_capability.yaml`, không gõ trong mã.
  3. gNB lưu năng lực và gửi NGAP **UERadioCapabilityInfoIndication**: `AMF-UE-NGAP-ID`, `RAN-UE-NGAP-ID`, `UERadioCapability`. AMF lưu theo UE.
     - Nội dung `UERadioCapability` (TS 38.413 §9.3.1.74): bản tin **`UERadioAccessCapabilityInformation`** của TS 38.331 (bản tin giữa các node, `pycrate_asn1dir.RRCNR.NR_InterNodeDefinitions`).
     - Trường `ue-RadioAccessCapabilityInfo` của nó là OCTET STRING CONTAINING `UE-CapabilityRAT-ContainerList`: chính danh sách container UE vừa gửi. Reviewer đã kiểm cấu trúc này bằng pycrate.
     - Mã hóa UPER `UERadioAccessCapabilityInformation` rồi đặt vào IE NGAP.

- **Bẫy bảo mật.** gNB giới hạn kích thước năng lực (ví dụ ≤ 64 KiB) trước khi giải; năng lực là dữ liệu từ UE, không tin.

- **Bẫy dữ liệu và lỗi.**
  - Container là OCTET STRING: mã hóa `UE-NR-Capability` riêng (UPER) rồi đặt vào (`_const_cont` hoặc encode rồi `set_val` bytes).
  - **Đã chốt theo chuẩn (lệch TASKS).** TASKS liệt kê "b1, b3, b8, b28" chung với năng lực NR, nhưng băng LTE không thuộc `UE-NR-Capability`. Chỗ chuẩn: danh sách băng ở `UE-EUTRA-Capability` (rat-Type `eutra`), tổ hợp ở `UE-MRDC-Capability`. Test kiểm `supportedBandListNR` = {n41, n78} và `supportedBandListEUTRA` = {1, 3, 8, 28}.
  - Đừng nhét thẳng `UECapabilityInformation` (bản tin DCCH) vào IE NGAP: phải là `UERadioAccessCapabilityInformation` (§9.3.1.74).
  - Phải gửi enquiry sau khi AS security bật; gửi trước là sai thứ tự (test phải bắt).

- **Cách test.**
  - tshark `-Y "nr-rrc.ueCapabilityInformation_element"`: 1 khung, cây có `supportedBandListNR` đủ n41, n78 và `pdcp-Parameters`; 0 malformed.
  - NGAP UERadioCapabilityInfoIndication: 0 malformed; AMF lưu đúng byte.
  - Thứ tự: thử gọi enquiry trước T2.4 → gNB từ chối (lỗi lập trình, assert/log ERROR).

- **Xong là khi nào.** Test xanh (TASKS ghi 3).

---

## T2.5b — Registration Accept / Complete, toàn trình đăng ký

- **Vấn đề.** TASKS T2.5b; TS 23.502 §4.2.2.2.2 (thứ tự), TS 24.501 §8.2.7, §8.2.8, TS 38.331 §5.3.5 (RRCReconfiguration).

- **File cần sửa.** `emu5g/amf/registration.py`, `emu5g/gnb/`, `emu5g/ue/`, `tests/test_t2_5b_registration_e2e.py`, một kịch bản chạy toàn trình (`emu5g/scenarios/registration.py`).

- **Cách code.**
  1. **AMF cấp 5G-GUTI:** GUAMI ‖ 5G-TMSI (32 bit, `secrets`, không trùng). TAI list chứa TAC của cell. Allowed NSSAI SST 1.
  2. **Registration Accept** (§8.2.7):
     - `5GS registration result` M (3GPP access);
     - `5G-GUTI` (IEI 0x77, 5GS mobile identity type GUTI);
     - `TAI list` (0x54);
     - `Allowed NSSAI` (0x15);
     - `T3512 value` (0x5E, GPRS timer 3).
     
     Bảo vệ NAS header type 2. Chạy **T3550**.
  3. **Đường đi** (đã chốt theo chuẩn: TS 23.502 §4.2.2.2.2 bước 21; TS 38.413 §8.3.1.2):
     - AMF đặt Registration Accept (đã bảo vệ NAS) vào **`NAS-PDU` của InitialContextSetupRequest**.
     - gNB giữ NAS-PDU, chạy AS SMC (T2.4) và UE Capability (T2.5a), rồi gửi **RRCReconfiguration** gồm SRB2 (`srb-ToAddModList` srb-Identity 2) và `dedicatedNAS-MessageList` [Registration Accept]. Phần này khớp ý TASKS.
     - Không dùng DownlinkNASTransport riêng cho Accept.
     - Thứ tự kỳ vọng trong trace: InitialContextSetupRequest(NAS: Registration Accept) → RRC SecurityModeCommand → SecurityModeComplete → UECapabilityEnquiry → UECapabilityInformation → UERadioCapabilityInfoIndication → RRCReconfiguration(NAS: Registration Accept) → RRCReconfigurationComplete → InitialContextSetupResponse → UplinkNASTransport(Registration Complete).
  4. UE áp cấu hình SRB2 (PDCP entity mới, BEARER = 1, COUNT 0, dùng cùng K_RRC) rồi gửi **RRCReconfigurationComplete**.
  5. gNB gửi **InitialContextSetupResponse** (TS 38.413 §9.2.2.2, `AMF-UE-NGAP-ID`, `RAN-UE-NGAP-ID`).
  6. UE lưu 5G-GUTI, TAI list, rồi gửi **Registration Complete** (§8.2.8) qua ULInformationTransfer → UplinkNASTransport. Trạng thái `5GMM-REGISTERED`, `RRC_CONNECTED`. AMF dừng T3550.
  7. Configuration Update Command là tùy chọn: bỏ, hoặc làm khi còn thời gian.

- **Bẫy bảo mật.**
  - 5G-TMSI là ngẫu nhiên, không tuần tự (TS 33.501 §6.12.3 yêu cầu làm mới GUTI).
  - Registration Accept luôn được bảo vệ.
  - UE không nhận Accept bản rõ (bỏ, WARNING).

- **Bẫy dữ liệu và lỗi.**
  - **T3512 (đã chốt, lệch TASKS).**
    - TS 24.501 §5.5.1.2.4: AMF **phải** đưa IE T3512 value khi đăng ký qua truy nhập 3GPP. Vì vậy không thể bỏ IE để UE tự dùng mặc định.
    - IE là GPRS timer 3: 5 bit giá trị, đơn vị 2 s / 30 s / 1 phút / 10 phút / 1 giờ / 10 giờ / 320 giờ (TS 24.008 §10.5.7.4a). **54 phút không biểu diễn được.**
    - Chọn **50 phút** (đơn vị 10 phút, giá trị 5). Lý do: giá trị biểu diễn được gần nhất không vượt 54 phút; mobile reachable timer của AMF = T3512 + 4 phút (§5.3.7) = 54 phút.
    - Test giải mã IE ra đúng 50 phút. Đề xuất sửa câu TASKS T2.5b thành "T3512 = 50 phút"; reviewer không tự sửa TASKS.
  - SRB2 BEARER = 1.
  - TAI list type 00 (danh sách TAC cùng PLMN).
  - "Thứ tự khớp TS 23.502 §4.2.2.2.2": test phải chốt đúng chuỗi tên bản tin trong trace, kể cả các bước SBI.

- **Cách test.**
  - Toàn trình Story 1 + 2: cell selection → RACH → RRCSetup → Registration → AKA → NAS SMC → ICS → AS SMC → Capability → Reconfiguration → ICS Response → Registration Complete.
  - Lần chạy thứ hai (cache nóng) < 3.0 s giờ thật (TASKS).
  - pcapng toàn trình: `_ws.malformed == 0`, `_ws.expert.severity >= warning == 0`, 0 gói rơi về `data` (PLAN §2.3).
  - Danh sách tên bản tin theo `seq` bằng danh sách kỳ vọng ghi trong test (chép từ §4.2.2.2.2, có số bước).

- **Xong là khi nào.** Test xanh (TASKS ghi 5). Dashboard T0.3b vẽ được toàn trình (mở thử, chụp ảnh vào REVIEW_REQUEST).

---

## T2.6 — Ca biên: 2 UE, thuê bao lạ, chạy lại sạch, NF tắt

- **Vấn đề.** TASKS T2.6.

- **File cần sửa.** `emu5g/udm/`, `emu5g/ausf/`, `emu5g/amf/`, `emu5g/common/sbi.py`, `emu5g/scenarios/`, `tests/test_t2_6_edge_cases.py`.

- **Cách code.**
  1. **2 UE đồng thời.** UE#1 (`127.0.0.11`) và UE#2 (`127.0.0.12`) chạy song song. Mọi ID cấp qua `IdAllocator` riêng từng NF. Ngữ cảnh tách theo khóa đúng ở từng NF: gNB theo C-RNTI/RAN-UE-NGAP-ID; AMF theo AMF-UE-NGAP-ID; AUSF theo authCtxId; UDM theo SUPI.
  2. **Thuê bao lạ.**
     - UDM trả **404** với `ProblemDetails` {`status: 404`, `cause: "USER_NOT_FOUND"`} (TS 29.503 bảng lỗi của generate-auth-data).
     - AUSF chuyển lỗi về AMF (404, cùng cause).
     - AMF gửi **Registration Reject** cause **#3 Illegal UE** (theo TASKS; TS 24.501 §5.5.1.2.5) ≤ 5 s giờ ảo. Reject trước bảo mật nên là bản rõ, và **không** chứa định danh nào ngoài những gì UE đã gửi.
  3. **Chạy lại sạch.**
     - Mọi NF có `reset()` hoặc được khởi lại tiến trình.
     - SQN của UDM và USIM về cùng giá trị ban đầu trong `subscribers.yaml` (không ghi đè file nguồn: dùng bản sao làm việc trong thư mục tạm của lần chạy).
     - Socket đóng hết. Bật `SO_REUSEADDR` có kiểm soát; Windows: không dùng `SO_REUSEADDR` cho socket nghe trùng IP:port, mà chờ đóng thật, hoặc cổng nguồn tạm.
  4. **NF tắt đột ngột** (đã chốt):
     - Client SBI của AMF có timeout giờ ảo 5 s. Hết hạn thì AMF thử AUSF/UDM dự phòng nếu config có (TS 23.501 §6.3: chọn NF thay thế).
     - Không còn NF nào thì AMF gửi **Registration Reject cause #111 "Protocol error, unspecified"**. Bảng 5GMM cause (TS 24.501 §9.11.3.2) **không có** cause "network failure" (reviewer đã kiểm); #111 là cause chung cho lỗi không thuộc nhóm nào khác.
     - Không dùng #22 Congestion: cause này dành cho quá tải và đi kèm T3346.
     - Không treo, không deadlock.

- **Bẫy bảo mật.** Reject không lộ SUPI khi UE gửi SUCI. Log lỗi của UDM không in SUPI đầy đủ ở mức INFO (che 6 chữ số cuối).

- **Bẫy dữ liệu và lỗi.**
  - Race giữa 2 UE: test phải chạy ≥ 20 lần cặp đăng ký song song không trùng ID.
  - Windows lỗi 10048 khi khởi lại nhanh: test 5 lần liên tiếp.
  - Timeout giờ ảo cần đồng hồ chạy: AUSF chết thì SimClock vẫn phải tick (Collector là clock master, PLAN §8).

- **Cách test.** 6 test theo TASKS, thêm:
  - 2 UE × 20 lần, các tập ID rời nhau;
  - UE lạ → 404 → Reject #3 trong ≤ 5000 ms giờ ảo;
  - chạy lại 5/5 không lỗi 10048, không có Synch failure;
  - kill AUSF giữa chừng → AMF có kết quả trong ≤ 5 s giờ ảo, tiến trình AMF còn trả lời bản tin khác.

- **Xong là khi nào.** Test xanh (TASKS ghi 6). Không rò socket (đếm `psutil` hoặc `netstat` trước và sau nếu có).

---

## T3.1 — N4 PFCP: Association, Session Establishment

- **Vấn đề.** TASKS T3.1; TS 29.244 §6.2.6 (association), §7.4.4, §7.5.2, §7.5.3, §8 (IE).

- **File cần sửa.** Mới: `emu5g/pfcp/codec.py` (bọc `pycrate_mobile.TS29244_PFCP`), `emu5g/smf/n4.py`, `emu5g/upf/` (`__main__.py`, `n4.py`, `rules.py`), `tests/test_t3_1_pfcp_session.py`.

- **Cách code.**
  1. **UDP 8805:** SMF bind `127.0.0.4:8805`, UPF bind `127.0.0.7:8805`.
     - Header (§7.2.2): version 1, S flag (0 cho node message, 1 cho session message), message type, length, SEID (nếu S = 1), sequence number 3 byte.
     - Loại bản tin: Heartbeat 1/2, Association Setup 5/6, Session Establishment 50/51 (lấy từ pycrate, không gõ).
  2. **Association Setup Request** (SMF → UPF; §7.4.4.1): `Node ID` (IPv4 SMF) và `Recovery Time Stamp` (NTP 32 bit, M).
     **Response:** `Node ID`, `Cause` (1 Request accepted), `Recovery Time Stamp`, `UP Function Features` (C).
  3. **Session Establishment Request** (§7.5.2.1): `Node ID`, `CP F-SEID` (SEID 64 bit SMF cấp, IPv4 SMF).
     - 2 **Create PDR** (§7.5.2.2):
       - UL: PDR ID 1, Precedence, PDI {Source Interface Access, Local F-TEID (TEID UPF cấp, hoặc CH flag để UPF cấp), Network Instance "internet", UE IP Address}, Outer Header Removal GTP-U/UDP/IPv4, FAR ID 1, QER ID 1.
       - DL: PDR ID 2, PDI {Source Interface Core, UE IP Address (S/D = destination)}, FAR ID 2, QER ID 1.
     - 2 **Create FAR** (§7.5.2.3):
       - UL: Apply Action FORW, Forwarding Parameters {Destination Interface Core}.
       - DL: Apply Action **BUFF** khi chưa biết TEID gNB (cập nhật ở T3.2a).
     - 1 **Create QER** (§7.5.2.5): QER ID 1, Gate Status UL/DL OPEN, MBR, QFI 1.
     - **Response** (§7.5.3.1): `Node ID`, `Cause`, `UP F-SEID`, `Created PDR` (kèm Local F-TEID UPF cấp nếu CH).
  4. **Retransmission:** SMF chờ response T1 (giờ ảo, ví dụ 3 s), gửi lại N1 lần (3), cùng sequence number (§6.4). UPF nhận trùng sequence number thì trả lại response cũ, không tạo phiên mới.
  5. UPF lưu phiên theo UP SEID; quy tắc lưu trong `rules.py` để T3.3 dùng.
  6. T3.1 chạy SMF với tham số giả cho UE IP (`10.45.0.2`), không cần AMF. T3.2a nối vào.

- **Bẫy bảo mật.**
  - UPF chỉ nhận PFCP từ Node ID đã association.
  - Session message có SEID lạ thì trả Cause "Session context not found".
  - Giới hạn số PDR mỗi phiên.
  - UDP: kiểm độ dài header bằng độ dài thực tế nhận.

- **Bẫy dữ liệu và lỗi.**
  - SEID trong header của Session Establishment **Request** là **0** (chưa biết SEID của UPF; §7.2.2.4.2); Response mang CP SEID.
  - Sequence number 3 byte.
  - Recovery Time Stamp là giây từ 1900 (NTP), không phải Unix epoch.
  - Grouped IE (Create PDR) chứa IE con.
  - Precedence: số nhỏ ưu tiên cao.

- **Cách test.**
  - Đơn vị: bản tin do dự án sinh giải mã bằng pycrate và tshark (`pfcp.msg_type == 50`), đủ IE.
  - Tích hợp: SMF và UPF thật → Association → Session Establishment → UPF có 2 PDR, 2 FAR, 1 QER, SEID khớp.
  - Mất response (UPF bỏ 1 bản đầu) → SMF gửi lại, UPF không tạo 2 phiên.
  - tshark: `pfcp` trên UDP 8805, 0 malformed, 0 warning.

- **Xong là khi nào.** Test xanh (TASKS ghi 4).

---

## T3.2a — PDU Session Establishment và DRB1

- **Vấn đề.** TASKS T3.2a; TS 23.502 §4.3.2.2.1 (luồng, 23 bước), TS 24.501 §6.4.1, §8.3.1–8.3.2, TS 29.502 (Nsmf_PDUSession), TS 29.518 (Namf_Communication), TS 29.512 (Npcf_SMPolicyControl), TS 38.413 §8.2.1, TS 38.331 §5.3.5, TS 37.324 (SDAP).

- **File cần sửa.** Mới: `emu5g/smf/` (`__main__.py`, `sbi.py`, `ip_pool.py`, `session.py`), `emu5g/pcf/`, `emu5g/nas/fgsm.py`, `emu5g/amf/pdu.py`, `emu5g/gnb/pdu.py`, `emu5g/ue/pdu.py`, `tests/test_t3_2a_pdu_session_setup.py`.

- **Cách code.**
  1. **UE gửi PDU Session Establishment Request** (5GSM, EPD 0x2E; §8.3.1): PDU session ID 1, PTI 1, `Integrity protection maximum data rate` (M), `PDU session type` IPv4, `SSC mode` 1.
     Đóng trong **UL NAS Transport** (§8.2.10): Payload container type N1 SM information, `PDU session ID` (C, phải có khi payload là N1 SM), `Request type` initial request, `S-NSSAI` SST 1, `DNN` "internet".
  2. **AMF chọn SMF** (cấu hình) và gọi `POST http://127.0.0.4/nsmf-pdusession/v1/sm-contexts`. Thân là **multipart/related**:
     - phần JSON `SmContextCreateData` {`supi`, `pduSessionId`, `dnn`, `sNssai`, `servingNfId`, `n1SmMsg`: {`contentId`: "n1msg"}, `anType` "3GPP_ACCESS", …};
     - phần nhị phân `Content-ID: n1msg`, `Content-Type: application/vnd.3gpp.5gnas`.
     
     SMF trả **201** với `Location`.
  3. **SMF:**
     - Cấp IP từ `ip_pool` (10.45.0.0/16, UE đầu là 10.45.0.2), chọn UPF, chạy PFCP Session Establishment (T3.1).
     - Gọi **PCF** `POST /npcf-smpolicycontrol/v1/sm-policies` (`SmPolicyContextData`) và nhận `SmPolicyDecision` (5QI 9, AMBR).
  4. **SMF gọi AMF** `POST /namf-comm/v1/ue-contexts/{supi}/n1-n2-messages` (multipart):
     - phần JSON `N1N2MessageTransferReqData` {`n1MessageContainer`, `n2InfoContainer` {`n2InformationClass` "SM", `smInfo` {`pduSessionId`, `n2InfoContent` {`ngapIeType` "PDU_RES_SETUP_REQ", `ngapData`: {`contentId`: "n2msg"}}}}};
     - phần N1 là **PDU Session Establishment Accept**;
     - phần N2 (`application/vnd.3gpp.ngap`) là **PDUSessionResourceSetupRequestTransfer** (APER, TS 38.413 §9.3.4.1) gồm: `PDUSessionAggregateMaximumBitRate`, `UL-NGU-UP-TNLInformation` {IP UPF 127.0.0.7, TEID UL}, `PDUSessionType` ipv4, `QosFlowSetupRequestList` [{QFI 1, 5QI 9, ARP}].
  5. **PDU Session Establishment Accept** (§8.3.2):
     - `Selected PDU session type` IPv4, `Selected SSC mode` 1;
     - `Authorized QoS rules` (§9.11.4.13): một rule mặc định, QFI 1, packet filter "match-all";
     - `Session-AMBR` (M);
     - `PDU address` (IEI 0x29, IPv4 10.45.0.2), `S-NSSAI`, `DNN`.
  6. **AMF gửi NGAP PDUSessionResourceSetupRequest** (§9.2.1.1): `PDUSessionResourceSetupListSUReq` [{`PDU Session ID`, `PDU Session NAS-PDU` (Accept, đã bảo vệ NAS trong DL NAS Transport), `S-NSSAI`, `PDUSessionResourceSetupRequestTransfer`}].
  7. **gNB gửi RRCReconfiguration:**
     - `radioBearerConfig.drb-ToAddModList` [{`drb-Identity` 1, `cnAssociation.sdap-Config` {`pdu-Session` 1, `sdap-HeaderDL` absent, `sdap-HeaderUL` present, `defaultDRB` true, `mappedQoS-FlowsToAdd` [1]}, `pdcp-Config` (DRB: SN 18 bit hoặc 12, `discardTimer`)}];
     - `masterCellGroup` có RLC bearer cho DRB (logicalChannelIdentity 4);
     - `dedicatedNAS-MessageList` [Accept].
     
     UE tạo PDCP DRB, BEARER = drb-Identity − 1 (TS 38.323 §5.9 / TS 33.501 §D), khóa K_UPenc (và K_UPint nếu policy bật), rồi gửi RRCReconfigurationComplete.
  8. **gNB gửi PDUSessionResourceSetupResponse** với `PDUSessionResourceSetupResponseTransfer` {`dLQosFlowPerTNLInformation` {IP 127.0.0.2, TEID DL gNB cấp}, `associatedQosFlowList` [1]}.
  9. **AMF gọi SMF** `POST /sm-contexts/{ref}/modify` (`SmContextUpdateData`, multipart N2). SMF gửi **PFCP Session Modification** Update FAR DL: FORW, Outer Header Creation {GTP-U/UDP/IPv4, TEID DL, 127.0.0.2}.

- **Bẫy bảo mật.**
  - IP pool không cấp trùng; hết IP thì PDU Session Establishment Reject cause #26 "insufficient resources".
  - SMF kiểm `pduSessionId` 1..15 và DNN/S-NSSAI có trong config; không có thì Reject (#27 missing or unknown DNN).
  - Multipart: giới hạn số phần và kích thước mỗi phần; `Content-ID` không khớp thì 400.

- **Bẫy dữ liệu và lỗi.**
  - N1/N2 nhị phân **không** base64 trong JSON mà là phần multipart riêng (TS 29.500 §6.1 / TS 29.502 §6.1.2.2); Wireshark mổ `mime_multipart`.
  - QoS rule encoding (§9.11.4.13) có độ dài 2 byte, packet filter list với "match-all" component type 0x01; kiểm bằng tshark.
  - Session-AMBR đơn vị theo §9.11.4.14.
  - TEID 32 bit khác 0.
  - PDU session ID trong UL NAS Transport và trong 5GSM phải khớp.

- **Cách test.**
  - Tích hợp toàn trình sau T2.5b: UE nhận `10.45.0.2`.
  - Trace có đúng chuỗi bước §4.3.2.2.1 (chốt danh sách tên).
  - tshark: `nas-5gs.sm.message_type == 0xc2`, `nas-5gs.sm.pdu_addr_inf_ipv4 == 10.45.0.2`, `ngap` PDUSessionResourceSetup, `nr-rrc.sdap_Config_element`, PFCP Modification có Outer Header Creation TEID bằng TEID DL của gNB. Tất cả 0 malformed.
  - Ca biên: DNN lạ → Reject #27; pool hết → #26.

- **Xong là khi nào.** Test xanh (TASKS ghi 5). gNB và UPF có cặp TEID hai chiều để T3.3 dùng.

---

## T3.2b — PDU Session Modification và Release

- **Vấn đề.** TASKS T3.2b; TS 23.502 §4.3.3.2 (modification do mạng hoặc UE khởi xướng), §4.3.4.2 (UE requested release); TS 24.501 §6.3.2, §6.4.3, §8.3.7–8.3.15.

- **File cần sửa.** `emu5g/smf/`, `emu5g/upf/`, `emu5g/amf/pdu.py`, `emu5g/gnb/pdu.py`, `emu5g/ue/pdu.py`, `tests/test_t3_2b_pdu_session_release.py`.

- **Cách code.**
  1. **Modification (SMF khởi xướng):**
     - SMF đổi QoS (ví dụ Session-AMBR).
     - Gửi N1N2MessageTransfer gồm N1 **PDU Session Modification Command** (§8.3.9) và N2 `PDUSessionResourceModifyRequestTransfer`.
     - AMF gửi NGAP **PDUSessionResourceModifyRequest**. gNB gửi RRCReconfiguration (nếu đổi DRB) kèm NAS.
     - UE trả **PDU Session Modification Complete** (§8.3.10). gNB trả `PDUSessionResourceModifyResponse`. SMF cập nhật QER trên UPF (PFCP Modification).
     - Chạy **T3591** ở SMF.
  2. **Release (UE khởi xướng):**
     1. UE gửi **PDU Session Release Request** (§8.3.12).
     2. AMF chuyển `SmContextUpdateData` (release).
     3. SMF gửi **PFCP Session Deletion Request/Response** (§7.5.6/7.5.7), UPF xóa phiên và trả TEID.
     4. SMF gửi N1N2: N1 **PDU Session Release Command** (§8.3.14, cause #36 regular deactivation) và N2 `PDUSessionResourceReleaseCommandTransfer`.
     5. AMF gửi NGAP **PDUSessionResourceReleaseCommand**; gNB gửi RRCReconfiguration với `drb-ToReleaseList` [1] kèm NAS; UE xóa PDCP DRB và SDAP.
     6. gNB gửi **PDUSessionResourceReleaseResponse** (kèm Transfer).
     7. UE gửi **PDU Session Release Complete** (§8.3.15).
     8. SMF giải phóng IP về pool và xóa ngữ cảnh.
     
     Chạy **T3592** ở SMF (TS 24.501 §10.3).
  3. Ghi rõ trong REVIEW_REQUEST thứ tự thực hiện (Deletion PFCP trước hay sau N2 Release).

- **Bẫy bảo mật.**
  - Release từ UE cho PDU session ID không tồn tại → 5GSM cause #43 "invalid PDU session identity".
  - SMF không xóa phiên của UE khác: kiểm SUPI khớp `smContextRef`.

- **Bẫy dữ liệu và lỗi.**
  - TEID và SEID phải bị xóa ở cả gNB và UPF; IP phải về pool (test cấp lại được đúng IP).
  - Bản tin NAS trễ sau khi xóa → bỏ, WARNING.
  - T3592 hết hạn → gửi lại Release Command (tối đa 4 lần).

- **Cách test.**
  - Modification: UE nhận AMBR mới; UPF QER đổi MBR.
  - Release: sau toàn chuỗi, `upf.sessions == {}`, `gnb.tunnels == {}`, IP 10.45.0.2 cấp lại được cho phiên mới.
  - Trace đúng thứ tự §4.3.4.2.
  - tshark 0 malformed. Ca biên PDU session ID sai → #43.

- **Xong là khi nào.** Test xanh (TASKS ghi 4).

---

## T3.3 — GTP-U N3 ping

- **Vấn đề.** TASKS T3.3; TS 29.281 (GTP-U), TS 38.415 §5.5.2 (PDU Session Container), RFC 791/792 (IPv4/ICMP).

- **File cần sửa.** Mới: `emu5g/gtpu/codec.py`, `emu5g/gnb/n3.py`, `emu5g/upf/n3.py`, `emu5g/ue/ip.py` (giả lập tầng IP tối thiểu), `tests/test_t3_3_gtpu_ping.py`.

- **Cách code.**
  1. **UE** dựng IPv4 + ICMP Echo Request: src 10.45.0.2, dst 8.8.8.8; checksum IPv4 và ICMP tính thật; id/seq từ test.
     Đi qua SDAP (header UL có QFI 1, vì `sdap-HeaderUL` present) → PDCP DRB1 (NEA2 với K_UPenc nếu bật) → Air → gNB.
  2. **gNB** gỡ PDCP và SDAP, đóng **GTP-U**:
     - header 8 byte: version 1, PT 1, E = 1, S = 0, PN = 0, message type 255 (G-PDU), length, TEID = TEID UL của UPF;
     - 4 byte tùy chọn: seq 0, N-PDU 0, next extension header type **0x85**;
     - extension PDU Session Container: length 1 (đơn vị 4 byte), PDU type **1** (UL PDU SESSION INFORMATION), QFI 1, next extension 0.
     
     Gửi UDP từ `127.0.0.2:2152` tới `127.0.0.7:2152`.
  3. **UPF** khớp PDR UL theo TEID, gỡ GTP-U (Outer Header Removal), "gửi ra N6".
     Trong emulator, UPF tự trả **ICMP Echo Reply** thay cho 8.8.8.8: đảo src/dst, type 0, checksum tính lại.
     Khớp PDR DL theo UE IP, áp FAR DL: Outer Header Creation TEID DL của gNB, extension PDU type **0** (DL PDU SESSION INFORMATION), QFI 1. Gửi về `127.0.0.2:2152`.
  4. **gNB** khớp TEID DL → DRB1 → SDAP (DL không header) → PDCP → UE. UE kiểm Reply (id/seq khớp).
  5. **Echo Request/Response của GTP-U** (type 1/2) cho path management: tùy chọn.

- **Bẫy bảo mật.**
  - UPF chỉ chấp nhận G-PDU với TEID có trong PDR; TEID lạ → bỏ (có thể gửi Error Indication type 26).
  - Không "định tuyến" ra Internet thật: không bao giờ mở raw socket.
  - Giới hạn kích thước gói ≤ MTU cấu hình (ví dụ 1400).

- **Bẫy dữ liệu và lỗi.**
  - Trường `length` của GTP-U không tính 8 byte header bắt buộc nhưng **có** tính 4 byte tùy chọn và extension.
  - Extension length tính theo đơn vị 4 byte, kể cả byte length và next-type.
  - PDU type: UL = 1, DL = 0 (TS 38.415 §5.5.2.1/5.5.2.2). Đảo ngược là lỗi Wireshark sẽ hiện sai tên.
  - Checksum ICMP tính trên toàn bộ ICMP gồm payload.
  - Byte order network.

- **Cách test.**
  - tshark: `gtp` trên UDP 2152, `gtp.ext_hdr.pdu_ses_cont.qos_flow_id == 1`, `gtp.ext_hdr.pdu_ses_cont.pdu_type` 1 cho UL và 0 cho DL; `icmp.type` 8 rồi 0; `icmp.checksum.status == 1` (good); 0 malformed.
  - Đơn vị: GTP-U của dự án bằng byte dựng tay theo §5.1 trong test.
  - TEID sai → UPF bỏ. 10 ping liên tiếp → 10 reply đúng seq.

- **Xong là khi nào.** Test xanh (TASKS ghi 3). Ping hiện trên dashboard.

---

## T4.1 — Về CM-IDLE và RRC_INACTIVE, Resume

- **Vấn đề.** TASKS T4.1; TS 23.502 §4.2.6 (AN release), TS 38.413 §8.3.2–8.3.3, TS 38.331 §5.3.8 (RRCRelease), §5.3.13 (Resume), TS 33.501 §6.8.2 (bảo mật khi Resume), A.11/A.12 (K_NG-RAN*).

- **File cần sửa.** `emu5g/gnb/` (inactivity timer, ngữ cảnh UE inactive), `emu5g/amf/`, `emu5g/smf/`, `emu5g/upf/`, `emu5g/ue/rrc_conn.py`, `emu5g/rrc/nr_rrc_dcch.py`, `tests/test_t4_1_idle_inactive.py`.

- **Cách code.**
  1. **Về CM-IDLE** (§4.2.6):
     1. gNB chạy inactivity timer theo giờ ảo, cấu hình, ví dụ 10 s không có gói DRB; hết thì gửi **UEContextReleaseRequest** (cause `radioNetwork user-inactivity`, kèm `PDUSessionResourceListCxtRelReq`).
     2. AMF gửi **UEContextReleaseCommand** (`UE-NGAP-IDs` pair, Cause).
     3. gNB gửi RRC **RRCRelease** (DL-DCCH, không suspendConfig) rồi xóa ngữ cảnh UE, PDCP, TEID DL.
     4. gNB gửi **UEContextReleaseComplete** (`PDUSessionResourceListCxtRelCpl`).
     5. AMF gọi SMF `UpdateSMContext` {`upCnxState`: "DEACTIVATED"}; SMF gửi PFCP Modification: FAR DL Apply Action **BUFF + NOCP** (đệm và báo CP; dùng ở T4.2), bỏ Outer Header Creation.
     6. UE về `RRC_IDLE` / `CM-IDLE`, vẫn `5GMM-REGISTERED`, và chọn lại cell theo T0.6/T0.7.
  2. **Về RRC_INACTIVE** (gNB quyết định, không có UEContextRelease trên N2):
     - gNB gửi **RRCRelease** có `suspendConfig` {`fullI-RNTI` 40 bit, `shortI-RNTI` 24 bit, `ran-PagingCycle`, `ran-NotificationAreaInfo` (cellList), `t380`, `nextHopChainingCount`}.
     - gNB giữ ngữ cảnh UE (khóa, PDCP state, TEID); N2 và N3 giữ nguyên (CM-CONNECTED với RRC_INACTIVE).
     - UE lưu UE Inactive AS Context và tạm dừng SRB/DRB.
  3. **Resume:**
     - UE gửi **RRCResumeRequest** (CCCH) gồm `resumeIdentity` = shortI-RNTI, `resumeMAC-I` 16 bit, `resumeCause`.
     - **resumeMAC-I** (TS 38.331 §5.3.13.3): 16 bit thấp của MAC-I tính trên `VarResumeMAC-Input` {sourcePhysCellId, targetCellIdentity, source-c-RNTI} bằng K_RRCint cũ, với COUNT, BEARER, DIRECTION đặt **toàn bit 1**.
     - gNB kiểm resumeMAC-I, tính K_gNB* = KDF(K_gNB, 0x70, PCI, ARFCN-DL) (A.11, cùng cell, dẫn xuất ngang) cùng khóa RRC mới, rồi gửi **RRCResume** (DCCH, đã bảo vệ bằng khóa mới).
     - UE trả **RRCResumeComplete**. SRB/DRB hoạt động lại không cần đăng ký lại.
  4. **RNA update:** UE ra khỏi RNA hoặc t380 hết hạn thì gửi RRCResumeRequest với cause `rna-Update`; gNB trả RRCRelease với suspendConfig mới.

- **Bẫy bảo mật.**
  - resumeMAC-I sai → gNB trả RRCSetup (rơi về thiết lập mới) hoặc RRCReject, không resume.
  - fullI-RNTI/shortI-RNTI ngẫu nhiên, không trùng.
  - Sau resume phải đổi khóa (K_gNB*), không dùng lại K_gNB cũ cho bản tin mới.

- **Bẫy dữ liệu và lỗi.**
  - **Đã chốt theo chuẩn (lệch TASKS).** TASKS gộp INACTIVE vào chuỗi UEContextReleaseRequest/Command. Theo chuẩn, RRC_INACTIVE là "CM-CONNECTED with RRC_INACTIVE" (TS 23.501 §5.3.3.2.5): **không** gửi UEContextReleaseRequest/Command, N2 và N3 giữ nguyên, AMF không biết UE đã inactive (trừ khi AMF yêu cầu `RRCInactiveTransitionReport`).
    - gNB chỉ được đưa UE vào INACTIVE khi InitialContextSetupRequest có `CoreNetworkAssistanceInformationForInactive` (xem T2.4).
    - Dữ liệu DL tới khi UE inactive thì gNB phát **RAN paging** (RRC Paging với `fullI-RNTI`), không qua AMF.
    - Hai kịch bản trong test: IDLE (có N2 release) và INACTIVE (không có).
  - `nextHopChainingCount` (NCC) phải khớp NH/NCC mà gNB dùng khi dẫn xuất; trong một cell không đổi AMF, dùng dẫn xuất ngang từ K_gNB hiện tại (A.11) và ghi rõ.
  - PDCP COUNT sau resume: TS 38.323 §5.1.2 (re-establishment) đặt lại COUNT cho SRB; kiểm và ghi rõ.
  - ARFCN-DL lấy từ `nr_arfcn` trong config cell.

- **Cách test.**
  - IDLE: không có gói 10 s giờ ảo → đủ 4 bản tin NGAP/RRC đúng thứ tự; gNB không còn ngữ cảnh; UPF FAR DL là BUFF.
  - INACTIVE: RRCRelease có suspendConfig → resume → RRCResumeComplete; ping (T3.3) chạy lại được mà trace không có Registration hay PDU Session Establishment mới.
  - resumeMAC-I sai 1 bit → không resume.
  - tshark: `nr-rrc.rrcRelease_element`, `nr-rrc.suspendConfig_element`, `nr-rrc.rrcResumeRequest_element`, 0 malformed.

- **Xong là khi nào.** Test xanh (TASKS ghi 5). Máy trạng thái UE và gNB có test cho mọi cạnh (CONNECTED↔IDLE, CONNECTED↔INACTIVE, INACTIVE→IDLE khi resume thất bại).

---

## T4.2 — Paging và Service Request

- **Vấn đề.** TASKS T4.2; TS 23.502 §4.2.3.3 (network triggered Service Request), TS 29.244 §7.5.8 (Session Report), TS 38.413 §8.5.1 (Paging), TS 38.331 §5.3.2 (RRC Paging), TS 38.304 §7.1 (PF/PO), TS 24.501 §5.6.1, §8.2.16.

- **File cần sửa.** `emu5g/upf/` (đệm gói, báo cáo), `emu5g/smf/`, `emu5g/amf/` (paging, service request), `emu5g/gnb/` (PCCH), `emu5g/ue/` (theo dõi PO, service request), `emu5g/rrc/` (PCCH codec), `tests/test_t4_2_paging_service_request.py`.

- **Cách code.**
  1. **UPF** nhận gói DL cho UE có FAR BUFF+NOCP (từ T4.1): đệm (giới hạn, ví dụ 10 gói) và gửi **PFCP Session Report Request** (§7.5.8.1): Report Type DLDR, Downlink Data Report {PDR ID}. SMF trả Session Report Response.
  2. **SMF** gọi `N1N2MessageTransfer` (chỉ N2 SM info `PDU_RES_SETUP_REQ`). AMF đang CM-IDLE thì trả **202 Accepted** và bắt đầu paging (TS 29.518).
  3. **AMF gửi NGAP Paging** (§9.2.4.1): `UEPagingIdentity` = FiveG-S-TMSI {AMF Set ID, AMF Pointer, 5G-TMSI}, `TAIListForPaging`, `PagingDRX` (O). Chạy timer paging (T3513, giờ ảo).
  4. **gNB tính Paging Frame/Occasion** (TS 38.304 §7.1):
     - UE_ID = 5G-S-TMSI mod 1024;
     - T = min(DRX của UE, DRX mặc định của SIB1 `pcch-Config.defaultPagingCycle`);
     - PF: (SFN + PF_offset) mod T = (T div N)·(UE_ID mod N);
     - i_s = floor(UE_ID / N) mod Ns.
     
     Phát RRC **Paging** trên PCCH (channel `nr-rrc.pcch`) ở đúng PF theo SFN của T0.6: `pagingRecordList` [{`ue-Identity` `ng-5G-S-TMSI` 48 bit}].
  5. **UE ở IDLE** chỉ "nghe" PCCH ở PF/PO của mình (bản tin ngoài PO thì bỏ, mô phỏng DRX). Thấy đúng 5G-S-TMSI thì:
     - RACH (T1.1) với `establishmentCause` **mt-Access**, `ue-Identity` = `ng-5G-S-TMSI-Part1` (39 bit thấp) trong RRCSetupRequest;
     - RRCSetupComplete có `ng-5G-S-TMSI-Value` part2;
     - `dedicatedNAS-Message` = **Service Request** (§8.2.16).
  6. **Service Request:** `ngKSI`, `Service type` = **mobile terminated services** (§9.11.3.50), `5G-S-TMSI` (5GS mobile identity type 5G-S-TMSI), `Uplink data status` (O). Là bản tin NAS đầu tiên nhưng UE có ngữ cảnh bảo mật, nên **được bảo vệ toàn vẹn** (header type 1, TS 24.501 §4.4.6).
  7. **AMF:**
     - kiểm MAC NAS, dừng paging timer;
     - gửi **InitialContextSetupRequest** có `PDUSessionResourceSetupListCxtReq` (N2 SM info từ SMF) và K_gNB mới tính từ UL NAS COUNT của Service Request;
     - gửi **Service Accept** (§8.2.17) trong NAS-PDU.
  8. **gNB** chạy AS SMC (T2.4), RRCReconfiguration thiết lập DRB1, rồi ICS Response có TEID DL mới. AMF gọi SMF UpdateSMContext; SMF gửi PFCP Modification: FAR DL FORW + Outer Header Creation. **UPF xả đệm** theo đúng thứ tự gói.
  9. UE nhận gói DL đã đệm (ping từ UPF tới UE, hoặc Echo Reply bị đệm).

- **Bẫy bảo mật.**
  - Paging chỉ mang 5G-S-TMSI, không bao giờ SUPI/SUCI (TS 33.501 §6.12).
  - Service Request MAC sai → AMF bỏ, hoặc Service Reject #9 "UE identity cannot be derived by the network". Không thiết lập DRB.
  - UPF giới hạn đệm, quá thì bỏ gói cũ nhất và đếm.

- **Bẫy dữ liệu và lỗi.**
  - 5G-S-TMSI = AMF Set ID (10 bit) ‖ AMF Pointer (6 bit) ‖ 5G-TMSI (32 bit) = 48 bit (TS 23.003 §2.11). Part1 trong RRCSetupRequest là 39 bit **thấp** (TS 38.331 §5.3.3.3).
  - UE_ID cho PO tính mod 1024 từ 5G-S-TMSI.
  - PF tính trên SFN đầy đủ 10 bit (T0.6, P81: SFN lấy theo thời điểm nhận).
  - Service type nằm ở nửa byte cao, ngKSI ở nửa byte thấp (kiểm thứ tự bằng tshark).
  - Xả đệm sau khi FAR chuyển FORW, đúng thứ tự.

- **Cách test.**
  - Toàn trình: UE IDLE (T4.1) → UPF nhận ping DL → Session Report → Paging NGAP → RRC Paging ở đúng PF (so với công thức tính độc lập trong test) → RACH mt-Access → Service Request → ICS → DRB → gói đệm tới UE.
  - tshark: `nr-rrc.pcch`, `nr-rrc.ng_5G_S_TMSI` đúng giá trị; `nas-5gs.mm.serv_type == 2` (mobile terminated services); `pfcp.report_type.dldr == 1`; 0 malformed.
  - Ca biên: UE không trả lời → T3513 hết hạn → AMF báo SMF thất bại; đệm đầy → đếm gói bỏ.
  - UE#2 cùng cell không phản ứng với Paging của UE#1.

- **Xong là khi nào.** Test xanh (TASKS ghi 4). Ping DL sau Paging tới UE thành công.

---

## Phụ lục A — Các chỗ TASKS lệch chuẩn: phương án đã chốt theo chuẩn

Reviewer chốt theo chuẩn 3GPP (đã mở iTecSpec hoặc ASN.1 pycrate ở chỗ ghi "đã kiểm"). Antigravity làm theo cột "Chốt". Các dòng có ghi "đề xuất sửa TASKS" cần người dùng sửa TASKS, hoặc nhờ Antigravity sửa bằng một commit `docs(tasks)` riêng.

| Task | TASKS ghi | Chuẩn nói | Chốt |
|---|---|---|---|
| T1.2 | RRCSetupComplete có `registeredAMF: GUAMI` | TS 38.331 §5.3.3.4: chỉ khi tầng trên cung cấp (UE đã có 5G-GUTI) | Lần đầu **không** có; từ lần đăng ký thứ hai mới có. Đề xuất sửa TASKS |
| T2.2b | MAC failure → AMF gửi Authentication Reject | TS 24.501 §5.4.1.3.7 (đã kiểm): định danh bằng 5G-GUTI thì có thể Identification trước; ánh xạ đúng thì Reject, sai thì xác thực lại | SUCI → Reject ngay (đúng TASKS); 5G-GUTI → Identity Request rồi mới quyết |
| T2.3 | Sửa 1 bit SMC → Security Mode Reject | TS 33.501 §6.7.2 (đã kiểm): UE "shall reply with a NAS Security Mode Reject"; không bảo vệ nếu chưa có ngữ cảnh cũ | Reject cause #24, **không bảo vệ** ở lần đăng ký đầu (đúng TASKS) |
| T2.4/T2.5b | Accept đi trong RRCReconfiguration | TS 23.502 §4.2.2.2.2 bước 21; TS 38.413 §8.3.1.2: Accept nằm trong NAS-PDU của InitialContextSetupRequest, gNB chuyển cho UE | Accept trong **ICS NAS-PDU**; gNB chuyển bằng `dedicatedNAS-MessageList` của RRCReconfiguration sau AS SMC; ICS Response sau RRCReconfigurationComplete |
| T2.5a | Băng b1, b3, b8, b28 cùng năng lực NR | Băng LTE thuộc `UE-EUTRA-Capability` (rat-Type `eutra`); tổ hợp thuộc `UE-MRDC-Capability` | Enquiry `nr` + `eutra-nr` + `eutra`; băng LTE trong `UE-EUTRA-Capability` |
| T2.5a | (không ghi) nội dung `UERadioCapability` NGAP | TS 38.413 §9.3.1.74 (đã kiểm): bản tin `UERadioAccessCapabilityInformation` của TS 38.331 | `UERadioAccessCapabilityInformation` chứa `UE-CapabilityRAT-ContainerList` |
| T2.5b | T3512 = 54 phút | TS 24.501 §5.5.1.2.4 (đã kiểm): IE bắt buộc khi qua 3GPP access; GPRS timer 3 không biểu diễn được 54 phút | **50 phút** (10 phút × 5). Đề xuất sửa TASKS |
| T2.6 | NF tắt → "trả lỗi có kiểm soát" | TS 24.501 §9.11.3.2 (đã kiểm): không có cause "network failure"; #111 Protocol error, unspecified | Thử NF dự phòng, hết thì Registration Reject **#111** |
| T4.1 | INACTIVE trong chuỗi UEContextRelease | TS 23.501 §5.3.3.2.5: CM-CONNECTED with RRC_INACTIVE, giữ N2/N3; cần `CoreNetworkAssistanceInformationForInactive` | Hai kịch bản tách biệt; INACTIVE không có N2 release; DL tới thì RAN paging. Đề xuất sửa TASKS |

## Phụ lục B — Reviewer sẽ đo gì (để tự kiểm trước khi nộp)

- Mỗi bản tin: giải mã bằng tshark, 0 malformed, 0 expert warning, đúng `proto` theo PLAN §2.2.
- Mỗi phép tính mật mã: so với cài đặt độc lập (reviewer viết lại bằng `cryptography`/`hmac`), không tin hàm của dự án.
- Mỗi điều kiện "M"/"bắt buộc" trong hướng dẫn: một đột biến bỏ điều kiện đó phải làm test fail.
- Mỗi timer: chạy theo giờ ảo; đột biến đổi giá trị timer phải bị bắt.
- Mỗi dữ liệu từ ngoài: probe bơm giá trị ngoài miền, bản tin hỏng, bản tin phát lại.
- Hồ sơ: mọi khẳng định trong bảng giả định được đối chiếu với mã đang chạy.
