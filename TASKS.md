# TASKS.md — Kế hoạch Thực hiện Chi tiết theo Phụ thuộc

---

## Nguyên tắc Thực hiện và Định nghĩa Hoàn thành
- Mỗi task được xếp theo **quan hệ phụ thuộc chặt chẽ**: không được đảo lộn thứ tự thực hiện.
- Mỗi task ghi rõ **Lý do phải đứng trước task sau**, **Điều kiện nghiệm thu đo được**, và **Lệnh test cụ thể**.
- Khi hoàn thành một task: cập nhật mục "Trạng thái" ở đầu `README.md`, commit git, sau đó mới chuyển sang task tiếp theo.
- Sau khi hoàn thành một Story: tạo file `REVIEW_REQUEST.md` (bao gồm lệnh chạy, lệnh test, output đo thật dán nguyên văn) và dừng chờ reviewer Claude nghiệm thu.

---

## Giai đoạn 0: Nền tảng Hạ tầng, Thư viện Mật mã, Bộ thu Vết và Xuất PCAPNG

### Task 0.1: Xây dựng Module Mật mã Viễn thông Chuẩn hóa (Milenage & KDF)
- **Mô tả:** Xây dựng module `emu5g/crypto/milenage.py` và `emu5g/crypto/kdf.py` thuần Python sử dụng `cryptography` (AES-ECB, AES-CMAC, HMAC-SHA256), loại bỏ hoàn toàn sự phụ thuộc vào trình biên dịch C (MSVC) trên Windows.
- **Lý do phải đứng trước task sau:** Toàn bộ quá trình xác thực 5G-AKA (Story 2) và EPS-AKA (Story 7) phụ thuộc vào vector sinh ra từ Milenage và các khóa phái sinh ($K_{AUSF}, K_{SEAF}, K_{AMF}, K_{NASint}, K_{NASenc}, K_{gNB}$).
- **Điều kiện nghiệm thu đo được:**
  - Vượt qua 100% vector thử chuẩn trong 3GPP TS 35.208 (Test Sets 1 đến 6).
  - Vượt qua vector thử KDF trong 3GPP TS 33.501 Annex A.
  - Phái sinh khóa $K_{NASint}, K_{NASenc}$ khớp chính xác với chuẩn.
- **Lệnh test:** `pytest tests/test_crypto.py -v`

---

### Task 0.2: Xây dựng Bộ thu Vết Trung tâm và Đóng gói PCAPNG Không Lỗi
- **Mô tả:** Xây dựng tiến trình `emu5g/collector/collector.py` nhận sự kiện trace JSON qua TCP cổng 9999, ghi file nhật ký `trace.jsonl` và file `trace.pcapng`. Khi nhận bản tin NGAP/S1AP, tự động đóng gói qua khung Ethernet + IPv4 + SCTP DATA chunk (PPID 60 cho NGAP, PPID 18 cho S1AP); khung RRC đóng gói qua GSMTAP (port 4729).
- **Lý do phải đứng trước task sau:** Các tiến trình NF cần bộ thu hoạt động sẵn để đẩy vết; tshark cần file pcapng để kiểm tra điều kiện tiên quyết không có gói lỗi `_ws.malformed`.
- **Điều kiện nghiệm thu đo được:**
  - Collector khởi động và nhận sự kiện từ nhiều kết nối TCP song song.
  - Xuất ra file `trace.pcapng` hợp lệ.
  - Lệnh `tshark -r trace.pcapng -Y _ws.malformed` trả về đúng 0 gói tin.
- **Lệnh test:** `pytest tests/test_collector_pcap.py -v`

---

### Task 0.3: Xây dựng Web Dashboard và Cơ chế "Đi từng bước" (Step-by-step)
- **Mô tả:** Xây dựng máy chủ web (`emu5g/web/app.py` cổng 8080) phục vụ giao diện người dùng:
  - Sơ đồ tuần tự trực quan (phông Times New Roman, chữ đen nền trắng, dải tiêu đề giai đoạn, mũi tên đánh số).
  - Kết nối WebSocket nhận luồng sự kiện trực tiếp từ Collector.
  - Nút điều khiển "Đi từng bước" (Next Step) gửi tín hiệu tiếp tục qua WebSocket.
  - Hỗ trợ xuất sơ đồ ra định dạng SVG và PNG.
