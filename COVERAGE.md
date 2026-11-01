# COVERAGE.md — Bảng Theo dõi Độ phủ Bản tin và Tiêu chuẩn Nghiệm thu

Quy tắc nghiệm thu Review 2:
1. Mỗi dòng đại diện cho **đúng 1 bản tin hoặc sự kiện báo hiệu duy nhất** (không gộp bằng ký tự `/`).
2. Mỗi dòng cung cấp đầy đủ thông tin: STT, Tên Bản tin 3GPP, Giao diện, Giao thức, Kênh / Dissector Wireshark tương ứng, Điều mục 3GPP tham chiếu, File bắt gói tham chiếu và Kịch bản (Story).
3. Cột "Kênh / Dissector" dùng đúng tên dissector Wireshark 4.6.9 công nhận (đối với LTE RRC là `lte-rrc.*` có gạch ngang); các sự kiện nội bộ không ghi pcap được ghi `không có trong pcap`.
4. Cột "Frame tham chiếu": các bản tin thật ghi `chưa có (chờ T0.0a/b/c)` cho đến khi bắt được file pcap thật; các sự kiện PHY, Math, Crypto ghi `không áp dụng — kiểm bằng <tên test>`. Tuyệt đối không điền số frame giả lập trước.

---

## 1. Danh mục Bản tin 5G SA Đầy đủ

