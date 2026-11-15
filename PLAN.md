# PLAN.md — Kế hoạch Kỹ thuật và Kiến trúc Hệ thống Emu5G

---

## 1. Kiến trúc Hệ thống và Phân bổ Tiến trình

### 1.1 Nguyên tắc Emulation Đa Tiến trình
Mỗi Thực thể Mạng (Network Function - NF) là **một tiến trình Python 3.12 độc lập**, chạy đồng thời trên máy chủ Windows. Các tiến trình hoàn toàn không chia sẻ biến toàn cục hay bộ nhớ trong; mọi giao tiếp đều thông qua socket mạng tiêu chuẩn trên dải loopback `127.0.0.0/8`.

```
 +----------------------------------------------------------------------------------------------------+
 |                                          TRÌNH DUYỆT WEB                                           |
 |  (Sơ đồ tuần tự trực tiếp, Cây giải mã chi tiết, Bảng Hex thô, Giải thích tiếng Việt, Nút Tiếp)    |
 +--------------------------------------------------+-------------------------------------------------+
                                                    | HTTP / WebSocket (127.0.0.100:8080)
                                                    v
 +----------------------------------------------------------------------------------------------------+
 |                            BỘ THU TRUNG TÂM (Central Trace Collector)                              |
 |   - Lắng nghe sự kiện từ mọi NF qua TCP 127.0.0.100:9999 (khung JSON độ dài 1 MiB max)           |
 |   - Gán số thứ tự đơn điệu tăng dần duy nhất (seq) cho mọi sự kiện                                 |
 |   - Tự phân tích raw_hex để sinh cây giải mã decode_tree (Single Source of Truth)                  |
 |   - Đóng gói xuất vết pcapng chuẩn: Exported PDU (linktype 252), SCTP với CRC32c little-endian     |
 |   - Điều phối Đồng hồ ảo (SimClock) và chế độ "Đi từng bước" (Step-by-step)                        |
 +----------------------------------^-----------------------------------------------------------------+
                                    | Sự kiện Trace (TCP 127.0.0.100:9999)
                                    |
      +---------------+-------------+-------------+---------------+---------------+
      |               |                           |               |               |
 +----+----+     +----+----+                 +----+----+     +----+----+     +----+----+
 |  UE#1   |     |  gNB#1  |                 |   AMF   |     |  AUSF   |     |   UDM   |
 | Process |     | Process |                 | Process |     | Process |     | Process |
 +----+----+     +----+----+                 +----+----+     +----+----+     +----+----+
      ^               ^                           ^               ^               ^
      |      Uu       |            N2             |      SBI      |      SBI      |
      |  (qua Air)    |   (TCP có khung độ dài)   |   (HTTP/1.1)  |   (HTTP/1.1)  |
 +----+---------------+----+                      +---------------+---------------+
 |     TIẾN TRÌNH "AIR"    |                              | SBI (HTTP/1.1 JSON)
 |  - Tính PL/RSRP/SINR    |                         +----+----+     +----+----+
 |  - Lọc quảng bá MIB/SIB |                         |   SMF   |<===>|   PCF   |
 |  - Tranh chấp RACH Msg1 |                         | Process | SBI | Process |
 +----+--------------------+                         +----+----+     +----+----+
      | (Uu)          | N3 (GTP-U UDP 2152)               | N4 (PFCP UDP 8805)
      v               +-----------------------------------+
 +----+----+                                              v
 |  UE#2   |                                         +----+----+
 | Process |                                         |   UPF   |<====> INTERNET (MOCK)
 +---------+                                         | Process |
                                                     +---------+
```

### 1.2 Bảng Phân bổ IP Loopback và Cổng Socket (Tránh Lỗi Windows 10048)
Trên hệ điều hành Windows, việc nhiều tiến trình cùng bind vào `127.0.0.1` với cùng một cổng (ví dụ cổng GTP-U 2152 trên cả gNB và UPF, cổng PFCP 8805 trên cả SMF và UPF, cổng GTPv2-C 2123 trên MME/SGW/PGW, hoặc cổng Xn 38422 trên hai gNB) sẽ gây ra xung đột địa chỉ socket `WSAEADDRINUSE (Error 10048)`.
Tùy chọn `SO_REUSEADDR` trên Windows cho phép socket sau cướp cổng và làm gói tin đến bị phân phối bất định.

**Giải pháp triệt để:** Cấp phát cho mỗi Thực thể Mạng (NF) một **địa chỉ IP Loopback riêng biệt** trong dải `127.0.0.x`. Mọi socket chỉ bind đúng IP của tiến trình mình, tuyệt đối không bind `0.0.0.0` hoặc `127.0.0.1` chung:

| Tiến trình Thực thể | Địa chỉ IP Loopback | Cổng Lắng nghe & Giao thức | Giao diện tương ứng | Giao thức 3GPP |
| :--- | :--- | :--- | :--- | :--- |
| **Air** (Kênh vô tuyến) | `127.0.0.1` | `TCP 38400` (Hub vô tuyến) | Kênh không gian | Vô tuyến giả lập |
| **gNB#1** (Serving Cell) | `127.0.0.2` | `TCP 38401` (Uu - tới Air)<br>`TCP 38412` (N2)<br>`UDP 2152` (N3 GTP-U)<br>`TCP 38422` (Xn) | Uu, N2, N3, Xn | NR RRC, NGAP, GTP-U, XnAP |
| **gNB#2** (Neighbor Cell) | `127.0.0.3` | `TCP 38401` (Uu - tới Air)<br>`TCP 38412` (N2)<br>`UDP 2152` (N3 GTP-U)<br>`TCP 38422` (Xn) | Uu, N2, N3, Xn | NR RRC, NGAP, GTP-U, XnAP |
| **SMF** | `127.0.0.4` | `TCP 80` (SBI)<br>`UDP 8805` (N4 PFCP) | SBI, N4 | HTTP/1.1 JSON, PFCP |
| **AMF** | `127.0.0.5` | `TCP 38412` (N2 NGAP)<br>`TCP 80` (SBI)<br>`UDP 2123` (N26 GTPv2-C tới MME) | N2, SBI, N26 | NGAP, HTTP/1.1 JSON, GTPv2-C |
| **UPF** | `127.0.0.7` | `UDP 8805` (N4 PFCP)<br>`UDP 2152` (N3 GTP-U) | N4, N3 | PFCP, GTP-U |
| **AUSF** | `127.0.0.8` | `TCP 80` (SBI) | SBI | HTTP/1.1 JSON |
| **UDM** | `127.0.0.9` | `TCP 80` (SBI) | SBI | HTTP/1.1 JSON |
| **PCF** | `127.0.0.10`| `TCP 80` (SBI) | SBI | HTTP/1.1 JSON |
| **UE#1** | `127.0.0.11`| `TCP 38401` (Uu - tới Air) | Uu | NR RRC, 5GS NAS |
| **UE#2** | `127.0.0.12`| `TCP 38401` (Uu - tới Air) | Uu | NR RRC, 5GS NAS |
| **eNB#1** (4G Serving Cell) | `127.0.0.20`| `TCP 36401` (Uu - tới Air)<br>`TCP 36412` (S1-MME)<br>`UDP 2152` (S1-U)<br>`TCP 36422` (X2) | Uu, S1-MME, S1-U, X2 | LTE RRC, S1AP, GTP-U, X2AP |
| **MME#1** | `127.0.0.21`| `TCP 36412` (S1-MME)<br>`UDP 2123` (S11/S10/N26 GTPv2-C)<br>`TCP 3868` (S6a) | S1-MME, S11, S10, N26, S6a | S1AP, GTPv2-C, Diameter |
| **SGW** | `127.0.0.22`| `UDP 2123` (S11 GTPv2-C)<br>`UDP 2152` (S1-U/S5-U) | S11, S1-U, S5/S8 | GTPv2-C, GTP-U |
| **PGW** | `127.0.0.23`| `UDP 2123` (S5/S8 GTPv2-C)<br>`UDP 2152` (S5/S8 GTP-U)<br>`TCP 3868` (Gx) | S5/S8, Gx | GTPv2-C, GTP-U, Diameter |
| **HSS** | `127.0.0.24`| `TCP 3868` (S6a/Cx Diameter) | S6a, Cx | Diameter (RFC 6733 / TS 29.272 / TS 29.228) |
| **PCRF** | `127.0.0.25`| `TCP 3868` (Gx/Rx Diameter) | Gx, Rx | Diameter (TS 29.212 / TS 29.214) |
| **P-CSCF / S-CSCF** | `127.0.0.26`| `UDP 5060` (SIP)<br>`TCP 3868` (Rx/Cx) | SIP, Rx, Cx | SIP (RFC 3261), Diameter (P-CSCF kiêm S-CSCF cho IMS) |
| **MME#2** (Target MME) | `127.0.0.27`| `TCP 36412` (S1-MME)<br>`UDP 2123` (S10 GTPv2-C) | S1-MME, S10 | S1AP, GTPv2-C (thử nghiệm TAU đổi MME) |
| **eNB#2** (4G Neighbor Cell) | `127.0.0.28`| `TCP 36401` (Uu - tới Air)<br>`TCP 36412` (S1-MME)<br>`UDP 2152` (S1-U)<br>`TCP 36422` (X2) | Uu, S1-MME, S1-U, X2 | LTE RRC, S1AP, GTP-U, X2AP (thử nghiệm X2/S1 HO) |
| **Central Collector** | `127.0.0.100`| `TCP 9999` (Trace Collector & Clock Master)<br>`TCP 8080` (Web Server & WS) | Quản lý & Giám sát | JSON Stream, WebSocket, HTTP, SimClock TICK/GRANT |

