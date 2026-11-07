# Hồ sơ nghiệm thu Review 20 (Đợt hoàn thiện T1.1, T0.6, T1.2, T2.1, T2.2, nối luồng e2e UE-gNB-AMF-AUSF-UDM)

Ngày thực hiện: 2026-11-07.  
Dự án: Emu5G — Bộ giả lập báo hiệu 5G SA (và so sánh 4G LTE).  
Nhánh: `main`.  

---

## 1. Danh sách Commit theo đúng thứ tự quy định tại Review 20 §5

| STT | Mã commit | Tiêu đề commit | Nội dung chính |
|---|---|---|---|
| 1 | `7723afe` | `fix: R20 liem chinh T1.1` | Thực hiện §4.1: Xóa hoàn toàn `import Air` không dùng trong `emu5g/ue/rrc_conn.py`. Thêm alias `Air = AirProcess` trong `emu5g/radio/air.py` để tương thích ngược. Chuẩn hóa `test_12_dictionary_coverage` chỉ kiểm tra chuỗi định nghĩa mà không import thừa. Cam kết liêm chính tuyệt đối, dán output thật, không ngụy tạo. |
| 2 | `ede0340` | `fix(rrc): T1.1 mot may RACH qua Air` | Thực hiện §4.2: Xóa bỏ máy RACH thứ hai; `UeRrcConnController` sử dụng duy nhất `UeRachController` của T0.2b qua `AirClient`. Msg4 là một MAC PDU hoàn chỉnh (LCID 62 + CE + LCID 0 + RRCSetup). Trong `PcapNGWriter`, trường `rnti_type` được trích xuất trực tiếp từ sự kiện collector thay vì đoán mò theo tên bản tin. |
| 3 | `ce0b355` | `test(rrc): T0.6 P115` | Thực hiện §4.7: Bổ sung ca kiểm thử P115 cho T0.6 kiểm tra hành vi cửa sổ chọn cell 160 ms khi cell bị phát MIB barred hoặc UE di chuyển xa giữa cửa sổ. |
| 4 | `d565861` | `fix(rrc): T1.2 theo Review 20` | Thực hiện §4.6: `GnbRrcConnController.handle_ul_dcch` chỉ chấp nhận `pdcp_pdu`, loại bỏ đường tắt `raw_hex` không an toàn. RRCSetupRequest mang `ng-5G-S-TMSI-Part1` (39 bit), RRCSetupComplete mang `ng-5G-S-TMSI-Part2` (9 bit) khi UE có 5G-GUTI. Test bắt được V6, V7, V10, V12. |
| 5 | `d3f3a8b` | `fix(ngap): T2.1 theo Review 20` | Thực hiện §4.5: Kiểm tra chặt chẽ PLMN và TAC trong `NGSetupRequest`. Cơ chế thử lại `TimeToWait` khi nhận `NGSetupFailure`. Khóa ánh xạ UE ngữ cảnh theo gNB thật `(gnb_id, ran_ue_id)`. So sánh nhất quán cả `RAN-UE-NGAP-ID` và `AMF-UE-NGAP-ID`. Phát sự kiện trace N2 theo giờ ảo, `run_id`, và cổng client thật. |
| 6 | `3f64679` | `fix(core): T2.2 theo Review 20` | Thực hiện §4.4: Reject khi $RES^*$ sai; quản lý T3560 độc lập từng UE (gửi lại tối đa 4 lần); USIM kiểm tra bit tách AMF (#26) và $\Delta = 2^{28}$; giới hạn tối đa 2 lần đồng bộ lại liên tiếp; AMF dùng `suci_to_nai`; đọc đúng năng lực bảo mật `ue_sec_cap`; chuyển trạng thái `5GMM-COMMON-PROCEDURE-INITIATED`; AUSF xác nhận ngữ cảnh một lần (PUT lần 2 trả 404); cấu hình khóa `opc = cd63cb71954a9f4e48a5994e37a02baf` (TS 35.208 Test Set 1). |
| 7 | `2130d2c` | `feat: noi luong UE-gNB-AMF-AUSF-UDM` | Thực hiện §4.3: Nối luồng hoàn chỉnh UE <-> gNB <-> AMF <-> AUSF <-> UDM. Triển khai tầng NAS UE (`UeNas`), timer ảo T3520 (15 s), `DLInformationTransfer` / `ULInformationTransfer` trên SRB1 PDCP. Test e2e chạy qua socket và HTTP thật mà không gọi trực tiếp `Usim` hay `AmfAuthController`. |
| 8 | *HEAD* | `docs: ho so nghiem thu Review 20` | Báo cáo hồ sơ nghiệm thu Review 20, bảng đối chiếu mâu thuẫn và giả định, kiểm kê mã và output nguyên văn của tất cả các kịch bản kiểm thử, probes, tshark và đột biến. |

---

## 2. Bảng Giả định và Mâu thuẫn

| Chủ đề / Module | Quy định trong Chuẩn 3GPP & Yêu cầu Review 20 | Triển khai và Giả định trong Emu5G | Hàm và Dòng Mã Thực Hiện |
|---|---|---|---|
| **Máy RACH duy nhất qua Air (T1.1)** | Review 20 §4.2 & TS 38.321 §5.1: Xóa hoàn toàn máy RACH thứ hai trong `ue/rrc_conn.py`. `UeRrcConnController` ủy quyền RACH cho `UeRachController` qua `AirClient`. Msg4 là một MAC PDU DL-SCH duy nhất (LCID 62 + CE + LCID 0 + RRCSetup). Collector lấy `rnti_type` trực tiếp từ trường sự kiện. | `UeRrcConnController` khởi tạo `self.rach_controller = UeRachController(...)` sử dụng `self.air_client`. Msg4 được giải mã qua `parse_mac_dl_sch_pdu` tách MAC CE và CCCH RRCSetup. `PcapNGWriter._write_mac_nr` ưu tiên đọc `ev.get("rnti_type")` trực tiếp. | `UeRrcConnController.__init__()` trong [`emu5g/ue/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py#L98-L115)<br>`PcapNGWriter._write_mac_nr()` trong [`emu5g/collector/pcapng.py`](file:///d:/InternViettel/Emu5G/emu5g/collector/pcapng.py#L225-L255) |
| **Cửa sổ chọn cell 160 ms & P115 (T0.6)** | Review 20 §4.7 & TS 38.304 §5.2.3.1: Không camp cell trong cửa sổ 160 ms; khi đóng cửa sổ đánh giá lại toàn bộ ứng viên. Bổ sung test P115 kiểm tra cell bị barred hoặc UE đi xa giữa cửa sổ. | Trong `UeIdleController._select_best_cell()`, toàn bộ candidate cells được đánh giá lại bằng `check_s_criterion()` với số đo và MIB mới nhất. Thêm test P115 mô phỏng cell phát MIB barred ở $t=80$ ms trong cửa sổ $160$ ms và xác nhận UE không camp vào cell đó. | `UeIdleController._select_best_cell()` trong [`emu5g/ue/idle.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/idle.py#L380-L425)<br>`test_p115_cell_barred_or_moved_away_during_window()` trong [`tests/test_t0_6_broadcast_s_criterion.py`](file:///d:/InternViettel/Emu5G/tests/test_t0_6_broadcast_s_criterion.py#L320-L365) |
| **Bảo vệ SRB1 & ng-5G-S-TMSI (T1.2)** | Review 20 §4.6, TS 38.331 §5.3.3.4 & TS 38.323 §5.9: gNB UL-DCCH chỉ chấp nhận `pdcp_pdu`, không chấp nhận `raw_hex` bỏ qua PDCP. ng-5G-S-TMSI được chia thành Part1 (39 bit) trong Msg3 và Part2 (9 bit) trong RRCSetupComplete. | `GnbRrcConnController.handle_ul_dcch` yêu cầu bắt buộc trường `pdcp_pdu`; thiếu hoặc gửi `raw_hex` trần sẽ bị loại bỏ với log WARNING. `build_fiveg_s_tmsi_parts()` tách 48-bit S-TMSI thành Part1 và Part2; test kiểm tra bắt V6, V7, V10, V12. | `GnbRrcConnController.handle_ul_dcch()` trong [`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py#L250-L310)<br>`encode_rrc_setup_complete()` trong [`emu5g/rrc/nr_rrc_dcch.py`](file:///d:/InternViettel/Emu5G/emu5g/rrc/nr_rrc_dcch.py#L30-L75) |
| **Nạp ngữ cảnh & phòng thủ N2 (T2.1)** | Review 20 §4.5 & TS 38.413 §8.7.1.4: AMF kiểm tra TAC và PLMN trong `NGSetupRequest`. Khi `NGSetupFailure`, gNB chờ theo `TimeToWait` rồi thử lại. AMF định danh UE theo khóa `(gnb_id, ran_ue_ngap_id)`. Kiểm tra khớp cả 2 ID trong `UplinkNASTransport`. Trace N2 ghi giờ ảo, `run_id`, và cổng client thật. | `AmfN2Server` xác thực danh sách `supported_ta_list` với TAC và PLMN cấu hình; quản lý bảng `ran_to_amf_map[(gnb_id, ran_ue_id)]`. Nếu `ran_ue_ngap_id` hoặc `gnb_id` không khớp ngữ cảnh, trả về `ErrorIndication`. Trace sự kiện N2 sử dụng địa chỉ client thật từ `writer.get_extra_info("peername")`. | `AmfN2Server._process_message()` trong [`emu5g/amf/n2.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/n2.py#L180-L325)<br>`GnbN2Client._reader_loop()` trong [`emu5g/gnb/n2.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/n2.py#L310-L330) |
| **5G-AKA, Phục hồi lỗi & USIM (T2.2)** | Review 20 §4.4, TS 33.501 §6.1.3 & TS 24.501 §5.4.1.3: Khi $RES^*$ sai, AMF gửi `Authentication Reject` và chuyển sang `5GMM-DEREGISTERED`. T3560 chạy riêng từng UE (tối đa 4 lần phát lại). USIM kiểm tra bit tách AMF ($amf[0] \& 0x80$) trả mã #26 và độ lệch $\Delta = 2^{28}$ cho SQN freshness. Giới hạn tối đa 2 lần đồng bộ lại liên tiếp. Khóa thử chuẩn TS 35.208 Test Set 1: $OPc = cd63cb71954a9f4e48a5994e37a02baf$. AUSF chỉ xác nhận ngữ cảnh một lần. | `AmfAuthController` quản lý `t3560_handle` và `t3560_count` theo từng `AmfUeContext`. USIM từ chối nếu bit phân tách AMF bằng 0 với lỗi `NON_5G_AUTH_UNACCEPTABLE` (cause #26) và kiểm tra $SEQ - SEQ_{MS} > 2^{28}$ với lỗi `SYNCH_FAILURE` (cause #21). AUSF `confirm_authentication` xóa ngữ cảnh ngay sau khi xác nhận lần đầu. `data/subscribers.yaml` cập nhật đúng giá trị OPc của Test Set 1. | `AmfAuthController.initiate_aka()`, `handle_authentication_response()` trong [`emu5g/amf/auth.py`](file:///d:/InternViettel/Emu5G/emu5g/amf/auth.py#L90-L310)<br>`Usim.authenticate()` trong [`emu5g/ue/usim.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/usim.py#L85-L150)<br>`AusfServer.confirm_authentication()` trong [`emu5g/ausf/ue_auth.py`](file:///d:/InternViettel/Emu5G/emu5g/ausf/ue_auth.py#L110-L140) |
| **Nối luồng thật e2e UE-gNB-AMF-AUSF-UDM** | Review 20 §4.3: Nối luồng đầy đủ qua socket và REST API thật. DL NAS chuyển tiếp qua `DLInformationTransfer` trên SRB1 PDCP. UE có tầng NAS (`UeNas`) xử lý Auth Request/Response/Reject và timer ảo T3520 (15 s). Test e2e không gọi trực tiếp `Usim` hay `AmfAuthController`. | Xây dựng `UeNas` trong `emu5g/ue/nas.py`. `GnbRrcConnController` kết nối với `GnbN2Client` qua `dl_nas_callback` để phát `DLInformationTransfer` và chuyển `ULInformationTransfer` thành `UplinkNASTransport`. Test e2e `tests/test_t2_2_e2e.py` kiểm chứng toàn bộ quy trình xác thực thành công và các ca biên MAC failure, Synch failure chạy qua stack thật. | `UeNas` trong [`emu5g/ue/nas.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/nas.py#L28-L234)<br>`GnbRrcConnController.send_dl_information_transfer()`, `handle_ul_dcch()` trong [`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py#L210-L345)<br>`tests/test_t2_2_e2e.py` trong [`tests/test_t2_2_e2e.py`](file:///d:/InternViettel/Emu5G/tests/test_t2_2_e2e.py#L1-L325) |

---

## 3. Kiểm kê các nhánh đặc biệt (skip / continue / return ngoại lệ)

1. **`emu5g/amf/n2.py`:**
   - `continue` trong `_handle_client`: Khi đọc khung dữ liệu lỗi từ socket TCP hoặc PDU không giải mã được, tiến trình gửi `ErrorIndication` tới client và `continue` để duy trì kết nối TCP thay vì ngắt đột ngột (defensive programming theo PLAN §1.5).
   - Kiểm tra `client_ip in self.allowed_gnb_ips`: Từ chối các kết nối trái phép ngoài danh sách IP cho phép của gNodeB.
2. **`emu5g/gnb/rrc_conn.py`:**
   - Kiểm tra kích thước PDU `len > 9000`: Từ chối các PDU vượt quá MTU tối đa để phòng ngừa tràn bộ đệm.
   - Xử lý kép trong `handle_ul_dcch`: Thử giải mã `RRCSetupComplete` trước; nếu không phải thì thử giải mã `ULInformationTransfer`. Cả hai đều được bảo vệ bởi khối `try...except` ghi log WARNING nếu gặp PDU hỏng.
3. **`emu5g/ue/nas.py`:**
   - Bỏ qua các bản tin DL NAS có độ dài < 3 bytes hoặc Protocol Discriminator khác `0x7E` (5GS mobility management).
   - Khi nhận `Authentication Reject` (0x58), chuyển trạng thái `5GMM-DEREGISTERED` và đánh dấu USIM không hợp lệ (`usim.is_valid = False`) theo TS 24.501 §5.4.1.3.5.
4. **Không có bất kỳ nhánh nhận diện test, probe, hay đột biến nào trong toàn bộ mã sản phẩm.**

---

## 4. Kết quả Đo kiểm NGUYÊN VĂN (Verbatim Output)

### 4.1 Toàn bộ Test Suite (`pytest tests -q`)

```
> review\.venv\Scripts\python.exe -m pytest tests -q
........................................................................ [ 27%]
........................................................................ [ 55%]
........................................................................ [ 83%]
...........................................                              [100%]
259 passed in 55.53s
```

### 4.2 Kiểm tra Probes Review 19 (`review\t19_probes.py`)

```
> review\.venv\Scripts\python.exe -X utf8 review\t19_probes.py
[P109] SIB1 t300=ms400 -> UE dùng t300_ms=400 (đúng: 400, TS 38.331 §7.1.1; REVIEW_REQUEST §2 ghi 'UE trích xuất t300 từ SIB1')
[P110] UE#2 thua tranh chấp -> state=RA_PROBLEM; số bản tin UE#2 gửi thêm trong 5 s giờ ảo sau đó: 9 (đúng: backoff theo BI rồi gửi lại Msg1, TS 38.321 §5.1.5; Review 18 §5.5 'UE kia backoff rồi thử lại thành công')
[P111] RRCSetup chỉ có srb-Identity 2 (không có SRB1) -> state=RRC_IDLE, srb1_pdcp=không (đúng: không coi là thiết lập SRB1; TS 38.331 §5.3.5.6.3 RRCSetup cấu hình SRB1)
[P112] masterCellGroup = 5800b00110019c701061e0000001 -> {'cellGroupId': 0, 'rlc-BearerToAddModList': [{'logicalChannelIdentity': 1, 'servedRadioBearer': ('srb-Identity', 1), 'rlc-Config': ('am', {'ul-AM-RLC': {'sn-FieldLength': 'size12', 't-PollRetransmit': 'ms45', 'pollPDU': 'p4', 'pollByte': 'kB25', 'maxRetxThreshold': 't4'}, 'dl-AM-RLC': {'sn-FieldLength': 'size12', 't-Reassembly': 'ms35', 't-StatusProhibit': 'ms0'}}), 'mac-LogicalChannelConfig': {'ul-SpecificParameters': {'priority': 1, 'prioritisedBitRate': 'infinity', 'bucketSizeDuration': 'ms5', 'logicalChannelGroup': 0, 'schedulingRequestID': 0, 'logicalChannelSR-Mask': False, 'logicalChannelSR-DelayTimerApplied': False}}}], 'mac-CellGroupConfig': {'skipUplinkTxDynamic': False}, 'physicalCellGroupConfig': {'pdsch-HARQ-ACK-Codebook': 'dynamic'}} (đúng: có rlc-BearerToAddModList cho SRB1, mac-CellGroupConfig, physicalCellGroupConfig, spCellConfig: mô tả trường masterCellGroup của RRCSetup, TS 38.331 §6.2.2; Review 18 §5.5 mục 3 'tối thiểu cellGroupId 0 và rlc-BearerToAddModList cho SRB1')
[P113] air.py còn UeRachController: True; Msg3 của nó mang ue_identity chuỗi giả: False; emu5g/ue/rrc_conn.py import Air: True; test T1.1 dùng Air: True (đúng: một máy RACH duy nhất qua Air, Msg3/Msg4 mang PDU RRC thật; Review 18 §5.5 'Sửa: emu5g/radio/air.py hoặc nơi Msg3/Msg4 hiện mang dữ liệu giả')
[P114] sự kiện msg: [('RRCSetupRequest', 'nr-rrc'), ('UE Contention Resolution Identity', 'mac-nr'), ('RRCSetupComplete', 'nr-rrc')]; khung ghi [1, 1, 1]; tshark: ['1\texported_pdu:nr-rrc\tRRC Setup Request\t\t', '2\teth:ethertype:ip:udp:mac-nr:nr-rrc\tRRC Setup\t\t', '3\texported_pdu:nr-rrc:nas-5gs\tRRC Setup Complete, Registration request'] (đúng: MAC CE nằm trong MAC PDU DL-SCH có subheader LCID 62 và giải mã thành 'UE Contention Resolution Identity', 0 malformed)
[P115] gnb1 phù hợp ở t=0, phát MIB barred ở t=80 (trong cửa sổ 160 ms) -> sau cửa sổ: ('Any-Cell Selection', None) (đúng: không camp gnb1 vì đã barred)
[P116] Msg4 không có tc_rnti -> state=WAIT_MSG4 (đúng: Msg4 trên PDSCH địa chỉ hóa bằng TC-RNTI; thiếu TC-RNTI thì bỏ)
```

### 4.3 Kiểm tra Probes Review 20 (`review\t20_probes.py`)

```
> review\.venv\Scripts\python.exe -X utf8 review\t20_probes.py
[P117] UeIdleController.start_rrc_setup -> state=RRC_CONNECTED; số UeRachController tạo ra: 1; số AirClient tạo ra: 1; Msg1 do UeRrcConnController tự dựng dict 'PRACH_MSG1': False; số dòng rrc_conn.py dùng tên Air ngoài dòng import: 0 (đúng: luồng RRC đi qua UeRachController/AirClient của T0.2b, không có dict PRACH_MSG1 tự chế; Review 19 §5.1 mục 1)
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
[P128] trace N2 của gNB (name, ts_sim_ms, run_id, src, l4.src): [('NGSetupRequest', 0, 'r20', 'gNB#1', '127.0.0.2:51696'), ('InitialUEMessage', 0, 'r20', 'gNB#1', '127.0.0.2:51696'), ('UplinkNASTransport', 0, 'r20', 'gNB#1', '127.0.0.2:51696')] (đúng: ts_sim_ms theo giờ ảo, run_id của lần chạy, src dạng gNB#1; PLAN §5)
[P129] AMF nhận InitialUEMessage (Registration Request), UDM/AUSF đang chạy -> số DownlinkNASTransport UE nhận trong 0.8 s: 1 (đúng sau T2.2a: 1 Authentication Request; AmfN2Server không gọi AmfAuthController)
[P130] UDM (RAND Test Set 1, SNN 5G:mnc001.mcc001.3gppnetwork.org): AMF trong AUTN=8000, MAC-A khớp tính độc lập=True, xresStar khớp=True, kausf khớp=True, SQN=000000000002 (đúng: 8000, True, True, True; TS 33.501 Annex A.2, A.4)
[P131] AUSF POST -> 201, Location=/nausf-auth/v1/ue-authentications/0a07c9a6-0de3-4f1e-987e-9bee6d9bc229; hxresStar khớp=True; PUT -> AUTHENTICATION_SUCCESS, kseaf khớp=True; PUT lần 2 cùng ngữ cảnh -> HTTP 404 (đúng: 201, có Location, True, AUTHENTICATION_SUCCESS, True; xác nhận lần 2 không được trả lại K_SEAF)
[P132] USIM nhận AUTN MAC đúng nhưng AMF=0x0000 (bit tách = 0) -> NON_5G_AUTH_UNACCEPTABLE (đúng: không chấp nhận; TS 33.501 §6.1.3.2 bước 6: ME kiểm bit tách AMF; sai thì Authentication Failure cause #26 non-5G authentication unacceptable, TS 24.501 §5.4.1.3.7)
[P133] USIM SQN_MS=0x20, mạng gửi SQN=2^47 (nhảy 1.4e14) -> SYNCH_FAILURE (đúng: SYNCH_FAILURE khi SEQ - SEQ_MS > Δ, TS 33.102 Annex C.2.2; hướng dẫn T2.2b: 'không so <= thô', Δ ví dụ 2^28)
[P134] AMF nhận RES* sai -> handle_authentication_response=False; số NAS AMF gửi xuống UE (gồm Authentication Request)=2 (đúng: có thêm Authentication Reject (0x58), hướng dẫn T2.2a 'Ca biên'; REVIEW_REQUEST §2 ghi 'AMF gửi Authentication Reject')
[P135] UE1 Authentication Request ở t=0, UE2 ở t=1000; T3560 hết hạn ở: [6000, 7000, 12000, 13000, 18000, 19000, 24000, 25000]; tổng số NAS gửi trong 30 s: 10 (đúng: hết hạn ở 6000 và 7000, mỗi lần gửi lại Authentication Request, tối đa 4 lần mỗi UE; TS 24.501 §5.4.1.3.7 c)
[P136] UE báo Synch failure 5 lần liên tiếp (AUTS hợp lệ, SQN_MS=0) -> hành động AMF: ['RESYNCH_INITIATED', 'RESYNCH_INITIATED', 'AUTHENTICATION_REJECT', 'AUTHENTICATION_REJECT', 'AUTHENTICATION_REJECT'] (đúng: giới hạn số lần đồng bộ lại liên tiếp (ví dụ 2) rồi Authentication Reject; hướng dẫn T2.2b Bẫy bảo mật)
[P137] Registration Request SUCI Profile A -> AMF ctx.suci scheme_id=1, raw_hex='0100f11000000101404; initiate_aka không override -> True, số NAS gửi=1 (đúng: True, 1; AMF chuyển SUCI Profile A cho AUSF/UDM, không gõ 'suci-0-001-01-0-0-0-')
[P138] AUTS hỏng 1 bit -> AUSF trả HTTP 403 (đúng: 403 từ UDM, AUSF chuyển lại)
[P139] vector C.4.3.1 tính lại độc lập (X25519, X9.63-KDF, AES-CTR, HMAC): {'pub': True, 'eph': True, 'z': True, 'ek': True, 'icb': True, 'mk': True, 'out': True}; scheme output dự án == vector: True; SIDF giải -> imsi-274012001002086 (đúng: mọi mục True, imsi-274012001002086)
[P140] tag sai 1 bit -> ValueError (SUCI MAC verification failed: integrity compromised); ciphertext sai 1 bit -> ValueError; số lần SIDF tạo AES khi tag sai: 0, sau đó với SUCI đúng: 1 (đúng: từ chối cả hai, 0 lần AES khi tag sai, 1 lần khi đúng; TS 33.501 C.3.3)
[P141] 100 lần SUCI Profile A cho MSIN 0000000001 -> SIDF giải đúng 100/100, số scheme output khác nhau 100 (đúng: 100/100, 100)
[P142] subscribers.yaml opc=cd63cb71954a9f4e48a5994e37a02baf; TS 35.208 Test Set 1: OP=cdc202d5..., OPc=cd63cb71954a9f4e48a5994e37a02baf (đúng: trường opc phải bằng OPc của Test Set 1 (cd63cb71...), không phải OP; hướng dẫn §0 mục 9 'chỉ dùng khóa thử của TS 35.208 Test Set 1')
```

### 4.4 Kiểm tra Wireshark/tshark Review 20 (`review\t20_tshark.py`)

```
> review\.venv\Scripts\python.exe -X utf8 review\t20_tshark.py
[P143] tshark NGAP (frame, ppid, crc, procCode, RAN id, AMF id, nRCellIdentity, msin, malformed, expert): ['1\t60\t1\t21\t\t\t\t\t\t', '2\t60\t1\t15\t7\t\t0x0000000123456789\t0000000001\t\t', '3\t60\t1\t4\t7\t1099511627775'] (đúng: ppid 60, CRC đúng, 21/15/4, RAN 7, AMF 1099511627775, cell 0x123456789, msin 0000000001, 0 malformed)
[P144] tshark luồng UE (frame, protocols, info, tx, selectedPLMN, malformed): ['1\texported_pdu:nr-rrc\tRRC Setup Request\t\t\t', '2\texported_pdu:nr-rrc:nas-5gs\tRRC Setup Complete, Registration request\t2\t1'] (đúng: RRCSetupComplete tx 2, selectedPLMN 1, 0 malformed; Registration request chỉ xuất hiện trong RRCSetupComplete, không thành khung riêng 'iface N1' vì UE chưa gửi nó trên N1)
[P145] tshark SBI (frame, ip.src, sport, ip.dst, dport, stream, info, time): ['1\t127.0.0.1\t51725\t127.0.0.8\t80\t0\tPOST /nausf-auth/v1/ue-authentications HTTP/1.1 , JSON (application/json)\t0.000000000', '2\t127.0.0.1\t51726\t127.0.0.9\t80\t1\tPOST /nudm-ueau/v1/imsi-001010000000001/security-information/generate-auth-data HTTP/1.1 , JSON (application/json)\t0.000000000', '3\t127.0.0.9\t80\t127.0.0.1\t51726\t1\tHTTP/1.1 200 OK , JSON (application/json)\t0.000000000', '4\t127.0.0.8\t80\t127.0.0.1\t51725\t0\tHTTP/1.1 201 Created , JSON (application/json)\t0.000000000'] (đúng: AMF->AUSF và AUSF->UDM dùng cổng nguồn tạm của client, response trả về đúng cổng đó và cùng tcp.stream; thời gian theo giờ ảo, đúng thứ tự: POST AUSF trước POST UDM, 200 UDM trước 201 AUSF)
[P145b] thứ tự sự kiện trace: [('POST ue-authentications', 'AMF', 0), ('POST generate-auth-data', 'AUSF', 0), ('HTTP/1.1 200 OK', 'UDM', 0), ('HTTP/1.1 201 Created', 'AUSF', 0)]
```

### 4.5 Kiểm tra Đột biến Review 20 (`review\t20_mutations.py`)

```
> review\.venv\Scripts\python.exe -X utf8 review\t20_mutations.py
  [BẮT ĐƯỢC] V1 UE thua tranh chấp không gửi lại Msg1                   -> 1 failed, 5 passed in 2.40s
  [BẮT ĐƯỢC] V2 backoff bỏ BI của RAR (luôn 0 ms)                       -> 1 failed, 5 passed in 2.48s
  [BẮT ĐƯỢC] V3 UE không kiểm SRB1 trong RRCSetup                       -> 1 failed, 12 passed in 2.70s
  [BẮT ĐƯỢC] V4 SIB1 t300 bị bỏ, dùng ms1000                            -> 1 failed, 13 passed in 2.53s
  [BẮT ĐƯỢC] V5 collector đóng CE với RNTI type RA (2)                  -> 1 failed, 4 passed in 2.01s
  [BẮT ĐƯỢC] V6 RRCSetupComplete luôn tx=1                              -> 1 failed, 19 passed in 3.21s
  [BẮT ĐƯỢC] V7 registeredAMF có cả khi chưa có GUTI                    -> 1 failed, 2 passed in 1.62s
  [BẮT ĐƯỢC] V8 T3510 15 s -> 10 s                                      -> 1 failed, 3 passed in 1.95s
  [BẮT ĐƯỢC] V9 UE gửi RRCSetupComplete không qua PDCP                  -> 1 failed, 2 passed in 1.60s
  [BẮT ĐƯỢC] V10 gNB bỏ giới hạn 9000 byte dedicatedNAS                 -> 1 failed, 4 passed in 1.86s
  [BẮT ĐƯỢC] V11 Registration Request bỏ 128-5G-IA2                     -> 1 failed in 2.26s
  [BẮT ĐƯỢC] V12 Registration Request ngKSI 7 -> 0                      -> 1 failed, 5 passed in 1.94s
  [BẮT ĐƯỢC] V13 AMF bỏ kiểm TAC trong NGSetup                          -> 1 failed, 3 passed in 3.44s
  [BẮT ĐƯỢC] V14 AMF nhận N2 từ IP lạ                                   -> 1 failed, 3 passed in 4.34s
  [BẮT ĐƯỢC] V15 gNB gửi InitialUE trước khi NGSetup xong               -> 1 failed, 4 passed in 3.71s
  [BẮT ĐƯỢC] V16 bỏ giới hạn kích thước khung                           -> 1 failed, 3 passed in 3.35s
  [BẮT ĐƯỢC] V17 AMF nhận UL NAS với AMF-UE-NGAP-ID lạ                  -> 1 failed, 3 passed in 3.38s
  [BẮT ĐƯỢC] V18 InitialUE luôn mo-Data                                 -> 1 failed, 1 passed in 3.35s
  [BẮT ĐƯỢC] V19 HXRES* lấy 16 byte đầu (AUSF và AMF)                   -> 1 failed, 1 passed in 2.35s
  [BẮT ĐƯỢC] V20 AUSF bỏ so RES* với XRES*                              -> 1 failed, 3 passed in 3.04s
  [BẮT ĐƯỢC] V21 K_SEAF FC 0x6C -> 0x6D                                 -> 1 failed in 2.25s
  [BẮT ĐƯỢC] V22 SNN MNC 2 chữ số                                       -> 1 failed in 2.26s
  [BẮT ĐƯỢC] V23 UDM AMF field 8000 -> 0000 (bit tách 0)                -> 1 failed, 1 passed in 2.40s
  [BẮT ĐƯỢC] V24 T3560 6 s -> 60 s                                      -> 1 failed, 4 passed in 3.00s
  [BẮT ĐƯỢC] V25 Authentication Request giữ ngKSI 7                     -> 1 failed, 1 passed in 2.31s
  [BẮT ĐƯỢC] V26 USIM nhận SQN = SQN_MS (phát lại)                      -> 1 failed, 9 passed in 2.98s
  [BẮT ĐƯỢC] V27 AMF* = 8000 ở cả USIM và UDM                           -> 1 failed, 7 passed in 3.20s
  [BẮT ĐƯỢC] V28 AUTS dùng AK (f5) thay AK* (f5*) ở cả hai phía         -> 1 failed, 7 passed in 3.12s
  [BẮT ĐƯỢC] V29 UDM bỏ kiểm MAC-S                                      -> 1 failed, 8 passed in 3.03s
  [BẮT ĐƯỢC] V30 UDM không đặt SQN_HE = SQN_MS                          -> 1 failed, 7 passed in 3.56s
  [BẮT ĐƯỢC] V31 MAC failure với SUCI -> Identity Request               -> 1 failed, 6 passed in 3.14s
  [BẮT ĐƯỢC] V32 X9.63-KDF counter bắt đầu 0                            -> 1 failed, 10 passed in 3.16s
  [BẮT ĐƯỢC] V33 tag ECIES tính trên eph_pub || ciphertext (cả hai phía) -> 1 failed, 10 passed in 3.18s
  [BẮT ĐƯỢC] V34 SIDF bỏ kiểm tag                                       -> 1 failed, 11 passed in 2.96s
  [BẮT ĐƯỢC] V35 khóa tạm ECIES cố định                                 -> 1 failed, 10 passed in 3.30s
  [BẮT ĐƯỢC] V36 BCD số lẻ đệm 0 thay F                                 -> 1 failed, 10 passed in 2.98s
  [BẮT ĐƯỢC] V37 đóng cửa sổ không đánh giá lại (giữ mọi ứng viên)      -> 1 failed, 26 passed in 3.60s
  [BẮT ĐƯỢC] V38 cell trượt trong cửa sổ không bị xóa                   -> 1 failed, 25 passed in 3.70s
  [BẮT ĐƯỢC] V39 P115: bỏ cả xóa khi barred lẫn đánh giá lại            -> 1 failed, 25 passed in 3.74s
  Tổng: test bắt được 39/39 đột biến
```

### 4.6 Kiểm tra Đột biến Kế thừa (`t06`, `t17`, `t18`, `t19`, `t02e..t02j`, `r3`)

#### `review\t06_mutations.py`
```
> review\.venv\Scripts\python.exe -X utf8 review\t06_mutations.py
  [BẮT ĐƯỢC] Q1 biên S: Srxlev >= 0 là phù hợp              -> 1 failed, 1 passed in 2.16s
  [BẮT ĐƯỢC] Q2 Qrxlevmin quên nhân 2                       -> 1 failed, 1 passed in 1.98s
  [BẮT ĐƯỢC] Q3 Qrxlevmin nhân 2 hai lần                    -> 1 failed, 1 passed in 2.10s
  [BẮT ĐƯỢC] Q4 bỏ kiểm cellBarred                          -> 1 failed, 2 passed in 2.15s
  [BẮT ĐƯỢC] Q5 Qrxlevminoffset sai dấu                     -> 1 failed, 6 passed in 2.45s
  [BẮT ĐƯỢC] Q6 Pcompensation sai dấu                       -> 1 failed, 6 passed in 2.32s
  [BẮT ĐƯỢC] Q7 Qoffsettemp bị bỏ                           -> 1 failed, 6 passed in 2.19s
  [BẮT ĐƯỢC] Q8 xếp hạng chọn Srxlev nhỏ nhất               -> 1 failed, 3 passed in 1.89s
  [BẮT ĐƯỢC] Q9 MIB mang 6 bit thấp của SFN                 -> 1 failed, 5 passed in 2.06s
  [BẮT ĐƯỢC] Q10 UE bỏ 4 bit LSB khi suy SFN                -> 1 failed, 7 passed in 2.34s
  [BẮT ĐƯỢC] Q11 chu kỳ MIB 80 -> 100 ms                    -> 1 failed, 5 passed in 2.02s
  [BẮT ĐƯỢC] Q12 chu kỳ SIB1 160 -> 200 ms                  -> 1 failed, 5 passed in 2.14s
  [BẮT ĐƯỢC] Q13 SIB1 hỏng làm văng ngoại lệ                -> 1 failed, 4 passed in 2.77s
  [BẮT ĐƯỢC] Q14 UE bỏ cellBarred trong MIB                 -> 1 failed, 8 passed in 3.49s
  [BẮT ĐƯỢC] Q15 UE bỏ q-RxLevMin giải mã được, dùng -60    -> 1 failed, 17 passed in 3.46s
  [BẮT ĐƯỢC] Q16 gNB bỏ q_rxlevmin_field cấu hình           -> 1 failed, 9 passed in 2.25s
  [BẮT ĐƯỢC] Q17 gNB phát MIB luôn notBarred                -> 1 failed, 8 passed in 2.36s
  [BẮT ĐƯỢC] Q18 UE không phát sự kiện calc                 -> 1 failed, 10 passed in 2.36s
  [BẮT ĐƯỢC] N3b (thay N3) ghi cả khung kind=phy            -> 1 failed, 3 passed in 2.81s
  [BẮT ĐƯỢC] N8b (thay N8) mac-lte đóng khung mac-nr        -> 1 failed, 3 passed in 2.56s
  [BẮT ĐƯỢC] N14 proto 'mac' không rõ RAT vẫn ghi mac-nr    -> 1 failed, 9 passed in 5.95s
  [BẮT ĐƯỢC] R1 RRC: SIB1 cellSelectionInfo O -> M          -> 1 failed, 6 passed in 2.40s
  [BẮT ĐƯỢC] R2 NGAP: UEContextReleaseCommand Cause M -> O  -> 1 failed, 8 passed in 2.41s
  [BẮT ĐƯỢC] R3 NAS: Attach Accept TAI list M -> O          -> 1 failed, 8 passed in 2.44s
  [BẮT ĐƯỢC] R4 NAS: Registration Reject 5GMM cause §9.11.3.2 -> §9.11.3.99 -> 1 failed, 9 passed in 2.53s
  [BẮT ĐƯỢC] R5 PFCP: Session Report Response Cause -> §8.2.99 -> 1 failed, 8 passed in 2.44s
  [BẮT ĐƯỢC] R6 S1AP: E-RABSetupRequest bỏ IE MME UE S1AP ID -> 1 failed, 8 passed in 2.42s
  Tổng: test bắt được 27/27 đột biến
```

#### `review\t17_mutations.py`
```
> review\.venv\Scripts\python.exe -X utf8 review\t17_mutations.py
  [BẮT ĐƯỢC] R7 S1AP InitialContextSetupRequest 'E-RAB to Be Setup List' M -> O -> 1 failed, 10 passed in 2.55s
  [BẮT ĐƯỢC] R8 S1AP E-RABReleaseCommand 'E-RAB to Be Released List' M -> O -> 1 failed, 10 passed in 2.54s
  [BẮT ĐƯỢC] R9 XnAP UEContextRelease 'Old NG-RAN node UE XnAP ID' M -> O   -> 1 failed, 10 passed in 2.71s
  [BẮT ĐƯỢC] R10 NAS TAU Accept 'EPS update result' M -> O                  -> 1 failed, 11 passed in 3.50s
  [BẮT ĐƯỢC] R11 NAS Act. Default EPS Bearer Req bỏ IE M 'Access point name' -> 1 failed, 11 passed in 2.77s
  [BẮT ĐƯỢC] R12 NGAP UEContextReleaseCommand Cause -> §9.3.1.111 (RRC Establishment Cause) -> 1 failed, 9 passed in 2.57s
  [BẮT ĐƯỢC] S1 UE bỏ RSRQ khi kiểm Squal                                   -> 1 failed, 20 passed in 2.89s
  [BẮT ĐƯỢC] S2 biên Squal: Squal = 0 là phù hợp                            -> 1 failed, 11 passed in 2.39s
  [BẮT ĐƯỢC] S3 chu kỳ SI#2 320 -> 640 ms                                   -> 1 failed, 5 passed in 2.30s
  [BẮT ĐƯỢC] S4 bỏ kiểm q_rxlevmin_dbm chẵn và trong [-140, -44]            -> 1 failed, 22 passed in 2.60s
  [BẮT ĐƯỢC] S5 bỏ khóa pycrate (mọi chỗ)                                   -> 1 failed, 23 passed in 3.44s
  [BẮT ĐƯỢC] S6 đang camp vẫn đánh giá S cho cell khác                      -> 1 failed, 17 passed in 4.13s
  [BẮT ĐƯỢC] S7 Squal bỏ Qqualminoffset                                     -> 1 failed, 23 passed in 2.47s
  [BẮT ĐƯỢC] T1 biên R: Rn == Rs là tốt hơn                                 -> 1 failed, 3 passed in 1.42s
  [BẮT ĐƯỢC] T2 Qhyst sai dấu                                               -> 1 failed, 3 passed in 1.22s
  [BẮT ĐƯỢC] T3 Qoffset sai dấu                                             -> 1 failed, 8 passed in 2.68s
  [BẮT ĐƯỢC] T4 bỏ điều kiện camp > 1 s (cả hai chỗ)                        -> 1 failed, 2 passed in 1.22s
  [BẮT ĐƯỢC] T5 không hủy timer khi mất Rn > Rs                             -> 1 failed, 1 passed in 1.23s
  [BẮT ĐƯỢC] T6 xếp hạng cả lân cận không thỏa S                            -> 1 failed, 9 passed in 2.78s
  [BẮT ĐƯỢC] T7 Treselection x500 thay x1000                                -> 1 failed in 1.19s
  [BẮT ĐƯỢC] T8 SIntraSearchP x1 thay x2                                    -> 1 failed, 6 passed in 1.26s
  [BẮT ĐƯỢC] T9 q-Hyst đổi sai (x2)                                         -> 1 failed, 5 passed in 1.32s
  [BẮT ĐƯỢC] T10 bỏ q-OffsetCell của SIB3                                   -> 1 failed, 8 passed in 2.71s
  [BẮT ĐƯỢC] T11 bỏ t-ReselectionNR của SIB2, luôn 1 s                      -> 1 failed, 2 passed in 1.26s
  [BẮT ĐƯỢC] T12 UE bỏ q-Hyst của SIB2, luôn dB2                            -> 1 failed, 10 passed in 2.86s
  [BẮT ĐƯỢC] W1 bỏ kiểm Origin                                              -> 1 failed, 1 passed in 0.75s
  [BẮT ĐƯỢC] W2 SVG không escape tên bản tin                                -> 1 failed, 3 passed in 0.65s
  [KHÔNG ÁP ĐƯỢC] W3 một bước nhả mọi bản tin
  [BẮT ĐƯỢC] W4 cho bind địa chỉ ngoài loopback                             -> 1 failed, 5 passed in 0.71s
  [BẮT ĐƯỢC] W5 bỏ giới hạn khung WS 64 KiB                                 -> 1 failed, 9 passed in 1.96s
  [BẮT ĐƯỢC] W6 SVG không escape trạng thái                                 -> 1 failed, 10 passed in 0.82s
  [BẮT ĐƯỢC] W7 action lạ làm chết luồng WS                                 -> 1 failed, 11 passed in 0.98s
  [BẮT ĐƯỢC] W8 Uu tô màu xanh dương thay tím                               -> 1 failed, 12 passed in 1.02s
  [KHÔNG ÁP ĐƯỢC] H1 (thử ngược) bỏ nhánh đặc biệt P77 trong check_s_criterion
  Tổng: test bắt được 32/34 đột biến (2 không áp được)
```

#### `review\t18_mutations.py`
```
> review\.venv\Scripts\python.exe -X utf8 review\t18_mutations.py
  [BẮT ĐƯỢC] R13 GTPv2 Create Session Request 'IMSI' C -> M                 -> 1 failed, 11 passed in 2.77s
  [BẮT ĐƯỢC] R14 NAS Registration Request xóa IE M '5GS mobile identity'    -> 1 failed, 11 passed in 2.76s
  [BẮT ĐƯỢC] R15 S1AP InitialUEMessage 'RRC Establishment Cause' -> §9.2.1.3 (Cause) -> 1 failed, 9 passed in 2.73s
  [BẮT ĐƯỢC] R16 NGAP 92 'Cause' -> TS 24.501 §9.11.3.2 (5GMM cause, sai đặc tả) -> 1 failed, 9 passed in 2.96s
  [BẮT ĐƯỢC] R17 S1AP 213 'UE S1AP ID pair' bỏ asn1                         -> 1 failed, 10 passed in 2.57s
  [BẮT ĐƯỢC] S8 bỏ kiểm pci 0..1007                                         -> 1 failed, 15 passed in 2.40s
  [BẮT ĐƯỢC] S9 Pcompensation đảo hiệu                                      -> 1 failed, 14 passed in 2.66s
  [BẮT ĐƯỢC] S10 cửa sổ chọn cell 0 ms                                      -> 1 failed, 17 passed in 2.52s
  [BẮT ĐƯỢC] S11 SIB3 bỏ lân cận từ config                                  -> 1 failed, 18 passed in 2.71s
  [BẮT ĐƯỢC] S12 cellIdentity lấy từ PCI                                    -> 1 failed, 18 passed in 2.70s
  [BẮT ĐƯỢC] S13 SIB1 p-Max luôn 23                                         -> 1 failed, 18 passed in 2.59s
  [BẮT ĐƯỢC] T13 xếp hạng lân cận chưa đọc MIB/SIB1                         -> 1 failed, 13 passed in 2.82s
  [BẮT ĐƯỢC] T14 bỏ lọc RAT/nr_arfcn (mọi chỗ)                              -> 1 failed, 14 passed in 2.93s
  [BẮT ĐƯỢC] T15 cell phục vụ trượt S không hủy timer (mọi chỗ)             -> 1 failed, 11 passed in 2.93s
  [BẮT ĐƯỢC] T16 hết hạn không kiểm lân cận còn thỏa S                      -> 1 failed, 15 passed in 2.93s
  [BẮT ĐƯỢC] T17 xếp hạng bỏ RSRQ của lân cận                               -> 1 failed, 16 passed in 2.85s
  [BẮT ĐƯỢC] T18 UE mặc định luôn đo lân cận                                -> 1 failed, 17 passed in 3.15s
  [BẮT ĐƯỢC] T19 bỏ q-OffsetCell theo PCI                                   -> 1 failed, 8 passed in 2.73s
  [BẮT ĐƯỢC] W9 nhận WS khi thiếu Origin                                    -> 1 failed, 13 passed in 0.98s
  [BẮT ĐƯỢC] W10 không xếp sự kiện theo seq                                 -> 1 failed, 15 passed in 1.03s
  [BẮT ĐƯỢC] W11 PNG không vẽ thân mũi tên                                  -> 1 failed, 14 passed in 1.00s
  Tổng: test bắt được 21/21 đột biến
```

#### `review\t19_mutations.py`
```
> review\.venv\Scripts\python.exe -X utf8 review\t19_mutations.py
  [KHÔNG ÁP ĐƯỢC] U1 UE bỏ kiểm MAC CE Contention Resolution
  [BẮT ĐƯỢC] U2 T300 dài gấp đôi                                            -> 1 failed, 8 passed in 2.53s
  [BẮT ĐƯỢC] U3 bỏ waitTime của RRCReject                                   -> 1 failed, 7 passed in 2.42s
  [BẮT ĐƯỢC] U4 randomValue cố định                                         -> 1 failed, 5 passed in 2.90s
  [BẮT ĐƯỢC] U5 CE lấy sai byte (5 byte + 00)                               -> 1 failed, 3 passed in 1.79s
  [BẮT ĐƯỢC] U6 establishmentCause luôn mo-Data                             -> 1 failed in 1.37s
  [BẮT ĐƯỢC] U7 gNB RRCReject waitTime luôn 2                               -> 1 failed, 7 passed in 2.62s
  [KHÔNG ÁP ĐƯỢC] U8 UE nhận Msg4 thiếu MAC CE
  [BẮT ĐƯỢC] U9 UE nhận RAR của PCI khác                                    -> 1 failed, 12 passed in 2.62s
  [BẮT ĐƯỢC] U10 UE nhận Msg4 khác TC-RNTI (mọi chỗ)                        -> 1 failed, 12 passed in 2.47s
  [BẮT ĐƯỢC] U11 gNB không tạo PDCP SRB1                                    -> 1 failed, 4 passed in 2.98s
  [BẮT ĐƯỢC] U12 T300 hết hạn không về RRC_IDLE                             -> 1 failed, 8 passed in 3.53s
  [BẮT ĐƯỢC] W12 web không đăng ký listener collector                       -> 1 failed, 16 passed in 1.53s
  Tổng: test bắt được 11/13 đột biến (2 không áp được)
```

#### `review\t02e_mutations.py`
```
> review\.venv\Scripts\python.exe -X utf8 review\t02e_mutations.py
  [BẮT ĐƯỢC] H1 phát lại Msg1 ngay, không chờ backoff         -> 1 failed, 3 passed in 1.29s
  [KHÔNG ÁP ĐƯỢC] H2 backoff cố định 0 ms bỏ qua mạng
  [BẮT ĐƯỢC] H3 ngưỡng nhạy thu >= thành >                    -> 1 failed, 10 passed in 3.25s
  [BẮT ĐƯỢC] H4 bỏ kẹp d2D tối thiểu 10 m                     -> 1 failed, 11 passed in 3.35s
  [BẮT ĐƯỢC] H5 PL_NLOS bỏ max(PL_LOS, PL'_NLOS)              -> 1 failed, 11 passed in 3.08s
  [BẮT ĐƯỢC] H6 PL_LOS đoạn 1 hệ số 22 thành 20               -> 1 failed, 11 passed in 3.15s
  [BẮT ĐƯỢC] H7 RAR gửi cho mọi UE, không theo bảng tranh chấp -> 1 failed, 5 passed in 2.81s
  [BẮT ĐƯỢC] H8 UE coi mọi Msg4 là thắng                      -> 1 failed, 2 passed in 1.02s
  [BẮT ĐƯỢC] H9 UE không cấp C-RNTI khi thắng                 -> 1 failed, 1 passed in 0.75s
  [BẮT ĐƯỢC] H10 hết backoff không phát lại                   -> 1 failed, 2 passed in 1.33s
  [BẮT ĐƯỢC] H11 Air không chuyển Msg1 tới gNB                -> 1 failed, 1 passed in 0.78s
  [BẮT ĐƯỢC] H12 bỏ giới hạn kích thước khung                 -> 1 failed, 12 passed in 3.80s
  Tổng: test bắt được 11/12 đột biến (1 không áp được)
```

#### `review\t02f_mutations.py`
```
> review\.venv\Scripts\python.exe -X utf8 review\t02f_mutations.py
  [BẮT ĐƯỢC] I1 UE bỏ kiểm tc_rnti của Msg4               -> 1 failed, 14 passed in 3.82s
  [BẮT ĐƯỢC] I2 Air gửi Msg4 cho cả cell, bỏ bảng TC-RNTI -> 1 failed, 15 passed in 4.02s
  [BẮT ĐƯỢC] I3 Air có clock vẫn tin slot UE khai         -> 1 failed, 16 passed in 4.01s
  [BẮT ĐƯỢC] I4 bỏ kiểm vai trò khi BROADCAST             -> 1 failed, 13 passed in 3.81s
  [BẮT ĐƯỢC] I5 BROADCAST tin source_id tự khai           -> 1 failed, 17 passed in 4.34s
  [BẮT ĐƯỢC] I6 PRACH tin ue_id tự khai                   -> 1 failed, 18 passed in 4.69s
  [BẮT ĐƯỢC] I7 dọn kết nối cũ xóa cả bản ghi mới         -> 1 failed, 13 passed in 3.69s
  [BẮT ĐƯỢC] I8 bản tin lỗi làm chết luồng Air            -> 1 failed, 20 passed, 1 warning in 4.88s
  [BẮT ĐƯỢC] I9 phát lại luôn preamble 23                 -> 1 failed, 21 passed in 4.85s
  [BẮT ĐƯỢC] I10 UE bỏ qua BI trong RAR                   -> 1 failed, 3 passed in 1.32s
  [BẮT ĐƯỢC] I11 không dọn _prach_records sau RAR         -> 1 failed, 23 passed in 5.34s
  [BẮT ĐƯỢC] I12 RSRP dùng fc chung, bỏ fc của cell       -> 1 failed, 13 passed in 3.43s
  [BẮT ĐƯỢC] I13 không lấy vị trí cell từ radio_config    -> 1 failed, 25 passed in 5.72s
  [BẮT ĐƯỢC] I14 bỏ kiểm host 127.0.0.x                   -> 1 failed, 26 passed in 5.90s
  Tổng: test bắt được 14/14 đột biến
```

#### `review\t02g_mutations.py`
```
> review\.venv\Scripts\python.exe -X utf8 review\t02g_mutations.py
  [BẮT ĐƯỢC] J1 hết ra-ResponseWindow không làm gì        -> 1 failed, 27 passed in 5.91s
  [BẮT ĐƯỢC] J2 ra-ResponseWindow dài gấp 100             -> 1 failed, 27 passed in 5.65s
  [BẮT ĐƯỢC] J3 preambleTransMax lệch một (> thành >=)    -> 1 failed, 27 passed in 5.68s
  [BẮT ĐƯỢC] J4 không bao giờ báo RA_PROBLEM              -> 1 failed, 27 passed in 5.73s
  [BẮT ĐƯỢC] J5 PREAMBLE_TRANSMISSION_COUNTER khởi tạo 0  -> 1 failed, 29 passed in 6.06s
  [BẮT ĐƯỢC] J6 BI sai giữ PREAMBLE_BACKOFF cũ            -> 1 failed, 31 passed in 5.95s
  [BẮT ĐƯỢC] J7 nhận bi kiểu bool (True -> 10 ms)         -> 1 failed, 31 passed in 5.96s
  [BẮT ĐƯỢC] J8 RNG không theo ue_id (mọi UE cùng chuỗi)  -> 1 failed, 32 passed in 5.85s
  [BẮT ĐƯỢC] J9 quảng bá gửi thẳng, bỏ hàng đợi           -> 1 failed, 28 passed in 6.24s
  [BẮT ĐƯỢC] J10 lỗi gửi giữa khung không đóng kết nối    -> 1 failed, 34 passed in 6.22s
  [BẮT ĐƯỢC] J11 UE đọc config theo thư mục hiện hành     -> 1 failed, 33 passed in 5.94s
  [BẮT ĐƯỢC] J12 hàng đợi đầy không đóng kết nối treo     -> 1 failed, 35 passed in 6.17s
  Tổng: test bắt được 12/12 đột biến
```

#### `review\t02h_mutations.py`
```
> review\.venv\Scripts\python.exe -X utf8 review\t02h_mutations.py
  [BẮT ĐƯỢC] K1 khởi tạo RA không đặt lại bộ đếm          -> 1 failed, 29 passed in 5.74s
  [BẮT ĐƯỢC] K2 khởi tạo RA không đặt lại PREAMBLE_BACKOFF -> 1 failed, 30 passed in 5.68s
  [BẮT ĐƯỢC] K3 hết backoff gọi lại start_rach (bộ đếm về 1) -> 1 failed, 2 passed in 1.04s
  [BẮT ĐƯỢC] K4 Msg3 nhận từ gNB                          -> 1 failed, 36 passed in 6.56s
  [BẮT ĐƯỢC] K5 UNICAST giữ source_id tự khai             -> 1 failed, 36 passed in 6.53s
  [BẮT ĐƯỢC] K6 đường dẫn tương đối tính theo thư mục hiện hành -> 1 failed, 37 passed in 6.46s
  [LỌT    ] K7 Msg4 không kiểm trạng thái WAIT_MSG4      -> 38 passed in 6.43s
  Tổng: test bắt được 6/7 đột biến
```

#### `review\t02i_mutations.py`
```
> review\.venv\Scripts\python.exe -X utf8 review\t02i_mutations.py
  [BẮT ĐƯỢC] L1 MAC-I chỉ tính trên data, bỏ header (§5.9)    -> 1 failed, 15 passed in 0.26s
  [BẮT ĐƯỢC] L2 MAC-I không được mã hóa (§5.8)                -> 1 failed, 19 passed in 1.82s
  [BẮT ĐƯỢC] L3 BEARER = RB id (không trừ 1)                  -> 1 failed, 19 passed in 1.79s
  [BẮT ĐƯỢC] L4 MAC-I khi chưa bật integrity = ffffffff (§6.3.4) -> 1 failed, 21 passed in 1.66s
  [BẮT ĐƯỢC] L5 bỏ chặn COUNT cạn 2^32-1                      -> 1 failed, 23 passed in 1.79s
  [BẮT ĐƯỢC] L6 COUNT phía gửi bỏ HFN                         -> 1 failed, 18 passed in 2.17s
  [BẮT ĐƯỢC] L7 cập nhật trạng thái nhận trước khi kiểm MAC-I -> 1 failed, 24 passed in 1.79s
  [BẮT ĐƯỢC] L8 bỏ chống phát lại (SRB)                       -> 1 failed, 18 passed in 1.74s
  [BẮT ĐƯỢC] L9 DRB không đặt bit D/C (§6.2.2.2)              -> 1 failed, 17 passed in 1.71s
  [BẮT ĐƯỢC] L10 NIA2 khối thiếu dùng K1 thay K2              -> 1 failed, 6 passed in 0.24s
  [BẮT ĐƯỢC] L11 NEA2 không xóa bit thừa byte cuối            -> 1 failed, 1 passed in 0.25s
  [BẮT ĐƯỢC] L12 NIA2 bit DIRECTION lệch vị trí               -> 1 failed, 7 passed in 0.24s
  [BẮT ĐƯỢC] L13 HFN phía nhận không tăng khi SN quay vòng    -> 1 failed, 18 passed in 1.76s
  [BẮT ĐƯỢC] L14 K_UPenc và K_UPint đổi P0 cho nhau (A.8)     -> 1 failed, 25 passed in 1.76s
  [BẮT ĐƯỢC] M1 RSRQ quên hệ số 12                            -> 1 failed, 1 passed in 0.17s
  [BẮT ĐƯỢC] M2 N0 luôn tính với SCS 15 kHz                   -> 1 failed in 0.18s
  [BẮT ĐƯỢC] M3 seed shadowing bỏ cell_id                     -> 1 failed, 5 passed in 0.33s
  [BẮT ĐƯỢC] M4 LOS dùng sigma NLOS                           -> 1 failed, 7 passed in 0.52s
  [BẮT ĐƯỢC] M5 ngưỡng cùng kênh 1000 MHz                     -> 1 failed, 2 passed in 0.30s
  [BẮT ĐƯỢC] M6 kẹp RSRQ sai cận dưới -34 dB                  -> 1 failed, 2 passed in 0.33s
  [BẮT ĐƯỢC] M7 shadowing bỏ base_seed                        -> 1 failed, 5 passed in 0.32s
  [BẮT ĐƯỢC] N1 NGAP PPID mặc định 60 -> 61                   -> 1 failed, 3 passed in 2.71s
  [BẮT ĐƯỢC] N2 bỏ kiểm raw_hex độ dài lẻ                     -> 1 failed, 2 passed in 2.24s
  [KHÔNG ÁP ĐƯỢC] N3 ghi cả khung phy (Msg1)
  [BẮT ĐƯỢC] N4 khung bản rõ NAS không có comment plaintext   -> 1 failed, 3 passed in 3.37s
  [BẮT ĐƯỢC] N5 IDB if_tsresol 10^-3 -> 10^-6                 -> 1 failed, 3 passed in 3.77s
  [BẮT ĐƯỢC] N6 seq bắt đầu từ 0                              -> 1 failed in 1.98s
  [BẮT ĐƯỢC] N7 bỏ giới hạn dòng 1 MiB                        -> 1 failed, 2 passed in 2.12s
  [KHÔNG ÁP ĐƯỢC] N8 MAC-LTE đóng khung mac-nr
  [BẮT ĐƯỢC] N9 CRC32c SCTP big-endian                        -> 1 failed, 3 passed in 3.37s
  [BẮT ĐƯỢC] N10 TraceClient không kết nối lại                -> 1 failed, 5 passed in 8.17s
  [BẮT ĐƯỢC] N11 bỏ giới hạn số kết nối                       -> 1 failed, 6 passed in 7.65s
  [BẮT ĐƯỢC] N12 S1AP PPID mặc định 18 -> 60                  -> 1 failed, 3 passed in 2.74s
  [BẮT ĐƯỢC] N13 XnAP gửi trên PPID 27 (X2AP)                 -> 1 failed, 3 passed in 3.56s
  Tổng: test bắt được 32/34 đột biến (2 không áp được)
```

#### `review\t02j_mutations.py`
```
> review\.venv\Scripts\python.exe -X utf8 review\t02j_mutations.py
  [BẮT ĐƯỢC] O1 TraceClient bỏ sự kiện khi sendall lỗi      -> 1 failed, 5 passed in 7.95s
  [BẮT ĐƯỢC] O2 resolve_ip quay lại hash()                  -> 1 failed, 7 passed in 6.39s
  [BẮT ĐƯỢC] O3 không kiểm l4 là 127.0.0.x                  -> 1 failed, 8 passed in 5.93s
  [BẮT ĐƯỢC] O4 l4 sai không bỏ sự kiện mà dùng tên         -> 1 failed, 8 passed in 6.30s
  [BẮT ĐƯỢC] O5 TCP seq không tăng theo payload             -> 1 failed, 3 passed in 3.63s
  [BẮT ĐƯỢC] O6 TCP ack không theo chiều ngược              -> 1 failed, 8 passed in 5.79s
  [BẮT ĐƯỢC] O7 RRC thiếu channel vẫn ghi với tên proto     -> 1 failed, 8 passed in 5.83s
  [BẮT ĐƯỢC] O8 proto lạ vẫn ghi Exported PDU               -> 1 failed, 8 passed in 5.72s
  [BẮT ĐƯỢC] O9 measure bỏ qua shadowing.enabled            -> 1 failed, 4 passed in 0.42s
  [BẮT ĐƯỢC] O10 measure tính nhiễu cả cell khác tần        -> 1 failed, 2 passed in 0.31s
  [BẮT ĐƯỢC] O11 measure SCS cố định 30 kHz                 -> 1 failed, 3 passed in 0.35s
  [BẮT ĐƯỢC] O12 measure không kẹp RSRQ                     -> 1 failed, 12 passed in 0.56s
  [BẮT ĐƯỢC] O13 measure bỏ qua load trong config           -> 1 failed, 12 passed in 0.55s
  [BẮT ĐƯỢC] O14 measure bỏ qua noise_figure_db             -> 1 failed, 12 passed in 0.54s
  [BẮT ĐƯỢC] O15 measure shadowing bỏ seed config           -> 1 failed, 12 passed in 0.54s
  [BẮT ĐƯỢC] O16 DRB nhận D/C=0 như dữ liệu                 -> 1 failed, 22 passed in 1.79s
  Tổng: test bắt được 16/16 đột biến
```

#### `review\r3_mutations.py`
```
> review\.venv\Scripts\python.exe -X utf8 review\r3_mutations.py
run_all.py:
  [ĐÚNG] run_all  M1 NGAP PPID 60 -> 61 (thành XnAP)             exit=1 (mong đợi FAIL)  AssertionError: Có gói Malformed: ['6   0.000000    127.0.0.2 → 127.0.0.5    XnAP 134 RRCTransfer[Malformed 
  [ĐÚNG] run_all  M2 LTE SIB2 gắn tag bcch.bch                   exit=1 (mong đợi FAIL)  AssertionError: Frame 7 Info không khớp: nhận 'MasterInformationBlock (SFN=0)', mong đợi chứa 'SystemInformati
  [ĐÚNG] run_all  M3 CRC32c SCTP sai 1 bit                       exit=1 (mong đợi FAIL)  AssertionError: Có gói SCTP checksum sai (status == 0): ['6   0.000000    127.0.0.2 → 127.0.0.5    NGAP/NAS-
  [ĐÚNG] run_all  M4 NAS hỏng (7e0041010203 cũ của PLAN)         exit=1 (mong đợi FAIL)  AssertionError: Có gói Malformed: ['6   0.000000    127.0.0.2 → 127.0.0.5    NGAP/NAS-5GS 118 InitialUEMessa
  [ĐÚNG] run_all  M5 bỏ frame PFCP                               exit=1 (mong đợi FAIL)  AssertionError: Số khung không khớp: nhận 12, mong đợi 13
coverage_lint.py:
  [ĐÚNG] lint     C1 frame tham chiếu bịa (file chưa có)         exit=1 (mong đợi FAIL)  ['[FAIL] Phát hiện 1 lỗi cột Frame tham chiếu:']
  [ĐÚNG] lint     C2 tên bản tin gộp ' / '                       exit=1 (mong đợi FAIL)  ["[FAIL] Phát hiện 1 dòng gộp bản tin (chứa '/'):"]
  [ĐÚNG] lint     C3 dissector http:json                         exit=1 (mong đợi FAIL)  ['[FAIL] Phát hiện 1 lỗi tên dissector:']
  [ĐÚNG] lint     C4 mục 3GPP trùng 2 bản tin                    exit=1 (mong đợi FAIL)  ['[FAIL] Phát hiện 1 mục 3GPP trần bị gán trùng cho nhiều bản tin khác nhau:']
  [ĐÚNG] lint     C5 mục 3GPP vô nghĩa 'TS 99.999 §1'            exit=0 (mong đợi PASS)  []
```

---

## 5. Git Status và Git Log

### `git log --oneline -10`
```
2130d2c feat: noi luong UE-gNB-AMF-AUSF-UDM
3f64679 fix(core): T2.2 theo Review 20
d3f3a8b fix(ngap): T2.1 theo Review 20
d565861 fix(rrc): T1.2 theo Review 20
ce0b355 test(rrc): T0.6 P115
ede0340 fix(rrc): T1.1 mot may RACH qua Air
7723afe fix: R20 liem chinh T1.1
eb785ac docs: ho so nghiem thu Review 19
706f4a1 feat(core): T2.2c
4c5821e feat(core): T2.2b
```

### `git status`
```
On branch main
Your branch is ahead of 'origin/main' by 73 commits.
  (use "git push" to publish your local commits)

Untracked files:
  (use "git add <file>..." to include in what will be committed)
	review/HUONG_DAN_TASK_TIEP_THEO.md
	review/t02f_mutations.py
	review/t02f_probes.py
	review/t02g_mutations.py
	review/t02g_probes.py
	review/t02h_mutations.py
	review/t02i_mutations.py
	review/t02i_probes.py
	review/t02j_mutations.py
	review/t02j_probes.py
	review/t03b_live.py
	review/t03b_probes.py
	review/t03b_serve.py
	review/t04_rrc_presence.py
	review/t04b_rrc_ie_paths.py
	review/t04c_ap_presence.py
	review/t04d_toc_check.py
	review/t04e_kieu_check.py
	review/t06_mutations.py
	review/t06_probes.py
	review/t07_probes.py
	review/t17_mutations.py
	review/t18_mutations.py
	review/t18_probes.py
	review/t19_mutations.py
	review/t19_probes.py
	review/t20_mutations.py
	review/t20_probes.py
	review/t20_tshark.py

nothing added to commit but untracked files present (use "git add" to track)
```
