# SPEC.md — Đặc tả Yêu cầu Hệ thống Emu5G

---

## 1. Mục tiêu và Tầm nhìn Sản phẩm

### 1.1 Vấn đề thực tế
Học tập và nghiên cứu báo hiệu viễn thông thế hệ mới (5G SA và 4G LTE) hiện nay gặp các rào cản lớn:
- **Thiết bị thật đắt đỏ và phức tạp:** Đòi hỏi phần cứng vô tuyến chuyên dụng (gNB/eNB, SDR, USRP, SIM card vật lý, phòng lab RF shielded), vượt quá khả năng tiếp cận của sinh viên và kỹ sư cá nhân.
- **Hệ thống mã nguồn mở nặng và khó triển khai trên máy tính cá nhân:** Các giải pháp nguồn mở hoàn chỉnh đòi hỏi môi trường Linux chuyên biệt với nhân hỗ trợ SCTP và giao diện mạng ảo TUN/TAP, cấu hình phức tạp.
- **Hệ thống mô phỏng thuần túy (Simulator) thiếu tính chân thực:** Các công cụ mô phỏng mức luồng thường chỉ in văn bản log tượng trưng hoặc sử dụng chuỗi dữ liệu giả định, không tuân thủ cấu trúc nhị phân ASN.1 PER hay TLV chuẩn hóa của 3GPP, không thể kiểm tra chéo bằng bộ mổ xẻ gói tin công nghiệp chuẩn như Wireshark.

### 1.2 Tầm nhìn Emu5G
**Emu5G** là hệ thống emulator mạng di động 5G SA (kèm 4G LTE đối chiếu), đóng vai trò một giáo cụ trực quan và nền tảng thực nghiệm báo hiệu với các nguyên tắc:
1. **Emulation thực tế (không simulation):** Mỗi thực thể mạng là một tiến trình độc lập, trao đổi dữ liệu qua socket mạng trên localhost.
2. **Mã hóa và Bảo mật chuẩn 3GPP 100%:** Bản tin được đóng gói theo ASN.1 PER (NR/LTE RRC, NGAP, S1AP, XnAP, X2AP), TLV (5GS/EPS NAS, GTP-U, PFCP), và REST/JSON (SBI). Tính toán bảo mật bằng toán học thực thụ: Milenage (3GPP TS 35.206/208), KDF (3GPP TS 33.501 Annex A), NIA2/NEA2 (AES-CMAC, AES-CTR).
3. **Mổ xẻ gói tin hoàn hảo:** Mọi bản tin xuất ra file bắt gói chuẩn đều được Wireshark giải mã tường minh đến từng bit/field, đáp ứng 4 tiêu chuẩn: không lỗi Malformed, không cảnh báo Expert (Warning trở lên), không rơi về dữ liệu thô ("data"), và hiển thị chính xác tên giao thức.
4. **Trực quan hóa sư phạm cho người học:**
   - Sơ đồ tuần tự trực tiếp theo chuẩn tài liệu kỹ thuật (Times New Roman, chữ đen nền trắng, dải tiêu đề giai đoạn, mũi tên đánh số).
   - Cây phân tích chi tiết từng trường thông tin (IE) và hex thô tương ứng.
   - Giải thích tiếng Việt chuyên sâu cho các trường thông tin kèm trích dẫn điều mục tài liệu chuẩn 3GPP tương ứng từ từ điển dữ liệu độc lập.
   - Chế độ "Đi từng bước" (Step-by-step) đồng bộ với đồng hồ ảo, cho phép người học dừng lại ở từng bản tin để quan sát sự biến đổi trạng thái của cả UE và Core Network mà không làm nổ timer báo hiệu.

---

## 2. Đối tượng Người dùng và Tình huống Sử dụng

### 2.1 Đối tượng người dùng
- **Sinh viên, Giảng viên chuyên ngành Điện tử Viễn thông:** Sử dụng làm giáo cụ học tập trực quan các môn Mạng Di động Căn bản và Nâng cao, Báo hiệu và Giao thức Viễn thông.
- **Kỹ sư R&D, Vận hành Khai thác mạng (NOC/SOC):** Nghiên cứu chi tiết các luồng báo hiệu thực tế (call flows), phân tích các tham số vô tuyến (MIB/SIB, UECapability, Measurement Report, Handover) và xử lý sự cố mạng (Root Cause Analysis).
- **Chuyên viên Kiểm thử An toàn Thông tin Viễn thông:** Phân tích quy trình xác thực 5G-AKA / EPS-AKA, cơ chế chuyển tiếp khóa bảo mật (Key Derivation), tính toán toàn vẹn và mã hóa tầng NAS/AS.