| STT | Tên Bản tin 3GPP | Giao diện | Giao thức | Kênh / Dissector | Mục 3GPP | Frame tham chiếu | Thuộc Kịch bản |
| :---: | :--- | :---: | :---: | :--- | :--- | :--- | :---: |
| **S0** | **Quảng bá và Chọn Cell (Broadcast & Cell Selection)** | | | | | | |
| 1 | PSS - Primary Synchronization Signal (Sự kiện PHY) | Uu | PHY Event | `không có trong pcap` | TS 38.211 §7.4.2.2 | không áp dụng — kiểm bằng tests/test_t0_6_broadcast_s_criterion.py | Story 0 |
| 2 | SSS - Secondary Synchronization Signal (Sự kiện PHY)| Uu | PHY Event | `không có trong pcap` | TS 38.211 §7.4.2.3 | không áp dụng — kiểm bằng tests/test_t0_6_broadcast_s_criterion.py | Story 0 |
| 3 | PBCH - Physical Broadcast Channel DMRS và Payload | Uu | PHY Event | `không có trong pcap` | TS 38.211 §7.4.3 | không áp dụng — kiểm bằng tests/test_t0_6_broadcast_s_criterion.py | Story 0 |
| 4 | MasterInformationBlock (MIB) | Uu | NR RRC | `nr-rrc.bcch.bch` | TS 38.331 §6.2.2 MIB | chưa có (chờ T0.0a) | Story 0 |
| 5 | SystemInformationBlockType1 (SIB1) | Uu | NR RRC | `nr-rrc.bcch.dl.sch` | TS 38.331 §6.2.2 SIB1 | chưa có (chờ T0.0a) | Story 0 |
| 6 | SIB2 (Thông tin chọn lại chung và tần số phục vụ) | Uu | NR RRC | `nr-rrc.bcch.dl.sch` | TS 38.331 §6.3.1 SIB2 | chưa có (chờ T0.0a) | Story 0 |
| 7 | SIB3 (Danh sách cell lân cận cùng tần số) | Uu | NR RRC | `nr-rrc.bcch.dl.sch` | TS 38.331 §6.3.1 SIB3 | chưa có (chờ T0.0a) | Story 0 |
| 8 | SIB4 (Thông tin chọn lại cell khác tần số NR) | Uu | NR RRC | `nr-rrc.bcch.dl.sch` | TS 38.331 §6.3.1 SIB4 | chưa có (chờ T0.0a) | Story 0 |
| 9 | SIB5 (Thông tin chọn lại cell sang hệ thống E-UTRA) | Uu | NR RRC | `nr-rrc.bcch.dl.sch` | TS 38.331 §6.3.1 SIB5 | chưa có (chờ T0.0a) | Story 0 |
| 10 | RRCSystemInfoRequest | Uu | NR RRC | `nr-rrc.ul.ccch` | TS 38.331 §6.2.2 RRCSystemInfoRequest | chưa có (chờ T0.0a) | Story 0 |
| 11 | Sự kiện tính toán Tiêu chuẩn S (S-Criterion) | Uu | Math Event | `không có trong pcap` | TS 38.304 §5.2.3.2 | không áp dụng — kiểm bằng tests/test_t0_6_broadcast_s_criterion.py | Story 0 |
| 12 | Sự kiện tính toán Tiêu chuẩn R (R-Criterion) | Uu | Math Event | `không có trong pcap` | TS 38.304 §5.2.4.6 | không áp dụng — kiểm bằng tests/test_t0_7_r_criterion.py | Story 0 |
| **S1** | **Truy nhập Ngẫu nhiên và Thiết lập RRC (Random Access & RRC Setup)** | | | | | | |
| 13 | Msg1: PRACH Preamble (Tín hiệu vô tuyến) | Uu | PHY Event | `không có trong pcap` | TS 38.211 §6.3.3 | không áp dụng — kiểm bằng tests/test_t1_1_rach_rrc_setup.py | Story 1 |
| 14 | Msg2: MAC RAR (Random Access Response) | Uu | MAC | `mac-nr` | TS 38.321 §6.1.5 | chưa có (chờ T0.0a) | Story 1 |
| 15 | Msg3: RRCSetupRequest | Uu | NR RRC | `nr-rrc.ul.ccch` | TS 38.331 §6.2.2 RRCSetupRequest | chưa có (chờ T0.0a) | Story 1 |
| 16 | Msg4: RRCSetup | Uu | NR RRC | `nr-rrc.dl.ccch` | TS 38.331 §6.2.2 RRCSetup | chưa có (chờ T0.0a) | Story 1 |
| 17 | Contention Resolution MAC CE | Uu | MAC | `mac-nr` | TS 38.321 §6.1.3.4 | chưa có (chờ T0.0a) | Story 1 |
| 18 | RRCSetupComplete | Uu | NR RRC | `nr-rrc.ul.dcch` | TS 38.331 §6.2.2 RRCSetupComplete | chưa có (chờ T0.0a) | Story 1 |
| 19 | RRCReject | Uu | NR RRC | `nr-rrc.dl.ccch` | TS 38.331 §6.2.2 RRCReject | chưa có (chờ T0.0a) | Story 1 |
| **S2** | **Đăng ký và Bảo mật 5G (Registration & 5G Security)** | | | | | | |
| 20 | NGSetupRequest | N2 | NGAP | `ngap` | TS 38.413 §9.2.6.1 | chưa có (chờ T0.0a) | Story 2 |
| 21 | NGSetupResponse | N2 | NGAP | `ngap` | TS 38.413 §9.2.6.2 | chưa có (chờ T0.0a) | Story 2 |
| 22 | Registration Request (5GS NAS PDU) | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.6.1 | chưa có (chờ T0.0a) | Story 2 |
| 23 | NGAP InitialUEMessage (mang Registration Request) | N2 | NGAP | `ngap` | TS 38.413 §9.2.5.1 | chưa có (chờ T0.0a) | Story 2 |
| 24 | Identity Request | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.21 | chưa có (chờ T0.0a) | Story 2 |
| 25 | Identity Response | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.22 | chưa có (chờ T0.0a) | Story 2 |
| 26 | Nausf_UEAuthentication_Authenticate Request | SBI | HTTP | `http` | TS 29.509 §5.2.2.2.2 | chưa có (chờ T0.0a) | Story 2 |
| 27 | Nudm_UEAuthentication_Get Request | SBI | HTTP | `http` | TS 29.503 §5.2.2.2.2 | chưa có (chờ T0.0a) | Story 2 |
| 28 | Nudm_UEAuthentication_Get Response (Vector 5G-AKA)| SBI | HTTP | `http` | TS 29.503 §5.2.2.2.3 | chưa có (chờ T0.0a) | Story 2 |
| 29 | Nausf_UEAuthentication_Authenticate Response | SBI | HTTP | `http` | TS 29.509 §5.2.2.2.3 | chưa có (chờ T0.0a) | Story 2 |
| 30 | Authentication Request (RAND, AUTN, ngKSI, ABBA)| N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.1 | chưa có (chờ T0.0a) | Story 2 |
| 31 | Authentication Response (RES*) | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.2 | chưa có (chờ T0.0a) | Story 2 |
| 32 | Authentication Failure (Mã lỗi MAC failure) | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.4 | chưa có (chờ T0.0a) | Story 2 |
| 33 | Authentication Failure (Mã lỗi Synch failure và AUTS)| N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.4 | chưa có (chờ T0.0a) | Story 2 |
| 34 | Authentication Reject | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.5 | chưa có (chờ T0.0a) | Story 2 |
| 35 | NAS Security Mode Command | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.25 | chưa có (chờ T0.0a) | Story 2 |
| 36 | NAS Security Mode Complete (mang IMEISV) | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.26 | chưa có (chờ T0.0a) | Story 2 |
| 37 | NAS Security Mode Reject | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.27 | chưa có (chờ T0.0a) | Story 2 |
| 38 | Nudm_UECM_Registration | SBI | HTTP | `http` | TS 29.503 §5.3.2.2.2 | chưa có (chờ T0.0a) | Story 2 |
| 39 | Nudm_SDM_Get (Subscription Data) | SBI | HTTP | `http` | TS 29.503 §5.2.2.2 | chưa có (chờ T0.0a) | Story 2 |
| 40 | Nudm_SDM_Subscribe | SBI | HTTP | `http` | TS 29.503 §5.2.2.3 | chưa có (chờ T0.0a) | Story 2 |
| 41 | NGAP InitialContextSetupRequest | N2 | NGAP | `ngap` | TS 38.413 §9.2.2.1 | chưa có (chờ T0.0a) | Story 2 |
| 42 | RRC SecurityModeCommand (Kích hoạt bảo mật AS) | Uu | NR RRC | `nr-rrc.dl.dcch` | TS 38.331 §6.2.2 SecurityModeCommand | chưa có (chờ T0.0a) | Story 2 |
| 43 | RRC SecurityModeComplete | Uu | NR RRC | `nr-rrc.ul.dcch` | TS 38.331 §6.2.2 SecurityModeComplete | chưa có (chờ T0.0a) | Story 2 |
| 44 | UECapabilityEnquiry (Truy vấn sau khi AS an toàn) | Uu | NR RRC | `nr-rrc.dl.dcch` | TS 38.331 §6.2.2 UECapabilityEnquiry | chưa có (chờ T0.0a) | Story 2 |
| 45 | UECapabilityInformation (Báo cáo năng lực vô tuyến)| Uu | NR RRC | `nr-rrc.ul.dcch` | TS 38.331 §6.2.2 UECapabilityInformation | chưa có (chờ T0.0a) | Story 2 |
| 46 | NGAP UERadioCapabilityInfoIndication | N2 | NGAP | `ngap` | TS 38.413 §9.2.13.1 | chưa có (chờ T0.0a) | Story 2 |
| 47 | Registration Accept (5GS NAS PDU) | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.7 | chưa có (chờ T0.0a) | Story 2 |
| 48 | RRCReconfiguration (chở Registration Accept, SRB2)| Uu | NR RRC | `nr-rrc.dl.dcch` | TS 38.331 §6.2.2 RRCReconfiguration | chưa có (chờ T0.0a) | Story 2 |
| 49 | RRCReconfigurationComplete | Uu | NR RRC | `nr-rrc.ul.dcch` | TS 38.331 §6.2.2 RRCReconfigurationComplete| chưa có (chờ T0.0a) | Story 2 |
| 50 | NGAP InitialContextSetupResponse | N2 | NGAP | `ngap` | TS 38.413 §9.2.2.2 | chưa có (chờ T0.0a) | Story 2 |
| 51 | Registration Complete | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.8 | chưa có (chờ T0.0a) | Story 2 |
| 52 | Configuration Update Command | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.19 | chưa có (chờ T0.0a) | Story 2 |
| 53 | Configuration Update Complete | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.20 | chưa có (chờ T0.0a) | Story 2 |
| 54 | SUCI ECIES Profile A Tính toán Mã hóa (UE) | Uu | Crypto Event | `không có trong pcap` | TS 33.501 Phụ lục C.4 | không áp dụng — kiểm bằng tests/test_t2_2c_suci_ecies.py | Story 2 |
| 55 | SUCI ECIES Profile A Giải che Định danh (UDM) | SBI | Crypto Event | `không có trong pcap` | TS 33.501 Phụ lục C.4 | không áp dụng — kiểm bằng tests/test_t2_2c_suci_ecies.py | Story 2 |
| **S3** | **Phiên Dữ liệu PDU Session (PDU Session Establishment & User Plane)** | | | | | | |
| 56 | PDU Session Establishment Request (5GSM PDU) | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.3.1 | chưa có (chờ T0.0a) | Story 3 |
| 57 | UL NAS Transport (mang PDU Session Establishment Req)| N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.10 | chưa có (chờ T0.0a) | Story 3 |
| 58 | Nsmf_PDUSession_CreateSMContext Request | SBI | HTTP | `http` | TS 29.502 §5.2.2.2.1 | chưa có (chờ T0.0a) | Story 3 |
| 59 | Nsmf_PDUSession_CreateSMContext Response | SBI | HTTP | `http` | TS 29.502 §5.2.2.2.2 | chưa có (chờ T0.0a) | Story 3 |
| 60 | Npcf_SMPolicyControl_Create Request | SBI | HTTP | `http` | TS 29.512 §5.2.2.2.1 | chưa có (chờ T0.0a) | Story 3 |
| 61 | Npcf_SMPolicyControl_Create Response | SBI | HTTP | `http` | TS 29.512 §5.2.2.2.2 | chưa có (chờ T0.0a) | Story 3 |
| 62 | PFCP Association Setup Request | N4 | PFCP | `pfcp` | TS 29.244 §7.4.4.1 | chưa có (chờ T0.0a) | Story 3 |
| 63 | PFCP Association Setup Response | N4 | PFCP | `pfcp` | TS 29.244 §7.4.4.2 | chưa có (chờ T0.0a) | Story 3 |
| 64 | PFCP Session Establishment Request (PDR, FAR, QER) | N4 | PFCP | `pfcp` | TS 29.244 §7.5.2.1 | chưa có (chờ T0.0a) | Story 3 |
| 65 | PFCP Session Establishment Response | N4 | PFCP | `pfcp` | TS 29.244 §7.5.3 | chưa có (chờ T0.0a) | Story 3 |
| 66 | Namf_Communication_N1N2MessageTransfer | SBI | HTTP | `http` | TS 29.518 §5.2.2.3 | chưa có (chờ T0.0a) | Story 3 |
| 67 | PDU Session Establishment Accept (5GSM PDU) | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.3.2 | chưa có (chờ T0.0a) | Story 3 |
| 68 | DL NAS Transport (5GMM mang PDU Session Est Accept)| N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.11 | chưa có (chờ T0.0a) | Story 3 |
| 69 | NGAP PDUSessionResourceSetupRequest | N2 | NGAP | `ngap` | TS 38.413 §9.2.1.1 | chưa có (chờ T0.0a) | Story 3 |
| 70 | RRCReconfiguration (Thiết lập DRB1 và SDAP QFI 1) | Uu | NR RRC | `nr-rrc.dl.dcch` | TS 38.331 §6.2.2 RRCReconfiguration | chưa có (chờ T0.0a) | Story 3 |
| 71 | RRCReconfigurationComplete | Uu | NR RRC | `nr-rrc.ul.dcch` | TS 38.331 §6.2.2 RRCReconfigurationComplete| chưa có (chờ T0.0a) | Story 3 |
| 72 | NGAP PDUSessionResourceSetupResponse | N2 | NGAP | `ngap` | TS 38.413 §9.2.1.2 | chưa có (chờ T0.0a) | Story 3 |
| 73 | Nsmf_PDUSession_UpdateSMContext Request (Bước 15) | SBI | HTTP | `http` | TS 23.502 §4.3.2.2.1 | chưa có (chờ T0.0a) | Story 3 |
| 74 | Nsmf_PDUSession_UpdateSMContext Response | SBI | HTTP | `http` | TS 29.502 §5.2.2.3 | chưa có (chờ T0.0a) | Story 3 |
| 75 | PFCP Session Modification Request (Cập nhật AN DL Tunnel)| N4 | PFCP | `pfcp` | TS 29.244 §7.5.4.1 | chưa có (chờ T0.0a) | Story 3 |
| 76 | PFCP Session Modification Response | N4 | PFCP | `pfcp` | TS 29.244 §7.5.5 | chưa có (chờ T0.0a) | Story 3 |
| 77 | GTP-U User Data (ICMP Echo Request + QFI Ext Hdr) | N3 | GTP-U | `gtp` | TS 29.281 §5.1 | chưa có (chờ T0.0a) | Story 3 |
| 78 | GTP-U User Data (ICMP Echo Reply + QFI Ext Hdr) | N3 | GTP-U | `gtp` | TS 29.281 §5.1 | chưa có (chờ T0.0a) | Story 3 |
| 79 | PDU Session Modification Command | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.3.9 | chưa có (chờ T0.0a) | Story 3 |
| 80 | PDU Session Modification Complete | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.3.10 | chưa có (chờ T0.0a) | Story 3 |
| 81 | 5GSM PDU Session Release Request | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.3.12 | chưa có (chờ T0.0a) | Story 3 |
| 82 | Nsmf_PDUSession_UpdateSMContext (Release SMContext) | SBI | HTTP | `http` | TS 23.502 §4.3.4.2 | chưa có (chờ T0.0a) | Story 3 |
| 83 | PFCP Session Deletion Request | N4 | PFCP | `pfcp` | TS 29.244 §7.5.6 | chưa có (chờ T0.0a) | Story 3 |
| 84 | PFCP Session Deletion Response | N4 | PFCP | `pfcp` | TS 29.244 §7.5.7 | chưa có (chờ T0.0a) | Story 3 |
| 85 | NGAP PDUSessionResourceReleaseCommand | N2 | NGAP | `ngap` | TS 38.413 §9.2.1.3 | chưa có (chờ T0.0a) | Story 3 |
| 86 | RRCReconfiguration (Giải phóng DRB) | Uu | NR RRC | `nr-rrc.dl.dcch` | TS 38.331 §6.2.2 RRCReconfiguration | chưa có (chờ T0.0a) | Story 3 |
| 87 | RRCReconfigurationComplete (Xác nhận giải phóng) | Uu | NR RRC | `nr-rrc.ul.dcch` | TS 38.331 §6.2.2 RRCReconfigurationComplete| chưa có (chờ T0.0a) | Story 3 |
| 88 | NGAP PDUSessionResourceReleaseResponse | N2 | NGAP | `ngap` | TS 38.413 §9.2.1.4 | chưa có (chờ T0.0a) | Story 3 |
| 89 | 5GSM PDU Session Release Command | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.3.14 | chưa có (chờ T0.0a) | Story 3 |
| 90 | 5GSM PDU Session Release Complete | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.3.15 | chưa có (chờ T0.0a) | Story 3 |
| **S4** | **Trạng thái Nghỉ, Đánh thức và Phân trang (Idle, Inactive, Service Request & Paging)** | | | | | | |
| 91 | NGAP UEContextReleaseRequest (Inactivity) | N2 | NGAP | `ngap` | TS 38.413 §9.2.2.4 | chưa có (chờ T0.0a) | Story 4 |
| 92 | NGAP UEContextReleaseCommand | N2 | NGAP | `ngap` | TS 38.413 §9.2.2.5 | chưa có (chờ T0.0a) | Story 4 |
| 93 | RRCRelease (Chuyển về CM-IDLE) | Uu | NR RRC | `nr-rrc.dl.dcch` | TS 38.331 §6.2.2 RRCRelease | chưa có (chờ T0.0a) | Story 4 |
| 94 | NGAP UEContextReleaseComplete | N2 | NGAP | `ngap` | TS 38.413 §9.2.2.6 | chưa có (chờ T0.0a) | Story 4 |
| 95 | Nsmf_PDUSession_UpdateSMContext (Deactivate UP) | SBI | HTTP | `http` | TS 23.502 §4.2.6 | chưa có (chờ T0.0a) | Story 4 |
| 96 | PFCP Session Modification Request (Deactivate N3 Tunnel)| N4 | PFCP | `pfcp` | TS 29.244 §7.5.4.1 | chưa có (chờ T0.0a) | Story 4 |
| 97 | PFCP Session Modification Response | N4 | PFCP | `pfcp` | TS 29.244 §7.5.5 | chưa có (chờ T0.0a) | Story 4 |
| 98 | RRCRelease (mang suspendConfig chuyển về RRC_INACTIVE)| Uu | NR RRC | `nr-rrc.dl.dcch` | TS 38.331 §6.2.2 RRCRelease | chưa có (chờ T0.0a) | Story 4 |
| 99 | RRCResumeRequest (Khôi phục kết nối) | Uu | NR RRC | `nr-rrc.ul.ccch` | TS 38.331 §6.2.2 RRCResumeRequest | chưa có (chờ T0.0a) | Story 4 |
| 100| RRCResume | Uu | NR RRC | `nr-rrc.dl.dcch` | TS 38.331 §6.2.2 RRCResume | chưa có (chờ T0.0a) | Story 4 |
| 101| RRCResumeComplete | Uu | NR RRC | `nr-rrc.ul.dcch` | TS 38.331 §6.2.2 RRCResumeComplete | chưa có (chờ T0.0a) | Story 4 |
| 102| RRCResumeRequest (mang resumeCause rna-Update) | Uu | NR RRC | `nr-rrc.ul.ccch` | TS 38.331 §6.2.2 RRCResumeRequest | chưa có (chờ T0.0a) | Story 4 |
| 103| PFCP Session Report Request (Downlink Data Notification)| N4 | PFCP | `pfcp` | TS 29.244 §7.5.8.1 | chưa có (chờ T0.0a) | Story 4 |
| 104| PFCP Session Report Response | N4 | PFCP | `pfcp` | TS 29.244 §7.5.9 | chưa có (chờ T0.0a) | Story 4 |
| 105| Namf_Communication_N1N2MessageTransfer (Paging) | SBI | HTTP | `http` | TS 29.518 §5.2.2.3 | chưa có (chờ T0.0a) | Story 4 |
| 106| NGAP Paging | N2 | NGAP | `ngap` | TS 38.413 §9.2.4.1 | chưa có (chờ T0.0a) | Story 4 |
| 107| RRC Paging | Uu | NR RRC | `nr-rrc.pcch` | TS 38.331 §6.2.2 Paging | chưa có (chờ T0.0a) | Story 4 |
| 108| Service Request (Service type = mobile terminated services)| N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.16 | chưa có (chờ T0.0a) | Story 4 |
| 109| Service Accept | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.17 | chưa có (chờ T0.0a) | Story 4 |
| 110| Service Reject | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.18.1 | chưa có (chờ T0.0a) | Story 4 |
| **S5** | **Báo cáo Đo đạc và Chuyển giao Vô tuyến (Measurement & Handover)** | | | | | | |
| 111| MeasurementReport (Sự kiện A1: Phục vụ tốt hơn ngưỡng)| Uu | NR RRC | `nr-rrc.ul.dcch` | TS 38.331 §5.5.4.2 | chưa có (chờ T0.0a) | Story 5 |
| 112| MeasurementReport (Sự kiện A2: Phục vụ xấu hơn ngưỡng)| Uu | NR RRC | `nr-rrc.ul.dcch` | TS 38.331 §5.5.4.3 | chưa có (chờ T0.0a) | Story 5 |
| 113| MeasurementReport (Sự kiện A3: Lân cận tốt hơn phục vụ)| Uu | NR RRC | `nr-rrc.ul.dcch` | TS 38.331 §5.5.4.4 | chưa có (chờ T0.0a) | Story 5 |
| 114| MeasurementReport (Sự kiện A4: Lân cận tốt hơn ngưỡng)| Uu | NR RRC | `nr-rrc.ul.dcch` | TS 38.331 §5.5.4.5 | chưa có (chờ T0.0a) | Story 5 |
| 115| MeasurementReport (Sự kiện A5: Phục vụ xấu và lân cận tốt)| Uu | NR RRC | `nr-rrc.ul.dcch` | TS 38.331 §5.5.4.6 | chưa có (chờ T0.0a) | Story 5 |
| 116| MeasurementReport (Sự kiện A6: Lân cận tốt hơn SCell)| Uu | NR RRC | `nr-rrc.ul.dcch` | TS 38.331 §5.5.4.7 | chưa có (chờ T0.0a) | Story 5 |
| 117| MeasurementReport (Sự kiện B1: Khác hệ thống tốt hơn)| Uu | NR RRC | `nr-rrc.ul.dcch` | TS 38.331 §5.5.4.8 | chưa có (chờ T0.0a) | Story 5 |
| 118| MeasurementReport (Sự kiện B2: Phục vụ xấu và khác hệ thống tốt)| Uu | NR RRC | `nr-rrc.ul.dcch` | TS 38.331 §5.5.4.9 | chưa có (chờ T0.0a) | Story 5 |
| 119| XnAP HandoverRequest | Xn | XnAP | `xnap` | TS 38.423 §9.1.1.1 | chưa có (chờ T0.0a) | Story 5 |
| 120| XnAP HandoverRequestAcknowledge | Xn | XnAP | `xnap` | TS 38.423 §9.1.1.2 | chưa có (chờ T0.0a) | Story 5 |
| 121| RRCReconfiguration (chứa reconfigurationWithSync)| Uu | NR RRC | `nr-rrc.dl.dcch` | TS 38.331 §5.3.5.5.2 | chưa có (chờ T0.0a) | Story 5 |
| 122| RRCReconfigurationComplete (Gửi tới target gNB) | Uu | NR RRC | `nr-rrc.ul.dcch` | TS 38.331 §6.2.2 RRCReconfigurationComplete| chưa có (chờ T0.0a) | Story 5 |
| 123| XnAP SNStatusTransfer | Xn | XnAP | `xnap` | TS 38.423 §9.1.1.4 | chưa có (chờ T0.0a) | Story 5 |
| 124| NGAP PathSwitchRequest | N2 | NGAP | `ngap` | TS 38.413 §9.2.3.8 | chưa có (chờ T0.0a) | Story 5 |
| 125| Nsmf_PDUSession_UpdateSMContext (Path Switch) | SBI | HTTP | `http` | TS 23.502 §4.9.1.2 | chưa có (chờ T0.0a) | Story 5 |
| 126| PFCP Session Modification Request (Switch N3 Downlink)| N4 | PFCP | `pfcp` | TS 29.244 §7.5.4.1 | chưa có (chờ T0.0a) | Story 5 |
| 127| PFCP Session Modification Response | N4 | PFCP | `pfcp` | TS 29.244 §7.5.5 | chưa có (chờ T0.0a) | Story 5 |
| 128| NGAP PathSwitchRequestAcknowledge | N2 | NGAP | `ngap` | TS 38.413 §9.2.3.9 | chưa có (chờ T0.0a) | Story 5 |
| 129| XnAP UEContextRelease | Xn | XnAP | `xnap` | TS 38.423 §9.1.1.5 | chưa có (chờ T0.0a) | Story 5 |
| 130| NGAP HandoverRequired (N2-Handover) | N2 | NGAP | `ngap` | TS 38.413 §9.2.3.1 | chưa có (chờ T0.0a) | Story 5 |
| 131| NGAP HandoverRequest | N2 | NGAP | `ngap` | TS 38.413 §9.2.3.4 | chưa có (chờ T0.0a) | Story 5 |
| 132| NGAP HandoverRequestAcknowledge | N2 | NGAP | `ngap` | TS 38.413 §9.2.3.5 | chưa có (chờ T0.0a) | Story 5 |
| 133| NGAP HandoverCommand | N2 | NGAP | `ngap` | TS 38.413 §9.2.3.2 | chưa có (chờ T0.0a) | Story 5 |
| 134| NGAP UplinkRANStatusTransfer | N2 | NGAP | `ngap` | TS 38.413 §9.2.3.13 | chưa có (chờ T0.0a) | Story 5 |
| 135| NGAP DownlinkRANStatusTransfer | N2 | NGAP | `ngap` | TS 38.413 §9.2.3.14 | chưa có (chờ T0.0a) | Story 5 |
| 136| NGAP HandoverNotify | N2 | NGAP | `ngap` | TS 38.413 §9.2.3.7 | chưa có (chờ T0.0a) | Story 5 |
| 137| Mobility Registration Update Request | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.6 Registration request (mobility updating) | chưa có (chờ T0.0a) | Story 5 |
| 138| Periodic Registration Update Request | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.6 Registration request (periodic updating) | chưa có (chờ T0.0a) | Story 5 |
| **S6** | **Xử lý Sự cố và Hủy Đăng ký (Failure Handling & Deregistration)** | | | | | | |
| 139| RRCReestablishmentRequest (RLF T310 quá hạn) | Uu | NR RRC | `nr-rrc.ul.ccch` | TS 38.331 §6.2.2 RRCReestablishmentRequest| chưa có (chờ T0.0a) | Story 6 |
| 140| RRCReestablishment | Uu | NR RRC | `nr-rrc.dl.dcch` | TS 38.331 §6.2.2 RRCReestablishment | chưa có (chờ T0.0a) | Story 6 |
| 141| RRCReestablishmentComplete | Uu | NR RRC | `nr-rrc.ul.dcch` | TS 38.331 §6.2.2 RRCReestablishmentComplete| chưa có (chờ T0.0a) | Story 6 |
| 142| Registration Reject (Mã nguyên nhân Cause #3) | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.9 | chưa có (chờ T0.0a) | Story 6 |
| 143| Registration Reject (Mã nguyên nhân Cause #7) | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.9 | chưa có (chờ T0.0a) | Story 6 |
| 144| Registration Reject (Mã nguyên nhân Cause #11) | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.9 | chưa có (chờ T0.0a) | Story 6 |
| 145| Deregistration Request (UE-originating switch-off) | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.12 | chưa có (chờ T0.0a) | Story 6 |
| 146| Deregistration Request (UE-originating normal) | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.12 | chưa có (chờ T0.0a) | Story 6 |
| 147| Deregistration Accept (Network-to-UE) | N1 | 5GS NAS | `nas-5gs` | TS 24.501 §8.2.13 | chưa có (chờ T0.0a) | Story 6 |
| **S8** | **Dịch vụ Thoại 5G VoNR và Chuyển về 4G (VoNR & EPS Fallback)** | | | | | | |
| 148| SIP REGISTER (VoNR IMS Registration Khởi tạo) | N3 | SIP | `sip` | RFC 3261 §10.2 | chưa có (chờ T0.0c) | Story 8 |
| 149| SIP 401 Unauthorized (Truy vấn IMS-AKA Challenge)| N3 | SIP | `sip` | RFC 3261 §21.4.2 | chưa có (chờ T0.0c) | Story 8 |
| 150| SIP REGISTER (Kèm IMS-AKA Response) | N3 | SIP | `sip` | RFC 3261 §10.2 | chưa có (chờ T0.0c) | Story 8 |
| 151| SIP 200 OK (IMS Registration Thành công) | N3 | SIP | `sip` | RFC 3261 §21.2.1 | chưa có (chờ T0.0c) | Story 8 |
| 152| SIP INVITE (Khởi tạo cuộc gọi thoại VoNR 5QI 1) | N3 | SIP | `sip` | RFC 3261 §13.2.1 | chưa có (chờ T0.0c) | Story 8 |
| 153| EPS Fallback via RRCRelease với thông tin chuyển hướng | Uu | NR RRC | `nr-rrc.dl.dcch` | TS 38.331 §6.2.2 RRCRelease | chưa có (chờ T0.0a) | Story 8 |
| 154| EPS Fallback via NGAP HandoverRequired to E-UTRA | N2 | NGAP | `ngap` | TS 38.413 §9.2.3.1 Handover Required (EPS fallback) | chưa có (chờ T0.0a) | Story 8 |

---

## 2. Danh mục Bản tin 4G LTE Đối chiếu Đầy đủ

| STT | Tên Bản tin 3GPP | Giao diện | Giao thức | Kênh / Dissector | Mục 3GPP | Frame tham chiếu | Thuộc Kịch bản |
| :---: | :--- | :---: | :---: | :--- | :--- | :--- | :---: |
| **L0** | **Quảng bá và Chọn Cell LTE (Broadcast & Cell Selection)** | | | | | | |
| 155| LTE PSS - Primary Synchronization Signal (Sự kiện PHY)| Uu | PHY Event | `không có trong pcap` | TS 36.211 §6.11.1 | không áp dụng — kiểm bằng tests/test_t7_2a_4g_auth.py | Story 7 |
| 156| LTE SSS - Secondary Synchronization Signal (Sự kiện PHY)| Uu | PHY Event | `không có trong pcap` | TS 36.211 §6.11.2 | không áp dụng — kiểm bằng tests/test_t7_2a_4g_auth.py | Story 7 |
| 157| LTE PBCH - Physical Broadcast Channel (Sự kiện PHY)| Uu | PHY Event | `không có trong pcap` | TS 36.211 §6.6 | không áp dụng — kiểm bằng tests/test_t7_2a_4g_auth.py | Story 7 |
| 158| MasterInformationBlock (LTE MIB) | Uu | LTE RRC | `lte-rrc.bcch.bch` | TS 36.331 §6.2.2 MasterInformationBlock | chưa có (chờ T0.0b) | Story 7 |
| 159| SystemInformationBlockType1 (LTE SIB1) | Uu | LTE RRC | `lte-rrc.bcch.dl.sch` | TS 36.331 §6.2.2 SystemInformationBlockType1| chưa có (chờ T0.0b) | Story 7 |
| 160| LTE SIB2: SystemInformationBlockType2 | Uu | LTE RRC | `lte-rrc.bcch.dl.sch` | TS 36.331 §6.3.1 SystemInformationBlockType2| chưa có (chờ T0.0b) | Story 7 |
| 161| LTE SIB3: SystemInformationBlockType3 (Chung) | Uu | LTE RRC | `lte-rrc.bcch.dl.sch` | TS 36.331 §6.3.1 SystemInformationBlockType3| chưa có (chờ T0.0b) | Story 7 |
| 162| LTE SIB4: SystemInformationBlockType4 (Lân cận cùng tần)| Uu | LTE RRC | `lte-rrc.bcch.dl.sch` | TS 36.331 §6.3.1 SystemInformationBlockType4| chưa có (chờ T0.0b) | Story 7 |
| 163| LTE SIB5: SystemInformationBlockType5 (Khác tần số LTE)| Uu | LTE RRC | `lte-rrc.bcch.dl.sch` | TS 36.331 §6.3.1 SystemInformationBlockType5| chưa có (chờ T0.0b) | Story 7 |
| 164| LTE SIB6: SystemInformationBlockType6 (Khác hệ UTRA) | Uu | LTE RRC | `lte-rrc.bcch.dl.sch` | TS 36.331 §6.3.1 SystemInformationBlockType6| chưa có (chờ T0.0b) | Story 7 |
| 165| LTE SIB7: SystemInformationBlockType7 (Khác hệ GERAN)| Uu | LTE RRC | `lte-rrc.bcch.dl.sch` | TS 36.331 §6.3.1 SystemInformationBlockType7| chưa có (chờ T0.0b) | Story 7 |
| 166| Sự kiện tính toán Tiêu chuẩn S LTE (S-Criterion) | Uu | Math Event | `không có trong pcap` | TS 36.304 §5.2.3.2 | không áp dụng — kiểm bằng tests/test_t7_2a_4g_auth.py | Story 7 |
| 167| Sự kiện tính toán Tiêu chuẩn R LTE (R-Criterion) | Uu | Math Event | `không có trong pcap` | TS 36.304 §5.2.4.6 | không áp dụng — kiểm bằng tests/test_t7_3b_4g_tau_detach.py | Story 7 |
| **L1** | **Truy nhập Ngẫu nhiên và Kết nối RRC LTE (RACH & RRC Connection)** | | | | | | |
| 168| LTE Msg1: Random Access Preamble | Uu | PHY Event | `không có trong pcap` | TS 36.211 §5.7 | không áp dụng — kiểm bằng tests/test_t7_2a_4g_auth.py | Story 7 |
| 169| LTE Msg2: Random Access Response (MAC RAR) | Uu | MAC | `mac-lte` | TS 36.321 §6.1.5 | chưa có (chờ T0.0b) | Story 7 |
| 170| LTE Msg3: RRCConnectionRequest | Uu | LTE RRC | `lte-rrc.ul.ccch` | TS 36.331 §6.2.2 RRCConnectionRequest | chưa có (chờ T0.0b) | Story 7 |
| 171| LTE Msg4: RRCConnectionSetup | Uu | LTE RRC | `lte-rrc.dl.ccch` | TS 36.331 §6.2.2 RRCConnectionSetup | chưa có (chờ T0.0b) | Story 7 |
| 172| RRCConnectionSetupComplete | Uu | LTE RRC | `lte-rrc.ul.dcch` | TS 36.331 §6.2.2 RRCConnectionSetupComplete| chưa có (chờ T0.0b) | Story 7 |
| 173| RRCConnectionReject | Uu | LTE RRC | `lte-rrc.dl.ccch` | TS 36.331 §6.2.2 RRCConnectionReject | chưa có (chờ T0.0b) | Story 7 |
| **L2** | **Thủ tục Đính kèm Toàn trình 4G (LTE Initial Attach & Default Bearer)** | | | | | | |
| 174| Attach Request (EPS NAS EMM) | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.2.4 | chưa có (chờ T0.0b) | Story 7 |
| 175| PDN Connectivity Request (EPS NAS ESM) | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.3.20 | chưa có (chờ T0.0b) | Story 7 |
| 176| S1AP InitialUEMessage (mang Attach Request) | S1-MME | S1AP | `s1ap` | TS 36.413 §9.1.7.1 | chưa có (chờ T0.0b) | Story 7 |
| 177| 4G Identity Request | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.2.18 | chưa có (chờ T0.0b) | Story 7 |
| 178| 4G Identity Response | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.2.19 | chưa có (chờ T0.0b) | Story 7 |
| 179| S6a Authentication-Information-Request (AIR) | S6a | Diameter | `diameter` | TS 29.272 §7.2.5 | chưa có (chờ T0.0b) | Story 7 |
| 180| S6a Authentication-Information-Answer (AIA) | S6a | Diameter | `diameter` | TS 29.272 §7.2.6 | chưa có (chờ T0.0b) | Story 7 |
| 181| Authentication Request (EPS-AKA: RAND, AUTN) | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.2.7 | chưa có (chờ T0.0b) | Story 7 |
| 182| Authentication Response (RES) | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.2.8 | chưa có (chờ T0.0b) | Story 7 |
| 183| Authentication Failure (Mã lỗi MAC failure) | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.2.5 | chưa có (chờ T0.0b) | Story 7 |
| 184| Authentication Failure (Mã lỗi Synch failure và AUTS)| Uu | EPS NAS | `nas-eps` | TS 24.301 §8.2.5 | chưa có (chờ T0.0b) | Story 7 |
| 185| Authentication Reject | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.2.6 | chưa có (chờ T0.0b) | Story 7 |
| 186| NAS Security Mode Command | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.2.20 | chưa có (chờ T0.0b) | Story 7 |
| 187| NAS Security Mode Complete | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.2.21 | chưa có (chờ T0.0b) | Story 7 |
| 188| NAS Security Mode Reject | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.2.22 | chưa có (chờ T0.0b) | Story 7 |
| 189| ESM Information Request (Đứng TRƯỚC ULR) | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.3.13 | chưa có (chờ T0.0b) | Story 7 |
| 190| ESM Information Response | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.3.14 | chưa có (chờ T0.0b) | Story 7 |
| 191| S6a Update-Location-Request (ULR) | S6a | Diameter | `diameter` | TS 29.272 §7.2.3 | chưa có (chờ T0.0b) | Story 7 |
| 192| S6a Update-Location-Answer (ULA) | S6a | Diameter | `diameter` | TS 29.272 §7.2.4 | chưa có (chờ T0.0b) | Story 7 |
| 193| GTPv2-C Create Session Request | S11 | GTPv2-C | `gtpv2` | TS 29.274 §7.2.1 | chưa có (chờ T0.0b) | Story 7 |
| 194| GTPv2-C Create Session Response | S11 | GTPv2-C | `gtpv2` | TS 29.274 §7.2.2 | chưa có (chờ T0.0b) | Story 7 |
| 195| S1AP InitialContextSetupRequest | S1-MME | S1AP | `s1ap` | TS 36.413 §9.1.4.1 | chưa có (chờ T0.0b) | Story 7 |
| 196| RRC SecurityModeCommand (Bảo mật AS LTE) | Uu | LTE RRC | `lte-rrc.dl.dcch` | TS 36.331 §6.2.2 SecurityModeCommand | chưa có (chờ T0.0b) | Story 7 |
| 197| RRC SecurityModeComplete | Uu | LTE RRC | `lte-rrc.ul.dcch` | TS 36.331 §6.2.2 SecurityModeComplete | chưa có (chờ T0.0b) | Story 7 |
| 198| UECapabilityEnquiry (Truy vấn sau khi AS an toàn) | Uu | LTE RRC | `lte-rrc.dl.dcch` | TS 36.331 §6.2.2 UECapabilityEnquiry | chưa có (chờ T0.0b) | Story 7 |
| 199| UECapabilityInformation (Báo cáo năng lực E-UTRA) | Uu | LTE RRC | `lte-rrc.ul.dcch` | TS 36.331 §6.2.2 UECapabilityInformation | chưa có (chờ T0.0b) | Story 7 |
| 200| S1AP UECapabilityInfoIndication | S1-MME | S1AP | `s1ap` | TS 36.413 §9.1.10 | chưa có (chờ T0.0b) | Story 7 |
| 201| Attach Accept (EPS NAS EMM) | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.2.1 | chưa có (chờ T0.0b) | Story 7 |
| 202| Activate Default EPS Bearer Context Request (ESM) | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.3.6 | chưa có (chờ T0.0b) | Story 7 |
| 203| RRCConnectionReconfiguration (chở Attach Accept) | Uu | LTE RRC | `lte-rrc.dl.dcch` | TS 36.331 §6.2.2 RRCConnectionReconfiguration| chưa có (chờ T0.0b) | Story 7 |
| 204| RRCConnectionReconfigurationComplete | Uu | LTE RRC | `lte-rrc.ul.dcch` | TS 36.331 §6.2.2 RRCConnectionReconfigurationComplete| chưa có (chờ T0.0b) | Story 7 |
| 205| S1AP InitialContextSetupResponse | S1-MME | S1AP | `s1ap` | TS 36.413 §9.1.4.3 | chưa có (chờ T0.0b) | Story 7 |
| 206| Attach Complete | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.2.2 | chưa có (chờ T0.0b) | Story 7 |
| 207| Activate Default EPS Bearer Context Accept | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.3.4 | chưa có (chờ T0.0b) | Story 7 |
| 208| GTPv2-C Modify Bearer Request | S11 | GTPv2-C | `gtpv2` | TS 29.274 §7.2.7 | chưa có (chờ T0.0b) | Story 7 |
| 209| GTPv2-C Modify Bearer Response | S11 | GTPv2-C | `gtpv2` | TS 29.274 §7.2.8 | chưa có (chờ T0.0b) | Story 7 |
| **L3** | **Trạng thái Nghỉ và Phân trang LTE (Idle, Paging & Service Request)** | | | | | | |
| 210| S1AP UEContextReleaseRequest (Inactivity) | S1-MME | S1AP | `s1ap` | TS 36.413 §9.1.4.5 | chưa có (chờ T0.0b) | Story 7 |
| 211| GTPv2-C Release Access Bearers Request | S11 | GTPv2-C | `gtpv2` | TS 29.274 §7.2.21 | chưa có (chờ T0.0b) | Story 7 |
| 212| GTPv2-C Release Access Bearers Response | S11 | GTPv2-C | `gtpv2` | TS 29.274 §7.2.22 | chưa có (chờ T0.0b) | Story 7 |
| 213| S1AP UEContextReleaseCommand | S1-MME | S1AP | `s1ap` | TS 36.413 §9.1.4.6 | chưa có (chờ T0.0b) | Story 7 |
| 214| RRCConnectionRelease (Chuyển về ECM-IDLE) | Uu | LTE RRC | `lte-rrc.dl.dcch` | TS 36.331 §6.2.2 RRCConnectionRelease | chưa có (chờ T0.0b) | Story 7 |
| 215| S1AP UEContextReleaseComplete | S1-MME | S1AP | `s1ap` | TS 36.413 §9.1.4.7 | chưa có (chờ T0.0b) | Story 7 |
| 216| Downlink Data Notification (DDN) | S11 | GTPv2-C | `gtpv2` | TS 29.274 §7.2.11.1 | chưa có (chờ T0.0b) | Story 7 |
| 217| Downlink Data Notification Acknowledge | S11 | GTPv2-C | `gtpv2` | TS 29.274 §7.2.11.2 | chưa có (chờ T0.0b) | Story 7 |
| 218| S1AP Paging | S1-MME | S1AP | `s1ap` | TS 36.413 §9.1.6 | chưa có (chờ T0.0b) | Story 7 |
| 219| LTE RRC Paging | Uu | LTE RRC | `lte-rrc.pcch` | TS 36.331 §6.2.2 Paging | chưa có (chờ T0.0b) | Story 7 |
| 220| Service Request (4 bytes MAC) | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.2.25 | chưa có (chờ T0.0b) | Story 7 |
| **L4** | **Cập nhật Vùng Định vị và Tách mạng LTE (TAU & Detach)** | | | | | | |
| 221| Tracking Area Update Request (Periodic Update) | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.2.29 | chưa có (chờ T0.0b) | Story 7 |
| 222| Tracking Area Update Request (Mobility Update) | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.2.29 | chưa có (chờ T0.0b) | Story 7 |
| 223| Tracking Area Update Accept | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.2.26 | chưa có (chờ T0.0b) | Story 7 |
| 224| Tracking Area Update Complete | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.2.27 | chưa có (chờ T0.0b) | Story 7 |
| 225| S10 Context Request (Đổi MME) | S10 | GTPv2-C | `gtpv2` | TS 29.274 §7.3.5 | chưa có (chờ T0.0b) | Story 7 |
| 226| S10 Context Response | S10 | GTPv2-C | `gtpv2` | TS 29.274 §7.3.6 | chưa có (chờ T0.0b) | Story 7 |
| 227| S10 Context Acknowledge | S10 | GTPv2-C | `gtpv2` | TS 29.274 §7.3.7 | chưa có (chờ T0.0b) | Story 7 |
| 228| Detach Request (UE-originating switch-off) | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.2.11.1 | chưa có (chờ T0.0b) | Story 7 |
| 229| Detach Request (UE-originating normal) | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.2.11.1 | chưa có (chờ T0.0b) | Story 7 |
| 230| Detach Accept (Network-to-UE) | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.2.10.1 | chưa có (chờ T0.0b) | Story 7 |
| **L5** | **Đo đạc và Chuyển giao 4G LTE (Measurement, X2 & S1 Handover)** | | | | | | |
| 231| RRCConnectionReconfiguration (chứa measConfig LTE)| Uu | LTE RRC | `lte-rrc.dl.dcch` | TS 36.331 §5.5.2 | chưa có (chờ T0.0b) | Story 7 |
| 232| MeasurementReport LTE (Sự kiện A3) | Uu | LTE RRC | `lte-rrc.ul.dcch` | TS 36.331 §5.5.4.4 | chưa có (chờ T0.0b) | Story 7 |
| 233| Measurement Gap Pattern Configuration | Uu | LTE RRC | `lte-rrc.dl.dcch` | TS 36.133 §8.1.2 | chưa có (chờ T0.0b) | Story 7 |
| 234| X2AP HandoverRequest | X2 | X2AP | `x2ap` | TS 36.423 §9.1.1.1 | chưa có (chờ T0.0b) | Story 7 |
| 235| X2AP HandoverRequestAcknowledge | X2 | X2AP | `x2ap` | TS 36.423 §9.1.1.2 | chưa có (chờ T0.0b) | Story 7 |
| 236| RRCConnectionReconfiguration (mobilityControlInfo)| Uu | LTE RRC | `lte-rrc.dl.dcch` | TS 36.331 §5.3.5.4 | chưa có (chờ T0.0b) | Story 7 |
| 237| RRCConnectionReconfigurationComplete (Target eNB) | Uu | LTE RRC | `lte-rrc.ul.dcch` | TS 36.331 §6.2.2 RRCConnectionReconfigurationComplete| chưa có (chờ T0.0b) | Story 7 |
| 238| X2AP SNStatusTransfer | X2 | X2AP | `x2ap` | TS 36.423 §9.1.1.4 | chưa có (chờ T0.0b) | Story 7 |
| 239| S1AP PathSwitchRequest | S1-MME | S1AP | `s1ap` | TS 36.413 §9.1.5.8 | chưa có (chờ T0.0b) | Story 7 |
| 240| S1AP PathSwitchRequestAcknowledge | S1-MME | S1AP | `s1ap` | TS 36.413 §9.1.5.9 | chưa có (chờ T0.0b) | Story 7 |
| 241| X2AP UEContextRelease | X2 | X2AP | `x2ap` | TS 36.423 §9.1.1.5 | chưa có (chờ T0.0b) | Story 7 |
| 242| S1AP HandoverRequired | S1-MME | S1AP | `s1ap` | TS 36.413 §9.1.5.1 | chưa có (chờ T0.0b) | Story 7 |
| 243| S1AP HandoverRequest | S1-MME | S1AP | `s1ap` | TS 36.413 §9.1.5.4 | chưa có (chờ T0.0b) | Story 7 |
| 244| S1AP HandoverRequestAcknowledge | S1-MME | S1AP | `s1ap` | TS 36.413 §9.1.5.5 | chưa có (chờ T0.0b) | Story 7 |
| 245| S1AP HandoverCommand | S1-MME | S1AP | `s1ap` | TS 36.413 §9.1.5.2 | chưa có (chờ T0.0b) | Story 7 |
| 246| S1AP eNBStatusTransfer | S1-MME | S1AP | `s1ap` | TS 36.413 §9.1.5.13 | chưa có (chờ T0.0b) | Story 7 |
| 247| S1AP MMEStatusTransfer | S1-MME | S1AP | `s1ap` | TS 36.413 §9.1.5.14 | chưa có (chờ T0.0b) | Story 7 |
| 248| S1AP HandoverNotify | S1-MME | S1AP | `s1ap` | TS 36.413 §9.1.5.7 | chưa có (chờ T0.0b) | Story 7 |
| **L6** | **Dịch vụ Thoại VoLTE và Kênh mang Chuyên dụng QCI 1 (VoLTE Dedicated Bearer)** | | | | | | |
| 249| SIP REGISTER (VoLTE IMS Registration Khởi tạo) | S1-U | SIP | `sip` | RFC 3261 §10.2 | chưa có (chờ T0.0c) | Story 7 |
| 250| SIP 401 Unauthorized (IMS-AKA Challenge) | S1-U | SIP | `sip` | RFC 3261 §21.4.2 | chưa có (chờ T0.0c) | Story 7 |
| 251| SIP REGISTER (Kèm Authentication Response) | S1-U | SIP | `sip` | RFC 3261 §10.2 | chưa có (chờ T0.0c) | Story 7 |
| 252| SIP 200 OK (Đăng ký IMS Thành công) | S1-U | SIP | `sip` | RFC 3261 §21.2.1 | chưa có (chờ T0.0c) | Story 7 |
| 253| SIP INVITE (Thiết lập cuộc gọi thoại VoLTE) | S1-U | SIP | `sip` | RFC 3261 §13.2.1 | chưa có (chờ T0.0c) | Story 7 |
| 254| Diameter Rx AA-Request (AAR) | Rx | Diameter | `diameter` | TS 29.214 §5.6.1 | chưa có (chờ T0.0c) | Story 7 |
| 255| Diameter Rx AA-Answer (AAA) | Rx | Diameter | `diameter` | TS 29.214 §5.6.2 | chưa có (chờ T0.0c) | Story 7 |
| 256| Diameter Gx Re-Auth-Request (RAR) | Gx | Diameter | `diameter` | TS 29.212 §5.6.4 | chưa có (chờ T0.0c) | Story 7 |
| 257| Diameter Gx Re-Auth-Answer (RAA) | Gx | Diameter | `diameter` | TS 29.212 §5.6.5 | chưa có (chờ T0.0c) | Story 7 |
| 258| GTPv2-C Create Bearer Request (QCI 1 VoLTE) | S11 | GTPv2-C | `gtpv2` | TS 29.274 §7.2.3 | chưa có (chờ T0.0c) | Story 7 |
| 259| S1AP E-RABSetupRequest | S1-MME | S1AP | `s1ap` | TS 36.413 §9.1.3.1 | chưa có (chờ T0.0c) | Story 7 |
| 260| Activate Dedicated EPS Bearer Context Request (ESM) | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.3.3 | chưa có (chờ T0.0c) | Story 7 |
| 261| RRCConnectionReconfiguration (Dedicated Bearer QCI 1)| Uu | LTE RRC | `lte-rrc.dl.dcch` | TS 36.331 §6.2.2 RRCConnectionReconfiguration| chưa có (chờ T0.0c) | Story 7 |
| 262| RRCConnectionReconfigurationComplete | Uu | LTE RRC | `lte-rrc.ul.dcch` | TS 36.331 §6.2.2 RRCConnectionReconfigurationComplete| chưa có (chờ T0.0c) | Story 7 |
| 263| Activate Dedicated EPS Bearer Context Accept | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.3.1 | chưa có (chờ T0.0c) | Story 7 |
| 264| S1AP E-RABSetupResponse | S1-MME | S1AP | `s1ap` | TS 36.413 §9.1.3.2 | chưa có (chờ T0.0c) | Story 7 |
| 265| GTPv2-C Create Bearer Response | S11 | GTPv2-C | `gtpv2` | TS 29.274 §7.2.4 | chưa có (chờ T0.0c) | Story 7 |
| 266| SIP 183 Session Progress (SDP Early Media) | S1-U | SIP | `sip` | RFC 3261 §21.1.5 | chưa có (chờ T0.0c) | Story 7 |
| 267| SIP PRACK | S1-U | SIP | `sip` | RFC 3262 §4 | chưa có (chờ T0.0c) | Story 7 |
| 268| SIP 200 OK (PRACK) | S1-U | SIP | `sip` | RFC 3261 §21.2.1 | chưa có (chờ T0.0c) | Story 7 |
| 269| SIP UPDATE | S1-U | SIP | `sip` | RFC 3311 §5.1 | chưa có (chờ T0.0c) | Story 7 |
| 270| SIP 200 OK (UPDATE) | S1-U | SIP | `sip` | RFC 3261 §21.2.1 | chưa có (chờ T0.0c) | Story 7 |
| 271| SIP 180 Ringing | S1-U | SIP | `sip` | RFC 3261 §21.1.2 | chưa có (chờ T0.0c) | Story 7 |
| 272| SIP 200 OK (INVITE Answer) | S1-U | SIP | `sip` | RFC 3261 §21.2.1 | chưa có (chờ T0.0c) | Story 7 |
| 273| SIP ACK | S1-U | SIP | `sip` | RFC 3261 §13.2.2.4 | chưa có (chờ T0.0c) | Story 7 |
| 274| SIP BYE (Kết thúc cuộc gọi thoại) | S1-U | SIP | `sip` | RFC 3261 §15.1.1 | chưa có (chờ T0.0c) | Story 7 |
| 275| SIP 200 OK (BYE) | S1-U | SIP | `sip` | RFC 3261 §21.2.1 | chưa có (chờ T0.0c) | Story 7 |
| 276| S1AP E-RABReleaseCommand | S1-MME | S1AP | `s1ap` | TS 36.413 §9.1.3.5 | chưa có (chờ T0.0c) | Story 7 |
| 277| Deactivate EPS Bearer Context Request | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.3.12 | chưa có (chờ T0.0c) | Story 7 |
| 278| Deactivate EPS Bearer Context Accept | Uu | EPS NAS | `nas-eps` | TS 24.301 §8.3.11 | chưa có (chờ T0.0c) | Story 7 |
| 279| S1AP E-RABReleaseResponse | S1-MME | S1AP | `s1ap` | TS 36.413 §9.1.3.6 | chưa có (chờ T0.0c) | Story 7 |
| 280| GTPv2-C Delete Bearer Request | S11 | GTPv2-C | `gtpv2` | TS 29.274 §7.2.9.2 | chưa có (chờ T0.0c) | Story 7 |
| 281| GTPv2-C Delete Bearer Response | S11 | GTPv2-C | `gtpv2` | TS 29.274 §7.2.10.2 | chưa có (chờ T0.0c) | Story 7 |
| **L7** | **Sự cố và Tái lập Kết nối RRC LTE (Failure & RRC Connection Re-establishment)** | | | | | | |
| 282| LTE RRCConnectionReestablishmentRequest (RLF) | Uu | LTE RRC | `lte-rrc.ul.ccch` | TS 36.331 §6.2.2 RRCConnectionReestablishmentRequest| chưa có (chờ T0.0b) | Story 7 |
| 283| LTE RRCConnectionReestablishment | Uu | LTE RRC | `lte-rrc.dl.ccch` | TS 36.331 §6.2.2 RRCConnectionReestablishment | chưa có (chờ T0.0b) | Story 7 |
| 284| LTE RRCConnectionReestablishmentComplete | Uu | LTE RRC | `lte-rrc.ul.dcch` | TS 36.331 §6.2.2 RRCConnectionReestablishmentComplete| chưa có (chờ T0.0b) | Story 7 |
| 285| LTE RRCConnectionReestablishmentReject | Uu | LTE RRC | `lte-rrc.dl.ccch` | TS 36.331 §6.2.2 RRCConnectionReestablishmentReject| chưa có (chờ T0.0b) | Story 7 |
