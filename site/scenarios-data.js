/* Emu5G Verified 3GPP Signaling Scenarios (Viettel Bands ONLY: 5G n41 2.55GHz, n28 700MHz; 4G B3 1.835GHz, B1 2.14GHz, B8 945MHz, B28 773MHz)
   Complete 3GPP physical-to-Core ordering: RF Frequency Scan -> PSS/SSS -> PCI -> PBCH MIB -> PDSCH SIB1 (S-Criterion) -> RACH -> RRC -> NAS/AKA -> PDU/Voice/HO/MDT.
*/
window.EMU5G_VIETTEL_BANDS = [
  { id: "n41", rat: "gnb", label: "5G gNB · n41 (2.55 GHz TDD · 100 MHz)", band: "n41", fc_ghz: 2.55, arfcn: 510000, tx_power_dbm: 46.0 },
  { id: "n28", rat: "gnb", label: "5G gNB · n28 (700 MHz FDD · 10 MHz)", band: "n28", fc_ghz: 0.773, arfcn: 154600, tx_power_dbm: 43.0 },
  { id: "b3",  rat: "enb", label: "4G eNB · B3 (1.835 GHz FDD · 20 MHz)", band: "B3",  fc_ghz: 1.835, arfcn: 1500,   tx_power_dbm: 46.0 },
  { id: "b1",  rat: "enb", label: "4G eNB · B1 (2.14 GHz FDD · 20 MHz)",  band: "B1",  fc_ghz: 2.14,  arfcn: 300,    tx_power_dbm: 46.0 },
  { id: "b8",  rat: "enb", label: "4G eNB · B8 (945 MHz FDD · 10 MHz)",   band: "B8",  fc_ghz: 0.945, arfcn: 3650,   tx_power_dbm: 43.0 },
  { id: "b28", rat: "enb", label: "4G eNB · B28 (773 MHz FDD · 10 MHz)",  band: "B28", fc_ghz: 0.773, arfcn: 9360,   tx_power_dbm: 43.0 }
];