### 2.2 Tình huống sử dụng chính
1. **Quan sát toàn trình Đăng ký ban đầu (Initial Registration):** Theo dõi tuần tự bản tin từ phát quảng bá cell, chọn cell, RACH Msg1-4, thiết lập RRC, xác thực 5G-AKA qua AUSF/UDM, kích hoạt an ninh NAS/AS, trao đổi năng lực UE, tới khi hoàn tất đăng ký.
2. **Khám phá cấu trúc gói tin chuyên sâu:** Nhấp chuột vào bất kỳ bản tin nào trên sơ đồ để xem cây giải mã chi tiết, đối chiếu hex thô, đọc định nghĩa và ý nghĩa tham số bằng tiếng Việt (ví dụ: `q-RxLevMin`, `s-NSSAI`, `5G-GUTI`, `ABBA`, `Kgnb`).
3. **Thực nghiệm kênh truyền và chọn lại Cell:** Di chuyển UE trên lộ trình, quan sát biến đổi RSRP/RSRQ/SINR theo khoảng cách và công suất cell, kích hoạt tiêu chuẩn S (chọn cell ban đầu), tiêu chuẩn R (chọn lại cell) hoặc sự kiện A3 (chuyển giao).
4. **Tiêm lỗi và nghiên cứu Timer 3GPP:** Cố tình cấu hình sai khóa K, làm lệch bộ đếm SQN, hoặc chặn bắt bản tin để quan sát các timer NAS ($T_{3510}, T_{3512}, T_{3550}, T_{3560}$) đếm ngược và phát lại bản tin đúng số lần quy định.
5. **So sánh trực tiếp kiến trúc 5G SA vs 4G LTE:** Chạy kịch bản 4G Attach / TAU / Detach / VoLTE để so sánh sự tiến hóa về cấu trúc bản tin và chức năng giữa hai thế hệ mạng.

---

## 3. Quyết định Kỹ thuật Cốt lõi Đã Chốt

1. **Dữ liệu tham chiếu chuẩn (Trace thật):** Thu thập các tệp bắt gói tham chiếu chuẩn hóa (Golden Traces) từ hệ thống mạng chuẩn để làm căn cứ đối chiếu từng trường thông tin, số lượng bản tin và cấu trúc gói tin của emulator.
2. **Giao diện dịch vụ mạng lõi (SBI):** Kiến trúc dịch vụ mạng lõi giao tiếp qua giao thức Web API phi trạng thái dựa trên RESTful JSON tiêu chuẩn, bảo đảm các công cụ phân tích mạng nhận diện và mổ xẻ trực tiếp mà không cần cấu hình giải mã bổ sung.
3. **Chế độ bảo mật NAS khi học tập:** Mặc định sử dụng bảo vệ toàn vẹn 128-NIA2 và thuật toán mã hóa rỗng NEA0 để toàn bộ nội dung bản tin NAS sau SMC hiển thị rõ ràng trên sơ đồ và Wireshark phục vụ mục đích sư phạm. Hệ thống cung cấp tùy chọn bật mã hóa 128-NEA2; khi bật NEA2, bộ thu trace sẽ ghi kèm một khung bản rõ phụ để người học vẫn đọc được nội dung giải mã.
4. **Bảo vệ danh tính thuê bao (SUCI):** Mặc định sử dụng Null-scheme (Profile 0) phục vụ học tập luồng cơ bản. Cơ chế mã hóa khóa công khai ECIES Profile A (Curve25519) được tách thành một module kiểm thử độc lập đối chiếu theo vector thử chuẩn hóa của 3GPP TS 33.501 Phụ lục C.4.

---

## 4. Đặc tả Chi tiết các Story

---

