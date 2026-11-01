# tools/dict_5g_part2.py
# 5G SA Message dictionary entries: STT 51 to 100

ENTRIES_5G_PART2 = {
    51: {
        "giai_thich": "Bản tin 5GS Registration Complete do UE gửi lên AMF xác nhận đã nhận 5G-GUTI mới thành công; kết thúc trọn vẹn thủ tục đăng ký ban đầu vào mạng 5G SA.",
        "ies": [
            {"ten": "5GS registration complete message identity", "giai_thich": "Định danh kiểu bản tin hoàn tất thủ tục đăng ký mạng.", "ts": "TS 24.501 §8.2.8"}
        ]
    },
    52: {
        "giai_thich": "Bản tin 5GS Configuration Update Command do AMF chủ động gửi tới UE khi cần cập nhật thông tin vùng theo dõi, danh sách NSSAI hoặc yêu cầu xác thực lại thông tin thẻ SIM.",
        "ies": [
            {"ten": "Configuration update indication", "giai_thich": "Cờ chỉ thị UE có cần gửi bản tin phản hồi hoàn tất hay không.", "ts": "TS 24.501 §9.11.3.18"}
        ]
    },
    53: {
        "giai_thich": "Bản tin 5GS Configuration Update Complete do UE gửi trả lời AMF xác nhận đã áp dụng thành công các thông số cấu hình mạng mới vừa cập nhật.",
        "ies": [
            {"ten": "Configuration update complete message identity", "giai_thich": "Mã nhận diện bản tin hoàn tất cập nhật cấu hình thiết bị.", "ts": "TS 24.501 §8.2.20"}
        ]
    },
    54: {
        "giai_thich": "Sự kiện mật mã tính toán mã hóa SUCI Profile A tại UE sử dụng hệ mật đường cong Elliptic Curve Curve25519 để che giấu SUPI bảo vệ danh tính thuê bao trên sóng vô tuyến.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Các tham số thuật toán gồm khóa công khai của mạng lõi HN Public Key và cặp khóa tạm thời Ephemeral Key.", "ts": "", "can_kiem": True}
        ]
    },
    55: {
        "giai_thich": "Sự kiện mật mã giải mã SUCI tại chức năng SIDF/UDM của mạng lõi để khôi phục số nhận dạng gốc SUPI (IMSI) từ bản tin mã hóa SUCI bằng khóa riêng của nhà mạng.",
        "ies": [
            {"ten": "parameters", "giai_thich": "Khóa riêng Home Network Private Key và véc-tơ dẫn xuất KDF Profile A.", "ts": "", "can_kiem": True}
        ]
    },
    56: {
        "giai_thich": "Bản tin 5GSM PDU Session Establishment Request do UE gửi yêu cầu tạo phiên dữ liệu người dùng mới; chỉ định PDU Session ID, loại phiên (IPv4/IPv6/Ethernet) và chế độ duy trì SSC Mode.",
        "ies": [
            {"ten": "PDU session ID", "giai_thich": "Định danh duy nhất của phiên kết nối PDU Session (1..15).", "ts": "TS 24.501 §9.11.3.41"},
            {"ten": "PTI", "giai_thich": "Định danh phiên giao dịch thủ tục Procedure Transaction Identity gán cho yêu cầu.", "ts": "TS 24.501 §9.11.3.44"},
            {"ten": "PDU session type", "giai_thich": "Loại địa chỉ gói dữ liệu của phiên gồm IPv4, IPv6, IPv4v6, Unstructured hoặc Ethernet.", "ts": "TS 24.501 §9.11.4.11"},
            {"ten": "SSC mode", "giai_thich": "Chế độ liên tục phiên và dịch vụ Session and Service Continuity (chế độ 1, 2 hoặc 3).", "ts": "TS 24.501 §9.11.4.16"},
            {"ten": "5GSM capability", "giai_thich": "Năng lực quản lý phiên dữ liệu 5GSM mà UE hỗ trợ.", "ts": "TS 24.501 §9.11.4.1"}
        ]
    },
    57: {
        "giai_thich": "Bản tin 5GMM UL NAS Transport do UE dùng để đóng gói và vận chuyển các bản tin quản lý phiên 5GSM (như PDU Session Establishment Request) qua kênh báo hiệu 5GMM tới AMF.",
        "ies": [
            {"ten": "Payload container type", "giai_thich": "Chỉ thị loại nội dung mang theo là bản tin 5GSM hay SMS, LPP.", "ts": "TS 24.501 §9.11.3.40"},
            {"ten": "Payload container", "giai_thich": "Khối dữ liệu chứa bản tin 5GSM được vận chuyển.", "ts": "TS 24.501 §9.11.3.39"},
            {"ten": "PDU session ID", "giai_thich": "Định danh phiên PDU tương ứng với gói tin chuyển tiếp.", "ts": "TS 24.501 §9.11.3.41"}
        ]
    },
    58: {
        "giai_thich": "Bản tin HTTP POST Nsmf_PDUSession_CreateSMContext Request do AMF gửi tới SMF qua giao diện Nsmf để yêu cầu tạo ngữ cảnh quản lý phiên dữ liệu mới cho thuê bao.",
        "ies": [
            {"ten": "supi", "giai_thich": "Định danh thuê bao vĩnh viễn SUPI của người dùng.", "ts": "TS 29.502 §6.1.6.2.2"},
            {"ten": "pduSessionId", "giai_thich": "Định danh phiên PDU cần khởi tạo ngữ cảnh tại SMF.", "ts": "TS 29.502 §6.1.6.2.2"},
            {"ten": "dnn", "giai_thich": "Tên mạng dữ liệu Data Network Name trỏ tới đích đến dịch vụ Internet hoặc IMS.", "ts": "TS 29.502 §6.1.6.2.2"},
            {"ten": "sNssai", "giai_thich": "Thông tin phân đoạn mạng gồm Single Network Slice Selection Assistance Information.", "ts": "TS 29.502 §6.1.6.2.2"}
        ]
    },
    59: {
        "giai_thich": "Bản tin HTTP Response Nsmf_PDUSession_CreateSMContext Response do SMF trả về cho AMF kèm URI định danh ngữ cảnh quản lý phiên SMContext vừa được khởi tạo thành công.",
        "ies": [
            {"ten": "smContextRef", "giai_thich": "Đường dẫn tham chiếu URI đại diện cho ngữ cảnh quản lý phiên tại SMF.", "ts": "TS 29.502 §6.1.6.2.3"}
        ]
    },
    60: {
        "giai_thich": "Bản tin HTTP POST Npcf_SMPolicyControl_Create Request do SMF gửi tới PCF qua giao diện Npcf để truy vấn và thiết lập các chính sách quản lý chất lượng dịch vụ PCC cho phiên PDU.",
        "ies": [
            {"ten": "supi", "giai_thich": "Định danh thuê bao duy nhất phục vụ truy vấn gói cước chính sách.", "ts": "TS 29.512 §6.1.6.2.2"},
            {"ten": "pduSessionId", "giai_thich": "Chỉ số phiên PDU chịu sự điều phối của quy tắc QoS.", "ts": "TS 29.512 §6.1.6.2.2"},
            {"ten": "dnn", "giai_thich": "Tên mạng dữ liệu tương ứng với luồng chính sách.", "ts": "TS 29.512 §6.1.6.2.2"}
        ]
    },
    61: {
        "giai_thich": "Bản tin HTTP Response Npcf_SMPolicyControl_Create Response do PCF trả về cung cấp các quy tắc chính sách PCC Rule, mức ưu tiên 5QI, băng thông AMBR và quy tắc lọc gói.",
        "ies": [
            {"ten": "sessRules", "giai_thich": "Tập hợp các quy tắc quản lý phiên và mức độ đảm bảo dịch vụ QoS.", "ts": "TS 29.512 §6.1.6.2.3"}
        ]
    },
    62: {
        "giai_thich": "Bản tin PFCP Association Setup Request do SMF gửi sang UPF trên giao diện N4 để khởi tạo mối liên kết điều khiển giữa phần điều khiển (CP) và phần chuyển tiếp mặt phẳng người dùng (UP).",
        "ies": [
            {"ten": "Node ID", "giai_thich": "Địa chỉ IP hoặc tên FQDN định danh nút mạng gửi yêu cầu.", "ts": "TS 29.244 §8.2.38"},
            {"ten": "Recovery Time Stamp", "giai_thich": "Thời điểm khởi động lại của node dùng để nhận diện sự cố sập nguồn mạng.", "ts": "TS 29.244 §8.2.27"}
        ]
    },
    63: {
        "giai_thich": "Bản tin PFCP Association Setup Response do UPF trả lời SMF xác nhận chấp thuận liên kết N4 và công bố các tính năng phần cứng hỗ trợ (như số lượng phiên tối đa, hỗ trợ đo lường URR).",
        "ies": [
            {"ten": "Node ID", "giai_thich": "Định danh nút mạng UPF.", "ts": "TS 29.244 §8.2.38"},
            {"ten": "Cause", "giai_thich": "Mã nguyên nhân chỉ thị kết quả xử lý yêu cầu liên kết thành công.", "ts": "TS 29.244 §8.2.1"},
            {"ten": "Recovery Time Stamp", "giai_thich": "Mốc thời gian khôi phục của nút UPF.", "ts": "TS 29.244 §8.2.27"}
        ]
    },
    64: {
        "giai_thich": "Bản tin PFCP Session Establishment Request do SMF gửi tới UPF để cài đặt luồng chuyển tiếp dữ liệu gói tin cho phiên PDU; mang các quy tắc nhận diện gói PDR, chuyển tiếp FAR và quản lý QoS QER.",
        "ies": [
            {"ten": "Node ID", "giai_thich": "Định danh nút SMF gửi yêu cầu thiết lập phiên.", "ts": "TS 29.244 §8.2.38"},
            {"ten": "CP F-SEID", "giai_thich": "Định danh điểm cuối phiên phía mặt phẳng điều khiển phân bổ bởi SMF.", "ts": "TS 29.244 §8.2.3"},
            {"ten": "Create PDR", "giai_thich": "Quy tắc nhận diện gói tin Packet Detection Rule điều phối luồng uplink và downlink.", "ts": "TS 29.244 §8.2.6"},
            {"ten": "Create FAR", "giai_thich": "Quy tắc hành động chuyển tiếp Forwarding Action Rule chỉ định đích chuyển gói.", "ts": "TS 29.244 §8.2.7"}
        ]
    },
    65: {
        "giai_thich": "Bản tin PFCP Session Establishment Response do UPF gửi về cho SMF xác nhận đã thiết lập đường hầm dữ liệu thành công; cấp định danh điểm cuối UP F-SEID và TEID đường lên N3 GTP-U.",
        "ies": [
            {"ten": "Node ID", "giai_thich": "Định danh nút mạng UPF.", "ts": "TS 29.244 §8.2.38"},
            {"ten": "Cause", "giai_thich": "Mã nguyên nhân xác nhận thiết lập phiên thành công (Request accepted).", "ts": "TS 29.244 §8.2.1"},
            {"ten": "UP F-SEID", "giai_thich": "Định danh điểm cuối phiên phía UPF sử dụng cho các sửa đổi sau này.", "ts": "TS 29.244 §8.2.3"}
        ]
    },
    66: {
        "giai_thich": "Bản tin HTTP POST Namf_Communication_N1N2MessageTransfer do SMF gọi sang AMF để yêu cầu chuyển thông điệp N1 (PDU Session Establishment Accept) và thông điệp N2 xuống trạm gNB.",
        "ies": [
            {"ten": "n1MessageContainer", "giai_thich": "Container chứa gói tin NAS chuyển giao tới UE.", "ts": "TS 29.518 §6.1.6.2.2"},
            {"ten": "n2InfoContainer", "giai_thich": "Container chứa gói tin NGAP N2 Session Resource Setup Request chuyển giao tới gNB.", "ts": "TS 29.518 §6.1.6.2.2"}
        ]
    },
    67: {
        "giai_thich": "Bản tin 5GSM PDU Session Establishment Accept do SMF phát tới UE chấp thuận phiên kết nối; cấp địa chỉ IP (PDU Address), danh sách quy tắc QoS Rule và băng thông tối đa của phiên.",
        "ies": [
            {"ten": "PDU session ID", "giai_thich": "Định danh phiên PDU được kích hoạt.", "ts": "TS 24.501 §9.11.3.41"},
            {"ten": "PTI", "giai_thich": "Định danh giao dịch thủ tục đối ứng với yêu cầu trước đó.", "ts": "TS 24.501 §9.11.3.44"},
            {"ten": "Selected PDU session type", "giai_thich": "Loại địa chỉ mạng được cấp phát cho phiên.", "ts": "TS 24.501 §9.11.4.11"},
            {"ten": "Selected SSC mode", "giai_thich": "Chế độ duy trì phiên được lựa chọn.", "ts": "TS 24.501 §9.11.4.16"},
            {"ten": "Authorized QoS rules", "giai_thich": "Các quy tắc QoS định tuyến lưu lượng lên các luồng QoS Flow tương ứng.", "ts": "TS 24.501 §9.11.4.13"},
            {"ten": "Session-AMBR", "giai_thich": "Tốc độ bit tối đa gộp trên toàn phiên của thiết bị.", "ts": "TS 24.501 §9.11.4.14"}
        ]
    },
    68: {
        "giai_thich": "Bản tin 5GMM DL NAS Transport do AMF gửi tới UE để chuyển tiếp bản tin PDU Session Establishment Accept của tầng 5GSM qua kênh mang SRB an toàn.",
        "ies": [
            {"ten": "Payload container type", "giai_thich": "Chỉ thị loại payload là thông điệp quản lý phiên 5GSM.", "ts": "TS 24.501 §9.11.3.40"},
            {"ten": "Payload container", "giai_thich": "Khối dữ liệu chứa bản tin PDU Session Establishment Accept.", "ts": "TS 24.501 §9.11.3.39"},
            {"ten": "PDU session ID", "giai_thich": "Định danh phiên PDU tương ứng.", "ts": "TS 24.501 §9.11.3.41"}
        ]
    },
    69: {
        "giai_thich": "Bản tin NGAP PDUSessionResourceSetupRequest do AMF gửi sang gNB yêu cầu cấp phát tài nguyên vô tuyến cho phiên PDU; mang thông tin địa chỉ UPF GTP-TEID đường lên và các tham số luồng QoS Flow.",
        "ies": [
            {"ten": "AMF UE NGAP ID", "giai_thich": "Định danh UE phía AMF trên giao diện N2.", "ts": "TS 38.413 §9.3.3.1"},
            {"ten": "RAN UE NGAP ID", "giai_thich": "Định danh UE phía gNB trên giao diện N2.", "ts": "TS 38.413 §9.3.3.2"},
            {"ten": "PDU Session Resource Setup List SU Req", "giai_thich": "Danh sách các phiên PDU cần cấp phát tài nguyên kèm địa chỉ GTP đường truyền.", "ts": "TS 38.413 §9.3.4.1"}
        ]
    },
    70: {
        "giai_thich": "Bản tin RRCReconfiguration gửi tới UE để thiết lập kênh mang dữ liệu DRB1 và cấu hình thực thể SDAP ánh xạ chỉ số luồng QoS QFI 1 vào DRB1.",
        "ies": [
            {"ten": "radioBearerConfig", "giai_thich": "Cấu hình kênh mang dữ liệu vô tuyến DRB1 kèm thông số PDCP/RLC.", "ts": "TS 38.331 §6.3.2"}
        ]
    },
    71: {
        "giai_thich": "Bản tin RRCReconfigurationComplete do UE gửi lên gNB xác nhận đã thiết lập kênh mang DRB1 và thực thể SDAP thành công, sẵn sàng truyền dữ liệu người dùng.",
        "ies": [
            {"ten": "rrc-TransactionIdentifier", "giai_thich": "Chỉ số phiên nhận diện phản hồi của RRCReconfiguration.", "ts": "TS 38.331 §6.2.2"}
        ]
    },
    72: {
        "giai_thich": "Bản tin NGAP PDUSessionResourceSetupResponse do gNB gửi trả AMF báo cáo đã cấp phát tài nguyên vô tuyến thành công; cung cấp địa chỉ IP và GTP-TEID đường xuống của gNB trên giao diện N3.",
        "ies": [
            {"ten": "AMF UE NGAP ID", "giai_thich": "Định danh UE phía AMF.", "ts": "TS 38.413 §9.3.3.1"},
            {"ten": "RAN UE NGAP ID", "giai_thich": "Định danh UE phía gNB.", "ts": "TS 38.413 §9.3.3.2"},
            {"ten": "PDU Session Resource Setup List SU Res", "giai_thich": "Danh sách phiên PDU đã kích hoạt thành công kèm điểm cuối đường hầm N3 gNB.", "ts": "TS 38.413 §9.3.4.2"}
        ]
    },
    73: {
        "giai_thich": "Bản tin HTTP POST Nsmf_PDUSession_UpdateSMContext Request do AMF gửi tới SMF để cập nhật thông tin điểm cuối đường hầm gNB (N3 Downlink TEID) vừa nhận được.",
        "ies": [
            {"ten": "n2SmInfo", "giai_thich": "Nội dung thông tin N2 SM chứa địa chỉ mạng và TEID đường xuống của trạm gNB.", "ts": "TS 29.502 §6.1.6.2.2"}
        ]
    },
    74: {
        "giai_thich": "Bản tin HTTP Response Nsmf_PDUSession_UpdateSMContext Response do SMF trả về cho AMF xác nhận đã ghi nhận thông tin đường hầm trạm gốc thành công.",
        "ies": [
            {"ten": "upCnxState", "giai_thich": "Trạng thái kết nối mặt phẳng người dùng chỉ thị ACTIVATED.", "ts": "TS 29.502 §6.1.6.2.3"}
        ]
    },
    75: {
        "giai_thich": "Bản tin PFCP Session Modification Request do SMF gửi tới UPF để cập nhật quy tắc FAR chuyển tiếp dữ liệu đường xuống tới đúng địa chỉ IP và TEID của trạm gNB.",
        "ies": [
            {"ten": "Update FAR", "giai_thich": "Quy tắc cập nhật hành động chuyển tiếp đường xuống N3 với thông số Outer Header Creation.", "ts": "TS 29.244 §8.2.25"}
        ]
    },
    76: {
        "giai_thich": "Bản tin PFCP Session Modification Response do UPF trả lời SMF xác nhận đã kích hoạt đường hầm chuyển tiếp gói tin hai chiều đường lên và đường xuống hoàn tất.",
        "ies": [
            {"ten": "Cause", "giai_thich": "Mã nguyên nhân xác nhận phiên đã cập nhật thành công (Request accepted).", "ts": "TS 29.244 §8.2.1"}
        ]
    },
    77: {
        "giai_thich": "Gói tin dữ liệu người dùng GTP-U User Data truyền tải trên giao diện N3 (UDP 2152); mang gói ICMP Echo Request đường lên kèm trường mở rộng PDU Session Container chỉ thị chỉ số QFI.",
        "ies": [
            {"ten": "TEID", "giai_thich": "Định danh đường hầm GTP đường lên của UPF.", "ts": "TS 29.281 §5.1"},
            {"ten": "QFI", "giai_thich": "Chỉ số QoS Flow Identifier trong tiêu đề PDU Session Container.", "ts": "TS 38.415 §5.5.2"}
        ]
    },
    78: {
        "giai_thich": "Gói tin dữ liệu người dùng GTP-U User Data truyền tải trên giao diện N3; mang gói ICMP Echo Reply đường xuống từ UPF tới gNB kèm trường mở rộng tiêu đề PDU Session Container chỉ thị QFI.",
        "ies": [
            {"ten": "TEID", "giai_thich": "Định danh đường hầm GTP đường xuống của gNB.", "ts": "TS 29.281 §5.1"},
            {"ten": "QFI", "giai_thich": "Chỉ số nhận diện luồng chất lượng dịch vụ QoS của gói tin phản hồi.", "ts": "TS 38.415 §5.5.2"}
        ]
    },
    79: {
        "giai_thich": "Bản tin 5GSM PDU Session Modification Command do mạng phát xuống UE để thay đổi các quy tắc QoS hoặc tham số băng thông của phiên PDU đang hoạt động.",
        "ies": [
            {"ten": "PDU session ID", "giai_thich": "Định danh phiên PDU cần sửa đổi cấu hình.", "ts": "TS 24.501 §9.11.3.41"},
            {"ten": "PTI", "giai_thich": "Chỉ số nhận diện giao dịch thủ tục mạng khởi xướng.", "ts": "TS 24.501 §9.11.3.44"},
            {"ten": "Authorized QoS rules", "giai_thich": "Tập hợp các quy tắc QoS sửa đổi cấp phát cho UE.", "ts": "TS 24.501 §9.11.4.13"}
        ]
    },
    80: {
        "giai_thich": "Bản tin 5GSM PDU Session Modification Complete do UE gửi lên mạng xác nhận thiết bị đã áp dụng thành công các quy tắc QoS mới vừa sửa đổi.",
        "ies": [
            {"ten": "PDU session ID", "giai_thich": "Định danh phiên PDU đã hoàn tất sửa đổi.", "ts": "TS 24.501 §9.11.3.41"},
            {"ten": "PTI", "giai_thich": "Chỉ số giao dịch nhận diện thủ tục hoàn thành.", "ts": "TS 24.501 §9.11.3.44"}
        ]
    },
    81: {
        "giai_thich": "Bản tin 5GSM PDU Session Release Request do UE gửi yêu cầu giải phóng phiên dữ liệu người dùng khi không còn nhu cầu truy cập dịch vụ.",
        "ies": [
            {"ten": "PDU session ID", "giai_thich": "Định danh phiên PDU cần giải phóng.", "ts": "TS 24.501 §9.11.3.41"},
            {"ten": "PTI", "giai_thich": "Chỉ số nhận diện giao dịch giải phóng do UE tạo ra.", "ts": "TS 24.501 §9.11.3.44"},
            {"ten": "5GSM cause", "giai_thich": "Mã lý do giải phóng phiên dữ liệu (thường là #36 Regular deactivation).", "ts": "TS 24.501 §9.11.4.2"}
        ]
    },
    82: {
        "giai_thich": "Bản tin HTTP POST Nsmf_PDUSession_UpdateSMContext do AMF gửi sang SMF yêu cầu giải phóng ngữ cảnh phiên PDU và hủy liên kết tài nguyên tương ứng.",
        "ies": [
            {"ten": "release", "giai_thich": "Cờ chỉ thị giải phóng toàn bộ ngữ cảnh phiên PDU tại SMF.", "ts": "TS 29.502 §6.1.6.2.2"}
        ]
    },
    83: {
        "giai_thich": "Bản tin PFCP Session Deletion Request do SMF gửi tới UPF yêu cầu xóa bỏ hoàn toàn phiên dữ liệu và giải phóng các quy tắc PDR, FAR, QER tương ứng.",
        "ies": [
            {"ten": "Node ID", "giai_thich": "Định danh nút SMF yêu cầu xóa phiên.", "ts": "TS 29.244 §8.2.38"}
        ]
    },
    84: {
        "giai_thich": "Bản tin PFCP Session Deletion Response do UPF trả lời SMF báo cáo đã xóa phiên dữ liệu và giải phóng toàn bộ tài nguyên đường hầm N3/N4 thành công.",
        "ies": [
            {"ten": "Cause", "giai_thich": "Mã nguyên nhân xác nhận phiên đã bị xóa thành công khỏi UPF.", "ts": "TS 29.244 §8.2.1"}
        ]
    },
    85: {
        "giai_thich": "Bản tin NGAP PDUSessionResourceReleaseCommand do AMF gửi tới gNB chỉ thị giải phóng tài nguyên vô tuyến liên kết với phiên PDU vừa bị hủy.",
        "ies": [
            {"ten": "AMF UE NGAP ID", "giai_thich": "Định danh ngữ cảnh kết nối UE phía AMF.", "ts": "TS 38.413 §9.3.3.1"},
            {"ten": "RAN UE NGAP ID", "giai_thich": "Định danh ngữ cảnh kết nối UE phía gNB.", "ts": "TS 38.413 §9.3.3.2"},
            {"ten": "PDU Session Resource To Release List Rel Cmd", "giai_thich": "Danh sách các phiên PDU cần giải phóng tài nguyên vô tuyến.", "ts": "TS 38.413 §9.3.4.7"}
        ]
    },
    86: {
        "giai_thich": "Bản tin RRCReconfiguration gửi tới UE yêu cầu giải phóng kênh mang dữ liệu DRB1 và thực thể SDAP tương ứng với phiên PDU vừa hủy.",
        "ies": [
            {"ten": "radioBearerConfig", "giai_thich": "Cấu hình hủy bỏ thực thể kênh mang dữ liệu DRB khỏi ngăn xếp vô tuyến.", "ts": "TS 38.331 §6.3.2"}
        ]
    },
    87: {
        "giai_thich": "Bản tin RRCReconfigurationComplete do UE gửi lên gNB xác nhận đã giải phóng kênh mang dữ liệu DRB1 thành công khỏi tầng vô tuyến.",
        "ies": [
            {"ten": "rrc-TransactionIdentifier", "giai_thich": "Chỉ số phiên nhận diện giao dịch giải phóng kênh mang hoàn tất.", "ts": "TS 38.331 §6.2.2"}
        ]
    },
    88: {
        "giai_thich": "Bản tin NGAP PDUSessionResourceReleaseResponse do gNB gửi trả lời AMF xác nhận đã hoàn tất giải phóng tài nguyên vô tuyến của phiên PDU.",
        "ies": [
            {"ten": "AMF UE NGAP ID", "giai_thich": "Định danh UE phía AMF.", "ts": "TS 38.413 §9.3.3.1"},
            {"ten": "RAN UE NGAP ID", "giai_thich": "Định danh UE phía gNB.", "ts": "TS 38.413 §9.3.3.2"},
            {"ten": "PDU Session Resource Released List Rel Res", "giai_thich": "Danh sách các phiên PDU đã giải phóng thành công.", "ts": "TS 38.413 §9.3.4.8"}
        ]
    },
    89: {
        "giai_thich": "Bản tin 5GSM PDU Session Release Command do AMF gửi tới UE để xác nhận việc hủy bỏ phiên PDU; mang mã nguyên nhân giải phóng và kết thúc phiên dữ liệu.",
        "ies": [
            {"ten": "PDU session ID", "giai_thich": "Định danh phiên PDU bị giải phóng.", "ts": "TS 24.501 §9.11.3.41"},
            {"ten": "PTI", "giai_thich": "Chỉ số nhận diện giao dịch thủ tục mạng.", "ts": "TS 24.501 §9.11.3.44"},
            {"ten": "5GSM cause", "giai_thich": "Nguyên nhân giải phóng phiên dữ liệu.", "ts": "TS 24.501 §9.11.4.2"}
        ]
    },
    90: {
        "giai_thich": "Bản tin 5GSM PDU Session Release Complete do UE gửi trả lời mạng báo cáo đã hủy phiên PDU và giải phóng tài nguyên địa chỉ IP thành công.",
        "ies": [
            {"ten": "PDU session ID", "giai_thich": "Định danh phiên PDU đã hoàn tất hủy bỏ.", "ts": "TS 24.501 §9.11.3.41"},
            {"ten": "PTI", "giai_thich": "Chỉ số nhận diện giao dịch hoàn tất thủ tục.", "ts": "TS 24.501 §9.11.3.44"}
        ]
    },
    91: {
        "giai_thich": "Bản tin NGAP UEContextReleaseRequest do gNB gửi sang AMF yêu cầu giải phóng ngữ cảnh UE do thiết bị không hoạt động trong khoảng thời gian quy định (User Inactivity).",
        "ies": [
            {"ten": "AMF UE NGAP ID", "giai_thich": "Định danh kết nối UE phía AMF.", "ts": "TS 38.413 §9.3.3.1"},
            {"ten": "RAN UE NGAP ID", "giai_thich": "Định danh kết nối UE phía gNB.", "ts": "TS 38.413 §9.3.3.2"},
            {"ten": "PDU Session Resource List", "giai_thich": "Danh sách các phiên PDU đang gán cho kết nối cần giải phóng.", "ts": "TS 38.413 §9.3.4.5"},
            {"ten": "Cause", "giai_thich": "Nguyên nhân yêu cầu giải phóng ngữ cảnh (User Inactivity).", "ts": "TS 38.413 §9.3.1.2"}
        ]
    },
    92: {
        "giai_thich": "Bản tin NGAP UEContextReleaseCommand do AMF gửi xuống gNB chỉ thị giải phóng kết nối vô tuyến của UE và chuyển trạng thái kết nối về CM-IDLE.",
        "ies": [
            {"ten": "UE NGAP ID pair", "giai_thich": "Cặp định danh gồm AMF UE NGAP ID và RAN UE NGAP ID.", "ts": "TS 38.413 §9.3.3.3"},
            {"ten": "Cause", "giai_thich": "Nguyên nhân giải phóng do mạng chỉ định.", "ts": "TS 38.413 §9.3.1.2"}
        ]
    },
    93: {
        "giai_thich": "Bản tin RRCRelease do gNB gửi xuống UE trên kênh SRB1 giải phóng kết nối vô tuyến RRC, điều khiển UE chuyển từ trạng thái RRC_CONNECTED về trạng thái RRC_IDLE.",
        "ies": [
            {"ten": "rrc-TransactionIdentifier", "giai_thich": "Chỉ số giao dịch của bản tin giải phóng kết nối.", "ts": "TS 38.331 §6.2.2"}
        ]
    },
    94: {
        "giai_thich": "Bản tin NGAP UEContextReleaseComplete do gNB gửi lên AMF xác nhận đã giải phóng toàn bộ ngữ cảnh kết nối vô tuyến của UE thành công.",
        "ies": [
            {"ten": "AMF UE NGAP ID", "giai_thich": "Định danh UE phía AMF trên giao diện N2.", "ts": "TS 38.413 §9.3.3.1"},
            {"ten": "RAN UE NGAP ID", "giai_thich": "Định danh UE phía gNB trên giao diện N2.", "ts": "TS 38.413 §9.3.3.2"}
        ]
    },
    95: {
        "giai_thich": "Bản tin HTTP POST Nsmf_PDUSession_UpdateSMContext do AMF gửi SMF yêu cầu chuyển trạng thái kết nối mặt phẳng người dùng về DEACTIVATED khi UE chuyển sang trạng thái nghỉ.",
        "ies": [
            {"ten": "upCnxState", "giai_thich": "Trạng thái kết nối mặt phẳng người dùng chỉ thị DEACTIVATED.", "ts": "TS 29.502 §6.1.6.2.2"}
        ]
    },
    96: {
        "giai_thich": "Bản tin PFCP Session Modification Request do SMF gửi sang UPF yêu cầu hủy đường hầm chuyển tiếp gói tin đường xuống N3 khi UE chuyển sang chế độ IDLE.",
        "ies": [
            {"ten": "Update FAR", "giai_thich": "Quy tắc cập nhật hành động chuyển tiếp sang chế độ đệm gói (BUFFER) khi có dữ liệu đến.", "ts": "TS 29.244 §8.2.25"}
        ]
    },
    97: {
        "giai_thich": "Bản tin PFCP Session Modification Response do UPF trả lời SMF xác nhận đã kích hoạt chế độ đệm gói tin đường xuống thành công.",
        "ies": [
            {"ten": "Cause", "giai_thich": "Mã nguyên nhân xác nhận cập nhật thành công (Request accepted).", "ts": "TS 29.244 §8.2.1"}
        ]
    },
    98: {
        "giai_thich": "Bản tin RRCRelease mang cấu hình suspendConfig gửi xuống UE chỉ thị chuyển từ RRC_CONNECTED sang trạng thái RRC_INACTIVE; cấp định danh I-RNTI để khôi phục nhanh kết nối.",
        "ies": [
            {"ten": "suspendConfig", "giai_thich": "Cấu hình tạm ngưng chứa fullI-RNTI, shortI-RNTI, chu kỳ tìm gọi và timer t380.", "ts": "TS 38.331 §6.3.2"}
        ]
    },
    99: {
        "giai_thich": "Bản tin RRCResumeRequest gửi từ UE trên SRB0 qua UL-CCCH1 xin khôi phục kết nối từ trạng thái RRC_INACTIVE; mang định danh fullI-RNTI và mã toàn vẹn resumeMAC-I tính từ khóa cũ.",
        "ies": [
            {"ten": "resumeIdentity", "giai_thich": "Định danh khôi phục I-RNTI đầy đủ 40 bit của UE.", "ts": "TS 38.331 §6.3.3"},
            {"ten": "resumeMAC-I", "giai_thich": "Mã xác thực toàn vẹn 16 bit bảo vệ bản tin khôi phục kết nối.", "ts": "TS 38.331 §6.3.3"},
            {"ten": "resumeCause", "giai_thich": "Nguyên nhân khôi phục kết nối (mo-Signalling, mo-Data).", "ts": "TS 38.331 §6.2.2"}
        ]
    },
    100: {
        "giai_thich": "Bản tin RRCResume do gNB gửi xuống UE trên SRB1 qua DL-DCCH chấp thuận khôi phục kết nối; cung cấp cấu hình khôi phục kênh mang và đưa UE trở lại trạng thái RRC_CONNECTED.",
        "ies": [
            {"ten": "radioBearerConfig", "giai_thich": "Cấu hình khôi phục các kênh mang vô tuyến đã lưu trước đó.", "ts": "TS 38.331 §6.3.2"}
        ]
    }
}
