# Emu5G — Trình Giả lập Hệ thống Báo hiệu 5G SA & 4G LTE

## Trạng thái Dự án
> **TRẠNG THÁI HIỆN TẠI: Hoàn thành Task T0.1, Task T0.2a (bổ sung test G6, G8 theo Review 9 đạt 9/9 đột biến `t02d_mutations.py`, đã cập nhật PLAN §8.3 mục 4 phương án B đã duyệt) và hoàn thành Task T0.2b (Tiến trình Air Process TCP 38400, mô hình kênh TR 38.901 UMa Band n41, phân phối quảng bá theo ngưỡng nhạy thu vật lý RSRP >= -140 dBm, tranh chấp PRACH Msg1 giữa 2 UE và lùi thời gian ngẫu nhiên qua LocalClock). Bộ kiểm thử đạt 55/55 tests PASSED (12 T0.1 + 40 T0.2a + 3 T0.2b) trong 26.5s. Đạt 28/28 probes P1..P28 và 9/9 đột biến `t02d_mutations.py`. DỪNG CHỜ REVIEWER CLAUDE NGHIỆM THU REVIEW 10 (Task T0.2b).**

---

## 1. Giới thiệu Tổng quan
**Emu5G** là hệ thống emulator mạng di động 5G SA (kèm 4G LTE đối chiếu) được thiết kế chuyên biệt cho mục đích **học tập, nghiên cứu và phân tích chuyên sâu các thủ tục báo hiệu viễn thông (Control Plane Signaling)**.

### Điểm khác biệt cốt lõi (Emulation thật, không Simulation)
- **Đa tiến trình độc lập:** Mỗi thực thể mạng (UE, gNB, AMF, AUSF, UDM, SMF, UPF, PCF, eNB, MME, SGW, PGW, HSS, PCRF, P-CSCF) là một tiến trình Python 3.12 riêng biệt, trao đổi thông điệp qua socket mạng thật trên dải loopback `127.0.0.x`, tránh xung đột cổng trên Windows (Lỗi 10048).
- **Môi trường vô tuyến chân thực qua tiến trình Air:** Tiến trình trung gian `Air` mô phỏng suy hao kênh truyền UMa (3GPP TR 38.901), phân phối bản tin quảng bá MIB/SIB theo ngưỡng nhạy thu vật lý (Physical Sensitivity Threshold) để UE tự tính tiêu chuẩn S theo SIB1, và điều phối tranh chấp truy nhập PRACH Msg1 khi nhiều UE phát trùng Preamble.
- **Ngăn xếp PDCP tối thiểu:** Đảm bảo an ninh AS là tính toán thật với số đếm tuần tự SN, COUNT, tính MAC-I $128\text{-NIA2}$ (AES-CMAC) và mã hóa $128\text{-NEA2}$ (AES-CTR) theo đúng bảng phân biệt thuật toán TS 33.501 Bảng A.8-1.
- **Đồng hồ ảo SimClock đa tiến trình:** Central Collector giữ Master Clock, phát nhịp `TICK` hai chiều qua TCP 9999 tới `LocalClock` của các NF. Khi người học dừng ở chế độ "Đi từng bước" để đọc cây giải mã, cổng chặn `gate_send` tạm dừng NF phát bản tin và SimClock tạm dừng đồng bộ, bảo đảm không bị nổ timer ngoài ý muốn; khi bấm "Tiếp", Collector cấp quyền `GRANT` cho đúng 1 bản tin kế tiếp.
- **Mã hóa chuẩn 3GPP 100%:** Sử dụng ASN.1 PER cho NR/LTE RRC và NGAP/S1AP/XnAP/X2AP, TLV cho 5GS/EPS NAS, GTP-U cho N3, PFCP cho N4, và HTTP/1.1 RESTful JSON trên cổng 80 cho SBI.
- **Bảo mật tính toán thật:** Triển khai thuật toán Milenage (3GPP TS 35.206/208 Test Sets 1..6) và hàm dẫn xuất khóa KDF (3GPP TS 33.501 Annex A); kế hoạch cài đặt bảo vệ toàn vẹn $128\text{-NIA2}$ (AES-CMAC) và mã hóa $128\text{-NEA2}$ (AES-CTR) trong các task kế tiếp (T0.3a, T2.3).
- **Kiểm chứng chuyên nghiệp qua Wireshark / tshark:** Toàn bộ file `.pcapng` xuất ra đều được đóng gói theo bảng ánh xạ chuẩn duy nhất (Exported PDU linktype 252 cho RRC/NAS, SCTP kèm CRC32c little-endian cho NGAP/S1AP/XnAP/X2AP), thỏa mãn đồng thời 6 điều kiện kiểm chứng:
  1. `_ws.malformed == 0` (0 gói lỗi giải mã).
  2. `_ws.expert.severity >= 6291456 == 0` (0 cảnh báo từ mức Warning trở lên).
  3. `data && !gtp && !icmp && !http == 0` (0 gói rơi về dữ liệu thô).
  4. `frame.protocols` và `_ws.col.Info` khớp $100\%$ danh mục bản tin mong đợi.
  5. Tuyệt đối không có khung tin nào chỉ dừng lại ở `frame.protocols == "exported_pdu"`.
  6. Kiểm tra độc lập bằng Wireshark xác nhận SCTP Checksum hợp lệ: `sctp.checksum.status == 0` cho 0 kết quả.

### Mở trace bằng Wireshark GUI
Để quan sát toàn bộ các bản tin mô phỏng và kiểm tra tính toàn vẹn của file trace `.pcapng` trong giao diện người dùng Wireshark GUI:
1. **Kích hoạt bộ giải mã Heuristic cho MAC RAR:**
   - Vào menu **Analyze -> Enabled Protocols...**
   - Tìm và tích bật hai giao thức heuristic: `mac_nr_udp` và `mac_lte_udp`.