### Story 0 (P1): Phát quảng bá, Dò Cell, Chọn PLMN và Chọn Cell
- **Vì sao ưu tiên:** Là điều kiện tiên quyết bắt buộc trước mọi hoạt động truyền thông vô tuyến. UE không thể phát tín hiệu hay kết nối mạng nếu chưa đồng bộ tần số, đọc thông tin hệ thống và chọn được cell phù hợp.
- **Kiểm độc lập thế nào:** Bật cell với cấu hình xác định, đặt UE ở các vị trí khác nhau. Kiểm tra UE tính toán đúng giá trị suy hao, RSRP, và công thức tiêu chuẩn S; UE chuyển trạng thái sang `Camped Normally` khi thỏa mãn điều kiện.
- **Kịch bản chấp nhận (Given / When / Then):**
  - **Kịch bản S0.1 (Chọn cell thành công khi tín hiệu tốt):**
    - *Cho trước:* Cell 1 phát MIB (`scs30or120`) và SIB1 chứa $Q_{rxlevmin} = -120\text{ dBm}$ (mã hóa $-60$). UE đặt tại khoảng cách 50 m có $\text{RSRP} = -78.91\text{ dBm}$ (băng n41, $f_c = 2.55\text{ GHz}$).
    - *Khi:* UE bật nguồn và tiến hành quét tần số.
    - *Thì:* $S_{rxlev} = -78.91 - (-120) = +41.09\text{ dB} > 0$. UE chọn Cell 1 làm serving cell, chuyển trạng thái sang `Camped Normally` và sẵn sàng nhận lệnh RACH.
  - **Kịch bản S0.2 (Từ chối cell khi dưới ngưỡng thu):**
    - *Cho trước:* UE đặt tại khoảng cách 1000 m trong điều kiện che khuất (NLOS) có $\text{RSRP} = -128.07\text{ dBm}$.
    - *Khi:* UE tính toán tiêu chuẩn S theo SIB1 ($Q_{rxlevmin} = -120\text{ dBm}$).
    - *Thì:* $S_{rxlev} = -128.07 - (-120) = -8.07\text{ dB} \le 0$. UE đánh giá cell không khả dụng (not suitable) và tiếp tục tìm kiếm tần số khác.
  - **Kịch bản S0.3 (Thông tin hệ thống SIB2..5 của NR):**
    - *Cho trước:* gNB phát quảng bá các khối tin thông tin hệ thống.
    - *Khi:* UE thu nhận SIB2, SIB3, SIB4, SIB5.
    - *Thì:* SIB2 chứa thông tin chọn lại chung và tần số phục vụ (`cellReselectionInfoCommon`, `cellReselectionServingFreqInfo`); SIB3 chứa danh sách cell lân cận cùng tần số (`intraFreqNeighCellList`); SIB4 chứa danh sách tần số khác hệ thống NR (`interFreqCarrierFreqList`); SIB5 chứa danh sách tần số khác hệ thống E-UTRA (`carrierFreqListEUTRA`).

---

### Story 1 (P1): Truy nhập Ngẫu nhiên (RACH) và Thiết lập RRC
- **Vì sao ưu tiên:** Chuyển đổi trạng thái của UE từ `RRC_IDLE` sang `RRC_CONNECTED`, tạo kênh mang báo hiệu vô tuyến SRB1 để truyền tải bản tin đăng ký ban đầu.
- **Kiểm độc lập thế nào:** UE đã cắm trại ở Cell 1 khởi tạo thủ tục RACH. Kiểm tra đủ 4 bước Msg1..4, gán C-RNTI và thiết lập SRB1 thành công.
- **Kịch bản chấp nhận (Given / When / Then):**
  - **Kịch bản S1.1 (RACH 4 bước và RRCSetup thành công):**
    - *Cho trước:* UE ở trạng thái `RRC_IDLE` đã nhận `RACH-ConfigCommon` từ SIB1.
    - *Khi:* UE phát Preamble (Msg1) với RA-RNTI tính theo tài nguyên thời gian/tần số.
    - *Thì:* gNB phản hồi MAC RAR (Msg2) mang Timing Advance, Uplink Grant và TC-RNTI; UE gửi `RRCSetupRequest` (Msg3) mang định danh ngẫu nhiên 39-bit và nguyên nhân `mo-Signalling`; gNB gửi `RRCSetup` (Msg4) mang cấu hình SRB1 và Contention Resolution MAC CE; UE phản hồi `RRCSetupComplete` chứa `dedicatedNAS-Message` và chuyển sang `RRC_CONNECTED`.
  - **Kịch bản S1.2 (Tranh chấp RACH giữa 2 UE):**
    - *Cho trước:* 2 UE cùng phát trùng mã Preamble trên cùng một tài nguyên PRACH.
    - *Khi:* Cả 2 UE cùng nhận Msg2 và gửi Msg3 với 2 định danh ngẫu nhiên khác nhau.
    - *Thì:* gNB chọn định danh của UE 1 đưa vào Contention Resolution Identity trong Msg4. UE 1 nhận diện khớp định danh và hoàn tất kết nối; UE 2 phát hiện tranh chấp thất bại, lui lại (backoff) và thực hiện lại RACH.

---

