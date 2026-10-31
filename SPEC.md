# SPEC.md — Đặc tả Yêu cầu Hệ thống Emu5G

---

## 1. Mục tiêu và Tầm nhìn Sản phẩm

### 1.1 Vấn đề thực tế
Học tập và nghiên cứu báo hiệu viễn thông thế hệ mới (5G SA và 4G LTE) thường gặp các rào cản lớn:
- **Thiết bị thật đắt đỏ và phức tạp:** Cần phần cứng vô tuyến chuyên dụng (gNB/eNB, SDR, USRP, SIM card vật lý, phòng lab RF shielded).
- **Hệ thống mã nguồn mở (Open5GS, srsRAN) nặng và khó cài đặt trên máy cá nhân:** Đòi hỏi nhân Linux đặc thù (SCTP kernel module, TUN/TAP, cấu hình IP mạng phức tạp), khó chạy trên máy tính Windows thông thường của sinh viên và kỹ sư.
- **Hệ thống giả lập mô phỏng thuần túy (Simulator) thiếu tính chân thực:** Các công cụ mô phỏng mức luồng thường chỉ in log dạng text hoặc dùng chuỗi giả định (fake hex), không tuân thủ cấu trúc nhị phân ASN.1 PER hay TLV chuẩn 3GPP, không thể kiểm tra chéo bằng bộ mổ xẻ gói tin công nghiệp (Wireshark / tshark).

### 1.2 Tầm nhìn Emu5G
**Emu5G** là hệ thống emulator báo hiệu 5G SA (kèm 4G LTE đối chiếu) viết bằng Python 3.12, chạy trên hệ điều hành Windows với nguyên tắc:
1. **Emulation thực tế (không simulation):** Mỗi thực thể mạng (UE, gNB, AMF, AUSF, UDM, SMF, UPF, eNB, MME, SGW, HSS) là **một tiến trình độc lập**, giao tiếp qua socket mạng thực tế.
2. **Mã hóa và Bảo mật chuẩn 3GPP 100%:** Bản tin được đóng gói theo ASN.1 PER (NR RRC, NGAP, LTE RRC, S1AP), TLV (5GS NAS, EPS NAS), GTP-U, PFCP, và REST/JSON cho SBI. Tính toán bảo mật thật: Milenage (TS 35.206/208), KDF (TS 33.501 Annex A), NIA2/NEA2 (AES-CMAC, AES-CTR).
3. **Mổ xẻ và kiểm thử chuyên nghiệp:** Mọi bản tin xuất ra file `trace.pcapng` chuẩn, khi mở bằng Wireshark/tshark được giải mã hoàn chỉnh đến từng bit/field, **tuyệt đối không có lỗi Malformed Packet**.
4. **Trực quan hóa sư phạm cho người học:** 
   - Sơ đồ tuần tự (Sequence Diagram) trực tiếp với định dạng chuẩn tài liệu (nền trắng, chữ đen, phông Times New Roman, dải giai đoạn, mũi tên đánh số).
   - Cây phân tích chi tiết từng trường thông tin (IE), hex thô tương ứng.
   - Giải thích tiếng Việt chuyên sâu cho các trường thông tin quan trọng kèm mục tham chiếu tài liệu chuẩn 3GPP tương ứng.
   - Chế độ "Đi từng bước" (Step-by-step) cho phép người học dừng lại ở từng bản tin để quan sát sự biến đổi trạng thái của cả UE và Core Network.

---

## 2. Đối tượng Người dùng và Tình huống Sử dụng

### 2.1 Đối tượng người dùng
- **Sinh viên, Giảng viên chuyên ngành Điện tử Viễn thông:** Dùng làm giáo cụ trực quan học môn Mạng Di động Căn bản và Nâng cao, Thông tin Vô tuyến.
- **Kỹ sư R&D, Kỹ sư Vận hành Khai thác mạng (NOC/SOC):** Nghiên cứu chi tiết các luồng báo hiệu (call flows), phân tích các tham số vô tuyến (MIB/SIB, UECapability, Measurement Report, Handover) và xử lý sự cố mạng (Root Cause Analysis).
- **Chuyên viên Kiểm thử Bảo mật Viễn thông:** Phân tích quy trình xác thực 5G-AKA, cơ chế chuyển tiếp khóa bảo mật (Key Derivation), bảo vệ toàn vẹn và mã hóa NAS/AS.

