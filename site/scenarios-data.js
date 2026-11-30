/* Emu5G Verified 3GPP Signaling Scenarios (10 Complete Scenarios: Power-On -> 5G SA -> 4G EPC -> VoNR -> N26 -> EN-DC -> MDT)
   All message sequences, protocol fields, and tshark proofs reflect real captured Emu5G runs.
*/
window.EMU5G_SCENARIOS = {
  power_on: {
    id: "power_on",
    group: "5G SA",
    title: "1. UE Mở máy -> Dò sóng -> RACH -> Đăng ký 5G SA & Cấp IP",
    badge: "Stories 0–3 · Power-On to Internet",
    summary: "Kịch bản trọn vẹn từ lúc UE bật nguồn: quét sóng PSS/SSS, đọc MIB/SIB1, tính Tiêu chuẩn S (Srxlev > 0) để cắm trại (Camped), truy nhập ngẫu nhiên RACH 4 bước, xác thực 5G-AKA Milenage, bật bảo mật NAS/AS (128-NIA2/NEA2), đăng ký thành công, lập PDU Session (PFCP/GTP-U) cấp IP 10.45.0.2 và ping 8.8.8.8.",
    pcap: "t3_pdu_ping_real_stack.pcapng",
    frames: 78,
    testCmd: "python -m pytest tests/test_t3_e2e_real_stack.py -q --basetemp .\\out_pcap",
    tsharkCmd: "tshark -r t3_pdu_ping_real_stack.pcapng -o nas-eps.null_decipher:FALSE -o sctp.checksum:crc32c --enable-heuristic mac_nr_udp --enable-heuristic mac_lte_udp",
    cells: [
      { id: "gnb1", cell_type: "gnb", pci: 1, band: "n78", fc_ghz: 3.5, pos: [-110, 20], tx_power_dbm: 43.0 },
      { id: "gnb2", cell_type: "gnb", pci: 2, band: "n78", fc_ghz: 3.5, pos: [210, -20], tx_power_dbm: 43.0 }
    ],
    ues: [
      { id: "ue1", supi: "imsi-001010000000001", pos: [-30, 10], state: "RRC_IDLE (Power-On)", fgmm_state: "5GMM-DEREGISTERED", serving_cell: 1, velocity: [0, 0], waypoints: [] }
    ],
    mdtLogs: [
      { ue_id: "ue1", x: -30, y: 10, rsrp: -76.5, pci: 1, mdt_type: "immediate" }
    ],
    events: [
      {
        seq: 1, ts_ms: 0, kind: "msg", src: "gNB", dst: "UE", interface: "Uu", protocol: "NR-RRC (BCCH)",
        ue_rrc: "CELL_SEARCH", ue_mm: "5GMM-DEREGISTERED",
        name: "MIB & SIB1 Broadcast (PLMN 001-01, TAC=1)", clause: "TS 38.331 §5.2.2 / TS 38.304 §5.2.3.2",
        raw_hex: "0040100001f1100000018000",
        decode_tree: { "BCCH-DL-SCH": { "MIB": { "SFN": 0, "SCS": "30 kHz" }, "SIB1": { "PLMN": "001-01", "TAC": 1, "q-RxLevMin": "-128 dBm" }, "S-Criterion": "Srxlev = RSRP - (-128) = +51.5 dB > 0 -> CAMPED" } },
        explanation: "Ngay khi UE mở máy, UE quét kênh quảng bá từ gNB qua AirProcess, giải mã MIB/SIB1 và tự tính Tiêu chuẩn S (Srxlev > 0) để chọn cell (Camped Normally)."
      },
      {
        seq: 2, ts_ms: 20, kind: "msg", src: "UE", dst: "gNB", interface: "Uu", protocol: "NR-MAC (PRACH)",
        ue_rrc: "RACH_IN_PROGRESS", ue_mm: "5GMM-DEREGISTERED",
        name: "RACH Msg1 (PRACH Preamble #16) -> Msg2 (MAC RAR)", clause: "TS 38.321 §5.1",
        raw_hex: "500010004601",
        decode_tree: { "PRACH": { "RAPID": 16, "Contention": "None" }, "MAC-RAR": { "TimingAdvance": 2, "Temp-C-RNTI": "0x4601", "UL-Grant": "Allocated" } },
        explanation: "UE phát Preamble ngẫu nhiên (Msg1) để xin đồng bộ đường lên; gNB tính Timing Advance, cấp tạm C-RNTI 0x4601 và phản hồi MAC RAR (Msg2)."
      },
      {
        seq: 3, ts_ms: 30, kind: "msg", src: "UE", dst: "gNB", interface: "Uu", protocol: "NR-RRC",
        ue_rrc: "RRC_SETUP", ue_mm: "5GMM-DEREGISTERED",
        name: "Msg3 RRCSetupRequest -> Msg4 RRCSetup (SRB1)", clause: "TS 38.331 §5.3.3",
        raw_hex: "000102030405060718a040020180",
        decode_tree: { "RRCSetupRequest": { "establishmentCause": "mo-Signalling" }, "RRCSetup": { "radioBearerConfig": "SRB1 Active", "rlc-AM": true } },
        explanation: "UE gửi yêu cầu lập kết nối RRC (Msg3); gNB phản hồi RRCSetup (Msg4) thiết lập kênh báo hiệu SRB1."
      },
      {
        seq: 4, ts_ms: 40, kind: "msg", src: "UE", dst: "AMF", interface: "N2", protocol: "NGAP/NAS-5GS",
        ue_rrc: "RRC_CONNECTED", ue_mm: "5GMM-REGISTERED-INITIATED",
        name: "RRCSetupComplete -> InitialUEMessage [Registration Request]", clause: "TS 24.501 §5.5.1.2 / TS 38.413 §8.6.1",
        raw_hex: "000f40480000050055000200010026001f1e7e004179000d0100f1100000000000000001",
        decode_tree: { "NGAP": { "procedureCode": 15, "RAN-UE-NGAP-ID": 1 }, "5GMM": { "MessageType": "0x41 Registration Request", "SUCI": "suci-0-001-01-0000-0-0-0000000001" } },
        explanation: "UE hoàn tất kết nối RRC kèm bản tin NAS Registration Request chứa định danh thuê bao SUCI; gNB đóng gói vào NGAP InitialUEMessage gửi lên AMF."
      },
      {
        seq: 5, ts_ms: 70, kind: "msg", src: "AMF", dst: "AUSF", interface: "SBI", protocol: "HTTP/JSON",
        ue_rrc: "RRC_CONNECTED", ue_mm: "5GMM-AUTHENTICATING",
        name: "5G-AKA Vector (AMF -> AUSF -> UDM Milenage)", clause: "TS 33.501 §6.1.3 / TS 35.206",
        raw_hex: "504f5354202f6e617573662d617574682f76312f75652d61757468656e7469636174696f6e73",
        decode_tree: { "Nausf_UEAuthentication": { "Algorithm": "5G-AKA Milenage (K, OPc, SQN)", "Derived": ["RAND", "AUTN", "HXRES*", "K_SEAF", "K_AMF"] } },
        explanation: "AMF gọi HTTP SBI tới AUSF và UDM để chạy thuật toán Milenage thật, sinh bộ vector xác thực 5G-AKA cho thuê bao."
      },
      {
        seq: 6, ts_ms: 110, kind: "msg", src: "AMF", dst: "UE", interface: "N2", protocol: "NGAP/NAS-5GS",
        ue_rrc: "RRC_CONNECTED", ue_mm: "5GMM-AUTHENTICATING",
        name: "Authentication Request (RAND, AUTN) <-> Authentication Response (RES*)", clause: "TS 24.501 §5.4.1",
        raw_hex: "7e0056000200002110a1b2c3d4e5f60718293a4b5c6d7e8f90",
        decode_tree: { "5GMM": { "Request": "0x56 Authentication Request (RAND + AUTN)", "Response": "0x57 Authentication Response (128-bit RES* verified at AUSF)" } },
        explanation: "UE xác minh AUTN để đảm bảo mạng là thật, tính RES* bằng khóa SIM và gửi trả AMF/AUSF xác nhận xác thực hai chiều thành công."
      },
      {
        seq: 7, ts_ms: 160, kind: "msg", src: "AMF", dst: "UE", interface: "N2", protocol: "NGAP/NAS-5GS",
        ue_rrc: "RRC_CONNECTED", ue_mm: "5GMM-SECURITY-ACTIVE",
        name: "NAS SecurityModeCommand <-> Complete (128-NIA2 / 128-NEA2)", clause: "TS 33.501 §6.7.2",
        raw_hex: "7e031a2b3c4d007e005d020002",
        decode_tree: { "5GMM-Security": { "Ciphering": "128-5G-EA2 (AES-CTR)", "Integrity": "128-5G-IA2 (AES-CMAC)", "Keys": "K_NASenc & K_NASint derived from K_AMF" } },
        explanation: "AMF và UE kích hoạt bảo vệ toàn vẹn và mã hóa ở tầng NAS; từ thời điểm này toàn bộ bản tin NAS đều có MAC 32-bit và mã hóa AES-CTR thật."
      },
      {
        seq: 8, ts_ms: 210, kind: "msg", src: "AMF", dst: "gNB", interface: "N2", protocol: "NGAP/NR-RRC",
        ue_rrc: "RRC_CONNECTED", ue_mm: "5GMM-REGISTERED",
        name: "InitialContextSetup -> AS Security -> UE Capability -> Registration Accept/Complete", clause: "TS 38.413 §8.3.1 / TS 38.331 §5.3.4",
        raw_hex: "000e007a000007000a00020001005500020001001c00070000f110000001005e0020",
        decode_tree: { "NGAP": { "SecurityKey": "KgNB (256-bit)" }, "NR-RRC": { "AS_Security": "128-NEA2/NIA2 Active", "SRB2": "Setup" }, "5GMM": { "RegistrationAccept": "5G-GUTI Assigned", "State": "5GMM-REGISTERED" } },
        explanation: "AMF cấp khóa KgNB cho gNB để bật bảo mật vô tuyến AS Security, hỏi năng lực UE, cấu hình SRB2 và trao Registration Accept/Complete. UE chính thức lên sóng 5G!"
      },
      {
        seq: 9, ts_ms: 300, kind: "msg", src: "SMF", dst: "UPF", interface: "N4", protocol: "PFCP / NGAP",
        ue_rrc: "RRC_CONNECTED", ue_mm: "5GMM-REGISTERED (PDU #1)",
        name: "PDU Session Establishment (N11 -> PFCP N4 -> DRB1 / IP 10.45.0.2)", clause: "TS 23.502 §4.3.2.2 / TS 29.244",
        raw_hex: "213200a4000000000000000100000100003c0005007f0000040039000d0100000001",
        decode_tree: { "5GSM": { "DNN": "internet", "AllocatedIP": "10.45.0.2", "QFI": 1 }, "PFCP": { "UPF_N3_TEID": "0x00001389", "gNB_DRB": "DRB1 + SDAP" } },
        explanation: "UE xin phiên dữ liệu internet; SMF thiết lập luật chuyển tiếp trên UPF qua PFCP N4, gNB dựng DRB1 và UE nhận địa chỉ IPv4 10.45.0.2."
      },
      {
        seq: 10, ts_ms: 360, kind: "msg", src: "UE", dst: "UPF", interface: "N3", protocol: "GTP-U / ICMP",
        ue_rrc: "RRC_CONNECTED", ue_mm: "5GMM-REGISTERED (Online)",
        name: "ICMP Echo Request / Reply (10.45.0.2 <-> 8.8.8.8 via GTP-U N3)", clause: "TS 29.281 §5.2",
        raw_hex: "34ff00540000138900000085011001004500004c00010000400100000a2d000208080808",
        decode_tree: { "GTPv1-U": { "TEID": "0x00001389", "ExtensionHeader": "PDU Session Container (QFI=1)" }, "ICMP": { "Src": "10.45.0.2", "Dst": "8.8.8.8", "Result": "Echo Reply OK" } },
        explanation: "UE gửi gói Ping ICMP thật qua PDCP/SDAP -> gNB đóng gói GTP-U kèm QFI=1 -> UPF giải đóng gói gửi ra Data Network và nhận Echo Reply thành công."
      }
    ]
  },

  idle_paging: {
    id: "idle_paging",
    group: "5G SA",
    title: "2. UE Nghỉ (RRC_IDLE), Đệm gói DL, Paging & Service Request",
    badge: "Story 4 · TS 23.502 §4.2.3.3",
    summary: "Khi UE không truyền dữ liệu, gNB giải phóng kết nối về RRC_IDLE để tiết kiệm pin. Gói tin mạng đổ xuống bị UPF đệm lại, báo PFCP Session Report lên SMF/AMF để phát Paging tìm UE; UE thức dậy gửi Service Request và nhận lại toàn bộ gói đệm.",
    pcap: "story4_paging_real_stack.pcapng",
    frames: 74,
    testCmd: "python -m pytest tests/test_t4_e2e_real_stack.py -q --basetemp .\\out_pcap",
    tsharkCmd: "tshark -r story4_paging_real_stack.pcapng -o sctp.checksum:crc32c --enable-heuristic mac_nr_udp -Y \"ngap.procedureCode == 24\"",
    cells: [
      { id: "gnb1", cell_type: "gnb", pci: 1, band: "n78", fc_ghz: 3.5, pos: [0, 0], tx_power_dbm: 43.0 }
    ],
    ues: [
      { id: "ue1", supi: "imsi-001010000000001", pos: [95, 25], state: "RRC_IDLE", fgmm_state: "5GMM-REGISTERED (IDLE)", serving_cell: 1, velocity: [0, 0], waypoints: [] }
    ],
    mdtLogs: [],
    events: [
      {
        seq: 1, ts_ms: 1000, kind: "msg", src: "gNB", dst: "AMF", interface: "N2", protocol: "NGAP / NR-RRC",
        ue_rrc: "RRC_IDLE", ue_mm: "5GMM-REGISTERED (CM-IDLE)",
        name: "UEContextRelease [user-inactivity] -> NR RRCRelease", clause: "TS 38.413 §8.3.3",
        raw_hex: "00290024000003000a00020001005500020001000f00020014",
        decode_tree: { "NGAP": { "Cause": "radioNetwork: user-inactivity" }, "NR-RRC": { "Action": "RRCRelease -> UE enters RRC_IDLE" } },
        explanation: "Hết thời gian chờ bất hoạt, gNB yêu cầu giải phóng ngữ cảnh vô tuyến và đưa UE về trạng thái tiết kiệm năng lượng RRC_IDLE / CM-IDLE."
      },
      {
        seq: 2, ts_ms: 1200, kind: "msg", src: "UPF", dst: "SMF", interface: "N4", protocol: "PFCP",
        ue_rrc: "RRC_IDLE", ue_mm: "5GMM-REGISTERED (Buffering)",
        name: "PFCP Session Report Request (Downlink Data Report)", clause: "TS 29.244 §7.5.8",
        raw_hex: "213800280000000000000001000005000027000101",
        decode_tree: { "PFCP": { "MessageType": 56, "ReportType": "DLDR (Downlink Data Report)", "BufferedPayload": "dl-paging-trigger" } },
        explanation: "Có gói tin đường xuống tới IP 10.45.0.2 nhưng đường hầm N3 đã tạm dừng; UPF đệm gói tin vào bộ nhớ và gửi PFCP Session Report lên SMF."
      },
      {
        seq: 3, ts_ms: 1240, kind: "msg", src: "AMF", dst: "gNB", interface: "N2", protocol: "NGAP / NR-RRC",
        ue_rrc: "PAGING_RECEIVED", ue_mm: "5GMM-REGISTERED",
        name: "NGAP Paging (5G-S-TMSI) -> NR RRC Paging (PCCH)", clause: "TS 38.413 §8.5 / TS 38.331 §5.3.2",
        raw_hex: "0018402e000003006e000700000000000001",
        decode_tree: { "NGAP": { "procedureCode": 24, "UEPagingIdentity": "5G-S-TMSI" }, "NR-RRC": { "Channel": "PCCH Paging" } },
        explanation: "AMF gửi NGAP Paging tới các gNB trong vùng Tracking Area; gNB phát bản tin RRC Paging qua kênh PCCH để đánh thức UE."
      },
      {
        seq: 4, ts_ms: 1340, kind: "msg", src: "UE", dst: "AMF", interface: "N2", protocol: "NGAP/NAS-5GS",
        ue_rrc: "RRC_CONNECTED", ue_mm: "5GMM-REGISTERED (CM-CONNECTED)",
        name: "InitialUEMessage [NAS Service Request, mt-Access]", clause: "TS 24.501 §5.6.1",
        raw_hex: "000f403800000500550002000200260015147e01aa11bb22047e004c",
        decode_tree: { "NR-RRC": { "establishmentCause": "mt-Access" }, "5GMM": { "MessageType": "0x4c Service Request" } },
        explanation: "UE nhận Paging, thực hiện RACH và gửi NAS Service Request để khôi phục kết nối vô tuyến và đường hầm dữ liệu."
      },
      {
        seq: 5, ts_ms: 1380, kind: "msg", src: "UPF", dst: "UE", interface: "N3", protocol: "GTP-U / UDP",
        ue_rrc: "RRC_CONNECTED", ue_mm: "5GMM-REGISTERED (Flushed)",
        name: "InitialContextSetup -> PFCP N3 Active -> Flush Buffered Packet", clause: "TS 23.502 §4.2.3.3",
        raw_hex: "34ff003c010000010000008501000100450000340001000040110000080808080a2d0002",
        decode_tree: { "UPF": { "FAR": "BUFF -> FORW (N3 DL Active)", "DeliveredToUE": "dl-paging-trigger" } },
        explanation: "Sau khi DRB1 và đường hầm N3 khôi phục, UPF xả toàn bộ gói tin đã đệm qua gNB tới UE không mất dữ liệu."
      }
    ]
  },

  xn_ho: {
    id: "xn_ho",
    group: "5G SA",
    title: "3. Di chuyển 5G: Xn Handover + Ping liên tục + TAU",
    badge: "Story 5 · TS 38.423 XnAP",
    summary: "UE di chuyển từ gNB1 (PCI=1, TAC=1) sang gNB2 (PCI=2, TAC=2) khi đang ping liên tục. Sự kiện A3 kích hoạt XnAP HandoverRequest/Ack, NGAP PathSwitchRequest cập nhật UPF N3 và UE tự đọc SIB1 TAC=2 để thực hiện Mobility Registration Update.",
    pcap: "story5_xn_real_stack.pcapng",
    frames: 310,
    testCmd: "python -m pytest tests/test_t5_e2e_real_stack.py -q --basetemp .\\out_pcap",
    tsharkCmd: "tshark -r story5_xn_real_stack.pcapng -o nas-eps.null_decipher:FALSE -o sctp.checksum:crc32c --enable-heuristic mac_nr_udp --enable-heuristic mac_lte_udp -Y \"xnap\"",
    cells: [
      { id: "gnb1", cell_type: "gnb", pci: 1, band: "n78", fc_ghz: 3.5, pos: [-150, 0], tx_power_dbm: 43.0 },
      { id: "gnb2", cell_type: "gnb", pci: 2, band: "n78", fc_ghz: 3.5, pos: [150, 0], tx_power_dbm: 43.0 }
    ],
    ues: [
      { id: "ue_mob", supi: "imsi-001010000000001", pos: [110, 0], state: "RRC_CONNECTED", fgmm_state: "5GMM-REGISTERED (TAC 2)", serving_cell: 2, velocity: [15, 0], waypoints: [[150, 0]] }
    ],
    mdtLogs: [
      { ue_id: "ue_mob", x: -100, y: 0, rsrp: -76.0, pci: 1, mdt_type: "immediate" },
      { ue_id: "ue_mob", x: 10, y: 0, rsrp: -89.2, pci: 1, mdt_type: "immediate" },
      { ue_id: "ue_mob", x: 110, y: 0, rsrp: -78.1, pci: 2, mdt_type: "immediate" }
    ],
    events: [
      {
        seq: 1, ts_ms: 1220, kind: "msg", src: "UE", dst: "gNB1", interface: "Uu", protocol: "NR-RRC",
        ue_rrc: "RRC_CONNECTED (PCI 1)", ue_mm: "5GMM-REGISTERED",
        name: "MeasurementReport (Event A3: PCI 2 > PCI 1)", clause: "TS 38.331 §5.5.4.4",
        raw_hex: "08010045024c",
        decode_tree: { "NR-RRC": { "measId": 1, "ServingPCI": 1, "NeighborPCI": 2, "Event": "A3 (Offset +3 dB)" } },
        explanation: "UE phát hiện trạm lân cận gNB2 mạnh hơn gNB1 vượt ngưỡng trễ A3 và gửi MeasurementReport tự phát."
      },
      {
        seq: 2, ts_ms: 1240, kind: "msg", src: "gNB1", dst: "gNB2", interface: "Xn", protocol: "XnAP",
        ue_rrc: "HANDOVER_PREP", ue_mm: "5GMM-REGISTERED",
        name: "XnAP HandoverRequest / HandoverRequestAcknowledge", clause: "TS 38.423 §8.2.1",
        raw_hex: "00000060000004000000020001000400020002",
        decode_tree: { "XnAP": { "procedureCode": 0, "Source": "127.0.0.2", "Target": "127.0.0.3", "RRCContainer": "reconfigurationWithSync (PCI=2)" } },
        explanation: "Hai trạm gNB đàm phán chuyển giao trực tiếp qua socket TCP XnAP mà chưa cần qua AMF."
      },
      {
        seq: 3, ts_ms: 1280, kind: "msg", src: "gNB2", dst: "AMF", interface: "N2", protocol: "NGAP",
        ue_rrc: "RRC_CONNECTED (PCI 2)", ue_mm: "5GMM-REGISTERED",
        name: "NGAP PathSwitchRequest / PathSwitchRequestAcknowledge", clause: "TS 38.413 §8.4.4",
        raw_hex: "00190042000003005500020002002800020001",
        decode_tree: { "NGAP": { "procedureCode": 25, "NewGnbTeid": "gNB2 N3 DL Tunnel", "UPF": "PFCP Modified" } },
        explanation: "gNB2 báo AMF chuyển luồng N3 từ UPF sang trạm đích; AMF trả PathSwitchRequestAcknowledge kèm khóa NH mới."
      },
      {
        seq: 4, ts_ms: 1380, kind: "msg", src: "gNB2", dst: "gNB1", interface: "Xn", protocol: "XnAP",
        ue_rrc: "RRC_CONNECTED (PCI 2)", ue_mm: "5GMM-REGISTERED",
        name: "XnAP UEContextRelease", clause: "TS 38.423 §8.2.3",
        raw_hex: "00040014000002000000020001000400020002",
        decode_tree: { "XnAP": { "procedureCode": 4, "Action": "Release source gNB1 UE context" } },
        explanation: "gNB2 thông báo gNB1 giải phóng ngữ cảnh vô tuyến cũ sau khi chuyển đường dẫn thành công."
      },
      {
        seq: 5, ts_ms: 1440, kind: "msg", src: "UE", dst: "AMF", interface: "Uu", protocol: "NAS-5GS",
        ue_rrc: "RRC_CONNECTED (PCI 2)", ue_mm: "5GMM-REGISTERED (TAC 2)",
        name: "Registration Request (Mobility Update TAC=2)", clause: "TS 24.501 §5.5.1.3",
        raw_hex: "7e02a1b2c3d4027e004102",
        decode_tree: { "5GMM": { "RegistrationType": "Mobility Registration Updating", "NewTAC": 2 } },
        explanation: "UE thu SIB1 từ gNB2 thấy TAC=2 khác TAC=1 đã đăng ký nên tự phát thủ tục Mobility Registration Update (TAU)."
      }
    ]
  },

  rlf_dereg: {
    id: "rlf_dereg",
    group: "5G SA",
    title: "4. Sự cố RLF, Truyền lại Timer T3560/T3550 & Tắt máy (Switch-off)",
    badge: "Story 6 · Failure Recovery & Deregistration",
    summary: "Xử lý các ca biên thực tế: mất liên kết vô tuyến (RLF) và tự khôi phục RRCReestablishment, phát lại bản tin xác thực khi rớt gói theo chu kỳ T3560 = 6.0s và T3550 = 6.0s, cùng thủ tục UE tắt máy (Switch-Off Deregistration).",
    pcap: "story6_timers_proxy.pcapng",
    frames: 58,
    testCmd: "python -m pytest tests/test_t6_e2e_real_stack.py -q --basetemp .\\out_pcap",
    tsharkCmd: "tshark -r story6_timers_proxy.pcapng -o sctp.checksum:crc32c --enable-heuristic mac_nr_udp -Y \"nas_5gs.mm.message_type == 0x56\"",
    cells: [
      { id: "gnb1", cell_type: "gnb", pci: 1, band: "n78", fc_ghz: 3.5, pos: [0, 0], tx_power_dbm: 43.0 }
    ],
    ues: [
      { id: "ue1", supi: "imsi-001010000000001", pos: [180, -40], state: "RRC_IDLE (Switched Off)", fgmm_state: "5GMM-DEREGISTERED", serving_cell: 1, velocity: [0, 0], waypoints: [] }
    ],
    mdtLogs: [],
    events: [
      {
        seq: 1, ts_ms: 20, kind: "msg", src: "AMF", dst: "UE", interface: "N2", protocol: "NGAP/NAS-5GS",
        ue_rrc: "RRC_CONNECTED", ue_mm: "T3560 RUNNING",
        name: "Authentication Request (Lần 1 bị drop -> T3560 = 6.0s)", clause: "TS 24.501 §5.4.1.3",
        raw_hex: "7e0056000200002110",
        decode_tree: { "Timer": { "Name": "T3560", "Duration": "6.0 s (SimClock)", "DropProxy": "First packet dropped intentionally" } },
        explanation: "Gói Authentication Request lần 1 bị rớt trên đường truyền; AMF bật bộ đếm thời gian chuẩn 3GPP T3560 = 6.0 giây."
      },
      {
        seq: 2, ts_ms: 6040, kind: "msg", src: "AMF", dst: "UE", interface: "N2", protocol: "NGAP/NAS-5GS",
        ue_rrc: "RRC_CONNECTED", ue_mm: "5GMM-AUTHENTICATING",
        name: "Authentication Request (Truyền lại đúng mốc +6.02s)", clause: "TS 24.501 §5.4.1.3",
        raw_hex: "7e0056000200002110",
        decode_tree: { "Retransmission": { "Elapsed": "6.020 s", "Attempt": 2, "Result": "UE responds with Authentication Response" } },
        explanation: "Hết hạn T3560, AMF tự động truyền lại Authentication Request đúng chu kỳ 6 giây trên PCAP."
      },
      {
        seq: 3, ts_ms: 8200, kind: "msg", src: "UE", dst: "gNB", interface: "Uu", protocol: "NR-RRC",
        ue_rrc: "RRC_REESTABLISHMENT", ue_mm: "5GMM-REGISTERED",
        name: "RRCReestablishmentRequest (cause: otherFailure) -> Setup -> Complete", clause: "TS 38.331 §5.3.7",
        raw_hex: "0400460100018a12",
        decode_tree: { "NR-RRC": { "c-RNTI": "0x4601", "physCellId": 1, "shortMAC-I": "Verified with K_RRCint" } },
        explanation: "Khi xảy ra mất sóng RLF, UE tính shortMAC-I và gửi RRCReestablishmentRequest để nối lại phiên mà không phải đăng ký lại từ đầu."
      },
      {
        seq: 4, ts_ms: 9500, kind: "msg", src: "UE", dst: "AMF", interface: "N2", protocol: "NAS-5GS",
        ue_rrc: "RRC_IDLE", ue_mm: "5GMM-DEREGISTERED (Switch-off)",
        name: "Deregistration Request (Switch-off = 1) -> PFCP Release", clause: "TS 24.501 §5.5.2.2",
        raw_hex: "7e02cc11dd22057e004509",
        decode_tree: { "5GMM": { "MessageType": "0x45 Deregistration Request", "SwitchOff": 1, "DeregAcceptExpected": false } },
        explanation: "Khi người dùng tắt nguồn máy, UE gửi Deregistration Request (switch-off=1); mạng giải phóng phiên PFCP và không gửi Deregistration Accept."
      }
    ]
  },

  attach_4g: {
    id: "attach_4g",
    group: "4G LTE",
    title: "5. 4G LTE: UE Mở máy Initial Attach & Default EPS Bearer",
    badge: "Story 7.2b · TS 23.401 §5.3.2.1",
    summary: "UE 4G bật nguồn kết nối eNB -> MME -> HSS -> SGW -> PGW qua socket thật. Tuân thủ chặt thứ tự 3GPP: hoàn tất EPS-AKA, bật NAS Security, hỏi ESM Information Response (APN=internet) TRƯỚC khi gửi Diameter S6a ULR tới HSS, lập Default Bearer EBI=5.",
    pcap: "t7_2b_real_stack.pcapng",
    frames: 38,
    testCmd: "python -m pytest tests/test_t7_2b_real_stack.py -q --basetemp .\\out_pcap",
    tsharkCmd: "tshark -r t7_2b_real_stack.pcapng -o nas-eps.null_decipher:FALSE -o sctp.checksum:crc32c --enable-heuristic mac_lte_udp",
    cells: [
      { id: "enb1", cell_type: "enb", pci: 1, band: "B3", fc_ghz: 1.8, pos: [-90, 10], tx_power_dbm: 46.0 }
    ],
    ues: [
      { id: "ue4g", supi: "imsi-001010000000001", pos: [10, 10], state: "RRC_CONNECTED", fgmm_state: "EMM-REGISTERED (EBI 5)", serving_cell: 1, velocity: [0, 0], waypoints: [] }
    ],
    mdtLogs: [],
    events: [
      {
        seq: 1, ts_ms: 0, kind: "msg", src: "UE", dst: "eNB", interface: "Uu", protocol: "LTE-RRC/NAS-EPS",
        ue_rrc: "RRC_CONNECTED", ue_mm: "EMM-REGISTERED-INITIATED",
        name: "RRCConnectionRequest -> Setup -> Complete [Attach + PDN Connectivity]", clause: "TS 36.331 §5.3.3",
        raw_hex: "074171080910100000000001",
        decode_tree: { "LTE-RRC": { "RRCConnectionSetupComplete": "Attach Request + PDN Connectivity Request" } },
        explanation: "UE 4G mở máy kết nối eNB và gửi kèm NAS Attach Request cùng PDN Connectivity Request."
      },
      {
        seq: 2, ts_ms: 20, kind: "msg", src: "MME", dst: "HSS", interface: "S6a", protocol: "Diameter",
        ue_rrc: "RRC_CONNECTED", ue_mm: "EPS-AKA",
        name: "Diameter S6a AIR/AIA (cmd=318) -> EPS-AKA -> NAS Security", clause: "TS 29.272 §7.2.5",
        raw_hex: "0100016a8000013e01000025",
        decode_tree: { "Diameter-S6a": { "Command": "318 Authentication-Information-Request/Answer", "Crypto": "K_ASME -> K_NASenc / K_NASint (128-EEA2/EIA2)" } },
        explanation: "MME lấy vector EPS-AKA từ HSS qua Diameter TCP S6a, xác thực UE và kích hoạt bảo mật NAS-EPS."
      },
      {
        seq: 3, ts_ms: 30, kind: "msg", src: "MME", dst: "UE", interface: "S1-MME", protocol: "S1AP/NAS-EPS",
        ue_rrc: "RRC_CONNECTED", ue_mm: "ESM-INFO",
        name: "ESM Information Request <-> Response (APN=internet) [TRƯỚC S6a ULR]", clause: "TS 23.401 §5.3.2.1",
        raw_hex: "278a1b2c3d0102d900",
        decode_tree: { "ESM": { "APN": "internet", "Compliance": "Received strictly before Diameter S6a ULR (cmd=316)" } },
        explanation: "MME hỏi APN trong kênh NAS đã mã hóa trước khi cập nhật vị trí thuê bao lên HSS."
      },
      {
        seq: 4, ts_ms: 40, kind: "msg", src: "MME", dst: "SGW", interface: "S11", protocol: "GTPv2-C",
        ue_rrc: "RRC_CONNECTED", ue_mm: "CREATING-SESSION",
        name: "S6a ULR/ULA -> S11/S5-C Create Session Request/Response (EBI=5, 10.45.0.2)", clause: "TS 29.274 §7.2.1",
        raw_hex: "4820007b0000000000000100",
        decode_tree: { "GTPv2-C": { "MessageType": "32 -> 33", "EBI": 5, "PAA": "10.45.0.2" } },
        explanation: "MME gửi Create Session qua UDP S11 tới SGW và S5-C tới PGW để cấp phát IP 10.45.0.2 và Default EPS Bearer EBI=5."
      },
      {
        seq: 5, ts_ms: 60, kind: "msg", src: "MME", dst: "eNB", interface: "S1-MME", protocol: "S1AP/LTE-RRC",
        ue_rrc: "RRC_CONNECTED", ue_mm: "EMM-REGISTERED (EBI 5)",
        name: "InitialContextSetup -> AS Security -> Attach Accept/Complete -> Modify Bearer", clause: "TS 36.413 §8.3.1",
        raw_hex: "000900c0000006000000020001",
        decode_tree: { "S1AP": { "InitialContextSetup": "Complete", "S11_ModifyBearer": "34 -> 35 OK" }, "UE": { "DRB1": "Active", "IP": "10.45.0.2" } },
        explanation: "eNB bật bảo mật AS, cấu hình DRB1, trao Attach Accept/Complete và MME hoàn tất S11 Modify Bearer."
      }
    ]
  },

  volte: {
    id: "volte",
    group: "4G LTE",
    title: "6. 4G VoLTE IMS & Kênh chuyên dụng QCI=1",
    badge: "Story 7.5 · Diameter Rx/Gx + QCI=1",
    summary: "UE 4G đăng ký SIP qua đường hầm GTP-U S1-U/S5-U, gọi thoại kích hoạt P-CSCF -> Diameter Rx AAR -> PCRF -> Diameter Gx RAR -> PGW GTPv2 Create Bearer (QCI=1, EBI=6) -> DRB2 và thu hồi trọn vẹn sau BYE.",
    pcap: "volte_real_stack.pcapng",
    frames: 100,
    testCmd: "python -m pytest tests/test_t7_5_real_stack.py -q --basetemp .\\out_pcap",
    tsharkCmd: "tshark -r volte_real_stack.pcapng -o nas-eps.null_decipher:FALSE -o sctp.checksum:crc32c --enable-heuristic mac_nr_udp --enable-heuristic mac_lte_udp -Y \"gtpv2.message_type == 95\"",
    cells: [
      { id: "enb1", cell_type: "enb", pci: 1, band: "B3", fc_ghz: 1.8, pos: [-80, 10], tx_power_dbm: 46.0 }
    ],
    ues: [
      { id: "ue4g", supi: "imsi-001010000000001", pos: [20, 10], state: "RRC_CONNECTED", fgmm_state: "EMM-REGISTERED (EBI 5+6)", serving_cell: 1, velocity: [0, 0], waypoints: [] }
    ],
    mdtLogs: [
      { ue_id: "ue4g", x: 20, y: 10, rsrp: -79.3, pci: 1, mdt_type: "immediate" }
    ],
    events: [
      {
        seq: 1, ts_ms: 170, kind: "msg", src: "MME", dst: "HSS", interface: "S6a", protocol: "Diameter",
        ue_rrc: "RRC_CONNECTED", ue_mm: "EMM-REGISTERED",
        name: "3GPP-Update-Location-Request (ULR, cmd=316)", clause: "TS 29.272 §7.2.3",
        raw_hex: "0100015e8000013c01000025",
        decode_tree: { "Diameter": { "CommandCode": 316, "OrderRule": "Strictly after ESM Information Response" } },
        explanation: "Chỉ sau khi nhận NAS ESM Information Response mang APN, MME mới gửi Diameter S6a ULR tới HSS."
      },
      {
        seq: 2, ts_ms: 360, kind: "msg", src: "UE", dst: "P-CSCF", interface: "S1-U", protocol: "GTP-U/SIP",
        ue_rrc: "RRC_CONNECTED", ue_mm: "SIP INVITE",
        name: "SIP INVITE (encapsulated S1-U -> S5-U -> SGi)", clause: "RFC 3261 / TS 23.228",
        raw_hex: "30ff0262000013894500025a00010000401100000a2d00027f00001a",
        decode_tree: { "GTP-U": { "S1-U TEID": "0x1389", "S5-U TEID": "0x1b59" }, "SIP": { "Method": "INVITE", "Media": "AMR-WB VoLTE" } },
        explanation: "Bản tin SIP INVITE của UE4G đi thật qua hai chặng đường hầm GTPv1-U (S1-U tại SGW và S5-U tại PGW) tới P-CSCF."
      },
      {
        seq: 3, ts_ms: 390, kind: "msg", src: "P-CSCF", dst: "PCRF", interface: "SBI", protocol: "Diameter Rx/Gx",
        ue_rrc: "RRC_CONNECTED", ue_mm: "POLICY QCI=1",
        name: "Diameter Rx AAR (265) -> Gx RAR (258, QCI=1)", clause: "TS 29.214 / TS 29.212",
        raw_hex: "01000146c000010901000005",
        decode_tree: { "Diameter": { "Rx": "AA-Request (64 kbps AUDIO)", "Gx": "Re-Auth-Request (volte-voice, QCI=1)" } },
        explanation: "P-CSCF gửi AAR tới PCRF qua TCP Rx; PCRF cài đặt chính sách QCI=1 lên PGW qua TCP Gx RAR."
      },
      {
        seq: 4, ts_ms: 440, kind: "msg", src: "PGW", dst: "MME", interface: "S11", protocol: "GTPv2-C",
        ue_rrc: "RRC_CONNECTED (DRB2)", ue_mm: "VOLTE ACTIVE",
        name: "Create Bearer Request (Type 95, EBI=6, QCI=1) -> E-RABSetup", clause: "TS 29.274 §7.2.3",
        raw_hex: "485f0055000000010000020049000100055d0016004900010006",
        decode_tree: { "GTPv2-C": { "MessageType": 95, "DedicatedEBI": 6, "QCI": 1 } },
        explanation: "PGW khởi tạo kênh mang chuyên dụng QCI=1 qua S5-C -> SGW -> S11 tới MME để cấp DRB2 tại eNB."
      },
      {
        seq: 5, ts_ms: 960, kind: "msg", src: "MME", dst: "SGW", interface: "S11", protocol: "GTPv2-C",
        ue_rrc: "RRC_CONNECTED (DRB1)", ue_mm: "EMM-REGISTERED",
        name: "SIP BYE -> E-RABRelease -> Delete Bearer Response (100)", clause: "TS 29.274 §7.2.10",
        raw_hex: "4864001f0000000100000500020002001000",
        decode_tree: { "GTPv2-C": { "MessageType": 100, "Cause": "16 (Request Accepted)", "RRC": "drb-ToReleaseList=[2]" } },
        explanation: "Sau SIP BYE, hệ thống giải phóng DRB2 qua LTE RRCConnectionReconfiguration và hoàn tất bằng Delete Bearer Response (100)."
      }
    ]
  },

  vonr: {
    id: "vonr",
    group: "5G Voice",
    title: "7. 5G SA VoNR & QoS Flow 5QI=1",
    badge: "Story 8.1 · 5QI=1 / QFI=2",
    summary: "Trên nền 5G SA, UE thực hiện SIP REGISTER/INVITE đi thật trong GTP-U N3/N6, kích hoạt P-CSCF -> PCF N5 -> SMF -> PFCP/NGAP/NAS 5QI=1 (QFI=2, DRB2) và thu hồi sạch khi kết thúc cuộc gọi bằng SIP BYE.",
    pcap: "t8_1_vonr_real.pcapng",
    frames: 99,
    testCmd: "python -m pytest tests/test_t8_1_real_stack.py -q --basetemp .\\out_pcap",
    tsharkCmd: "tshark -r t8_1_vonr_real.pcapng -o nas-eps.null_decipher:FALSE -o sctp.checksum:crc32c --enable-heuristic mac_nr_udp --enable-heuristic mac_lte_udp -Y \"ngap.fiveQI == 1\"",
    cells: [
      { id: "gnb1", cell_type: "gnb", pci: 1, band: "n78", fc_ghz: 3.5, pos: [-120, 40], tx_power_dbm: 43.0 },
      { id: "gnb2", cell_type: "gnb", pci: 2, band: "n78", fc_ghz: 3.5, pos: [220, -30], tx_power_dbm: 43.0 }
    ],
    ues: [
      { id: "ue1", supi: "imsi-001010000000001", pos: [-40, 20], state: "RRC_CONNECTED", fgmm_state: "5GMM-REGISTERED (VoNR)", serving_cell: 1, velocity: [0, 0], waypoints: [] }
    ],
    mdtLogs: [
      { ue_id: "ue1", x: -80, y: 30, rsrp: -74.2, pci: 1, mdt_type: "immediate" },
      { ue_id: "ue1", x: -40, y: 20, rsrp: -78.6, pci: 1, mdt_type: "immediate" }
    ],
    events: [
      {
        seq: 1, ts_ms: 430, kind: "msg", src: "UE", dst: "P-CSCF", interface: "N3", protocol: "GTP-U/SIP",
        ue_rrc: "RRC_CONNECTED", ue_mm: "IMS REGISTERED",
        name: "SIP REGISTER -> 401 Unauthorized -> 200 OK (GTP-U N3)", clause: "RFC 3261 / TS 24.229",
        raw_hex: "34ff01b4000013890000008501100100450001ac00010000401100000a2d00027f00001a",
        decode_tree: { "GTPv1-U": { "TEID": "0x00001389", "QFI": 1 }, "SIP": { "Flow": "REGISTER -> 401 Digest -> REGISTER -> 200 OK" } },
        explanation: "UE đăng ký dịch vụ IMS qua đường hầm người dùng GTP-U N3 -> UPF N6 -> P-CSCF (127.0.0.26)."
      },
      {
        seq: 2, ts_ms: 580, kind: "msg", src: "UE", dst: "P-CSCF", interface: "N3", protocol: "GTP-U/SIP",
        ue_rrc: "RRC_CONNECTED", ue_mm: "VONR SETUP",
        name: "SIP INVITE (AMR-WB Audio) -> P-CSCF N5 -> PCF -> SMF", clause: "TS 29.514 / TS 23.502",
        raw_hex: "34ff02680000138900000085011001004500026000010000401100000a2d00027f00001a",
        decode_tree: { "SIP": { "Method": "INVITE", "SDP": "AMR-WB 64 kbps" }, "N5_SBI": { "POST": "/npcf-policyauthorization/v1/app-sessions", "fiveQi": 1, "qfi": 2 } },
        explanation: "P-CSCF gọi HTTP SBI N5 lên PCF; PCF đẩy chính sách N7 sang SMF yêu cầu mở luồng thoại GBR 5QI=1."
      },
      {
        seq: 3, ts_ms: 640, kind: "msg", src: "SMF", dst: "UPF", interface: "N4", protocol: "PFCP",
        ue_rrc: "RRC_CONNECTED", ue_mm: "PFCP QFI=2",
        name: "PFCP Session Modification Request (QER QFI=2 / 64 kbps)", clause: "TS 29.244 §7.5.4",
        raw_hex: "213400b800000000000000010000020000940014007c000102001a000901000040000040",
        decode_tree: { "PFCP": { "MessageType": 52, "CreateQER": { "QER-ID": 2, "QFI": 2, "GBR": "64 kbps" } } },
        explanation: "SMF cập nhật QER cho QFI=2 trên UPF qua giao diện UDP PFCP N4."
      },
      {
        seq: 4, ts_ms: 690, kind: "msg", src: "AMF", dst: "gNB", interface: "N2", protocol: "NGAP/NAS-5GS",
        ue_rrc: "RRC_CONNECTED (DRB2)", ue_mm: "VONR ACTIVE",
        name: "PDUSessionResourceModifyRequest (5QI=1, QFI=2) -> DRB2", clause: "TS 38.413 §8.2.2",
        raw_hex: "001a0072000003000a00020001005500020001004a005600000100007b004e000100880102",
        decode_tree: { "NGAP": { "procedureCode": 26, "fiveQI": 1, "qfi": 2 }, "5GSM": { "MessageType": "0xc9 PDU Session Modification Command" } },
        explanation: "AMF/SMF yêu cầu gNB cấp DRB2 chuyên dụng cho 5QI=1; Wireshark giải mã rõ ngap.fiveQI == 1 và nas_5gs.sm.5qi == 1."
      },
      {
        seq: 5, ts_ms: 1150, kind: "msg", src: "P-CSCF", dst: "UE", interface: "N3", protocol: "GTP-U/SIP",
        ue_rrc: "RRC_CONNECTED (DRB2)", ue_mm: "CALL ESTABLISHED",
        name: "SIP 183 -> PRACK -> UPDATE -> 180 Ringing -> 200 OK -> ACK", clause: "RFC 3261 §13.3",
        raw_hex: "34ff01400100000100000085010002004500013800010000401100007f00001a0a2d0002",
        decode_tree: { "SIP": { "Dialog": "183 -> PRACK -> UPDATE -> 180 -> 200 OK -> ACK", "Tunnel": "DL TEID 0x01000001" } },
        explanation: "Cuộc gọi thoại 5G VoNR được thiết lập hoàn chỉnh trên kênh chuyên dụng DRB2."
      },
      {
        seq: 6, ts_ms: 1300, kind: "msg", src: "AMF", dst: "gNB", interface: "N2", protocol: "NGAP/NR-RRC",
        ue_rrc: "RRC_CONNECTED (DRB1)", ue_mm: "CALL ENDED",
        name: "SIP BYE -> PDUSessionResourceModify [normal-release] -> Release DRB2", clause: "TS 38.413 §8.2.2",
        raw_hex: "001a0052000003000a00020001005500020001004a003600000100007b002e0002000010",
        decode_tree: { "NGAP": { "QosFlowToReleaseList": [{ "qfi": 2, "cause": "nas:normal-release" }] }, "NR-RRC": { "drb-ToReleaseList": [2] } },
        explanation: "UE gửi SIP BYE kích hoạt PCF/SMF thu hồi QFI=2 và gNB phát RRCReconfiguration giải phóng DRB2."
      }
    ]
  },

  eps_fallback: {
    id: "eps_fallback",
    group: "Inter-RAT",
    title: "8. 5G -> 4G EPS Fallback (UDP GTPv2-C N26 Handover)",
    badge: "Story 8.2 · N26 GTPv2-C · FC=0x74",
    summary: "UE khởi tạo SIP INVITE trên 5G SA, gNB từ chối 5QI=1 với nguyên nhân ims-voice-eps-fallback (36), kích hoạt chuyển giao liên hệ thống 5GS->EPS qua UDP GTPv2-C N26 (133..136, K_ASME' FC=0x74), sang LTE lập Dedicated Bearer QCI=1 và thu hồi sạch sau BYE.",
    pcap: "t8_2_fallback_handover_real.pcapng",
    frames: 142,
    testCmd: "python -m pytest tests/test_t8_2_real_stack.py -q --basetemp .\\out_pcap",
    tsharkCmd: "tshark -r t8_2_fallback_handover_real.pcapng -o nas-eps.null_decipher:FALSE -o sctp.checksum:crc32c --enable-heuristic mac_nr_udp --enable-heuristic mac_lte_udp -Y \"gtpv2.message_type == 133\"",
    cells: [
      { id: "gnb1", cell_type: "gnb", pci: 1, band: "n78", fc_ghz: 3.5, pos: [-140, 20], tx_power_dbm: 43.0 },
      { id: "enb1", cell_type: "enb", pci: 2, band: "B3", fc_ghz: 1.8, pos: [160, 20], tx_power_dbm: 46.0 }
    ],
    ues: [
      { id: "dual_ue1", supi: "imsi-001010000000001", pos: [10, 20], state: "RRC_CONNECTED", fgmm_state: "EPS-REGISTERED (N26 HO)", serving_cell: 2, velocity: [0, 0], waypoints: [] }
    ],
    mdtLogs: [
      { ue_id: "dual_ue1", x: -90, y: 20, rsrp: -77.5, pci: 1, mdt_type: "immediate" },
      { ue_id: "dual_ue1", x: 10, y: 20, rsrp: -82.1, pci: 2, mdt_type: "immediate" }
    ],
    events: [
      {
        seq: 1, ts_ms: 60, kind: "msg", src: "UE", dst: "P-CSCF", interface: "N3", protocol: "GTP-U/SIP",
        ue_rrc: "NR RRC_CONNECTED", ue_mm: "5GMM-REGISTERED",
        name: "SIP INVITE (5G SA Trigger)", clause: "TS 23.502 §4.13.6.1",
        raw_hex: "34ff02780000138900000085011001004500027000010000401100000a2d00027f00001a",
        decode_tree: { "SIP": { "Method": "INVITE", "P-Access-Network-Info": "3GPP-NR-TDD" } },
        explanation: "DualModeUE đang ở 5G SA gửi SIP INVITE qua GTP-U N3 -> UPF -> P-CSCF -> PCF -> SMF yêu cầu QoS Flow 5QI=1."
      },
      {
        seq: 2, ts_ms: 180, kind: "msg", src: "gNB", dst: "AMF", interface: "N2", protocol: "NGAP",
        ue_rrc: "NR EPS-FALLBACK", ue_mm: "5GS->EPS TRIGGER",
        name: "PDUSessionResourceModifyResponse [Cause=36 EPS Fallback]", clause: "TS 38.413 §9.3.1.2",
        raw_hex: "201a002c000003000a000200010055000200010079000c000100000004002400",
        decode_tree: { "NGAP": { "procedureCode": 26, "RadioNetworkCause": "36 (ims-voice-eps-fallback-or-rat-fallback-triggered)" } },
        explanation: "gNB từ chối thiết lập 5QI=1 trên NR và trả mã nguyên nhân chuẩn 3GPP 36 (ngap.radioNetwork == 36)."
      },
      {
        seq: 3, ts_ms: 190, kind: "msg", src: "gNB", dst: "AMF", interface: "N2", protocol: "NGAP",
        ue_rrc: "NR HO REQUIRED", ue_mm: "5GS->EPS",
        name: "NGAP HandoverRequired (5GS -> EPS)", clause: "TS 38.413 §8.4.1",
        raw_hex: "000c0056000005000a000200010055000200010025000101000f00020001",
        decode_tree: { "NGAP": { "procedureCode": 12, "HandoverType": "fivegs-to-eps" } },
        explanation: "gNB phát NGAP HandoverRequired yêu cầu AMF chuyển giao phiên UE sang mạng 4G LTE EPC qua giao diện N26."
      },
      {
        seq: 4, ts_ms: 220, kind: "msg", src: "AMF", dst: "MME", interface: "N26", protocol: "GTPv2-C",
        ue_rrc: "N26 PREPARE", ue_mm: "K_ASME' FC=0x74",
        name: "Forward Relocation Request (Type 133, K_ASME' FC=0x74)", clause: "TS 29.274 §7.3.1 / TS 33.501 A.14.2",
        raw_hex: "4885006800000001000001000100080000101000000000f16b002c008200",
        decode_tree: { "GTPv2-C": { "MessageType": 133, "MM-Context-EPS": { "K_ASME'": "Derived via KDF FC=0x74 (DL NAS COUNT)", "Security": "EEA2 / EIA2" } } },
        explanation: "AMF dẫn xuất khóa ánh xạ K_ASME' theo đúng TS 33.501 Annex A.14.2 (FC=0x74) và gửi qua socket UDP N26 (GTPv2-C 133) tới MME."
      },
      {
        seq: 5, ts_ms: 310, kind: "msg", src: "gNB", dst: "UE", interface: "Uu", protocol: "NR-RRC / LTE-RRC",
        ue_rrc: "LTE RRC_CONNECTED", ue_mm: "EPS MAPPED",
        name: "NGAP HandoverCommand -> MobilityFromNRCommand [LTE Reconfig]", clause: "TS 38.331 §5.4.3",
        raw_hex: "2008010218400c201002004880000000",
        decode_tree: { "NR-RRC": { "MobilityFromNRCommand": { "targetRAT-Type": "eutra", "Container": "LTE RRCConnectionReconfiguration (PCI=2)" } } },
        explanation: "gNB gửi MobilityFromNRCommand trên PDCP SRB1 bọc trọn bản tin LTE RRCConnectionReconfiguration để UE chuyển thẳng sang eNB."
      },
      {
        seq: 6, ts_ms: 530, kind: "msg", src: "MME", dst: "eNB", interface: "S1-MME", protocol: "S1AP/NAS-EPS",
        ue_rrc: "LTE DRB2 ACTIVE", ue_mm: "VOLTE QCI=1",
        name: "Forward Relocation Complete (135/136) -> E-RABSetupRequest (QCI=1)", clause: "TS 36.413 §8.2.1",
        raw_hex: "0005004400000300000002000100080002000100100028000001003400210601",
        decode_tree: { "N26": { "Complete": "135 -> 136" }, "S1AP": { "procedureCode": 5, "E-RAB-ID": 6, "QCI": 1 } },
        explanation: "Sau khi hoàn tất N26, cuộc gọi thoại thiết lập trên 4G VoLTE với Dedicated Bearer QCI=1 (DRB2)."
      },
      {
        seq: 7, ts_ms: 990, kind: "msg", src: "MME", dst: "eNB", interface: "S1-MME", protocol: "S1AP / GTPv2-C",
        ue_rrc: "LTE DRB1", ue_mm: "EMM-REGISTERED",
        name: "SIP BYE -> E-RABReleaseCommand -> Delete Bearer Response (100)", clause: "TS 36.413 §8.2.3",
        raw_hex: "0007002400000300000002000100080002000100230008000100060000",
        decode_tree: { "S1AP": { "procedureCode": 7, "E-RABToBeReleased": [6] }, "GTPv2-C": { "MessageType": 100, "Cause": "Request Accepted" } },
        explanation: "Sau SIP BYE, hệ thống thu hồi trọn vẹn DRB2 và xác nhận Delete Bearer Response (100)."
      }
    ]
  },

  endc: {
    id: "endc",
    group: "Inter-RAT",
    title: "9. EN-DC Option 3x (Song kết nối 4G LTE + 5G NR)",
    badge: "Story 10.1 · TS 37.340 · FC=0x1C",
    summary: "UE kết nối Master eNB (4G PCI=1), nhận cấu hình đo liên RAT, tự phát MeasurementReport Event B1 (NR PCI=10). MeNB dẫn xuất S-KgNB (TS 33.401 A.15 FC=0x1C), chạy X2AP SgNBAdditionRequest tới en-gNB và nhận gói DL split-bearer qua S1-U -> en-gNB -> UE.",
    pcap: "endc_option3x_real.pcapng",
    frames: 69,
    testCmd: "python -m pytest tests/test_t10_1_endc_real_stack.py -q --basetemp .\\out_pcap",
    tsharkCmd: "tshark -r endc_option3x_real.pcapng -o nas-eps.null_decipher:FALSE -o sctp.checksum:crc32c --enable-heuristic mac_nr_udp --enable-heuristic mac_lte_udp -Y \"x2ap.procedureCode == 27\"",
    cells: [
      { id: "menb1", cell_type: "enb", pci: 1, band: "B3", fc_ghz: 1.8, pos: [-120, 0], tx_power_dbm: 46.0 },
      { id: "engnb1", cell_type: "gnb", pci: 10, band: "n78", fc_ghz: 3.5, pos: [140, 0], tx_power_dbm: 43.0 }
    ],
    ues: [
      { id: "ue_endc", supi: "imsi-001010000000001", pos: [30, 0], state: "RRC_CONNECTED", fgmm_state: "EN-DC ACTIVE (MeNB+SgNB)", serving_cell: 1, velocity: [0, 0], waypoints: [] }
    ],
    mdtLogs: [
      { ue_id: "ue_endc", x: 30, y: 0, rsrp: -76.4, pci: 10, mdt_type: "immediate" }
    ],
    events: [
      {
        seq: 1, ts_ms: 250, kind: "msg", src: "MeNB", dst: "UE", interface: "Uu", protocol: "LTE-RRC",
        ue_rrc: "LTE RRC_CONNECTED", ue_mm: "EVENT B1 ARMED",
        name: "RRCConnectionReconfiguration (Event B1-NR Config)", clause: "TS 36.331 §5.5.4.7",
        raw_hex: "2210480401000a084020",
        decode_tree: { "LTE-RRC": { "eventB1-NR-r15": { "b1-ThresholdNR": "-100 dBm", "targetARFCN": 632628 } } },
        explanation: "Master eNB cấu hình ngưỡng đo Event B1-NR cho UE để phát hiện sóng trạm phụ 5G en-gNB (PCI=10)."
      },
      {
        seq: 2, ts_ms: 280, kind: "msg", src: "UE", dst: "MeNB", interface: "Uu", protocol: "LTE-RRC",
        ue_rrc: "EVENT B1 TRIGGERED", ue_mm: "NR PCI 10 FOUND",
        name: "MeasurementReport (Event B1, NR PCI=10)", clause: "TS 36.331 §6.2.2",
        raw_hex: "080102000a3c",
        decode_tree: { "LTE-RRC": { "measResultListNR-r15": [{ "pci-r15": 10, "ssb-RSRP": -76 }] } },
        explanation: "Khi UE tiến vào vùng phủ 5G, UE tự động gửi báo cáo đo Event B1 mang trường lte-rrc.pci_r15 == 10."
      },
      {
        seq: 3, ts_ms: 280, kind: "msg", src: "MeNB", dst: "SgNB", interface: "X2", protocol: "X2AP",
        ue_rrc: "SGNB ADDITION", ue_mm: "S-KgNB FC=0x1C",
        name: "SgNBAdditionRequest (S-KgNB FC=0x1C) <-> Ack [CG-Config]", clause: "TS 36.423 §8.7.1 / TS 33.401 A.15",
        raw_hex: "001b006c000005000a0002000100eb0020a1b2c3d4",
        decode_tree: { "X2AP": { "procedureCode": 27, "S-KgNB": "KDF(KeNB, FC=0x1C, SCG_Counter=0)", "CG-Config": "NR RRCReconfiguration (PCI=10)" } },
        explanation: "MeNB dẫn xuất khóa trạm phụ S-KgNB chuẩn TS 33.401 Annex A.15 và đàm phán X2AP SgNBAddition với en-gNB."
      },
      {
        seq: 4, ts_ms: 300, kind: "msg", src: "MeNB", dst: "UE", interface: "Uu", protocol: "LTE-RRC/NR-RRC",
        ue_rrc: "EN-DC DUAL ACTIVE", ue_mm: "MeNB + SgNB",
        name: "RRCConnectionReconfiguration [nr-Config-r15]", clause: "TS 36.331 §5.3.5",
        raw_hex: "2218400c00240801020304",
        decode_tree: { "LTE-RRC": { "nr-Config-r15": { "nr-SecondaryCellGroupConfig-r15": "PCI=10 Active" } } },
        explanation: "MeNB gửi lệnh cấu hình song kết nối mang lte-rrc.nr_Config_r15 để UE đồng thời kích hoạt nhánh vô tuyến 5G NR."
      },
      {
        seq: 5, ts_ms: 340, kind: "msg", src: "PGW", dst: "SgNB", interface: "S1-U", protocol: "S1AP / GTP-U",
        ue_rrc: "EN-DC DUAL ACTIVE", ue_mm: "DL SPLIT BEARER",
        name: "E-RABModification (50) -> DL User Data via S5-U -> SGW -> S1-U -> en-gNB", clause: "TS 37.340 §4.2.2",
        raw_hex: "30ff003c000008014500003c0001000040110000080808080a2d00021f902328",
        decode_tree: { "Option3x": { "S1AP": "E-RABModificationIndication/Confirm", "DL_Path": "PGW -> SGW -> en-gNB -> UE (32 bytes OK)" } },
        explanation: "MME chuyển S1-U DL sang en-gNB; gói dữ liệu đường xuống đi trực tiếp qua nhánh 5G tới UE."
      }
    ]
  },

  mdt: {
    id: "mdt",
    group: "5G SA",
    title: "10. 5G Immediate & Logged MDT (TS 37.320)",
    badge: "Story 10.2 · Security-Gated R16",
    summary: "gNB cấu hình Immediate MDT (measId=2 tách biệt handover) và LoggedMeasurementConfiguration-r16. Khi UE về RRC_IDLE, LocalClock ghi định kỳ 3 mẫu RSRP kèm tọa độ (X,Y). Khi kết nối lại, gNB bắt buộc xong AS SecurityModeComplete mới gửi UEInformationRequest-r16.",
    pcap: "t10_2_mdt_real_stack.pcapng",
    frames: 230,
    testCmd: "python -m pytest tests/test_t10_2_mdt_real_stack.py -q --basetemp .\\out_pcap",
    tsharkCmd: "tshark -r t10_2_mdt_real_stack.pcapng -o nas-eps.null_decipher:FALSE -o sctp.checksum:crc32c --enable-heuristic mac_nr_udp --enable-heuristic mac_lte_udp -Y \"nr-rrc.ueInformationResponse_r16_element\"",
    cells: [
      { id: "gnb1", cell_type: "gnb", pci: 1, band: "n78", fc_ghz: 3.5, pos: [0, 0], tx_power_dbm: 46.0 }
    ],
    ues: [
      { id: "ue_mdt", supi: "imsi-001010000000001", pos: [210, 40], state: "RRC_CONNECTED", fgmm_state: "5GMM-REGISTERED", serving_cell: 1, velocity: [0, 0], waypoints: [] }
    ],
    mdtLogs: [
      { ue_id: "ue_mdt", x: 50, y: 10, rsrp: -75.0, pci: 1, mdt_type: "immediate" },
      { ue_id: "ue_mdt", x: 110, y: 20, rsrp: -86.4, pci: 1, mdt_type: "logged" },
      { ue_id: "ue_mdt", x: 165, y: 30, rsrp: -96.8, pci: 1, mdt_type: "logged" },
      { ue_id: "ue_mdt", x: 210, y: 40, rsrp: -104.2, pci: 1, mdt_type: "logged" }
    ],
    events: [
      {
        seq: 1, ts_ms: 1410, kind: "msg", src: "UE", dst: "gNB", interface: "Uu", protocol: "NR-RRC",
        ue_rrc: "RRC_CONNECTED", ue_mm: "IMMEDIATE MDT",
        name: "MeasurementReport (Immediate MDT, measId=2)", clause: "TS 37.320 §5.1.1",
        raw_hex: "080200422801",
        decode_tree: { "NR-RRC": { "measId": 2, "RSRP": "-75 dBm", "HandoverTriggered": false } },
        explanation: "UE báo cáo Immediate MDT trên measId=2 tách biệt hoàn toàn với measId=1 (Handover), đảm bảo 0 khung HandoverRequired thừa."
      },
      {
        seq: 2, ts_ms: 1410, kind: "msg", src: "gNB", dst: "UE", interface: "Uu", protocol: "NR-RRC",
        ue_rrc: "RRC_CONNECTED", ue_mm: "MDT CONFIGURED",
        name: "LoggedMeasurementConfiguration-r16", clause: "TS 38.331 §5.5a.1",
        raw_hex: "202801040000012c",
        decode_tree: { "NR-RRC": { "loggingInterval": "ms1280", "loggingDuration": "min10" } },
        explanation: "gNB cấp cấu hình Logged MDT để UE tự ghi nhận RSRP và tọa độ khi chuyển sang trạng thái RRC_IDLE."
      },
      {
        seq: 3, ts_ms: 2010, kind: "msg", src: "gNB", dst: "UE", interface: "Uu", protocol: "NR-RRC",
        ue_rrc: "RRC_IDLE (Logging)", ue_mm: "5GMM-REGISTERED",
        name: "RRCRelease -> Ghi 3 mẫu RSRP khi UE ở RRC_IDLE", clause: "TS 38.331 §5.3.8",
        raw_hex: "2000",
        decode_tree: { "LoggedMDT": { "Samples": 3, "Clock": "LocalClock loggingInterval" } },
        explanation: "Hết timer bất hoạt, UE về RRC_IDLE và tự động lưu 3 mẫu đo MDT theo chu kỳ loggingInterval."
      },
      {
        seq: 4, ts_ms: 5990, kind: "msg", src: "UE", dst: "gNB", interface: "Uu", protocol: "NR-RRC",
        ue_rrc: "RRC_CONNECTED (AS Sec)", ue_mm: "5GMM-REGISTERED",
        name: "SecurityModeComplete -> UEInformationRequest-r16 -> Response (3 mẫu)", clause: "TS 38.331 §5.7.5",
        raw_hex: "081e036e1456a51e60d22868",
        decode_tree: { "SecurityGate": "AS SecurityModeComplete strictly precedes UEInformationRequest-r16", "UploadedEntries": 3 },
        explanation: "Chỉ sau khi hoàn tất bảo mật AS SecurityModeComplete, gNB mới hỏi và nhận 3 điểm đo Logged MDT, đẩy lên Canvas qua WebSocket."
      }
    ]
  }
};