### Story 2 (P1): Đăng ký và Bảo mật 5G SA (Registration & Security)
- **Vì sao ưu tiên:** Hoàn thành thủ tục đăng ký thuê bao vào mạng lõi 5GC, xác thực an ninh hai chiều, thiết lập ngữ cảnh an ninh tầng NAS và AS.
- **Kiểm độc lập thế nào:** Khởi chạy cụm tiến trình UE, gNB, AMF, AUSF, UDM. Kiểm tra toàn bộ chuỗi bản tin N2/N1/SBI và trạng thái chuyển đổi sang `5GMM-REGISTERED`.
- **Kịch bản chấp nhận (Given / When / Then):**
  - **Kịch bản S2.1 (Đăng ký thành công và thứ tự an ninh chuẩn):**
    - *Cho trước:* Thuê bao có thông tin hợp lệ trong UDM (SUPI, K, OPc khớp TS 35.208 Test Set 1).
    - *Khi:* gNB chuyển tiếp `Registration Request` qua NGAP `InitialUEMessage`. AMF thực hiện xác thực 5G-AKA qua AUSF/UDM, gửi NAS `Authentication Request`, nhận `Authentication Response` mang RES* trùng khớp XRES*; kích hoạt NAS SMC. AMF gửi NGAP `InitialContextSetupRequest`.
    - *Thì:* Thứ tự bản tin trên vô tuyến tuân thủ nghiêm ngặt chuẩn 3GPP TS 38.331 §5.6.1.1:
      1. gNB thực hiện RRC `SecurityModeCommand` / `SecurityModeComplete` (kích hoạt bảo mật AS).
      2. Chỉ sau khi AS Security đã kích hoạt, gNB mới gửi `UECapabilityEnquiry` và nhận `UECapabilityInformation`.
      3. gNB gửi RRC `RRCReconfiguration` mang `Registration Accept`.
      4. UE phản hồi `RRCReconfigurationComplete`, gNB gửi `InitialContextSetupResponse`.
      5. UE gửi `Registration Complete`, chuyển sang `5GMM-REGISTERED`.
  - **Kịch bản S2.2 (Từ chối đăng ký khi sai khóa K):**
    - *Cho trước:* UE cấu hình sai khóa K so với dữ liệu tại UDM.
    - *Khi:* UE nhận `Authentication Request` từ AMF và tính toán Milenage kiểm tra AUTN.
    - *Thì:* Mã xác thực mạng MAC sai lệch. UE gửi `Authentication Failure` với nguyên nhân `MAC failure`. AMF chấm dứt quy trình và gửi `Authentication Reject`, phá hủy ngữ cảnh báo hiệu.
  - **Kịch bản S2.3 (Lệch bộ đếm SQN và tái đồng bộ bằng AUTS):**
    - *Cho trước:* Bộ đếm SQN tại UE lớn hơn bộ đếm lưu trong UDM do UE bị mất đồng bộ.
    - *Khi:* UE nhận AUTN phát hiện giá trị SQN nằm ngoài cửa sổ hợp lệ.
    - *Thì:* UE gửi `Authentication Failure` với nguyên nhân `Synch failure` mang trường thông tin `AUTS` (chứa $SQN_{MS} \oplus AK^*$ và $MAC-S$). UDM giải mã AUTS, khôi phục lại $SQN_{MS}$ của UE, cập nhật lại cơ sở dữ liệu và phát sinh Authentication Vector mới.

---

### Story 3 (P2): Phiên Dữ liệu PDU Session và Mặt bằng Người dùng (User Plane)
- **Vì sao ưu tiên:** Cung cấp dịch vụ truyền dữ liệu người dùng (User Plane Connectivity), kích hoạt các quy tắc định tuyến PFCP và kênh mang vô tuyến DRB.
- **Kiểm độc lập thế nào:** UE đã ở trạng thái `5GMM-REGISTERED` gửi yêu cầu thiết lập phiên PDU. Kiểm tra giao tiếp SMF-UPF qua PFCP N4, thiết lập DRB1/SDAP trên vô tuyến, và truyền gói tin ICMP ping qua đường hầm GTP-U N3.
- **Kịch bản chấp nhận (Given / When / Then):**
  - **Kịch bản S3.1 (Thiết lập phiên PDU thành công và truyền dữ liệu):**
    - *Cho trước:* UE gửi `PDU Session Establishment Request` (IPv4, DNN `internet`, S-NSSAI SST=1).
    - *Khi:* AMF điều phối sang SMF, SMF thiết lập phiên PFCP với UPF (cài đặt PDR, FAR, QER), cấp phát địa chỉ IP `10.45.0.2` cho UE; gNB thiết lập DRB1 và ánh xạ SDAP QFI=1 qua `RRCReconfiguration`.
    - *Thì:* UE phát gói tin ICMP Echo Request; gNB đóng gói vào tiêu đề GTP-U (UDP port 2152) có kèm Extension Header PDU Session Container mang QFI=1 gửi tới UPF; UPF phản hồi Echo Reply; ping thành công.

---