### 2.2 Tình huống sử dụng chính (Use Cases)
1. **Quan sát toàn trình Đăng ký ban đầu (Initial Registration):** Chạy một lệnh, theo dõi tuần tự bản tin từ phát quảng bá cell, chọn cell, RACH Msg1-4, thiết lập RRC, xác thực 5G-AKA qua AUSF/UDM, bảo mật NAS/AS, trao đổi năng lực UE, tới khi hoàn tất đăng ký.
2. **Khám phá cấu trúc gói tin chuyên sâu:** Bấm vào bất kỳ bản tin nào trên sơ đồ để xem cây giải mã chi tiết, đối chiếu hex thô, đọc định nghĩa và ý nghĩa tham số bằng tiếng Việt (ví dụ: `q-RxLevMin`, `s-NSSAI`, `5G-GUTI`, `ABBA`, `Kgnb`).
3. **Thực nghiệm kênh truyền và chọn lại Cell:** Di chuyển UE trên giao diện trực quan, quan sát biểu đồ RSRP/RSRQ/SINR thay đổi theo khoảng cách, chứng kiến tiêu chuẩn S (S-criterion) và tiêu chuẩn R (R-criterion) kích hoạt việc chọn lại cell hoặc chuyển giao (Handover).
4. **Tiêm lỗi và nghiên cứu Timer 3GPP:** Cố tình cấu hình sai khóa K, làm lệch bộ đếm SQN, hoặc chặn bắt bản tin để quan sát các timer NAS (T3510, T3512, T3550...) đếm ngược và phát lại bản tin đúng số lần quy định.
5. **So sánh trực tiếp kiến trúc 5G SA vs 4G LTE:** Chạy kịch bản 4G Attach / TAU / Detach / VoLTE để so sánh sự tiến hóa về cấu trúc bản tin (S1AP vs NGAP, EPS NAS vs 5GS NAS, S6a Diameter vs SBI HTTP/2).

---

## 3. Phạm vi Chức năng (Functional Scope)

### 3.1 Mô hình Vô tuyến (Radio Modeling for Signaling Triggering)
- **Mục tiêu:** Sinh số đo thực tế để điều khiển luồng báo hiệu RRC/NAS, không mô phỏng dạng sóng hay xử lý tín hiệu số (DSP).
- **Khai báo Cell cấu hình:** RAT (NR/E-UTRA), Band, Tần số trung tâm (NR-ARFCN / EARFCN), Băng thông (MHz), Subcarrier Spacing (SCS: 15/30 kHz), Physical Cell ID (PCI), TAC, Tọa độ không gian (x, y), Hướng anten (Azimuth), Công suất phát (Tx Power).
- **Động học UE:** UE có tọa độ ban đầu và lộ trình di chuyển (tốc độ, hướng đi, các mốc thời gian).
- **Tính toán suy hao và thông số kênh:**
  - Suy hao đường truyền $PL$ theo mô hình 3GPP TR 38.901 UMa (Urban Macro) rút gọn cho môi trường Line-of-Sight (LOS) và Non-Line-of-Sight (NLOS).
  - Thành phần fading bóng râm (Log-normal Shadowing) có tương quan không gian.
  - RSRP thu nhận tại UE từ các cell phục vụ và cell lân cận.
  - RSRQ và SINR tính toán dựa trên mức độ giao thoa và tải lưu lượng của các cell.
- **Các thuật toán vô tuyến được kích hoạt:**
  - Tiêu chuẩn lựa chọn Cell (S-criterion: $S_{rxlev} > 0$ và $S_{qual} > 0$).
  - Tiêu chuẩn chọn lại Cell (R-criterion: $R_s$, $R_n$, mức ưu tiên tần số, độ trễ $T_{reselection}$, độ trễ ngưỡng $Q_{hyst}$).
  - Cấu hình đo lường và phát hiện sự kiện chuyển giao: A1, A2, A3, A4, A5, A6 (NR) và B1, B2 (Inter-RAT sang LTE) với các tham số Offset, Hysteresis, Time-To-Trigger (TTT), bộ lọc L3 Filter ($k$).
  - Giám sát liên kết vô tuyến (RLM): Đếm mất đồng bộ Out-of-sync ($N_{310}$), khởi động timer $T_{310}$, phát hiện sự cố vô tuyến (RLF).

