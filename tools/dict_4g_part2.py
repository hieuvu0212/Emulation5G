# tools/dict_4g_part2.py
# 4G LTE Message dictionary entries: STT 216 to 285

ENTRIES_4G_PART2 = {
    216: {
        "giai_thich": "Bản tin GTPv2-C Downlink Data Notification (DDN) do SGW gửi sang MME khi nhận được gói tin dữ liệu người dùng nhưng đường hầm S1-U đang bị ngắt kết nối.",
        "ies": [
            {"ten": "Cause", "giai_thich": "Mã nguyên nhân kích hoạt thông báo dữ liệu đường xuống.", "ts": "TS 29.274 §8.4"},
            {"ten": "EPS Bearer ID", "giai_thich": "Định danh kênh mang dữ liệu có gói tin đang chờ gửi.", "ts": "TS 29.274 §8.8"}
        ]
    },
    217: {
        "giai_thich": "Bản tin GTPv2-C Downlink Data Notification Acknowledge do MME gửi trả lời SGW xác nhận đã tiếp nhận thông báo và chuẩn bị kích hoạt thủ tục tìm gọi thiết bị.",
        "ies": [
            {"ten": "Cause", "giai_thich": "Mã nguyên nhân chấp nhận thông báo (Request accepted).", "ts": "TS 29.274 §8.4"}
        ]
    },
    218: {
        "giai_thich": "Bản tin S1AP Paging do MME phát xuống các trạm eNB trong danh sách vùng theo dõi TAI List để kích hoạt phát sóng tìm gọi thiết bị qua sóng vô tuyến.",
        "ies": [
            {"ten": "UE Paging Identity", "giai_thich": "Định danh tìm gọi S-TMSI của thiết bị cần kết nối.", "ts": "TS 36.413 §9.2.3.10"},
            {"ten": "TAI List", "giai_thich": "Danh sách các vùng theo dõi cần phát sóng tìm gọi.", "ts": "TS 36.413 §9.2.3.16"}
        ]
    },
    219: {
        "giai_thich": "Bản tin LTE RRC Paging do eNB phát qua kênh PCCH tới các UE đang ở trạng thái RRC_IDLE trong khung thời gian Paging Frame tương ứng.",
        "ies": [
            {"ten": "pagingRecordList", "giai_thich": "Danh sách các bản ghi tìm gọi chứa ue-Identity của các thuê bao.", "ts": "TS 36.331 §6.3.6"}
        ]
    },
    220: {
        "giai_thich": "Bản tin EPS NAS Service Request do UE gửi lên MME khi có nhu cầu truyền dữ liệu người dùng hoặc phản hồi sau khi nhận tin nhắn tìm gọi Paging; được bảo vệ bằng mã Short MAC.",
        "ies": [
            {"ten": "KSI and sequence number", "giai_thich": "Chỉ số tập khóa bảo mật và số đếm gói tin NAS.", "ts": "TS 24.301 §9.9.3.22"},
            {"ten": "Short MAC", "giai_thich": "Mã xác thực toàn vẹn 16 bit rút gọn bảo vệ yêu cầu dịch vụ.", "ts": "TS 24.301 §9.9.3.28"}
        ]
    },
    221: {
        "giai_thich": "Bản tin EPS NAS Tracking Area Update Request (Periodic Update) do UE gửi định kỳ theo timer T3412 để báo cáo với MME thiết bị vẫn đang kết nối mạng.",
        "ies": [
            {"ten": "EPS update type", "giai_thich": "Loại cập nhật chỉ thị định kỳ periodic updating.", "ts": "TS 24.301 §9.9.3.14"},
            {"ten": "NAS key set identifier", "giai_thich": "Chỉ số tập khóa bảo mật NAS hiện hành.", "ts": "TS 24.301 §9.9.3.21"},
            {"ten": "Old GUTI", "giai_thich": "Định danh GUTI cũ mà mạng đã cấp phát cho thiết bị.", "ts": "TS 24.301 §9.9.3.12"}
        ]
    },
    222: {
        "giai_thich": "Bản tin EPS NAS Tracking Area Update Request (Mobility Update) do UE gửi khi di chuyển sang vùng theo dõi Tracking Area mới nằm ngoài danh sách TAI List hiện có.",
        "ies": [
            {"ten": "EPS update type", "giai_thich": "Loại cập nhật chỉ thị di động mobility updating.", "ts": "TS 24.301 §9.9.3.14"},
            {"ten": "NAS key set identifier", "giai_thich": "Chỉ số tập khóa bảo mật NAS.", "ts": "TS 24.301 §9.9.3.21"},
            {"ten": "Old GUTI", "giai_thich": "Định danh GUTI thiết bị đang sử dụng.", "ts": "TS 24.301 §9.9.3.12"}
        ]
    },
    223: {
        "giai_thich": "Bản tin EPS NAS Tracking Area Update Accept do MME gửi trả UE chấp thuận cập nhật vùng theo dõi; cấp phát danh sách TAI List mới và số GUTI mới nếu có.",
        "ies": [
            {"ten": "EPS update result", "giai_thich": "Kết quả cập nhật chỉ thị thành công (TA updated).", "ts": "TS 24.301 §9.9.3.13"},
            {"ten": "T3412 value", "giai_thich": "Chu kỳ timer cập nhật vùng theo dõi định kỳ mới.", "ts": "TS 24.301 §9.9.3.16"}
        ]
    },
    224: {
        "giai_thich": "Bản tin EPS NAS Tracking Area Update Complete do UE gửi xác nhận đã nhận GUTI mới thành công, kết thúc thủ tục cập nhật vùng theo dõi.",
        "ies": [
            {"ten": "Tracking area update complete message identity", "giai_thich": "Định danh bản tin hoàn tất cập nhật vùng theo dõi.", "ts": "TS 24.301 §8.2.27"}
        ]
    },
    225: {
        "giai_thich": "Bản tin GTPv2-C S10 Context Request do MME mới gửi sang MME cũ qua giao diện S10 để yêu cầu chuyển giao ngữ cảnh an ninh và kênh mang của UE khi đổi MME phục vụ.",
        "ies": [
            {"ten": "IMSI", "giai_thich": "Định danh thuê bao di động quốc tế của thiết bị.", "ts": "TS 29.274 §8.3"},
            {"ten": "S10 MME F-TEID", "giai_thich": "Địa chỉ IP và TEID mặt phẳng điều khiển của MME mới trên giao diện S10.", "ts": "TS 29.274 §8.22"}
        ]
    },
    226: {
        "giai_thich": "Bản tin GTPv2-C S10 Context Response do MME cũ gửi trả MME mới cung cấp toàn bộ hồ sơ ngữ cảnh MM Context (khóa K_ASME, vector) và thông tin kênh mang EPS Bearer.",
        "ies": [
            {"ten": "Cause", "giai_thich": "Mã nguyên nhân chấp nhận chuyển giao ngữ cảnh (Request accepted).", "ts": "TS 29.274 §8.4"},
            {"ten": "MM Context", "giai_thich": "Ngữ cảnh quản lý di động chứa khóa K_ASME và thông số an ninh.", "ts": "TS 29.274 §8.29"}
        ]
    },
    227: {
        "giai_thich": "Bản tin GTPv2-C S10 Context Acknowledge do MME mới gửi trả MME cũ xác nhận đã tiếp nhận thành công ngữ cảnh thuê bao, cho phép MME cũ giải phóng tài nguyên.",
        "ies": [
            {"ten": "Cause", "giai_thich": "Mã nguyên nhân xác nhận thành công.", "ts": "TS 29.274 §8.4"}
        ]
    },
    228: {
        "giai_thich": "Bản tin EPS NAS Detach Request (loại switch-off) do UE gửi khi người dùng chủ động tắt máy; mạng lõi giải phóng kết nối ngay mà không cần gửi phản hồi.",
        "ies": [
            {"ten": "Detach type", "giai_thich": "Loại ngắt kết nối chỉ thị tắt nguồn thiết bị (switch-off).", "ts": "TS 24.301 §9.9.3.7"},
            {"ten": "EPS mobile identity", "giai_thich": "Định danh GUTI của thiết bị tắt nguồn.", "ts": "TS 24.301 §9.9.3.12"}
        ]
    },
    229: {
        "giai_thich": "Bản tin EPS NAS Detach Request (loại thông thường) do UE gửi yêu cầu ngắt kết nối khi tắt dữ liệu di động; mạng cần trả lời bằng bản tin Detach Accept.",
        "ies": [
            {"ten": "Detach type", "giai_thich": "Loại ngắt kết nối bình thường (normal detach).", "ts": "TS 24.301 §9.9.3.7"},
            {"ten": "EPS mobile identity", "giai_thich": "Định danh GUTI của thuê bao.", "ts": "TS 24.301 §9.9.3.12"}
        ]
    },
    230: {
        "giai_thich": "Bản tin EPS NAS Detach Accept do MME gửi trả UE xác nhận đã xóa bỏ toàn bộ ngữ cảnh kết nối của thuê bao khỏi mạng lõi 4G.",
        "ies": [
            {"ten": "Detach accept message identity", "giai_thich": "Định danh bản tin chấp thuận ngắt kết nối.", "ts": "TS 24.301 §8.2.10.1"}
        ]
    },
    231: {
        "giai_thich": "Bản tin LTE RRCConnectionReconfiguration mang cấu hình đo kiểm measConfig để thiết lập các sự kiện đo lường vô tuyến chất lượng các ô lân cận cho UE.",
        "ies": [
            {"ten": "measConfig", "giai_thich": "Cấu hình đo kiểm gồm đối tượng đo measObject, cấu hình báo cáo reportConfig và định danh measId.", "ts": "TS 36.331 §6.3.5"}
        ]
    },
    232: {
        "giai_thich": "Bản tin LTE MeasurementReport gửi từ UE lên eNB báo cáo sự kiện A3 khi một ô lân cận tốt hơn ô phục vụ một giá trị offset, kích hoạt thủ tục chuyển giao 4G.",
        "ies": [
            {"ten": "measResults", "giai_thich": "Kết quả đo chi tiết gồm mức RSRP/RSRQ của ô phục vụ và ô lân cận đạt chuẩn.", "ts": "TS 36.331 §6.3.5"}
        ]
    },
    233: {
        "giai_thich": "Cấu hình khoảng trống đo kiểm Measurement Gap Pattern do eNB cấp phát để UE tạm ngừng thu phát sóng ô phục vụ để đo đạc các tần số khác hoặc hệ thống khác.",
        "ies": [
            {"ten": "measGapConfig", "giai_thich": "Cấu hình chu kỳ gap gp0 (40 ms) hoặc gp1 (80 ms) với độ dài khoảng trống 6 ms.", "ts": "TS 36.133 §8.1.2"}
        ]
    },
    234: {
        "giai_thich": "Bản tin X2AP HandoverRequest do eNB nguồn gửi sang eNB đích qua giao diện X2 để yêu cầu chuẩn bị tài nguyên tiếp nhận chuyển giao nhanh mức trạm gốc.",
        "ies": [
            {"ten": "Old eNB UE X2AP ID", "giai_thich": "Định danh kết nối UE phía trạm eNB nguồn.", "ts": "TS 36.423 §9.2.1"},
            {"ten": "Cause", "giai_thich": "Nguyên nhân chuyển giao mạng vô tuyến.", "ts": "TS 36.423 §9.2.6"},
            {"ten": "Target Cell ID", "giai_thich": "Định danh ô mạng mục tiêu tiếp nhận UE.", "ts": "TS 36.423 §9.2.14"},
            {"ten": "GUMMEI", "giai_thich": "Định danh toàn cầu của nút MME đang phục vụ thuê bao.", "ts": "TS 36.423 §9.2.16"},
            {"ten": "UE Context Information", "giai_thich": "Ngữ cảnh thuê bao chứa thông tin kênh mang E-RAB và bối cảnh an ninh AS.", "ts": "TS 36.423 §9.2.10"}
        ]
    },
    235: {
        "giai_thich": "Bản tin X2AP HandoverRequestAcknowledge do eNB đích gửi trả eNB nguồn thông báo đã chuẩn bị tài nguyên xong và gửi kèm lệnh chuyển giao vô tuyến cho UE.",
        "ies": [
            {"ten": "Old eNB UE X2AP ID", "giai_thich": "Định danh UE phía trạm nguồn.", "ts": "TS 36.423 §9.2.1"},
            {"ten": "New eNB UE X2AP ID", "giai_thich": "Định danh UE mới cấp phát tại trạm đích.", "ts": "TS 36.423 §9.2.2"},
            {"ten": "E-RABs Admitted List", "giai_thich": "Danh sách các kênh mang E-RAB được trạm đích chấp thuận tiếp nhận.", "ts": "TS 36.423 §9.2.8"},
            {"ten": "Target eNB To Source eNB Transparent Container", "giai_thich": "Container chứa lệnh chuyển giao RRC chuyển về cho UE.", "ts": "TS 36.423 §9.2.33"}
        ]
    },
    236: {
        "giai_thich": "Bản tin RRCConnectionReconfiguration mang phần tử mobilityControlInfo chỉ thị UE ngắt sóng ô cũ và đồng bộ sang ô mạng trạm đích trong thủ tục chuyển giao.",
        "ies": [
            {"ten": "mobilityControlInfo", "giai_thich": "Cấu hình chuyển giao gồm C-RNTI mới, cấu hình RACH chuyên dụng và tần số cell đích.", "ts": "TS 36.331 §6.3.2"}
        ]
    },
    237: {
        "giai_thich": "Bản tin RRCConnectionReconfigurationComplete do UE gửi lên trạm eNB đích sau khi truy cập ngẫu nhiên thành công, hoàn tất quá trình chuyển vùng vô tuyến.",
        "ies": [
            {"ten": "rrc-TransactionIdentifier", "giai_thich": "Chỉ số phiên nhận diện phản hồi hoàn tất cấu hình chuyển giao.", "ts": "TS 36.331 §6.2.2"}
        ]
    },
    238: {
        "giai_thich": "Bản tin X2AP SNStatusTransfer do eNB nguồn gửi sang eNB đích để chuyển giao số thứ tự gói tin PDCP (SN và HFN) để trạm đích tiếp tục truyền dẫn không mất gói.",
        "ies": [
            {"ten": "Old eNB UE X2AP ID", "giai_thich": "Định danh kết nối UE tại trạm nguồn.", "ts": "TS 36.423 §9.2.1"},
            {"ten": "New eNB UE X2AP ID", "giai_thich": "Định danh kết nối UE tại trạm đích.", "ts": "TS 36.423 §9.2.2"},
            {"ten": "E-RABs Subject to Status Transfer List", "giai_thich": "Danh sách kênh mang kèm trạng thái số thứ tự PDCP truyền nhận.", "ts": "TS 36.423 §9.2.19"}
        ]
    },
    239: {
        "giai_thich": "Bản tin S1AP PathSwitchRequest do eNB đích gửi lên MME yêu cầu chuyển hướng đường hầm dữ liệu đường xuống S1-U từ eNB nguồn sang eNB đích.",
        "ies": [
            {"ten": "eNB UE S1AP ID", "giai_thich": "Định danh UE tại trạm eNB đích.", "ts": "TS 36.413 §9.2.3.4"},
            {"ten": "E-RAB to Be Switched in DL List", "giai_thich": "Danh sách kênh mang E-RAB cần chuyển hướng đường truyền GTP-U.", "ts": "TS 36.413 §9.2.1.9"},
            {"ten": "TAI", "giai_thich": "Mã vùng theo dõi tại ô mạng mới.", "ts": "TS 36.413 §9.2.3.16"},
            {"ten": "E-UTRAN CGI", "giai_thich": "Định danh ô mạng toàn cầu của cell đích.", "ts": "TS 36.413 §9.2.1.37"}
        ]
    },
    240: {
        "giai_thich": "Bản tin S1AP PathSwitchRequestAcknowledge do MME gửi trả eNB đích xác nhận mạng lõi EPC đã chuyển đường truyền dữ liệu người dùng thành công.",
        "ies": [
            {"ten": "MME UE S1AP ID", "giai_thich": "Định danh UE phía MME.", "ts": "TS 36.413 §9.2.3.3"},
            {"ten": "eNB UE S1AP ID", "giai_thich": "Định danh UE phía trạm đích.", "ts": "TS 36.413 §9.2.3.4"},
            {"ten": "Security Context", "giai_thich": "Bối cảnh an ninh cập nhật chỉ số NCC để tính khóa K_eNB mới.", "ts": "TS 36.413 §9.2.1.42"}
        ]
    },
    241: {
        "giai_thich": "Bản tin X2AP UEContextRelease do eNB đích gửi sang eNB nguồn thông báo chuyển giao đã thành công hoàn toàn, yêu cầu trạm nguồn giải phóng ngữ cảnh UE.",
        "ies": [
            {"ten": "Old eNB UE X2AP ID", "giai_thich": "Định danh UE tại trạm nguồn.", "ts": "TS 36.423 §9.2.1"},
            {"ten": "New eNB UE X2AP ID", "giai_thich": "Định danh UE tại trạm đích.", "ts": "TS 36.423 §9.2.2"}
        ]
    },
    242: {
        "giai_thich": "Bản tin S1AP HandoverRequired do eNB nguồn gửi lên MME yêu cầu chuyển giao qua mạng lõi (S1-based Handover) khi không có giao diện X2 kết nối trực tiếp.",
        "ies": [
            {"ten": "MME UE S1AP ID", "giai_thich": "Định danh UE phía MME.", "ts": "TS 36.413 §9.2.3.3"},
            {"ten": "eNB UE S1AP ID", "giai_thich": "Định danh UE phía eNB nguồn.", "ts": "TS 36.413 §9.2.3.4"},
            {"ten": "Handover Type", "giai_thich": "Loại hình chuyển giao nội bộ LTE qua liên kết S1.", "ts": "TS 36.413 §9.2.1.13"},
            {"ten": "Cause", "giai_thich": "Nguyên nhân kích hoạt chuyển giao do sóng vô tuyến.", "ts": "TS 36.413 §9.2.1.3"},
            {"ten": "Target ID", "giai_thich": "Định danh trạm gốc eNB mục tiêu tiếp nhận.", "ts": "TS 36.413 §9.2.1.6"},
            {"ten": "Source to Target Transparent Container", "giai_thich": "Container chứa cấu hình RRC chuyển tiếp tới trạm đích.", "ts": "TS 36.413 §9.2.1.56"}
        ]
    },
    243: {
        "giai_thich": "Bản tin S1AP HandoverRequest do MME gửi sang eNB đích yêu cầu chuẩn bị tài nguyên tiếp nhận UE trong thủ tục chuyển giao qua mạng lõi S1.",
        "ies": [
            {"ten": "MME UE S1AP ID", "giai_thich": "Định danh UE phía MME.", "ts": "TS 36.413 §9.2.3.3"},
            {"ten": "Handover Type", "giai_thich": "Loại chuyển giao điều phối bởi MME.", "ts": "TS 36.413 §9.2.1.13"},
            {"ten": "Cause", "giai_thich": "Nguyên nhân chuyển giao tiếp nhận.", "ts": "TS 36.413 §9.2.1.3"},
            {"ten": "UE Aggregate Maximum Bit Rate", "giai_thich": "Tốc độ bit tối đa gộp của thuê bao.", "ts": "TS 36.413 §9.2.1.20"},
            {"ten": "E-RAB to Be Setup List", "giai_thich": "Danh sách kênh mang cần thiết lập tại trạm đích.", "ts": "TS 36.413 §9.2.1.1"},
            {"ten": "Source to Target Transparent Container", "giai_thich": "Container chứa ngữ cảnh RRC trạm nguồn.", "ts": "TS 36.413 §9.2.1.56"}
        ]
    },
    244: {
        "giai_thich": "Bản tin S1AP HandoverRequestAcknowledge do eNB đích trả lời MME xác nhận đã cấp phát tài nguyên thành công kèm lệnh chuyển tiếp gửi xuống UE.",
        "ies": [
            {"ten": "MME UE S1AP ID", "giai_thich": "Định danh UE phía MME.", "ts": "TS 36.413 §9.2.3.3"},
            {"ten": "eNB UE S1AP ID", "giai_thich": "Định danh UE mới tại trạm đích.", "ts": "TS 36.413 §9.2.3.4"},
            {"ten": "E-RABs Admitted List", "giai_thich": "Danh sách các kênh mang E-RAB được chấp thuận tiếp nhận.", "ts": "TS 36.413 §9.2.1.2"},
            {"ten": "Target to Source Transparent Container", "giai_thich": "Container chứa lệnh chuyển giao RRC chuyển về cho UE.", "ts": "TS 36.413 §9.2.1.57"}
        ]
    },
    245: {
        "giai_thich": "Bản tin S1AP HandoverCommand do MME gửi xuống eNB nguồn chuyển tiếp lệnh chuyển giao từ trạm đích, yêu cầu điều khiển UE đổi sang cell mới.",
        "ies": [
            {"ten": "MME UE S1AP ID", "giai_thich": "Định danh UE phía MME.", "ts": "TS 36.413 §9.2.3.3"},
            {"ten": "eNB UE S1AP ID", "giai_thich": "Định danh UE phía eNB nguồn.", "ts": "TS 36.413 §9.2.3.4"},
            {"ten": "Handover Type", "giai_thich": "Loại hình chuyển giao.", "ts": "TS 36.413 §9.2.1.13"},
            {"ten": "Target to Source Transparent Container", "giai_thich": "Container chứa lệnh chuyển giao gửi xuống UE.", "ts": "TS 36.413 §9.2.1.57"}
        ]
    },
    246: {
        "giai_thich": "Bản tin S1AP eNBStatusTransfer do eNB nguồn gửi lên MME chuyển tiếp trạng thái số đếm gói PDCP khi không có liên kết trực tiếp X2.",
        "ies": [
            {"ten": "MME UE S1AP ID", "giai_thich": "Định danh UE phía MME.", "ts": "TS 36.413 §9.2.3.3"},
            {"ten": "eNB UE S1AP ID", "giai_thich": "Định danh UE phía eNB nguồn.", "ts": "TS 36.413 §9.2.3.4"},
            {"ten": "eNB Status Transfer Transparent Container", "giai_thich": "Container đóng gói số đếm PDCP SN và HFN.", "ts": "TS 36.413 §9.2.1.31"}
        ]
    },
    247: {
        "giai_thich": "Bản tin S1AP MMEStatusTransfer do MME chuyển tiếp trạng thái số đếm gói PDCP tới trạm eNB đích để trạm đích không phát trùng gói.",
        "ies": [
            {"ten": "MME UE S1AP ID", "giai_thich": "Định danh UE phía MME.", "ts": "TS 36.413 §9.2.3.3"},
            {"ten": "eNB UE S1AP ID", "giai_thich": "Định danh UE phía eNB đích.", "ts": "TS 36.413 §9.2.3.4"},
            {"ten": "eNB Status Transfer Transparent Container", "giai_thich": "Container chứa thông số trạng thái PDCP.", "ts": "TS 36.413 §9.2.1.31"}
        ]
    },
    248: {
        "giai_thich": "Bản tin S1AP HandoverNotify do eNB đích gửi lên MME báo cáo UE đã truy cập thành công vào ô mạng mới, hoàn tất thủ tục chuyển giao S1.",
        "ies": [
            {"ten": "MME UE S1AP ID", "giai_thich": "Định danh UE phía MME.", "ts": "TS 36.413 §9.2.3.3"},
            {"ten": "eNB UE S1AP ID", "giai_thich": "Định danh UE tại trạm đích.", "ts": "TS 36.413 §9.2.3.4"},
            {"ten": "TAI", "giai_thich": "Vùng theo dõi mới tại trạm đích.", "ts": "TS 36.413 §9.2.3.16"},
            {"ten": "E-UTRAN CGI", "giai_thich": "Định danh ô mạng toàn cầu của cell đích.", "ts": "TS 36.413 §9.2.1.37"}
        ]
    },
    249: {
        "giai_thich": "Bản tin SIP REGISTER ban đầu do UE gửi qua kênh mang mặc định LTE tới IMS P-CSCF để khởi tạo thủ tục đăng ký thuê bao dịch vụ thoại VoLTE.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Tiêu đề SIP gồm Request-URI, From, To, Contact, Call-ID, CSeq và Authorization.", "ts": "", "can_kiem": True}
        ]
    },
    250: {
        "giai_thich": "Bản tin SIP 401 Unauthorized do IMS Core gửi trả UE chứa thách đố xác thực IMS-AKA (tiêu đề WWW-Authenticate mang nonce và opaque).",
        "ies": [
            {"ten": "parameters", "giai_thich": "Tiêu đề WWW-Authenticate chứa thách đố xác thực IMS-AKA.", "ts": "", "can_kiem": True}
        ]
    },
    251: {
        "giai_thich": "Bản tin SIP REGISTER thứ hai do UE gửi tới IMS Core mang tiêu đề Authorization chứa chuỗi phản hồi xác thực digest response tính từ thẻ SIM.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Tiêu đề Authorization chứa giá trị phản hồi xác thực người dùng.", "ts": "", "can_kiem": True}
        ]
    },
    252: {
        "giai_thich": "Bản tin SIP 200 OK do IMS Core gửi trả UE xác nhận quá trình đăng ký dịch vụ thoại VoLTE thành công.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Thời hạn đăng ký hợp lệ trong tiêu đề Contact và Service-Route.", "ts": "", "can_kiem": True}
        ]
    },
    253: {
        "giai_thich": "Bản tin SIP INVITE do UE phát đi để thiết lập cuộc gọi thoại VoLTE; mang mô tả phiên SDP yêu cầu mạng cấp kênh mang thoại chuyên dụng QCI 1.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Nội dung mô tả phiên truyền thông SDP gồm codec thoại AMR và địa chỉ RTP.", "ts": "", "can_kiem": True}
        ]
    },
    254: {
        "giai_thich": "Bản tin Diameter Rx AA-Request (AAR) do P-CSCF gửi sang PCRF để thông báo luồng truyền thông thoại mới và yêu cầu thiết lập quy tắc chính sách QoS tương ứng.",
        "ies": [
            {"ten": "Session-Id", "giai_thich": "Định danh phiên Diameter Rx toàn cầu duy nhất.", "ts": "RFC 6733 §8.8"},
            {"ten": "Auth-Application-Id", "giai_thich": "Định danh ứng dụng Diameter Rx (16777236).", "ts": "RFC 6733 §6.7"},
            {"ten": "Origin-Host", "giai_thich": "Tên định danh nút máy chủ P-CSCF gửi yêu cầu.", "ts": "RFC 6733 §6.3"},
            {"ten": "Origin-Realm", "giai_thich": "Miền Diameter của mạng phục vụ P-CSCF.", "ts": "RFC 6733 §6.4"},
            {"ten": "Destination-Realm", "giai_thich": "Miền Diameter đích của nút chính sách PCRF.", "ts": "RFC 6733 §6.6"},
            {"ten": "Media-Component-Description", "giai_thich": "Mô tả luồng truyền thông âm thanh yêu cầu đảm bảo băng thông QoS.", "ts": "TS 29.214 §5.3.8"}
        ]
    },
    255: {
        "giai_thich": "Bản tin Diameter Rx AA-Answer (AAA) do PCRF trả lời P-CSCF xác nhận đã ghi nhận yêu cầu chính sách dịch vụ thoại thành công.",
        "ies": [
            {"ten": "Session-Id", "giai_thich": "Định danh phiên giao dịch đối ứng với AAR.", "ts": "RFC 6733 §8.8"},
            {"ten": "Auth-Application-Id", "giai_thich": "Định danh ứng dụng Diameter Rx.", "ts": "RFC 6733 §6.7"},
            {"ten": "Origin-Host", "giai_thich": "Tên định danh nút PCRF phản hồi.", "ts": "RFC 6733 §6.3"},
            {"ten": "Origin-Realm", "giai_thich": "Miền Diameter của máy chủ PCRF.", "ts": "RFC 6733 §6.4"},
            {"ten": "Result-Code", "giai_thich": "Mã kết quả xử lý thành công DIAMETER_SUCCESS (2001).", "ts": "RFC 6733 §7.1"}
        ]
    },
    256: {
        "giai_thich": "Bản tin Diameter Gx Re-Auth-Request (RAR) do PCRF chủ động gửi sang PGW qua giao diện Gx để cài đặt quy tắc tính cước và chất lượng dịch vụ QoS (QCI 1) cho cuộc gọi thoại.",
        "ies": [
            {"ten": "Session-Id", "giai_thich": "Định danh phiên Diameter Gx duy nhất toàn cầu.", "ts": "RFC 6733 §8.8"},
            {"ten": "Auth-Application-Id", "giai_thich": "Định danh ứng dụng Diameter Gx (16777238).", "ts": "RFC 6733 §6.7"},
            {"ten": "Origin-Host", "giai_thich": "Tên định danh nút PCRF khởi xướng yêu cầu.", "ts": "RFC 6733 §6.3"},
            {"ten": "Origin-Realm", "giai_thich": "Miền Diameter của nút PCRF.", "ts": "RFC 6733 §6.4"},
            {"ten": "Destination-Realm", "giai_thich": "Miền Diameter đích của PGW.", "ts": "RFC 6733 §6.6"},
            {"ten": "Destination-Host", "giai_thich": "Tên định danh máy chủ PGW tiếp nhận.", "ts": "RFC 6733 §6.5"},
            {"ten": "Re-Auth-Request-Type", "giai_thich": "Loại xác thực lại chỉ thị AUTHORIZE_ONLY.", "ts": "TS 29.212 §5.3.7"},
            {"ten": "Charging-Rule-Install", "giai_thich": "Quy tắc cài đặt chính sách cước và mức QoS QCI 1 cho luồng thoại.", "ts": "TS 29.212 §5.3.2"}
        ]
    },
    257: {
        "giai_thich": "Bản tin Diameter Gx Re-Auth-Answer (RAA) do PGW gửi trả lời PCRF xác nhận đã tiếp nhận quy tắc chính sách QoS thoại thành công.",
        "ies": [
            {"ten": "Session-Id", "giai_thich": "Định danh phiên Diameter đối ứng với RAR.", "ts": "RFC 6733 §8.8"},
            {"ten": "Origin-Host", "giai_thich": "Tên định danh nút PGW gửi phản hồi.", "ts": "RFC 6733 §6.3"},
            {"ten": "Origin-Realm", "giai_thich": "Miền Diameter của PGW.", "ts": "RFC 6733 §6.4"},
            {"ten": "Result-Code", "giai_thich": "Mã kết quả thành công DIAMETER_SUCCESS (2001).", "ts": "RFC 6733 §7.1"}
        ]
    },
    258: {
        "giai_thich": "Bản tin GTPv2-C Create Bearer Request do PGW/SGW gửi sang MME yêu cầu thiết lập kênh mang chuyên dụng Dedicated Bearer (QCI 1) phục vụ truyền luồng âm thanh VoLTE.",
        "ies": [
            {"ten": "Bearer Context to be created", "giai_thich": "Ngữ cảnh kênh mang gồm EPS Bearer ID, QoS (QCI 1), TFT và S1-U SGW F-TEID.", "ts": "TS 29.274 §8.28"}
        ]
    },
    259: {
        "giai_thich": "Bản tin S1AP E-RABSetupRequest do MME gửi sang eNB yêu cầu cấp phát tài nguyên vô tuyến chuyên dụng cho kênh mang thoại E-RAB (QCI 1 GBR).",
        "ies": [
            {"ten": "MME UE S1AP ID", "giai_thich": "Định danh UE phía MME.", "ts": "TS 36.413 §9.2.3.3"},
            {"ten": "eNB UE S1AP ID", "giai_thich": "Định danh UE phía eNB.", "ts": "TS 36.413 §9.2.3.4"},
            {"ten": "E-RAB to Be Setup List", "giai_thich": "Danh sách kênh mang thoại cần thiết lập kèm tham số QCI 1 và địa chỉ S1-U SGW.", "ts": "TS 36.413 §9.2.1.1"}
        ]
    },
    260: {
        "giai_thich": "Bản tin EPS NAS Activate Dedicated EPS Bearer Context Request do MME gửi tới UE yêu cầu kích hoạt kênh mang thoại chuyên dụng kèm bộ lọc gói TFT.",
        "ies": [
            {"ten": "EPS QoS", "giai_thich": "Chất lượng dịch vụ chỉ định QCI 1 với băng thông đảm bảo GBR.", "ts": "TS 24.301 §9.9.4.3"},
            {"ten": "Traffic flow aggregate", "giai_thich": "Bộ lọc luồng gói tin TFT định tuyến gói âm thanh RTP vào kênh mang.", "ts": "TS 24.301 §9.9.4.15"}
        ]
    },
    261: {
        "giai_thich": "Bản tin LTE RRCConnectionReconfiguration do eNB phát tới UE để cấu hình kênh mang dữ liệu vô tuyến DRB2 tương ứng với kênh mang thoại chuyên dụng QCI 1.",
        "ies": [
            {"ten": "radioResourceConfigDedicated", "giai_thich": "Cấu hình tài nguyên chuyên dụng cho kênh mang DRB2.", "ts": "TS 36.331 §6.3.2"}
        ]
    },
    262: {
        "giai_thich": "Bản tin LTE RRCConnectionReconfigurationComplete do UE gửi lên eNB xác nhận đã thiết lập kênh mang DRB2 trên tầng vô tuyến thành công.",
        "ies": [
            {"ten": "rrc-TransactionIdentifier", "giai_thich": "Chỉ số phiên nhận diện giao dịch tái cấu hình.", "ts": "TS 36.331 §6.2.2"}
        ]
    },
    263: {
        "giai_thich": "Bản tin EPS NAS Activate Dedicated EPS Bearer Context Accept do UE gửi trả lời mạng báo cáo đã kích hoạt kênh mang thoại chuyên dụng thành công.",
        "ies": [
            {"ten": "EPS QoS", "giai_thich": "Chất lượng dịch vụ kênh mang thoại được UE phê duyệt.", "ts": "TS 24.301 §9.9.4.3"}
        ]
    },
    264: {
        "giai_thich": "Bản tin S1AP E-RABSetupResponse do eNB gửi trả MME báo cáo đã cấp phát tài nguyên vô tuyến cho kênh mang thoại thành công và cấp GTP-TEID S1-U của trạm gốc.",
        "ies": [
            {"ten": "MME UE S1AP ID", "giai_thich": "Định danh UE phía MME.", "ts": "TS 36.413 §9.2.3.3"},
            {"ten": "eNB UE S1AP ID", "giai_thich": "Định danh UE phía eNB.", "ts": "TS 36.413 §9.2.3.4"},
            {"ten": "E-RAB Setup List", "giai_thich": "Danh sách kênh mang thoại đã kích hoạt kèm điểm cuối S1-U eNB.", "ts": "TS 36.413 §9.2.1.2"}
        ]
    },
    265: {
        "giai_thich": "Bản tin GTPv2-C Create Bearer Response do MME gửi trả lời SGW/PGW xác nhận kênh mang thoại chuyên dụng đã hoàn tất thiết lập trên toàn tuyến.",
        "ies": [
            {"ten": "Cause", "giai_thich": "Mã nguyên nhân xác nhận thành công Request accepted (16).", "ts": "TS 29.274 §8.4"},
            {"ten": "Bearer Context created", "giai_thich": "Ngữ cảnh kênh mang đã kích hoạt kèm S1-U eNB F-TEID.", "ts": "TS 29.274 §8.28"}
        ]
    },
    266: {
        "giai_thich": "Bản tin SIP 183 Session Progress do mạng IMS gửi trả UE mang mô tả phiên SDP Early Media để kiểm tra và dành trước tài nguyên truyền dẫn.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Mô tả truyền thông SDP tạm thời và tiêu đề Require 100rel.", "ts": "", "can_kiem": True}
        ]
    },
    267: {
        "giai_thich": "Bản tin SIP PRACK do UE gửi để xác nhận tin cậy đã nhận được phản hồi tạm thời có giá trị (SIP 183 Session Progress).",
        "ies": [
            {"ten": "parameters", "giai_thich": "Tiêu đề RAck chứa số chuỗi phản hồi tạm thời cần xác nhận.", "ts": "", "can_kiem": True}
        ]
    },
    268: {
        "giai_thich": "Bản tin SIP 200 OK phản hồi bản tin PRACK xác nhận quá trình thỏa thuận tài nguyên tạm thời đã hoàn tất thành công.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Mã trạng thái phản hồi 200 OK cho giao dịch PRACK.", "ts": "", "can_kiem": True}
        ]
    },
    269: {
        "giai_thich": "Bản tin SIP UPDATE do UE gửi để cập nhật trạng thái đã sẵn sàng tài nguyên vô tuyến chuyên dụng (preconditions met) cho cuộc gọi thoại.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Nội dung SDP cập nhật trạng thái tiền điều kiện chất lượng QoS.", "ts": "", "can_kiem": True}
        ]
    },
    270: {
        "giai_thich": "Bản tin SIP 200 OK phản hồi bản tin UPDATE xác nhận hai đầu liên lạc đều đã hoàn tất dành trước tài nguyên chất lượng thoại.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Phản hồi xác nhận cập nhật tiền điều kiện hoàn tất.", "ts": "", "can_kiem": True}
        ]
    },
    271: {
        "giai_thich": "Bản tin SIP 180 Ringing do đầu máy bị gọi gửi về thông báo thiết bị đầu xa đang đổ chuông chờ người dùng nhấc máy.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Mã trạng thái chỉ thị thiết bị đầu cuối đang đổ chuông.", "ts": "", "can_kiem": True}
        ]
    },
    272: {
        "giai_thich": "Bản tin SIP 200 OK (INVITE Answer) do người bị gọi gửi khi nhấc máy chấp nhận cuộc gọi, bắt đầu phiên đàm thoại thoại thực sự qua luồng RTP.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Nội dung SDP hoàn thiện xác định địa chỉ IP và cổng RTP thoại hai chiều.", "ts": "", "can_kiem": True}
        ]
    },
    273: {
        "giai_thich": "Bản tin SIP ACK do UE gọi phát đi xác nhận đã nhận bản tin 200 OK cuối cùng, chính thức thiết lập phiên thoại VoLTE hoàn tất.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Bản tin xác nhận bắt tay 3 bước hoàn tất phiên giao dịch INVITE.", "ts": "", "can_kiem": True}
        ]
    },
    274: {
        "giai_thich": "Bản tin SIP BYE do một bên phát đi khi bấm nút kết thúc cuộc gọi để chấm dứt phiên thoại truyền thông.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Tiêu đề yêu cầu chấm dứt phiên thoại hiện hành.", "ts": "", "can_kiem": True}
        ]
    },
    275: {
        "giai_thich": "Bản tin SIP 200 OK (BYE) do đầu xa phản hồi xác nhận phiên thoại đã được giải phóng thành công.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Mã xác nhận kết thúc phiên liên lạc hoàn toàn.", "ts": "", "can_kiem": True}
        ]
    },
    276: {
        "giai_thich": "Bản tin S1AP E-RABReleaseCommand do MME gửi sang eNB chỉ thị giải phóng kênh mang thoại chuyên dụng E-RAB (QCI 1) sau khi cuộc gọi kết thúc.",
        "ies": [
            {"ten": "MME UE S1AP ID", "giai_thich": "Định danh UE phía MME.", "ts": "TS 36.413 §9.2.3.3"},
            {"ten": "eNB UE S1AP ID", "giai_thich": "Định danh UE phía eNB.", "ts": "TS 36.413 §9.2.3.4"},
            {"ten": "E-RAB to Be Released List", "giai_thich": "Danh sách kênh mang thoại cần giải phóng khỏi cấu hình trạm gốc.", "ts": "TS 36.413 §9.2.1.7"}
        ]
    },
    277: {
        "giai_thich": "Bản tin EPS NAS Deactivate EPS Bearer Context Request do MME gửi tới UE yêu cầu ngắt kênh mang chuyên dụng QCI 1 sau khi kết thúc đàm thoại.",
        "ies": [
            {"ten": "ESM cause", "giai_thich": "Nguyên nhân ngắt kênh mang chỉ thị #36 Regular deactivation.", "ts": "TS 24.301 §9.9.4.4"}
        ]
    },
    278: {
        "giai_thich": "Bản tin EPS NAS Deactivate EPS Bearer Context Accept do UE gửi trả lời MME xác nhận đã giải phóng kênh mang chuyên dụng thành công.",
        "ies": [
            {"ten": "Deactivate EPS bearer context accept message identity", "giai_thich": "Định danh bản tin chấp thuận giải phóng kênh mang.", "ts": "TS 24.301 §8.3.11"}
        ]
    },
    279: {
        "giai_thich": "Bản tin S1AP E-RABReleaseResponse do eNB gửi trả MME báo cáo đã thu hồi tài nguyên vô tuyến của kênh mang thoại thành công.",
        "ies": [
            {"ten": "MME UE S1AP ID", "giai_thich": "Định danh UE phía MME.", "ts": "TS 36.413 §9.2.3.3"},
            {"ten": "eNB UE S1AP ID", "giai_thich": "Định danh UE phía eNB.", "ts": "TS 36.413 §9.2.3.4"},
            {"ten": "E-RAB Release List", "giai_thich": "Danh sách kênh mang đã thu hồi tài nguyên thành công.", "ts": "TS 36.413 §9.2.1.8"}
        ]
    },
    280: {
        "giai_thich": "Bản tin GTPv2-C Delete Bearer Request do SGW gửi sang MME yêu cầu xóa kênh mang chuyên dụng trên giao diện S11.",
        "ies": [
            {"ten": "Linked EPS Bearer ID", "giai_thich": "Định danh kênh mang mặc định liên kết của phiên.", "ts": "TS 29.274 §8.8"},
            {"ten": "EPS Bearer IDs", "giai_thich": "Danh sách các kênh mang chuyên dụng cần giải phóng.", "ts": "TS 29.274 §8.8"}
        ]
    },
    281: {
        "giai_thich": "Bản tin GTPv2-C Delete Bearer Response do MME gửi trả SGW xác nhận đã hủy bỏ kênh mang chuyên dụng thành công.",
        "ies": [
            {"ten": "Cause", "giai_thich": "Mã nguyên nhân xác nhận thành công Request accepted (16).", "ts": "TS 29.274 §8.4"}
        ]
    },
    282: {
        "giai_thich": "Bản tin LTE RRCConnectionReestablishmentRequest do UE gửi lên eNB trên SRB0 sau khi mất sóng hoặc timer T310 hết hạn để xin khôi phục kết nối.",
        "ies": [
            {"ten": "ue-Identity", "giai_thich": "Định danh gồm C-RNTI cũ, physCellId của cell trước đó và mã shortMAC-I.", "ts": "TS 36.331 §6.3.6"},
            {"ten": "reestablishmentCause", "giai_thich": "Lý do xin tái lập kết nối (reconfigurationFailure, handoverFailure, otherFailure).", "ts": "TS 36.331 §6.2.2"}
        ]
    },
    283: {
        "giai_thich": "Bản tin LTE RRCConnectionReestablishment do eNB gửi xuống UE trên SRB1 chấp thuận yêu cầu tái lập kết nối vô tuyến và tái kích hoạt bảo mật AS.",
        "ies": [
            {"ten": "nextHopChainingCount", "giai_thich": "Tham số chuỗi NCC dùng để tính khóa K_eNB mới.", "ts": "TS 36.331 §6.3.2"}
        ]
    },
    284: {
        "giai_thich": "Bản tin LTE RRCConnectionReestablishmentComplete do UE gửi lên eNB xác nhận đã hoàn tất tái lập kết nối RRC thành công.",
        "ies": [
            {"ten": "rrc-TransactionIdentifier", "giai_thich": "Chỉ số nhận diện giao dịch tái lập RRC hoàn tất.", "ts": "TS 36.331 §6.2.2"}
        ]
    },
    285: {
        "giai_thich": "Bản tin LTE RRCConnectionReestablishmentReject do eNB gửi từ chối yêu cầu tái lập kết nối khi trạm đích không tìm thấy ngữ cảnh cũ của UE, buộc UE chuyển về IDLE.",
        "ies": [
            {"ten": "criticalExtensions", "giai_thich": "Cấu trúc thông báo từ chối tái lập kết nối vô tuyến.", "ts": "TS 36.331 §6.2.2"}
        ]
    }
}