### Story 4 (P2): Trạng thái Nghỉ, Đánh thức và Tìm gọi (Idle, Inactive, Paging)
- **Vì sao ưu tiên:** Quản lý tài nguyên vô tuyến hiệu quả và tiết kiệm năng lượng cho thiết bị đầu cuối khi không có lưu lượng truyền dẫn.
- **Kiểm độc lập thế nào:** Dừng truyền dữ liệu để kích hoạt giải phóng kết nối vô tuyến; gửi gói tin đường xuống từ UPF để kích hoạt quy trình tìm gọi toàn mạng.
- **Kịch bản chấp nhận (Given / When / Then):**
  - **Kịch bản S4.1 (Giải phóng về Idle và tìm gọi Paging):**
    - *Cho trước:* UE ở trạng thái `RRC_CONNECTED`. Sau khoảng thời gian không hoạt động, gNB giải phóng kết nối qua `RRCRelease`, đưa UE về `CM-IDLE`.
    - *Khi:* Có gói tin dữ liệu đường xuống gửi tới địa chỉ IP của UE tại UPF.
    - *Thì:* UPF gửi thông báo `PFCP Session Report Request` tới SMF; SMF kích hoạt AMF gửi NGAP `Paging`; gNB phát RRC `Paging` trên kênh PCCH tương ứng Frame/Subframe của UE; UE nhận bản tin Paging, thực hiện RACH với nguyên nhân `mt-Access`, gửi bản tin NAS `Service Request` và khôi phục kênh truyền dữ liệu.
  - **Kịch bản S4.2 (Chế độ RRC Inactive và phục hồi nhanh):**
    - *Cho trước:* gNB gửi `RRCRelease` mang thông tin cấu hình `suspendConfig` (chứa I-RNTI, RNA).
    - *Khi:* UE chuyển sang trạng thái `RRC_INACTIVE`. Khi phát sinh dữ liệu mới, UE phát `RRCResumeRequest` trên kênh UL-CCCH.
    - *Thì:* gNB khôi phục ngữ cảnh đã treo, phản hồi `RRCResume` trên kênh DL-DCCH; UE hoàn tất bằng `RRCResumeComplete`, kết nối dữ liệu được khôi phục trực tiếp tại gNB mà không cần thực hiện lại các thủ tục trao đổi an ninh với mạng lõi AMF.

---

### Story 5 (P2): Tính Di động (Handover & Registration Update)
- **Vì sao ưu tiên:** Đảm bảo tính liên tục của phiên dịch vụ khi thuê bao di chuyển qua lại giữa các vùng phủ sóng của các trạm thu phát.
- **Kiểm độc lập thế nào:** Khởi chạy 2 trạm gNB (gNB 1 và gNB 2). Điều khiển tọa độ UE di chuyển từ vùng phủ Cell 1 sang Cell 2.
- **Kịch bản chấp nhận (Given / When / Then):**
  - **Kịch bản S5.1 (Báo cáo đo lường Sự kiện A3 và Chuyển giao qua Xn):**
    - *Cho trước:* UE nhận cấu hình đo lường `measConfig` (Sự kiện A3: Offset = 2 dB, Hysteresis = 1 dB, TTT = 100 ms).
    - *Khi:* UE di chuyển đến gần gNB 2 khiến $\text{RSRP}_{gNB2} > \text{RSRP}_{gNB1} + 3\text{ dB}$ duy trì liên tục trong suốt khoảng thời gian 100 ms.
    - *Thì:* UE gửi `MeasurementReport`. gNB 1 gửi `HandoverRequest` sang gNB 2 qua giao diện Xn; gNB 2 chấp thuận bằng `HandoverRequestAcknowledge`; gNB 1 gửi RRC `RRCReconfiguration` mang `reconfigurationWithSync`; gNB 1 chuyển tiếp dữ liệu (`SN Status Transfer`); gNB 2 gửi NGAP `PathSwitchRequest` lên AMF để cập nhật đường dẫn đường xuống; chuyển giao hoàn tất không mất gói tin.

---

### Story 6 (P2): Xử lý Lỗi, Sự cố Vô tuyến và Bộ đếm Thời gian
- **Vì sao ưu tiên:** Đảm bảo độ bền vững của hệ thống báo hiệu, kiểm chứng khả năng tự phục hồi khi xảy ra sự cố kênh truyền hoặc lỗi giao thức.
- **Kiểm độc lập thế nào:** Cắt giảm mức tín hiệu vô tuyến để kích hoạt mất đồng bộ, hoặc chặn bắt bản tin trên đường truyền để kích hoạt timer đếm ngược.
- **Kịch bản chấp nhận (Given / When / Then):**
  - **Kịch bản S6.1 (Sự cố mất liên kết vô tuyến RLF và tái lập kết nối):**
    - *Cho trước:* UE đang ở trạng thái `RRC_CONNECTED`.
    - *Khi:* Mức thu RSRP rớt xuống dưới ngưỡng thu tối thiểu, lớp vật lý báo mất đồng bộ out-of-sync liên tiếp $N_{310} = 20$ lần, kích hoạt timer $T_{310} = 2000\text{ ms}$ đếm ngược đến hết hạn.
    - *Thì:* UE tuyên bố xảy ra sự cố Radio Link Failure (RLF), tự động tìm kiếm cell tốt nhất còn lại và gửi `RRCReestablishmentRequest` trên kênh UL-CCCH; gNB phản hồi `RRCReestablishment` trên DL-DCCH; UE gửi `RRCReestablishmentComplete`, khôi phục kết nối.
  - **Kịch bản S6.2 (Hoạt động của các Timer NAS chuẩn 3GPP):**
    - *Cho trước:* Chặn bản tin phản hồi từ mạng hoặc từ UE.
    - *Khi:* Các timer mạng $T_{3550}$ (chờ Registration Complete) và $T_{3560}$ (chờ Security Mode Complete) hết hạn sau 6 s; timer phía UE $T_{3510}$ (chờ Registration Accept) hết hạn sau 15 s.
    - *Thì:* Phía mạng (AMF): phát lại bản tin `Registration Accept` (khi $T_{3550}$ hết hạn) hoặc `Security Mode Command` (khi $T_{3560}$ hết hạn). Ở lần hết hạn thứ 5 (sau đúng 4 lần phát lại theo TS 24.501 §5.5.1.2.7 và §5.4.1.2.5), AMF dừng phát lại và giải phóng toàn bộ ngữ cảnh tạm thời. Phía UE: khi $T_{3510}$ hết hạn, UE tăng bộ đếm số lần thử registration attempt counter (tối đa 5 lần theo TS 24.501 §5.5.1.2.6) và thực hiện phát lại `Registration Request`.