---

### 3.2 Danh mục Kịch bản 5G SA

#### Story 0 (P1): Phát quảng bá, Dò Cell, Chọn PLMN và Chọn Cell
- **Sự kiện vật lý:** Phát hiện PSS/SSS ($N_{ID}^{(1)}, N_{ID}^{(2)} \rightarrow \text{PCI} = 3 N_{ID}^{(1)} + N_{ID}^{(2)}$), giải mã PBCH giải phóng thông tin chỉ số SSB và SFN.
- **Bản tin MIB (BCCH-BCH):** Chứa `systemFrameNumber`, `subCarrierSpacingCommon`, `ssb-SubcarrierOffset`, `dmrs-TypeA-Position`, `pdcch-ConfigSIB1`, `cellBarred`, `intraFreqReselection`.
- **Bản tin SIB1 (BCCH-DL-SCH):** 
  - `cellSelectionInfo`: `q-RxLevMin`, `q-QualMin`.
  - `cellAccessRelatedInfo`: Danh sách PLMN, TAC, `cellIdentity`.
  - `si-SchedulingInfo`: Thông tin định thời SIB2..SIB5.
  - `servingCellConfigCommonSIB`: Cấu hình mẫu TDD, `RACH-ConfigCommon`.
  - `ue-TimersAndConstants`: $T_{300}, T_{301}, T_{310}, N_{310}, T_{311}, N_{311}, T_{319}$.
  - `uac-BarringInfo`: Kiểm soát nghẽn truy nhập hợp nhất.
- **Các bản tin SIB khác:** SIB2 (chọn lại cell cùng tần số), SIB3 (khác tần số), SIB4 (khác hệ thống E-UTRA), SIB5.
- **Sự kiện tính toán:** Thể hiện rõ ràng từng bước tính tiêu chuẩn S trên sơ đồ tuần tự.

#### Story 1 (P1): Truy nhập ngẫu nhiên (RACH) và Thiết lập RRC
- **Thủ tục RACH 4 bước:**
  - **Msg1:** UE phát Preamble ngẫu nhiên trên tài nguyên PRACH, tính toán RA-RNTI.
  - **Msg2 (RAR):** gNB gửi MAC RAR chứa Timing Advance (TA), Uplink Grant, và Temporary C-RNTI (TC-RNTI).
  - **Msg3 (RRCSetupRequest):** UE truyền trên UL-CCCH chứa `ue-Identity` (ngẫu nhiên 39-bit hoặc S-TMSI) và `establishmentCause` (`mo-Signalling`, `mo-Data`, ...).
  - **Msg4 (RRCSetup + Contention Resolution):** gNB gửi RRCSetup trên DL-CCCH cấu hình SRB1, gán C-RNTI chính thức, kèm Contention Resolution Identity MAC CE giải quyết tranh chấp.
- **RRCSetupComplete:** UE phản hồi trên UL-DCCH chứa `selectedPLMN-Identity`, `registeredAMF`, `s-NSSAI-List`, và đóng gói bản tin NAS đầu tiên (`dedicatedNAS-Message`).
- **Nhánh từ chối (RRCReject):** Xử lý trường hợp mạng quá tải gửi RRCReject kèm tham số `waitTime`.