window.EMU5G_SCENARIOS = {
  power_on: {
    id: "power_on",
    group: "5G SA",
    title: "1. UE Mở máy -> Quét tần số -> PSS/SSS -> PCI -> MIB/SIB1 -> RACH -> Đăng ký 5G SA & Ping",
    badge: "Stories 0–3 · Viettel n41 (2.55 GHz)",
    summary: "Luồng chuẩn 3GPP từ lúc UE bật nguồn trên băng tần Viettel n41 (2500–2600 MHz): Quét tần số tìm cell mạnh nhất -> Giải mã PSS/SSS tính PCI = 3*N_ID(1)+N_ID(2) -> Đọc PBCH MIB -> Đọc PDSCH SIB1 & tính Tiêu chuẩn S -> RACH Msg1–4 -> Đăng ký 5G-AKA -> Bật bảo mật NAS/AS -> Lập PDU Session (IP 10.45.0.2) & Ping.",
    pcap: "t3_pdu_ping_real_stack.pcapng",
    frames: 78,
    testCmd: "python -m pytest tests/test_t3_e2e_real_stack.py -q --basetemp .\\out_pcap",
    tsharkCmd: "tshark -r t3_pdu_ping_real_stack.pcapng -o nas-eps.null_decipher:FALSE -o sctp.checksum:crc32c --enable-heuristic mac_nr_udp --enable-heuristic mac_lte_udp",
    cells: [
      { id: "gnb1", cell_type: "gnb", pci: 1, band: "n41", fc_ghz: 2.55, pos: [-110, 20], tx_power_dbm: 46.0 },
      { id: "gnb2", cell_type: "gnb", pci: 2, band: "n41", fc_ghz: 2.55, pos: [210, -20], tx_power_dbm: 46.0 }
    ],
    ues: [
      { id: "ue1", supi: "imsi-452040000000001", pos: [-30, 10], state: "RF_FREQ_SCAN", fgmm_state: "5GMM-DEREGISTERED", serving_cell: 1, velocity: [0, 0], waypoints: [] }
    ],
    mdtLogs: [
      { ue_id: "ue1", x: -30, y: 10, rsrp: -74.5, pci: 1, mdt_type: "immediate" }
    ],
    events: [
      {
        seq: 1, ts_ms: 0, kind: "msg", src: "Air", dst: "UE", interface: "Uu", protocol: "NR-PHY (RF Scan)",
        ue_rrc: "RF_FREQ_SCAN", ue_mm: "5GMM-DEREGISTERED",
        name: "RF Frequency Scan (Band n41: 2500–2600 MHz, GSCN Sync Raster)", clause: "TS 38.104 §5.4.3 / TS 38.304 §5.2.3",
        raw_hex: "0007c83000000001ff4b0002ff5e",
        decode_tree: { "RF-Scan": { "Band": "n41 (Viettel 2.55 GHz TDD)", "NR-ARFCN": 510000, "DetectedCarriers": [{ "Cell": "gNB1", "RSSI_dBm": -74.5, "Selected": true }, { "Cell": "gNB2", "RSSI_dBm": -92.1, "Selected": false }] } },
        explanation: "Ngay khi bật nguồn, tầng vật lý (L1) của UE quét lưới đồng bộ GSCN trên băng tần n41 (2.55 GHz), đo công suất sóng mang các trạm xung quanh và khóa vào tần số có tín hiệu mạnh nhất (gNB1: -74.5 dBm)."
      },
      {
        seq: 2, ts_ms: 5, kind: "msg", src: "gNB", dst: "UE", interface: "Uu", protocol: "NR-PHY (SSB: PSS/SSS)",
        ue_rrc: "PSS_SSS_SYNC (PCI=1)", ue_mm: "5GMM-DEREGISTERED",
        name: "PSS (N_ID2=1) & SSS (N_ID1=0) -> Tính PCI = 3*0 + 1 = 1", clause: "TS 38.211 §7.4.2.2 & §7.4.2.3",
        raw_hex: "0001000000011e00",
        decode_tree: { "SSB-Sync": { "PSS": { "Sequence": "M-sequence 127", "N_ID^(2)": 1, "Sync": "Symbol & Slot timing locked" }, "SSS": { "Sequence": "Gold 127", "N_ID^(1)": 0, "Sync": "10ms Frame timing locked" }, "DerivedPCI": "PCI = 3 * N_ID^(1) + N_ID^(2) = 1" } },
        explanation: "UE tương quan chuỗi PSS tìm N_ID^(2)=1 để đồng bộ slot, sau đó giải mã chuỗi SSS tìm N_ID^(1)=0 để đồng bộ khung 10ms và suy ra chính xác Physical Cell ID: PCI = 3 × 0 + 1 = 1."
      },
      {
        seq: 3, ts_ms: 10, kind: "msg", src: "gNB", dst: "UE", interface: "Uu", protocol: "NR-RRC (PBCH / BCCH)",
        ue_rrc: "MIB_DECODED", ue_mm: "5GMM-DEREGISTERED",
        name: "PBCH Decoding -> NR MIB (SFN, SCS=30kHz, CORESET#0)", clause: "TS 38.331 §6.2.2",
        raw_hex: "0040100080",
        decode_tree: { "MIB": { "DescramblingKey": "PCI=1 (DMRS v = PCI mod 4)", "systemFrameNumber": 0, "subCarrierSpacingCommon": "scs30or120", "pdcch-ConfigSIB1": "CORESET#0 & SearchSpace#0 located" } },
        explanation: "Chỉ sau khi có PCI=1, UE mới giải xáo trộn được kênh PBCH để đọc MasterInformationBlock (MIB), lấy chỉ số khung SFN và vị trí CORESET#0 để tìm kênh điều khiển PDCCH của SIB1."
      },
      {
        seq: 4, ts_ms: 15, kind: "msg", src: "gNB", dst: "UE", interface: "Uu", protocol: "NR-RRC (PDSCH / BCCH)",
        ue_rrc: "CAMPED_NORMALLY (RRC_IDLE)", ue_mm: "5GMM-DEREGISTERED",
        name: "SIB1 (PLMN 452-04 Viettel, TAC=1) -> Tiêu chuẩn S (Srxlev > 0)", clause: "TS 38.331 §5.2.2 / TS 38.304 §5.2.3.2",
        raw_hex: "004010000452040000018000",
        decode_tree: { "SIB1": { "PLMN": "452-04 (Viettel)", "TAC": 1, "q-RxLevMin": "-120 dBm", "rach-ConfigCommon": "PRACH Preamble 0..63" }, "S-Criterion": "Srxlev = -74.5 - (-120) = +45.5 dB > 0 -> CAMPED" },
        explanation: "Từ cấu hình CORESET#0 trong MIB, UE giải mã PDSCH lấy SIB1 (PLMN 452-04, TAC=1, ngưỡng q-RxLevMin=-120 dBm và cấu hình PRACH). UE kiểm tra Srxlev > 0 thỏa mãn và cắm trại thành công (Camped Normally)."
      },
      {
        seq: 5, ts_ms: 25, kind: "msg", src: "UE", dst: "gNB", interface: "Uu", protocol: "NR-MAC (PRACH)",
        ue_rrc: "RACH_IN_PROGRESS", ue_mm: "5GMM-DEREGISTERED",
        name: "RACH Msg1 (PRACH Preamble #16) -> Msg2 (MAC RAR)", clause: "TS 38.321 §5.1",
        raw_hex: "500010004601",
        decode_tree: { "PRACH": { "RAPID": 16, "SourceConfig": "From SIB1 rach-ConfigCommon" }, "MAC-RAR": { "TimingAdvance": 2, "Temp-C-RNTI": "0x4601", "UL-Grant": "Allocated" } },
        explanation: "Dùng tham số PRACH vừa đọc từ SIB1, UE phát Msg1 Preamble #16; gNB tính Timing Advance, cấp tạm C-RNTI 0x4601 và trả MAC RAR (Msg2)."
      },
      {
        seq: 6, ts_ms: 35, kind: "msg", src: "UE", dst: "gNB", interface: "Uu", protocol: "NR-RRC",
        ue_rrc: "RRC_SETUP", ue_mm: "5GMM-DEREGISTERED",
        name: "RACH Msg3 (RRCSetupRequest) -> Msg4 (RRCSetup SRB1)", clause: "TS 38.331 §5.3.3",
        raw_hex: "000102030405060718a040020180",
        decode_tree: { "RRCSetupRequest": { "establishmentCause": "mo-Signalling" }, "RRCSetup": { "radioBearerConfig": "SRB1 Active", "ContentionResolution": "OK" } },
        explanation: "UE gửi RRCSetupRequest (Msg3); gNB giải quyết tranh chấp và phản hồi RRCSetup (Msg4) thiết lập kênh báo hiệu SRB1."
      },
      {
        seq: 7, ts_ms: 45, kind: "msg", src: "UE", dst: "AMF", interface: "N2", protocol: "NGAP/NAS-5GS",
        ue_rrc: "RRC_CONNECTED", ue_mm: "5GMM-REGISTERED-INITIATED",
        name: "RRCSetupComplete -> InitialUEMessage [Registration Request, SUCI]", clause: "TS 24.501 §5.5.1.2 / TS 38.413 §8.6.1",
        raw_hex: "000f40480000050055000200010026001f1e7e004179000d015402040000000000000001",
        decode_tree: { "NGAP": { "procedureCode": 15, "RAN-UE-NGAP-ID": 1 }, "5GMM": { "MessageType": "0x41 Registration Request", "SUCI": "suci-0-452-04-0000-0-0-0000000001" } },
        explanation: "UE gửi RRCSetupComplete bọc NAS Registration Request (SUCI); gNB đóng gói vào NGAP InitialUEMessage truyền lên AMF qua SCTP."
      },
      {
        seq: 8, ts_ms: 75, kind: "msg", src: "AMF", dst: "AUSF", interface: "SBI", protocol: "HTTP/JSON",
        ue_rrc: "RRC_CONNECTED", ue_mm: "5GMM-AUTHENTICATING",
        name: "5G-AKA Vector (AMF -> AUSF -> UDM Milenage)", clause: "TS 33.501 §6.1.3 / TS 35.206",
        raw_hex: "504f5354202f6e617573662d617574682f76312f75652d61757468656e7469636174696f6e73",
        decode_tree: { "Nausf_UEAuthentication": { "ServingNetwork": "5G:mnc004.mcc452.3gppnetwork.org", "Derived": ["RAND", "AUTN", "HXRES*", "K_SEAF", "K_AMF"] } },
        explanation: "AMF gọi SBI HTTP tới AUSF và UDM chạy Milenage thật để sinh vector xác thực 5G-AKA và khóa gốc K_AMF."
      },
      {
        seq: 9, ts_ms: 115, kind: "msg", src: "AMF", dst: "UE", interface: "N2", protocol: "NGAP/NAS-5GS",
        ue_rrc: "RRC_CONNECTED", ue_mm: "5GMM-AUTHENTICATING",
        name: "Authentication Request (RAND, AUTN) <-> Authentication Response (RES*)", clause: "TS 24.501 §5.4.1",
        raw_hex: "7e0056000200002110a1b2c3d4e5f60718293a4b5c6d7e8f90",
        decode_tree: { "5GMM": { "Request": "0x56 Authentication Request", "Response": "0x57 Authentication Response (128-bit RES* verified)" } },
        explanation: "UE xác minh mạng thật qua AUTN, tính RES* bằng khóa SIM và gửi trả AUSF xác thực hai chiều thành công."
      },
      {
        seq: 10, ts_ms: 165, kind: "msg", src: "AMF", dst: "UE", interface: "N2", protocol: "NGAP/NAS-5GS",
        ue_rrc: "RRC_CONNECTED", ue_mm: "5GMM-SECURITY-ACTIVE",
        name: "NAS SecurityModeCommand <-> Complete (128-NIA2 / 128-NEA2)", clause: "TS 33.501 §6.7.2",
        raw_hex: "7e031a2b3c4d007e005d020002",
        decode_tree: { "5GMM-Security": { "Ciphering": "128-5G-EA2 (AES-CTR)", "Integrity": "128-5G-IA2 (AES-CMAC)" } },
        explanation: "AMF và UE kích hoạt toàn vẹn và mã hóa NAS bằng K_NASint / K_NASenc dẫn xuất từ K_AMF."
      },
      {
        seq: 11, ts_ms: 215, kind: "msg", src: "AMF", dst: "gNB", interface: "N2", protocol: "NGAP/NR-RRC",
        ue_rrc: "RRC_CONNECTED (AS Sec)", ue_mm: "5GMM-SECURITY-ACTIVE",
        name: "InitialContextSetupRequest (KgNB) -> AS SecurityMode -> UE Capability", clause: "TS 38.413 §8.3.1 / TS 38.331 §5.3.4",
        raw_hex: "000e007a000007000a00020001005500020001001c000700045204000001005e0020",
        decode_tree: { "NGAP": { "KgNB": "256-bit TS 33.501 A.9" }, "NR-RRC": { "AS_Security": "SecurityModeCommand/Complete", "Capability": "UECapabilityEnquiry/Information (Band n41, n28)" } },
        explanation: "gNB nhận khóa KgNB từ AMF, kích hoạt bảo mật vô tuyến AS Security rồi hỏi năng lực băng tần UE (Band n41/n28)."
      },
      {
        seq: 12, ts_ms: 260, kind: "msg", src: "gNB", dst: "UE", interface: "Uu", protocol: "NR-RRC/NAS-5GS",
        ue_rrc: "RRC_CONNECTED (SRB2)", ue_mm: "5GMM-REGISTERED",
        name: "RRCReconfiguration (SRB2 + Registration Accept) -> Registration Complete", clause: "TS 38.331 §5.3.5 / TS 24.501 §5.5.1",
        raw_hex: "20024801007e02aa11bb22017e0042",
        decode_tree: { "NR-RRC": { "SRB2": "Setup", "RRCReconfigurationComplete": "OK" }, "5GMM": { "5G-GUTI": "452-04-01-01-00000001", "State": "5GMM-REGISTERED" } },
        explanation: "gNB thiết lập SRB2 kèm Registration Accept cấp 5G-GUTI; UE gửi Registration Complete và chính thức lên sóng 5G SA."
      },
      {
        seq: 13, ts_ms: 340, kind: "msg", src: "UE", dst: "UPF", interface: "N3", protocol: "PFCP / GTP-U / ICMP",
        ue_rrc: "RRC_CONNECTED (DRB1)", ue_mm: "5GMM-REGISTERED (Online)",
        name: "PDU Session (v-internet, PFCP N4, IP 10.45.0.2) -> ICMP Ping 8.8.8.8", clause: "TS 23.502 §4.3.2.2 / TS 29.281",
        raw_hex: "34ff00540000138900000085011001004500004c00010000400100000a2d000208080808",
        decode_tree: { "5GSM": { "DNN": "v-internet", "IP": "10.45.0.2", "QFI": 1 }, "GTP-U": { "TEID": "0x00001389", "ICMP": "10.45.0.2 <-> 8.8.8.8 OK" } },
        explanation: "UE lập phiên PDU Session (SMF -> UPF PFCP N4 -> gNB DRB1) nhận IP 10.45.0.2 và gửi gói ICMP Ping thật qua đường hầm GTP-U N3."
      }
    ]
  },

  idle_paging: {
    id: "idle_paging",
    group: "5G SA",
    title: "2. UE Nghỉ (RRC_IDLE), Đệm gói DL, Paging -> RACH -> Service Request",
    badge: "Story 4 · Viettel n41 · TS 23.502 §4.2.3.3",
    summary: "UE về RRC_IDLE sau thời gian bất hoạt. Gói tin DL bị UPF đệm lại, phát PFCP Session Report -> NGAP/NR RRC Paging. UE thức dậy thực hiện RACH Msg1–4 trước khi gửi NAS Service Request để khôi phục đường hầm N3 và nhận gói đệm.",
    pcap: "story4_paging_real_stack.pcapng",
    frames: 74,
    testCmd: "python -m pytest tests/test_t4_e2e_real_stack.py -q --basetemp .\\out_pcap",
    tsharkCmd: "tshark -r story4_paging_real_stack.pcapng -o sctp.checksum:crc32c --enable-heuristic mac_nr_udp -Y \"ngap.procedureCode == 24\"",
    cells: [
      { id: "gnb1", cell_type: "gnb", pci: 1, band: "n41", fc_ghz: 2.55, pos: [0, 0], tx_power_dbm: 46.0 }
    ],
    ues: [
      { id: "ue1", supi: "imsi-452040000000001", pos: [95, 25], state: "RRC_IDLE", fgmm_state: "5GMM-REGISTERED (CM-IDLE)", serving_cell: 1, velocity: [0, 0], waypoints: [] }
    ],
    mdtLogs: [],
    events: [
      {
        seq: 1, ts_ms: 1000, kind: "msg", src: "gNB", dst: "AMF", interface: "N2", protocol: "NGAP / NR-RRC",
        ue_rrc: "RRC_IDLE", ue_mm: "5GMM-REGISTERED (CM-IDLE)",
        name: "UEContextRelease [user-inactivity] -> NR RRCRelease", clause: "TS 38.413 §8.3.3",
        raw_hex: "00290024000003000a00020001005500020001000f00020014",
        decode_tree: { "NGAP": { "Cause": "user-inactivity" }, "NR-RRC": { "State": "RRC_IDLE (DRX Paging Monitoring)" } },
        explanation: "Hết timer bất hoạt, gNB giải phóng ngữ cảnh vô tuyến đưa UE về RRC_IDLE và chỉ thức dậy theo chu kỳ DRX nghe Paging."
      },
      {
        seq: 2, ts_ms: 1200, kind: "msg", src: "UPF", dst: "SMF", interface: "N4", protocol: "PFCP",
        ue_rrc: "RRC_IDLE", ue_mm: "5GMM-REGISTERED (Buffering)",
        name: "PFCP Session Report Request (Downlink Data Report)", clause: "TS 29.244 §7.5.8",
        raw_hex: "213800280000000000000001000005000027000101",
        decode_tree: { "PFCP": { "MessageType": 56, "ReportType": "DLDR", "BufferedPayload": "dl-paging-trigger" } },
        explanation: "Có gói tin đường xuống tới 10.45.0.2 khi N3 đang tạm dừng; UPF đệm gói tin và báo PFCP Session Report lên SMF."
      },
      {
        seq: 3, ts_ms: 1240, kind: "msg", src: "AMF", dst: "gNB", interface: "N2", protocol: "NGAP / NR-RRC",
        ue_rrc: "PAGING_RECEIVED", ue_mm: "5GMM-REGISTERED",
        name: "NGAP Paging (5G-S-TMSI) -> NR RRC Paging (PCCH)", clause: "TS 38.413 §8.5 / TS 38.331 §5.3.2",
        raw_hex: "0018402e000003006e000700000000000001",
        decode_tree: { "NGAP": { "procedureCode": 24, "UEPagingIdentity": "5G-S-TMSI" }, "NR-RRC": { "Channel": "PCCH Paging" } },
        explanation: "AMF gửi NGAP Paging tới gNB trong Tracking Area; gNB phát NR RRC Paging trên kênh PCCH đánh thức UE."
      },
      {
        seq: 4, ts_ms: 1300, kind: "msg", src: "UE", dst: "gNB", interface: "Uu", protocol: "NR-MAC / NR-RRC",
        ue_rrc: "RACH_SETUP (mt-Access)", ue_mm: "5GMM-REGISTERED",
        name: "RACH Msg1–4 (PRACH -> RAR -> RRCSetupRequest [mt-Access] -> RRCSetup)", clause: "TS 38.321 §5.1 / TS 38.331 §5.3.3",
        raw_hex: "500011004602",
        decode_tree: { "RACH": { "Preamble": 17, "Cause": "mt-Access" }, "RRCSetup": "SRB1 Re-established" },
        explanation: "Vì đang ở RRC_IDLE (không còn kênh vô tuyến), UE phải chạy lại RACH 4 bước với cause=mt-Access để dựng SRB1 trước khi gửi NAS."
      },
      {
        seq: 5, ts_ms: 1340, kind: "msg", src: "UE", dst: "AMF", interface: "N2", protocol: "NGAP/NAS-5GS",
        ue_rrc: "RRC_CONNECTED", ue_mm: "5GMM-SERVICE-REQUEST",
        name: "RRCSetupComplete -> InitialUEMessage [NAS Service Request]", clause: "TS 24.501 §5.6.1",
        raw_hex: "000f403800000500550002000200260015147e01aa11bb22047e004c",
        decode_tree: { "5GMM": { "MessageType": "0x4c Service Request", "IntegrityMAC": "128-NIA2 Verified" } },
        explanation: "Trên SRB1 vừa lập, UE gửi NAS Service Request (có bảo vệ toàn vẹn 128-NIA2) tới AMF để khôi phục phiên dữ liệu."
      },
      {
        seq: 6, ts_ms: 1380, kind: "msg", src: "UPF", dst: "UE", interface: "N3", protocol: "GTP-U / UDP",
        ue_rrc: "RRC_CONNECTED (DRB1)", ue_mm: "5GMM-REGISTERED (Flushed)",
        name: "InitialContextSetup -> AS Security -> PFCP N3 Active -> Xả gói đệm", clause: "TS 23.502 §4.2.3.3",
        raw_hex: "34ff003c010000010000008501000100450000340001000040110000080808080a2d0002",
        decode_tree: { "UPF": { "FAR": "BUFF -> FORW", "DeliveredToUE": "dl-paging-trigger" } },
        explanation: "AS Security và DRB1 khôi phục xong; SMF báo UPF xả toàn bộ gói tin đệm qua GTP-U N3 về tới UE."
      }
    ]
  },

  xn_ho: {
    id: "xn_ho",
    group: "5G SA",
    title: "3. Di chuyển 5G: Event A3 -> Xn Handover -> CF-RACH -> PathSwitch -> TAU",
    badge: "Story 5 · Viettel n41 · TS 38.423 XnAP",
    summary: "UE di chuyển từ gNB1 (n41, PCI=1, TAC=1) sang gNB2 (n41, PCI=2, TAC=2). Event A3 kích hoạt XnAP HandoverRequest/Ack -> RRCReconfiguration(withSync) -> UE đồng bộ RACH không tranh chấp sang gNB2 -> RRCReconfigurationComplete -> NGAP PathSwitch -> Đọc SIB1 TAC=2 -> Mobility Registration Update.",
    pcap: "story5_xn_real_stack.pcapng",
    frames: 310,
    testCmd: "python -m pytest tests/test_t5_e2e_real_stack.py -q --basetemp .\\out_pcap",
    tsharkCmd: "tshark -r story5_xn_real_stack.pcapng -o nas-eps.null_decipher:FALSE -o sctp.checksum:crc32c --enable-heuristic mac_nr_udp --enable-heuristic mac_lte_udp -Y \"xnap\"",
    cells: [
      { id: "gnb1", cell_type: "gnb", pci: 1, band: "n41", fc_ghz: 2.55, pos: [-150, 0], tx_power_dbm: 46.0 },
      { id: "gnb2", cell_type: "gnb", pci: 2, band: "n41", fc_ghz: 2.55, pos: [150, 0], tx_power_dbm: 46.0 }
    ],
    ues: [
      { id: "ue_mob", supi: "imsi-452040000000001", pos: [110, 0], state: "RRC_CONNECTED", fgmm_state: "5GMM-REGISTERED (TAC 2)", serving_cell: 2, velocity: [15, 0], waypoints: [[150, 0]] }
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
        name: "MeasurementReport (Event A3: Neighbor PCI 2 > Serving PCI 1)", clause: "TS 38.331 §5.5.4.4",
        raw_hex: "08010045024c",
        decode_tree: { "NR-RRC": { "measId": 1, "ServingPCI": 1, "NeighborPCI": 2, "Band": "n41 (2.55 GHz)", "Event": "A3 (+3 dB)" } },
        explanation: "UE đo SSB của gNB2 (PCI=2) mạnh hơn gNB1 (PCI=1) vượt ngưỡng Event A3 và gửi MeasurementReport tự phát."
      },
      {
        seq: 2, ts_ms: 1240, kind: "msg", src: "gNB1", dst: "gNB2", interface: "Xn", protocol: "XnAP",
        ue_rrc: "HO_PREPARATION", ue_mm: "5GMM-REGISTERED",
        name: "XnAP HandoverRequest <-> HandoverRequestAcknowledge", clause: "TS 38.423 §8.2.1",
        raw_hex: "00000060000004000000020001000400020002",
        decode_tree: { "XnAP": { "procedureCode": 0, "Source": "127.0.0.2", "Target": "127.0.0.3", "Allocated": "Dedicated CF-RACH Preamble + New C-RNTI" } },
        explanation: "gNB1 và gNB2 đàm phán trực tiếp qua TCP XnAP; gNB2 cấp phát trước tài nguyên và trả về RRCReconfiguration chứa reconfigurationWithSync."
      },
      {
        seq: 3, ts_ms: 1265, kind: "msg", src: "gNB1", dst: "UE", interface: "Uu", protocol: "NR-RRC / NR-MAC",
        ue_rrc: "CF_RACH_TO_GNB2", ue_mm: "5GMM-REGISTERED",
        name: "RRCReconfiguration (withSync PCI=2) -> Đồng bộ & CF-RACH sang gNB2 -> Complete", clause: "TS 38.331 §5.3.5.5",
        raw_hex: "2002080200024609",
        decode_tree: { "HO-Execution": { "TargetPCI": 2, "RACH": "Contention-Free RACH to gNB2", "Confirm": "RRCReconfigurationComplete -> gNB2" } },
        explanation: "UE nhận lệnh chuyển giao, đồng bộ xuống gNB2 (PCI=2) bằng RACH không tranh chấp, khóa lại khóa AS mới và gửi RRCReconfigurationComplete cho gNB2."
      },
      {
        seq: 4, ts_ms: 1285, kind: "msg", src: "gNB2", dst: "AMF", interface: "N2", protocol: "NGAP",
        ue_rrc: "RRC_CONNECTED (PCI 2)", ue_mm: "5GMM-REGISTERED",
        name: "NGAP PathSwitchRequest <-> PathSwitchRequestAcknowledge", clause: "TS 38.413 §8.4.4",
        raw_hex: "00190042000003005500020002002800020001",
        decode_tree: { "NGAP": { "procedureCode": 25, "UPF_N3_Switched": "gNB1 -> gNB2" } },
        explanation: "Chỉ sau khi UE đã bám thành công vào gNB2, gNB2 mới gửi PathSwitchRequest để AMF/SMF chuyển đường hầm UPF N3 sang trạm mới."
      },
      {
        seq: 5, ts_ms: 1380, kind: "msg", src: "gNB2", dst: "gNB1", interface: "Xn", protocol: "XnAP",
        ue_rrc: "RRC_CONNECTED (PCI 2)", ue_mm: "5GMM-REGISTERED",
        name: "XnAP UEContextRelease", clause: "TS 38.423 §8.2.3",
        raw_hex: "00040014000002000000020001000400020002",
        decode_tree: { "XnAP": { "procedureCode": 4, "Action": "Release gNB1 UE context" } },
        explanation: "gNB2 thông báo gNB1 giải phóng tài nguyên vô tuyến cũ."
      },
      {
        seq: 6, ts_ms: 1440, kind: "msg", src: "UE", dst: "AMF", interface: "Uu", protocol: "NR-RRC / NAS-5GS",
        ue_rrc: "RRC_CONNECTED (PCI 2)", ue_mm: "5GMM-REGISTERED (TAC 2)",
        name: "Đọc SIB1 (TAC=2) từ gNB2 -> Registration Request (Mobility Update / TAU)", clause: "TS 24.501 §5.5.1.3",
        raw_hex: "7e02a1b2c3d4027e004102",
        decode_tree: { "SIB1_gNB2": { "TAC": 2 }, "5GMM": { "RegistrationType": "Mobility Registration Updating", "Result": "Registration Accept/Complete" } },
        explanation: "UE đọc SIB1 từ gNB2 thấy TAC=2 khác TAC=1 cũ nên tự phát Mobility Registration Update (TAU) cập nhật vùng vị trí với AMF."
      }
    ]
  },

  rlf_dereg: {
    id: "rlf_dereg",
    group: "5G SA",
    title: "4. Sự cố RLF (Cell Reselection + Reestablishment), Timer T3560 & Tắt máy",
    badge: "Story 6 · Viettel n41 · Failure & Switch-off",
    summary: "Xử lý sự cố chuẩn 3GPP: truyền lại Authentication Request đúng chu kỳ T3560 = 6.0s khi rớt gói; khi xảy ra RLF, UE quét lại PSS/SSS/MIB/SIB1 chọn cell rồi mới gửi RRCReestablishmentRequest; và tắt nguồn Switch-Off Deregistration.",
    pcap: "story6_timers_proxy.pcapng",
    frames: 58,
    testCmd: "python -m pytest tests/test_t6_e2e_real_stack.py -q --basetemp .\\out_pcap",
    tsharkCmd: "tshark -r story6_timers_proxy.pcapng -o sctp.checksum:crc32c --enable-heuristic mac_nr_udp -Y \"nas_5gs.mm.message_type == 0x56\"",
    cells: [
      { id: "gnb1", cell_type: "gnb", pci: 1, band: "n41", fc_ghz: 2.55, pos: [0, 0], tx_power_dbm: 46.0 }
    ],
    ues: [
      { id: "ue1", supi: "imsi-452040000000001", pos: [180, -40], state: "RRC_IDLE (Switched Off)", fgmm_state: "5GMM-DEREGISTERED", serving_cell: 1, velocity: [0, 0], waypoints: [] }
    ],
    mdtLogs: [],
    events: [
      {
        seq: 1, ts_ms: 20, kind: "msg", src: "AMF", dst: "UE", interface: "N2", protocol: "NGAP/NAS-5GS",
        ue_rrc: "RRC_CONNECTED", ue_mm: "T3560 RUNNING",
        name: "Authentication Request (Lần 1 bị drop -> T3560 = 6.0s)", clause: "TS 24.501 §5.4.1.3",
        raw_hex: "7e0056000200002110",
        decode_tree: { "Timer": { "Name": "T3560", "Duration": "6.0 s (SimClock)", "DropProxy": "Dropped attempt #1" } },
        explanation: "Bản tin Authentication Request đầu tiên bị rớt; AMF khởi chạy bộ định thời T3560 = 6.0 giây."
      },
      {
        seq: 2, ts_ms: 6040, kind: "msg", src: "AMF", dst: "UE", interface: "N2", protocol: "NGAP/NAS-5GS",
        ue_rrc: "RRC_CONNECTED", ue_mm: "5GMM-AUTHENTICATING",
        name: "Authentication Request (Truyền lại đúng mốc +6.02s)", clause: "TS 24.501 §5.4.1.3",
        raw_hex: "7e0056000200002110",
        decode_tree: { "Retransmission": { "Elapsed": "6.020 s", "Attempt": 2, "Status": "UE Responded" } },
        explanation: "Hết hạn T3560, AMF truyền lại Authentication Request chính xác sau 6.0 giây trên đồng hồ ảo."
      },
      {
        seq: 3, ts_ms: 8100, kind: "msg", src: "UE", dst: "gNB", interface: "Uu", protocol: "NR-PHY / NR-RRC",
        ue_rrc: "RLF -> CELL_RESELECTION", ue_mm: "5GMM-REGISTERED",
        name: "Phát hiện RLF (T310 hết hạn) -> Quét lại PSS/SSS/MIB/SIB1 -> RACH", clause: "TS 38.331 §5.3.7.2",
        raw_hex: "000100000001",
        decode_tree: { "RLF-Recovery": { "Trigger": "T310 Expiry (Out-of-Sync)", "Step1": "Scan & Sync PSS/SSS/MIB/SIB1", "Step2": "PRACH Preamble" } },
        explanation: "Khi mất liên kết vô tuyến (RLF), UE dừng truyền, quét lại cell khả dụng (PSS/SSS/MIB/SIB1) và chạy RACH trước khi xin nối lại RRC."
      },
      {
        seq: 4, ts_ms: 8200, kind: "msg", src: "UE", dst: "gNB", interface: "Uu", protocol: "NR-RRC",
        ue_rrc: "RRC_REESTABLISHED", ue_mm: "5GMM-REGISTERED",
        name: "RRCReestablishmentRequest (shortMAC-I) -> RRCReestablishment -> Complete", clause: "TS 38.331 §5.3.7",
        raw_hex: "0400460100018a12",
        decode_tree: { "NR-RRC": { "c-RNTI": "0x4601", "physCellId": 1, "shortMAC-I": "Verified with K_RRCint" } },
        explanation: "UE gửi shortMAC-I xác thực ngữ cảnh cũ để khôi phục nhanh kết nối RRC mà không phải chạy lại toàn bộ Registration."
      },
      {
        seq: 5, ts_ms: 9500, kind: "msg", src: "UE", dst: "AMF", interface: "N2", protocol: "NAS-5GS",
        ue_rrc: "RRC_IDLE", ue_mm: "5GMM-DEREGISTERED (Switch-off)",
        name: "Deregistration Request (Switch-off = 1) -> Giải phóng PFCP N4", clause: "TS 24.501 §5.5.2.2",
        raw_hex: "7e02cc11dd22057e004509",
        decode_tree: { "5GMM": { "MessageType": "0x45 Deregistration Request", "SwitchOff": 1, "DeregAcceptExpected": false } },
        explanation: "Khi người dùng tắt máy, UE gửi Deregistration Request (switch-off=1); mạng thu hồi phiên UPF PFCP và không gửi Deregistration Accept."
      }
    ]
  },

  attach_4g: {
    id: "attach_4g",
    group: "4G LTE",
    title: "5. 4G LTE: UE Mở máy -> Quét B3/B1/B8 -> PSS/SSS -> PCI -> MIB/SIB -> Initial Attach",
    badge: "Story 7.2b · Viettel B3 (1.835 GHz)",
    summary: "UE 4G bật nguồn trên băng tần Viettel B3 (1.835 GHz, EARFCN 1500): Quét tần số -> giải mã LTE PSS/SSS suy ra PCI=101 -> đọc MIB/SIB1/SIB2 (S-Criterion) -> RACH Msg1–4 -> EPS-AKA -> ESM Info (APN=v-internet) TRƯỚC S6a ULR -> lập Default Bearer EBI=5.",
    pcap: "t7_2b_real_stack.pcapng",
    frames: 38,
    testCmd: "python -m pytest tests/test_t7_2b_real_stack.py -q --basetemp .\\out_pcap",
    tsharkCmd: "tshark -r t7_2b_real_stack.pcapng -o nas-eps.null_decipher:FALSE -o sctp.checksum:crc32c --enable-heuristic mac_lte_udp",
    cells: [
      { id: "enb1", cell_type: "enb", pci: 101, band: "B3", fc_ghz: 1.835, pos: [-90, 10], tx_power_dbm: 46.0 },
      { id: "enb2", cell_type: "enb", pci: 102, band: "B1", fc_ghz: 2.14,  pos: [180, -20], tx_power_dbm: 46.0 }
    ],
    ues: [
      { id: "ue4g", supi: "imsi-452040000000001", pos: [10, 10], state: "RF_FREQ_SCAN", fgmm_state: "EMM-DEREGISTERED", serving_cell: 101, velocity: [0, 0], waypoints: [] }
    ],
    mdtLogs: [],
    events: [
      {
        seq: 1, ts_ms: 0, kind: "msg", src: "Air", dst: "UE", interface: "Uu", protocol: "LTE-PHY (RF Scan)",
        ue_rrc: "RF_FREQ_SCAN", ue_mm: "EMM-DEREGISTERED",
        name: "RF Frequency Scan (Viettel B3 1.835GHz / B1 2.14GHz / B8 945MHz)", clause: "TS 36.101 / TS 36.304 §5.2.3",
        raw_hex: "05dc0065ff4a012c0066ff5d",
        decode_tree: { "LTE-RF-Scan": { "StrongestCarrier": "Band B3 (1.835 GHz, EARFCN 1500, -75.2 dBm)", "Secondary": "Band B1 (2.14 GHz, -91.4 dBm)" } },
        explanation: "UE 4G bật nguồn quét các băng tần Viettel (B3 1800, B1 2100, B8 900, B28 700 MHz) và khóa vào sóng mang B3 mạnh nhất."
      },
      {
        seq: 2, ts_ms: 4, kind: "msg", src: "eNB", dst: "UE", interface: "Uu", protocol: "LTE-PHY (PSS/SSS)",
        ue_rrc: "PSS_SSS_SYNC (PCI=101)", ue_mm: "EMM-DEREGISTERED",
        name: "LTE PSS (N_ID2=2) & SSS (N_ID1=33) -> Tính PCI = 3*33 + 2 = 101", clause: "TS 36.211 §6.11",
        raw_hex: "002100020065",
        decode_tree: { "LTE-Sync": { "PSS": "Zadoff-Chu -> N_ID^(2) = 2 (5ms sync)", "SSS": "N_ID^(1) = 33 (10ms frame sync)", "DerivedPCI": "PCI = 3 * 33 + 2 = 101" } },
        explanation: "UE giải mã Zadoff-Chu PSS tìm N_ID^(2)=2, giải mã SSS tìm N_ID^(1)=33 để suy ra PCI=101 và đọc được kênh tham chiếu CRS."
      },
      {
        seq: 3, ts_ms: 8, kind: "msg", src: "eNB", dst: "UE", interface: "Uu", protocol: "LTE-RRC (PBCH / BCCH)",
        ue_rrc: "CAMPED_NORMALLY (RRC_IDLE)", ue_mm: "EMM-DEREGISTERED",
        name: "PBCH MIB (20 MHz) -> PDSCH SIB1 (PLMN 452-04, S-Criterion) & SIB2 (PRACH)", clause: "TS 36.331 §5.2.2",
        raw_hex: "40000452040001",
        decode_tree: { "LTE-MIB": { "dl-Bandwidth": "n100 (20 MHz)", "SFN": 0 }, "LTE-SIB1_SIB2": { "PLMN": "452-04 (Viettel)", "TAC": 1, "S-Criterion": "Srxlev > 0 -> CAMPED", "PRACH": "SIB2 Config Loaded" } },
        explanation: "Có PCI=101, UE đọc PBCH MIB lấy băng thông 20 MHz, rồi giải mã SIB1 (chọn PLMN 452-04, kiểm tra Tiêu chuẩn S) và SIB2 lấy cấu hình RACH."
      },
      {
        seq: 4, ts_ms: 15, kind: "msg", src: "UE", dst: "eNB", interface: "Uu", protocol: "LTE-MAC / LTE-RRC",
        ue_rrc: "RRC_CONNECTED", ue_mm: "EMM-REGISTERED-INITIATED",
        name: "4G RACH Msg1–4 -> RRCConnectionSetupComplete [Attach + PDN]", clause: "TS 36.331 §5.3.3",
        raw_hex: "074171080954020400000001",
        decode_tree: { "LTE-RACH": "PRACH -> RAR -> RRCConnectionRequest -> Setup -> Complete", "NAS-EPS": "Attach Request + PDN Connectivity Request" },
        explanation: "UE chạy RACH 4 bước với eNB và gửi Attach Request + PDN Connectivity Request qua S1AP InitialUEMessage lên MME."
      },
      {
        seq: 5, ts_ms: 25, kind: "msg", src: "MME", dst: "HSS", interface: "S6a", protocol: "Diameter",
        ue_rrc: "RRC_CONNECTED", ue_mm: "EPS-AKA & NAS-SEC",
        name: "Diameter S6a AIR/AIA (cmd=318) -> EPS-AKA -> NAS SMC (128-EEA2/EIA2)", clause: "TS 29.272 §7.2.5",
        raw_hex: "0100016a8000013e01000025",
        decode_tree: { "Diameter-S6a": { "Command": "318 AIR/AIA", "Keys": "K_ASME -> K_NASenc / K_NASint (128-EEA2/EIA2)" } },
        explanation: "MME lấy vector EPS-AKA từ HSS, xác thực hai chiều với UE và kích hoạt bảo mật NAS-EPS."
      },
      {
        seq: 6, ts_ms: 35, kind: "msg", src: "MME", dst: "UE", interface: "S1-MME", protocol: "S1AP/NAS-EPS",
        ue_rrc: "RRC_CONNECTED", ue_mm: "ESM-INFO (APN)",
        name: "ESM Information Request <-> Response (APN=v-internet) [TRƯỚC S6a ULR]", clause: "TS 23.401 §5.3.2.1",
        raw_hex: "278a1b2c3d0102d900",
        decode_tree: { "ESM": { "APN": "v-internet", "Compliance": "Strictly precedes Diameter S6a ULR (cmd=316)" } },
        explanation: "Đúng thứ tự chuẩn TS 23.401: MME hỏi APN trong kênh NAS đã mã hóa trước khi gửi Diameter S6a ULR lên HSS."
      },
      {
        seq: 7, ts_ms: 55, kind: "msg", src: "MME", dst: "SGW", interface: "S11", protocol: "GTPv2-C / S1AP",
        ue_rrc: "RRC_CONNECTED (DRB1)", ue_mm: "EMM-REGISTERED (EBI 5)",
        name: "S6a ULR/ULA -> S11/S5-C Create Session (10.45.0.2, EBI=5) -> Attach Complete", clause: "TS 29.274 §7.2.1 / TS 36.413",
        raw_hex: "4820007b0000000000000100",
        decode_tree: { "GTPv2-C": { "CreateSession": "32->33 OK", "ModifyBearer": "34->35 OK", "IP": "10.45.0.2", "EBI": 5 }, "LTE-RRC": "AS SMC -> UECapability -> DRB1 Active" },
        explanation: "Hoàn tất S6a ULR, tạo đường hầm SGW/PGW, bật bảo mật AS, cấu hình DRB1, trao Attach Accept/Complete và Modify Bearer."
      }
    ]
  },

  volte: {
    id: "volte",
    group: "4G LTE",
    title: "6. 4G VoLTE IMS & Kênh chuyên dụng QCI=1 (Viettel B3)",
    badge: "Story 7.5 · Viettel B3 · Diameter Rx/Gx",
    summary: "UE 4G trên băng tần Viettel B3 (1.835 GHz) đăng ký SIP qua GTP-U S1-U/S5-U, gọi thoại kích hoạt P-CSCF -> Diameter Rx AAR -> PCRF -> Diameter Gx RAR -> PGW GTPv2 Create Bearer (QCI=1, EBI=6) -> DRB2 và thu hồi trọn vẹn sau BYE.",
    pcap: "volte_real_stack.pcapng",
    frames: 100,
    testCmd: "python -m pytest tests/test_t7_5_real_stack.py -q --basetemp .\\out_pcap",
    tsharkCmd: "tshark -r volte_real_stack.pcapng -o nas-eps.null_decipher:FALSE -o sctp.checksum:crc32c --enable-heuristic mac_nr_udp --enable-heuristic mac_lte_udp -Y \"gtpv2.message_type == 95\"",
    cells: [
      { id: "enb1", cell_type: "enb", pci: 101, band: "B3", fc_ghz: 1.835, pos: [-80, 10], tx_power_dbm: 46.0 }
    ],
    ues: [
      { id: "ue4g", supi: "imsi-452040000000001", pos: [20, 10], state: "RRC_CONNECTED", fgmm_state: "EMM-REGISTERED (EBI 5+6)", serving_cell: 101, velocity: [0, 0], waypoints: [] }
    ],
    mdtLogs: [
      { ue_id: "ue4g", x: 20, y: 10, rsrp: -76.3, pci: 101, mdt_type: "immediate" }
    ],
    events: [
      {
        seq: 1, ts_ms: 260, kind: "msg", src: "UE", dst: "P-CSCF", interface: "S1-U", protocol: "GTP-U/SIP",
        ue_rrc: "RRC_CONNECTED", ue_mm: "IMS REGISTERED",
        name: "SIP REGISTER -> 401 -> 200 OK (GTP-U S1-U -> S5-U -> SGi)", clause: "RFC 3261 / TS 23.228",
        raw_hex: "30ff01b400001389450001ac00010000401100000a2d00027f00001a",
        decode_tree: { "IMS": { "Domain": "ims.mnc004.mcc452.3gppnetwork.org", "S1-U TEID": "0x1389", "S5-U TEID": "0x1b59" } },
        explanation: "UE 4G đăng ký IMS qua đường hầm GTP-U S1-U/S5-U tới P-CSCF."
      },
      {
        seq: 2, ts_ms: 360, kind: "msg", src: "UE", dst: "P-CSCF", interface: "S1-U", protocol: "GTP-U/SIP",
        ue_rrc: "RRC_CONNECTED", ue_mm: "SIP INVITE",
        name: "SIP INVITE (AMR-WB Audio) -> Diameter Rx AAR (265) -> Gx RAR (258)", clause: "TS 29.214 / TS 29.212",
        raw_hex: "01000146c000010901000005",
        decode_tree: { "Diameter": { "Rx": "AA-Request (64 kbps AUDIO)", "Gx": "Re-Auth-Request (volte-voice, QCI=1)" } },
        explanation: "P-CSCF gửi Rx AAR tới PCRF; PCRF cài luật QCI=1 lên PGW qua Gx RAR."
      },
      {
        seq: 3, ts_ms: 440, kind: "msg", src: "PGW", dst: "MME", interface: "S11", protocol: "GTPv2-C / S1AP",
        ue_rrc: "RRC_CONNECTED (DRB2)", ue_mm: "VOLTE QCI=1 ACTIVE",
        name: "Create Bearer Request (95, QCI=1) -> E-RABSetup -> LTE Reconfig DRB2", clause: "TS 29.274 §7.2.3",
        raw_hex: "485f0055000000010000020049000100055d0016004900010006",
        decode_tree: { "GTPv2-C": { "MessageType": 95, "DedicatedEBI": 6, "QCI": 1 }, "LTE-RRC": "DRB2 Established" },
        explanation: "PGW tạo Dedicated Bearer QCI=1 qua S5-C/S11 -> S1AP E-RABSetupRequest -> eNB cấu hình DRB2 cho thoại VoLTE."
      },
      {
        seq: 4, ts_ms: 780, kind: "msg", src: "P-CSCF", dst: "UE", interface: "S1-U", protocol: "GTP-U/SIP",
        ue_rrc: "RRC_CONNECTED (DRB2)", ue_mm: "CALL ESTABLISHED",
        name: "SIP 183 -> PRACK -> UPDATE -> 180 Ringing -> 200 OK -> ACK", clause: "RFC 3261 §13.3",
        raw_hex: "30ff0144000007d14500013c00010000401100007f00001a0a2d0002",
        decode_tree: { "SIP": { "Dialog": "Established on DRB2 QCI=1" } },
        explanation: "Hoàn tất bắt tay SIP dialog và duy trì cuộc gọi thoại VoLTE trên kênh chuyên dụng DRB2."
      },
      {
        seq: 5, ts_ms: 960, kind: "msg", src: "MME", dst: "SGW", interface: "S11", protocol: "S1AP / GTPv2-C",
        ue_rrc: "RRC_CONNECTED (DRB1)", ue_mm: "EMM-REGISTERED",
        name: "SIP BYE -> E-RABReleaseCommand -> drb-ToReleaseList -> Delete Bearer Rsp (100)", clause: "TS 29.274 §7.2.10",
        raw_hex: "4864001f0000000100000500020002001000",
        decode_tree: { "GTPv2-C": { "MessageType": 100, "Cause": "Request Accepted" }, "LTE-RRC": { "drb-ToReleaseList": [2] } },
        explanation: "Sau SIP BYE, hệ thống thu hồi DRB2 qua LTE RRCConnectionReconfiguration và xác nhận Delete Bearer Response (100)."
      }
    ]
  },

  vonr: {
    id: "vonr",
    group: "5G Voice",
    title: "7. 5G SA VoNR & QoS Flow 5QI=1 (Viettel n41)",
    badge: "Story 8.1 · Viettel n41 · 5QI=1 / QFI=2",
    summary: "Trên băng tần Viettel n41 (2.55 GHz), UE thực hiện SIP REGISTER/INVITE đi thật trong GTP-U N3/N6, kích hoạt P-CSCF -> PCF N5 -> SMF -> PFCP/NGAP/NAS 5QI=1 (QFI=2, DRB2) và thu hồi sạch khi gửi SIP BYE.",
    pcap: "t8_1_vonr_real.pcapng",
    frames: 99,
    testCmd: "python -m pytest tests/test_t8_1_real_stack.py -q --basetemp .\\out_pcap",
    tsharkCmd: "tshark -r t8_1_vonr_real.pcapng -o nas-eps.null_decipher:FALSE -o sctp.checksum:crc32c --enable-heuristic mac_nr_udp --enable-heuristic mac_lte_udp -Y \"ngap.fiveQI == 1\"",
    cells: [
      { id: "gnb1", cell_type: "gnb", pci: 1, band: "n41", fc_ghz: 2.55, pos: [-120, 40], tx_power_dbm: 46.0 },
      { id: "gnb2", cell_type: "gnb", pci: 2, band: "n41", fc_ghz: 2.55, pos: [220, -30], tx_power_dbm: 46.0 }
    ],
    ues: [
      { id: "ue1", supi: "imsi-452040000000001", pos: [-40, 20], state: "RRC_CONNECTED", fgmm_state: "5GMM-REGISTERED (VoNR)", serving_cell: 1, velocity: [0, 0], waypoints: [] }
    ],
    mdtLogs: [
      { ue_id: "ue1", x: -80, y: 30, rsrp: -72.2, pci: 1, mdt_type: "immediate" },
      { ue_id: "ue1", x: -40, y: 20, rsrp: -76.6, pci: 1, mdt_type: "immediate" }
    ],
    events: [
      {
        seq: 1, ts_ms: 430, kind: "msg", src: "UE", dst: "P-CSCF", interface: "N3", protocol: "GTP-U/SIP",
        ue_rrc: "RRC_CONNECTED", ue_mm: "IMS REGISTERED",
        name: "SIP REGISTER -> 401 Unauthorized -> 200 OK (GTP-U N3)", clause: "RFC 3261 / TS 24.229",
        raw_hex: "34ff01b4000013890000008501100100450001ac00010000401100000a2d00027f00001a",
        decode_tree: { "GTPv1-U": { "TEID": "0x00001389", "QFI": 1 }, "IMS": "ims.mnc004.mcc452.3gppnetwork.org" },
        explanation: "UE đăng ký dịch vụ IMS qua đường hầm người dùng GTP-U N3 -> UPF N6 -> P-CSCF."
      },
      {
        seq: 2, ts_ms: 580, kind: "msg", src: "UE", dst: "P-CSCF", interface: "N3", protocol: "GTP-U/SIP / SBI",
        ue_rrc: "RRC_CONNECTED", ue_mm: "VONR SETUP",
        name: "SIP INVITE (AMR-WB) -> P-CSCF N5 -> PCF -> SMF N7", clause: "TS 29.514 / TS 23.502",
        raw_hex: "34ff02680000138900000085011001004500026000010000401100000a2d00027f00001a",
        decode_tree: { "N5_SBI": { "POST": "/npcf-policyauthorization/v1/app-sessions", "fiveQi": 1, "qfi": 2, "gbrKbps": 64 } },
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
        name: "PDUSessionResourceModifyRequest (5QI=1, QFI=2) -> NR Reconfig DRB2", clause: "TS 38.413 §8.2.2",
        raw_hex: "001a0072000003000a00020001005500020001004a005600000100007b004e000100880102",
        decode_tree: { "NGAP": { "procedureCode": 26, "fiveQI": 1, "qfi": 2 }, "5GSM": { "MessageType": "0xc9 PDU Session Modification Command" } },
        explanation: "AMF/SMF yêu cầu gNB cấp DRB2 chuyên dụng cho 5QI=1; Wireshark giải mã rõ ngap.fiveQI == 1 và nas_5gs.sm.5qi == 1."
      },
      {
        seq: 5, ts_ms: 1150, kind: "msg", src: "P-CSCF", dst: "UE", interface: "N3", protocol: "GTP-U/SIP",
        ue_rrc: "RRC_CONNECTED (DRB2)", ue_mm: "CALL ESTABLISHED",
        name: "SIP 183 -> PRACK -> UPDATE -> 180 Ringing -> 200 OK -> ACK", clause: "RFC 3261 §13.3",
        raw_hex: "34ff01400100000100000085010002004500013800010000401100007f00001a0a2d0002",
        decode_tree: { "SIP": { "Dialog": "Established on NR DRB2 (5QI=1)" } },
        explanation: "Cuộc gọi thoại 5G VoNR hoàn tất bắt tay SIP và hoạt động trên kênh chuyên dụng DRB2."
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
    title: "8. 5G (n41) -> 4G (B3) EPS Fallback qua UDP GTPv2-C N26 Handover",
    badge: "Story 8.2 · Viettel n41 -> B3 · FC=0x74",
    summary: "UE khởi tạo SIP INVITE trên 5G Viettel n41, gNB trả nguyên nhân ims-voice-eps-fallback (36), kích hoạt chuyển giao 5GS->EPS qua UDP N26 (K_ASME' FC=0x74) -> MobilityFromNRCommand -> UE đồng bộ RACH sang eNB B3 -> S1AP HandoverNotify -> VoLTE QCI=1 -> BYE thu hồi bearer.",
    pcap: "t8_2_fallback_handover_real.pcapng",
    frames: 142,
    testCmd: "python -m pytest tests/test_t8_2_real_stack.py -q --basetemp .\\out_pcap",
    tsharkCmd: "tshark -r t8_2_fallback_handover_real.pcapng -o nas-eps.null_decipher:FALSE -o sctp.checksum:crc32c --enable-heuristic mac_nr_udp --enable-heuristic mac_lte_udp -Y \"gtpv2.message_type == 133\"",
    cells: [
      { id: "gnb1", cell_type: "gnb", pci: 1,   band: "n41", fc_ghz: 2.55,  pos: [-140, 20], tx_power_dbm: 46.0 },
      { id: "enb1", cell_type: "enb", pci: 101, band: "B3",  fc_ghz: 1.835, pos: [160, 20],  tx_power_dbm: 46.0 }
    ],
    ues: [
      { id: "dual_ue1", supi: "imsi-452040000000001", pos: [10, 20], state: "RRC_CONNECTED", fgmm_state: "EPS-REGISTERED (N26 HO)", serving_cell: 101, velocity: [0, 0], waypoints: [] }
    ],
    mdtLogs: [
      { ue_id: "dual_ue1", x: -90, y: 20, rsrp: -75.5, pci: 1, mdt_type: "immediate" },
      { ue_id: "dual_ue1", x: 10, y: 20, rsrp: -79.1, pci: 101, mdt_type: "immediate" }
    ],
    events: [
      {
        seq: 1, ts_ms: 60, kind: "msg", src: "UE", dst: "P-CSCF", interface: "N3", protocol: "GTP-U/SIP",
        ue_rrc: "NR RRC_CONNECTED (n41)", ue_mm: "5GMM-REGISTERED",
        name: "SIP INVITE (5G SA n41 Trigger)", clause: "TS 23.502 §4.13.6.1",
        raw_hex: "34ff02780000138900000085011001004500027000010000401100000a2d00027f00001a",
        decode_tree: { "SIP": { "Method": "INVITE", "RAT": "5G NR Band n41" } },
        explanation: "DualModeUE đang ở 5G SA (n41) gửi SIP INVITE qua GTP-U N3 -> UPF -> P-CSCF -> PCF -> SMF yêu cầu QoS Flow 5QI=1."
      },
      {
        seq: 2, ts_ms: 180, kind: "msg", src: "gNB", dst: "AMF", interface: "N2", protocol: "NGAP",
        ue_rrc: "EPS_FALLBACK_TRIGGERED", ue_mm: "5GS->EPS",
        name: "PDUSessionResourceModifyResponse [Cause=36] -> NGAP HandoverRequired", clause: "TS 38.413 §9.3.1.2 / §8.4.1",
        raw_hex: "201a002c000003000a000200010055000200010079000c000100000004002400",
        decode_tree: { "NGAP": { "RadioNetworkCause": "36 (ims-voice-eps-fallback-or-rat-fallback-triggered)", "HandoverType": "fivegs-to-eps" } },
        explanation: "gNB từ chối 5QI=1 với mã nguyên nhân 36 và phát NGAP HandoverRequired yêu cầu AMF chuyển giao sang 4G LTE B3."
      },
      {
        seq: 3, ts_ms: 220, kind: "msg", src: "AMF", dst: "MME", interface: "N26", protocol: "GTPv2-C",
        ue_rrc: "N26_PREPARE", ue_mm: "K_ASME' FC=0x74",
        name: "Forward Relocation Request (133, K_ASME' FC=0x74) -> S1AP HO Prep -> Rsp (134)", clause: "TS 29.274 §7.3.1 / TS 33.501 A.14.2",
        raw_hex: "4885006800000001000001000100080000101000000000f16b002c008200",
        decode_tree: { "GTPv2-C": { "MessageType": "133 -> 134", "K_ASME'": "KDF(K_AMF, FC=0x74, DL NAS COUNT)", "Target": "eNB B3 PCI=101" } },
        explanation: "AMF dẫn xuất K_ASME' theo đúng TS 33.501 A.14.2 (FC=0x74) gửi qua UDP N26 sang MME; MME chuẩn bị phiên SGW/PGW và Target eNB B3."
      },
      {
        seq: 4, ts_ms: 310, kind: "msg", src: "gNB", dst: "UE", interface: "Uu", protocol: "NR-RRC / LTE-RRC",
        ue_rrc: "LTE_SYNC_RACH (B3)", ue_mm: "EPS MAPPED",
        name: "NGAP HandoverCommand -> MobilityFromNRCommand [LTE Reconfig] -> LTE RACH & Complete", clause: "TS 38.331 §5.4.3",
        raw_hex: "2008010218400c201002004880000000",
        decode_tree: { "NR-RRC": { "MobilityFromNRCommand": "targetRAT=eutra (B3 EARFCN 1500, PCI=101)" }, "LTE-Execution": "Sync -> RACH -> RRCConnectionReconfigurationComplete -> eNB" },
        explanation: "UE nhận MobilityFromNRCommand bọc LTE RRCConnectionReconfiguration, đồng bộ sóng mang B3, chạy RACH vào eNB và gửi RRCConnectionReconfigurationComplete."
      },
      {
        seq: 5, ts_ms: 360, kind: "msg", src: "MME", dst: "AMF", interface: "N26", protocol: "S1AP / GTPv2-C",
        ue_rrc: "LTE RRC_CONNECTED (B3)", ue_mm: "EMM-REGISTERED",
        name: "S1AP HandoverNotify -> S11 Modify Bearer -> Forward Relocation Complete (135/136)", clause: "TS 29.274 §7.3.3",
        raw_hex: "488700160000000100000200",
        decode_tree: { "S1AP": "HandoverNotify", "N26": "Forward Relocation Complete Notification (135) / Ack (136)" },
        explanation: "eNB báo HandoverNotify về MME; SGW cập nhật S1-U và MME chốt hoàn tất chuyển giao N26 với AMF."
      },
      {
        seq: 6, ts_ms: 530, kind: "msg", src: "MME", dst: "eNB", interface: "S1-MME", protocol: "S1AP / GTPv2-C",
        ue_rrc: "LTE DRB2 (QCI=1)", ue_mm: "VOLTE ACTIVE -> BYE RELEASE",
        name: "E-RABSetupRequest (QCI=1) -> VoLTE 200 OK -> BYE -> Delete Bearer Rsp (100)", clause: "TS 36.413 §8.2.1 & §8.2.3",
        raw_hex: "0007002400000300000002000100080002000100230008000100060000",
        decode_tree: { "VoLTE": { "Setup": "QCI=1 EBI=6 DRB2", "Teardown": "SIP BYE -> E-RABReleaseCommand -> Delete Bearer Response (100)" } },
        explanation: "Cuộc gọi thoại chạy trên 4G VoLTE QCI=1 và thu hồi trọn vẹn DRB2 sau khi UE gửi SIP BYE."
      }
    ]
  },

  endc: {
    id: "endc",
    group: "Inter-RAT",
    title: "9. EN-DC Option 3x (Viettel 4G B3 MeNB + 5G n41 SgNB)",
    badge: "Story 10.1 · B3 + n41 · FC=0x1C",
    summary: "UE kết nối Master eNB (Viettel B3 1.835 GHz, PCI=101), đo Event B1 phát hiện 5G en-gNB (Viettel n41 2.55 GHz, PCI=10). MeNB dẫn xuất S-KgNB (TS 33.401 A.15 FC=0x1C), X2AP SgNBAddition -> UE RACH nhánh 5G -> SgNBReconfigurationComplete -> S1-U DL Split Bearer.",
    pcap: "endc_option3x_real.pcapng",
    frames: 69,
    testCmd: "python -m pytest tests/test_t10_1_endc_real_stack.py -q --basetemp .\\out_pcap",
    tsharkCmd: "tshark -r endc_option3x_real.pcapng -o nas-eps.null_decipher:FALSE -o sctp.checksum:crc32c --enable-heuristic mac_nr_udp --enable-heuristic mac_lte_udp -Y \"x2ap.procedureCode == 27\"",
    cells: [
      { id: "menb1",  cell_type: "enb", pci: 101, band: "B3",  fc_ghz: 1.835, pos: [-120, 0], tx_power_dbm: 46.0 },
      { id: "engnb1", cell_type: "gnb", pci: 10,  band: "n41", fc_ghz: 2.55,  pos: [140, 0],  tx_power_dbm: 46.0 }
    ],
    ues: [
      { id: "ue_endc", supi: "imsi-452040000000001", pos: [30, 0], state: "RRC_CONNECTED", fgmm_state: "EN-DC ACTIVE (B3 + n41)", serving_cell: 101, velocity: [0, 0], waypoints: [] }
    ],
    mdtLogs: [
      { ue_id: "ue_endc", x: 30, y: 0, rsrp: -74.4, pci: 10, mdt_type: "immediate" }
    ],
    events: [
      {
        seq: 1, ts_ms: 250, kind: "msg", src: "MeNB", dst: "UE", interface: "Uu", protocol: "LTE-RRC",
        ue_rrc: "LTE RRC_CONNECTED (B3)", ue_mm: "EVENT B1 ARMED",
        name: "RRCConnectionReconfiguration (Event B1-NR Config: Band n41 ARFCN 510000)", clause: "TS 36.331 §5.5.4.7",
        raw_hex: "2210480401000a084020",
        decode_tree: { "LTE-RRC": { "eventB1-NR-r15": { "b1-ThresholdNR": "-100 dBm", "targetARFCN": "510000 (Viettel n41)" } } },
        explanation: "Master eNB (B3) cấu hình ngưỡng đo Event B1-NR để UE quét sóng SSB trạm phụ 5G en-gNB (n41, PCI=10)."
      },
      {
        seq: 2, ts_ms: 280, kind: "msg", src: "UE", dst: "MeNB", interface: "Uu", protocol: "LTE-RRC",
        ue_rrc: "EVENT B1 TRIGGERED", ue_mm: "NR n41 PCI 10 FOUND",
        name: "MeasurementReport (Event B1, NR PCI=10, SS-RSRP=-74 dBm)", clause: "TS 36.331 §6.2.2",
        raw_hex: "080102000a3c",
        decode_tree: { "LTE-RRC": { "measResultListNR-r15": [{ "pci-r15": 10, "band": "n41", "ssb-RSRP": -74 }] } },
        explanation: "UE đồng bộ SSB của en-gNB (n41), đọc ra PCI=10 và gửi báo cáo Event B1 (lte-rrc.pci_r15 == 10) về MeNB."
      },
      {
        seq: 3, ts_ms: 285, kind: "msg", src: "MeNB", dst: "SgNB", interface: "X2", protocol: "X2AP",
        ue_rrc: "SGNB ADDITION", ue_mm: "S-KgNB FC=0x1C",
        name: "SgNBAdditionRequest (S-KgNB FC=0x1C) <-> Ack [CG-Config]", clause: "TS 36.423 §8.7.1 / TS 33.401 A.15",
        raw_hex: "001b006c000005000a0002000100eb0020a1b2c3d4",
        decode_tree: { "X2AP": { "procedureCode": 27, "S-KgNB": "KDF(KeNB, FC=0x1C, SCG_Counter=0)", "CG-Config": "NR CellGroupConfig PCI=10 (n41)" } },
        explanation: "MeNB dẫn xuất khóa trạm phụ S-KgNB chuẩn TS 33.401 Annex A.15 và gửi X2AP SgNBAdditionRequest tới en-gNB."
      },
      {
        seq: 4, ts_ms: 300, kind: "msg", src: "MeNB", dst: "UE", interface: "Uu", protocol: "LTE-RRC/NR-RRC",
        ue_rrc: "SCG_RACH_SYNC (n41)", ue_mm: "EN-DC ACTIVATING",
        name: "RRCConnectionReconfiguration [nr-Config-r15] -> Complete -> SgNBReconfigurationComplete", clause: "TS 36.331 §5.3.5 / TS 36.423 §8.7.2",
        raw_hex: "2218400c00240801020304",
        decode_tree: { "LTE-RRC": { "nr-Config-r15": "SCG PCI=10 (n41)" }, "X2AP": "SgNBReconfigurationComplete + UE RACH on NR SCG" },
        explanation: "UE kích hoạt nhánh 5G n41, trả RRCConnectionReconfigurationComplete; MeNB báo SgNBReconfigurationComplete sang en-gNB và UE chạy RACH đồng bộ SCG."
      },
      {
        seq: 5, ts_ms: 340, kind: "msg", src: "PGW", dst: "SgNB", interface: "S1-U", protocol: "S1AP / GTP-U",
        ue_rrc: "EN-DC DUAL ACTIVE", ue_mm: "DL SPLIT BEARER (n41)",
        name: "E-RABModification (50) -> DL Data via PGW -> SGW -> S1-U -> en-gNB (n41) -> UE", clause: "TS 37.340 §4.2.2",
        raw_hex: "30ff003c000008014500003c0001000040110000080808080a2d00021f902328",
        decode_tree: { "Option3x": { "S1AP": "E-RABModificationIndication/Confirm", "DL_Path": "PGW -> SGW -> en-gNB (n41) -> UE" } },
        explanation: "MME cập nhật S1-U DL về en-gNB (Option 3x); dữ liệu đường xuống đổ trực tiếp qua nhánh 5G n41 tốc độ cao tới UE."
      }
    ]
  },

  mdt: {
    id: "mdt",
    group: "5G SA",
    title: "10. 5G Immediate & Logged MDT (Viettel n41 · TS 37.320)",
    badge: "Story 10.2 · Viettel n41 · Security-Gated R16",
    summary: "Trên trạm Viettel n41 (2.55 GHz), gNB cấu hình Immediate MDT (measId=2) và LoggedMeasurementConfiguration-r16. UE về RRC_IDLE ghi 3 mẫu RSRP kèm (X,Y); khi thức dậy chạy RACH -> Service Request -> Bắt buộc xong AS SecurityModeComplete mới gửi UEInformationRequest-r16.",
    pcap: "t10_2_mdt_real_stack.pcapng",
    frames: 230,
    testCmd: "python -m pytest tests/test_t10_2_mdt_real_stack.py -q --basetemp .\\out_pcap",
    tsharkCmd: "tshark -r t10_2_mdt_real_stack.pcapng -o nas-eps.null_decipher:FALSE -o sctp.checksum:crc32c --enable-heuristic mac_nr_udp --enable-heuristic mac_lte_udp -Y \"nr-rrc.ueInformationResponse_r16_element\"",
    cells: [
      { id: "gnb1", cell_type: "gnb", pci: 1, band: "n41", fc_ghz: 2.55, pos: [0, 0], tx_power_dbm: 46.0 }
    ],
    ues: [
      { id: "ue_mdt", supi: "imsi-452040000000001", pos: [210, 40], state: "RRC_CONNECTED", fgmm_state: "5GMM-REGISTERED", serving_cell: 1, velocity: [0, 0], waypoints: [] }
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
        name: "MeasurementReport (Immediate MDT, measId=2) -> LoggedMeasurementConfig-r16", clause: "TS 37.320 §5.1.1 / TS 38.331 §5.5a.1",
        raw_hex: "080200422801",
        decode_tree: { "ImmediateMDT": { "measId": 2, "Band": "n41", "HandoverIsolated": true }, "LoggedConfig": { "loggingInterval": "ms1280", "PLMN": "452-04" } },
        explanation: "UE báo cáo Immediate MDT trên measId=2 (tách biệt handover) và nhận cấu hình Logged MDT để tự đo khi về RRC_IDLE."
      },
      {
        seq: 2, ts_ms: 2010, kind: "msg", src: "gNB", dst: "UE", interface: "Uu", protocol: "NR-RRC",
        ue_rrc: "RRC_IDLE (Logging)", ue_mm: "5GMM-REGISTERED",
        name: "RRCRelease -> Ghi định kỳ 3 mẫu RSRP (X, Y) khi ở RRC_IDLE", clause: "TS 38.331 §5.3.8",
        raw_hex: "2000",
        decode_tree: { "LoggedMDT": { "Samples": 3, "Clock": "LocalClock loggingInterval" } },
        explanation: "Hết timer bất hoạt, UE về RRC_IDLE và tự động lưu 3 mẫu đo RSRP kèm tọa độ theo chu kỳ loggingInterval."
      },
      {
        seq: 3, ts_ms: 5920, kind: "msg", src: "UE", dst: "gNB", interface: "Uu", protocol: "NR-MAC / NR-RRC",
        ue_rrc: "RACH -> SERVICE_REQ", ue_mm: "5GMM-SERVICE-REQUEST",
        name: "RACH Msg1–4 -> RRCSetupComplete [Service Request, logMeasAvailable]", clause: "TS 38.331 §5.3.3",
        raw_hex: "500011004602",
        decode_tree: { "RACH": "Preamble #17 -> RAR -> RRCSetup", "RRCSetupComplete": { "logMeasAvailable-r16": true } },
        explanation: "UE kết nối lại bằng RACH 4 bước và báo cờ logMeasAvailable trong RRCSetupComplete kèm NAS Service Request."
      },
      {
        seq: 4, ts_ms: 5990, kind: "msg", src: "UE", dst: "gNB", interface: "Uu", protocol: "NR-RRC",
        ue_rrc: "RRC_CONNECTED (AS Sec)", ue_mm: "5GMM-REGISTERED",
        name: "AS SecurityModeComplete -> UEInformationRequest-r16 -> Response (3 mẫu)", clause: "TS 38.331 §5.7.5",
        raw_hex: "081e036e1456a51e60d22868",
        decode_tree: { "SecurityGate": "SecurityModeComplete strictly precedes UEInformationRequest-r16", "UploadedEntries": 3 },
        explanation: "Chỉ sau khi hoàn tất kích hoạt bảo mật AS SecurityModeComplete, gNB mới gửi UEInformationRequest-r16 và nhận 3 điểm đo MDT đẩy lên Canvas."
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
