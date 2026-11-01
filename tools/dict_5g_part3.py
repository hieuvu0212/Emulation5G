# tools/dict_5g_part3.py
# 5G SA Message dictionary entries: STT 101 to 154

ENTRIES_5G_PART3 = {
    101: {
        "giai_thich": "Bản tin RRCResumeComplete do UE gửi lên gNB trên SRB1 xác nhận đã khôi phục lại cấu hình vô tuyến thành công từ trạng thái RRC_INACTIVE.",
        "ies": [
            {"ten": "rrc-TransactionIdentifier", "giai_thich": "Chỉ số phiên nhận diện phản hồi của RRCResume.", "ts": "TS 38.331 §6.2.2"}
        ]
    },
    102: {
        "giai_thich": "Bản tin RRCResumeRequest gửi từ UE trên SRB0 qua UL-CCCH (24 bit ShortI-RNTI) để cập nhật vùng thông báo RAN Notification Area (RNA Update) khi di chuyển ra ngoài vùng đăng ký.",
        "ies": [
            {"ten": "resumeIdentity", "giai_thich": "Định danh rút gọn ShortI-RNTI-Value 24 bit của UE dùng trong RNA update.", "ts": "TS 38.331 §6.3.3"},
            {"ten": "resumeMAC-I", "giai_thich": "Mã xác thực toàn vẹn 16 bit bảo vệ bản tin khôi phục kết nối.", "ts": "TS 38.331 §6.3.3"},
            {"ten": "resumeCause", "giai_thich": "Lý do khôi phục kết nối chỉ thị rna-Update.", "ts": "TS 38.331 §6.2.2"}
        ]
    },
    103: {
        "giai_thich": "Bản tin PFCP Session Report Request do UPF gửi sang SMF thông báo có gói tin đường xuống tới khi UE đang ở trạng thái nghỉ (Downlink Data Notification).",
        "ies": [
            {"ten": "Report Type", "giai_thich": "Loại báo cáo sự kiện chỉ thị Downlink Data Report (DLDR).", "ts": "TS 29.244 §8.2.21"},
            {"ten": "Downlink Data Report", "giai_thich": "Chứa định danh quy tắc PDR kích hoạt báo cáo dữ liệu đến.", "ts": "TS 29.244 §8.2.83"}
        ]
    },
    104: {
        "giai_thich": "Bản tin PFCP Session Report Response do SMF trả lời UPF xác nhận đã nhận thông báo dữ liệu đường xuống và chuẩn bị kích hoạt thủ tục tìm gọi Paging.",
        "ies": [
            {"ten": "Cause", "giai_thich": "Mã nguyên nhân chấp nhận báo cáo (Request accepted).", "ts": "TS 29.244 §8.2.1"}
        ]
    },
    105: {
        "giai_thich": "Bản tin HTTP POST Namf_Communication_N1N2MessageTransfer do SMF gọi sang AMF yêu cầu kích hoạt thủ tục tìm gọi Paging tới UE trên toàn vùng đăng ký.",
        "ies": [
            {"ten": "n1N2MsgTxfrFlag", "giai_thich": "Cờ chỉ thị yêu cầu tìm gọi thiết bị khi UE đang ở trạng thái CM-IDLE.", "ts": "TS 29.518 §6.1.6.2.2"}
        ]
    },
    106: {
        "giai_thich": "Bản tin NGAP Paging do AMF phát xuống các trạm gNB trong vùng theo dõi TAI List để yêu cầu trạm gốc phát tín hiệu tìm gọi UE qua giao diện vô tuyến.",
        "ies": [
            {"ten": "UE Paging Identity", "giai_thich": "Định danh tìm gọi 5G-S-TMSI duy nhất của thiết bị trong AMF Set.", "ts": "TS 38.413 §9.3.3.10"},
            {"ten": "Paging DRX", "giai_thich": "Chu kỳ nhận tin nhắn tìm gọi DRX để thiết bị tiết kiệm pin.", "ts": "TS 38.413 §9.3.1.16"},
            {"ten": "TAI List", "giai_thich": "Danh sách các vùng theo dõi tracking area cần phát sóng tìm gọi.", "ts": "TS 38.413 §9.3.3.8"}
        ]
    },
    107: {
        "giai_thich": "Bản tin RRC Paging do gNB phát qua kênh PCCH tới các UE đang ở trạng thái RRC_IDLE/INACTIVE trong khung Paging Occasion tương ứng.",
        "ies": [
            {"ten": "pagingRecordList", "giai_thich": "Danh sách các bản ghi tìm gọi chứa ue-Identity của các thuê bao cần gọi.", "ts": "TS 38.331 §6.2.2"}
        ]
    },
    108: {
        "giai_thich": "Bản tin 5GS Service Request do UE gửi lên AMF khi có nhu cầu truyền dữ liệu người dùng đường lên hoặc phản hồi sau khi nhận tin nhắn tìm gọi Paging.",
        "ies": [
            {"ten": "ngKSI", "giai_thich": "Chỉ số tập khóa bảo mật NAS hiện hành của thiết bị.", "ts": "TS 24.501 §9.11.3.32"},
            {"ten": "Service type", "giai_thich": "Loại dịch vụ yêu cầu: mobile originated data hoặc mobile terminated services.", "ts": "TS 24.501 §9.11.3.50"},
            {"ten": "5GS mobile identity", "giai_thich": "Định danh 5G-S-TMSI của thuê bao.", "ts": "TS 24.501 §9.11.3.4"}
        ]
    },
    109: {
        "giai_thich": "Bản tin 5GS Service Accept do AMF gửi trả UE xác nhận chấp nhận yêu cầu dịch vụ và thông báo trạng thái kích hoạt các phiên PDU Session tương ứng.",
        "ies": [
            {"ten": "PDU session status", "giai_thich": "Bản đồ bit chỉ thị trạng thái hoạt động của các phiên PDU của thiết bị.", "ts": "TS 24.501 §9.11.3.44"}
        ]
    },
    110: {
        "giai_thich": "Bản tin 5GS Service Reject do AMF phát tới UE khi yêu cầu dịch vụ bị từ chối; mang mã lỗi chi tiết (như thuê bao không có quyền hoặc nghẽn mạng).",
        "ies": [
            {"ten": "5GMM cause", "giai_thich": "Mã nguyên nhân lỗi từ chối dịch vụ từ mạng lõi.", "ts": "TS 24.501 §9.11.3.2"}
        ]
    },
    111: {
        "giai_thich": "Bản tin RRC MeasurementReport báo cáo sự kiện A1 khi chất lượng tín hiệu ô phục vụ (Serving Cell) vượt lên trên một ngưỡng cấu hình định trước.",
        "ies": [
            {"ten": "measId", "giai_thich": "Định danh cấu hình đo kiểm đã kích hoạt báo cáo sự kiện.", "ts": "TS 38.331 §6.3.5"},
            {"ten": "measResultServingMO", "giai_thich": "Kết quả đo lường mức RSRP/RSRQ thực tế của ô phục vụ.", "ts": "TS 38.331 §6.3.5"}
        ]
    },
    112: {
        "giai_thich": "Bản tin RRC MeasurementReport báo cáo sự kiện A2 khi chất lượng ô phục vụ tụt xuống dưới ngưỡng cấu hình, báo hiệu nguy cơ cần chuyển vùng.",
        "ies": [
            {"ten": "measId", "giai_thich": "Định danh cấu hình đo kiểm kích hoạt sự kiện.", "ts": "TS 38.331 §6.3.5"},
            {"ten": "measResultServingMO", "giai_thich": "Kết quả đo suy giảm công suất thu của ô phục vụ.", "ts": "TS 38.331 §6.3.5"}
        ]
    },
    113: {
        "giai_thich": "Bản tin RRC MeasurementReport báo cáo sự kiện A3 khi ô lân cận tốt hơn ô phục vụ một giá trị bù dịch (offset), kích hoạt thủ tục chuyển giao Handover nội bộ NR.",
        "ies": [
            {"ten": "measId", "giai_thich": "Định danh cấu hình đo kiểm sự kiện A3.", "ts": "TS 38.331 §6.3.5"},
            {"ten": "measResultNeighCells", "giai_thich": "Kết quả đo lường chi tiết của các ô lân cận ứng viên cho chuyển giao.", "ts": "TS 38.331 §6.3.5"}
        ]
    },
    114: {
        "giai_thich": "Bản tin RRC MeasurementReport báo cáo sự kiện A4 khi chất lượng của một ô lân cận vượt qua ngưỡng tuyệt đối quy định trong cấu hình đo.",
        "ies": [
            {"ten": "measId", "giai_thich": "Định danh cấu hình đo kiểm.", "ts": "TS 38.331 §6.3.5"},
            {"ten": "measResultNeighCells", "giai_thich": "Kết quả đo công suất các ô lân cận đạt chuẩn.", "ts": "TS 38.331 §6.3.5"}
        ]
    },
    115: {
        "giai_thich": "Bản tin RRC MeasurementReport báo cáo sự kiện A5 khi ô phục vụ xấu hơn ngưỡng 1 và đồng thời ô lân cận tốt hơn ngưỡng 2, chỉ thị chuyển giao khẩn cấp.",
        "ies": [
            {"ten": "measId", "giai_thich": "Định danh cấu hình đo kiểm sự kiện A5.", "ts": "TS 38.331 §6.3.5"},
            {"ten": "measResultNeighCells", "giai_thich": "Danh sách các ô lân cận thỏa mãn điều kiện chuyển tiếp.", "ts": "TS 38.331 §6.3.5"}
        ]
    },
    116: {
        "giai_thich": "Bản tin RRC MeasurementReport báo cáo sự kiện A6 khi ô lân cận tốt hơn ô phụ SCell một độ lệch offset trong cấu hình tập hợp sóng mang Carrier Aggregation.",
        "ies": [
            {"ten": "measId", "giai_thich": "Định danh cấu hình đo lường tế bào phụ.", "ts": "TS 38.331 §6.3.5"},
            {"ten": "measResultNeighCells", "giai_thich": "Kết quả đo lường ô lân cận tiềm năng thay thế SCell.", "ts": "TS 38.331 §6.3.5"}
        ]
    },
    117: {
        "giai_thich": "Bản tin RRC MeasurementReport báo cáo sự kiện B1 khi ô mạng thuộc hệ thống vô tuyến khác (inter-RAT, ví dụ LTE) vượt qua ngưỡng chất lượng cho trước.",
        "ies": [
            {"ten": "measId", "giai_thich": "Định danh cấu hình đo kiểm khác hệ thống.", "ts": "TS 38.331 §6.3.5"},
            {"ten": "measResultNeighCells", "giai_thich": "Kết quả đo các ô mạng thuộc hệ thống E-UTRA lân cận.", "ts": "TS 38.331 §6.3.5"}
        ]
    },
    118: {
        "giai_thich": "Bản tin RRC MeasurementReport báo cáo sự kiện B2 khi ô NR phục vụ xấu hơn ngưỡng 1 và ô LTE khác hệ thống tốt hơn ngưỡng 2, kích hoạt chuyển giao liên hệ thống.",
        "ies": [
            {"ten": "measId", "giai_thich": "Định danh cấu hình đo kiểm sự kiện B2.", "ts": "TS 38.331 §6.3.5"},
            {"ten": "measResultNeighCells", "giai_thich": "Kết quả đo ô LTE đủ điều kiện chuyển giao.", "ts": "TS 38.331 §6.3.5"}
        ]
    },
    119: {
        "giai_thich": "Bản tin XnAP HandoverRequest do gNB nguồn gửi sang gNB đích qua giao diện Xn để yêu cầu chuẩn bị tài nguyên chuyển giao dựa trên giao diện Xn trực tiếp.",
        "ies": [
            {"ten": "Source NG-RAN node to Target NG-RAN node Transparent Container", "giai_thich": "Container chứa thông tin ngữ cảnh RRC và bảo mật từ trạm nguồn.", "ts": "TS 38.423 §9.2.3.23"},
            {"ten": "UE Context Information", "giai_thich": "Thông tin chi tiết về các kênh mang và luồng QoS của UE.", "ts": "TS 38.423 §9.1.1.1"}
        ]
    },
    120: {
        "giai_thich": "Bản tin XnAP HandoverRequestAcknowledge do gNB đích gửi trả gNB nguồn xác nhận đã chuẩn bị xong tài nguyên và cung cấp lệnh chuyển giao RRCCommand cho UE.",
        "ies": [
            {"ten": "Target NG-RAN node to Source NG-RAN node Transparent Container", "giai_thich": "Container chứa bản tin RRCReconfiguration với reconfigurationWithSync.", "ts": "TS 38.423 §9.2.3.24"}
        ]
    },
    121: {
        "giai_thich": "Bản tin RRCReconfiguration mang cấu trúc reconfigurationWithSync chỉ thị UE thực hiện chuyển giao đồng bộ sang ô mạng trạm đích; chứa C-RNTI mới và cấu hình RACH đích.",
        "ies": [
            {"ten": "reconfigurationWithSync", "giai_thich": "Cấu hình chuyển giao đồng bộ gồm C-RNTI mới, cấu hình RACH chuyên dụng và thông số cell đích.", "ts": "TS 38.331 §5.3.5.5.2"}
        ]
    },
    122: {
        "giai_thich": "Bản tin RRCReconfigurationComplete do UE gửi lên trạm gNB đích sau khi hoàn tất thủ tục truy cập ngẫu nhiên RACH thành công tại ô mạng mới.",
        "ies": [
            {"ten": "rrc-TransactionIdentifier", "giai_thich": "Chỉ số phiên nhận diện giao dịch hoàn tất cấu hình.", "ts": "TS 38.331 §6.2.2"}
        ]
    },
    123: {
        "giai_thich": "Bản tin XnAP SNStatusTransfer do gNB nguồn gửi sang gNB đích để chuyển giao trạng thái số thứ tự gói tin PDCP (SN và HFN) nhằm đảm bảo không thất thoát dữ liệu.",
        "ies": [
            {"ten": "DRB Subject to Status Transfer List", "giai_thich": "Danh sách các kênh mang DRB cần chuyển giao trạng thái số đếm gói PDCP.", "ts": "TS 38.423 §9.2.1.10"}
        ]
    },
    124: {
        "giai_thich": "Bản tin NGAP PathSwitchRequest do gNB đích gửi lên AMF yêu cầu chuyển hướng luồng dữ liệu đường xuống N3 từ gNB nguồn sang gNB đích sau khi chuyển giao thành công.",
        "ies": [
            {"ten": "AMF UE NGAP ID", "giai_thich": "Định danh UE phía AMF.", "ts": "TS 38.413 §9.3.3.1"},
            {"ten": "RAN UE NGAP ID", "giai_thich": "Định danh UE mới cấp phát tại trạm gNB đích.", "ts": "TS 38.413 §9.3.3.2"},
            {"ten": "PDU Session Resource to be Switched in Downlink List", "giai_thich": "Danh sách các phiên PDU cần chuyển đường hầm đường xuống N3.", "ts": "TS 38.413 §9.3.4.15"},
            {"ten": "User Location Information", "giai_thich": "Vị trí địa lý mới của UE tại trạm gNB đích.", "ts": "TS 38.413 §9.3.2.1"}
        ]
    },
    125: {
        "giai_thich": "Bản tin HTTP POST Nsmf_PDUSession_UpdateSMContext do AMF gửi sang SMF yêu cầu chuyển đường hầm GTP N3 sang trạm gNB đích sau khi nhận PathSwitchRequest.",
        "ies": [
            {"ten": "toSwitchedDlBuffering", "giai_thich": "Chỉ thị cập nhật thông tin đường truyền mặt phẳng người dùng.", "ts": "TS 29.502 §6.1.6.2.2"}
        ]
    },
    126: {
        "giai_thich": "Bản tin PFCP Session Modification Request do SMF gửi sang UPF cập nhật quy tắc FAR chuyển tiếp dữ liệu đường xuống tới địa chỉ IP và TEID của trạm gNB đích.",
        "ies": [
            {"ten": "Update FAR", "giai_thich": "Quy tắc cập nhật địa chỉ IP và TEID trạm gNB đích cho luồng N3 downlink.", "ts": "TS 29.244 §8.2.25"}
        ]
    },
    127: {
        "giai_thich": "Bản tin PFCP Session Modification Response do UPF trả lời SMF xác nhận đã chuyển luồng dữ liệu N3 sang trạm gNB mới thành công.",
        "ies": [
            {"ten": "Cause", "giai_thich": "Mã nguyên nhân chấp nhận yêu cầu cập nhật chuyển giao.", "ts": "TS 29.244 §8.2.1"}
        ]
    },
    128: {
        "giai_thich": "Bản tin NGAP PathSwitchRequestAcknowledge do AMF gửi trả gNB đích xác nhận mạng lõi đã hoàn tất chuyển đường truyền dữ liệu sang trạm mới.",
        "ies": [
            {"ten": "AMF UE NGAP ID", "giai_thich": "Định danh UE phía AMF.", "ts": "TS 38.413 §9.3.3.1"},
            {"ten": "RAN UE NGAP ID", "giai_thich": "Định danh UE phía gNB đích.", "ts": "TS 38.413 §9.3.3.2"},
            {"ten": "PDU Session Resource Switched in Downlink List", "giai_thich": "Danh sách các phiên PDU đã chuyển hướng đường xuống thành công.", "ts": "TS 38.413 §9.3.4.16"},
            {"ten": "Security Context", "giai_thich": "Bối cảnh an ninh cập nhật bộ đếm NCC để tính khóa K_gNB mới.", "ts": "TS 38.413 §9.3.1.88"}
        ]
    },
    129: {
        "giai_thich": "Bản tin XnAP UEContextRelease do gNB đích gửi sang gNB nguồn thông báo chuyển giao đã thành công hoàn toàn, yêu cầu trạm nguồn giải phóng ngữ cảnh UE cũ.",
        "ies": [
            {"ten": "Old NG-RAN node UE XnAP ID", "giai_thich": "Định danh UE tại trạm gốc nguồn.", "ts": "TS 38.423 §9.2.1.4"},
            {"ten": "New NG-RAN node UE XnAP ID", "giai_thich": "Định danh UE tại trạm gốc đích.", "ts": "TS 38.423 §9.2.1.5"}
        ]
    },
    130: {
        "giai_thich": "Bản tin NGAP HandoverRequired do gNB nguồn gửi lên AMF yêu cầu kích hoạt thủ tục chuyển giao qua mạng lõi (N2-based Handover) khi không có giao diện Xn trực tiếp.",
        "ies": [
            {"ten": "AMF UE NGAP ID", "giai_thich": "Định danh UE phía AMF.", "ts": "TS 38.413 §9.3.3.1"},
            {"ten": "RAN UE NGAP ID", "giai_thich": "Định danh UE phía gNB nguồn.", "ts": "TS 38.413 §9.3.3.2"},
            {"ten": "Handover Type", "giai_thich": "Loại hình chuyển giao nội bộ NR hoặc liên hệ thống.", "ts": "TS 38.413 §9.3.1.13"},
            {"ten": "Cause", "giai_thich": "Nguyên nhân kích hoạt chuyển giao do sóng vô tuyến.", "ts": "TS 38.413 §9.3.1.2"},
            {"ten": "Target ID", "giai_thich": "Định danh toàn cầu của trạm gốc mục tiêu tiếp nhận.", "ts": "TS 38.413 §9.3.1.14"},
            {"ten": "Source to Target Transparent Container", "giai_thich": "Container chứa cấu hình RRC từ trạm nguồn gửi sang trạm đích.", "ts": "TS 38.413 §9.3.1.24"}
        ]
    },
    131: {
        "giai_thich": "Bản tin NGAP HandoverRequest do AMF gửi sang trạm gNB đích yêu cầu chuẩn bị tài nguyên tiếp nhận UE trong thủ tục chuyển giao qua mạng lõi N2.",
        "ies": [
            {"ten": "AMF UE NGAP ID", "giai_thich": "Định danh UE phía AMF.", "ts": "TS 38.413 §9.3.3.1"},
            {"ten": "Handover Type", "giai_thich": "Loại chuyển giao điều phối bởi mạng lõi.", "ts": "TS 38.413 §9.3.1.13"},
            {"ten": "Cause", "giai_thich": "Nguyên nhân chuyển giao mạng lõi tiếp nhận.", "ts": "TS 38.413 §9.3.1.2"},
            {"ten": "UE Aggregate Maximum Bit Rate", "giai_thich": "Tốc độ tối đa cho phép của UE.", "ts": "TS 38.413 §9.3.1.28"},
            {"ten": "Security Context", "giai_thich": "Bối cảnh an ninh chứa khóa K_gNB mới tính cho trạm đích.", "ts": "TS 38.413 §9.3.1.88"},
            {"ten": "Source to Target Transparent Container", "giai_thich": "Container chuyển tiếp từ trạm nguồn sang trạm đích.", "ts": "TS 38.413 §9.3.1.24"}
        ]
    },
    132: {
        "giai_thich": "Bản tin NGAP HandoverRequestAcknowledge do gNB đích trả lời AMF xác nhận đã cấp phát tài nguyên và cung cấp danh sách kênh mang PDU Session Resource Admitted List kèm lệnh chuyển giao.",
        "ies": [
            {"ten": "AMF UE NGAP ID", "giai_thich": "Định danh UE phía AMF.", "ts": "TS 38.413 §9.3.3.1"},
            {"ten": "RAN UE NGAP ID", "giai_thich": "Định danh UE cấp phát tại trạm đích.", "ts": "TS 38.413 §9.3.3.2"},
            {"ten": "PDU Session Resource Admitted List", "giai_thich": "Danh sách các phiên PDU được trạm đích chấp thuận tiếp nhận tài nguyên.", "ts": "TS 38.413 §9.3.4.11"},
            {"ten": "Target to Source Transparent Container", "giai_thich": "Container chứa lệnh chuyển giao RRC chuyển về cho UE.", "ts": "TS 38.413 §9.3.1.25"}
        ]
    },
    133: {
        "giai_thich": "Bản tin NGAP HandoverCommand do AMF gửi xuống gNB nguồn chuyển tiếp lệnh chuyển giao từ trạm đích, yêu cầu gNB nguồn ra lệnh cho UE đổi sang cell mới.",
        "ies": [
            {"ten": "AMF UE NGAP ID", "giai_thich": "Định danh UE phía AMF.", "ts": "TS 38.413 §9.3.3.1"},
            {"ten": "RAN UE NGAP ID", "giai_thich": "Định danh UE phía gNB nguồn.", "ts": "TS 38.413 §9.3.3.2"},
            {"ten": "Handover Type", "giai_thich": "Loại hình chuyển giao.", "ts": "TS 38.413 §9.3.1.13"},
            {"ten": "Target to Source Transparent Container", "giai_thich": "Container chứa lệnh chuyển tiếp gửi xuống UE.", "ts": "TS 38.413 §9.3.1.25"}
        ]
    },
    134: {
        "giai_thich": "Bản tin NGAP UplinkRANStatusTransfer do gNB nguồn gửi lên AMF để chuyển tiếp trạng thái số đếm gói PDCP (SN và HFN) qua mạng lõi khi không có liên kết Xn.",
        "ies": [
            {"ten": "AMF UE NGAP ID", "giai_thich": "Định danh UE phía AMF.", "ts": "TS 38.413 §9.3.3.1"},
            {"ten": "RAN UE NGAP ID", "giai_thich": "Định danh UE phía gNB nguồn.", "ts": "TS 38.413 §9.3.3.2"},
            {"ten": "RAN Status Transfer Transparent Container", "giai_thich": "Container đóng gói trạng thái số thứ tự PDCP của các kênh mang.", "ts": "TS 38.413 §9.3.2.14"}
        ]
    },
    135: {
        "giai_thich": "Bản tin NGAP DownlinkRANStatusTransfer do AMF chuyển tiếp tới gNB đích mang thông tin trạng thái số đếm gói PDCP nhận từ gNB nguồn.",
        "ies": [
            {"ten": "AMF UE NGAP ID", "giai_thich": "Định danh UE phía AMF.", "ts": "TS 38.413 §9.3.3.1"},
            {"ten": "RAN UE NGAP ID", "giai_thich": "Định danh UE phía gNB đích.", "ts": "TS 38.413 §9.3.3.2"},
            {"ten": "RAN Status Transfer Transparent Container", "giai_thich": "Container chứa số đếm gói PDCP để trạm đích không phát trùng gói.", "ts": "TS 38.413 §9.3.2.14"}
        ]
    },
    136: {
        "giai_thich": "Bản tin NGAP HandoverNotify do gNB đích gửi lên AMF thông báo UE đã truy cập thành công vào ô mạng mới, kết thúc thủ tục chuyển giao N2.",
        "ies": [
            {"ten": "AMF UE NGAP ID", "giai_thich": "Định danh UE phía AMF.", "ts": "TS 38.413 §9.3.3.1"},
            {"ten": "RAN UE NGAP ID", "giai_thich": "Định danh UE tại trạm gốc đích.", "ts": "TS 38.413 §9.3.3.2"},
            {"ten": "User Location Information", "giai_thich": "Vị trí địa lý mới của UE tại cell đích.", "ts": "TS 38.413 §9.3.2.1"}
        ]
    },
    137: {
        "giai_thich": "Bản tin 5GS Mobility Registration Update Request do UE gửi lên AMF khi di chuyển ra ngoài danh sách vùng theo dõi TAI List hiện hành để cập nhật vị trí mới.",
        "ies": [
            {"ten": "5GS registration type", "giai_thich": "Loại đăng ký chỉ thị mobility updating.", "ts": "TS 24.501 §9.11.3.7"},
            {"ten": "ngKSI", "giai_thich": "Chỉ số tập khóa nhận diện bối cảnh an ninh hiện hành.", "ts": "TS 24.501 §9.11.3.32"},
            {"ten": "5GS mobile identity", "giai_thich": "Định danh 5G-GUTI hiện tại của thiết bị.", "ts": "TS 24.501 §9.11.3.4"}
        ]
    },
    138: {
        "giai_thich": "Bản tin 5GS Periodic Registration Update Request do UE phát lên mạng định kỳ theo timer T3512 để báo cáo thiết bị vẫn đang trực tuyến và duy trì trạng thái đăng ký.",
        "ies": [
            {"ten": "5GS registration type", "giai_thich": "Loại đăng ký chỉ thị periodic updating.", "ts": "TS 24.501 §9.11.3.7"},
            {"ten": "ngKSI", "giai_thich": "Chỉ số tập khóa bảo mật NAS.", "ts": "TS 24.501 §9.11.3.32"},
            {"ten": "5GS mobile identity", "giai_thich": "Định danh 5G-GUTI của thuê bao.", "ts": "TS 24.501 §9.11.3.4"}
        ]
    },
    139: {
        "giai_thich": "Bản tin RRCReestablishmentRequest do UE gửi lên gNB trên SRB0 sau khi phát hiện lỗi liên kết vô tuyến RLF (timer T310 quá hạn) để khôi phục lại kết nối RRC.",
        "ies": [
            {"ten": "ue-Identity", "giai_thich": "Định danh gồm c-RNTI cũ, physCellId của ô trước đó và mã xác thực shortMAC-I.", "ts": "TS 38.331 §6.3.3"},
            {"ten": "reestablishmentCause", "giai_thich": "Nguyên nhân tái lập kết nối (reconfigurationFailure, handoverFailure, otherFailure).", "ts": "TS 38.331 §6.2.2"}
        ]
    },
    140: {
        "giai_thich": "Bản tin RRCReestablishment do gNB gửi xuống UE trên SRB1 chấp thuận yêu cầu tái lập kết nối; kích hoạt lại bảo mật AS và cấu hình lại kênh mang SRB1.",
        "ies": [
            {"ten": "nextHopChainingCount", "giai_thich": "Tham số NCC dùng để phái sinh khóa K_gNB mới cho kết nối tái lập.", "ts": "TS 38.331 §6.3.2"}
        ]
    },
    141: {
        "giai_thich": "Bản tin RRCReestablishmentComplete do UE gửi lên gNB xác nhận đã hoàn tất tái lập kết nối vô tuyến và kích hoạt lại toàn bộ các kênh mang an toàn.",
        "ies": [
            {"ten": "rrc-TransactionIdentifier", "giai_thich": "Chỉ số nhận diện giao dịch tái lập RRC hoàn tất.", "ts": "TS 38.331 §6.2.2"}
        ]
    },
    142: {
        "giai_thich": "Bản tin 5GS Registration Reject mang mã nguyên nhân Cause #3 (Illegal UE) do mạng phát tới thiết bị khi xác thực thất bại hoặc thẻ SIM không được phép đăng nhập.",
        "ies": [
            {"ten": "5GMM cause", "giai_thich": "Mã nguyên nhân từ chối #3 (Illegal UE).", "ts": "TS 24.501 §9.11.3.2"}
        ]
    },
    143: {
        "giai_thich": "Bản tin 5GS Registration Reject mang mã nguyên nhân Cause #7 (5GS services not allowed) thông báo thuê bao không có quyền sử dụng dịch vụ mạng 5GS.",
        "ies": [
            {"ten": "5GMM cause", "giai_thich": "Mã nguyên nhân từ chối #7 (5GS services not allowed).", "ts": "TS 24.501 §9.11.3.2"}
        ]
    },
    144: {
        "giai_thich": "Bản tin 5GS Registration Reject mang mã nguyên nhân Cause #11 (PLMN not allowed) do mạng gửi khi mạng di động hiện tại không nằm trong danh sách được phép chuyển vùng.",
        "ies": [
            {"ten": "5GMM cause", "giai_thich": "Mã nguyên nhân từ chối #11 (PLMN not allowed).", "ts": "TS 24.501 §9.11.3.2"}
        ]
    },
    145: {
        "giai_thich": "Bản tin 5GS Deregistration Request (loại switch-off) do UE gửi khi người dùng chủ động tắt nguồn thiết bị; mạng không cần phản hồi bản tin Deregistration Accept.",
        "ies": [
            {"ten": "De-registration type", "giai_thich": "Loại hủy đăng ký chỉ thị switch-off và hướng khởi xướng.", "ts": "TS 24.501 §9.11.3.20"},
            {"ten": "5GS mobile identity", "giai_thich": "Định danh 5G-GUTI của thiết bị tắt nguồn.", "ts": "TS 24.501 §9.11.3.4"}
        ]
    },
    146: {
        "giai_thich": "Bản tin 5GS Deregistration Request (loại bình thường) do UE gửi yêu cầu ngắt kết nối mạng khi tắt chế độ dữ liệu; mạng cần phản hồi bằng Deregistration Accept.",
        "ies": [
            {"ten": "De-registration type", "giai_thich": "Loại hủy đăng ký bình thường không tắt nguồn (normal de-registration).", "ts": "TS 24.501 §9.11.3.20"},
            {"ten": "5GS mobile identity", "giai_thich": "Định danh 5G-GUTI của thuê bao.", "ts": "TS 24.501 §9.11.3.4"}
        ]
    },
    147: {
        "giai_thich": "Bản tin 5GS Deregistration Accept do mạng gửi trả UE xác nhận đã xóa toàn bộ ngữ cảnh đăng ký của thuê bao khỏi mạng lõi 5GC.",
        "ies": [
            {"ten": "5GS de-registration accept message identity", "giai_thich": "Mã định danh bản tin xác nhận hủy đăng ký thành công.", "ts": "TS 24.501 §8.2.13"}
        ]
    },
    148: {
        "giai_thich": "Bản tin SIP REGISTER ban đầu do UE gửi tới IMS P-CSCF để khởi tạo thủ tục đăng ký thuê bao dịch vụ thoại chất lượng cao qua mạng 5G (VoNR).",
        "ies": [
            {"ten": "parameters", "giai_thich": "Tiêu đề SIP gồm Request-URI, From, To, Contact, Call-ID, CSeq và Authorization.", "ts": "", "can_kiem": True}
        ]
    },
    149: {
        "giai_thich": "Bản tin SIP 401 Unauthorized do IMS Core gửi trả UE chứa thông điệp thách đố xác thực IMS-AKA (WWW-Authenticate mang chuỗi RAND và AUTN).",
        "ies": [
            {"ten": "parameters", "giai_thich": "Tiêu đề WWW-Authenticate chứa thách đố xác thực IMS-AKA nonce và opaque.", "ts": "", "can_kiem": True}
        ]
    },
    150: {
        "giai_thich": "Bản tin SIP REGISTER thứ hai do UE gửi tới IMS Core mang tiêu đề Authorization chứa chuỗi phản hồi xác thực RES tính từ thẻ SIM ISIM.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Tiêu đề Authorization chứa giá trị tính toán phản hồi digest response.", "ts": "", "can_kiem": True}
        ]
    },
    151: {
        "giai_thich": "Bản tin SIP 200 OK do IMS Core gửi trả UE xác nhận quá trình đăng ký IMS thành công; cho phép thiết bị bắt đầu thực hiện các cuộc gọi thoại VoNR.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Thời hạn đăng ký hợp lệ trong tiêu đề Contact và Service-Route.", "ts": "", "can_kiem": True}
        ]
    },
    152: {
        "giai_thich": "Bản tin SIP INVITE do UE phát đi để thiết lập cuộc gọi thoại VoNR; mang mô tả phiên truyền thông SDP yêu cầu mạng cấp luồng dữ liệu chuyên dụng 5QI 1.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Nội dung mô tả phiên truyền thông SDP (codec thoại AMR-WB) và thông tin điểm cuối RTP.", "ts": "", "can_kiem": True}
        ]
    },
    153: {
        "giai_thich": "Bản tin RRCRelease chứa trường redirectedCarrierInfo chỉ định tần số mạng 4G LTE để điều khiển UE chuyển vùng khẩn cấp xuống mạng 4G phục vụ cuộc gọi thoại (EPS Fallback).",
        "ies": [
            {"ten": "redirectedCarrierInfo", "giai_thich": "Thông tin tần số sóng mang E-UTRA mục tiêu chuyển hướng thiết bị.", "ts": "TS 38.331 §6.3.2"}
        ]
    },
    154: {
        "giai_thich": "Bản tin NGAP HandoverRequired to E-UTRA do gNB gửi lên AMF yêu cầu chuyển giao kết nối sang trạm 4G eNB phục vụ cuộc gọi thoại khi mạng 5G không hỗ trợ VoNR trực tiếp.",
        "ies": [
            {"ten": "AMF UE NGAP ID", "giai_thich": "Định danh UE phía AMF.", "ts": "TS 38.413 §9.3.3.1"},
            {"ten": "RAN UE NGAP ID", "giai_thich": "Định danh UE phía gNB.", "ts": "TS 38.413 §9.3.3.2"},
            {"ten": "Handover Type", "giai_thich": "Chỉ thị loại chuyển giao khác hệ thống sang E-UTRA.", "ts": "TS 38.413 §9.3.1.13"},
            {"ten": "Cause", "giai_thich": "Lý do chuyển giao chỉ thị EPS Fallback.", "ts": "TS 38.413 §9.3.1.2"},
            {"ten": "Target ID", "giai_thich": "Định danh trạm gốc 4G eNB mục tiêu.", "ts": "TS 38.413 §9.3.1.14"},
            {"ten": "Source to Target Transparent Container", "giai_thich": "Container chứa thông tin ngữ cảnh RRC chuyển tiếp tới mạng 4G.", "ts": "TS 38.413 §9.3.1.24"}
        ]
    }
}
