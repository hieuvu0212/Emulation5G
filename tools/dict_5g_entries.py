# tools/dict_5g_entries.py
# 5G SA Message dictionary entries: STT 1 to 154

ENTRIES_5G = {
    1: {
        "giai_thich": "Tín hiệu đồng bộ sơ cấp PSS phát định kỳ từ gNB giúp UE đồng bộ thời gian và tần số ở mức ký hiệu OFDM, đồng thời xác định chỉ số N_ID_2 (0..2) của ô mạng.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Chuỗi m-sequence độ dài 127 ánh xạ trên 127 sóng mang con trung tâm của SSB.", "ts": "", "can_kiem": True}
        ]
    },
    2: {
        "giai_thich": "Tín hiệu đồng bộ thứ cấp SSS phát cùng khối SSB để xác định chỉ số nhóm ô mạng N_ID_1 (0..335), kết hợp với PSS suy ra định danh vật lý ô mạng PCI = 3*N_ID_1 + N_ID_2.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Chuỗi Gold sequence độ dài 127 kết hợp với PSS để tính toán PCI của cell.", "ts": "", "can_kiem": True}
        ]
    },
    3: {
        "giai_thich": "Kênh quảng bá vật lý PBCH truyền payload MIB cùng tín hiệu DMRS hỗ trợ giải điều chế, cung cấp thông tin định thời khung hệ thống và cấu hình nhận SIB1.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Payload PBCH 32 bit gồm 24 bit MIB từ tầng RRC và 8 bit định thời lớp vật lý.", "ts": "", "can_kiem": True}
        ]
    },
    4: {
        "giai_thich": "Khối thông tin chủ MIB phát quảng bá liên tục trên PBCH qua kênh logic BCCH-BCH; cung cấp 6 bit MSB của SFN, cấu hình lưới sóng mang con chung và thông số lập lịch PDCCH cho SIB1.",
        "ies": [
            {"ten": "systemFrameNumber", "giai_thich": "6 bit có trọng số cao nhất (MSB) của số khung hệ thống SFN (0..1023).", "ts": "TS 38.331 §6.2.2"},
            {"ten": "subCarrierSpacingCommon", "giai_thich": "Khoảng cách sóng mang con chung (15/30 kHz cho FR1, 60/120 kHz cho FR2).", "ts": "TS 38.331 §6.2.2"},
            {"ten": "ssb-SubcarrierOffset", "giai_thich": "Độ lệch tần số sóng mang con k_SSB giữa SSB và lưới tài nguyên chung.", "ts": "TS 38.331 §6.2.2"},
            {"ten": "dmrs-TypeA-Position", "giai_thich": "Vị trí ký hiệu OFDM đầu tiên cho DMRS loại A trong khe (pos2 hoặc pos3).", "ts": "TS 38.331 §6.2.2"},
            {"ten": "pdcch-ConfigSIB1", "giai_thich": "Chỉ số bảng xác định không gian tìm kiếm SearchSpace#0 và CORESET#0 để giải mã SIB1.", "ts": "TS 38.331 §6.2.2"},
            {"ten": "cellBarred", "giai_thich": "Chỉ thị ô mạng có bị cấm truy cập hay cho phép UE kết nối.", "ts": "TS 38.331 §6.2.2"},
            {"ten": "intraFreqReselection", "giai_thich": "Kiểm soát việc chọn lại ô mạng cùng tần số khi ô hiện tại bị cấm.", "ts": "TS 38.331 §6.2.2"}
        ]
    },
    5: {
        "giai_thich": "Khối thông tin hệ thống SIB1 phát định kỳ trên DL-SCH chở qua BCCH-DL-SCH; chứa thông tin bắt buộc để UE đánh giá điều kiện chọn ô mạng (cellSelectionInfo), định danh PLMN và lập lịch các SIB khác.",
        "ies": [
            {"ten": "cellSelectionInfo", "giai_thich": "Mức ngưỡng tối thiểu RSRP/RSRQ (q-RxLevMin, q-QualMin) để UE được cắm trại trên ô.", "ts": "TS 38.331 §6.3.2"},
            {"ten": "cellAccessRelatedInfo", "giai_thich": "Danh sách các PLMN ID, tracking area code (TAC) và Cell Identity của ô mạng.", "ts": "TS 38.331 §6.3.2"}
        ]
    },
    6: {
        "giai_thich": "SIB2 chứa thông tin cấu hình chọn lại ô mạng chung cho mọi UE trong ô, bao gồm ngưỡng phục vụ q-Hyst, chu kỳ đo kiểm và cấu hình tần số phục vụ NR.",
        "ies": [
            {"ten": "cellReselectionInfoCommon", "giai_thich": "Các tham số chọn lại ô mạng chung như q-Hyst và cơ chế kiểm soát tốc độ di chuyển.", "ts": "TS 38.331 §6.3.1"},
            {"ten": "cellReselectionServingFreqInfo", "giai_thich": "Độ ưu tiên tần số phục vụ cellReselectionPriority và ngưỡng s-NonIntraSearchP/Q.", "ts": "TS 38.331 §6.3.1"},
            {"ten": "intraFreqCellReselectionInfo", "giai_thich": "Thông số chọn lại ô cùng tần số như q-RxLevMin, s-IntraSearchP và t-ReselectionNR.", "ts": "TS 38.331 §6.3.1"}
        ]
    },
    7: {
        "giai_thich": "SIB3 cung cấp danh sách ô mạng lân cận cùng tần số phục vụ intraFreqNeighCellList kèm các độ lệch chất lượng (q-OffsetCell) và danh sách ô bị cấm chọn lại.",
        "ies": [
            {"ten": "intraFreqNeighCellList", "giai_thich": "Danh sách ô lân cận cùng tần số và độ lệch chất lượng công suất thu.", "ts": "TS 38.331 §6.3.1"}
        ]
    },
    8: {
        "giai_thich": "SIB4 cung cấp danh sách các tần số sóng mang NR khác tần số phục vụ interFreqCarrierFreqList, cấu hình đo kiểm và độ ưu tiên phục vụ thủ tục chọn lại ô khác tần.",
        "ies": [
            {"ten": "interFreqCarrierFreqList", "giai_thich": "Danh sách tần số NR khác tần kèm độ ưu tiên reselectionPriority và ngưỡng tìm kiếm.", "ts": "TS 38.331 §6.3.1"}
        ]
    },
    9: {
        "giai_thich": "SIB5 cung cấp danh sách tần số sóng mang E-UTRA (4G LTE) phục vụ cho thủ tục chọn lại ô mạng khác hệ thống (inter-RAT cell reselection) khi sóng 5G suy hao.",
        "ies": [
            {"ten": "carrierFreqListEUTRA", "giai_thich": "Danh sách tần số LTE E-UTRA kèm băng thông và ngưỡng chọn lại ô inter-RAT.", "ts": "TS 38.331 §6.3.1"}
        ]
    },
    10: {
        "giai_thich": "Bản tin RRCSystemInfoRequest gửi từ UE lên gNB qua UL-CCCH (SRB0) để yêu cầu phát theo yêu cầu (on-demand) các khối SIB ngoài SIB1 mà mạng không quảng bá liên tục.",
        "ies": [
            {"ten": "requested-SI-List", "giai_thich": "Danh sách bitmask chỉ thị các SIB cụ thể mà UE đang yêu cầu gNB phát quảng bá.", "ts": "TS 38.331 §6.2.2"}
        ]
    },
    11: {
        "giai_thich": "Sự kiện toán học tính toán Tiêu chuẩn S (S-Criterion) tại UE theo TS 38.304: Srxlev > 0 và Squal > 0, quyết định xem một ô mạng có thỏa mãn điều kiện cắm trại (suitable cell) hay không.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Các tham số tính toán gồm Qrxlevmeas, Qrxlevmin, Pcompensation, Qqualmeas, Qqualmin.", "ts": "", "can_kiem": True}
        ]
    },
    12: {
        "giai_thich": "Sự kiện toán học đánh giá Tiêu chuẩn R (R-Criterion) theo TS 38.304 để xếp hạng chất lượng ô phục vụ (Rs) và các ô lân cận (Rn), phục vụ quyết định chọn lại ô mạng tốt hơn.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Các tham số xếp hạng gồm Qmeas,s, Qmeas,n, Qhyst, Qoffset và timer Treselection.", "ts": "", "can_kiem": True}
        ]
    },
    13: {
        "giai_thich": "Msg1 PRACH Preamble là xung tín hiệu Zadoff-Chu phát trên tài nguyên PRACH ngẫu nhiên; không mang dữ liệu L2/L3 mà dùng để gNB ước lượng khoảng cách và độ dịch thời gian (Timing Advance).",
        "ies": [
            {"ten": "parameters", "giai_thich": "Chỉ số preamble index (0..63) và chỉ số khe thời gian vô tuyến slot truyền phát.", "ts": "", "can_kiem": True}
        ]
    },
    14: {
        "giai_thich": "Bản tin Msg2 MAC RAR phát từ gNB trên DL-SCH (quản lý bởi RA-RNTI trên PDCCH); mang thông số bù thời gian Timing Advance, giấy phép đường lên UL Grant và định danh tạm TC-RNTI cho UE.",
        "ies": [
            {"ten": "RAPID", "giai_thich": "Chỉ số định danh preamble nhận diện chính xác Msg1 mà UE đã phát.", "ts": "TS 38.321 §6.1.5"},
            {"ten": "Timing Advance Command", "giai_thich": "Lệnh điều chỉnh đồng bộ thời gian đường lên 12 bit.", "ts": "TS 38.321 §6.1.5"},
            {"ten": "UL Grant", "giai_thich": "Giấy phép tài nguyên vô tuyến 27 bit cấp cho UE truyền bản tin Msg3 trên PUSCH.", "ts": "TS 38.321 §6.1.5"},
            {"ten": "Temporary C-RNTI", "giai_thich": "Định danh tạm thời gán cho UE trong quá trình giải quyết tranh chấp ngẫu nhiên.", "ts": "TS 38.321 §6.1.5"}
        ]
    },
    15: {
        "giai_thich": "Bản tin Msg3 RRCSetupRequest gửi từ UE trên SRB0 qua UL-CCCH xin thiết lập kết nối RRC; mang định danh tạm thời ngẫu nhiên của UE và nguyên nhân thiết lập kết nối (establishmentCause).",
        "ies": [
            {"ten": "ue-Identity", "giai_thich": "Định danh ngẫu nhiên 39 bit của UE hoặc 5G-S-TMSI nếu đã đăng ký mạng.", "ts": "TS 38.331 §6.2.2"},
            {"ten": "establishmentCause", "giai_thich": "Lý do khởi tạo kết nối (mo-Signalling, mo-Data, emergency...).", "ts": "TS 38.331 §6.2.2"}
        ]
    },
    16: {
        "giai_thich": "Bản tin Msg4 RRCSetup phát từ gNB qua DL-CCCH (SRB0) để cấp cấu hình tài nguyên SRB1, cấu hình masterCellGroup và các tham số điều khiển mức vô tuyến cho UE chuyển sang trạng thái RRC_CONNECTED.",
        "ies": [
            {"ten": "radioBearerConfig", "giai_thich": "Cấu hình kênh mang vô tuyến SRB1 bao gồm cấu hình tầng PDCP và RLC.", "ts": "TS 38.331 §6.3.2"},
            {"ten": "masterCellGroup", "giai_thich": "Cấu hình nhóm cell chính bao gồm RLC-BearerConfig, MAC-CellGroupConfig và SpCellConfig.", "ts": "TS 38.331 §6.3.4"}
        ]
    },
    17: {
        "giai_thich": "Phần tử điều khiển Contention Resolution Identity MAC CE mang 48 bit của Msg3 giúp UE xác nhận chiến thắng trong thủ tục tranh chấp ngẫu nhiên và nâng cấp TC-RNTI thành C-RNTI chính thức.",
        "ies": [
            {"ten": "UE Contention Resolution Identity", "giai_thich": "Chuỗi 48 bit sao chép chính xác từ CCCH SDU trong Msg3 của UE chiến thắng.", "ts": "TS 38.321 §6.1.3.4"}
        ]
    },
    18: {
        "giai_thich": "Bản tin RRCSetupComplete do UE gửi lên gNB trên SRB1 qua DL-DCCH để hoàn tất bắt tay RRC; chở theo bản tin khởi tạo tầng NAS (Registration Request) và định danh mạng PLMN đã chọn.",
        "ies": [
            {"ten": "selectedPLMN-Identity", "giai_thich": "Chỉ số trỏ tới PLMN mà UE đã lựa chọn từ danh sách trong SIB1.", "ts": "TS 38.331 §6.2.2"},
            {"ten": "dedicatedNAS-Message", "giai_thich": "Gói tin NAS đầu tiên (Registration Request) đóng gói dưới dạng OCTET STRING.", "ts": "TS 38.331 §6.2.2"}
        ]
    },
    19: {
        "giai_thich": "Bản tin RRCReject do gNB phát qua DL-CCCH từ chối yêu cầu kết nối của UE khi cell bị quá tải; chỉ định thời gian chờ waitTime (1..16 giây) mà UE không được phép gửi lại RRCSetupRequest.",
        "ies": [
            {"ten": "waitTime", "giai_thich": "Thời gian chờ tối thiểu bằng giây trước khi UE được phép thử kết nối lại.", "ts": "TS 38.331 §6.2.2"}
        ]
    },
    20: {
        "giai_thich": "Bản tin NGSetupRequest do gNB gửi tới AMF qua giao diện N2 (SCTP PPID 60) để thiết lập mối quan hệ ứng dụng NG-C; khai báo danh sách Tracking Area (Supported TA List) và định danh trạm.",
        "ies": [
            {"ten": "Global RAN Node ID", "giai_thich": "Định danh toàn cầu duy nhất của trạm gNB gồm PLMN ID và gNB ID.", "ts": "TS 38.413 §9.3.1.5"},
            {"ten": "Supported TA List", "giai_thich": "Danh sách các vùng theo dõi Tracking Area và các phân đoạn mạng S-NSSAI hỗ trợ.", "ts": "TS 38.413 §9.3.3.7"},
            {"ten": "Default Paging DRX", "giai_thich": "Chu kỳ nhận tin nhắn tìm gọi mặc định của trạm gốc.", "ts": "TS 38.413 §9.3.1.17"}
        ]
    },
    21: {
        "giai_thich": "Bản tin NGSetupResponse do AMF gửi trả lời gNB chấp thuận thiết lập kết nối NG-C; mang tên AMF, danh sách PLMN phục vụ và dung lượng tương đối của AMF trong pool.",
        "ies": [
            {"ten": "AMF Name", "giai_thich": "Tên định danh dạng chuỗi ký tự của AMF trong mạng lõi 5GC.", "ts": "TS 38.413 §9.3.1.34"},
            {"ten": "Served GUAMI List", "giai_thich": "Danh sách các định danh toàn cầu duy nhất của AMF (GUAMI) mà node này phục vụ.", "ts": "TS 38.413 §9.3.2.3"},
            {"ten": "Relative AMF Capacity", "giai_thich": "Hệ số năng lực xử lý tương đối của AMF phục vụ cân bằng tải trong AMF Set.", "ts": "TS 38.413 §9.3.1.35"}
        ]
    },
    22: {
        "giai_thich": "Bản tin 5GS Registration Request do UE gửi lên AMF để bắt đầu thủ tục đăng ký mạng 5GS; mang định danh thuê bao (SUCI hoặc 5G-GUTI), năng lực bảo mật và loại đăng ký khởi tạo.",
        "ies": [
            {"ten": "5GS registration type", "giai_thich": "Loại thủ tục đăng ký: khởi tạo (initial), di động (mobility), hoặc định kỳ (periodic).", "ts": "TS 24.501 §9.11.3.7"},
            {"ten": "ngKSI", "giai_thich": "Chỉ số định danh tập khóa bảo mật NAS hiện tại của UE hoặc no-key.", "ts": "TS 24.501 §9.11.3.32"},
            {"ten": "5GS mobile identity", "giai_thich": "Định danh di động của UE gồm SUCI (được che dấu) hoặc 5G-GUTI đã cấp.", "ts": "TS 24.501 §9.11.3.4"},
            {"ten": "UE security capability", "giai_thich": "Danh sách các thuật toán mã hóa (NEA) và toàn vẹn (NIA) mà UE hỗ trợ.", "ts": "TS 24.501 §9.11.3.54"}
        ]
    },
    23: {
        "giai_thich": "Bản tin NGAP InitialUEMessage do gNB gửi lên AMF qua giao diện N2 khi nhận bản tin NAS đầu tiên từ UE; gán định danh RAN UE NGAP ID và chuyển tiếp nguyên vẹn Registration Request trong trường NAS-PDU.",
        "ies": [
            {"ten": "RAN UE NGAP ID", "giai_thich": "Định danh ngữ cảnh kết nối UE duy nhất do trạm gNB phân bổ trên giao diện N2.", "ts": "TS 38.413 §9.3.3.2"},
            {"ten": "NAS-PDU", "giai_thich": "Gói tin tầng NAS nhận từ UE được gNB đóng gói chuyển tiếp nguyên vẹn tới AMF.", "ts": "TS 38.413 §9.3.3.4"},
            {"ten": "User Location Information", "giai_thich": "Thông tin vị trí địa lý của UE gồm Cell ID (NR CGI) và Tracking Area (TAI).", "ts": "TS 38.413 §9.3.2.1"},
            {"ten": "RRC Establishment Cause", "giai_thich": "Lý do thiết lập kết nối mức RRC được sao chép từ Msg3.", "ts": "TS 38.413 §9.3.1.22"}
        ]
    },
    24: {
        "giai_thich": "Bản tin 5GS Identity Request do AMF gửi tới UE để yêu cầu UE gửi lại định danh (như SUCI/IMSI hoặc IMEI/IMEISV) khi AMF không nhận diện được định danh tạm thời 5G-GUTI trước đó.",
        "ies": [
            {"ten": "5GS identity type", "giai_thich": "Loại định danh yêu cầu cung cấp gồm SUCI, 5G-GUTI, IMEI, IMEISV hoặc 5G-S-TMSI.", "ts": "TS 24.501 §9.11.3.3"}
        ]
    },
    25: {
        "giai_thich": "Bản tin 5GS Identity Response do UE gửi trả lời AMF chứa định danh được yêu cầu; thường là SUCI được mã hóa bằng thuật toán ECIES bảo vệ danh tính thuê bao trên đường truyền vô tuyến.",
        "ies": [
            {"ten": "5GS mobile identity", "giai_thich": "Giá trị định danh cụ thể của thuê bao thỏa mãn yêu cầu của Identity Request.", "ts": "TS 24.501 §9.11.3.4"}
        ]
    },
    26: {
        "giai_thich": "Bản tin HTTP POST Nausf_UEAuthentication_Authenticate Request do AMF gửi tới AUSF qua giao diện SBI Nausf; truyền SUCI và tên mạng phục vụ Serving Network Name để bắt đầu xác thực 5G-AKA.",
        "ies": [
            {"ten": "supiOrSuci", "giai_thich": "Chuỗi định danh SUCI hoặc SUPI của thuê bao cần xác thực.", "ts": "TS 29.509 §6.1.6.2.2"},
            {"ten": "servingNetworkName", "giai_thich": "Tên mạng phục vụ chuẩn hóa theo định dạng 5G:mncXXX.mccYYY.3gppnetwork.org.", "ts": "TS 29.509 §6.1.6.2.2"}
        ]
    },
    27: {
        "giai_thich": "Bản tin HTTP POST Nudm_UEAuthentication_Get Request do AUSF gửi sang UDM/ARPF để yêu cầu sinh véc-tơ xác thực 5G-AKA dựa trên khóa bí mật K lưu trong SIM.",
        "ies": [
            {"ten": "servingNetworkName", "giai_thich": "Tên mạng phục vụ dùng để tính khóa trung gian K_AUSF và RES* trong hàm KDF.", "ts": "TS 29.503 §6.3.6.2.2"}
        ]
    },
    28: {
        "giai_thich": "Bản tin HTTP Response Nudm_UEAuthentication_Get Response do UDM trả về cho AUSF mang bộ véc-tơ xác thực 5G-AKA (RAND, AUTN, HXRES*, K_AUSF) sau khi chạy thuật toán Milenage và KDF.",
        "ies": [
            {"ten": "authType", "giai_thich": "Phương thức xác thực được lựa chọn (5G_AKA hoặc EAP_AKA_PRIME).", "ts": "TS 29.503 §6.3.6.2.3"},
            {"ten": "5gAuthData", "giai_thich": "Dữ liệu xác thực gồm số ngẫu nhiên RAND, token AUTN và giá trị băm HXRES*.", "ts": "TS 29.503 §6.3.6.2.3"}
        ]
    },
    29: {
        "giai_thich": "Bản tin HTTP Response Nausf_UEAuthentication_Authenticate Response do AUSF gửi về AMF cung cấp RAND, AUTN và khóa K_SEAF dùng để phái sinh khóa AMF K_AMF.",
        "ies": [
            {"ten": "authType", "giai_thich": "Phương thức xác thực 5G-AKA.", "ts": "TS 29.509 §6.1.6.2.3"},
            {"ten": "5gAuthData", "giai_thich": "Chứa số ngẫu nhiên RAND, mã xác thực mạng AUTN và liên kết resource URI.", "ts": "TS 29.509 §6.1.6.2.3"}
        ]
    },
    30: {
        "giai_thich": "Bản tin 5GS Authentication Request do AMF gửi tới UE mang ngKSI và tham số ABBA; các tham số RAND và AUTN là tùy chọn (Presence=O theo Table 8.2.1.1.1) khi mạng yêu cầu UE xác thực SIM.",
        "ies": [
            {"ten": "ngKSI", "giai_thich": "Chỉ số tập khóa nhận diện khóa K_AMF sẽ được kích hoạt sau xác thực.", "ts": "TS 24.501 §9.11.3.32"},
            {"ten": "ABBA", "giai_thich": "Tham số Anti-Bidding down Between Architectures chống tấn công hạ cấp thuật toán.", "ts": "TS 24.501 §9.11.3.10"}
        ]
    },
    31: {
        "giai_thich": "Bản tin 5GS Authentication Response do UE gửi trả AMF sau khi USIM kiểm tra AUTN thành công; mang giá trị tính toán phản hồi RES* độ dài 128 bit để mạng đối soát.",
        "ies": [
            {"ten": "Authentication response parameter", "giai_thich": "Giá trị phản hồi xác thực RES* độ dài 128 bit do USIM tính toán.", "ts": "TS 24.501 §9.11.3.16"}
        ]
    },
    32: {
        "giai_thich": "Bản tin 5GS Authentication Failure (mã lỗi MAC failure) do UE gửi khi USIM phát hiện mã MAC tính từ AUTN không khớp, cảnh báo mạng đang bị giả mạo.",
        "ies": [
            {"ten": "5GMM cause", "giai_thich": "Mã nguyên nhân lỗi từ chối xác thực #20 (MAC failure).", "ts": "TS 24.501 §9.11.3.2"}
        ]
    },
    33: {
        "giai_thich": "Bản tin 5GS Authentication Failure (mã lỗi Synch failure) do UE gửi kèm tham số AUTS khi số chuỗi SQN trong SIM bị lệch so với bộ đếm của mạng lõi để yêu cầu tái đồng bộ SQN.",
        "ies": [
            {"ten": "5GMM cause", "giai_thich": "Mã nguyên nhân lỗi từ chối xác thực #21 (Synch failure).", "ts": "TS 24.501 §9.11.3.2"}
        ]
    },
    34: {
        "giai_thich": "Bản tin 5GS Authentication Reject do AMF phát tới UE khi việc kiểm tra RES* thất bại hoặc UDM báo thuê bao không hợp lệ, chấm dứt ngay thủ tục đăng ký mạng.",
        "ies": [
            {"ten": "5GMM cause", "giai_thich": "Mã nguyên nhân từ chối xác thực của mạng 5GMM (thường là mã #9 Illegal UE).", "ts": "TS 24.501 §9.11.3.2"}
        ]
    },
    35: {
        "giai_thich": "Bản tin NAS Security Mode Command do AMF gửi tới UE để thiết lập bối cảnh an toàn NAS; mang thuật toán mã hóa (5G-EA) và bảo vệ toàn vẹn (5G-IA) đã chọn; bắt buộc bảo vệ toàn vẹn.",
        "ies": [
            {"ten": "Selected NAS security algorithms", "giai_thich": "Chỉ thị cặp thuật toán toàn vẹn và mã hóa NAS do mạng phê duyệt.", "ts": "TS 24.501 §9.11.3.34"},
            {"ten": "ngKSI", "giai_thich": "Chỉ số tập khóa xác định bộ khóa bảo mật NAS hiện hành.", "ts": "TS 24.501 §9.11.3.32"},
            {"ten": "Replayed UE security capabilities", "giai_thich": "Năng lực bảo mật của UE được AMF phản hồi lại để chống tấn công can thiệp.", "ts": "TS 24.501 §9.11.3.54"}
        ]
    },
    36: {
        "giai_thich": "Bản tin NAS Security Mode Complete do UE gửi trả lời AMF xác nhận đã bật thuật toán bảo mật NAS; bản tin được bảo vệ toàn vẹn bằng khóa K_NASint và có thể chở số IMEISV của máy.",
        "ies": [
            {"ten": "5GS mobile identity", "giai_thich": "Mã định danh thiết bị IMEISV của UE được mã hóa truyền an toàn về AMF.", "ts": "TS 24.501 §9.11.3.4"}
        ]
    },
    37: {
        "giai_thich": "Bản tin NAS Security Mode Reject do UE gửi trả về AMF khi việc kiểm tra mã toàn vẹn MAC trên Security Mode Command thất bại hoặc thuật toán không được hỗ trợ.",
        "ies": [
            {"ten": "5GMM cause", "giai_thich": "Mã nguyên nhân từ chối chế độ bảo mật NAS (thường là #24 Security mode rejected).", "ts": "TS 24.501 §9.11.3.2"}
        ]
    },
    38: {
        "giai_thich": "Bản tin HTTP PUT Nudm_UECM_Registration do AMF gửi tới UDM để đăng ký AMF hiện tại đang phục vụ UE và nhận thông báo khi có sự kiện di động sang AMF khác.",
        "ies": [
            {"ten": "amfInstanceId", "giai_thich": "UUID định danh cá thể AMF đang phục vụ phiên đăng ký của thuê bao.", "ts": "TS 29.503 §6.2.6.2.2"},
            {"ten": "guami", "giai_thich": "Định danh toàn cầu duy nhất GUAMI của AMF đăng ký quyền quản lý kết nối.", "ts": "TS 29.503 §6.2.6.2.2"}
        ]
    },
    39: {
        "giai_thich": "Bản tin HTTP GET Nudm_SDM_Get do AMF gửi truy vấn UDM để lấy hồ sơ dữ liệu thuê bao bao gồm danh sách phân đoạn mạng đăng ký (Subscribed S-NSSAI) và thông tin cấu hình AMBR.",
        "ies": [
            {"ten": "supported-features", "giai_thich": "Các tính năng dịch vụ quản lý dữ liệu thuê bao mà AMF hỗ trợ xử lý.", "ts": "TS 29.503 §6.1.6.2.2"}
        ]
    },
    40: {
        "giai_thich": "Bản tin HTTP POST Nudm_SDM_Subscribe do AMF gửi tới UDM để đăng ký nhận thông báo thay đổi hồ sơ dữ liệu thuê bao tự động khi người dùng thay đổi gói cước.",
        "ies": [
            {"ten": "subscriptionData", "giai_thich": "Đường dẫn callback URI và loại dữ liệu thuê bao mà AMF đăng ký lắng nghe.", "ts": "TS 29.503 §6.1.6.2.2"}
        ]
    },
    41: {
        "giai_thich": "Bản tin NGAP InitialContextSetupRequest do AMF gửi sang gNB yêu cầu khởi tạo ngữ cảnh UE mức vô tuyến; mang khóa K_gNB cho bảo mật AS, năng lực bảo mật và danh sách kênh mang cần lập.",
        "ies": [
            {"ten": "AMF UE NGAP ID", "giai_thich": "Định danh ngữ cảnh kết nối UE duy nhất do AMF phân bổ trên liên kết N2.", "ts": "TS 38.413 §9.3.3.1"},
            {"ten": "RAN UE NGAP ID", "giai_thich": "Định danh kết nối phía trạm gNB đối ứng với AMF UE NGAP ID.", "ts": "TS 38.413 §9.3.3.2"},
            {"ten": "UE Aggregate Maximum Bit Rate", "giai_thich": "Băng thông tổng tối đa cho phép của UE trên hướng đường lên và đường xuống.", "ts": "TS 38.413 §9.3.1.28"},
            {"ten": "UESecurityCapabilities", "giai_thich": "Danh sách các thuật toán mật mã mức AS (NR Encryption / Integrity) hỗ trợ.", "ts": "TS 38.413 §9.3.1.86"},
            {"ten": "SecurityKey", "giai_thich": "Khóa bảo mật trạm gốc K_gNB dùng để phái sinh khóa bảo vệ tầng PDCP Uu.", "ts": "TS 38.413 §9.3.1.87"}
        ]
    },
    42: {
        "giai_thich": "Bản tin RRC SecurityModeCommand do gNB gửi tới UE trên SRB1 để kích hoạt mã hóa và bảo vệ toàn vẹn tầng AS; mang thuật toán mật mã được gNB chọn lọc và bắt đầu kiểm soát toàn vẹn mức PDCP.",
        "ies": [
            {"ten": "securityConfigSMC", "giai_thich": "Cấu hình thuật toán bảo mật AS gồm cipheringAlgorithm và integrityProtAlgorithm.", "ts": "TS 38.331 §6.3.2"}
        ]
    },
    43: {
        "giai_thich": "Bản tin RRC SecurityModeComplete do UE gửi trả lời gNB trên SRB1 xác nhận tầng AS đã bật bảo vệ toàn vẹn và mã hóa thành công; được bảo vệ toàn vẹn bởi thuật toán NIA đã chọn.",
        "ies": [
            {"ten": "criticalExtensions", "giai_thich": "Cấu trúc mở rộng hoàn tất thủ tục thiết lập chế độ an toàn vô tuyến.", "ts": "TS 38.331 §6.2.2"}
        ]
    },
    44: {
        "giai_thich": "Bản tin RRC UECapabilityEnquiry gửi từ gNB sau khi kênh SRB1 đã bật bảo vệ an toàn; yêu cầu UE báo cáo năng lực chi tiết về các băng tần vô tuyến và tính năng NR hỗ trợ.",
        "ies": [
            {"ten": "ue-CapabilityRAT-RequestList", "giai_thich": "Danh sách các hệ thống vô tuyến (NR, E-UTRA, MR-DC) cần UE truy xuất năng lực.", "ts": "TS 38.331 §6.2.2"}
        ]
    },
    45: {
        "giai_thich": "Bản tin RRC UECapabilityInformation do UE gửi lên gNB chứa container dữ liệu năng lực phần cứng vô tuyến UE-NR-Capability gồm băng tần, MIMO, điều chế 256-QAM và tính năng đo kiểm.",
        "ies": [
            {"ten": "ue-CapabilityRAT-ContainerList", "giai_thich": "Danh sách các gói container chứa cấu trúc bit năng lực chuẩn hóa của thiết bị.", "ts": "TS 38.331 §6.2.2"}
        ]
    },
    46: {
        "giai_thich": "Bản tin NGAP UERadioCapabilityInfoIndication do gNB gửi lên AMF để lưu trữ vĩnh viễn năng lực vô tuyến của UE trong mạng lõi, tránh phải truy vấn lại UE ở các lần kết nối sau.",
        "ies": [
            {"ten": "AMF UE NGAP ID", "giai_thich": "Định danh ngữ cảnh kết nối UE phía AMF.", "ts": "TS 38.413 §9.3.3.1"},
            {"ten": "RAN UE NGAP ID", "giai_thich": "Định danh ngữ cảnh kết nối UE phía gNB.", "ts": "TS 38.413 §9.3.3.2"},
            {"ten": "UE Radio Capability", "giai_thich": "Chuỗi nhị phân đóng gói thông tin năng lực vô tuyến nhận từ UE.", "ts": "TS 38.413 §9.3.1.74"}
        ]
    },
    47: {
        "giai_thich": "Bản tin 5GS Registration Accept do AMF gửi tới UE báo hiệu đăng ký mạng thành công; cấp định danh 5G-GUTI chính thức, danh sách vùng theo dõi TAI List và thông tin phân đoạn NSSAI.",
        "ies": [
            {"ten": "5GS registration result", "giai_thich": "Kết quả đăng ký mạng chỉ thị dịch vụ 3GPP access hoặc Non-3GPP access.", "ts": "TS 24.501 §9.11.3.6"},
            {"ten": "5G-GUTI", "giai_thich": "Định danh toàn cầu duy nhất cấp phát cho UE sử dụng cho các thủ tục tiếp theo.", "ts": "TS 24.501 §9.11.3.4"},
            {"ten": "TAI list", "giai_thich": "Danh sách các vùng theo dõi tracking area mà UE được phép di chuyển tự do không cần cập nhật.", "ts": "TS 24.501 §9.11.3.9"}
        ]
    },
    48: {
        "giai_thich": "Bản tin RRCReconfiguration gửi từ gNB tới UE dùng để cấu hình lại thông số tài nguyên; ở giai đoạn này dùng để chở bản tin Registration Accept và thiết lập kênh mang báo hiệu SRB2.",
        "ies": [
            {"ten": "radioBearerConfig", "giai_thich": "Cấu hình kênh mang vô tuyến bổ sung (SRB2) phục vụ truyền tin NAS.", "ts": "TS 38.331 §6.3.2"}
        ]
    },
    49: {
        "giai_thich": "Bản tin RRCReconfigurationComplete do UE gửi lên gNB trên SRB1 xác nhận thiết bị đã áp dụng thành công toàn bộ cấu hình tài nguyên mới của bản tin RRCReconfiguration.",
        "ies": [
            {"ten": "rrc-TransactionIdentifier", "giai_thich": "Chỉ số phiên giao dịch đối ứng với bản tin RRCReconfiguration trước đó.", "ts": "TS 38.331 §6.2.2"}
        ]
    },
    50: {
        "giai_thich": "Bản tin NGAP InitialContextSetupResponse do gNB gửi trả AMF báo cáo đã hoàn tất thiết lập ngữ cảnh kết nối UE mức vô tuyến thành công.",
        "ies": [
            {"ten": "AMF UE NGAP ID", "giai_thich": "Định danh ngữ cảnh kết nối UE phía AMF.", "ts": "TS 38.413 §9.3.3.1"},
            {"ten": "RAN UE NGAP ID", "giai_thich": "Định danh ngữ cảnh kết nối UE phía gNB.", "ts": "TS 38.413 §9.3.3.2"}
        ]
    }
}