- **Lý do phải đứng trước task sau:** Người học cần giao diện trực quan ngay từ Story 0 để quan sát dò cell và tính toán tiêu chuẩn S.
- **Điều kiện nghiệm thu đo được:**
  - Truy cập `http://localhost:8080` hiển thị giao diện sơ đồ chuẩn thiết kế.
  - Chế độ step-by-step dừng lại trước mỗi bản tin và chỉ tiếp tục khi nhận lệnh Next.
  - Xuất file `.svg` và `.png` thành công.
- **Lệnh test:** `pytest tests/test_web_server.py -v`

---

### Task 0.4: Xây dựng Từ điển Giải thích Tiếng Việt và Mục Tham chiếu 3GPP
- **Mô tả:** Xây dựng cấu trúc dữ liệu JSON tách biệt `data/explanations_5g.json` và `data/explanations_4g.json` chứa định nghĩa, ý nghĩa thực tế và mục tham chiếu tiêu chuẩn 3GPP (TS 38.331, TS 38.304, TS 24.501, TS 38.413...). Tích hợp API tra cứu nhanh theo tên trường thông tin (IE).
- **Lý do phải đứng trước task sau:** Đảm bảo nguyên tắc không viết cứng (hardcode) văn bản giải thích trong mã nguồn logic của các tiến trình NF.
- **Điều kiện nghiệm thu đo được:**
  - 100% các bản tin trong Story 0, 1, 2 có từ điển tiếng Việt tương ứng.
  - $\ge 90\%$ các trường bắt buộc (Mandatory IEs) có diễn giải chi tiết kèm mã điều mục 3GPP.
- **Lệnh test:** `pytest tests/test_dictionary_coverage.py -v`

---

## Giai đoạn 1: Story 0 — Mô hình Vô tuyến, Quảng bá và Chọn Cell

### Task 0.5: Xây dựng Mô hình Vô tuyến (Radio Propagation & Measurement Engine)
- **Mô tả:** Xây dựng module `emu5g/radio/channel.py` tính toán suy hao đường truyền (TR 38.901 UMa rút gọn), shadowing log-normal, RSRP, RSRQ, SINR theo tọa độ UE và các cell cấu hình.
- **Lý do phải đứng trước task sau:** Dò cell, chọn cell (Story 0) và đo lường chuyển giao (Story 5) cần số đo RSRP/RSRQ thực tế để tính tiêu chuẩn S và sự kiện A3.
- **Điều kiện nghiệm thu đo được:**
  - UE ở tọa độ gần cell (50m) tính ra RSRP cao ($\approx -70\text{ dBm}$), ở xa (1000m) tính ra RSRP thấp ($\approx -110\text{ dBm}$).
  - Giao diện web vẽ biểu đồ đường cong RSRP theo thời gian.
- **Lệnh test:** `pytest tests/test_radio_model.py -v`

---

### Task 0.6: Phát Quảng bá MIB, SIB1..5 và Lựa chọn Cell (Tiêu chuẩn S)
- **Mô tả:** 
  - gNB định kỳ phát quảng bá MIB (`BCCH-BCH`), SIB1 (`BCCH-DL-SCH`) chứa `cellSelectionInfo` (`q-RxLevMin = -120 dBm`), TAC, PLMN 001-01, và SIB2..5.
  - UE thu nhận, quét các tần số NR-ARFCN, tính tiêu chuẩn $S_{rxlev} > 0$, chọn ra cell phù hợp nhất (Suitable Cell) và ghi nhận trạng thái cắm trại (Camped Normally).
  - Từng bước tính toán tiêu chuẩn S được phát sự kiện lên sơ đồ tuần tự.
- **Lý do phải đứng trước task sau:** UE chỉ có thể khởi tạo thủ tục RACH (Story 1) sau khi đã chọn được cell phục vụ và thu thập thông số `RACH-ConfigCommon` từ SIB1.
- **Điều kiện nghiệm thu đo được:**
  - Bản tin MIB, SIB1 được mã hóa UPER chuẩn bằng `pycrate`.
  - Wireshark giải mã MIB, SIB1 không có lỗi `_ws.malformed`.
  - Sơ đồ tuần tự hiển thị trực quan các bước tính toán $S_{rxlev}$.
- **Lệnh test:** `pytest tests/test_story0_broadcast.py -v`

---

## Giai đoạn 2: Story 1 — Truy nhập Ngẫu nhiên (RACH) và RRC