#### Story 2 (P1): Thủ tục Đăng ký (5G Registration & Security)
- **NGAP InitialUEMessage:** gNB chuyển tiếp bản tin NAS đến AMF qua giao diện N2, mang theo `RAN-UE-NGAP-ID`, `NAS-PDU`, `UserLocationInformation` (NR-CGI + TAI), và `RRCEstablishmentCause`.
- **Registration Request:** Chứa Registration Type (`Initial registration`), ngKSI, định danh thuê bao (SUCI bảo mật mã hóa bằng khóa công khai hoặc 5G-GUTI), `UE Security Capability` (thuật toán mã hóa/toàn vẹn hỗ trợ), và `Requested NSSAI`.
- **Identity Request / Response:** Lấy SUCI/SUPI nếu chưa nhận diện được.
- **SBI Xác thực (Nausf_UEAuthentication / Nudm_UEAuthentication_Get):** AMF gọi AUSF, AUSF gọi UDM giải mã SUCI $\rightarrow$ SUPI và sinh Authentication Vector (5G-AKA: RAND, AUTN, XRES*, $K_{AUSF}$, $K_{SEAF}$).
- **Authentication Request / Response:** AMF gửi RAND, AUTN, ngKSI, ABBA tới UE. UE chạy Milenage kiểm tra AUTN, sinh RES* và phái sinh khóa. Xử lý phân nhánh lỗi: MAC Failure, Synch Failure (kèm AUTS để đồng bộ lại SQN), Auth Reject.
- **NAS Security Mode Command / Complete:** AMF kích hoạt bảo mật NAS, gửi thuật toán chọn lựa (128-NIA2/NEA2), UE xác thực MAC, mã hóa container gửi IMEISV.
- **Nudm_UECM_Registration & Nudm_SDM:** AMF đăng ký quản lý ngữ cảnh thuê bao và tải thông tin đăng ký dịch vụ (Subscription Data) từ UDM.
- **NGAP InitialContextSetupRequest:** AMF gửi gNB cấu hình an ninh AS, $K_{gNB}$, GUAMI, Allowed NSSAI, và đóng gói `Registration Accept`.
- **Trao đổi Năng lực UE (UE Capability Transfer):**
  - gNB gửi `UECapabilityEnquiry` (yêu cầu năng lực `nr`, `eutra-nr`).
  - UE phản hồi `UECapabilityInformation` mô phỏng điện thoại thực tế (băng n41, n78, b1, b3, b8, b28; tổ hợp CA, power class 3, featureSets, pdcp-Parameters, ROHC).
  - gNB thông báo cho AMF qua NGAP `UERadioCapabilityInfoIndication`.
- **Bảo mật AS và Hoàn tất Ngữ cảnh:**
  - RRC `SecurityModeCommand` / `SecurityModeComplete` (kích hoạt bảo vệ toàn vẹn và mã hóa trên vô tuyến).
  - RRC `RRCReconfiguration` (cấu hình SRB2, đo lường vô tuyến `measConfig`, cấu hình tế bào con) / `RRCReconfigurationComplete`.
  - gNB phản hồi AMF bằng NGAP `InitialContextSetupResponse`.
- **Registration Accept / Complete:** UE nhận 5G-GUTI mới, danh sách TAI hợp lệ, Allowed NSSAI, chu kỳ Periodic Registration Timer ($T_{3512}$), thông tin hỗ trợ thoại IMS VoPS. UE xác nhận bằng `Registration Complete`.

#### Story 3 (P2): Thiết lập Phiên dữ liệu (PDU Session Establishment & User Plane)
- **Yêu cầu từ UE:** UE gửi bản tin NAS `PDU Session Establishment Request` (chứa PDU Session ID, PTI, PDU Type IPv4, SSC Mode, DNN `internet`, S-NSSAI) đóng gói trong `UL NAS Transport`.
- **Giao tiếp SBI Core:** AMF điều phối sang SMF (`Nsmf_PDUSession_CreateSMContext`), SMF truy vấn chính sách từ PCF (`Npcf_SMPolicyControl`).
- **Giao diện N4 (PFCP giữa SMF và UPF):**
  - `PFCP Association Setup Request / Response`.
  - `PFCP Session Establishment Request / Response` cài đặt các quy tắc xử lý gói tin: PDR (Packet Detection Rule), FAR (Forwarding Action Rule), QER (QoS Enforcement Rule), URR (Usage Report Rule).
- **Cấu hình Vô tuyến N2/Uu:**
  - AMF gửi NGAP `PDUSessionResourceSetupRequest` chứa thông tin TEID Uplink của UPF, QoS Flow Identifier (QFI), 5QI, Session AMBR, và `PDU Session Establishment Accept`.
  - gNB gửi RRC `RRCReconfiguration` thiết lập DRB (Data Radio Bearer) và lớp ánh xạ SDAP (Service Data Adaptation Protocol).
  - UE phản hồi `RRCReconfigurationComplete`, gNB gửi NGAP `PDUSessionResourceSetupResponse` (chứa TEID Downlink của gNB).
- **Mặt bằng Người dùng (User Plane):** Gói tin người dùng (ICMP ping) được đóng gói trong GTP-U trên giao diện N3 có kèm Extension Header QFI.
- **Sửa đổi và Giải phóng Phiên:** Thủ tục PDU Session Modification và PDU Session Release.