---

### Story 7 (P2): Hệ thống 4G LTE Đối chiếu Đầy đủ
- **Vì sao ưu tiên:** Cung cấp hệ quy chiếu trực quan đối chiếu cấu trúc bản tin, sự tiến hóa của giao thức và các thực thể mạng giữa 4G LTE và 5G SA.
- **Kiểm độc lập thế nào:** Khởi chạy cụm tiến trình eNB, MME, SGW, PGW, HSS, PCRF, P-CSCF. Thực hiện các kịch bản đính kèm mạng (Attach), tìm gọi, cập nhật vùng theo dõi (TAU), chuyển giao (X2/S1 Handover) và cuộc gọi thoại VoLTE.
- **Kịch bản chấp nhận (Given / When / Then):**
  - **Kịch bản S7.1 (Thủ tục Đính kèm 4G Attach toàn trình):**
    - *Cho trước:* Thuê bao LTE cấu hình thông tin trên HSS.
    - *Khi:* UE gửi `Attach Request` lồng `PDN Connectivity Request`.
    - *Thì:* eNB chuyển tiếp qua S1AP `InitialUEMessage`. MME thực hiện nhận thực EPS-AKA qua giao diện S6a (Diameter `AIR/AIA`), kích hoạt NAS SMC, gửi ESM Information Request/Response, tạo phiên dữ liệu qua S11/S5 GTPv2-C, gửi S1AP `InitialContextSetupRequest`. eNB kích hoạt an ninh tầng AS và gửi `RRCConnectionReconfiguration` mang `Attach Accept`. UE phản hồi `Attach Complete`, hoàn tất phiên đính kèm.
  - **Kịch bản S7.2 (Cuộc gọi thoại VoLTE và kênh mang chuyên dụng QCI 1):**
    - *Cho trước:* UE 4G đã đính kèm mạng và đăng ký dịch vụ IMS thành công.
    - *Khi:* UE thực hiện cuộc gọi thoại qua luồng báo hiệu SIP: `INVITE` $\rightarrow$ `183 Session Progress` $\rightarrow$ `PRACK` $\rightarrow$ `200 OK` $\rightarrow$ `UPDATE` $\rightarrow$ `180 Ringing` $\rightarrow$ `200 OK` $\rightarrow$ `ACK`.
    - *Thì:* Mạng kích hoạt thiết lập kênh mang chuyên dụng QCI = 1 (Dedicated Bearer) qua giao diện S11 `Create Bearer Request` và S1AP `E-RABSetupRequest`. Sau khi cuộc gọi kết thúc bằng bản tin `BYE`, mạng tự động thu hồi kênh mang QCI 1.

---

### Story 8 (P3): Dịch vụ Thoại 5G VoNR và EPS Fallback
- **Vì sao ưu tiên:** Hoàn thiện kiến trúc thoại chất lượng cao trên nền 5G SA và cơ chế chuyển đổi dự phòng cuộc gọi về mạng 4G khi vùng phủ 5G chưa tối ưu.
- **Kiểm độc lập thế nào:** Cấu hình trạm gNB hỗ trợ hoặc không hỗ trợ QoS Flow 5QI = 1.
- **Kịch bản chấp nhận (Given / When / Then):**
  - **Kịch bản S8.1 (Cuộc gọi VoNR trực tiếp trên 5G):** Khi mạng 5G hỗ trợ thoại, UE thực hiện cuộc gọi qua máy chủ IMS, SMF kích hoạt luồng QoS Flow 5QI = 1 qua PDU Session Modification.
  - **Kịch bản S8.2 (EPS Fallback sang 4G LTE):** Khi gNB nhận được yêu cầu thiết lập luồng thoại nhưng tế bào hiện tại chưa hỗ trợ thoại vô tuyến, gNB phát lệnh chuyển hướng (Redirection) hoặc chuyển giao (Handover) kèm thông tin đo lường điều khiển UE chuyển về trạm eNB 4G lân cận để tiếp tục xử lý cuộc gọi qua VoLTE.