### Task 1.1: Thủ tục RACH 4 bước (Msg1 đến Msg4) và Tranh chấp
- **Mô tả:** Xây dựng tương tác giữa tiến trình UE và gNB:
  - Msg1: UE phát Preamble (RA-RNTI).
  - Msg2: gNB phản hồi MAC RAR (Timing Advance, UL Grant, TC-RNTI).
  - Msg3: UE gửi `RRCSetupRequest` (UL-CCCH) với `ue-Identity` và `establishmentCause`.
  - Msg4: gNB gửi `RRCSetup` (DL-CCCH) mang cấu hình SRB1 và Contention Resolution MAC CE.
  - Xử lý trường hợp từ chối `RRCReject` với `waitTime`.
- **Lý do phải đứng trước task sau:** Bản tin NAS `Registration Request` bắt buộc phải được đóng gói trong bản tin `RRCSetupComplete` trên kênh SRB1 vừa thiết lập.
- **Điều kiện nghiệm thu đo được:**
  - Msg1-Msg4 chạy hoàn tất, UE chuyển sang trạng thái `RRC_CONNECTED`.
  - `tshark -r trace.pcapng -Y "nr-rrc.rrcSetupRequest or nr-rrc.rrcSetup"` giải mã thành công 100%.
- **Lệnh test:** `pytest tests/test_story1_rach_rrc.py -v`

---

### Task 1.2: Hoàn tất Thiết lập RRC (RRCSetupComplete mang NAS)
- **Mô tả:** UE gửi `RRCSetupComplete` (UL-DCCH) chứa `selectedPLMN-Identity`, `registeredAMF`, và `dedicatedNAS-Message` sẵn sàng chuyển tiếp sang mạng lõi.
- **Lý do phải đứng trước task sau:** gNB dựa vào `RRCSetupComplete` để trích xuất NAS-PDU và thiết lập kết nối NGAP N2 với AMF.
- **Điều kiện nghiệm thu đo được:**
  - Bản tin `RRCSetupComplete` được mã hóa UPER chuẩn.
  - Wireshark mổ xẻ thấy rõ trường `dedicatedNAS-Message`.
- **Lệnh test:** `pytest tests/test_story1_rrc_complete.py -v`

---

## Giai đoạn 3: Story 2 — Đăng ký 5G SA (Registration & Security)

### Task 2.1: Thiết lập Giao diện N2 NGAP và InitialUEMessage
- **Mô tả:** gNB kết nối với AMF qua N2 (TCP 38412), gửi `NGSetupRequest`, nhận `NGSetupResponse`. Khi nhận `RRCSetupComplete` từ UE, gNB tạo `InitialUEMessage` (Procedure Code 15) chuyển tiếp NAS-PDU lên AMF.
- **Lý do phải đứng trước task sau:** AMF chỉ có thể khởi động thủ tục nhận thực sau khi nhận được bản tin `InitialUEMessage` mang `Registration Request`.
- **Điều kiện nghiệm thu đo được:**
  - `NGSetupRequest` và `InitialUEMessage` được mã hóa APER chuẩn.
  - Collector ghi nhận khung SCTP PPID 60 hợp lệ, tshark giải mã đúng NGAP.
- **Lệnh test:** `pytest tests/test_story2_ngap_init.py -v`

---

### Task 2.2: Giao tiếp SBI Mạng lõi và Xác thực 5G-AKA
- **Mô tả:** 
  - AMF gọi AUSF qua REST/JSON (`Nausf_UEAuthentication`).
  - AUSF gọi UDM (`Nudm_UEAuthentication_Get`) để giải mã SUCI $\rightarrow$ SUPI và tính toán vector 5G-AKA (RAND, AUTN, XRES*, $K_{AUSF}, K_{SEAF}$).
  - AMF gửi NAS `Authentication Request` tới UE; UE tính Milenage kiểm tra AUTN và phản hồi `Authentication Response` mang RES*.
  - AMF xác nhận kết quả xác thực thành công với AUSF.
  - Xử lý các nhánh lỗi: sai khóa K $\rightarrow$ `Authentication Failure (MAC failure)` $\rightarrow$ `Authentication Reject`; lệch SQN $\rightarrow$ `Authentication Failure (Synch failure)` mang `AUTS` để UDM tái đồng bộ SQN.
- **Lý do phải đứng trước task sau:** Chuẩn 3GPP quy định không được phép kích hoạt bảo mật NAS SMC trước khi xác thực thành công vector 5G-AKA.
- **Điều kiện nghiệm thu đo được:**
  - Vector 5G-AKA tính toán bằng toán học thực sự (Milenage + KDF).
  - Cả kịch bản thành công và 2 kịch bản lỗi (MAC failure, Synch failure) hoạt động đúng chuẩn.
