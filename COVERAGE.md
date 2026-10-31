# COVERAGE.md — Bảng Theo dõi Độ phủ Bản tin và Tiêu chuẩn Nghiệm thu

Quy tắc nghiệm thu: Một Story chỉ được coi là hoàn thành nghiệm thu khi **toàn bộ các dòng thuộc Story đó có đủ 4 dấu tích xanh (✅)**.

---

## 1. Danh mục Bản tin 5G SA

| STT | Tên Bản tin 3GPP | Giao diện | Giao thức | Thuộc Kịch bản (Story) | Wireshark Giải mã Hợp lệ | Đã So sánh Trace Thật (srsRAN/Open5GS) | Có Giải thích Tiếng Việt Chi tiết |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **S0** | **Quảng bá và Chọn Cell** | | | | | | |
| 1 | PSS / SSS / PBCH (Sự kiện Lớp vật lý) | Uu | PHY Event | Story 0 | [ ] | [ ] | [ ] |
| 2 | MIB (MasterInformationBlock) | Uu | NR RRC (BCCH-BCH) | Story 0 | [ ] | [ ] | [ ] |
| 3 | SIB1 (SystemInformationBlockType1) | Uu | NR RRC (BCCH-DL-SCH) | Story 0 | [ ] | [ ] | [ ] |
| 4 | SIB2 (Intra-frequency Cell Reselection) | Uu | NR RRC (BCCH-DL-SCH) | Story 0 | [ ] | [ ] | [ ] |
| 5 | SIB3 (Inter-frequency Cell Reselection) | Uu | NR RRC (BCCH-DL-SCH) | Story 0 | [ ] | [ ] | [ ] |
| 6 | SIB4 (Inter-RAT E-UTRA Reselection) | Uu | NR RRC (BCCH-DL-SCH) | Story 0 | [ ] | [ ] | [ ] |
| 7 | SIB5 (Other System Information) | Uu | NR RRC (BCCH-DL-SCH) | Story 0 | [ ] | [ ] | [ ] |
| 8 | RRCSystemInfoRequest (Tùy chọn) | Uu | NR RRC (UL-CCCH) | Story 0 | [ ] | [ ] | [ ] |
| **S1** | **Truy nhập Ngẫu nhiên và Thiết lập RRC** | | | | | | |
| 9 | Msg1: PRACH Preamble | Uu | MAC | Story 1 | [ ] | [ ] | [ ] |
| 10 | Msg2: MAC RAR (Random Access Response) | Uu | MAC | Story 1 | [ ] | [ ] | [ ] |
| 11 | Msg3: RRCSetupRequest | Uu | NR RRC (UL-CCCH) | Story 1 | [ ] | [ ] | [ ] |
| 12 | Msg4: RRCSetup + Contention Resolution | Uu | NR RRC (DL-CCCH) | Story 1 | [ ] | [ ] | [ ] |
| 13 | RRCSetupComplete | Uu | NR RRC (UL-DCCH) | Story 1 | [ ] | [ ] | [ ] |
| 14 | RRCReject | Uu | NR RRC (DL-CCCH) | Story 1 | [ ] | [ ] | [ ] |
| **S2** | **Đăng ký và Bảo mật 5G (Registration & Security)** | | | | | | |
| 15 | NGSetupRequest | N2 | NGAP | Story 2 | [ ] | [ ] | [ ] |
| 16 | NGSetupResponse | N2 | NGAP | Story 2 | [ ] | [ ] | [ ] |
| 17 | InitialUEMessage (chứa Registration Request) | N2 | NGAP | Story 2 | [ ] | [ ] | [ ] |
| 18 | Registration Request | N1 | 5GS NAS (5GMM) | Story 2 | [ ] | [ ] | [ ] |
| 19 | Identity Request | N1 | 5GS NAS (5GMM) | Story 2 | [ ] | [ ] | [ ] |
| 20 | Identity Response | N1 | 5GS NAS (5GMM) | Story 2 | [ ] | [ ] | [ ] |
| 21 | Nausf_UEAuthentication_Authenticate Request | SBI | HTTP/JSON | Story 2 | [ ] | [ ] | [ ] |
| 22 | Nudm_UEAuthentication_Get Request | SBI | HTTP/JSON | Story 2 | [ ] | [ ] | [ ] |
| 23 | Nudm_UEAuthentication_Get Response (Vector 5G-AKA)| SBI | HTTP/JSON | Story 2 | [ ] | [ ] | [ ] |
| 24 | Nausf_UEAuthentication_Authenticate Response | SBI | HTTP/JSON | Story 2 | [ ] | [ ] | [ ] |
| 25 | Authentication Request (RAND, AUTN, ngKSI, ABBA)| N1 | 5GS NAS (5GMM) | Story 2 | [ ] | [ ] | [ ] |
| 26 | Authentication Response (RES*) | N1 | 5GS NAS (5GMM) | Story 2 | [ ] | [ ] | [ ] |
| 27 | Authentication Failure (MAC failure / Synch + AUTS)| N1 | 5GS NAS (5GMM) | Story 2 | [ ] | [ ] | [ ] |
| 28 | Authentication Reject | N1 | 5GS NAS (5GMM) | Story 2 | [ ] | [ ] | [ ] |
| 29 | NAS Security Mode Command | N1 | 5GS NAS (5GMM) | Story 2 | [ ] | [ ] | [ ] |
| 30 | NAS Security Mode Complete (mang IMEISV) | N1 | 5GS NAS (5GMM) | Story 2 | [ ] | [ ] | [ ] |
| 31 | Nudm_UECM_Registration | SBI | HTTP/JSON | Story 2 | [ ] | [ ] | [ ] |
| 32 | Nudm_SDM_Get (Subscription Data) | SBI | HTTP/JSON | Story 2 | [ ] | [ ] | [ ] |
| 33 | Nudm_SDM_Subscribe | SBI | HTTP/JSON | Story 2 | [ ] | [ ] | [ ] |
| 34 | NGAP InitialContextSetupRequest | N2 | NGAP | Story 2 | [ ] | [ ] | [ ] |
| 35 | UECapabilityEnquiry | Uu | NR RRC (DL-DCCH) | Story 2 | [ ] | [ ] | [ ] |
| 36 | UECapabilityInformation (n41, n78, b1..b28, CA, PC3)| Uu | NR RRC (UL-DCCH) | Story 2 | [ ] | [ ] | [ ] |
| 37 | NGAP UERadioCapabilityInfoIndication | N2 | NGAP | Story 2 | [ ] | [ ] | [ ] |
| 38 | RRC SecurityModeCommand (AS Security) | Uu | NR RRC (DL-DCCH) | Story 2 | [ ] | [ ] | [ ] |
| 39 | RRC SecurityModeComplete | Uu | NR RRC (UL-DCCH) | Story 2 | [ ] | [ ] | [ ] |
| 40 | RRCReconfiguration (SRB2, measConfig) | Uu | NR RRC (DL-DCCH) | Story 2 | [ ] | [ ] | [ ] |
| 41 | RRCReconfigurationComplete | Uu | NR RRC (UL-DCCH) | Story 2 | [ ] | [ ] | [ ] |
| 42 | NGAP InitialContextSetupResponse | N2 | NGAP | Story 2 | [ ] | [ ] | [ ] |
| 43 | Registration Accept (5G-GUTI, TAI list, T3512, VoPS)| N1 | 5GS NAS (5GMM) | Story 2 | [ ] | [ ] | [ ] |
| 44 | Registration Complete | N1 | 5GS NAS (5GMM) | Story 2 | [ ] | [ ] | [ ] |
| 45 | Configuration Update Command | N1 | 5GS NAS (5GMM) | Story 2 | [ ] | [ ] | [ ] |
| **S3** | **Phiên Dữ liệu PDU Session** | | | | | | |
| 46 | UL NAS Transport (PDU Session Establishment Req) | N1 | 5GS NAS (5GMM/5GSM)| Story 3 | [ ] | [ ] | [ ] |
| 47 | Nsmf_PDUSession_CreateSMContext Request / Response | SBI | HTTP/JSON | Story 3 | [ ] | [ ] | [ ] |
| 48 | Npcf_SMPolicyControl_Create Request / Response | SBI | HTTP/JSON | Story 3 | [ ] | [ ] | [ ] |
| 49 | PFCP Association Setup Request / Response | N4 | PFCP | Story 3 | [ ] | [ ] | [ ] |
| 50 | PFCP Session Establishment Request (PDR, FAR, QER) | N4 | PFCP | Story 3 | [ ] | [ ] | [ ] |
| 51 | PFCP Session Establishment Response | N4 | PFCP | Story 3 | [ ] | [ ] | [ ] |
| 52 | Namf_Communication_N1N2MessageTransfer | SBI | HTTP/JSON | Story 3 | [ ] | [ ] | [ ] |
| 53 | NGAP PDUSessionResourceSetupRequest | N2 | NGAP | Story 3 | [ ] | [ ] | [ ] |
| 54 | DL NAS Transport (PDU Session Establishment Accept) | N1 | 5GS NAS (5GSM) | Story 3 | [ ] | [ ] | [ ] |
| 55 | RRCReconfiguration (DRB1, SDAP QFI 1) | Uu | NR RRC (DL-DCCH) | Story 3 | [ ] | [ ] | [ ] |
| 56 | RRCReconfigurationComplete | Uu | NR RRC (UL-DCCH) | Story 3 | [ ] | [ ] | [ ] |
| 57 | NGAP PDUSessionResourceSetupResponse | N2 | NGAP | Story 3 | [ ] | [ ] | [ ] |
| 58 | PFCP Session Modification Request / Response | N4 | PFCP | Story 3 | [ ] | [ ] | [ ] |
| 59 | GTP-U User Data (ICMP Echo Request + QFI Ext Hdr) | N3 | GTP-U / IP | Story 3 | [ ] | [ ] | [ ] |
| 60 | GTP-U User Data (ICMP Echo Reply + QFI Ext Hdr) | N3 | GTP-U / IP | Story 3 | [ ] | [ ] | [ ] |
| 61 | PDU Session Modification Command / Complete | N1 | 5GS NAS (5GSM) | Story 3 | [ ] | [ ] | [ ] |
| 62 | PDU Session Release Request / Command / Complete | N1/N2/N4| NAS / NGAP / PFCP | Story 3 | [ ] | [ ] | [ ] |
| **S4** | **Idle, Inactive, Service Request, Paging** | | | | | | |
| 63 | NGAP UEContextReleaseRequest (Inactivity) | N2 | NGAP | Story 4 | [ ] | [ ] | [ ] |
| 64 | NGAP UEContextReleaseCommand | N2 | NGAP | Story 4 | [ ] | [ ] | [ ] |
| 65 | RRCRelease (về CM-IDLE) | Uu | NR RRC (DL-DCCH) | Story 4 | [ ] | [ ] | [ ] |
| 66 | NGAP UEContextReleaseComplete | N2 | NGAP | Story 4 | [ ] | [ ] | [ ] |
| 67 | RRCRelease mang suspendConfig (RRC_INACTIVE) | Uu | NR RRC (DL-DCCH) | Story 4 | [ ] | [ ] | [ ] |
| 68 | RRCResumeRequest | Uu | NR RRC (UL-CCCH) | Story 4 | [ ] | [ ] | [ ] |
| 69 | RRCResume | Uu | NR RRC (DL-DCCH) | Story 4 | [ ] | [ ] | [ ] |
| 70 | RRCResumeComplete | Uu | NR RRC (UL-DCCH) | Story 4 | [ ] | [ ] | [ ] |
| 71 | PFCP Session Report Request (Downlink Data Notification)| N4 | PFCP | Story 4 | [ ] | [ ] | [ ] |
| 72 | NGAP Paging | N2 | NGAP | Story 4 | [ ] | [ ] | [ ] |
| 73 | RRC Paging | Uu | NR RRC (PCCH) | Story 4 | [ ] | [ ] | [ ] |
| 74 | Service Request (mt-Access) | N1 | 5GS NAS (5GMM) | Story 4 | [ ] | [ ] | [ ] |
| 75 | Service Accept / Service Reject | N1 | 5GS NAS (5GMM) | Story 4 | [ ] | [ ] | [ ] |
| **S5** | **Tính Di động (Handover)** | | | | | | |
| 76 | MeasurementReport (Sự kiện A3) | Uu | NR RRC (UL-DCCH) | Story 5 | [ ] | [ ] | [ ] |
| 77 | XnAP HandoverRequest | Xn | XnAP | Story 5 | [ ] | [ ] | [ ] |
| 78 | XnAP HandoverRequestAcknowledge | Xn | XnAP | Story 5 | [ ] | [ ] | [ ] |
| 79 | RRCReconfiguration (reconfigurationWithSync) | Uu | NR RRC (DL-DCCH) | Story 5 | [ ] | [ ] | [ ] |
| 80 | XnAP SNStatusTransfer | Xn | XnAP | Story 5 | [ ] | [ ] | [ ] |
| 81 | NGAP PathSwitchRequest | N2 | NGAP | Story 5 | [ ] | [ ] | [ ] |
| 82 | NGAP PathSwitchRequestAcknowledge | N2 | NGAP | Story 5 | [ ] | [ ] | [ ] |
| 83 | XnAP UEContextRelease | Xn | XnAP | Story 5 | [ ] | [ ] | [ ] |
| 84 | NGAP HandoverRequired / Request / RequestAck / Command | N2 | NGAP | Story 5 | [ ] | [ ] | [ ] |
| 85 | Mobility / Periodic Registration Update | N1 | 5GS NAS (5GMM) | Story 5 | [ ] | [ ] | [ ] |
| **S6** | **Xử lý Sự cố và Hủy Đăng ký** | | | | | | |
| 86 | RRCReestablishmentRequest (RLF) | Uu | NR RRC (UL-CCCH) | Story 6 | [ ] | [ ] | [ ] |
| 87 | RRCReestablishment | Uu | NR RRC (DL-DCCH) | Story 6 | [ ] | [ ] | [ ] |
| 88 | RRCReestablishmentComplete | Uu | NR RRC (UL-DCCH) | Story 6 | [ ] | [ ] | [ ] |
| 89 | Registration Reject (Mã nguyên nhân 3GPP #3, #7, #11)| N1 | 5GS NAS (5GMM) | Story 6 | [ ] | [ ] | [ ] |
| 90 | Deregistration Request (UE switch-off / normal) | N1 | 5GS NAS (5GMM) | Story 6 | [ ] | [ ] | [ ] |
| 91 | Deregistration Accept | N1 | 5GS NAS (5GMM) | Story 6 | [ ] | [ ] | [ ] |
| **S7** | **Dịch vụ Thoại 5G VoNR** | | | | | | |
| 92 | SIP REGISTER / 401 Unauthorized / 200 OK | N3/IMS | SIP / UDP | Story 8 | [ ] | [ ] | [ ] |
| 93 | SIP INVITE (VoNR 5QI 1 Call Setup) | N3/IMS | SIP / UDP | Story 8 | [ ] | [ ] | [ ] |
| 94 | EPS Fallback (Redirection / Handover sang 4G LTE) | Uu/N2 | NR RRC / NGAP | Story 8 | [ ] | [ ] | [ ] |

---

## 2. Danh mục Bản tin 4G LTE Đối chiếu

| STT | Tên Bản tin 3GPP | Giao diện | Giao thức | Thuộc Kịch bản (Story) | Wireshark Giải mã Hợp lệ | Đã So sánh Trace Thật | Có Giải thích Tiếng Việt Chi tiết |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **L0** | **Quảng bá và Chọn Cell LTE** | | | | | | |
| 95 | LTE MIB (dl-Bandwidth, phich-Config, SFN) | Uu | LTE RRC (BCCH-BCH) | Story 7 | [ ] | [ ] | [ ] |
| 96 | LTE SIB1 (cellAccessRelatedInfo, cellSelectionInfo) | Uu | LTE RRC (BCCH-DL-SCH) | Story 7 | [ ] | [ ] | [ ] |
| 97 | LTE SIB2 (radioResourceConfigCommon, timers) | Uu | LTE RRC (BCCH-DL-SCH) | Story 7 | [ ] | [ ] | [ ] |
| 98 | LTE SIB3..5 (Cell Reselection) | Uu | LTE RRC (BCCH-DL-SCH) | Story 7 | [ ] | [ ] | [ ] |
| **L1** | **Truy nhập Ngẫu nhiên và Kết nối RRC LTE** | | | | | | |
| 99 | LTE RACH Msg1..4 | Uu | MAC | Story 7 | [ ] | [ ] | [ ] |
| 100| RRCConnectionRequest | Uu | LTE RRC (UL-CCCH) | Story 7 | [ ] | [ ] | [ ] |
| 101| RRCConnectionSetup | Uu | LTE RRC (DL-CCCH) | Story 7 | [ ] | [ ] | [ ] |
| 102| RRCConnectionSetupComplete | Uu | LTE RRC (UL-DCCH) | Story 7 | [ ] | [ ] | [ ] |
| 103| RRCConnectionReject | Uu | LTE RRC (DL-CCCH) | Story 7 | [ ] | [ ] | [ ] |
| **L2** | **Thủ tục Đính kèm Toàn trình (Attach)** | | | | | | |
| 104| Attach Request + PDN Connectivity Request | Uu/S1 | EPS NAS (EMM/ESM) | Story 7 | [ ] | [ ] | [ ] |
| 105| S1AP InitialUEMessage | S1-MME | S1AP | Story 7 | [ ] | [ ] | [ ] |
| 106| S6a Authentication-Information-Request / Answer (AIR/AIA)| S6a | Diameter | Story 7 | [ ] | [ ] | [ ] |
| 107| Authentication Request (EPS-AKA: RAND, AUTN) | Uu/S1 | EPS NAS (EMM) | Story 7 | [ ] | [ ] | [ ] |
| 108| Authentication Response (RES) | Uu/S1 | EPS NAS (EMM) | Story 7 | [ ] | [ ] | [ ] |
| 109| NAS Security Mode Command / Complete | Uu/S1 | EPS NAS (EMM) | Story 7 | [ ] | [ ] | [ ] |
| 110| S6a Update-Location-Request / Answer (ULR/ULA) | S6a | Diameter | Story 7 | [ ] | [ ] | [ ] |
| 111| ESM Information Request / Response | Uu/S1 | EPS NAS (ESM) | Story 7 | [ ] | [ ] | [ ] |
| 112| GTPv2-C Create Session Request / Response | S11 | GTPv2-C | Story 7 | [ ] | [ ] | [ ] |
| 113| S1AP InitialContextSetupRequest | S1-MME | S1AP | Story 7 | [ ] | [ ] | [ ] |
| 114| UECapabilityEnquiry / Information (eutra, eutra-nr) | Uu | LTE RRC (DL/UL-DCCH) | Story 7 | [ ] | [ ] | [ ] |
| 115| S1AP UECapabilityInfoIndication | S1-MME | S1AP | Story 7 | [ ] | [ ] | [ ] |
| 116| RRC SecurityModeCommand / Complete | Uu | LTE RRC (DL/UL-DCCH) | Story 7 | [ ] | [ ] | [ ] |
| 117| RRCConnectionReconfiguration / Complete | Uu | LTE RRC (DL/UL-DCCH) | Story 7 | [ ] | [ ] | [ ] |
| 118| S1AP InitialContextSetupResponse | S1-MME | S1AP | Story 7 | [ ] | [ ] | [ ] |
| 119| Attach Complete + Activate Default EPS Bearer Accept | Uu/S1 | EPS NAS (EMM/ESM) | Story 7 | [ ] | [ ] | [ ] |
| 120| GTPv2-C Modify Bearer Request / Response | S11 | GTPv2-C | Story 7 | [ ] | [ ] | [ ] |
| **L3** | **Service Request & Paging LTE** | | | | | | |
| 121| Service Request (4 bytes) | Uu/S1 | EPS NAS | Story 7 | [ ] | [ ] | [ ] |
| 122| Downlink Data Notification (DDN) / Ack | S11 | GTPv2-C | Story 7 | [ ] | [ ] | [ ] |
| 123| S1AP Paging / LTE RRC Paging | S1/Uu | S1AP / LTE RRC | Story 7 | [ ] | [ ] | [ ] |
| 124| S1AP UEContextReleaseCommand / Complete | S1-MME | S1AP | Story 7 | [ ] | [ ] | [ ] |
| **L4** | **Tracking Area Update (TAU) & Detach** | | | | | | |
| 125| Tracking Area Update Request / Accept / Complete | Uu/S1 | EPS NAS | Story 7 | [ ] | [ ] | [ ] |
| 126| S10 Context Request / Response / Acknowledge | S10 | GTPv2-C | Story 7 | [ ] | [ ] | [ ] |
| 127| Detach Request / Detach Accept | Uu/S1 | EPS NAS | Story 7 | [ ] | [ ] | [ ] |
| **L5** | **Handover 4G (X2 & S1)** | | | | | | |
| 128| X2AP HandoverRequest / RequestAcknowledge | X2 | X2AP | Story 7 | [ ] | [ ] | [ ] |
| 129| RRCConnectionReconfiguration (mobilityControlInfo) | Uu | LTE RRC (DL-DCCH) | Story 7 | [ ] | [ ] | [ ] |
| 130| X2AP SNStatusTransfer | X2 | X2AP | Story 7 | [ ] | [ ] | [ ] |
| 131| S1AP PathSwitchRequest / Acknowledge | S1-MME | S1AP | Story 7 | [ ] | [ ] | [ ] |
| 132| S1AP HandoverRequired / Command / Request / Notify | S1-MME | S1AP | Story 7 | [ ] | [ ] | [ ] |
| **L6** | **Thoại VoLTE qua Kênh mang QCI 1** | | | | | | |
| 133| SIP Call Flow (INVITE / 183 / PRACK / 200 / UPDATE / 180)| S1-U/IMS| SIP / UDP | Story 7 | [ ] | [ ] | [ ] |
| 134| S11 Create Bearer Request / Response (QCI 1) | S11 | GTPv2-C | Story 7 | [ ] | [ ] | [ ] |
| 135| S1AP E-RABSetupRequest / Response | S1-MME | S1AP | Story 7 | [ ] | [ ] | [ ] |
| 136| RRCConnectionReconfiguration (Dedicated Bearer QCI 1)| Uu | LTE RRC | Story 7 | [ ] | [ ] | [ ] |
| 137| S11 Delete Bearer Request / Response (End of Call) | S11 | GTPv2-C | Story 7 | [ ] | [ ] | [ ] |
| **L7** | **Sự cố và Tái lập RRC LTE** | | | | | | |
| 138| RRCConnectionReestablishmentRequest / Setup / Complete| Uu | LTE RRC | Story 7 | [ ] | [ ] | [ ] |