#### Story 4 (P2): Trạng thái Nghỉ, Đánh thức và Tìm gọi (Idle, Inactive, Service Request, Paging)
- **Giải phóng Ngữ cảnh do Không hoạt động:** Hết bộ đếm thời gian rảnh rỗi $\rightarrow$ gNB gửi NGAP `UEContextReleaseRequest` $\rightarrow$ AMF gửi `UEContextReleaseCommand` $\rightarrow$ gNB gửi RRC `RRCRelease` đưa UE về `CM-IDLE` $\rightarrow$ gNB gửi `UEContextReleaseComplete`.
- **Chế độ RRC Inactive:** RRC `RRCRelease` mang thông tin `suspendConfig` (chứa I-RNTI, RNA, chu kỳ paging vô tuyến), UE chuyển sang `RRC_INACTIVE`. Khi có dữ liệu mới, UE dùng `RRCResumeRequest` $\rightarrow$ `RRCResume` $\rightarrow$ `RRCResumeComplete` để phục hồi kết nối nhanh không cần đi qua Core.
- **Thủ tục Tìm gọi (Paging):**
  - UPF nhận gói tin đường xuống khi UE đang ở trạng thái Idle $\rightarrow$ UPF gửi `PFCP Session Report Request` báo cho SMF $\rightarrow$ SMF gửi `Namf_Communication_N1N2MessageTransfer` tới AMF.
  - AMF gửi NGAP `Paging` tới các gNB trong vùng đăng ký.
  - gNB phát RRC `Paging` trên kênh PCCH tương ứng Frame và Subframe được tính từ 5G-S-TMSI.
  - UE nhận bản tin Paging, khởi tạo thủ tục RACH với cause `mt-Access`, thiết lập RRC và gửi bản tin NAS `Service Request`.
  - Mạng khôi phục kênh truyền dữ liệu và phản hồi `Service Accept`.

#### Story 5 (P2): Tính Di động (Handover & Registration Update)
- **Đo lường vô tuyến:** UE nhận cấu hình sự kiện đo lường A3 (lân cận tốt hơn phục vụ theo độ lệch Offset + Hysteresis trong khoảng thời gian TTT) $\rightarrow$ UE gửi `MeasurementReport`.
- **Handover qua giao diện Xn (gNB $\rightarrow$ gNB):**
  - Source gNB gửi `HandoverRequest` sang Target gNB qua XnAP; Target gNB chấp thuận bằng `HandoverRequestAcknowledge`.
  - Source gNB gửi RRC `RRCReconfiguration` (mang thông tin `reconfigurationWithSync`) điều khiển UE đồng bộ sang Target cell.
  - Chuyển giao trạng thái đếm số hiệu gói tin (`SN Status Transfer`) và chuyển tiếp dữ liệu mặt bằng người dùng (Data Forwarding).
  - Target gNB gửi NGAP `PathSwitchRequest` lên AMF để cập nhật đường dẫn đường xuống tại UPF; AMF phản hồi `PathSwitchRequestAcknowledge`.
  - Target gNB thông báo Source gNB giải phóng tài nguyên cũ (`UEContextRelease`).
- **Handover qua giao diện N2 (qua Core AMF):** Thực hiện đầy đủ chuỗi bản tin `HandoverRequired` $\rightarrow$ `HandoverRequest` $\rightarrow$ `HandoverRequestAcknowledge` $\rightarrow$ `HandoverCommand` $\rightarrow$ `HandoverNotify`.
- **Cập nhật Vùng đăng ký:** Thủ tục `Mobility Registration Update` khi đổi vùng TAI và `Periodic Registration Update` theo chu kỳ timer $T_{3512}$.

#### Story 6 (P2): Xử lý Sự cố, Bộ đếm Thời gian và Rời mạng
- **Sự cố Liên kết Vô tuyến (Radio Link Failure - RLF):** Mất đồng bộ liên tiếp chạm ngưỡng $N_{310}$, timer $T_{310}$ hết hạn $\rightarrow$ UE kích hoạt tìm kiếm cell và gửi `RRCReestablishmentRequest` $\rightarrow$ gNB phản hồi `RRCReestablishment` $\rightarrow$ `RRCReestablishmentComplete`.
- **Từ chối từ Mạng theo Mã Nguyên nhân (Cause Codes):** Xử lý chi tiết các mã nguyên nhân chuẩn hóa 3GPP (như `#3 Illegal UE`, `#7 5GS services not allowed`, `#11 PLMN not allowed`, `#27 N1 mode not allowed`).
- **Mô phỏng đầy đủ các Timer NAS chuẩn hóa:**
  - $T_{3510}$ (Registration Request $\rightarrow$ Accept/Reject).
  - $T_{3512}$ (Periodic Registration Update).
  - $T_{3517}$ (Service Request).
  - $T_{3550}$ (Registration Accept $\rightarrow$ Complete tại AMF).
  - $T_{3560}$ (Authentication/Security Mode Command $\rightarrow$ Complete tại AMF).
  - Xử lý phát lại đúng số lần tối đa (4 lần) trước khi phá hủy ngữ cảnh.
