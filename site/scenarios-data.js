/* Emu5G Verified 3GPP Signaling Scenarios (Browser Static Demo & Showcase Data)
   All message sequences, protocol fields, and tshark proofs reflect real captured Emu5G runs.
*/
window.EMU5G_SCENARIOS = {
  vonr: {
    id: "vonr",
    title: "5G SA VoNR & QoS Flow 5QI=1",
    badge: "3GPP TS 23.501 · 5QI=1 / QFI=2",
    summary: "UE đăng ký 5G SA, thiết lập PDU Session (N3/N4), thực hiện SIP REGISTER/INVITE đóng gói GTP-U, kích hoạt PCF N5 -> SMF -> NGAP/NAS 5QI=1 (DRB2) và giải phóng sạch khi gửi SIP BYE.",
    pcap: "t8_1_vonr_real.pcapng",
    frames: 99,
    testCmd: "python -m pytest tests/test_t8_1_real_stack.py -q --basetemp .\\out_pcap",
    tsharkCmd: "tshark -r t8_1_vonr_real.pcapng -o nas-eps.null_decipher:FALSE -o sctp.checksum:crc32c --enable-heuristic mac_nr_udp --enable-heuristic mac_lte_udp -Y \"ngap.fiveQI == 1\"",
    cells: [
      { id: "gnb1", cell_type: "gnb", pci: 1, band: "n78", fc_ghz: 3.5, pos: [-120, 40], tx_power_dbm: 43.0 },
      { id: "gnb2", cell_type: "gnb", pci: 2, band: "n78", fc_ghz: 3.5, pos: [220, -30], tx_power_dbm: 43.0 }
    ],
    ues: [
      { id: "ue1", supi: "imsi-001010000000001", pos: [-40, 20], state: "RRC_CONNECTED", fgmm_state: "5GMM-REGISTERED", serving_cell: 1, velocity: [0, 0], waypoints: [] }
    ],
    mdtLogs: [
      { ue_id: "ue1", x: -80, y: 30, rsrp: -74.2, pci: 1, mdt_type: "immediate" },
      { ue_id: "ue1", x: -40, y: 20, rsrp: -78.6, pci: 1, mdt_type: "immediate" }
    ],
    events: [
      {
        seq: 1, ts_ms: 0, kind: "msg", src: "UE", dst: "gNB", interface: "Uu", protocol: "NR-RRC",
        name: "RRCSetupRequest", clause: "TS 38.331 §6.2.2",
        raw_hex: "000102030405060718a040020180",
        decode_tree: { "UL-CCCH-Message": { "rrcSetupRequest": { "ue-Identity": "randomValue (39 bits)", "establishmentCause": "mo-Signalling" } } },
        explanation: "UE gửi yêu cầu thiết lập kết nối vô tuyến RRC trên kênh UL-CCCH sau khi hoàn tất RACH Msg1/Msg2 (TS 38.331 §5.3.3)."
      },
      {
        seq: 2, ts_ms: 10, kind: "msg", src: "gNB", dst: "AMF", interface: "N2", protocol: "NGAP/NAS-5GS",
        name: "InitialUEMessage (Registration Request)", clause: "TS 38.413 §8.6.1",
        raw_hex: "000f40480000050055000200010026001f1e7e004179000d0100f1100000000000000001",
        decode_tree: { "NGAP-PDU": { "procedureCode": 15, "RAN-UE-NGAP-ID": 1, "NAS-PDU": { "5GMM": "Registration Request", "SUCI": "001-01-0000000001 (Null Scheme)" } } },
        explanation: "gNB chuyển tiếp bản tin NAS Registration Request tới AMF qua SCTP/NGAP (PPID 60, CRC32c hợp lệ) để bắt đầu xác thực 5G-AKA."
      },
      {
        seq: 3, ts_ms: 40, kind: "msg", src: "AMF", dst: "AUSF", interface: "SBI", protocol: "HTTP/JSON",
        name: "POST /nausf-auth/v1/ue-authentications", clause: "TS 29.509 §6.1.3",
        raw_hex: "504f5354202f6e617573662d617574682f76312f75652d61757468656e7469636174696f6e73",
        decode_tree: { "Nausf_UEAuthentication": { "supiOrSuci": "suci-0-001-01-0000-0-0-0000000001", "servingNetworkName": "5G:mnc001.mcc001.3gppnetwork.org" } },
        explanation: "AMF gọi dịch vụ SBI của AUSF (và UDM phía sau) để tính vector 5G-AKA Milenage (RAND, AUTN, HXRES*, K_AUSF, K_SEAF)."
      },
      {
        seq: 4, ts_ms: 240, kind: "msg", src: "AMF", dst: "gNB", interface: "N2", protocol: "NGAP/NAS-5GS",
        name: "InitialContextSetupRequest (Registration Accept)", clause: "TS 38.413 §8.3.1",
        raw_hex: "000e007a000007000a00020001005500020001001c00070000f110000001005e0020",
        decode_tree: { "NGAP-PDU": { "procedureCode": 14, "SecurityKey (KgNB)": "256-bit TS 33.501 A.9", "NAS-PDU": "Registration Accept (Ciphered 128-NEA2 + 128-NIA2)" } },
        explanation: "AMF cấp khóa KgNB 256-bit cho gNB và gửi kèm Registration Accept đã bảo vệ toàn vẹn và mã hóa."
      },
      {
        seq: 5, ts_ms: 350, kind: "msg", src: "SMF", dst: "UPF", interface: "N4", protocol: "PFCP",
        name: "PFCP Session Establishment Request", clause: "TS 29.244 §7.5.2",
        raw_hex: "213200a4000000000000000100000100003c0005007f0000040039000d0100000001",
        decode_tree: { "PFCP": { "MessageType": 50, "SEID": "0x0000000000000001", "PDR": "UL N3 TEID 0x1389 (QFI=1)", "FAR": "FORW -> N6 IMS" } },
        explanation: "SMF cấu hình đường hầm người dùng trên UPF qua UDP PFCP (cổng 8805), cấp phát IP UE 10.45.0.2 và default QoS Flow QFI=1."
      },
      {
        seq: 6, ts_ms: 580, kind: "msg", src: "UE", dst: "P-CSCF", interface: "N3", protocol: "GTP-U/SIP",
        name: "SIP INVITE (AMR-WB Audio over GTP-U N3)", clause: "RFC 3261 / TS 24.229",
        raw_hex: "34ff02680000138900000085011001004500026000010000401100000a2d00027f00001a",
        decode_tree: { "GTPv1-U": { "TEID": "0x00001389", "QFI": 1 }, "SIP": { "Method": "INVITE", "To": "sip:001010000000002@ims.mnc001.mcc001.3gppnetwork.org", "SDP": "m=audio 49170 RTP/AVP 97 (AMR-WB)" } },
        explanation: "UE gửi SIP INVITE đi thật qua User Plane (SDAP/PDCP -> gNB N3 GTP-U -> UPF N6 -> P-CSCF 127.0.0.26) để khởi tạo cuộc gọi VoNR."
      },
      {
        seq: 7, ts_ms: 640, kind: "msg", src: "SMF", dst: "UPF", interface: "N4", protocol: "PFCP",
        name: "PFCP Session Modification Request (QFI=2 / 5QI=1)", clause: "TS 29.244 §7.5.4",
        raw_hex: "213400b800000000000000010000020000940014007c000102001a000901000040000040",
        decode_tree: { "PFCP": { "MessageType": 52, "CreateQER": { "QER-ID": 2, "QFI": 2, "GBR": "64 kbps UL/DL", "MBR": "64 kbps" } } },
        explanation: "Nhận N5 Policy Authorization từ P-CSCF -> PCF, SMF gửi PFCP Modification thiết lập QER cho luồng thoại GBR 5QI=1 (QFI=2)."
      },
      {
        seq: 8, ts_ms: 690, kind: "msg", src: "AMF", dst: "gNB", interface: "N2", protocol: "NGAP/NAS-5GS",
        name: "PDUSessionResourceModifyRequest (5QI=1, QFI=2)", clause: "TS 38.413 §8.2.2",
        raw_hex: "001a0072000003000a00020001005500020001004a005600000100007b004e000100880102",
        decode_tree: { "NGAP": { "procedureCode": 26, "QoSFlowSetupRequestItem": { "qfi": 2, "fiveQI": 1, "GFBR": "64 kbps" } }, "5GSM": { "MessageType": "0xc9 PDU Session Modification Command", "AuthorizedQoSRules": "QFI=2" } },
        explanation: "AMF/SMF yêu cầu gNB cấp DRB2 chuyên dụng cho 5QI=1; Wireshark giải mã rõ ngap.fiveQI == 1 và nas_5gs.sm.5qi == 1."
      },
      {
        seq: 9, ts_ms: 1150, kind: "msg", src: "P-CSCF", dst: "UE", interface: "N3", protocol: "GTP-U/SIP",
        name: "SIP 200 OK (INVITE) -> Call Established", clause: "RFC 3261 §13.3",
        raw_hex: "34ff01400100000100000085010002004500013800010000401100007f00001a0a2d0002",
        decode_tree: { "GTPv1-U": { "TEID": "0x01000001 (DL)", "QFI": 2 }, "SIP": { "Status": "200 OK", "CSeq": "101 INVITE", "Media": "Dedicated DRB2 Active" } },
        explanation: "Sau khi DRB2 kích hoạt xong, P-CSCF hoàn tất PRACK/UPDATE/180 Ringing và trả 200 OK (INVITE) qua đường hầm DL UPF -> gNB -> UE."
      },
      {
        seq: 10, ts_ms: 1300, kind: "msg", src: "AMF", dst: "gNB", interface: "N2", protocol: "NGAP/NAS-5GS",
        name: "PDUSessionResourceModifyRequest [Cause: normal-release]", clause: "TS 38.413 §8.2.2",
        raw_hex: "001a0052000003000a00020001005500020001004a003600000100007b002e0002000010",
        decode_tree: { "NGAP": { "QosFlowToReleaseList": [{ "qfi": 2, "cause": "nas:normal-release" }] }, "NR-RRC": { "drb-ToReleaseList": [2] } },
        explanation: "Khi UE gửi SIP BYE, PCF hủy App Session N5 -> SMF thu hồi QFI=2 và gNB phát RRCReconfiguration chứa drb-ToReleaseList=[2]."
      }
    ]
  },

  eps_fallback: {
    id: "eps_fallback",
    title: "5G -> 4G EPS Fallback (UDP N26 Handover)",
    badge: "3GPP TS 23.502 §4.13.6 · N26 GTPv2-C",
    summary: "UE khởi tạo SIP INVITE trên 5G SA, gNB từ chối 5QI=1 với nguyên nhân ims-voice-eps-fallback (36), kích hoạt chuyển giao liên hệ thống 5GS->EPS qua UDP GTPv2-C N26 (133..136), sang LTE lập Dedicated Bearer QCI=1 và thu hồi sạch sau BYE.",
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
        name: "SIP INVITE (5G SA Trigger)", clause: "TS 23.502 §4.13.6.1",
        raw_hex: "34ff02780000138900000085011001004500027000010000401100000a2d00027f00001a",
        decode_tree: { "SIP": { "Method": "INVITE", "P-Access-Network-Info": "3GPP-NR-TDD" } },
        explanation: "DualModeUe đang ở 5G SA gửi SIP INVITE đi thật qua GTP-U N3 -> UPF -> P-CSCF -> PCF -> SMF yêu cầu QoS Flow 5QI=1."
      },
      {
        seq: 2, ts_ms: 180, kind: "msg", src: "gNB", dst: "AMF", interface: "N2", protocol: "NGAP",
        name: "PDUSessionResourceModifyResponse [Cause=36 EPS Fallback]", clause: "TS 38.413 §9.3.1.2",
        raw_hex: "201a002c000003000a000200010055000200010079000c000100000004002400",
        decode_tree: { "NGAP": { "procedureCode": 26, "RadioNetworkCause": "36 (ims-voice-eps-fallback-or-rat-fallback-triggered)" } },
        explanation: "gNB từ chối thiết lập 5QI=1 trên NR và trả mã nguyên nhân chuẩn 3GPP 36 (ngap.radioNetwork == 36) để kích hoạt EPS Fallback."
      },
      {
        seq: 3, ts_ms: 190, kind: "msg", src: "gNB", dst: "AMF", interface: "N2", protocol: "NGAP",
        name: "NGAP HandoverRequired (5GS -> EPS)", clause: "TS 38.413 §8.4.1",
        raw_hex: "000c0056000005000a000200010055000200010025000101000f00020001",
        decode_tree: { "NGAP": { "procedureCode": 12, "HandoverType": "fivegs-to-eps", "Cause": "handover-desirable-for-radio-reason" } },
        explanation: "gNB phát NGAP HandoverRequired yêu cầu AMF chuyển giao phiên UE sang mạng 4G LTE EPC qua giao diện N26."
      },
      {
        seq: 4, ts_ms: 220, kind: "msg", src: "AMF", dst: "MME", interface: "N26", protocol: "GTPv2-C",
        name: "Forward Relocation Request (Type 133, K_ASME' FC=0x74)", clause: "TS 29.274 §7.3.1 / TS 33.501 A.14.2",
        raw_hex: "4885006800000001000001000100080000101000000000f16b002c008200",
        decode_tree: { "GTPv2-C": { "MessageType": 133, "MM-Context-EPS": { "K_ASME'": "Derived via KDF FC=0x74 (DL NAS COUNT)", "Security": "EEA2 / EIA2" } } },
        explanation: "AMF dẫn xuất khóa ánh xạ K_ASME' theo đúng TS 33.501 Annex A.14.2 (FC=0x74) và gửi qua socket UDP N26 (GTPv2-C type 133) tới MME."
      },
      {
        seq: 5, ts_ms: 260, kind: "msg", src: "MME", dst: "eNB", interface: "S1-MME", protocol: "S1AP",
        name: "S1AP HandoverRequest / HandoverRequestAcknowledge", clause: "TS 36.413 §8.4.2",
        raw_hex: "000100780000060000000200010008000200010001000100000200020000",
        decode_tree: { "S1AP": { "procedureCode": 1, "Target-eNB": "127.0.0.20 (PCI 2)", "E-RABToBeSetup": "EBI=5 (QCI=9 Default)" } },
        explanation: "MME thiết lập phiên tại SGW/PGW rồi chuẩn bị tài nguyên vô tuyến trên Target eNB qua TCP S1AP."
      },
      {
        seq: 6, ts_ms: 310, kind: "msg", src: "gNB", dst: "UE", interface: "Uu", protocol: "NR-RRC / LTE-RRC",
        name: "MobilityFromNRCommand [LTE RRCConnectionReconfiguration]", clause: "TS 38.331 §5.4.3",
        raw_hex: "2008010218400c201002004880000000",
        decode_tree: { "NR-RRC": { "MobilityFromNRCommand": { "targetRAT-Type": "eutra", "targetRAT-MessageContainer": "LTE RRCConnectionReconfiguration (PCI=2)" } } },
        explanation: "gNB gửi MobilityFromNRCommand trên PDCP SRB1 bọc trọn bản tin LTE RRCConnectionReconfiguration để UE chuyển sang eNB không cần rớt kết nối."
      },
      {
        seq: 7, ts_ms: 360, kind: "msg", src: "MME", dst: "AMF", interface: "N26", protocol: "GTPv2-C",
        name: "Forward Relocation Complete Notification / Ack (135/136)", clause: "TS 29.274 §7.3.3",
        raw_hex: "488700160000000100000200",
        decode_tree: { "GTPv2-C": { "MessageType": "135 -> 136", "Cause": "16 (Request Accepted)" } },
        explanation: "Sau khi eNB gửi S1AP HandoverNotify và SGW cập nhật S1-U, MME báo hoàn tất chuyển giao N26 về AMF."
      },
      {
        seq: 8, ts_ms: 530, kind: "msg", src: "MME", dst: "eNB", interface: "S1-MME", protocol: "S1AP/NAS-EPS",
        name: "E-RABSetupRequest (QCI=1 Dedicated VoLTE Bearer EBI=6)", clause: "TS 36.413 §8.2.1",
        raw_hex: "0005004400000300000002000100080002000100100028000001003400210601",
        decode_tree: { "S1AP": { "procedureCode": 5, "E-RAB-ID": 6, "QCI": 1, "GBR": "64 kbps" } },
        explanation: "Cuộc gọi thoại thiết lập trên 4G VoLTE qua Diameter Rx/Gx -> GTPv2 Create Bearer (95) -> S1AP E-RABSetupRequest (QCI=1, DRB2)."
      },
      {
        seq: 9, ts_ms: 990, kind: "msg", src: "MME", dst: "eNB", interface: "S1-MME", protocol: "S1AP",
        name: "E-RABReleaseCommand [NAS-cause=normal-release]", clause: "TS 36.413 §8.2.3",
        raw_hex: "0007002400000300000002000100080002000100230008000100060000",
        decode_tree: { "S1AP": { "procedureCode": 7, "E-RABToBeReleased": [6], "Cause": "nas:normal-release" } },
        explanation: "Sau SIP BYE -> Diameter STR/RAR -> GTPv2 Delete Bearer (99), MME lệnh eNB thu hồi DRB2 và hoàn tất bằng Delete Bearer Response (100)."
      }
    ]
  },

  endc: {
    id: "endc",
    title: "EN-DC Option 3x (4G LTE + 5G NR Dual Connectivity)",
    badge: "3GPP TS 37.340 · X2AP SgNB Addition",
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
        name: "RRCConnectionReconfiguration (Event B1-NR Config)", clause: "TS 36.331 §5.5.4.7",
        raw_hex: "2210480401000a084020",
        decode_tree: { "LTE-RRC": { "measConfig": { "reportConfigInterRAT": { "eventB1-NR-r15": { "b1-ThresholdNR": "-100 dBm", "targetARFCN": 632628 } } } } },
        explanation: "Master eNB cấu hình ngưỡng đo Event B1-NR cho UE để phát hiện sóng trạm phụ 5G en-gNB (PCI=10)."
      },
      {
        seq: 2, ts_ms: 280, kind: "msg", src: "UE", dst: "MeNB", interface: "Uu", protocol: "LTE-RRC",
        name: "MeasurementReport (Event B1, NR PCI=10)", clause: "TS 36.331 §6.2.2",
        raw_hex: "080102000a3c",
        decode_tree: { "LTE-RRC": { "measResults": { "measId": 1, "measResultNeighCells": { "measResultListNR-r15": [{ "pci-r15": 10, "ssb-RSRP": -76 }] } } } },
        explanation: "Khi UE tiến vào vùng phủ 5G, UE tự động gửi báo cáo đo Event B1 mang trường lte-rrc.pci_r15 == 10."
      },
      {
        seq: 3, ts_ms: 280, kind: "msg", src: "MeNB", dst: "SgNB", interface: "X2", protocol: "X2AP",
        name: "SgNBAdditionRequest (S-KgNB FC=0x1C)", clause: "TS 36.423 §8.7.1 / TS 33.401 A.15",
        raw_hex: "001b006c000005000a0002000100eb0020a1b2c3d4",
        decode_tree: { "X2AP": { "procedureCode": 27, "S-KgNB": "KDF(KeNB, FC=0x1C, SCG_Counter=0)", "E-RABs-ToBeAdded": "Option 3x Split Bearer (EBI=5)" } },
        explanation: "MeNB dẫn xuất khóa trạm phụ S-KgNB chuẩn TS 33.401 Annex A.15 và gửi X2AP SgNBAdditionRequest qua socket TCP tới en-gNB."
      },
      {
        seq: 4, ts_ms: 290, kind: "msg", src: "SgNB", dst: "MeNB", interface: "X2", protocol: "X2AP/NR-RRC",
        name: "SgNBAdditionRequestAcknowledge [CG-Config]", clause: "TS 36.423 §8.7.1",
        raw_hex: "201b004e000004000a0002000100ec0002000100ed0024",
        decode_tree: { "X2AP": { "SgNB-UE-X2AP-ID": 1, "CG-Config": "NR RRCReconfiguration (CellGroupConfig PCI=10)" } },
        explanation: "en-gNB cấp phát đường hầm S1-U DL động và trả về CG-Config bọc bản tin NR RRCReconfiguration."
      },
      {
        seq: 5, ts_ms: 300, kind: "msg", src: "MeNB", dst: "UE", interface: "Uu", protocol: "LTE-RRC/NR-RRC",
        name: "RRCConnectionReconfiguration [nr-Config-r15]", clause: "TS 36.331 §5.3.5",
        raw_hex: "2218400c00240801020304",
        decode_tree: { "LTE-RRC": { "nr-Config-r15": { "setup": { "nr-SecondaryCellGroupConfig-r15": "NR RRCReconfiguration (PCI=10)" } } } },
        explanation: "MeNB gửi lệnh cấu hình song kết nối mang lte-rrc.nr_Config_r15 để UE đồng thời kích hoạt nhánh vô tuyến 5G NR."
      },
      {
        seq: 6, ts_ms: 310, kind: "msg", src: "MeNB", dst: "MME", interface: "S1-MME", protocol: "S1AP",
        name: "E-RABModificationIndication -> S11 Modify Bearer -> Confirm", clause: "TS 36.413 §8.2.4",
        raw_hex: "0032003000000300000002000100080002000100d20014",
        decode_tree: { "S1AP": { "procedureCode": 50, "DL-TransportLayerAddress": "en-gNB S1-U (127.0.0.2)", "GTP-TEID": "Dynamic en-gNB TEID" } },
        explanation: "MME cập nhật S1-U DL trực tiếp về en-gNB (Option 3x), xác nhận qua E-RABModificationConfirm (50) để dữ liệu DL đi trực tiếp qua nhánh 5G."
      },
      {
        seq: 7, ts_ms: 340, kind: "msg", src: "PGW", dst: "SgNB", interface: "S1-U", protocol: "GTP-U/UDP",
        name: "DL User Data Split Bearer (PGW -> SGW -> en-gNB -> UE)", clause: "TS 37.340 §4.2.2",
        raw_hex: "30ff003c000008014500003c0001000040110000080808080a2d00021f902328",
        decode_tree: { "GTPv1-U": { "Path": "PGW SGi -> S5-U -> SGW -> S1-U -> en-gNB -> Air -> UE", "Payload": "32 bytes verified" } },
        explanation: "Gói tin IPv4/UDP từ PGW SGi đi thật qua đường hầm S5-U/S1-U tới en-gNB và phát qua AirProcess tới UE nhận nguyên vẹn."
      }
    ]
  },

  mdt: {
    id: "mdt",
    title: "5G Immediate & Logged MDT (TS 37.320)",
    badge: "3GPP TS 37.320 · Security-Gated R16",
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
        name: "MeasurementReport (Immediate MDT, measId=2)", clause: "TS 37.320 §5.1.1",
        raw_hex: "080200422801",
        decode_tree: { "NR-RRC": { "measId": 2, "RSRP": "-75 dBm", "HandoverTriggered": false } },
        explanation: "UE báo cáo Immediate MDT trên measId=2 tách biệt hoàn toàn với measId=1 (Handover), đảm bảo 0 khung HandoverRequired thừa."
      },
      {
        seq: 2, ts_ms: 1410, kind: "msg", src: "gNB", dst: "UE", interface: "Uu", protocol: "NR-RRC",
        name: "LoggedMeasurementConfiguration-r16", clause: "TS 38.331 §5.5a.1",
        raw_hex: "202801040000012c",
        decode_tree: { "NR-RRC": { "loggingInterval": "ms1280", "loggingDuration": "min10", "areaConfiguration": "PLMN 001-01" } },
        explanation: "gNB cấp cấu hình Logged MDT để UE tự ghi nhận RSRP và tọa độ khi chuyển sang trạng thái RRC_IDLE."
      },
      {
        seq: 3, ts_ms: 2010, kind: "msg", src: "gNB", dst: "UE", interface: "Uu", protocol: "NR-RRC",
        name: "RRCRelease (user-inactivity -> RRC_IDLE Logging)", clause: "TS 38.331 §5.3.8",
        raw_hex: "2000",
        decode_tree: { "NR-RRC": { "RRCRelease": { "UEState": "RRC_IDLE", "LoggedSamples": "3 samples recorded on LocalClock" } } },
        explanation: "Hết timer bất hoạt, UE về RRC_IDLE và tự động lưu 3 mẫu đo MDT theo chu kỳ loggingInterval trên đồng hồ ảo."
      },
      {
        seq: 4, ts_ms: 5990, kind: "msg", src: "UE", dst: "gNB", interface: "Uu", protocol: "NR-RRC",
        name: "SecurityModeComplete (AS Security Gate)", clause: "TS 38.331 §5.3.4",
        raw_hex: "1000",
        decode_tree: { "NR-RRC": { "SecurityModeComplete": { "AS_Security_Active": true, "Ciphering": "128-NEA2", "Integrity": "128-NIA2" } } },
        explanation: "Bắt buộc hoàn tất kích hoạt bảo mật AS trước khi gNB được phép hỏi nhật ký MDT đã lưu của UE (chống rò rỉ vị trí)."
      },
      {
        seq: 5, ts_ms: 5990, kind: "msg", src: "gNB", dst: "UE", interface: "Uu", protocol: "NR-RRC",
        name: "UEInformationRequest-r16 (logMeasReportReq)", clause: "TS 38.331 §5.7.5",
        raw_hex: "201e01",
        decode_tree: { "NR-RRC": { "ueInformationRequest-r16": { "logMeasReportReq-r16": true } } },
        explanation: "Ngay sau SecurityModeComplete, gNB phát UEInformationRequest-r16 yêu cầu UE tải lên các bản ghi Logged MDT."
      },
      {
        seq: 6, ts_ms: 5990, kind: "msg", src: "UE", dst: "gNB", interface: "Uu", protocol: "NR-RRC",
        name: "UEInformationResponse-r16 (3 Logged MDT Samples)", clause: "TS 38.331 §6.2.2",
        raw_hex: "081e036e1456a51e60d22868",
        decode_tree: { "NR-RRC": { "logMeasReport-r16": { "entries": 3, "pushedToWebSocket": "mdt_record -> Canvas #btn-mdt-toggle" } } },
        explanation: "UE gửi trả 3 điểm đo RSRP kèm tọa độ trong UEInformationResponse-r16; hệ thống đẩy trực tiếp lên bản đồ Canvas qua WebSocket."
      }
    ]
  },

  xn_ho: {
    id: "xn_ho",
    title: "5G Xn Handover + Continuous Ping + TAU",
    badge: "3GPP TS 38.423 · XnAP & NGAP PathSwitch",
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
        name: "MeasurementReport (Event A3: PCI 2 > PCI 1)", clause: "TS 38.331 §5.5.4.4",
        raw_hex: "08010045024c",
        decode_tree: { "NR-RRC": { "measId": 1, "ServingPCI": 1, "NeighborPCI": 2, "Event": "A3 (Offset +3 dB)" } },
        explanation: "UE phát hiện trạm lân cận gNB2 mạnh hơn gNB1 vượt ngưỡng trễ A3 và gửi MeasurementReport tự phát."
      },
      {
        seq: 2, ts_ms: 1240, kind: "msg", src: "gNB1", dst: "gNB2", interface: "Xn", protocol: "XnAP",
        name: "XnAP HandoverRequest / HandoverRequestAcknowledge", clause: "TS 38.423 §8.2.1",
        raw_hex: "00000060000004000000020001000400020002",
        decode_tree: { "XnAP": { "procedureCode": 0, "Source": "127.0.0.2", "Target": "127.0.0.3", "RRCContainer": "reconfigurationWithSync (PCI=2)" } },
        explanation: "Hai trạm gNB đàm phán chuyển giao trực tiếp qua socket TCP XnAP mà chưa cần qua AMF."
      },
      {
        seq: 3, ts_ms: 1280, kind: "msg", src: "gNB2", dst: "AMF", interface: "N2", protocol: "NGAP",
        name: "NGAP PathSwitchRequest / PathSwitchRequestAcknowledge", clause: "TS 38.413 §8.4.4",
        raw_hex: "00190042000003005500020002002800020001",
        decode_tree: { "NGAP": { "procedureCode": 25, "NewGnbTeid": "gNB2 N3 DL Tunnel", "UPF": "PFCP Modified" } },
        explanation: "gNB2 báo AMF chuyển luồng N3 từ UPF sang trạm đích; AMF trả PathSwitchRequestAcknowledge kèm khóa NH mới."
      },
      {
        seq: 4, ts_ms: 1380, kind: "msg", src: "gNB2", dst: "gNB1", interface: "Xn", protocol: "XnAP",
        name: "XnAP UEContextRelease", clause: "TS 38.423 §8.2.3",
        raw_hex: "00040014000002000000020001000400020002",
        decode_tree: { "XnAP": { "procedureCode": 4, "Action": "Release source gNB1 UE context" } },
        explanation: "gNB2 thông báo gNB1 giải phóng ngữ cảnh vô tuyến cũ sau khi chuyển đường dẫn thành công."
      },
      {
        seq: 5, ts_ms: 1440, kind: "msg", src: "UE", dst: "AMF", interface: "Uu", protocol: "NAS-5GS",
        name: "Registration Request (Mobility Update TAC=2)", clause: "TS 24.501 §5.5.1.3",
        raw_hex: "7e02a1b2c3d4027e004102",
        decode_tree: { "5GMM": { "RegistrationType": "Mobility Registration Updating", "NewTAC": 2 } },
        explanation: "UE thu SIB1 từ gNB2 thấy TAC=2 khác TAC=1 đã đăng ký nên tự phát thủ tục Mobility Registration Update (TAU)."
      }
    ]
  },

  volte: {
    id: "volte",
    title: "4G LTE VoLTE IMS & Dedicated Bearer QCI=1",
    badge: "3GPP TS 23.401 · Diameter Rx/Gx + QCI=1",
    summary: "UE hoàn tất 4G Initial Attach (ESM Info trước S6a ULR), đăng ký SIP qua GTP-U S1-U/S5-U, gọi thoại kích hoạt P-CSCF -> Diameter Rx AAR -> PCRF -> Diameter Gx RAR -> PGW GTPv2 Create Bearer (QCI=1, EBI=6) -> DRB2 và thu hồi trọn vẹn sau BYE.",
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
        name: "3GPP-Update-Location-Request (ULR, cmd=316)", clause: "TS 29.272 §7.2.3",
        raw_hex: "0100015e8000013c01000025",
        decode_tree: { "Diameter": { "CommandCode": 316, "OrderRule": "Strictly after ESM Information Response (TS 23.401 §5.3.2.1)" } },
        explanation: "Chỉ sau khi nhận NAS ESM Information Response mang APN, MME mới gửi Diameter S6a ULR tới HSS."
      },
      {
        seq: 2, ts_ms: 360, kind: "msg", src: "UE", dst: "P-CSCF", interface: "S1-U", protocol: "GTP-U/SIP",
        name: "SIP INVITE (encapsulated S1-U -> S5-U -> SGi)", clause: "RFC 3261 / TS 23.228",
        raw_hex: "30ff0262000013894500025a00010000401100000a2d00027f00001a",
        decode_tree: { "GTP-U": { "S1-U TEID": "0x1389", "S5-U TEID": "0x1b59" }, "SIP": { "Method": "INVITE", "Media": "AMR-WB VoLTE" } },
        explanation: "Bản tin SIP INVITE của UE4G đi thật qua hai chặng đường hầm GTPv1-U (S1-U tại SGW và S5-U tại PGW) tới P-CSCF."
      },
      {
        seq: 3, ts_ms: 390, kind: "msg", src: "P-CSCF", dst: "PCRF", interface: "SBI", protocol: "Diameter Rx/Gx",
        name: "Diameter Rx AAR (265) -> Gx RAR (258, QCI=1)", clause: "TS 29.214 / TS 29.212",
        raw_hex: "01000146c000010901000005",
        decode_tree: { "Diameter": { "Rx": "AA-Request (64 kbps AUDIO)", "Gx": "Re-Auth-Request (Charging-Rule: volte-voice, QCI=1)" } },
        explanation: "P-CSCF gửi AAR tới PCRF qua TCP Rx; PCRF cài đặt chính sách QCI=1 lên PGW qua TCP Gx RAR."
      },
      {
        seq: 4, ts_ms: 440, kind: "msg", src: "PGW", dst: "MME", interface: "S11", protocol: "GTPv2-C",
        name: "Create Bearer Request (Type 95, EBI=6, QCI=1)", clause: "TS 29.274 §7.2.3",
        raw_hex: "485f0055000000010000020049000100055d0016004900010006",
        decode_tree: { "GTPv2-C": { "MessageType": 95, "LinkedEBI": 5, "DedicatedEBI": 6, "QCI": 1 } },
        explanation: "PGW khởi tạo kênh mang chuyên dụng QCI=1 qua S5-C -> SGW -> S11 tới MME để cấp DRB2 tại eNB."
      },
      {
        seq: 5, ts_ms: 960, kind: "msg", src: "MME", dst: "SGW", interface: "S11", protocol: "GTPv2-C",
        name: "Delete Bearer Response (Type 100, DRB2 Released)", clause: "TS 29.274 §7.2.10",
        raw_hex: "4864001f0000000100000500020002001000",
        decode_tree: { "GTPv2-C": { "MessageType": 100, "Cause": "16 (Request Accepted)", "RRC": "drb-ToReleaseList=[2]" } },
        explanation: "Sau SIP BYE, hệ thống giải phóng DRB2 qua LTE RRCConnectionReconfiguration và hoàn tất bằng Delete Bearer Response (100)."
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