2. **Cấu hình thuật toán kiểm tra Checksum SCTP:**
   - Vào menu **Edit -> Preferences -> Protocols -> SCTP**
   - Đảm bảo trường **Checksum type** được chọn là `CRC-32c`.

- **Trực quan hóa sư phạm:** Sơ đồ tuần tự trực tiếp chuẩn tài liệu kỹ thuật (phông Times New Roman, chữ đen nền trắng, dải tiêu đề giai đoạn, phân màu theo giao diện), cây giải mã phân cấp chi tiết, hex dump, và giải thích tiếng Việt cho từng trường thông tin kèm mục tham chiếu chuẩn 3GPP.

---

## 2. Cấu trúc Tài liệu Dự án
1. [`SPEC.md`](file:///d:/InternViettel/Emu5G/SPEC.md): Đặc tả yêu cầu hệ thống — định nghĩa rõ ràng "Cái gì / Vì sao", kịch bản "Cho trước / Khi / Thì" (Given / When / Then), tiêu chí nghiệm thu đo lường được, và các ca biên kiến trúc.
2. [`PLAN.md`](file:///d:/InternViettel/Emu5G/PLAN.md): Kế hoạch kiến trúc kỹ thuật — bảng phân bổ IP loopback riêng biệt, tiến trình Air, ngăn xếp PDCP, cơ chế đồng hồ ảo SimClock, bảng ánh xạ pcapng duy nhất, mô hình suy hao TR 38.901 UMa chuẩn xác ($39.08$), và kết quả tự kiểm thử thư viện thực tế (verbatim output).
3. [`TASKS.md`](file:///d:/InternViettel/Emu5G/TASKS.md): Danh mục công việc chi tiết theo định dạng `[ID] [P] [Story]`, sắp xếp theo quan hệ phụ thuộc chặt chẽ, tiêu chí nghiệm thu định lượng và lệnh test chạy được.
4. [`COVERAGE.md`](file:///d:/InternViettel/Emu5G/COVERAGE.md): Bảng theo dõi tiến độ độ phủ chi tiết của toàn bộ **285 bản tin và sự kiện báo hiệu riêng biệt** (mỗi dòng đúng 1 bản tin, không gộp), kèm điều mục 3GPP và dissector Wireshark tương ứng.
5. [`REVIEW_LOG.md`](file:///d:/InternViettel/Emu5G/REVIEW_LOG.md): Nhật ký đánh giá độc lập của Reviewer Claude qua các mốc nghiệm thu.
6. [`REVIEW_REQUEST.md`](file:///d:/InternViettel/Emu5G/REVIEW_REQUEST.md): Hồ sơ yêu cầu nghiệm thu gửi Reviewer Claude kèm toàn bộ kết quả đo lường và log thực thi thực tế.

---

## 3. Lộ trình Triển khai (Story Roadmap)
- **Story 0 (P1):** Mô hình Vô tuyến, Phát quảng bá (MIB, SIB1..5), Dò Cell, Chọn PLMN và Chọn Cell (Tiêu chuẩn S), Chọn lại Cell (Tiêu chuẩn R).
- **Story 1 (P1):** Truy nhập Ngẫu nhiên (RACH Msg1-4) và Thiết lập RRC (`RRCSetupRequest`, `RRCSetup`, `RRCSetupComplete`).
- **Story 2 (P1):** Thủ tục Đăng ký 5G SA, Xác thực 5G-AKA, Bảo mật NAS, Kích hoạt Bảo mật AS, Trao đổi Năng lực UE (`UECapabilityEnquiry/Information`), Ngữ cảnh AS, và `Registration Accept/Complete`.
- **Story 3 (P2):** Thiết lập Phiên Dữ liệu PDU Session (SMF, UPF, PFCP N4, DRB/SDAP vô tuyến, đóng gói GTP-U N3 kèm QFI Extension Header, ping ICMP, Modification & Release).
- **Story 4 (P2):** Trạng thái Nghỉ (Idle), RRC Inactive / Resume, Thủ tục Tìm gọi (Paging) và Yêu cầu Dịch vụ (Service Request).
- **Story 5 (P2):** Tính Di động: Cấu hình đo lường Sự kiện A1..A6/B1/B2, Chuyển giao qua Xn (Xn Handover), Chuyển giao qua N2 (N2 Handover), và Cập nhật Đăng ký (Periodic & Mobility Registration Update).
- **Story 6 (P2):** Xử lý Lỗi và Sự cố: Mất liên kết vô tuyến (RLF & RRC Reestablishment), Từ chối Đăng ký (Registration Reject theo Causes), Tiêm lỗi An ninh (MAC/Synch failure + AUTS), và Đo lường chính xác các Timer NAS ($T_{3510}, T_{3512}, T_{3517}, T_{3550}, T_{3560}$).
- **Story 7 (P2):** Hệ thống 4G LTE Đối chiếu Đầy đủ: L0 (MIB/SIB1..7), L1 (RACH), L2 (Attach toàn trình, ESM Information trước ULR, S1AP, S6a, EPS-AKA, GTPv2-C), L3 (Service Request/Paging), L4 (TAU & Detach), L5 (X2/S1 Handover), L6 (Thoại VoLTE qua kênh mang QCI 1).
- **Story 8 (P3):** Dịch vụ Thoại 5G VoNR (QoS Flow 5QI 1) và Chuyển về 4G (EPS Fallback).