- **Hủy Đăng ký (Deregistration):** Rời mạng do UE chủ động (Tắt nguồn switch-off hoặc Deregistration thông thường) và hủy đăng ký do mạng cưỡng chế.

#### Story 8 (P3): Dịch vụ Thoại 5G (VoNR & EPS Fallback)
- Đăng ký máy chủ IMS: SIP `REGISTER` $\rightarrow$ `401 Unauthorized` (kèm xác thực IMS-AKA) $\rightarrow$ `REGISTER` $\rightarrow$ `200 OK`.
- Thiết lập cuộc gọi thoại VoNR: Kích hoạt QoS Flow chuyên dụng 5QI = 1 (Conversational Voice).
- EPS Fallback: Chuyển giao hướng mạng hoặc chuyển hướng (Redirection) cuộc gọi về mạng 4G LTE khi 5G chưa hỗ trợ thoại vô tuyến tại cell hiện tại.

---

### 3.3 Danh mục Kịch bản 4G LTE Đối chiếu (Story 7 - P2)

- **L0: Phát quảng bá và Chọn Cell LTE:**
  - MIB LTE (`dl-Bandwidth`, `phich-Config`, `systemFrameNumber`).
  - SIB1 LTE (PLMN, TAC, `cellIdentity`, `q-RxLevMin`, `freqBandIndicator`, `schedulingInfoList`).
  - SIB2 LTE (RACH, `defaultPagingCycle`, $T_{300}/T_{301}/T_{310}/N_{310}$).
  - SIB3, SIB4, SIB5 LTE (quy tắc chọn lại cell).
- **L1: Truy nhập Vô tuyến LTE:** RACH Msg1-4, `RRCConnectionRequest`, `RRCConnectionSetup`, `RRCConnectionSetupComplete`, `RRCConnectionReject`.
- **L2: Thủ tục Đính kèm Toàn trình (Attach Procedure):**
  - UE gửi `Attach Request` lồng `PDN Connectivity Request`.
  - eNB gửi S1AP `InitialUEMessage` tới MME.
  - MME tương tác HSS qua giao diện S6a (Diameter `AIR/AIA` để lấy EPS-AKA vector, `ULR/ULA` để cập nhật vị trí).
  - `Authentication Request / Response` (EPS-AKA tính toán theo Milenage).
  - NAS `Security Mode Command / Complete`.
  - ESM `Information Request / Response`.
  - MME tương tác S-GW qua S11 bằng GTPv2-C (`Create Session Request / Response`), S-GW tương tác P-GW qua S5.
  - S1AP `InitialContextSetupRequest` mang `Attach Accept` và `Activate Default EPS Bearer Context Request`.
  - Trao đổi năng lực `UECapabilityEnquiry` / `UECapabilityInformation` (chuẩn LTE/NR) $\rightarrow$ S1AP `UECapabilityInfoIndication`.
  - RRC `SecurityModeCommand / Complete`, `RRCConnectionReconfiguration / Complete`.
  - eNB gửi S1AP `InitialContextSetupResponse`.
  - UE gửi `Attach Complete` + `Activate Default EPS Bearer Context Accept`.
- **L3: Yêu cầu Dịch vụ và Tìm gọi (Service Request & Paging 4G):**
  - UE gửi bản tin ngắn `Service Request` (4 bytes).
  - Downlink Data Notification (DDN) từ S-GW sang MME.
  - S1AP `Paging` và RRC `Paging` (S-TMSI, Paging Frame / Paging Occasion tính theo $\text{IMSI} \pmod{1024}$).
- **L4: Cập nhật Vùng theo dõi (TAU - Tracking Area Update):**
  - TAU không đổi S-GW và TAU có chuyển đổi S-GW.
  - Giao tiếp giữa các MME qua giao diện S10 (`Context Request / Response / Acknowledge`).