- **Lệnh test:** `pytest tests/test_story2_auth_aka.py -v`

---

### Task 2.3: Bảo mật NAS (NAS Security Mode Command / Complete)
- **Mô tả:** AMF phái sinh $K_{NASint}$ và $K_{NASenc}$ từ $K_{SEAF}$, gửi `Security Mode Command` (chọn thuật toán 128-NIA2 / 128-NEA2). UE tính MAC, kiểm tra toàn vẹn, phản hồi `Security Mode Complete` đóng gói container bảo mật mang IMEISV.
- **Lý do phải đứng trước task sau:** Mọi bản tin NAS tiếp theo (Registration Accept) bắt buộc phải được mã hóa và bảo vệ toàn vẹn bằng ngữ cảnh an ninh vừa thiết lập.
- **Điều kiện nghiệm thu đo được:**
  - MAC của bản tin NAS được tính đúng bằng AES-CMAC (128-NIA2).
  - Wireshark giải mã được bản tin NAS Security Mode Command / Complete.
- **Lệnh test:** `pytest tests/test_story2_nas_security.py -v`

---

### Task 2.4: Trao đổi Năng lực UE (UE Capability Transfer)
- **Mô tả:** 
  - gNB gửi `UECapabilityEnquiry` yêu cầu năng lực RAT `nr` và `eutra-nr`.
  - UE phản hồi `UECapabilityInformation` mô phỏng điện thoại thực tế: băng n41, n78, b1, b3, b8, b28; tổ hợp CA; power class 3; featureSets; pdcp-Parameters; ROHC.
  - gNB chuyển tiếp thông tin lên AMF bằng NGAP `UERadioCapabilityInfoIndication`.
- **Lý do phải đứng trước task sau:** gNB và mạng cần biết năng lực phần cứng vô tuyến của UE trước khi cấu hình an ninh tầng AS và cấu hình đo lường tài nguyên.
- **Điều kiện nghiệm thu đo được:**
  - Bản tin `UECapabilityInformation` chứa đầy đủ cấu trúc tham số của thiết bị thật.
  - Wireshark giải mã hoàn hảo không có lỗi cú pháp ASN.1.
- **Lệnh test:** `pytest tests/test_story2_ue_capability.py -v`

---

### Task 2.5: Khởi tạo Ngữ cảnh Vô tuyến AS và Chấp thuận Đăng ký (Registration Accept)
- **Mô tả:** 
  - AMF gửi NGAP `InitialContextSetupRequest` chứa $K_{gNB}$, GUAMI, Allowed NSSAI và `Registration Accept`.
  - gNB thực hiện RRC `SecurityModeCommand` / `SecurityModeComplete` (bảo mật AS).
  - gNB gửi RRC `RRCReconfiguration` (cấu hình SRB2, measConfig) / `RRCReconfigurationComplete`.
  - gNB phản hồi AMF bằng NGAP `InitialContextSetupResponse`.
  - UE nhận `Registration Accept` (nhận 5G-GUTI, TAI List, Allowed NSSAI, chu kỳ $T_{3512}$), chuyển trạng thái sang `5GMM-REGISTERED`, gửi lại `Registration Complete`.
- **Lý do phải đứng trước task sau:** Hoàn tất Story 2; UE đã ở trạng thái đã đăng ký (REGISTERED), sẵn sàng cho việc thiết lập phiên truyền tải dữ liệu PDU Session (Story 3).
- **Điều kiện nghiệm thu đo được:**
  - Toàn trình Story 1 + Story 2 hoàn thành trong thời gian $< 3.0$ giây.
  - File `trace.pcapng` chứa toàn bộ chuỗi bản tin, `tshark -r trace.pcapng -Y _ws.malformed` trả về đúng 0 gói tin.
- **Lệnh test:** `pytest tests/test_story2_registration_e2e.py -v`

---

## Giai đoạn 4: Story 3 — Phiên Dữ liệu (PDU Session Establishment & User Plane)

### Task 3.1: Giao tiếp N4 PFCP giữa SMF và UPF
- **Mô tả:** Xây dựng tiến trình SMF và UPF giao tiếp qua UDP cổng 8805:
  - `PFCP Association Setup Request / Response`.
  - `PFCP Session Establishment Request / Response`: cài đặt PDR, FAR, QER, URR.
