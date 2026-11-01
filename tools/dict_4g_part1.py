# tools/dict_4g_part1.py
# 4G LTE Message dictionary entries: STT 155 to 215

ENTRIES_4G_PART1 = {
    155: {
        "giai_thich": "Tín hiệu đồng bộ sơ cấp LTE PSS phát trên 72 sóng mang con trung tâm khe 0 và 10; hỗ trợ UE đồng bộ ký hiệu và xác định mã định danh vật lý nhánh N_ID_2 (0..2).",
        "ies": [
            {"ten": "parameters", "giai_thich": "Chuỗi Zadoff-Chu tần số gốc độ dài 62 ánh xạ trung tâm băng thông LTE.", "ts": "", "can_kiem": True}
        ]
    },
    156: {
        "giai_thich": "Tín hiệu đồng bộ thứ cấp LTE SSS phát cùng sóng mang PSS; giúp UE xác định ranh giới khung vô tuyến 10 ms và chỉ số nhóm ô mạng N_ID_1 (0..167) để tính PCI LTE.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Hai chuỗi m-sequence giao thoa độ dài 31 bit xác định chỉ số định danh PCI.", "ts": "", "can_kiem": True}
        ]
    },
    157: {
        "giai_thich": "Kênh quảng bá vật lý LTE PBCH phát trong khe số 1 của khung vô tuyến; truyền tải nội dung bản tin MasterInformationBlock (LTE MIB) của mạng 4G.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Khối thông tin 40 bit gồm 14 bit thông tin MIB, 10 bit dự phòng và 16 bit CRC che dấu theo số ăng-ten.", "ts": "", "can_kiem": True}
        ]
    },
    158: {
        "giai_thich": "Khối thông tin chủ LTE MIB phát quảng bá trên PBCH; cung cấp băng thông đường xuống dl-Bandwidth, cấu hình kênh PHICH và 8 bit MSB của số khung SFN.",
        "ies": [
            {"ten": "dl-Bandwidth", "giai_thich": "Băng thông đường xuống của ô mạng LTE (n6, n15, n25, n50, n75 hoặc n100).", "ts": "TS 36.331 §6.2.2"},
            {"ten": "phich-Config", "giai_thich": "Cấu hình kênh chỉ thị HARQ vật lý gồm thời lượng phich-Duration và tài nguyên phich-Resource.", "ts": "TS 36.331 §6.3.2"},
            {"ten": "systemFrameNumber", "giai_thich": "8 bit có trọng số cao nhất của số khung hệ thống SFN (0..1023).", "ts": "TS 36.331 §6.2.2"},
            {"ten": "spare", "giai_thich": "Chuỗi bit dự phòng độ dài 10 bit dành cho mở rộng tiêu chuẩn tương lai.", "ts": "TS 36.331 §6.2.2"}
        ]
    },
    159: {
        "giai_thich": "Khối thông tin hệ thống LTE SIB1 phát chu kỳ 20 ms trong khe 5 của khung chẵn; chứa thông tin điều kiện truy cập ô mạng cellAccessRelatedInfo và lập lịch các SIB khác.",
        "ies": [
            {"ten": "cellAccessRelatedInfo", "giai_thich": "Danh sách các PLMN ID, tracking area code (TAC) và Cell Identity của ô mạng LTE.", "ts": "TS 36.331 §6.3.2"},
            {"ten": "cellSelectionInfo", "giai_thich": "Mức ngưỡng tối thiểu RSRP q-RxLevMin phục vụ chọn cắm trại trên ô mạng.", "ts": "TS 36.331 §6.3.2"},
            {"ten": "freqBandIndicator", "giai_thich": "Băng tần hoạt động E-UTRA của ô mạng (ví dụ Band 1, 3, 7, 20...).", "ts": "TS 36.331 §6.3.2"},
            {"ten": "schedulingInfoList", "giai_thich": "Danh sách lập lịch phát định kỳ cho các khối thông tin SIB khác.", "ts": "TS 36.331 §6.3.2"},
            {"ten": "si-WindowLength", "giai_thich": "Độ dài cửa sổ phát thông tin hệ thống tính theo mili-giây.", "ts": "TS 36.331 §6.2.2"},
            {"ten": "systemInfoValueTag", "giai_thich": "Thẻ giá trị đánh dấu thay đổi nội dung thông tin hệ thống của ô mạng.", "ts": "TS 36.331 §6.2.2"}
        ]
    },
    160: {
        "giai_thich": "Khối LTE SIB2 phát quảng bá thông số cấu hình tài nguyên vô tuyến dùng chung radioResourceConfigCommon, thông số timer và hằng số vô tuyến ue-TimersAndConstants.",
        "ies": [
            {"ten": "radioResourceConfigCommon", "giai_thich": "Cấu hình tài nguyên vô tuyến chung gồm PRACH, BCCH, PCCH, PDSCH, PUSCH và SoundingRS.", "ts": "TS 36.331 §6.3.2"},
            {"ten": "ue-TimersAndConstants", "giai_thich": "Các bộ đếm và timer lớp RRC như t300, t301, t310, n310, t311.", "ts": "TS 36.331 §6.3.2"},
            {"ten": "freqInfo", "giai_thich": "Thông tin tần số sóng mang đường lên gồm ul-CarrierFreq và ul-Bandwidth.", "ts": "TS 36.331 §6.3.2"}
        ]
    },
    161: {
        "giai_thich": "Khối LTE SIB3 mang thông số cấu hình chọn lại ô mạng chung cellReselectionInfoCommon và thông tin tần số phục vụ để UE tự đánh giá chất lượng khi ở trạng thái IDLE.",
        "ies": [
            {"ten": "cellReselectionInfoCommon", "giai_thich": "Thông số độ trễ hysteresis q-Hyst và cơ chế điều chỉnh tốc độ di chuyển.", "ts": "TS 36.331 §6.3.1"},
            {"ten": "cellReselectionServingFreqInfo", "giai_thich": "Độ ưu tiên tần số phục vụ cellReselectionPriority và ngưỡng s-NonIntraSearch.", "ts": "TS 36.331 §6.3.1"},
            {"ten": "intraFreqCellReselectionInfo", "giai_thich": "Ngưỡng công suất thu tối thiểu q-RxLevMin và timer t-ReselectionEUTRA.", "ts": "TS 36.331 §6.3.1"}
        ]
    },
    162: {
        "giai_thich": "Khối LTE SIB4 cung cấp danh sách các ô lân cận cùng tần số phục vụ kèm độ lệch chất lượng q-OffsetCell phục vụ thủ tục chọn lại ô mạng trong mạng 4G.",
        "ies": [
            {"ten": "intraFreqNeighCellList", "giai_thich": "Danh sách các cell lân cận cùng tần số và độ lệch chất lượng tín hiệu thu.", "ts": "TS 36.331 §6.3.1"}
        ]
    },
    163: {
        "giai_thich": "Khối LTE SIB5 cung cấp danh sách tần số sóng mang E-UTRA khác tần số phục vụ (inter-frequency) kèm độ ưu tiên và ngưỡng đo kiểm phục vụ chọn lại ô mạng.",
        "ies": [
            {"ten": "interFreqCarrierFreqList", "giai_thich": "Danh sách tần số LTE khác tần kèm độ ưu tiên reselectionPriority và băng thông đo.", "ts": "TS 36.331 §6.3.1"}
        ]
    },
    164: {
        "giai_thich": "Khối LTE SIB6 cung cấp danh sách tần số sóng mang của hệ thống mạng 3G UTRA (WCDMA) kèm độ ưu tiên và ngưỡng chọn lại ô mạng khác công nghệ.",
        "ies": [
            {"ten": "carrierFreqListUTRA-FDD", "giai_thich": "Danh sách tần số sóng mang UTRA FDD phục vụ chọn lại ô mạng 3G.", "ts": "TS 36.331 §6.3.1"}
        ]
    },
    165: {
        "giai_thich": "Khối LTE SIB7 cung cấp danh sách tần số sóng mang của hệ thống mạng 2G GERAN (GSM) phục vụ thủ tục chọn lại ô mạng về 2G khi mất sóng 4G/3G.",
        "ies": [
            {"ten": "carrierFreqsInfoList", "giai_thich": "Danh sách nhóm tần số sóng mang mạng GERAN kèm độ ưu tiên reselectionPriority.", "ts": "TS 36.331 §6.3.1"}
        ]
    },
    166: {
        "giai_thich": "Sự kiện toán học tính toán Tiêu chuẩn S LTE theo TS 36.304: Srxlev > 0 và Squal > 0, đánh giá chất lượng tín hiệu ô phục vụ đủ điều kiện cắm trại.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Các tham số công suất thu Qrxlevmeas, Qrxlevmin, Pcompensation và chất lượng Qqualmeas, Qqualmin.", "ts": "", "can_kiem": True}
        ]
    },
    167: {
        "giai_thich": "Sự kiện toán học tính toán Tiêu chuẩn R LTE theo TS 36.304 để xếp hạng chất lượng ô phục vụ (Rs) và ô lân cận (Rn) trong thủ tục chọn lại ô mạng.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Các tham số xếp hạng gồm Qmeas,s, Qmeas,n, Qhyst, Qoffset và timer Treselection.", "ts": "", "can_kiem": True}
        ]
    },
    168: {
        "giai_thich": "Xung tín hiệu LTE Msg1 Random Access Preamble truyền trên kênh PRACH để eNB ước lượng thời gian truyền trễ (Timing Advance) và cấp giấy phép đường lên.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Chỉ số preamble index và vị trí tài nguyên tần số - thời gian prach-ConfigIndex.", "ts": "", "can_kiem": True}
        ]
    },
    169: {
        "giai_thich": "Bản tin LTE Msg2 Random Access Response phát trên DL-SCH điều phối bởi RA-RNTI; mang lệnh bù thời gian Timing Advance, giấy phép UL Grant và định danh Temporary C-RNTI.",
        "ies": [
            {"ten": "RAPID", "giai_thich": "Chỉ số định danh preamble nhận diện chính xác Msg1 UE đã phát.", "ts": "TS 36.321 §6.1.5"},
            {"ten": "Timing Advance Command", "giai_thich": "Lệnh điều chỉnh đồng bộ thời gian đường lên 11 bit.", "ts": "TS 36.321 §6.1.5"},
            {"ten": "UL Grant", "giai_thich": "Giấy phép tài nguyên truyền dẫn đường lên 20 bit cấp cho Msg3.", "ts": "TS 36.321 §6.1.5"},
            {"ten": "Temporary C-RNTI", "giai_thich": "Định danh vô tuyến tạm thời phân bổ cho UE trong phiên tranh chấp.", "ts": "TS 36.321 §6.1.5"}
        ]
    },
    170: {
        "giai_thich": "Bản tin LTE Msg3 RRCConnectionRequest do UE gửi trên SRB0 qua UL-CCCH yêu cầu thiết lập kết nối RRC; mang định danh ue-Identity và lý do kết nối establishmentCause.",
        "ies": [
            {"ten": "ue-Identity", "giai_thich": "Định danh thiết bị gồm S-TMSI (nếu đã đăng ký) hoặc chuỗi ngẫu nhiên 40 bit.", "ts": "TS 36.331 §6.2.2"},
            {"ten": "establishmentCause", "giai_thich": "Nguyên nhân kết nối (mo-Signalling, mo-Data, emergency...).", "ts": "TS 36.331 §6.2.2"}
        ]
    },
    171: {
        "giai_thich": "Bản tin LTE Msg4 RRCConnectionSetup do eNB phát qua DL-CCCH (SRB0) cấp cấu hình kênh mang báo hiệu SRB1 và cấu hình tài nguyên vô tuyến chuyên dụng cho UE.",
        "ies": [
            {"ten": "radioResourceConfigDedicated", "giai_thich": "Cấu hình tài nguyên vô tuyến chuyên dụng gồm SRB1, MAC-MainConfig và PUSCH-ConfigDedicated.", "ts": "TS 36.331 §6.3.2"}
        ]
    },
    172: {
        "giai_thich": "Bản tin RRCConnectionSetupComplete do UE gửi lên eNB trên SRB1 xác nhận thiết lập kết nối RRC thành công; chở bản tin khởi tạo mạng NAS (Attach Request).",
        "ies": [
            {"ten": "selectedPLMN-Identity", "giai_thich": "Chỉ số trỏ tới PLMN mà UE lựa chọn từ danh sách phát trong SIB1.", "ts": "TS 36.331 §6.2.2"},
            {"ten": "dedicatedInfoNAS", "giai_thich": "Bản tin tầng NAS (Attach Request + PDN Connectivity Request) được đóng gói chuyển tiếp.", "ts": "TS 36.331 §6.2.2"}
        ]
    },
    173: {
        "giai_thich": "Bản tin RRCConnectionReject do eNB gửi từ chối yêu cầu kết nối khi cell bị quá tải; chỉ định thời gian chờ waitTime (1..16 giây) mà UE không được kết nối lại.",
        "ies": [
            {"ten": "waitTime", "giai_thich": "Thời gian chờ tối thiểu bằng giây trước khi UE được phép phát lại yêu cầu kết nối.", "ts": "TS 36.331 §6.2.2"}
        ]
    },
    174: {
        "giai_thich": "Bản tin EPS NAS Attach Request do UE gửi lên MME để đăng nhập vào mạng 4G; mang định danh IMSI/GUTI, năng lực bảo mật và luôn lồng kèm bản tin PDN Connectivity Request.",
        "ies": [
            {"ten": "EPS attach type", "giai_thich": "Loại gắn kết mạng: EPS attach hoặc combined EPS/IMSI attach.", "ts": "TS 24.301 §9.9.3.11"},
            {"ten": "NAS key set identifier", "giai_thich": "Chỉ số tập khóa bảo mật eKSI hiện hành của thiết bị.", "ts": "TS 24.301 §9.9.3.21"},
            {"ten": "EPS mobile identity", "giai_thich": "Định danh di động gồm IMSI hoặc GUTI đã cấp phát.", "ts": "TS 24.301 §9.9.3.12"},
            {"ten": "UE network capability", "giai_thich": "Danh sách các thuật toán mã hóa (EEA) và toàn vẹn (EIA) mà UE hỗ trợ.", "ts": "TS 24.301 §9.9.3.34"},
            {"ten": "ESM message container", "giai_thich": "Container chứa gói tin quản lý phiên ESM (PDN Connectivity Request).", "ts": "TS 24.301 §9.9.3.8"}
        ]
    },
    175: {
        "giai_thich": "Bản tin EPS NAS PDN Connectivity Request do UE gửi kèm trong Attach Request để yêu cầu thiết lập kênh mang mặc định kết nối tới mạng dữ liệu gói (PDN).",
        "ies": [
            {"ten": "PDN type", "giai_thich": "Loại địa chỉ mạng dữ liệu yêu cầu cấp phát (IPv4, IPv6 hoặc IPv4v6).", "ts": "TS 24.301 §9.9.4.10"},
            {"ten": "Request type", "giai_thich": "Loại yêu cầu chỉ thị khởi tạo kết nối mới (initial request).", "ts": "TS 24.301 §9.9.4.14"}
        ]
    },
    176: {
        "giai_thich": "Bản tin S1AP InitialUEMessage do eNB gửi lên MME qua giao diện S1-MME mang bản tin Attach Request đầu tiên; phân bổ định danh eNB UE S1AP ID và thông tin vị trí TAI/ECGI.",
        "ies": [
            {"ten": "eNB UE S1AP ID", "giai_thich": "Định danh kết nối UE duy nhất do trạm eNB phân bổ trên giao diện S1-MME.", "ts": "TS 36.413 §9.2.3.4"},
            {"ten": "NAS-PDU", "giai_thich": "Gói tin tầng NAS nhận từ UE được chuyển tiếp nguyên vẹn tới MME.", "ts": "TS 36.413 §9.2.3.5"},
            {"ten": "TAI", "giai_thich": "Mã vùng theo dõi Tracking Area Identity của ô mạng thu nhận.", "ts": "TS 36.413 §9.2.3.16"},
            {"ten": "E-UTRAN CGI", "giai_thich": "Định danh ô mạng toàn cầu E-UTRAN Cell Global Identifier.", "ts": "TS 36.413 §9.2.1.37"},
            {"ten": "RRC Establishment Cause", "giai_thich": "Nguyên nhân thiết lập kết nối mức vô tuyến sao chép từ Msg3.", "ts": "TS 36.413 §9.2.1.3"}
        ]
    },
    177: {
        "giai_thich": "Bản tin EPS NAS 4G Identity Request do MME gửi tới UE để yêu cầu cung cấp số nhận dạng gốc IMSI hoặc số IMEI của máy khi MME không giải mã được GUTI cũ.",
        "ies": [
            {"ten": "Identity type", "giai_thich": "Loại định danh yêu cầu gồm IMSI, IMEI hoặc IMEISV.", "ts": "TS 24.301 §9.9.3.8"}
        ]
    },
    178: {
        "giai_thich": "Bản tin EPS NAS 4G Identity Response do UE gửi trả lời MME mang định danh IMSI dạng rõ chưa mã hóa để MME truy vấn cơ sở dữ liệu thuê bao HSS.",
        "ies": [
            {"ten": "Mobile identity", "giai_thich": "Giá trị nhận dạng thuê bao IMSI hoặc số IMEI thiết bị.", "ts": "TS 24.301 §9.9.3.12"}
        ]
    },
    179: {
        "giai_thich": "Bản tin Diameter S6a Authentication-Information-Request (AIR) do MME gửi sang HSS để yêu cầu cấp bộ véc-tơ xác thực EPS-AKA (RAND, AUTN, XRES, K_ASME) dựa trên IMSI.",
        "ies": [
            {"ten": "Session-Id", "giai_thich": "Định danh phiên giao thức Diameter duy nhất toàn cầu cho giao dịch.", "ts": "RFC 6733 §8.8"},
            {"ten": "Auth-Session-State", "giai_thich": "Trạng thái phiên xác thực chỉ thị NO_STATE_MAINTAINED.", "ts": "TS 29.272 §7.3.11"},
            {"ten": "Origin-Host", "giai_thich": "Tên FQDN định danh nút MME khởi xướng bản tin.", "ts": "RFC 6733 §6.3"},
            {"ten": "Origin-Realm", "giai_thich": "Miền Diameter của mạng phục vụ MME.", "ts": "RFC 6733 §6.4"},
            {"ten": "Destination-Realm", "giai_thich": "Miền Diameter đích trỏ tới máy chủ HSS quản lý thuê bao.", "ts": "RFC 6733 §6.6"},
            {"ten": "User-Name", "giai_thich": "Chuỗi nhận dạng thuê bao IMSI cần xác thực.", "ts": "TS 29.272 §7.3.2"},
            {"ten": "Visited-PLMN-Id", "giai_thich": "Mã nhận dạng mạng di động phục vụ PLMN ID (MCC và MNC).", "ts": "TS 29.272 §7.3.9"}
        ]
    },
    180: {
        "giai_thich": "Bản tin Diameter S6a Authentication-Information-Answer (AIA) do HSS trả lời MME mang một hoặc nhiều bộ véc-tơ xác thực EPS-AKA (RAND, AUTN, XRES, K_ASME).",
        "ies": [
            {"ten": "Session-Id", "giai_thich": "Định danh phiên giao dịch đối ứng với AIR.", "ts": "RFC 6733 §8.8"},
            {"ten": "Auth-Session-State", "giai_thich": "Trạng thái phiên xác thực NO_STATE_MAINTAINED.", "ts": "TS 29.272 §7.3.11"},
            {"ten": "Origin-Host", "giai_thich": "Tên FQDN định danh máy chủ HSS trả lời.", "ts": "RFC 6733 §6.3"},
            {"ten": "Origin-Realm", "giai_thich": "Miền Diameter của máy chủ HSS.", "ts": "RFC 6733 §6.4"},
            {"ten": "Auth-Application-Id", "giai_thich": "Định danh ứng dụng Diameter S6a (16777251).", "ts": "RFC 6733 §6.7"},
            {"ten": "Result-Code", "giai_thich": "Mã kết quả xử lý của Diameter (DIAMETER_SUCCESS 2001).", "ts": "RFC 6733 §7.1"}
        ]
    },
    181: {
        "giai_thich": "Bản tin EPS NAS Authentication Request do MME gửi tới UE mang số ngẫu nhiên RAND và mã xác thực mạng AUTN; yêu cầu USIM kiểm tra mạng và tính toán mã phản hồi RES.",
        "ies": [
            {"ten": "NAS key set identifier", "giai_thich": "Chỉ số tập khóa nhận diện bộ khóa K_ASME mới sẽ kích hoạt.", "ts": "TS 24.301 §9.9.3.21"},
            {"ten": "Authentication parameter RAND", "giai_thich": "Chuỗi số ngẫu nhiên 128 bit đầu vào cho thuật toán Milenage trong SIM.", "ts": "TS 24.301 §9.9.3.1"},
            {"ten": "Authentication parameter AUTN", "giai_thich": "Token xác thực mạng 128 bit gồm SQN xor AK, AMF và mã MAC mạng.", "ts": "TS 24.301 §9.9.3.2"}
        ]
    },
    182: {
        "giai_thich": "Bản tin EPS NAS Authentication Response do UE gửi trả lời MME mang kết quả phản hồi RES tính được từ thẻ SIM để MME so khớp với giá trị XRES của HSS.",
        "ies": [
            {"ten": "Authentication response parameter", "giai_thich": "Mã phản hồi xác thực RES độ dài từ 32 bit đến 128 bit.", "ts": "TS 24.301 §9.9.3.3"}
        ]
    },
    183: {
        "giai_thich": "Bản tin EPS NAS Authentication Failure (mã lỗi MAC failure) do UE gửi khi USIM phát hiện mã MAC trong AUTN không hợp lệ, từ chối mạng giả mạo.",
        "ies": [
            {"ten": "EMM cause", "giai_thich": "Mã nguyên nhân lỗi xác thực EMM #20 (MAC failure).", "ts": "TS 24.301 §9.9.3.9"}
        ]
    },
    184: {
        "giai_thich": "Bản tin EPS NAS Authentication Failure (mã lỗi Synch failure) do UE gửi kèm tham số AUTS khi số đếm SQN của SIM không đồng bộ với HSS để yêu cầu phục hồi số đếm.",
        "ies": [
            {"ten": "EMM cause", "giai_thich": "Mã nguyên nhân lỗi xác thực EMM #21 (Synch failure).", "ts": "TS 24.301 §9.9.3.9"}
        ]
    },
    185: {
        "giai_thich": "Bản tin EPS NAS Authentication Reject do MME phát tới UE khi việc kiểm tra RES thất bại, chấm dứt ngay thủ tục đăng ký mạng 4G của thuê bao.",
        "ies": [
            {"ten": "EMM cause", "giai_thich": "Mã nguyên nhân từ chối EMM (thường là mã #9 UE identity cannot be derived).", "ts": "TS 24.301 §9.9.3.9"}
        ]
    },
    186: {
        "giai_thich": "Bản tin EPS NAS Security Mode Command do MME phát tới UE để kích hoạt chế độ an toàn tầng NAS; lựa chọn cặp thuật toán toàn vẹn (EIA) và mã hóa (EEA) sử dụng.",
        "ies": [
            {"ten": "Selected NAS security algorithms", "giai_thich": "Cặp thuật toán mã hóa và toàn vẹn NAS do mạng lựa chọn.", "ts": "TS 24.301 §9.9.3.23"},
            {"ten": "NAS key set identifier", "giai_thich": "Chỉ số tập khóa nhận diện khóa K_NAS hiện hành.", "ts": "TS 24.301 §9.9.3.21"},
            {"ten": "Replayed UE security capabilities", "giai_thich": "Năng lực bảo mật của UE được phản hồi lại để chống tấn công sửa đổi gói tin.", "ts": "TS 24.301 §9.9.3.34"}
        ]
    },
    187: {
        "giai_thich": "Bản tin EPS NAS Security Mode Complete do UE gửi trả lời MME xác nhận đã bật bảo vệ an toàn NAS thành công; toàn bộ bản tin được bảo vệ toàn vẹn bằng khóa K_NASint.",
        "ies": [
            {"ten": "NAS security mode complete message identity", "giai_thich": "Định danh bản tin hoàn tất bật chế độ an toàn NAS.", "ts": "TS 24.301 §8.2.21"}
        ]
    },
    188: {
        "giai_thich": "Bản tin EPS NAS Security Mode Reject do UE gửi khi kiểm tra toàn vẹn trên Security Mode Command thất bại, hủy bỏ thủ tục thiết lập bảo mật mạng.",
        "ies": [
            {"ten": "EMM cause", "giai_thich": "Mã nguyên nhân từ chối #24 (Security mode rejected).", "ts": "TS 24.301 §9.9.3.9"}
        ]
    },
    189: {
        "giai_thich": "Bản tin EPS NAS ESM Information Request do MME gửi tới UE (được mã hóa) để truy vấn tên điểm truy cập APN và các tham số giao thức PCO trong phiên gắn kết an toàn.",
        "ies": [
            {"ten": "EPS session management message identity", "giai_thich": "Định danh kiểu bản tin truy vấn thông tin quản lý phiên ESM.", "ts": "TS 24.301 §8.3.13"}
        ]
    },
    190: {
        "giai_thich": "Bản tin EPS NAS ESM Information Response do UE gửi trả lời MME cung cấp chuỗi APN cụ thể (ví dụ 'internet' hoặc 'ims') và cấu hình tùy chọn giao thức PCO.",
        "ies": [
            {"ten": "Access point name", "giai_thich": "Chuỗi ký tự định danh tên điểm truy cập mạng dữ liệu gói APN.", "ts": "TS 24.301 §9.9.4.1"}
        ]
    },
    191: {
        "giai_thich": "Bản tin Diameter S6a Update-Location-Request (ULR) do MME gửi sang HSS để đăng ký MME phục vụ và tải về hồ sơ thuê bao người dùng.",
        "ies": [
            {"ten": "Session-Id", "giai_thich": "Định danh phiên Diameter toàn cầu duy nhất.", "ts": "RFC 6733 §8.8"},
            {"ten": "Auth-Session-State", "giai_thich": "Trạng thái phiên xác thực chỉ thị NO_STATE_MAINTAINED.", "ts": "TS 29.272 §7.3.11"},
            {"ten": "Origin-Host", "giai_thich": "Tên FQDN định danh trạm MME gửi yêu cầu.", "ts": "RFC 6733 §6.3"},
            {"ten": "Origin-Realm", "giai_thich": "Miền Diameter của mạng phục vụ MME.", "ts": "RFC 6733 §6.4"},
            {"ten": "Destination-Realm", "giai_thich": "Miền Diameter đích của máy chủ HSS.", "ts": "RFC 6733 §6.6"},
            {"ten": "User-Name", "giai_thich": "Định danh thuê bao IMSI của người dùng.", "ts": "TS 29.272 §7.3.2"},
            {"ten": "RAT-Type", "giai_thich": "Loại công nghệ vô tuyến truy cập EUTRAN (1004).", "ts": "TS 29.272 §7.3.70"}
        ]
    },
    192: {
        "giai_thich": "Bản tin Diameter S6a Update-Location-Answer (ULA) do HSS gửi trả lời MME chấp thuận đăng ký vị trí và mang toàn bộ dữ liệu hồ sơ thuê bao Subscription-Data.",
        "ies": [
            {"ten": "Session-Id", "giai_thich": "Định danh phiên giao dịch Diameter tương ứng.", "ts": "RFC 6733 §8.8"},
            {"ten": "Auth-Session-State", "giai_thich": "Trạng thái phiên NO_STATE_MAINTAINED.", "ts": "TS 29.272 §7.3.11"},
            {"ten": "Origin-Host", "giai_thich": "Tên FQDN của máy chủ HSS phản hồi.", "ts": "RFC 6733 §6.3"},
            {"ten": "Origin-Realm", "giai_thich": "Miền Diameter của HSS.", "ts": "RFC 6733 §6.4"},
            {"ten": "Result-Code", "giai_thich": "Mã kết quả thành công DIAMETER_SUCCESS (2001).", "ts": "RFC 6733 §7.1"}
        ]
    },
    193: {
        "giai_thich": "Bản tin GTPv2-C Create Session Request do MME gửi sang SGW qua giao diện S11 (UDP 2123) để yêu cầu thiết lập kênh mang mặc định EPS Bearer.",
        "ies": [
            {"ten": "IMSI", "giai_thich": "Định danh thuê bao di động quốc tế IMSI.", "ts": "TS 29.274 §8.3"},
            {"ten": "Sender F-TEID for Control Plane", "giai_thich": "Địa chỉ IP và TEID mặt phẳng điều khiển của MME trên giao diện S11.", "ts": "TS 29.274 §8.22"},
            {"ten": "Serving Network", "giai_thich": "Mã mạng phục vụ gồm MCC và MNC.", "ts": "TS 29.274 §8.18"},
            {"ten": "RAT Type", "giai_thich": "Loại công nghệ truy cập vô tuyến EUTRAN.", "ts": "TS 29.274 §8.17"},
            {"ten": "APN", "giai_thich": "Tên điểm truy cập mạng dữ liệu gói.", "ts": "TS 29.274 §8.4"},
            {"ten": "Bearer Context to be created", "giai_thich": "Ngữ cảnh kênh mang gồm EPS Bearer ID, QoS và TFT.", "ts": "TS 29.274 §8.28"}
        ]
    },
    194: {
        "giai_thich": "Bản tin GTPv2-C Create Session Response do SGW gửi trả lời MME xác nhận đã tạo phiên thành công; cấp địa chỉ IP người dùng và thông số đường hầm GTP S1-U SGW.",
        "ies": [
            {"ten": "Cause", "giai_thich": "Mã nguyên nhân xác nhận thành công Request accepted (16).", "ts": "TS 29.274 §8.4"},
            {"ten": "Sender F-TEID for Control Plane", "giai_thich": "Địa chỉ IP và TEID mặt phẳng điều khiển của SGW trên giao diện S11.", "ts": "TS 29.274 §8.22"},
            {"ten": "Bearer Context created", "giai_thich": "Ngữ cảnh kênh mang gồm EPS Bearer ID, S1-U SGW F-TEID.", "ts": "TS 29.274 §8.28"}
        ]
    },
    195: {
        "giai_thich": "Bản tin S1AP InitialContextSetupRequest do MME gửi sang eNB yêu cầu tạo ngữ cảnh UE mức vô tuyến; mang khóa K_eNB, năng lực bảo mật và thông số đường hầm S1-U SGW.",
        "ies": [
            {"ten": "MME UE S1AP ID", "giai_thich": "Định danh ngữ cảnh UE phía MME trên liên kết S1-MME.", "ts": "TS 36.413 §9.2.3.3"},
            {"ten": "eNB UE S1AP ID", "giai_thich": "Định danh ngữ cảnh UE phía eNB trên liên kết S1-MME.", "ts": "TS 36.413 §9.2.3.4"},
            {"ten": "UE Aggregate Maximum Bit Rate", "giai_thich": "Tốc độ bit tối đa gộp của thuê bao UE-AMBR.", "ts": "TS 36.413 §9.2.1.20"},
            {"ten": "E-RAB to Be Setup List", "giai_thich": "Danh sách các kênh mang E-RAB cần thiết lập kèm địa chỉ GTP đường hầm SGW.", "ts": "TS 36.413 §9.2.1.1"},
            {"ten": "UE Security Capabilities", "giai_thich": "Danh sách thuật toán mật mã mức AS (128-EEA và 128-EIA) hỗ trợ.", "ts": "TS 36.413 §9.2.1.40"},
            {"ten": "Security Key", "giai_thich": "Khóa bảo mật trạm gốc K_eNB dùng để phái sinh khóa bảo vệ tầng PDCP vô tuyến.", "ts": "TS 36.413 §9.2.1.41"}
        ]
    },
    196: {
        "giai_thich": "Bản tin LTE RRC SecurityModeCommand do eNB gửi tới UE trên SRB1 để kích hoạt mã hóa và toàn vẹn tầng AS LTE; mang thuật toán mật mã EIA/EEA được chọn.",
        "ies": [
            {"ten": "securityConfigSMC", "giai_thich": "Cấu hình thuật toán bảo mật AS gồm cipheringAlgorithm và integrityProtAlgorithm.", "ts": "TS 36.331 §6.3.6"}
        ]
    },
    197: {
        "giai_thich": "Bản tin LTE RRC SecurityModeComplete do UE gửi lên eNB xác nhận đã bật bảo vệ toàn vẹn và mã hóa tầng AS LTE thành công.",
        "ies": [
            {"ten": "rrc-TransactionIdentifier", "giai_thich": "Chỉ số phiên nhận diện phản hồi của bản tin SecurityModeCommand.", "ts": "TS 36.331 §6.2.2"}
        ]
    },
    198: {
        "giai_thich": "Bản tin LTE RRC UECapabilityEnquiry gửi từ eNB tới UE sau khi kích hoạt bảo mật AS để yêu cầu UE gửi báo cáo chi tiết năng lực phần cứng vô tuyến.",
        "ies": [
            {"ten": "ue-CapabilityRequest", "giai_thich": "Danh sách hệ thống vô tuyến cần truy vấn năng lực (eutra, utra, geran).", "ts": "TS 36.331 §6.3.6"}
        ]
    },
    199: {
        "giai_thich": "Bản tin LTE RRC UECapabilityInformation do UE gửi lên eNB chứa container năng lực vô tuyến UE-EUTRA-Capability gồm băng tần, MIMO, nhóm UE-Category.",
        "ies": [
            {"ten": "ue-CapabilityRAT-ContainerList", "giai_thich": "Danh sách container đóng gói năng lực vô tuyến chi tiết của thiết bị.", "ts": "TS 36.331 §6.3.6"}
        ]
    },
    200: {
        "giai_thich": "Bản tin S1AP UECapabilityInfoIndication do eNB chuyển tiếp lên MME để lưu trữ năng lực vô tuyến của UE trong cơ sở dữ liệu mạng lõi EPC.",
        "ies": [
            {"ten": "MME UE S1AP ID", "giai_thich": "Định danh UE phía MME.", "ts": "TS 36.413 §9.2.3.3"},
            {"ten": "eNB UE S1AP ID", "giai_thich": "Định danh UE phía eNB.", "ts": "TS 36.413 §9.2.3.4"},
            {"ten": "UE Radio Capability", "giai_thich": "Chuỗi nhị phân đóng gói cấu trúc năng lực vô tuyến nhận từ UE.", "ts": "TS 36.413 §9.2.1.27"}
        ]
    },
    201: {
        "giai_thich": "Bản tin EPS NAS Attach Accept do MME gửi tới UE chấp thuận đăng ký mạng 4G; cấp định danh GUTI, vùng theo dõi TAI List và chở kèm gói tin Activate Default EPS Bearer Context Request.",
        "ies": [
            {"ten": "EPS attach result", "giai_thich": "Kết quả gắn kết mạng chỉ thị EPS only hoặc combined EPS/IMSI attach.", "ts": "TS 24.301 §9.9.3.10"},
            {"ten": "T3412 value", "giai_thich": "Giá trị bộ đếm chu kỳ cập nhật vùng theo dõi định kỳ Periodic TAU timer.", "ts": "TS 24.301 §9.9.3.16"},
            {"ten": "TAI list", "giai_thich": "Danh sách vùng theo dõi mà thiết bị được phép di chuyển tự do.", "ts": "TS 24.301 §9.9.3.33"},
            {"ten": "ESM message container", "giai_thich": "Container chứa gói tin Activate Default EPS Bearer Context Request.", "ts": "TS 24.301 §9.9.3.8"}
        ]
    },
    202: {
        "giai_thich": "Bản tin EPS NAS Activate Default EPS Bearer Context Request do MME gửi lồng trong Attach Accept để cấu hình kênh mang mặc định; cấp địa chỉ IP (PDN Address) và thông số QoS.",
        "ies": [
            {"ten": "EPS QoS", "giai_thich": "Chất lượng dịch vụ của kênh mang mặc định gồm QCI và ARP.", "ts": "TS 24.301 §9.9.4.3"},
            {"ten": "Access point name", "giai_thich": "Tên điểm truy cập mạng dữ liệu được cấp phát.", "ts": "TS 24.301 §9.9.4.1"},
            {"ten": "PDN address", "giai_thich": "Địa chỉ IP (IPv4 hoặc IPv6) cấp phát cho thiết bị kết nối Internet.", "ts": "TS 24.301 §9.9.4.9"}
        ]
    },
    203: {
        "giai_thich": "Bản tin LTE RRCConnectionReconfiguration do eNB phát tới UE để thiết lập kênh mang dữ liệu vô tuyến DRB1 và chở bản tin Attach Accept xuống tầng NAS của UE.",
        "ies": [
            {"ten": "radioResourceConfigDedicated", "giai_thich": "Cấu hình tài nguyên vô tuyến chuyên dụng cho kênh mang dữ liệu DRB1.", "ts": "TS 36.331 §6.3.2"}
        ]
    },
    204: {
        "giai_thich": "Bản tin LTE RRCConnectionReconfigurationComplete do UE gửi lên eNB xác nhận đã thiết lập thành công kênh mang dữ liệu DRB1 trên giao diện vô tuyến Uu.",
        "ies": [
            {"ten": "rrc-TransactionIdentifier", "giai_thich": "Chỉ số phiên nhận diện phản hồi của bản tin tái cấu hình.", "ts": "TS 36.331 §6.2.2"}
        ]
    },
    205: {
        "giai_thich": "Bản tin S1AP InitialContextSetupResponse do eNB gửi trả lời MME thông báo đã hoàn tất thiết lập ngữ cảnh vô tuyến thành công và cấp GTP-TEID đường xuống của eNB cho SGW.",
        "ies": [
            {"ten": "MME UE S1AP ID", "giai_thich": "Định danh UE phía MME.", "ts": "TS 36.413 §9.2.3.3"},
            {"ten": "eNB UE S1AP ID", "giai_thich": "Định danh UE phía eNB.", "ts": "TS 36.413 §9.2.3.4"},
            {"ten": "E-RAB Setup List", "giai_thich": "Danh sách các kênh mang E-RAB đã thiết lập kèm điểm cuối S1-U eNB.", "ts": "TS 36.413 §9.2.1.2"}
        ]
    },
    206: {
        "giai_thich": "Bản tin EPS NAS Attach Complete do UE gửi lên MME xác nhận đã kích hoạt thành công kênh mang mặc định; kết thúc toàn bộ thủ tục đăng nhập mạng 4G.",
        "ies": [
            {"ten": "ESM message container", "giai_thich": "Container chứa gói tin Activate Default EPS Bearer Context Accept.", "ts": "TS 24.301 §9.9.3.8"}
        ]
    },
    207: {
        "giai_thich": "Bản tin EPS NAS Activate Default EPS Bearer Context Accept do UE gửi lồng trong Attach Complete để xác nhận đã tiếp nhận kênh mang dữ liệu mặc định thành công.",
        "ies": [
            {"ten": "EPS QoS", "giai_thich": "Chất lượng dịch vụ của kênh mang được UE chấp thuận.", "ts": "TS 24.301 §9.9.4.3"}
        ]
    },
    208: {
        "giai_thich": "Bản tin GTPv2-C Modify Bearer Request do MME gửi sang SGW cập nhật thông tin điểm cuối đường hầm S1-U của eNB để SGW bắt đầu chuyển tiếp dữ liệu đường xuống tới trạm gốc.",
        "ies": [
            {"ten": "Bearer Context to be modified", "giai_thich": "Chứa định danh EPS Bearer ID và thông số S1-U eNB F-TEID.", "ts": "TS 29.274 §8.28"}
        ]
    },
    209: {
        "giai_thich": "Bản tin GTPv2-C Modify Bearer Response do SGW gửi trả lời MME xác nhận đã hoàn tất kết nối đường truyền hai chiều mặt phẳng người dùng S1-U.",
        "ies": [
            {"ten": "Cause", "giai_thich": "Mã nguyên nhân xác nhận thành công Request accepted (16).", "ts": "TS 29.274 §8.4"},
            {"ten": "Bearer Context modified", "giai_thich": "Ngữ cảnh kênh mang đã cập nhật thành công.", "ts": "TS 29.274 §8.28"}
        ]
    },
    210: {
        "giai_thich": "Bản tin S1AP UEContextReleaseRequest do eNB gửi sang MME yêu cầu giải phóng ngữ cảnh vô tuyến do UE không có lưu lượng truyền dẫn trong thời gian dài (Inactivity).",
        "ies": [
            {"ten": "MME UE S1AP ID", "giai_thich": "Định danh UE phía MME.", "ts": "TS 36.413 §9.2.3.3"},
            {"ten": "eNB UE S1AP ID", "giai_thich": "Định danh UE phía eNB.", "ts": "TS 36.413 §9.2.3.4"},
            {"ten": "Cause", "giai_thich": "Nguyên nhân yêu cầu giải phóng (User Inactivity).", "ts": "TS 36.413 §9.2.1.3"}
        ]
    },
    211: {
        "giai_thich": "Bản tin GTPv2-C Release Access Bearers Request do MME gửi sang SGW yêu cầu xóa thông tin đường hầm S1-U của trạm eNB khi UE chuyển về trạng thái nghỉ ECM-IDLE.",
        "ies": [
            {"ten": "Node Type", "giai_thich": "Loại nút mạng khởi xướng yêu cầu giải phóng (MME).", "ts": "TS 29.274 §8.34"}
        ]
    },
    212: {
        "giai_thich": "Bản tin GTPv2-C Release Access Bearers Response do SGW gửi trả lời MME xác nhận đã ngắt đường hầm vô tuyến và chuyển sang chế độ đệm gói tin khi có dữ liệu đến.",
        "ies": [
            {"ten": "Cause", "giai_thich": "Mã nguyên nhân xác nhận giải phóng thành công (Request accepted).", "ts": "TS 29.274 §8.4"}
        ]
    },
    213: {
        "giai_thich": "Bản tin S1AP UEContextReleaseCommand do MME gửi xuống eNB chỉ thị giải phóng kết nối vô tuyến của UE và đưa thiết bị về trạng thái nghỉ ECM-IDLE.",
        "ies": [
            {"ten": "UE S1AP ID pair", "giai_thich": "Cặp định danh gồm MME UE S1AP ID và eNB UE S1AP ID.", "ts": "TS 36.413 §9.2.3.1"},
            {"ten": "Cause", "giai_thich": "Nguyên nhân giải phóng ngữ cảnh kết nối.", "ts": "TS 36.413 §9.2.1.3"}
        ]
    },
    214: {
        "giai_thich": "Bản tin LTE RRCConnectionRelease do eNB phát xuống UE trên SRB1 điều khiển giải phóng kết nối vô tuyến RRC và đưa UE chuyển về trạng thái RRC_IDLE.",
        "ies": [
            {"ten": "releaseCause", "giai_thich": "Nguyên nhân giải phóng kết nối (other, normal).", "ts": "TS 36.331 §6.2.2"}
        ]
    },
    215: {
        "giai_thich": "Bản tin S1AP UEContextReleaseComplete do eNB gửi lên MME xác nhận đã giải phóng toàn bộ tài nguyên vô tuyến của UE thành công.",
        "ies": [
            {"ten": "MME UE S1AP ID", "giai_thich": "Định danh UE phía MME.", "ts": "TS 36.413 §9.2.3.3"},
            {"ten": "eNB UE S1AP ID", "giai_thich": "Định danh UE phía eNB.", "ts": "TS 36.413 §9.2.3.4"}
        ]
    }
}