---

### Story 9 (P2): Bản đồ Tương tác và Trực quan hóa Không gian (Interactive Map & Procedure Inspector)
- **Vì sao ưu tiên:** Cung cấp giao diện trực quan cho người học quan sát vị trí không gian thực tế (tọa độ mét x, y), vùng phủ sóng (RSRP) của các trạm gNB/eNB và quỹ đạo di chuyển của UE. Người học có thể trực tiếp điều khiển UE hoặc kéo thả trạm để kích hoạt các hiện tượng vô tuyến (chọn cell, chọn lại cell, đo lường A1-A6/B1-B2, chuyển giao Xn/N2, mất sóng RLF) và xem trực tiếp bảng thủ tục, cây giải mã tiếng Việt và sơ đồ trình tự tương ứng.
- **Kiểm độc lập thế nào:** Bật dịch vụ mô phỏng thế giới web, kiểm tra các API REST và WebSocket thêm/xóa/sửa trạm và UE, di chuyển UE, kiểm tra lớp phủ tín hiệu RSRP và danh sách thủ tục phản ánh chính xác các sự kiện phát sinh từ trace collector.
- **Kịch bản chấp nhận (Given / When / Then):**
  - **Kịch bản S9.1 (API Thế giới Mô phỏng & An toàn):** Máy chủ web chỉ bind loopback 127.0.0.1, kiểm tra Origin header, giới hạn miền tọa độ hợp lệ và số lượng thực thể tối đa. Hỗ trợ điều khiển đồng hồ ảo: chạy, tạm dừng, bước từng bước.
  - **Kịch bản S9.2 (Bản đồ Tọa độ phẳng & Điều khiển Di chuyển):** Giao diện bản đồ phẳng theo hệ mét thuần túy offline (không tải bất kỳ tài nguyên ngoại vi nào từ Internet). Cho phép kéo thả trạm và UE, điều khiển UE di chuyển bằng phím WASD/mũi tên hoặc vẽ lộ trình đường đi; hiển thị lớp phủ RSRP và đổi màu UE theo trạng thái RRC/5GMM.
  - **Kịch bản S9.3 (Bảng Thủ tục & Chi tiết Bản tin):** Khi nhấp chuột vào một UE hoặc trạm, giao diện hiển thị bảng thời gian các thủ tục mạng (Registration, PDU Session, Measurement, Handover, Paging). Khi nhấp vào một bản tin cụ thể, hiển thị cây trường đã giải mã, nội dung giải thích tiếng Việt tra từ `data/explanations_5g.json`, raw hex và sơ đồ trình tự tương ứng sinh qua `generate_svg_diagram`.
  - **Kịch bản S9.4 (Chuyển giao Thực nghiệm trên Bản đồ):** Đặt 2 trạm gNB1 và gNB2, điều khiển UE di chuyển từ vùng phủ gNB1 sang gNB2; bảng thủ tục ghi nhận đầy đủ chuỗi đo đạc A3 và thủ tục chuyển giao vô tuyến theo đúng thứ tự chuẩn 3GPP.

---

## 5. Đặc tả Ca Biên (Edge Cases)

1. **2 UE đăng ký đồng thời (Tranh chấp và phân định danh tính):**
   - 2 UE cùng phát Msg1 trên cùng một tài nguyên PRACH. Tiến trình Kênh Vô tuyến (Air) tạo ra xung đột thực sự: một UE thắng tranh chấp tại Msg4, UE còn lại nhận diện không khớp và tự động lui lại để khởi tạo lại thủ tục RACH.
   - Khi cả 2 UE đã kết nối, các thực thể gNB và AMF cấp phát các bộ định danh độc lập hoàn toàn: C-RNTI khác nhau, `RAN-UE-NGAP-ID` khác nhau, `AMF-UE-NGAP-ID` khác nhau, và cấp phát 5G-GUTI riêng biệt, đảm bảo các luồng sự kiện trace không bị nhầm lẫn.
2. **UE lạ (Thuê bao không tồn tại trong cơ sở dữ liệu UDM):**
   - UE gửi `Registration Request` với SUCI/SUPI không tồn tại trong UDM.
   - UDM phản hồi mã lỗi 404 Not Found tới AUSF/AMF.
   - AMF gửi bản tin NAS `Registration Reject` với mã nguyên nhân chuẩn 3GPP Cause #3 (Illegal UE theo đúng TS 24.501 §5.5.1.2.5). Bản tin từ chối từ mạng tuyệt đối không bổ sung hay để lộ thêm bất kỳ định danh thuê bao nhạy cảm nào ngoài những gì UE đã truyền lên ban đầu.