- **Lý do phải đứng trước task sau:** Mặt bằng người dùng UPF phải được cấu hình quy tắc định tuyến trước khi gNB nhận thông tin TEID Uplink.
- **Điều kiện nghiệm thu đo được:**
  - Bản tin PFCP đóng gói chuẩn TLV theo TS 29.244.
  - Wireshark giải mã đúng cổng UDP 8805 là giao thức PFCP.
- **Lệnh test:** `pytest tests/test_story3_pfcp.py -v`

---

### Task 3.2: Thiết lập Kênh mang Dữ liệu Vô tuyến (DRB & SDAP) và Cấp phát IP
- **Mô tả:** 
  - UE gửi `PDU Session Establishment Request` qua `UL NAS Transport`.
  - AMF chuyển tiếp tới SMF (`Nsmf_PDUSession_CreateSMContext`).
  - AMF gửi NGAP `PDUSessionResourceSetupRequest` tới gNB mang thông tin TEID UPF và `PDU Session Establishment Accept` (chứa IP được cấp cho UE, ví dụ: `10.45.0.2`).
  - gNB gửi RRC `RRCReconfiguration` thiết lập DRB1 và ánh xạ SDAP QFI 1.
  - gNB phản hồi NGAP `PDUSessionResourceSetupResponse` chứa TEID Downlink.
- **Lý do phải đứng trước task sau:** Kênh mang DRB và đường hầm GTP-U hai chiều phải sẵn sàng trước khi truyền gói tin người dùng.
- **Điều kiện nghiệm thu đo được:**
  - UE nhận được địa chỉ IP hợp lệ.
  - RRCReconfiguration thiết lập DRB được mổ xẻ chuẩn trong Wireshark.
- **Lệnh test:** `pytest tests/test_story3_pdu_session_setup.py -v`

---

### Task 3.3: Truyền Dữ liệu Mặt bằng Người dùng qua GTP-U (N3 Ping Test)
- **Mô tả:** UE phát gói tin ICMP Echo Request; gNB đóng gói vào tiêu đề GTP-U (kèm Extension Header PDU Session Container mang QFI) gửi tới UPF qua UDP 2152; UPF phản hồi ICMP Echo Reply qua đường hầm GTP-U Downlink.
- **Lý do phải đứng trước task sau:** Chứng minh phiên dữ liệu hoạt động trọn vẹn cả Control Plane và User Plane.
- **Điều kiện nghiệm thu đo được:**
  - Gói tin GTP-U hiển thị rõ ràng trên sơ đồ và Wireshark (port 2152).
  - Kiểm tra thấy rõ Extension Header QFI theo TS 38.415.
- **Lệnh test:** `pytest tests/test_story3_gtpu_ping.py -v`

---

## Giai đoạn 5: Story 4 — Trạng thái Nghỉ, Đánh thức và Tìm gọi (Idle, Inactive, Paging)

### Task 4.1: Giải phóng Kết nối RRC và Chuyển trạng thái RRC Inactive
- **Mô tả:** Khi hết thời gian không hoạt động, gNB gửi NGAP `UEContextReleaseRequest` $\rightarrow$ AMF gửi `UEContextReleaseCommand` $\rightarrow$ gNB gửi RRC `RRCRelease`. Hỗ trợ 2 chế độ:
  - Về `CM-IDLE` (RRC Release thông thường).
  - Về `RRC_INACTIVE` (RRC Release mang `suspendConfig`).
  - Phục hồi kết nối nhanh bằng `RRCResumeRequest` $\rightarrow$ `RRCResume` $\rightarrow$ `RRCResumeComplete`.
- **Lý do phải đứng trước task sau:** UE phải ở trạng thái Idle/Inactive thì mới có thể kiểm thử quy trình tìm gọi (Paging).
- **Điều kiện nghiệm thu đo được:**
  - FSM của UE và gNB chuyển trạng thái chính xác.
  - Bản tin `RRCResume` khôi phục thành công ngữ cảnh vô tuyến.
- **Lệnh test:** `pytest tests/test_story4_idle_inactive.py -v`

---