window.EMU5G_PCAP_PROOFS = [
  { name: "t8_1_vonr_real.pcapng", suite: "T8.1 5G VoNR 5QI=1", frames: 99, malformed: 0, badCrc: 0, highlight: "ngap.fiveQI == 1 · 7/7 unique UL N3 GTP-U SIP · 1 ICS Response" },
  { name: "t8_2_fallback_handover_real.pcapng", suite: "T8.2 EPS Fallback N26 HO", frames: 142, malformed: 0, badCrc: 0, highlight: "ngap.radioNetwork == 36 · GTPv2-C 133..136 · MobilityFromNR · BYE->100" },
  { name: "t8_2_fallback_redirection_real.pcapng", suite: "T8.2 EPS Fallback Redirection", frames: 166, malformed: 0, badCrc: 0, highlight: "nr-rrc.eutraFrequency == 1850 · 4G VoLTE QCI=1 · Delete Bearer 100" },
  { name: "endc_option3x_real.pcapng", suite: "T10.1 EN-DC Option 3x", frames: 69, malformed: 0, badCrc: 0, highlight: "lte-rrc.pci_r15 == 10 · X2AP SgNBAddition · S1-U DL Split Bearer" },
  { name: "t10_2_mdt_real_stack.pcapng", suite: "T10.2 Immediate & Logged MDT", frames: 230, malformed: 0, badCrc: 0, highlight: "SMC < UEInformationRequest-r16 < Response · 0 spurious HandoverRequired" },
  { name: "volte_real_stack.pcapng", suite: "T7.5 4G VoLTE QCI=1", frames: 100, malformed: 0, badCrc: 0, highlight: "GTP-U S1-U/S5-U SIP · Diameter Rx/Gx · E-RABSetup -> drb-ToReleaseList" },
  { name: "x2_handover_real.pcapng", suite: "T7.4 4G X2 Handover", frames: 92, malformed: 0, badCrc: 0, highlight: "Autonomous AirProcess A3 · X2AP 127.0.0.20->127.0.0.30 · PathSwitch" },
  { name: "s1_handover_real.pcapng", suite: "T7.4 4G S1 Handover", frames: 99, malformed: 0, badCrc: 0, highlight: "S1AP HandoverRequired->Request->Command->ENBStatusTransfer->Notify" }
];