3. **Chạy lần hai (Clean Reset và Bảo toàn Bộ đếm SQN):**
   - Khi hệ thống chạy lại kịch bản lần thứ hai, trạng thái socket và bộ nhớ tạm của các tiến trình được dọn dẹp sạch sẽ.
   - Để tránh lỗi `Synch failure` ngoài ý muốn do lệch SQN giữa USIM và UDM, hệ thống hỗ trợ cơ chế đồng bộ hoặc tái lập trạng thái khởi tạo đồng bộ cho bộ đếm SQN của thuê bao thử nghiệm.
   - Thông tin nhận dạng cũ (như 5G-GUTI của phiên trước) nếu còn lưu tại UE sẽ kích hoạt thủ tục `Identity Request` / `Identity Response` chuẩn để AMF yêu cầu UE cung cấp lại SUCI ban đầu.
4. **Xử lý khi một Thực thể Mạng (NF) tắt đột ngột:**
   - Nếu một NF (như AUSF hoặc SMF) bị tắt giữa chừng, tiến trình đối tác (như AMF) không bị treo vĩnh viễn (deadlock), ghi nhận sự kiện timeout socket trong vòng $\le 5$ giây theo Đồng hồ ảo (SimClock) và gửi thông báo lỗi thích hợp tới các bên liên quan.
   - Nếu tiến trình Bộ thu Vết (Trace Collector) gặp sự cố, các tiến trình NF mạng vẫn tiếp tục vận hành thông suốt các thủ tục báo hiệu, hàng đợi sự kiện trace tự động xả bớt khi đầy và ghi nhận số lượng sự kiện bị bỏ qua.
   - Nếu trạm gNB bị tắt đột ngột khi UE đang ở trạng thái `CONNECTED`, UE phát hiện mất đồng bộ vô tuyến và tự động kích hoạt thủ tục RLF sau khi hết hạn timer $T_{310}$.
5. **Thao tác điều khiển trên Giao diện:**
   - Người dùng nhấp đúp liên tiếp nút "Tiếp tục" (Next Step): Giao diện tự động vô hiệu hóa lệnh thừa, đảm bảo mỗi bước chuyển trạng thái chỉ tiêu thụ đúng một sự kiện bản tin.
   - Bản tin đến sai trạng thái (ví dụ nhận Security Mode Complete khi chưa gửi Command): Thực thể nhận từ chối xử lý và ghi nhận cảnh báo Protocol Error (Cause #98 hoặc #111) theo chuẩn 3GPP.
6. **UE nằm ngoài vùng phủ sóng:**
   - Khi UE di chuyển vào vùng không có bất kỳ cell nào thỏa mãn tiêu chuẩn lựa chọn ($S_{rxlev} \le 0$), UE tự động chuyển sang trạng thái `Any-Cell Selection` / `No Service` và không phát bất kỳ tín hiệu Uplink nào.

---

## 6. Tiêu chí Nghiệm thu Đo lường Được

| Tiêu chí | Ngưỡng định lượng | Phương pháp đo lường / Công cụ kiểm chứng |
| :--- | :--- | :--- |
| **Tính chuẩn xác của gói tin xuất ra** | **Đạt đồng thời 5 điều kiện:**<br>1. Số gói lỗi Malformed $= 0$<br>2. Cảnh báo mức Warning trở lên $= 0$<br>3. Số gói rơi về dữ liệu thô không nhận diện $= 0$<br>4. Tên giao thức và chuỗi thông tin tóm tắt hiển thị đúng chuẩn<br>5. Không có khung tin nào chỉ dừng ở exported_pdu chưa phân rã | Chạy công cụ phân tích bắt gói độc lập để kiểm chứng tự động toàn bộ luồng gói tin xuất ra theo các bộ lọc lỗi và giao thức tương ứng. |
| **Thời gian thực thi Story 1** | Dưới $3.0$ giây ($< 3\text{ s}$) | Đo thời gian từ khi UE phát Msg1 đến khi nhận bản tin `Registration Complete` tại AMF, thực hiện ở trạng thái tiến trình đã nạp ấm (warm cache). |
| **Độ phủ giải mã trực quan** | $100\%$ bản tin | Mọi bản tin xuất hiện trên sơ đồ tuần tự đều có cây giải mã phân cấp chi tiết và hex thô đi kèm. |
| **Độ phủ giải thích tiếng Việt** | $\ge 90\%$ các trường bắt buộc (Mandatory IEs) | Đối chiếu với file từ điển dữ liệu độc lập; mỗi trường có định nghĩa tiếng Việt và mã điều mục 3GPP tham chiếu. |
| **Độ chính xác thuật toán mật mã** | $100\%$ trùng khớp | Vượt qua toàn bộ bộ vector thử chuẩn hóa của 3GPP TS 35.208 (Test Sets 1..6) và TS 33.501 Phụ lục C.4. |
| **Độ bao phủ kiểm thử tự động** | $100\%$ Passed | Toàn bộ các ca kiểm thử tự động (Unit test, Integration test, E2E test) đều đạt trạng thái thành công tuyệt đối. |