### 1.3 Tiến trình "Air" (Mô phỏng Môi trường Kênh Vô tuyến)
Tiến trình `Air` đóng vai trò môi trường truyền dẫn không dây, kết nối giữa các trạm (gNB/eNB) và các máy đầu cuối (UE):
1. **Phân phối Bản tin Quảng bá (Broadcast Distribution):**
   - gNB gửi MIB, SIB1..5 định kỳ tới `Air`.
   - `Air` tính toán suy hao (Pathloss) và RSRP tại tọa độ hiện thời của từng UE.
   - `Air` chuyển tiếp bản tin tới UE nếu mức tín hiệu vượt ngưỡng nhạy thu vật lý (Physical Sensitivity Threshold) cấu hình trong `radio_config.yaml` (ví dụ: $RSRP \ge -140\text{ dBm}$), **tuyệt đối không lọc theo tiêu chí $Q_{rxlevmin}$ của SIB1**.
   - Việc đánh giá cell có thỏa mãn điều kiện phục vụ hay không ($S_{rxlev} > 0$) hoàn toàn do UE tự tính toán nội bộ sau khi giải mã SIB1 theo đúng chuẩn 3GPP TS 38.304.
2. **Tranh chấp Truy nhập Ngẫu nhiên (PRACH Contention Resolution):**
   - Khi UE gửi Msg1 Preamble, bản tin được gửi tới `Air` kèm chỉ số Preamble và khe thời gian (slot).
   - Nếu hai UE (UE#1 và UE#2) cùng phát **cùng một chỉ số Preamble** trong cùng một khe thời gian:
     - `Air` chuyển tiếp cả 2 tới gNB. gNB gửi Msg2 RAR cấp chung một TC-RNTI và UL Grant.
     - Cả hai UE cùng phát Msg3 `RRCSetupRequest` (mang identity riêng: randomValue khác nhau).
     - gNB chỉ gửi Msg4 `RRCSetup` phản hồi cho 1 UE duy nhất (thắng tranh chấp Contention Resolution qua UE Contention Resolution Identity MAC CE).
     - UE thứ hai nhận thấy identity không khớp sẽ hủy thủ tục RACH, lùi thời gian ngẫu nhiên (Backoff) và thực hiện lại PRACH.

### 1.4 Ngăn xếp Uu Tối thiểu (Minimal PDCP Stack trên Uu)
Để đảm bảo an ninh AS là **tính toán thật** theo TS 38.331 và TS 33.501 chứ không phải giả lập:
1. **Thực thể PDCP (PDCP Entity):**
   - Thiết lập độc lập cho SRB1 (sau RRCSetup), SRB2 (sau InitialContextSetup) và DRB (sau PDU Session Establishment).
   - Duy trì số đếm tuần tự `SN` (Sequence Number 12 bit) và `COUNT` 32 bit ($HFN \times 4096 + SN$).
2. **Bảo vệ Toàn vẹn (Integrity Protection - 128-NIA2):**
   - Kích hoạt sau bản tin `SecurityModeCommand` thành công.
   - Dẫn xuất khóa theo TS 33.501 Annex A.8 (Bảng A.8-1):
     $FC = \text{0x69}$, Bộ phân biệt loại thuật toán $P0 = \text{0x04}$ (N-RRC-int), Mã định danh thuật toán $P1 = \text{0x02}$ (128-NIA2):
     $$K_{RRCint} = \text{KDF}(K_{gNB}, \text{0x69}, P0=\text{b'\x04'}, P1=\text{b'\x02'})[-16:]$$
   - Tham số đầu vào thuật toán 128-NIA2 (TS 33.501 §D.2):
     - `COUNT`: 32 bit ($HFN \times 4096 + SN$).
     - `BEARER`: 5 bit (SRB ID - 1 theo TS 38.323 §5.9; với SRB1 mang giá trị `0`, SRB2 mang giá trị `1`).
     - `DIRECTION`: 1 bit (`0` cho Uplink, `1` cho Downlink).
     - `LENGTH`: Độ dài dữ liệu PDU tính theo bit.
   - Bản tin nhận nếu sai MAC-I sẽ bị hủy bỏ (Integrity Check Failure).
3. **Mã hóa Bảo mật (Ciphering - 128-NEA2):**
   - Mã hóa tải tin PDU bằng AES-128-CTR theo TS 33.501 Annex A.8 (Bảng A.8-1):
     $FC = \text{0x69}$, $P0 = \text{0x03}$ (N-RRC-enc), $P1 = \text{0x02}$ (128-NEA2):
     $$K_{RRCenc} = \text{KDF}(K_{gNB}, \text{0x69}, P0=\text{b'\x03'}, P1=\text{b'\x02'})[-16:]$$
   - Với an ninh dữ liệu người dùng (UP Security):
     $$K_{UPint} = \text{KDF}(K_{gNB}, \text{0x69}, P0=\text{b'\x06'}, P1=\text{b'\x02'})[-16:]$$
     $$K_{UPenc} = \text{KDF}(K_{gNB}, \text{0x69}, P0=\text{b'\x05'}, P1=\text{b'\x02'})[-16:]$$
4. **Tầng RLC / MAC:**
   - Hoạt động ở mức logic: đóng gói khung tin, cấp phát định danh C-RNTI, chèn MAC CE Contention Resolution.

### 1.5 Bẫy Bảo mật và Xử lý Lỗi Runtime
- **Bảo mật Socket:** Mọi socket chỉ bind vào dải IP `127.0.0.x`, tuyệt đối không bao giờ bind `0.0.0.0` để ngăn ngừa truy cập từ mạng ngoài.
- **Giới hạn Dòng JSON:** Collector phân tích sự kiện bằng `json.loads` với giới hạn kích thước tối đa 1 MiB/dòng, không dùng `pickle` hay `eval`.
- **Khóa Thử nghiệm:** Toàn bộ khóa bí mật ($K$, $OP_c$, $K_{gNB}$) ghi nhận trong trace là khóa kiểm thử chuẩn 3GPP TS 35.208, không bao giờ dùng khóa thật của SIM thương mại.
- **Đóng khung TCP:** Mọi kết nối TCP nội bộ dùng tiền tố độ dài 4-byte Big-endian; bên nhận bắt buộc dùng cơ chế `readexactly(n)` để chống dính hoặc cắt gói.
- **Hàng đợi Trace Bất đồng bộ:** Khi Collector bận hoặc ngắt kết nối, các NF gửi sự kiện qua hàng đợi không chặn (`asyncio.Queue(maxsize=1000)`). Khi hàng đợi đầy, NF loại bỏ sự kiện và ghi nhận số lượng drop thay vì làm tắc nghẽn luồng xử lý báo hiệu.
- **Định danh Tách biệt Cho 2 UE:** C-RNTI, RAN-UE-NGAP-ID, AMF-UE-NGAP-ID, UPF TEID và 5G-GUTI được cấp phát qua các bộ đếm riêng biệt độc lập tại từng NF, kiểm thử không bao giờ trùng lặp.

---

## 2. Định dạng Xuất PCAPNG và Bảng Ánh xạ Duy nhất

### 2.1 Ràng buộc của Wireshark / tshark (Phiên bản 4.6.9)
1. **GSMTAP không hỗ trợ NR RRC:** Wireshark chỉ hỗ trợ GSMTAP đến type 20; type 13 là LTE RRC. Khi đóng gói NR MIB qua GSMTAP type 13, Wireshark giải mã nhầm thành LTE MIB; đóng gói type khác sẽ bị rơi về `gsmtap:data`.
2. **TCP thô bị coi là Data:** Bản tin NGAP gửi qua TCP thuần túy dù có 4-byte độ dài sẽ bị Wireshark nhận diện là `eth:ip:tcp:data`.
3. **Giải pháp chuẩn:**
   - Sử dụng định dạng **Exported PDU (linktype 252 - `LINKTYPE_WIRESHARK_UPPER_PDU`)** với Tag 12 (`EXP_PDU_TAG_DISSECTOR_NAME`) chứa tên dissector chuẩn của Wireshark. Tag 12 kết thúc bằng byte `0x00` và được đệm (padding) về bội số của 4 byte.
   - Bản tin NGAP/S1AP/XnAP được đóng gói thành khung hoàn chỉnh: **Ethernet + IPv4 (Proto 132) + SCTP DATA chunk (PPID tương ứng)** với trường kiểm tra **CRC32c tính đúng và ghi dạng Little-Endian** (RFC 4960 Phụ lục B).

### 2.2 Bảng Ánh xạ Đóng gói PCAPNG Duy nhất (Single Source of Truth)

| Giao thức / Kênh | Định dạng Đóng gói PCAPNG | Tham số Kỹ thuật Chi tiết | Dissector Wireshark |
| :--- | :--- | :--- | :--- |
| **NR RRC MIB** | Exported PDU (linktype 252) | Tag 12 = `nr-rrc.bcch.bch\0` | `nr-rrc.bcch.bch` |
| **NR RRC SIB1..5** | Exported PDU (linktype 252) | Tag 12 = `nr-rrc.bcch.dl.sch\0` | `nr-rrc.bcch.dl.sch` |
| **NR RRC UL-CCCH** | Exported PDU (linktype 252) | Tag 12 = `nr-rrc.ul.ccch\0` | `nr-rrc.ul.ccch` |
| **NR RRC DL-CCCH** | Exported PDU (linktype 252) | Tag 12 = `nr-rrc.dl.ccch\0` | `nr-rrc.dl.ccch` |
| **NR RRC UL-DCCH** | Exported PDU (linktype 252) | Tag 12 = `nr-rrc.ul.dcch\0` | `nr-rrc.ul.dcch` |
| **NR RRC DL-DCCH** | Exported PDU (linktype 252) | Tag 12 = `nr-rrc.dl.dcch\0` | `nr-rrc.dl.dcch` |
| **NR RRC Paging** | Exported PDU (linktype 252) | Tag 12 = `nr-rrc.pcch\0` | `nr-rrc.pcch` |
| **LTE RRC BCCH/CCCH/DCCH/PCCH** | Exported PDU (linktype 252) | Tag 12 = `lte-rrc.bcch.bch\0`, `lte-rrc.bcch.dl.sch\0`, `lte-rrc.ul.ccch\0`, `lte-rrc.dl.ccch\0`, `lte-rrc.ul.dcch\0`, `lte-rrc.dl.dcch\0`, `lte-rrc.pcch\0` (dùng dấu gạch ngang chuẩn) | `lte-rrc.*` |
| **5GS NAS (Đứng riêng)** | Exported PDU (linktype 252) | Tag 12 = `nas-5gs\0` | `nas-5gs` |
| **EPS NAS (Đứng riêng)** | Exported PDU (linktype 252) | Tag 12 = `nas-eps\0` | `nas-eps` |
| **MAC-NR** (Msg2 RAR) | Khung UDP Framing Wireshark | Heuristic `mac_nr_udp`: chuỗi nhận diện `"mac-nr"` + thẻ ngữ cảnh RNTI type, direction, RNTI rồi payload | `mac-nr` |
| **MAC-LTE** (LTE Msg2 RAR) | Khung UDP Framing Wireshark | Heuristic `mac_lte_udp`: chuỗi nhận diện `"mac-lte"` + context tags rồi payload | `mac-lte` |
| **Msg1 PRACH Preamble** | Không ghi PCAP | Tín hiệu vật lý (PHY/Radio Event), ghi sự kiện `kind="phy"` trong trace của Collector | Không có trong pcap |
| **NGAP** (N2) | Eth + IPv4 + SCTP DATA | IPv4 Proto 132, PPID = `60`, CRC32c Little-Endian | `ngap` |
| **S1AP** (S1-MME) | Eth + IPv4 + SCTP DATA | IPv4 Proto 132, PPID = `18`, CRC32c Little-Endian | `s1ap` |
| **XnAP** (Xn) | Eth + IPv4 + SCTP DATA | IPv4 Proto 132, PPID = `61`, CRC32c Little-Endian | `xnap` |
| **X2AP** (X2) | Eth + IPv4 + SCTP DATA | IPv4 Proto 132, PPID = `27`, CRC32c Little-Endian | `x2ap` |
| **PFCP** (N4) | UDP Cổng 8805 | Header PFCP 3GPP TS 29.244 (SEID, Msg Type, TLVs) | `pfcp` |
| **GTP-U** (N3 / S1-U) | UDP Cổng 2152 | Header GTP-U 3GPP TS 29.281 (TEID, QFI ext hdr) | `gtp` |
| **GTPv2-C** (S11 / S5 / S10 / N26) | UDP Cổng 2123 | Header GTPv2-C 3GPP TS 29.274 (TEID, Msg Type) | `gtpv2` |
| **SBI** (HTTP/1.1 JSON) | TCP Cổng 80 | HTTP/1.1 RESTful Request/Response, Content-Type: application/json | `http` |
| **Diameter** (S6a / Gx / Rx / Cx) | TCP Cổng 3868 | Diameter RFC 6733 / TS 29.272 / TS 29.212 / TS 29.214 | `diameter` |
| **SIP** (VoLTE Signaling) | UDP Cổng 5060 | Session Initiation Protocol RFC 3261 | `sip` |
| **NAS Sau SMC (128-NEA2)** | Ghi 2 Khung liên tiếp | Khung 1: Hex mã hóa thực trên dây.<br>Khung 2: Exported PDU `nas-5gs` chứa bản rõ kèm comment `plaintext` | `nas-5gs` |

### 2.3 Sáu Tiêu chí Kiểm chứng File PCAPNG Bằng tshark

Mọi lệnh tshark kiểm chứng file `.pcapng` bắt buộc kích hoạt các bộ giải mã heuristic MAC: `--enable-heuristic mac_nr_udp --enable-heuristic mac_lte_udp` và vượt qua toàn bộ 6 điều kiện đồng thời:
1. `tshark --enable-heuristic mac_nr_udp --enable-heuristic mac_lte_udp -r trace.pcapng -Y _ws.malformed` $\rightarrow$ **0 gói tin**.
2. `tshark --enable-heuristic mac_nr_udp --enable-heuristic mac_lte_udp -r trace.pcapng -Y "_ws.expert.severity >= 6291456"` $\rightarrow$ **0 cảnh báo** (không có lỗi hay cảnh báo từ Warning trở lên).
3. `tshark --enable-heuristic mac_nr_udp --enable-heuristic mac_lte_udp -r trace.pcapng -Y "data && !gtp && !icmp && !http"` $\rightarrow$ **0 gói tin** (không gói nào bị rơi về dạng data thô chưa mổ xẻ).
4. `frame.protocols` và `_ws.col.Info` phải khớp chính xác với danh sách bản tin mong đợi trong `EXPECTED_FRAMES` (bao gồm cả các khung MAC-NR RAR và MAC-LTE RAR, kiểm tra suffix và substring).
5. **Tuyệt đối không có khung nào giải mã thất bại chỉ dừng lại ở `frame.protocols == "exported_pdu"`** (phải phân rã trọn vẹn đến tầng giao thức con như `exported_pdu:nr-rrc`, `exported_pdu:nas-5gs`, `exported_pdu:lte_rrc`).
6. `tshark --enable-heuristic mac_nr_udp --enable-heuristic mac_lte_udp -o sctp.checksum:crc32c -r trace.pcapng -Y "sctp.checksum.status == 0"` $\rightarrow$ **0 dòng** (kiểm chứng tính hợp lệ của trường SCTP Checksum CRC32c độc lập bằng tshark, không dùng lại hàm Python đã sinh ra nó).

---

## 3. Kết quả Tự Kiểm thử Thư viện Thực tế (Verbatim Output từ tools/feasibility/run_all.py)

Tuân thủ nghiêm ngặt yêu cầu: *"Mọi số liệu dán vào PLAN phải chạy lại được bằng script có trong repo"*, dưới đây là kết quả thực thi thực tế của `tools/feasibility/run_all.py` trên môi trường Windows 10 với Python 3.12 và `D:\Tools\Wireshark\tshark.exe` (Wireshark 4.6.9):

```text
CryptoMobile Python module not found, unable to handle 5G NAS security
=== PHẦN 1: KIỂM THỬ MÃ HÓA / GIẢI MÃ BẢN TIN (pycrate) ===
[OK ] NR MIB: 3 byte, re-encode == 4b6604...
[OK ] NR SIB1: 74 byte, re-encode == 6c8115901040040200000200000020300884001208206490828018000031...
[OK ] NR RRCSetupRequest: 6 byte, re-encode == 1b4b4b4b4b46...
[OK ] NR UECapabilityInformation: 18 byte, re-encode == 4c8203800000e0100001001014400004d000...
[OK ] 5GS Registration Request: 23 byte, parse err=0, hex=7e004179000d0100f1100000000000000000102e02f0f0
[OK ] NGAP InitialUEMessage: 70 byte, re-encode == 000f404200000500550002000100260018177e004179000d0100f1100000...
[OK ] LTE SIB2: 25 byte, re-encode == 00000c61bf6c8160ca0a700200000801817f65ab96d0c2c1c0...
[OK ] S1AP InitialContextSetupRequest: 101 byte, re-encode == 000900610000060000000200010008000200010042000a1805f5e1006002...

=== PHẦN 2: KIỂM THỬ THUẬT TOÁN MẬT MÃ (TS 35.208 & KDF) ===
[OK ] Milenage TS 35.208 Test Set 1:
      OPc = cd63cb71954a9f4e48a5994e37a02baf (KHỚP)
      f1  = 4a9ffac354dfafb3 (KHỚP chuẩn 4a9ffac354dfafb3)
      f1* = 01cfaf9ec4e871e9 (KHỚP)
      f2  = a54211d5e3ba50bf (KHỚP)
      f3  = b40ba9a3c58b2a05bbf0d987b21bf8cb (KHỚP)
      f4  = f769bcd751044604127672711c6d3441 (KHỚP)
      f5  = aa689c648370 (KHỚP)
      f5* = 451e8beca43b (KHỚP)
[OK ] RFC 4231 TC2 HMAC-SHA-256: 5bdcc146bf60754e... (KHỚP)
[INFO] Chuỗi phái sinh 5G KDF (TS 33.501 Annex A - công thức chuẩn, chờ đối chuẩn trace Open5GS sau T0.0a):
      K_AUSF   = 474698caf02cc715db2ec0726510cfee6caa5bb1a649cb01224f2e23af94de1b
      RES*     = f236a7417272bfb2d66d4d670733b527
      K_SEAF   = 8dff166c02edd5b177950d50cdd3fe93756cc53951856a95cb5ee9aabd35e220
      K_AMF    = daae216bc3dc9c6e0db9e56d2b744ea247d67eed51fdf2411847d056ec45a666
      K_NASint = 06c661bdcb505f1690bea90685d939f5 (128-NIA2)
      K_NASenc = d4c73a6303aa6b0cae734c0518134f1e (128-NEA2)
      K_gNB    = d5b4598dcce4a0ce1232001e8ebe0d4d312226c08928239324639f0865d7ea9d

=== PHẦN 3: ĐÓNG GÓI PCAPNG VÀ KIỂM CHỨNG TSHARK ===
[OK ] Đã ghi 11 gói tin chuẩn vào D:\InternViettel\Emu5G\out\feasibility.pcapng
[OK ] tshark _ws.malformed: 0 gói (PASS)
[OK ] tshark expert severity >= warning: 0 cảnh báo (PASS)
[OK ] tshark data fallback: 0 gói (PASS)
[OK ] tshark frame protocols & info: 11/11 khung khớp chuẩn (PASS)

Chi tiết các khung giải mã thành công trong feasibility.pcapng:
  1	exported_pdu:nr-rrc	MIB
  2	exported_pdu:nr-rrc	SIB1 
  3	exported_pdu:nr-rrc	RRC Setup Request
  4	exported_pdu:nr-rrc	UE Capability Information
  5	exported_pdu:nas-5gs	Registration request
  6	eth:ethertype:ip:sctp:ngap:ngap:nas-5gs	InitialUEMessage, Registration request [RRCEstablishmentCause=mo-Signalling]
  7	exported_pdu:lte_rrc	SystemInformation [ SIB2 ]
  8	eth:ethertype:ip:sctp:s1ap	InitialContextSetupRequest
  9	eth:ethertype:ip:udp:pfcp	PFCP Association Setup Request
  10	eth:ethertype:ip:udp:gtp:ip:icmp:data	Echo (ping) request  id=0x0001, seq=1/256, ttl=64
  11	eth:ethertype:ip:tcp:http:json	POST /nausf-auth/v1/ue-authentications HTTP/1.1 , JSON (application/json)

=======================================================
  TOÀN BỘ KIỂM THỬ KHẢ THI (FEASIBILITY) ĐẠT 100%!
=======================================================
```

---

## 4. Mô hình Kênh Vô tuyến và Công thức Tính toán Định lượng

### 4.1 Mô hình Suy hao Kênh Truyền 3GPP TR 38.901 UMa (Băng n41, fc = 2.55 GHz)
Áp dụng mô hình Urban Macro (UMa) theo 3GPP TR 38.901 Bảng 7.4.1-1:
- Băng tần số chuẩn hóa: **Băng n41** (TDD, $f_c = 2.55\text{ GHz}$, NR-ARFCN 510000, khớp tuyệt đối với tham số `freqBandIndicatorNR = 41` trong SIB1 đã mã hóa).
- Chiều cao ăng-ten trạm gNB: $h_{\text{BS}} = 25\text{ m}$.
- Chiều cao máy đầu cuối: $h_{\text{UT}} = 1.5\text{ m}$.
- Khoảng cách 2D ($d_{\text{2D}}$) và 3D ($d_{\text{3D}} = \sqrt{d_{\text{2D}}^2 + (h_{\text{BS}} - h_{\text{UT}})^2}$).
- Khoảng cách điểm gãy (Break-point distance):
  $$d'_{\text{BP}} = 4 \cdot \frac{(h_{\text{BS}} - 1.0) \cdot (h_{\text{UT}} - 1.0) \cdot f_c}{c} = 4 \cdot \frac{24 \cdot 0.5 \cdot 2.55 \times 10^9}{3 \times 10^8} = \mathbf{408.00\text{ m}}$$

**Công thức Suy hao (Pathloss):**
- **Đường truyền thẳng (LOS):**
  - Khi $10\text{ m} \le d_{\text{2D}} \le d'_{\text{BP}}$:
    $$\text{PL}_{\text{LOS}}(d_{\text{2D}}) = 28.0 + 22.0 \log_{10}(d_{\text{3D}}) + 20 \log_{10}(f_c)$$
  - Khi $d'_{\text{BP}} < d_{\text{2D}} \le 5000\text{ m}$:
    $$\text{PL}_{\text{LOS}}(d_{\text{2D}}) = 28.0 + 40.0 \log_{10}(d_{\text{3D}}) + 20 \log_{10}(f_c) - 9.0 \log_{10}\left((d'_{\text{BP}})^2 + (h_{\text{BS}} - h_{\text{UT}})^2\right)$$
- **Đường truyền che khuất (NLOS) với hệ số chuẩn xác 39.08:**
  $$\text{PL}_{\text{NLOS}}'(d_{\text{2D}}) = 13.54 + \mathbf{39.08} \log_{10}(d_{\text{3D}}) + 20 \log_{10}(f_c) - 0.6(h_{\text{UT}} - 1.5)$$
  $$\text{PL}_{\text{NLOS}}(d_{\text{2D}}) = \max\left(\text{PL}_{\text{LOS}}(d_{\text{2D}}), \text{PL}_{\text{NLOS}}'(d_{\text{2D}})\right)$$

### 4.2 Tính toán Công suất Phát trên mỗi Phần tử Tài nguyên (RE) và RSRP
- Băng thông cấu hình: $BW = 100\text{ MHz}$, SCS = $30\text{ kHz}$ $\rightarrow 273\text{ PRBs}$.
- Số RE trên toàn dải tần: $N_{\text{RE}} = 273 \times 12 = 3276\text{ REs}$.
- Tổng công suất phát của gNB: $P_{tx} = 40\text{ W} = 46.0\text{ dBm}$.
- Công suất phát trên mỗi phần tử tài nguyên phát sóng (Reference Signal Transmit Power):
  $$P_{tx\_RE} = 46.0 - 10 \log_{10}(3276) = 46.0 - 35.1534 = \mathbf{10.85\text{ dBm}}$$ (chính xác: $10.84656\text{ dBm}$).

**Bảng Cấu hình Trạm và Tần số (Single Source of Truth - radio_config.yaml):**

| Tham số Cấu hình | Cell Serving (gNB#1) | Cell Neighbor (gNB#2) | Trạm 4G LTE (eNB) |
| :--- | :--- | :--- | :--- |
| **RAT** | 5G NR (SA) | 5G NR (SA) | 4G LTE |
| **Băng tần (Band)** | Band n41 (TDD) | Band n41 (TDD) | Band 3 (FDD) |
| **Tần số sóng mang ($f_c$)** | $2.55\text{ GHz}$ (NR-ARFCN 510000) | $2.55\text{ GHz}$ (NR-ARFCN 510000) | $1.835\text{ GHz}$ (EARFCN 1500) |
| **Băng thông ($BW$)** | $100\text{ MHz}$ (273 PRBs, SCS 30 kHz) | $100\text{ MHz}$ (273 PRBs, SCS 30 kHz) | $20\text{ MHz}$ (100 PRBs, SCS 15 kHz) |
| **Định danh Cell (PCI)** | `1` | `2` | `101` |
| **Tracking Area Code (TAC)** | `1` | `2` | `1` |
| **Tọa độ vị trí $(X, Y)$** | $(0\text{ m}, 0\text{ m})$ | $(1200\text{ m}, 0\text{ m})$ | $(0\text{ m}, 0\text{ m})$ |
| **Công suất phát ($P_{tx}$)** | $46.0\text{ dBm}$ ($40\text{ W}$) | $46.0\text{ dBm}$ ($40\text{ W}$) | $46.0\text{ dBm}$ ($40\text{ W}$) |

**Số liệu Nghiệm thu RSRP Sinh bằng Script (`tools/feasibility/radio_numbers.py`):**
```text
=== THÔNG SỐ VÔ TUYẾN CHUẨN HÓA BĂNG n41 (fc = 2.55 GHz) ===
Khoảng cách điểm gãy d'BP: 408.00 m
Công suất phát trên mỗi RE (P_tx_RE): 10.85 dBm (chính xác: 10.84656 dBm)
Khoảng cách 50 m:  PL_NLOS = 89.76 dB,  RSRP = -78.91 dBm
Khoảng cách 1000 m: PL_NLOS = 138.92 dB, RSRP = -128.07 dBm
```
Chi tiết từng thành phần tính toán tại các cự ly đo đạc:
1. **Tại cự ly $d_{\text{2D}} = 50\text{ m}$ (NLOS, không Shadowing, dung sai $\pm 0.1\text{ dBm}$):**
   - $d_{\text{3D}} = \sqrt{50^2 + 23.5^2} = 55.244\text{ m}$.
   - $39.08 \log_{10}(55.244) = 68.090\text{ dB}$, $20 \log_{10}(2.55) = 8.131\text{ dB}$.
   - $\text{PL}_{\text{NLOS}} = 13.54 + 68.090 + 8.131 = \mathbf{89.76\text{ dB}}$.
   - $\text{RSRP}(50\text{ m}) = 10.85 - 89.76 = \mathbf{-78.91\text{ dBm}} \ (\pm 0.1\text{ dBm})$.
2. **Tại cự ly $d_{\text{2D}} = 1000\text{ m}$ (NLOS, không Shadowing, dung sai $\pm 0.1\text{ dBm}$):**
   - $d_{\text{3D}} = \sqrt{1000^2 + 23.5^2} = 1000.276\text{ m}$.
   - $39.08 \log_{10}(1000.276) = 117.248\text{ dB}$, $20 \log_{10}(2.55) = 8.131\text{ dB}$.
   - $\text{PL}_{\text{NLOS}} = 13.54 + 117.248 + 8.131 = \mathbf{138.92\text{ dB}}$.
   - $\text{RSRP}(1000\text{ m}) = 10.85 - 138.92 = \mathbf{-128.07\text{ dBm}} \ (\pm 0.1\text{ dBm})$.

### 4.3 Tính toán Nhiễu, RSRQ và SINR (Dạng Tuyến tính mW)
- **Tạp âm nhiệt trên mỗi RE:**
  $$N_{0\_RE} = -174\text{ dBm/Hz} + 10 \log_{10}(30\text{ kHz}) + \text{NoiseFigure}(7\text{ dB}) = -174 + 44.77 + 7 = \mathbf{-122.23\text{ dBm}}$$
- **Tỷ số SINR (Thực hiện cộng công suất tuyến tính mW):**
  $$\text{SINR} = \frac{P_{serving\_mW}}{\sum_{i} P_{interferer\_i\_mW} + N_{0\_mW}}$$
  $$\text{SINR}_{\text{dB}} = 10 \log_{10}(\text{SINR})$$
- **Chỉ số RSRQ (TS 38.215 §5.1.3):**
  $$\text{RSRQ} = N \cdot \frac{\text{RSRP}}{\text{RSSI}} \implies \text{RSRQ}_{\text{dB}} = 10 \log_{10}(N) + \text{RSRP}_{\text{dBm}} - \text{RSSI}_{\text{dBm}}$$
  Trong đó $N = 273$ là số lượng PRBs đo đạc.
- **Tính lặp lại:** Shadowing tuân theo phân phối chuẩn $\mathcal{N}(0, \sigma^2)$ ($\sigma = 4\text{ dB}$ cho LOS, $6\text{ dB}$ cho NLOS). Random Seed được cố định trong file cấu hình `seed: 20261031` nhằm đảm bảo mọi bài kiểm tra đều lặp lại được 100%.

### 4.4 Các Thuật toán và Thủ tục Đo đạc
1. **Tiêu chuẩn Lựa chọn Cell (S-Criterion - TS 38.304 §5.2.3.2):**
   $$S_{rxlev} = Q_{rxlevmeas} - (Q_{rxlevmin} + Q_{rxlevminoffset}) - P_{compensation} > 0$$
   *Lưu ý:* Trường `q-RxLevMin` trong SIB1 có bước nhảy $2\text{ dBm}$ (giá trị IE nhân đôi).
2. **Tiêu chuẩn Chọn lại Cell (R-Criterion - TS 38.304 §5.2.4.6):**
   $$R_s = Q_{meas,s} + Q_{hyst}$$
   $$R_n = Q_{meas,n} - Q_{offset}$$
   Chọn lại cell sang cell lân cận khi $R_n > R_s$ duy trì liên tục qua khoảng thời gian $T_{\text{reselection}}$.
3. **Các Sự kiện Báo cáo Đo đạc (Measurement Events - TS 38.331 §5.5.4):**
   - **Event A1:** Phục vụ tốt hơn ngưỡng ($M_s - Hys > \text{Threshold}$).
   - **Event A2:** Phục vụ xấu hơn ngưỡng ($M_s + Hys < \text{Threshold}$).
   - **Event A3:** Lân cận tốt hơn phục vụ một lượng Offset ($M_n + \text{Ofn} + \text{Ocn} - Hys > M_s + \text{Ofs} + \text{Ocs} + \text{Off}$).
   - **Event A4:** Lân cận tốt hơn ngưỡng.
   - **Event A5:** Phục vụ xấu hơn ngưỡng 1 VÀ Lân cận tốt hơn ngưỡng 2.
   - **Event A6:** Lân cận tốt hơn SCell một lượng Offset.
   - **Event B1 / B2:** Sự kiện liên công nghệ (Inter-RAT với LTE).
   - Áp dụng bộ lọc L3: $F_n = (1 - a) F_{n-1} + a M_n$ với $a = (1/2)^{(k/4)}$.

---

## 5. Định dạng Sự kiện Trace (TraceEvent Schema v1)

Mọi Thực thể Mạng (NF) khi gửi bản tin báo hiệu hoặc thay đổi trạng thái sẽ gửi một bản ghi cấu trúc tới Central Collector qua socket `TCP 127.0.0.100:9999`.

```python
from dataclasses import dataclass
from typing import Literal

@dataclass
class TraceEvent:
    run_id: str                     # UUID duy nhất phân biệt từng lần chạy hệ thống
    ts_sim_ms: int                  # Thời điểm xảy ra sự kiện theo Đồng hồ ảo (SimClock)
    src: str                        # Tên thực thể gửi: "UE#1", "gNB#1", "AMF", ...
    dst: str                        # Tên thực thể nhận: "gNB#1", "AMF", "AUSF", ...
    ue: str | None                  # Định danh UE: "imsi-001010000000001" hoặc "UE#1"
    iface: str                      # Uu | N2 | N3 | N4 | SBI | Xn | S1-MME | S11 | S6a | Gx | Rx
    proto: str                      # nr-rrc | lte-rrc | nas-5gs | nas-eps | ngap | s1ap | xnap | x2ap | pfcp | gtpu | gtpv2 | diameter | http | sip
    channel: str | None             # Dissector name khi proto là RRC: "nr-rrc.bcch.bch", "nr-rrc.ul.ccch", ...
    name: str                       # Tên bản tin chuẩn 3GPP (ví dụ: "RRCSetupRequest", "Registration request")
    raw_hex: str                    # Chuỗi hex thực tế truyền trên dây (đã mã hóa nếu qua bảo mật)
    plain_hex: str | None           # Chuỗi hex bản rõ (dùng cho giải mã sư phạm nếu bản tin bị mã hóa NEA2)
    kind: Literal["msg", "state", "calc", "timer"]  # Phân loại sự kiện
    l4: dict | None                 # Thông tin L4: {"src": "127.0.0.2:38412", "dst": "127.0.0.5:38412", "ppid": 60}
    schema_version: int = 1         # Phiên bản cấu trúc schema cố định (đặt cuối để tránh lỗi default argument)
```

### Nguyên tắc Hợp đồng Giữa NF và Collector
1. **NF chỉ phát sự kiện khi GỬI:** Tránh việc cả bên gửi và bên nhận cùng phát sự kiện gây trùng lặp bản tin trên sơ đồ tuần tự.
2. **Collector gán `seq` duy nhất:** Collector là nơi duy nhất gán số thứ tự đơn điệu tăng dần `seq: 1, 2, 3...` cho mọi sự kiện nhận được.
3. **Collector tự sinh `decode_tree`:** Collector phân tích trực tiếp từ trường `raw_hex` (hoặc `plain_hex`) bằng thư viện codec chuẩn hóa để tạo cây giải mã; NF không tự dựng cây giải mã nhằm tránh sai lệch với dữ liệu thực trên dây.
4. **Collector là nơi duy nhất xuất `trace.pcapng`:** Toàn bộ bảng ánh xạ đóng gói Ethernet/IPv4/SCTP/Exported PDU chỉ nằm tại Collector.

---

## 6. Kiến trúc Web UI và Chế độ "Đi từng bước" (Step-by-Step)

### 6.1 Giao diện Trực quan và Sơ đồ Tuần tự
- **Sơ đồ Tuần tự Động (Sequence Diagram):**
  - Hiển thị các cột đại diện cho từng Thực thể Mạng (UE, gNB, AMF, AUSF, UDM, SMF, UPF).
  - Bản tin được vẽ dưới dạng mũi tên có hướng nối giữa các cột thực thể theo thời gian thực khi sự kiện phát sinh.
  - Phân màu trực quan theo giao diện (Uu: tím, N2: xanh dương, SBI: xanh lá, N3/N4: cam).
- **Khung Xem Bản tin Chi tiết:**
  - Bấm vào bất kỳ mũi tên nào trên sơ đồ sẽ mở bảng chi tiết gồm:
    1. Tiêu đề bản tin, giao diện, hướng truyền và giao thức.
    2. Cây giải mã phân cấp chi tiết từng trường thông tin (Information Elements).
    3. Ô hiển thị chuỗi Hex thô tương ứng.
    4. Cửa sổ giải thích ngữ nghĩa tiếng Việt cho các trường bắt buộc kèm số mục 3GPP tham chiếu.

### 6.2 Cơ chế Điều khiển "Đi từng bước" (Step-by-Step Gating)
- Khi người dùng kích hoạt chế độ **"Đi từng bước"** trên Web UI:
  1. Web UI gửi thông điệp `{"action": "pause"}` qua kết nối WebSocket (`127.0.0.100:8080`) tới Central Collector.
  2. Collector lập tức tạm dừng phát nhịp đồng bộ đồng hồ ảo (`SimClock.pause()`).
  3. Khi bất kỳ NF nào chuẩn bị gửi một bản tin báo hiệu thực tế trên dây, NF gọi cổng chặn `await gate_send(ev)`:
     - NF gửi thông điệp yêu cầu gửi: `SEND_REQ {seq_hint}\n` qua kết nối TCP `127.0.0.100:9999` hai chiều tới Collector và dừng chờ sự kiện nội bộ.
  4. Người học có thời gian đọc cây giải mã và nghiên cứu tài liệu 3GPP bao lâu tùy thích mà không sợ bị quá hạn timer 3GPP, vì đồng hồ ảo đang dừng.
  5. Khi người học bấm nút **"Tiếp" (Step/Next)**: Web UI gửi lệnh `{"action": "step"}` tới Collector.
  6. Collector gửi thông điệp cấp quyền: `GRANT\n` qua TCP tới NF đang chờ; NF giải phóng cổng chặn để truyền bản tin thực sự. Đồng thời, Collector cho Đồng hồ ảo tiến thêm bước thời gian thực tế tương ứng (`SimClock.advance_by(delta_ms)` với `delta_ms` tiến tới thời hạn của timer gần nhất đang chờ hoặc `+1 ms` nếu không có timer nào chờ) rồi tiếp tục dừng chờ lệnh kế tiếp.

---

## 7. Môi trường Bắt Vết Tham chiếu (Task 0.0 - Golden Reference Traces)

Nhằm đảm bảo dữ liệu của emulator hoàn toàn tương thích và trùng khớp với hệ thống 5G/4G chuẩn hóa thực tế:
1. **Thiết lập Môi trường Mẫu trên WSL2 (Ubuntu 24.04):**
   - **Tách biệt và Không Chặn (Non-blocking):** Nhóm Task 0.0 được tách thành các task độc lập và **không chặn** tiến độ phát triển các mô-đun Python cốt lõi trên Windows (T0.1, T0.2a, T0.3a, T0.4, T7.1). Chỉ các bài kiểm tra đối chuẩn trực tiếp mới phụ thuộc vào sự tồn tại của file trace trong `docs/ref/`.
   - **Phiên bản Cụ thể:**
     - Nhân mạng di động mã nguồn mở: **Open5GS v2.7.2** (AMF, SMF, UPF, AUSF, UDM, PCF, NRF, MME, SGW, PGW, HSS, PCRF).
     - Trạm vô tuyến phần mềm: **srsRAN Project v24.10** (5G SA gNB) và **srsRAN 4G** (eNB).
     - Thiết bị đầu cuối ảo: **srsUE** kết nối qua kênh vô tuyến phần mềm ZeroMQ RF driver (`zmq`).
     - Lõi IMS mạng VoLTE: **Kamailio v5.8** (đóng vai trò P/S/I-CSCF kết nối HSS qua giao diện Cx Diameter, PCRF qua giao diện Rx Diameter, kèm SIP Client chạy trên giao diện mạng ảo TUN của srsUE).
2. **Ba Phân hệ Thu thập Vết Gói Tham chiếu (Task 0.0a / 0.0b / 0.0c):**
   - **Task 0.0a (5G SA Traces):** Bắt vết 5G SA hoàn chỉnh:
     - `docs/ref/ref_5g_registration.pcapng` (Thủ tục Đăng ký 5G SA hoàn chỉnh).
     - `docs/ref/ref_5g_pdu_session.pcapng` (Thủ tục Thiết lập phiên PDU Session và truyền dữ liệu GTP-U).
   - **Task 0.0b (4G LTE Traces):** Bắt vết 4G LTE hoàn chỉnh:
     - `docs/ref/ref_4g_attach.pcapng` (Thủ tục 4G LTE Attach và Default EPS Bearer).
     - `docs/ref/ref_4g_mobility.pcapng` (Thủ tục TAU, Detach và Handover X2/S1).
   - **Task 0.0c (VoLTE IMS Traces):** Bắt vết VoLTE và IMS Core:
     - `docs/ref/ref_4g_volte.pcapng` (Thủ tục VoLTE IMS Registration SIP qua P-CSCF/S-CSCF và Dedicated EPS Bearer QCI 1).
   - Cấu hình an ninh chuẩn: Thuật toán mật mã $128\text{-NEA0}$ (mã hóa bản rõ) và $128\text{-NIA2}$ (toàn vẹn), PLMN `001/01`, khóa thử nghiệm $K$ và $OP_c$ từ TS 35.208 Test Set 1.
3. **Mục đích Sử dụng:** Các file trace mẫu này là thước đo đối chuẩn trực tiếp để kiểm thử chéo (Regression Test) từng trường thông tin, số lượng bản tin và cấu trúc pcapng của emulator khi các phân hệ tương ứng hoàn thành.

---

## 8. Cơ chế Đồng hồ Ảo (SimClock)

### 8.1 Thách thức Đồng bộ Thời gian và Timer 3GPP
Nếu sử dụng đồng hồ máy chủ thực tế (`asyncio.sleep` hoặc `time.time`), khi người học dừng 10–20 giây ở chế độ từng bước để nghiên cứu cây giải mã:
- Tại AMF: Timer $T3560$ (6 giây cho NAS SMC) hoặc $T3550$ (6 giây cho Registration Accept) sẽ lập tức hết hạn.
- Tại UE: Timer $T3510$ (15 giây cho Registration) hoặc $T300$ (truy nhập RRC) sẽ quá hạn và kích hoạt phát lại bản tin ngoài ý muốn.
- Kịch bản học tập sẽ bị phá vỡ hoặc chuyển sang nhánh xử lý lỗi ngoài kiểm soát.

### 8.2 Thiết kế SimClock Tập trung
Hệ thống triển khai một tiến trình/module quản lý **Đồng hồ ảo (SimClock)** duy nhất:

```python
import asyncio
from typing import Callable, Any

class TimerHandle:
    def __init__(self, expiry_sim_ms: int, callback: Callable[..., Any]):
        self.expiry_sim_ms = expiry_sim_ms
        self.callback = callback
        self.cancelled = False

    def cancel(self):
        self.cancelled = True

class SimClock:
    def __init__(self):
        self._now_ms: int = 0
        self._paused: bool = False
        self._timers: list[TimerHandle] = []

    def now_ms(self) -> int:
        return self._now_ms

    def call_at(self, t_sim_ms: int, cb: Callable[..., Any]) -> TimerHandle:
        handle = TimerHandle(t_sim_ms, cb)
        self._timers.append(handle)
        self._timers.sort(key=lambda x: x.expiry_sim_ms)
        return handle

    def pause(self) -> None:
        self._paused = True

    def resume(self) -> None:
        self._paused = False

    def advance_by(self, delta_ms: int) -> None:
        if self._paused:
            return
        target = self._now_ms + delta_ms
        while self._timers and self._timers[0].expiry_sim_ms <= target:
            timer = self._timers.pop(0)
            if not timer.cancelled:
                self._now_ms = timer.expiry_sim_ms
                timer.callback()
        self._now_ms = target
```

### 8.3 Giao thức Đồng bộ Đồng hồ Ảo Đa Tiến trình (Multi-Process TICK & Step Protocol)
Do mỗi Thực thể Mạng (NF) hoạt động trong một tiến trình riêng biệt, các NF không thể chia sẻ con trỏ hàm callback trực tiếp qua RAM. Giao thức đồng bộ đồng hồ ảo (SimClock) giữa Central Collector và các NF được chuẩn hóa như sau:

1. **Master Clock tại Central Collector:**
   - Central Collector là tiến trình duy nhất nắm giữ đối tượng `SimClock` gốc.
   - Kênh TCP `127.0.0.100:9999` hoạt động ở chế độ hai chiều (Full-Duplex).
   - Collector định kỳ phát thông điệp đồng bộ đồng hồ theo nhịp cố định: cứ mỗi 10 ms đồng hồ thật thì gửi `TICK {t_ms}\n` với thời gian ảo tăng thêm 10 ms (tương ứng tỉ lệ 1:1, 10 ms thật = +10 ms ảo) tới tất cả các NF đang kết nối.
2. **LocalClock tại từng Thực thể Mạng (NF):**
   - Mỗi NF duy trì một đối tượng `LocalClock` nội bộ.
   - Khi nhận thông điệp `TICK {t_ms}` từ Collector, `LocalClock` cập nhật thời gian nội bộ `now_ms = t_ms` và kích hoạt lần lượt các callback timer 3GPP ($T300, T3510, T3550, T3560$) có thời hạn $\le t\_ms$.
   - Tuyệt đối không NF nào được tự ý tăng thời gian đồng hồ ảo.
3. **Cơ chế Cổng phát tín hiệu (Gate Send):**
   - Trước khi gửi một bản tin báo hiệu thực tế trên dây, NF gọi `await gate_send(seq_hint)`.
   - Ở chế độ chạy thông thường (`step_mode=False`), Collector tự động gửi ngay `GRANT {seq_hint}\n` để bản tin được phát đi thông suốt.
   - Ở chế độ từng bước (`step_mode=True` hoặc đồng hồ đang `pause`), NF gửi `SEND_REQ {seq_hint}\n` tới Collector và tạm dừng chờ lệnh.
   - Khi người học bấm nút "Tiếp", Collector gửi thông điệp `GRANT {seq_hint}\n` cho đúng yêu cầu đang chờ để giải phóng luồng phát bản tin, đồng thời phát lệnh tăng thời gian ảo `delta_ms` (mặc định `+1 ms` và được phép tiến giờ ngay cả khi đang pause). Người học có thể dùng lệnh riêng `advance_to_next_timer()` khi chủ động muốn nhảy tới hạn của timer kế tiếp.
4. **Xử lý Ca biên khi Collector Gặp sự cố (Collector Crash Fallback bằng time.monotonic):**
   - Mỗi NF giám sát trạng thái sống của Central Collector bằng đồng hồ thực tế: lưu mốc thời gian nhận `TICK` gần nhất bằng `time.monotonic()`. Watchdog chỉ vũ trang sau khi nhận `TICK` đầu tiên từ Collector.
   - Nếu trong quá trình chạy, quá 3.0 giây thời gian thực (`time.monotonic() - last_tick_mono > 3.0`) mà NF không nhận được bất kỳ thông điệp `TICK` nào từ Collector hoặc kết nối TCP bị ngắt: NF phát hiện Collector gặp sự cố / bị tắt đột ngột, lập tức ghi log cảnh báo (`WARNING: Central Collector disconnected for >3.0s (real time), switching to local monotonic fallback clock`), chuyển `LocalClock` nội bộ sang tự tăng thời gian theo `time.monotonic()` và chủ động quét chạy các timer hết hạn để xử lý nốt các tác vụ cục bộ và giải phóng tài nguyên an toàn mà không bị treo tiến trình vĩnh viễn (đáp ứng trọn vẹn ca biên SPEC §5 mục 4). Ở phiên bản hiện tại (Phương án B), hệ thống chưa hỗ trợ Collector khởi động lại giữa chừng; NF sẽ giữ chế độ fallback cho tới khi tiến trình kết thúc. Cơ chế tái kết nối và đồng bộ kỷ nguyên mới (Epoch Resynchronization) sẽ được tích hợp trong Task T0.3a.

### 8.4 Ràng buộc Thực thi Nghiêm ngặt
- **Tuyệt đối không dùng đồng hồ thực:** Không một Thực thể Mạng (NF) nào được phép gọi `asyncio.sleep()` hay `time.time()` cho các timer báo hiệu giao thức 3GPP ($T300$, $T301$, $T310$, $T311$, $T3510$, $T3512$, $T3550$, $T3560$, v.v.).
- Mọi timer giao thức bắt buộc phải đăng ký qua `SimClock.call_at()` (hoặc `LocalClock.call_at()`).
- Khi ở chế độ "Đi từng bước", Đồng hồ ảo bị tạm dừng hoàn toàn, bảo đảm không có bất kỳ timer nào bị hết hạn ngoài ý muốn.
- Khi tiêm lỗi bỏ rơi bản tin trong bài học Timer, SimClock được cho tiến bước kiểm soát để đo đạc chính xác số lần phát lại và chu kỳ của từng timer theo đúng chuẩn 3GPP.

---

## 9. Giai đoạn Story 9: Kiến trúc Bản đồ Tương tác và Giao diện Web (Interactive Simulation Map & Web GUI)

### 9.1 Kiến trúc Web Server và Giao tiếp Thế giới Mô phỏng (Simulation World)
Hệ thống cung cấp giao diện trực quan tại gói `emu5g/web/` phục vụ quan sát không gian, quỹ đạo di động và chi tiết bản tin báo hiệu:
- **Nguyên tắc An ninh Tuyệt đối:**
  - Máy chủ HTTP / WebSocket (dựa trên `aiohttp`) chỉ bind duy nhất vào địa chỉ loopback `127.0.0.1` (cổng 8080 hoặc cấu hình).
  - Kiểm tra nghiêm ngặt `Origin` header trên mọi kết nối WebSocket và REST API (chỉ chấp nhận `localhost` hoặc `127.0.0.1`), chống tấn công CSRF / Cross-Origin Hijacking.
  - Giới hạn miền giá trị (Defensive Boundary Checking): Tọa độ $(x, y)$ mét nằm trong khoảng $[-50000, 50000]$, công suất phát $0 \le P_{tx} \le 60\text{ dBm}$, số lượng trạm $\le 50$, số lượng UE $\le 100$.
- **Tương tác Đồng hồ ảo và Kênh Không gian:**
  - Kết nối với `AirProcess` qua thông điệp `UPDATE_POSITION`, cập nhật tức thì vị trí $(x, y)$ và tính toán suy hao đường truyền (Pathloss T0.5) cho các băng tần n78 (3.5 GHz), n41 (2.5 GHz) và LTE (1.8/2.1 GHz).
  - Điều khiển `SimClock` qua API: Chạy liên tục (Run), Tạm dừng (Pause), Tiến từng bước (Step `+1 ms` hoặc `+10 ms`).

### 9.2 Bản đồ Phẳng Không gian (Flat Meter Map UI)
Giao diện tĩnh đặt tại `emu5g/web/static/` tuân thủ nguyên tắc cách ly mạng hoàn toàn:
- **Tự trị 100% (Offline First):** Toàn bộ HTML/CSS/JavaScript và Canvas rendering không tải bất kỳ thư viện hay CDN ngoại vi nào từ Internet (không Google Maps, không Leaflet CDN, không font ngoài).
- **Hệ tọa độ phẳng theo mét:** Gốc $(0,0)$ ở trung tâm bản đồ, hỗ trợ cuộn chuột (zoom) và rê chuột (pan).
- **Thực thể trực quan:**
  - Trạm (gNB / eNB): Kéo thả trực quan trên bản đồ, hiển thị tên, PCI, băng tần và vòng tròn bán kính phủ sóng lý thuyết tương ứng với ngưỡng $S_{rxlev}$.
  - Thuê bao (UE): Kéo thả hoặc điều khiển bàn phím (WASD / phím mũi tên) hoặc vẽ lộ trình đa điểm (waypoints). Màu sắc UE phản ánh trực tiếp trạng thái mạng:
    - Màu xám: `RRC_IDLE` / `5GMM-DEREGISTERED`
    - Màu vàng: `RRC_INACTIVE`
    - Màu xanh lục: `RRC_CONNECTED` / `5GMM-REGISTERED`
- **Lớp phủ Tín hiệu (RSRP Heatmap Overlay):** Tính toán ma trận RSRP từ phía server phục vụ hiển thị gradient màu cường độ sóng thu được của cell phục vụ tốt nhất tại từng vị trí trên bản đồ.

### 9.3 Bảng Thủ tục và Trình Thanh tra Bản tin (Procedure Inspector)
- **Thanh tra theo thực thể:** Khi nhấp chuột vào một UE hoặc trạm trên bản đồ, bảng thanh tra hiển thị dòng thời gian (timeline) các thủ tục mạng đã diễn ra (Initial Registration, PDU Session Setup, Periodic Registration Update, Mobility Update, Measurement Report, Xn/N2 Handover, Paging).
- **Chi tiết bản tin chuyên sâu:** Nhấp vào một bản tin cụ thể trên dòng thời gian:
  - Cây phân cấp trường thông tin (Decoded Tree) sinh trực tiếp từ Single Source of Truth của Trace Collector.
  - Bảng tra cứu giải thích tiếng Việt từ từ điển dữ liệu độc lập `data/explanations_5g.json` kèm trích dẫn điều mục chuẩn 3GPP.
  - Bảng mã nhị phân thô (Raw Hex Dump) với thanh cuộn tương ứng.
  - Sơ đồ tuần tự trực quan (Sequence Diagram) tạo bởi `generate_svg_diagram`.