### Task 4.2: Thủ tục Tìm gọi và Yêu cầu Dịch vụ (Paging & Service Request)
- **Mô tả:** UPF nhận gói tin đường xuống gửi PFCP Session Report $\rightarrow$ SMF báo AMF $\rightarrow$ AMF gửi NGAP `Paging` $\rightarrow$ gNB phát RRC `Paging` trên PCCH $\rightarrow$ UE nhận Paging, thực hiện RACH với cause `mt-Access` và gửi bản tin NAS `Service Request` để khôi phục kênh truyền.
- **Lý do phải đứng trước task sau:** Hoàn thiện vòng đời quản lý kết nối và trạng thái của thuê bao.
- **Điều kiện nghiệm thu đo được:**
  - Bản tin RRC Paging được tính toán đúng Paging Frame / Paging Occasion.
  - Kênh truyền dữ liệu được khôi phục và gói tin đường xuống được chuyển giao thành công.
- **Lệnh test:** `pytest tests/test_story4_paging_service_request.py -v`

---

## Giai đoạn 6: Story 5 — Tính Di động (Handover & Registration Update)

### Task 5.1: Cấu hình Đo lường và Báo cáo Sự kiện A3
- **Mô tả:** gNB cấu hình `measConfig` (Sự kiện A3: cell lân cận tốt hơn serving theo Offset, Hysteresis, TTT). UE di chuyển làm thay đổi RSRP, kích hoạt bộ lọc L3 và phát sinh `MeasurementReport`.
- **Lý do phải đứng trước task sau:** `MeasurementReport` là điều kiện tiên quyết để gNB ra quyết định kích hoạt thủ tục chuyển giao (Handover Decision).
- **Điều kiện nghiệm thu đo được:**
  - Sự kiện A3 chỉ kích hoạt khi thỏa mãn đủ điều kiện chênh lệch RSRP trong toàn bộ khoảng thời gian TTT.
  - `MeasurementReport` được mã hóa UPER chuẩn.
- **Lệnh test:** `pytest tests/test_story5_measurement_a3.py -v`

---

### Task 5.2: Chuyển giao qua Giao diện Xn (Xn Handover)
- **Mô tả:** Khởi chạy tiến trình gNB thứ 2 (gNB 2). gNB 1 và gNB 2 giao tiếp qua giao diện Xn (TCP 38422, xuất pcapng dạng SCTP PPID 61). Thực hiện chuỗi: `HandoverRequest` $\rightarrow$ `HandoverRequestAcknowledge` $\rightarrow$ RRC `reconfigurationWithSync` $\rightarrow$ `SN Status Transfer` $\rightarrow$ Data Forwarding $\rightarrow$ NGAP `PathSwitchRequest / Acknowledge` $\rightarrow$ `UEContextRelease`.
- **Lý do phải đứng trước task sau:** Đảm bảo tính di động liên cell trực tiếp giữa các trạm gNB.
- **Điều kiện nghiệm thu đo được:**
  - Bản tin XnAP được mã hóa APER chuẩn.
  - Chuyển giao dữ liệu liên tục không bị gián đoạn; đường hầm GTP-U được cập nhật sang gNB mới.
- **Lệnh test:** `pytest tests/test_story5_xn_handover.py -v`

---

### Task 5.3: Chuyển giao qua Giao diện N2 và Cập nhật Đăng ký (N2 Handover & Periodic Update)
- **Mô tả:** 
  - Thực hiện kịch bản Handover qua Core (N2 Handover) khi không có liên kết Xn.
  - Thực hiện thủ tục `Periodic Registration Update` khi timer $T_{3512}$ hết hạn.
- **Lý do phải đứng trước task sau:** Hoàn thiện toàn bộ các khía cạnh di động của mạng 5G SA.
- **Điều kiện nghiệm thu đo được:**
  - Chuỗi bản tin N2 Handover tuân thủ đúng TS 23.502 §4.9.1.3.
  - Timer $T_{3512}$ kích hoạt phát lại bản tin đúng chu kỳ.
- **Lệnh test:** `pytest tests/test_story5_n2_handover.py -v`

---

## Giai đoạn 7: Story 6 — Xử lý Lỗi, Sự cố Vô tuyến và Bộ đếm Thời gian

### Task 6.1: Sự cố Mất liên kết Vô tuyến (RLF) và Tái lập RRC
- **Mô tả:** Mô phỏng tình huống UE đi vào vùng mất sóng (RSRP rớt sâu), bộ đếm out-of-sync chạm $N_{310}$, timer $T_{310}$ nổ $\rightarrow$ UE kích hoạt RLF, tìm kiếm cell lân cận và gửi `RRCReestablishmentRequest` $\rightarrow$ `RRCReestablishment` $\rightarrow$ `RRCReestablishmentComplete`.
- **Lý do phải đứng trước task sau:** Chứng minh khả năng tự phục hồi của tầng vô tuyến khi xảy ra lỗi đột ngột.
- **Điều kiện nghiệm thu đo được:**
  - Các bước chuyển trạng thái RLM diễn ra chính xác theo chuẩn TS 38.331.
  - Bản tin RRCReestablishment được mổ xẻ chuẩn trong Wireshark.