- **L5: Hủy đính kèm (Detach 4G):** UE Detach hoặc Network Detach.
- **L6: Chuyển giao 4G (X2 & S1 Handover):**
  - X2 Handover: `HandoverRequest`, `HandoverRequestAcknowledge`, `mobilityControlInfo`, `SN Status Transfer`, `Path Switch Request`.
  - S1 Handover khi không có liên kết X2 trực tiếp.
  - Cấu hình khoảng trống đo lường (Measurement Gap gp0 / gp1).
- **L7: Thoại qua LTE (VoLTE):**
  - Thiết lập kênh mang chuyên dụng QCI = 1 (Dedicated Bearer).
  - Luồng tín hiệu cuộc gọi SIP đầy đủ: `INVITE` $\rightarrow$ `183 Session Progress` $\rightarrow$ `PRACK` $\rightarrow$ `200 OK (PRACK)` $\rightarrow$ `UPDATE` $\rightarrow$ `200 OK (UPDATE)` $\rightarrow$ `180 Ringing` $\rightarrow$ `200 OK (INVITE)` $\rightarrow$ `ACK`.
  - Kết thúc cuộc gọi (`BYE` $\rightarrow$ `200 OK`) và thu hồi Dedicated Bearer.

---

## 4. Yêu cầu Phi chức năng và Tiêu chí Đo lường (Measurable Criteria)

| Tiêu chí | Ngưỡng định lượng | Phương pháp đo lường / Công cụ kiểm chứng |
| :--- | :--- | :--- |
| **Tính chuẩn xác mã hóa** | $0$ gói tin lỗi (`0 packets`) | `tshark -r trace.pcapng -Y "_ws.malformed"` trả về rỗng. |
| **Tốc độ thực thi Story 1** | Dưới $3.0$ giây ($< 3\text{ s}$) | Đo thời gian chạy tự động từ lúc bật hệ thống đến khi nhận `Registration Complete`. |
| **Độ phủ giải mã trực quan** | $100\%$ bản tin | Mọi bản tin hiển thị trên Sequence Diagram đều có cây giải mã ASN.1/TLV đầy đủ và bảng hex tương ứng. |
| **Độ phủ giải thích tiếng Việt** | $\ge 90\%$ các trường chính | Kiểm tra chéo file từ điển ngữ nghĩa `data/explanations_*.json` đối với tất cả IE bắt buộc trong chuẩn 3GPP. |
| **Độ chính xác thuật toán mật mã** | $100\%$ trùng khớp Test Vectors | Kiểm thử tự động qua toàn bộ vector mẫu chuẩn: Milenage (3GPP TS 35.208 Test Sets 1–6), KDF (3GPP TS 33.501 Annex A), NIA2/NEA2. |
| **Độ ổn định hệ thống đa tiến trình** | $100\%$ không treo / deadlock | Kịch bản 2 UE chạy song song không xung đột; reset trạng thái sạch sẽ giữa các lần chạy liên tiếp; tắt bất kỳ tiến trình nào các bên còn lại đều ghi nhận timeout/disconnect có log rõ ràng. |
| **Độ bao phủ kiểm thử tự động** | Toàn bộ xanh (`100% pass`) | Chạy bộ test tự động bằng lệnh `pytest` trên môi trường Windows. |
| **Khởi chạy hệ thống một lệnh** | 1 dòng lệnh duy nhất | `python run.py --scenario registration` khởi chạy đồng bộ toàn bộ cụm tiến trình và giao diện web. |

---

## 5. Ranh giới và Giới hạn (Out of Scope)
- Không bao gồm tầng vật lý vô tuyến thực (sóng điện từ RF, anten phần cứng, DSP, mã hóa kênh LDPC/Polar, điều chế QAM, mô phỏng lỗi khối BLER thời gian thực).
- Thủ tục RACH được mô phỏng ở mức trao đổi bản tin logic MAC (Preamble Msg1, MAC RAR Msg2, Msg3, Msg4 Contention Resolution CE).
- Không đo kiểm hiệu năng thông lượng tối đa (Gbps) của mạng thương mại; hệ thống tập trung hoàn toàn vào tính chân thực của **thủ tục báo hiệu (Control Plane Signaling)**.
