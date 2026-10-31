# Emu5G — Trình Giả lập Hệ thống Báo hiệu 5G SA & 4G LTE

## Trạng thái Dự án
> **TRẠNG THÁI HIỆN TẠI: ĐÃ HOÀN THÀNH BỘ 3 TÀI LIỆU (SPEC.md, PLAN.md, TASKS.md, COVERAGE.md). DỪNG CHỜ REVIEWER (CLAUDE) DUYỆT TRƯỚC KHI BẮT ĐẦU VIẾT MÃ NGUỒN.**

---

## 1. Giới thiệu Tổng quan
**Emu5G** là hệ thống emulator mạng di động 5G SA (kèm 4G LTE đối chiếu) được thiết kế chuyên biệt cho mục đích **học tập, nghiên cứu và phân tích chuyên sâu các thủ tục báo hiệu viễn thông (Control Plane Signaling)**.

### Điểm khác biệt cốt lõi (Emulation thật, không Simulation)
- **Đa tiến trình độc lập:** Mỗi thực thể mạng (UE, gNB, AMF, AUSF, UDM, SMF, UPF, eNB, MME, SGW, HSS) là một tiến trình Python riêng biệt, trao đổi thông điệp qua socket mạng thật trên `localhost`.
- **Mã hóa chuẩn 3GPP 100%:** Sử dụng ASN.1 PER cho NR/LTE RRC và NGAP/S1AP, TLV cho 5GS/EPS NAS, GTP-U cho N3, PFCP cho N4, và REST/JSON cho SBI.
- **Bảo mật tính toán thật:** Triển khai thuật toán Milenage (3GPP TS 35.206/208), hàm dẫn xuất khóa KDF (3GPP TS 33.501 Annex A), bảo vệ toàn vẹn 128-NIA2 (AES-CMAC) và mã hóa 128-NEA2 (AES-CTR).
- **Kiểm chứng chuyên nghiệp qua Wireshark:** Mọi bản tin xuất ra file `trace.pcapng` đều được Wireshark / `tshark` mổ xẻ chính xác, hoàn toàn không có gói tin lỗi (`_ws.malformed == 0`).
- **Trực quan hóa sư phạm:** Sơ đồ tuần tự trực tiếp chuẩn tài liệu kỹ thuật (Times New Roman, chữ đen nền trắng, dải tiêu đề giai đoạn, mũi tên đánh số), cây giải mã chi tiết, hex dump, và giải thích tiếng Việt cho từng trường thông tin kèm mục tham chiếu chuẩn 3GPP.

---

## 2. Cấu trúc Tài liệu Dự án
1. [`SPEC.md`](file:///d:/InternViettel/Emu5G/SPEC.md): Đặc tả yêu cầu hệ thống — định nghĩa rõ ràng "Cái gì / Vì sao" và tiêu chí nghiệm thu đo lường được.
2. [`PLAN.md`](file:///d:/InternViettel/Emu5G/PLAN.md): Kế hoạch kiến trúc kỹ thuật — tiến trình, phân bổ cổng localhost, hợp đồng module, mô hình suy hao vô tuyến (TR 38.901 UMa), giải pháp SCTP/Wireshark trên Windows, và kết quả tự kiểm thử thư viện thực tế.
3. [`TASKS.md`](file:///d:/InternViettel/Emu5G/TASKS.md): Danh sách công việc sắp xếp theo quan hệ phụ thuộc chặt chẽ, ghi rõ lý do đứng trước, điều kiện nghiệm thu và lệnh test cụ thể cho từng task.
4. [`COVERAGE.md`](file:///d:/InternViettel/Emu5G/COVERAGE.md): Bảng theo dõi tiến độ độ phủ của toàn bộ 138 bản tin 5G SA và 4G LTE.

---

## 3. Lộ trình Triển khai (Story Roadmap)
- **Story 0 (P1):** Mô hình Vô tuyến, Phát quảng bá (MIB, SIB1..5), Dò Cell, Chọn PLMN và Chọn Cell (Tiêu chuẩn S).
- **Story 1 (P1):** Truy nhập Ngẫu nhiên (RACH Msg1-4) và Thiết lập RRC (`RRCSetupRequest`, `RRCSetup`, `RRCSetupComplete`).
- **Story 2 (P1):** Thủ tục Đăng ký 5G SA, Xác thực 5G-AKA, Bảo mật NAS, Trao đổi Năng lực UE (`UECapabilityEnquiry/Information`), Ngữ cảnh AS, và `Registration Accept/Complete`.
- **Story 3 (P2):** Thiết lập Phiên Dữ liệu PDU Session (SMF, UPF, PFCP N4, DRB/SDAP vô tuyến, đóng gói GTP-U N3 kèm QFI Extension Header, ping ICMP).
- **Story 4 (P2):** Trạng thái Nghỉ (Idle), RRC Inactive / Resume, Thủ tục Tìm gọi (Paging) và Yêu cầu Dịch vụ (Service Request).
- **Story 5 (P2):** Tính Di động: Cấu hình đo lường Sự kiện A3, Chuyển giao qua Xn (Xn Handover), Chuyển giao qua N2 (N2 Handover), và Cập nhật Đăng ký Định kỳ (Periodic Registration Update).
- **Story 6 (P2):** Xử lý Lỗi và Sự cố: Mất liên kết vô tuyến (RLF & RRC Reestablishment), Từ chối Đăng ký (Registration Reject), Tiêm lỗi An ninh (MAC/Synch failure), và Mô phỏng đầy đủ Timer NAS ($T_{3510}, T_{3512}, T_{3517}, T_{3550}, T_{3560}$).
- **Story 7 (P2):** Hệ thống 4G LTE Đối chiếu Đầy đủ: L0 (MIB/SIB), L1 (RACH), L2 (Attach toàn trình, S1AP, S6a, EPS-AKA, GTPv2-C), L3 (Service Request/Paging), L4 (TAU & Detach), L6 (X2/S1 Handover), L7 (Thoại VoLTE qua kênh mang QCI 1).
- **Story 8 (P3):** Dịch vụ Thoại 5G VoNR và EPS Fallback.