- **Lệnh test:** `pytest tests/test_story6_rlf_reestablishment.py -v`

---

### Task 6.2: Tiêm Lỗi An ninh và Kiểm chứng Toàn bộ Timer NAS 3GPP
- **Mô tả:** 
  - Tiêm lỗi sai khóa K $\rightarrow$ UE báo `MAC failure` $\rightarrow$ AMF gửi `Authentication Reject`.
  - Tiêm lỗi lệch SQN $\rightarrow$ UE báo `Synch failure` mang AUTS $\rightarrow$ UDM tái đồng bộ thành công.
  - Chặn bắt bản tin để kiểm chứng sự hoạt động của các timer NAS: $T_{3510}, T_{3512}, T_{3517}, T_{3550}, T_{3560}$. Mỗi timer phát lại tối đa 4 lần trước khi hủy phiên.
  - Thủ tục Deregistration do UE chủ động tắt nguồn (Switch off) và do mạng yêu cầu.
- **Lý do phải đứng trước task sau:** Đảm bảo mọi ca biên (edge cases) và cơ chế phòng vệ lỗi đều được kiểm chứng nghiêm ngặt.
- **Điều kiện nghiệm thu đo được:**
  - Mọi timer đếm thời gian và số lần phát lại chính xác 100% theo chuẩn TS 24.501.
  - Không xảy ra hiện tượng treo tiến trình khi xảy ra lỗi.
- **Lệnh test:** `pytest tests/test_story6_errors_and_timers.py -v`

---

## Giai đoạn 8: Story 7 — Hệ thống 4G LTE Đối chiếu Đầy đủ

### Task 7.1: Khởi tạo Tiến trình Mạng 4G LTE (eNB, MME, SGW, HSS)
- **Mô tả:** Xây dựng cụm tiến trình 4G độc lập: eNB (Uu/S1), MME (S1/S11/S6a), SGW/PGW (S11/S5/S1-U), HSS (S6a Diameter).
- **Lý do phải đứng trước task sau:** Hạ tầng tiến trình 4G phải sẵn sàng trước khi chạy các kịch bản báo hiệu LTE.
- **Điều kiện nghiệm thu đo được:**
  - Cụm tiến trình 4G khởi động và bắt tay thành công qua các socket localhost.
- **Lệnh test:** `pytest tests/test_story7_4g_init.py -v`

---

### Task 7.2: Kịch bản 4G Attach Toàn trình (L0, L1, L2)
- **Mô tả:** 
  - L0/L1: MIB LTE, SIB1..3, RACH Msg1-4, `RRCConnectionRequest` $\rightarrow$ `RRCConnectionSetup` $\rightarrow$ `RRCConnectionSetupComplete`.
  - L2: `Attach Request` lồng `PDN Connectivity Request`, S1AP `InitialUEMessage`, S6a AIR/AIA, EPS-AKA Authentication, NAS SMC, S11 `Create Session Request / Response`, S1AP `InitialContextSetupRequest`, `UECapabilityEnquiry / Information` (eutra, eutra-nr), RRC SMC, `RRCConnectionReconfiguration`, `Attach Complete`.
- **Lý do phải đứng trước task sau:** Cung cấp đối trọng trực tiếp để so sánh với quy trình Initial Registration của 5G SA.
- **Điều kiện nghiệm thu đo được:**
  - 100% bản tin S1AP, LTE RRC, EPS NAS, GTPv2-C được mã hóa chuẩn bằng `pycrate`.
  - `tshark -r trace_4g.pcapng -Y _ws.malformed` trả về đúng 0 gói tin.
- **Lệnh test:** `pytest tests/test_story7_4g_attach.py -v`

---

### Task 7.3: Dịch vụ, TAU, Detach và Chuyển giao 4G (L3, L4, L5, L6)
- **Mô tả:** 
  - L3: Service Request 4 byte, S1AP Paging, RRC Paging.
  - L4: Tracking Area Update (TAU có đổi SGW qua S10 Context Request và không đổi SGW).
  - L5: Detach UE-initiated và Network-initiated.
  - L6: X2 Handover và S1 Handover; Measurement Gap gp0/gp1.
- **Lý do phải đứng trước task sau:** Hoàn thiện bộ tính năng di động và kết nối cơ bản của 4G LTE.
- **Điều kiện nghiệm thu đo được:**
  - Toàn bộ chuỗi bản tin thực thi mượt mà, FSM EMM/ECM chuyển trạng thái chuẩn.
- **Lệnh test:** `pytest tests/test_story7_4g_mobility.py -v`

---

### Task 7.4: Cuộc gọi Thoại VoLTE và Kênh mang Chuyên dụng QCI 1 (L7)
- **Mô tả:** 
  - Thiết lập kênh mang chuyên dụng QCI = 1 (Dedicated Bearer) cho thoại qua S11 Create Bearer Request $\rightarrow$ S1AP E-RAB Setup.
  - Mô phỏng luồng báo hiệu SIP đầy đủ: `INVITE` $\rightarrow$ `183 Session Progress` $\rightarrow$ `PRACK` $\rightarrow$ `200 OK` $\rightarrow$ `UPDATE` $\rightarrow$ `180 Ringing` $\rightarrow$ `200 OK` $\rightarrow$ `ACK` $\rightarrow$ `BYE` $\rightarrow$ `200 OK`.
  - Thu hồi Dedicated Bearer sau khi kết thúc cuộc gọi.
- **Lý do phải đứng trước task sau:** Hoàn thiện kịch bản dịch vụ thoại chất lượng cao của 4G.
- **Điều kiện nghiệm thu đo được:**
  - Trình tự bản tin SIP và tương tác tầng mang E-RAB khớp chính xác với file tham chiếu `docs/ref`.
- **Lệnh test:** `pytest tests/test_story7_volte.py -v`

---

## Giai đoạn 9: Story 8 — Dịch vụ Thoại 5G VoNR và Kiểm thử Toàn diện

### Task 8.1: Thoại 5G VoNR và EPS Fallback
- **Mô tả:** 
  - Đăng ký IMS trên nền 5G SA (SIP Register $\rightarrow$ 401 $\rightarrow$ Register $\rightarrow$ 200).
  - Kích hoạt QoS Flow 5QI = 1 qua PDU Session Modification.
  - Xử lý kịch bản EPS Fallback: khi nhận yêu cầu thoại, mạng 5G chuyển hướng (Redirection with measurement) hoặc chuyển giao UE về mạng 4G LTE để thực hiện cuộc gọi.
- **Lý do phải đứng trước task sau:** Hoàn tất tính năng thoại tiên tiến của thế hệ 5G SA.
- **Điều kiện nghiệm thu đo được:**
  - Luồng báo hiệu EPS Fallback kích hoạt chuyển đổi giữa gNB và eNB mượt mà.
- **Lệnh test:** `pytest tests/test_story8_vonr_eps_fallback.py -v`

---

### Task 8.2: Kiểm thử Tải Ca Biên và Nghiệm thu Toàn diện (Final Acceptance Test)
- **Mô tả:** 
  - Kiểm thử 2 UE đăng ký đồng thời: gán C-RNTI, RAN-UE-NGAP-ID, AMF-UE-NGAP-ID, và 5G-GUTI độc lập hoàn toàn, không xung đột.
  - Kiểm thử tắt đột ngột một NF (ví dụ: tắt AUSF giữa chừng): AMF báo lỗi timeout/unreachable rõ ràng, không bị treo tiến trình (deadlock).
  - Kiểm thử khởi chạy lại nhiều lần (Clean Reset): Trạng thái socket và bộ nhớ được dọn dẹp sạch sẽ.
  - Kiểm thử kiểm tra chéo độ phủ file `COVERAGE.md`: 100% bản tin có đủ 4 dấu tích xanh ✅.
  - Kiểm thử toàn bộ trace qua Wireshark/tshark: `_ws.malformed == 0`.
- **Lý do phải đứng trước task sau:** Đảm bảo toàn bộ dự án đạt tiêu chuẩn chất lượng cao nhất để sẵn sàng bàn giao nghiệm thu.
- **Điều kiện nghiệm thu đo được:**
  - `pytest` chạy toàn bộ testsuite xanh 100%.
  - Một lệnh `python run.py --scenario all` chạy thông suốt toàn bộ hệ thống trên Windows.
- **Lệnh test:** `pytest tests/ -v`
