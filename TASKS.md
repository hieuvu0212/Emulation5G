# TASKS.md — Kế hoạch Thực hiện Chi tiết theo Phụ thuộc

---

## 1. Nguyên tắc Thực hiện và Định nghĩa Hoàn thành (Definition of Done)
1. **Định dạng Chuẩn hóa:** Mỗi task được đặt tên theo định dạng `[T<Mã>] [P] [Story <N>] Tên Task`. Ký hiệu `[P]` biểu thị task có thể thực hiện song song độc lập với các task cùng cấp.
2. **Quan hệ Phụ thuộc Kỹ thuật:** Mỗi task bắt buộc ghi rõ danh sách task phụ thuộc kèm **Lý do kỹ thuật cụ thể**. Không được bắt đầu task khi task phụ thuộc chưa hoàn thành và được kiểm chứng.
3. **Tiêu chuẩn Nghiệm thu Đo lường Được (Quantitative Acceptance):**
   - Không sử dụng các tính từ định tính ("mượt mà", "chính xác", "đầy đủ", "hoạt động tốt", "≈").
   - Mọi tiêu chí phải đi kèm con số, ngưỡng dung sai cụ thể, hoặc bộ lọc tshark hợp lệ.
   - Mọi file `.pcapng` sinh ra phải thỏa mãn đồng thời 4 điều kiện kiểm chứng của tshark:
     $$\text{Malformed} = 0, \quad \text{Expert Severity} \ge \text{Warning} = 0, \quad \text{Data Fallback} = 0, \quad \text{Protocols/Info khớp danh mục}$$
4. **Quy trình Quản lý Tiến độ:** Khi hoàn thành một mốc, cập nhật bảng trạng thái trong `README.md`, lập file `REVIEW_REQUEST.md` (chứa toàn bộ log thực thi thật) và **dừng chờ Reviewer Claude nghiệm thu**. Tuyệt đối không tự ý đánh dấu xong hoặc tự ý git push khi chưa qua nghiệm thu.
5. **Quy ước Thời gian Thực thi Test Suite (Review 21 §4.4):** Bộ test tổng thể phải đảm bảo thực thi nhanh (< 55s) và ổn định. Các ca kiểm thử tích hợp đo thời gian thực hoặc tiến trình dài (bao gồm `test_simclock_two_real_processes_pause_resume`, `test_simclock_master_stop_triggers_warning_within_3_5s`, `test_8_spatial_movement_reselection_using_measure`) được đánh dấu `@pytest.mark.slow`. Khi chạy CI hoặc kiểm thử nghiệm thu nhanh, sử dụng lệnh `pytest tests -m "not slow" -q` (hoặc `pytest tests -q` khi chạy toàn bộ).

---

## 2. Giai đoạn 0: Hạ tầng Cơ sở, Môi trường Tham chiếu và Ngăn xếp Giao thức

### [T0.0a] [Story 0] Môi trường Tham chiếu 5G SA: Thu thập Trace Mẫu (5G Golden Reference PCAPs)
- **Phụ thuộc:** Không phụ thuộc (Task độc lập, thực hiện song song trong môi trường WSL2 Linux).
- **Lý do:** Thu thập các tệp bắt gói chuẩn hóa từ hệ thống 5G thực tế (srsRAN Project + Open5GS) để làm thước đo đối chuẩn cho các thủ tục đăng ký và phiên dữ liệu 5G SA.
- **Mô tả:** Thiết lập môi trường WSL2 (Ubuntu 24.04), cài đặt Open5GS v2.7.2 và srsRAN Project v24.10 (gNB) kèm srsUE kết nối qua kênh ZeroMQ driver (`zmq`). Cấu hình an ninh $128\text{-NEA0} + 128\text{-NIA2}$, PLMN `001/01`, khóa kiểm thử $K$ và $OP_c$ từ TS 35.208 Test Set 1. Bắt và lưu 2 file trace tham chiếu 5G vào thư mục `docs/ref/`:
  1. `docs/ref/ref_5g_registration.pcapng` (Thủ tục Đăng ký 5G SA hoàn chỉnh).
  2. `docs/ref/ref_5g_pdu_session.pcapng` (Thủ tục Thiết lập phiên PDU Session và ICMP Ping qua GTP-U).
- **Nghiệm thu đo được:**
  - 2 file `.pcapng` tồn tại trong thư mục `docs/ref/` với dung lượng $> 0\text{ bytes}$.
  - Chạy tshark kiểm tra cả 2 file: `_ws.malformed == 0` và `_ws.expert.severity >= 6291456 == 0`.
- **Lệnh test:** `pytest tests/test_t0_0a_5g_reference_traces.py -v` (kỳ vọng: 2 passed)

---

### [T0.0b] [Story 7] Môi trường Tham chiếu 4G LTE: Thu thập Trace Mẫu (4G Golden Reference PCAPs)
- **Phụ thuộc:** Không phụ thuộc (Task độc lập, thực hiện trong WSL2 Linux).
- **Lý do:** Thu thập các tệp bắt gói chuẩn hóa từ hệ thống 4G LTE thực tế (srsRAN 4G eNB + Open5GS EPC) để đối chuẩn các thủ tục đính kèm và di động 4G.
- **Mô tả:** Trong môi trường WSL2 Ubuntu 24.04, khởi chạy Open5GS MME/SGW/PGW/HSS và srsRAN 4G (eNB + srsUE qua ZMQ). Bắt và lưu 2 file trace tham chiếu 4G vào thư mục `docs/ref/`:
  1. `docs/ref/ref_4g_attach.pcapng` (Thủ tục 4G Initial Attach và Default EPS Bearer).
  2. `docs/ref/ref_4g_mobility.pcapng` (Thủ tục TAU, Detach và Handover X2/S1).
- **Nghiệm thu đo được:**
  - 2 file `.pcapng` tồn tại trong thư mục `docs/ref/` với dung lượng $> 0\text{ bytes}$.
  - tshark kiểm tra cả 2 file: `_ws.malformed == 0` và `_ws.expert.severity >= 6291456 == 0`.
- **Lệnh test:** `pytest tests/test_t0_0b_4g_reference_traces.py -v` (kỳ vọng: 2 passed)

---

### [T0.0c] [Story 7] Môi trường Tham chiếu VoLTE: Kamailio IMS Core và Trace Mẫu Dedicated Bearer
- **Phụ thuộc:** T0.0b.
- **Lý do:** srsUE và Open5GS không tích hợp sẵn IMS Core; cần bổ sung Kamailio làm P/S/I-CSCF để thực hiện đăng ký SIP IMS-AKA và thiết lập kênh mang chuyên dụng QCI 1.
- **Mô tả:** Trong WSL2 Ubuntu 24.04, cài đặt Kamailio v5.8 (đóng vai trò P/S/I-CSCF) kết nối HSS qua giao diện Cx Diameter, PCRF qua giao diện Rx Diameter, kèm SIP Client chạy trên giao diện mạng ảo TUN của srsUE. Bắt và lưu file trace tham chiếu VoLTE vào `docs/ref/`:
  - `docs/ref/ref_4g_volte.pcapng` (Thủ tục VoLTE IMS Registration SIP và Dedicated EPS Bearer QCI 1).
- **Nghiệm thu đo được:**
  - File `docs/ref/ref_4g_volte.pcapng` tồn tại với dung lượng $> 0\text{ bytes}$.
  - `tshark -r docs/ref/ref_4g_volte.pcapng -Y "sip.Method == \"REGISTER\""` xuất hiện $\ge 2$ khung tin.
  - `tshark -r docs/ref/ref_4g_volte.pcapng -Y "gtpv2.message_type == 95"` (Create Bearer Request) xuất hiện $\ge 1$ khung tin.
- **Lệnh test:** `pytest tests/test_t0_0c_volte_reference_trace.py -v` (kỳ vọng: 2 passed)

---

### [T0.1] [P] [Story 0] Module Mật mã Viễn thông Chuẩn hóa (Milenage & KDF)
- **Phụ thuộc:** Không phụ thuộc (Mô-đun toán học mật mã độc lập, đã kiểm thử thành công qua `tools/feasibility/run_all.py` không cần môi trường trace).
- **Lý do:** Tầng bảo mật 5G-AKA (Story 2) và EPS-AKA (Story 7) đòi hỏi tính toán đúng các hàm mật mã $f_1, f_1^*, f_2, f_3, f_4, f_5, f_5^*$ và cây phái sinh khóa KDF theo chuẩn TS 33.501 Annex A. Không dùng `CryptoMobile` (thiếu MSVC trên Windows); cài đặt thuần Python trên nền thư viện `cryptography` (AES-ECB, AES-CMAC, HMAC-SHA256).
- **Mô tả:** Xây dựng `emu5g/crypto/milenage.py` và `emu5g/crypto/kdf.py`. Triển khai đầy đủ thuật toán Milenage (TS 35.206/208) và hàm phái sinh KDF (TS 33.220 / TS 33.501 Annex A). Kiểm thử bộ vector chuẩn TS 35.208 Test Sets 1..20 (với Test Set 2 lấy từ SAGE / TS 35.207) và RFC 4231 TC2 (HMAC-SHA-256).
- **Nghiệm thu đo được:**
  - Vector TS 35.208 Test Set 1: $OP_c = \text{cd63cb71954a9f4e48a5994e37a02baf}$, $f_1 = \text{4a9ffac354dfafb3}$, $f_1^* = \text{01cfaf9ec4e871e9}$, $f_2 = \text{a54211d5e3ba50bf}$, $f_3 = \text{b40ba9a3c58b2a05bbf0d987b21bf8cb}$, $f_4 = \text{f769bcd751044604127672711c6d3441}$, $f_5 = \text{aa689c648370}$, $f_5^* = \text{451e8beca43b}$ trùng khớp $100\%$.
  - 100% các Test Sets 1 đến 20 của TS 35.208 đạt kết quả khớp từng byte với vector chuẩn (với Test Set 2 lấy từ SAGE / TS 35.207 do trong bản V4.0.0, §4.3.2 trùng §4.3.1).
  - RFC 4231 Test Case 2 trả về đúng `5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843`.
  - Bắt trọn 100% các đột biến thuật toán trong `review/t01_mutations.py` và `review/t01b_mutations_new.py`.
- **Lệnh test:**
  - `pytest tests/test_t0_1_crypto.py -v` (kỳ vọng: 12 passed)
  - `review/.venv/Scripts/python.exe review/t01_mutations.py` (bắt được 11/11 đột biến)
  - `review/.venv/Scripts/python.exe review/t01b_mutations_new.py` (bắt được 6/6 đột biến)

---

### [T0.2a] [Story 0] Module Quản lý Đồng hồ Ảo Tập trung (SimClock)
- **Phụ thuộc:** Không phụ thuộc (Mô-đun quản lý thời gian mô phỏng độc lập).
- **Lý do:** Khi người học dùng chế độ "Đi từng bước" hoặc tạm dừng giao diện để đọc cây giải mã bản tin, các timer giao thức ($T3560, T3550, T3510, T300$) sẽ quá hạn nếu dùng đồng hồ thực (`asyncio.sleep`/`time.time`). Cần SimClock tập trung để tạm dừng thời gian mô phỏng khi người học dừng.
- **Mô tả:** Xây dựng `emu5g/common/simclock.py` với lớp `SimClock` và `LocalClock` cung cấp API: `now_ms()`, `call_at(t_sim_ms, cb)`, `call_later(delay_ms, cb)`, `pause()`, `resume()`, `advance_by(delta_ms)`, `step(delta_ms)`, `grant()`, `gate_send_sync()`, `gate_send()`. Nghiêm cấm mọi tiến trình NF gọi trực tiếp `asyncio.sleep` cho timer giao thức 3GPP.
- **Nghiệm thu đo được:**
  - Khi gọi `pause()`, đồng hồ ảo không tăng giá trị `now_ms()`.
  - Giữ trạng thái pause $\ge 8\text{ s}$ đồng hồ thực (lý do: 8 s > 2 lần ngưỡng watchdog 3 s để đảm bảo test d không bị dính fallback ngoài ý muốn và kiểm tra nhịp heartbeat TICK ổn định): không có bất kỳ timer nào quá hạn (0 retransmissions).
  - Khi hủy pause và cho đồng hồ tiến bước vượt quá thời hạn: callback timer được kích hoạt theo đúng thứ tự thời gian đăng ký và đúng thời điểm `t_sim_ms` quy định.
  - Giới hạn kiến trúc (Phương án B): Chưa hỗ trợ collector khởi động lại; khi collector tắt hoặc mất kết nối quá 3.0 s, NF chuyển sang chế độ fallback (dùng thời gian thực) và giữ fallback cho tới khi tiến trình kết thúc.
- **Lệnh test:**
  - `pytest tests/test_t0_2a_simclock.py -v` (kỳ vọng: 38 passed; toàn bộ test suite đạt 50 passed)
  - `review/.venv/Scripts/python.exe review/t02a_probes.py` (tất cả P1..P14 đạt tiêu chuẩn)
  - `review/.venv/Scripts/python.exe review/t02b_probes_new.py` (tất cả P15..P21 đạt tiêu chuẩn)
  - `review/.venv/Scripts/python.exe review/t02c_probes.py` (tất cả P22..P28 đạt tiêu chuẩn)
  - `review/.venv/Scripts/python.exe review/t02a_mutations.py` (bắt được 12/15 đột biến, 3 không áp được D12, D14, D15)
  - `review/.venv/Scripts/python.exe review/t02b_mutations_new.py` (bắt được 12/14 đột biến, 2 không áp được E8, E13)
  - `review/.venv/Scripts/python.exe review/t02c_mutations.py` (bắt được 10/11 đột biến, 1 không áp được F10)

---

### [T0.2b] [Story 0] Tiến trình Kênh Vô tuyến Không gian (Air Process)
- **Phụ thuộc:** T0.2a (sử dụng SimClock để đồng bộ chu kỳ tính toán suy hao).
- **Lý do:** Kênh vô tuyến trung gian kết nối giữa gNB/eNB và các UE; quản lý phân phối bản tin quảng bá theo ngưỡng nhạy thu vật lý và trọng tài tranh chấp truy nhập PRACH khi 2 UE phát trùng Preamble.
- **Mô tả:** Xây dựng tiến trình `emu5g/radio/air.py` chạy tại IP `127.0.0.1:38400`:
  - Lắng nghe bản tin từ gNB/eNB và các UE qua TCP framing.
  - Phân phối MIB, SIB1..5, Paging tới các UE có mức tín hiệu vượt ngưỡng nhạy thu vật lý (ví dụ: $RSRP \ge -140\text{ dBm}$ hoặc $SINR \ge -6\text{ dB}$ cấu hình trong `radio_config.yaml`), tuyệt đối không lọc theo tiêu chí chọn cell $Q_{rxlevmin}$ của SIB1.
  - Cơ chế tranh chấp Msg1 PRACH: Khi 2 UE cùng phát trùng Preamble trong cùng một khe thời gian (slot), Air chuyển tiếp cả 2 tới gNB và điều phối Contention Resolution ID để chỉ 1 UE thắng, UE kia lùi thời gian ngẫu nhiên (Backoff) và thực hiện lại PRACH.
- **Nghiệm thu đo được:**
  - Test 2 UE gửi cùng preamble: Đúng 1 UE nhận được Contention Resolution thành công, UE thứ hai chuyển sang trạng thái chờ backoff và gửi lại Msg1 sau thời gian quy định.
  - `review/.venv/Scripts/python.exe review/t02e_probes.py` (P29..P41 đạt)
  - `review/.venv/Scripts/python.exe review/t02f_probes.py` (P42..P50 đạt)
  - `review/.venv/Scripts/python.exe review/t02g_probes.py` (P51..P57 đạt)
  - `review/.venv/Scripts/python.exe review/t02e_mutations.py` (bắt được 12/12 đột biến)
  - `review/.venv/Scripts/python.exe review/t02f_mutations.py` (bắt được 14/14 đột biến)
  - `review/.venv/Scripts/python.exe review/t02g_mutations.py` (bắt được 12/12 đột biến)
  - `review/.venv/Scripts/python.exe review/t02h_mutations.py` (bắt được 6/7 đột biến, K7 là đột biến tương đương)
- **Lệnh test:** `pytest tests/test_t0_2b_air_rach.py -v` (kỳ vọng: 38 passed; toàn bộ test suite đạt 90 passed)

---

### [T0.2c] [Story 0] Ngăn xếp Tối thiểu Tầng PDCP trên Uu (Minimal PDCP Stack)
- **Phụ thuộc:** T0.1 (sử dụng AES-CMAC cho NIA2 và AES-CTR cho NEA2).
- **Lý do:** Đảm bảo an ninh tầng AS (RRC Security Mode) trên giao diện Uu được bảo vệ toàn vẹn và mã hóa thật sự theo chuẩn TS 38.331 và TS 33.501, không dùng dữ liệu giả lập.
- **Mô tả:** Xây dựng `emu5g/protocols/pdcp.py`:
  - Duy trì thực thể PDCP cho SRB1, SRB2, DRB với trường `SN` (12 bit) và `COUNT` (32 bit: $HFN \times 4096 + SN$).
  - Phái sinh khóa theo TS 33.501 Annex A.8 (Bảng A.8-1):
    - $K_{RRCint} = \text{KDF}(K_{gNB}, \text{0x69}, P0=\text{b'\x04'}, P1=\text{b'\x02'})[-16:]$
    - $K_{RRCenc} = \text{KDF}(K_{gNB}, \text{0x69}, P0=\text{b'\x03'}, P1=\text{b'\x02'})[-16:]$
  - Tính toán mã toàn vẹn MAC-I 4 byte bằng $128\text{-NIA2}$ (AES-CMAC) với tham số: `COUNT` 32 bit, `BEARER` 5 bit (SRB1 là `0`, SRB2 là `1` theo TS 38.323 §5.9), `DIRECTION` 1 bit (`0` cho UL, `1` cho DL).
  - Mã hóa tải tin bằng $128\text{-NEA2}$ (AES-CTR).
- **Nghiệm thu đo được:**
  - Sửa đổi 1 bit bất kỳ trong tải tin SRB1 sau khi kích hoạt SMC: bên nhận phát hiện lỗi toàn vẹn (Integrity Check Failure) và hủy bỏ bản tin.
  - Mã hóa và giải mã bản tin SRB1/SRB2/DRB khôi phục $100\%$ dữ liệu gốc (nguyên vẹn từng byte).
  - Đầy đủ test vector TS 33.401 Annex C: 128-EEA2 Test Set 1..6 và 128-EIA2 Test Set 1..8.
- **Lệnh test:** `pytest tests/test_t0_2c_pdcp.py -v` (kỳ vọng: 19 passed; toàn bộ test suite đạt 109 passed)

---

### [T0.3a] [Story 0] Bộ thu Vết Trung tâm và Module Xuất PCAPNG Chuẩn hóa
- **Phụ thuộc:** T0.2a.
- **Lý do:** Central Collector là trung tâm tiếp nhận sự kiện từ mọi NF qua kết nối mạng TCP, gán số thứ tự đơn điệu `seq`, tự sinh cây giải mã `decode_tree` từ `raw_hex` và xuất ra file `trace.pcapng` tuân thủ đúng bảng ánh xạ duy nhất của PLAN §2.
- **Mô tả:** Xây dựng `emu5g/collector/collector.py` lắng nghe socket `TCP 127.0.0.100:9999` (giới hạn dòng JSON tối đa 1 MiB). Đóng gói PCAPNG:
  - RRC & NAS đứng riêng: Exported PDU (linktype 252) kèm Tag 12 tên dissector (`nr-rrc.bcch.bch`, `nr-rrc.ul.ccch`, `nas-5gs`, `lte-rrc.bcch.dl.sch`, v.v.).
  - MAC-NR và MAC-LTE: Khung UDP framing Wireshark (`mac-nr` / `mac-lte`).
  - Msg1 PRACH Preamble: Sự kiện vô tuyến (kind = "phy"), không ghi vào file pcapng.
  - NGAP/S1AP/XnAP: Ethernet + IPv4 (Proto 132) + SCTP DATA chunk với CRC32c tính dạng Little-Endian (RFC 4960 Phụ lục B).
  - PFCP/GTP-U/GTPv2-C: UDP cổng chuẩn (8805, 2152, 2123).
  - SBI: HTTP/1.1 RESTful JSON trên TCP cổng 80.
  - NAS sau SMC (128-NEA2): Ghi 2 khung liên tiếp (khung mã hóa thực trên dây và khung Exported PDU bản rõ kèm comment `plaintext`).
- **Nghiệm thu đo được:**
  - Gửi 100 sự kiện TraceEvent có cấu trúc qua socket `TCP 127.0.0.100:9999`: Collector tiếp nhận toàn bộ, gán số thứ tự đơn điệu $seq \in [1..100]$ không đứt quãng.
  - NF kết nối lại collector khởi động lại và thoát fallback, giờ không lùi (review/t02c_probes.py P27, P28).
  - Collector xuất các sự kiện nhận được qua socket TCP thành file pcapng kiểm chứng bằng tshark đạt đồng thời 5 điều kiện:
    - `tshark -r trace.pcapng -Y _ws.malformed` $\rightarrow$ đúng 0 gói.
    - `tshark -r trace.pcapng -Y "_ws.expert.severity >= 6291456"` $\rightarrow$ đúng 0 cảnh báo.
    - `tshark -r trace.pcapng -Y "data && !gtp && !icmp && !http"` $\rightarrow$ đúng 0 gói.
    - `frame.protocols` và `_ws.col.Info` khớp $100\%$ danh mục bản tin.
    - Không có bất kỳ khung nào chỉ dừng lại ở `frame.protocols == "exported_pdu"`.
- **Lệnh test:** `pytest tests/test_t0_3a_collector_pcap.py -v` (kỳ vọng: 10 passed)

---

### [T0.3b] [Story 0] Máy chủ Web Dashboard và Giao diện Điều khiển Từng bước
- **Phụ thuộc:** T0.3a (nhận dữ liệu sự kiện từ Collector).
- **Lý do:** Cung cấp giao diện trực quan cho người học quan sát sơ đồ tuần tự thời gian thực, đọc cây giải mã và bấm nút "Tiếp" để đi từng bước.
- **Mô tả:** Xây dựng máy chủ web `emu5g/web/app.py` tại `127.0.0.100:8080`:
  - Vẽ sơ đồ tuần tự động (Sequence Diagram) theo chuẩn đồ họa kỹ thuật: phông Times New Roman, nền trắng, phân màu theo giao diện (Uu: tím, N2: xanh dương, SBI: xanh lá, N3/N4: cam).
  - Bấm vào mũi tên bản tin: hiển thị đồng thời Tên bản tin/Giao diện/Giao thức, Cây giải mã phân cấp, Ô Hex thô, và Khung giải thích tiếng Việt.
  - Kênh WebSocket điều khiển: Nút "Tiếp" (Step/Next) gửi lệnh `{"action": "step"}`, phối hợp cùng SimClock và cổng chặn `gate_send` qua thông điệp `GRANT` cho phép hệ thống chạy đúng 1 bản tin kế tiếp rồi tạm dừng.
  - Chức năng xuất sơ đồ đồ họa ra file `.svg` và `.png`.
- **Nghiệm thu đo được:**
  - Truy cập `http://127.0.0.100:8080` trả về HTTP 200, WebSocket kết nối thành công.
  - Khi bật chế độ từng bước, hệ thống dừng hoàn toàn trước mỗi bản tin; bấm "Next" thì đúng 1 bản tin kế tiếp xuất hiện trên sơ đồ.
  - Xuất file sơ đồ SVG và PNG có dung lượng $> 0\text{ bytes}$, kích thước đúng chuẩn $\ge 1200\times 800\text{ px}$.
- **Lệnh test:** `pytest tests/test_t0_3b_web_dashboard.py -v` (kỳ vọng: 14 passed)

---

### [T0.4] [P] [Story 0] Khung Từ điển Giải thích Tiếng Việt và Kiểm thử Độ phủ
- **Phụ thuộc:** Không phụ thuộc (Khung từ điển dữ liệu độc lập).
- **Lý do:** Cung cấp cơ chế nạp và tra cứu từ điển dữ liệu độc lập (`data/explanations_5g.json` và `data/explanations_4g.json`), bảo đảm không hardcode chuỗi giải thích vào mã nguồn logic.
- **Mô tả:** Xây dựng module `emu5g/dictionary/lookup.py`. Tích hợp công cụ kiểm thử độ phủ: duyệt toàn bộ 285 bản tin trong `COVERAGE.md`, kiểm tra sự tồn tại của các trường thông tin bắt buộc (Mandatory IEs) trong từ điển kèm mã điều mục 3GPP tham chiếu.
- **Nghiệm thu đo được:**
  - $100\%$ các bản tin trong danh mục có mục từ điển tương ứng.
  - $\ge 90\%$ các trường bắt buộc của từng bản tin có chuỗi giải thích tiếng Việt và trích dẫn chuẩn 3GPP (ví dụ: `TS 38.331 §6.2.2`).
- **Lệnh test:** `pytest tests/test_t0_4_dictionary_coverage.py -v` (kỳ vọng: 12 passed)

---

## 3. Giai đoạn 1: Story 0 — Mô hình Vô tuyến, Quảng bá và Chọn Cell

### [T0.5] [Story 0] Mô hình Suy hao Kênh truyền UMa và Động cơ Đo đạc Vô tuyến
- **Phụ thuộc:** T0.2b (tiến trình Air tích hợp động cơ tính toán vô tuyến).
- **Lý do:** Cung cấp các số đo vật lý định lượng (RSRP, RSRQ, SINR) chính xác theo mô hình 3GPP TR 38.901 Bảng 7.4.1-1 Urban Macro (UMa) để phục vụ việc chọn cell và chuyển giao.
- **Mô tả:** Xây dựng `emu5g/radio/channel.py`:
  - Băng tần số chuẩn hóa: **Băng n41** ($f_c = 2.55\text{ GHz}$, NR-ARFCN 510000, khớp với SIB1).
  - Hệ số suy hao đường truyền NLOS chuẩn xác: $\mathbf{39.08} \log_{10}(d_{\text{3D}})$.
  - Cấu hình trạm chuẩn: $P_{tx} = 46.0\text{ dBm}$ (40 W), $BW = 100\text{ MHz}$, $SCS = 30\text{ kHz}$ ($273\text{ PRBs} \times 12 = 3276\text{ REs}$), $P_{tx\_RE} = 10.85\text{ dBm}$.
  - Tính toán RSRP: tại $50\text{ m}$ (NLOS, không shadowing) đạt $-78.91 \pm 0.1\text{ dBm}$; tại $1000\text{ m}$ đạt $-128.07 \pm 0.1\text{ dBm}$.
  - Tạp âm nhiệt $N_{0\_RE} = -122.23\text{ dBm}$. Tính toán SINR bằng phép cộng công suất tuyến tính ở miền mW.
  - Tính toán RSRQ theo TS 38.215 §5.1.3: $RSRQ = N \cdot (RSRP / RSSI)$.
  - Cố định random seed trong cấu hình: `seed: 20261031` đảm bảo mọi test case đều lặp lại được 100%.
- **Nghiệm thu đo được:**
  - Với `los=False` và không shadowing: RSRP tại $50\text{ m}$ nằm trong khoảng $[-79.0, -78.8]\text{ dBm}$; RSRP tại $1000\text{ m}$ nằm trong khoảng $[-128.2, -128.0]\text{ dBm}$.
  - Chạy 2 lần độc lập với cùng seed sinh ra chuỗi giá trị RSRP/SINR giống hệt nhau $100\%$.
- **Lệnh test:** `pytest tests/test_t0_5_radio_model.py -v` (kỳ vọng: 13 passed; toàn bộ test suite đạt 181 passed)

---

### [T0.6] [Story 0] Phát Quảng bá MIB, SIB1..5 và Lựa chọn Cell Ban đầu (Tiêu chuẩn S)
- **Phụ thuộc:** T0.2b, T0.3a, T0.5.
- **Lý do:** UE bắt buộc phải thu nhận thông tin hệ thống từ MIB và SIB1, kiểm tra tiêu chuẩn $S_{rxlev} > 0$ thì mới được phép cắm trại (camp) vào cell và thực hiện RACH.
- **Mô tả:** 
  - gNB#1 (`127.0.0.2`) phát định kỳ: MIB (`nr-rrc.bcch.bch`), SIB1 (`nr-rrc.bcch.dl.sch` mang `cellSelectionInfo` với `q-RxLevMin = -120 dBm`, TAC, PLMN `001/01`), SIB2 (chọn lại chung và serving freq), SIB3 (lân cận cùng tần), SIB4 (khác tần NR), SIB5 (sang E-UTRA).
  - UE#1 (`127.0.0.11`) quét tần số NR-ARFCN, tính tiêu chuẩn: `Srxlev = Qrxlevmeas − (Qrxlevmin + Qrxlevminoffset) − Pcompensation − Qoffsettemp` (TS 38.304 §5.2.3.2); `Qrxlevmin` (dBm) = giá trị trường `q-RxLevMin` × 2 (TS 38.331); chọn cell ban đầu: `Qrxlevminoffset = 0`, `Qoffsettemp = 0`, không có `p-Max` thì `Pcompensation = 0`; phù hợp khi `Srxlev > 0`. Ghi nhận trạng thái `Camped Normally`.
  - Từng bước tính toán tiêu chuẩn S được đẩy sự kiện dạng `calc` lên sơ đồ tuần tự.
- **Nghiệm thu đo được:**
  - 100% bản tin MIB, SIB1..5 được mã hóa UPER chuẩn bằng `pycrate`.
  - Xuất trace pcapng thỏa mãn 4 tiêu chí tshark: 0 malformed, 0 warning, 0 data fallback; Wireshark nhận diện đúng các dissector `nr-rrc.bcch.bch` và `nr-rrc.bcch.dl.sch`.
  - Khi đặt $RSRP < -120\text{ dBm}$, UE từ chối cell và chuyển sang trạng thái `Any-Cell Selection`.
- **Lệnh test:** `pytest tests/test_t0_6_broadcast_s_criterion.py -v` (kỳ vọng: 14 passed)

---

### [T0.7] [Story 0] Chọn lại Cell Khi Di chuyển (Tiêu chuẩn R - R-Criterion)
- **Phụ thuộc:** T0.5, T0.6.
- **Lý do:** Hoàn thiện kịch bản Story 0 khi UE di chuyển trong trạng thái nghỉ (Idle) và chọn lại cell có chất lượng sóng tốt hơn theo TS 38.304 §5.2.4.6.
- **Mô tả:** Xây dựng logic tính toán tiêu chuẩn chọn lại cell (R-Criterion):
  - $R_s = Q_{meas,s} + Q_{hyst}$ (Cell phục vụ).
  - $R_n = Q_{meas,n} - Q_{offset}$ (Cell lân cận gNB#2).
  - UE kích hoạt timer $T_{\text{reselection}}$; khi $R_n > R_s$ duy trì liên tục qua khoảng thời gian $T_{\text{reselection}}$, UE thực hiện chọn lại cell sang gNB#2 và phát sự kiện `calc` lên sơ đồ.
- **Nghiệm thu đo được:**
  - Khi UE di chuyển từ vị trí gần gNB#1 ($RSRP = -75\text{ dBm}$) sang gần gNB#2 ($RSRP = -70\text{ dBm}$), sau đúng $T_{\text{reselection}}$ (ví dụ: $1.0\text{ s}$ SimClock), UE chọn lại cell gNB#2.
  - Sơ đồ tuần tự hiển thị sự kiện tính toán $R_s$ và $R_n$.
- **Lệnh test:** `pytest tests/test_t0_7_r_criterion.py -v` (kỳ vọng: 13 passed)

---

## 4. Giai đoạn 2: Story 1 — Truy nhập Ngẫu nhiên (RACH) và Kết nối RRC

### [T1.1] [Story 1] Thủ tục RACH 4 Bước và Thiết lập Kênh mang SRB1 (Msg1 đến Msg4)
- **Phụ thuộc:** T0.2b, T0.2c, T0.3a, T0.6.
- **Lý do:** UE bắt buộc phải hoàn thành RACH và thiết lập kênh báo hiệu vô tuyến SRB1 trước khi có thể truyền bản tin NAS Registration Request.
- **Mô tả:** Xây dựng luồng bản tin giữa UE (`127.0.0.11`) và gNB (`127.0.0.2`):
  - Msg1: PRACH Preamble.
  - Msg2: MAC RAR mang Timing Advance, UL Grant, TC-RNTI.
  - Msg3: `RRCSetupRequest` (`nr-rrc.ul.ccch`) mang `ue-Identity` (randomValue 39 bit) và `establishmentCause: mo-Signalling`.
  - Msg4: `RRCSetup` (`nr-rrc.dl.ccch`) mang cấu hình SRB1 và Contention Resolution MAC CE.
  - Xử lý trường hợp từ chối `RRCReject` với tham số `waitTime`.
- **Nghiệm thu đo được:**
  - `tshark -r trace.pcapng -Y "nr-rrc.rrcSetupRequest_element or nr-rrc.rrcSetup_element"` giải mã thành công $100\%$, 0 malformed, 0 warning.
  - UE chuyển trạng thái sang `RRC_CONNECTED`, thiết lập thực thể PDCP cho SRB1.
- **Lệnh test:** `pytest tests/test_t1_1_rach_rrc_setup.py -v` (kỳ vọng: 11 passed)

---

### [T1.2] [Story 1] Hoàn tất Thiết lập RRC (RRCSetupComplete mang Dedicated NAS-Message)
- **Phụ thuộc:** T1.1.
- **Lý do:** gNB dựa vào bản tin `RRCSetupComplete` trên kênh SRB1 để trích xuất `dedicatedNAS-Message` (chứa Registration Request) và chọn AMF đích.
- **Mô tả:** UE gửi bản tin `RRCSetupComplete` (`nr-rrc.ul.dcch`) chứa `selectedPLMN-Identity: 1`, `registeredAMF` (chỉ khi UE đã có 5G-GUTI), và trường `dedicatedNAS-Message` đóng gói bản tin NAS đầu tiên.
- **Nghiệm thu đo được:**
  - Bản tin `RRCSetupComplete` mã hóa UPER chuẩn; Wireshark giải mã thấy rõ trường `dedicatedNAS-Message`.
  - tshark kiểm tra trường `nr-rrc.rrcSetupComplete_element` $\rightarrow$ 0 malformed, 0 warning.
- **Lệnh test:** `pytest tests/test_t1_2_rrc_setup_complete.py -v` (kỳ vọng: 3 passed)

---

## 5. Giai đoạn 3: Story 2 — Đăng ký và Bảo mật 5G SA (Registration & Security)

### [T2.1] [P] [Story 2] Thiết lập Giao diện N2 NGAP (NGSetup) và Chuyển tiếp InitialUEMessage
- **Phụ thuộc:** T0.3a (không phụ thuộc RRC vì NGSetup là thủ tục mức trạm gNB - AMF).
- **Lý do:** gNB và AMF phải thiết lập mối quan hệ N2 trước khi có thể trao đổi bản tin của thuê bao.
- **Mô tả:** gNB (`127.0.0.2`) kết nối TCP với AMF (`127.0.0.5:38412`), trao đổi `NGSetupRequest` $\rightarrow$ `NGSetupResponse`. Khi nhận được `RRCSetupComplete` từ UE, gNB tạo bản tin NGAP `InitialUEMessage` (Procedure Code 15) gán `RAN-UE-NGAP-ID`, kèm `UserLocationInformation` và chuyển tiếp `NAS-PDU` tới AMF.
- **Nghiệm thu đo được:**
  - `NGSetupRequest`, `NGSetupResponse` và `InitialUEMessage` mã hóa APER chuẩn.
  - Khung pcapng xuất ra dạng SCTP PPID 60 với CRC32c little-endian; tshark giải mã đúng giao thức `ngap`, 0 malformed, 0 warning.
- **Lệnh test:** `pytest tests/test_t2_1_ngap_setup_init.py -v` (kỳ vọng: 4 passed)

---

### [T2.2a] [Story 2] Luồng SBI Mạng lõi và Xác thực 5G-AKA Thành công
- **Phụ thuộc:** T0.1 (Milenage/KDF), T1.2, T2.1.
- **Lý do:** AMF chỉ có thể khởi động thủ tục nhận thực với AUSF/UDM sau khi nhận được định danh SUCI từ bản tin `InitialUEMessage`.
- **Mô tả:** 
  - AMF gửi yêu cầu nhận thực: `POST http://127.0.0.8:80/nausf-auth/v1/ue-authentications`.
  - AUSF gọi `POST http://127.0.0.9:80/nudm-ueau/v1/{supiOrSuci}/security-information/generate-auth-data` (TS 29.503) để lấy vector 5G-AKA (RAND, AUTN, XRES*, $K_{AUSF}, K_{SEAF}$).
  - AMF gửi NAS `Authentication Request` (`RAND, AUTN, ngKSI, ABBA`) tới UE qua gNB.
  - UE tính Milenage, so sánh MAC thành công, tính RES* và gửi lại `Authentication Response`.
  - AMF xác nhận kết quả xác thực thành công với AUSF qua phương thức: `PUT http://127.0.0.8:80/nausf-auth/v1/ue-authentications/{authCtxId}/5g-aka-confirmation` (TS 29.509).
- **Nghiệm thu đo được:**
  - RES* tính toán tại UE trùng khớp $100\%$ với XRES* tại AUSF/UDM với bộ khóa TS 35.208 Test Set 1.
  - Trace ghi nhận đúng 6 bản tin SBI HTTP/1.1 JSON (3 cặp Request/Response) trên cổng 80 và 2 bản tin NAS 5GMM; Wireshark tự động mổ xẻ không cần decode-as, 0 malformed.
- **Lệnh test:** `pytest tests/test_t2_2a_aka_success.py -v` (kỳ vọng: 5 passed)

---

### [T2.2b] [Story 2] Xử lý Lỗi Xác thực (MAC Failure, Synch Failure với AUTS, và Authentication Reject)
- **Phụ thuộc:** T2.2a.
- **Lý do:** Đảm bảo hệ thống xử lý đúng đắn các tình huống lỗi bảo mật thực tế theo chuẩn 3GPP TS 24.501 §8.2.4 và TS 33.102 §6.3.5.
- **Mô tả:** 
  - Ca lỗi 1 (Sai khóa $K$): UE kiểm tra MAC của AUTN thất bại $\rightarrow$ UE KHÔNG tính RES*, lập tức gửi `Authentication Failure (Cause: MAC failure theo TS 24.501 §5.4.1.3.7)`. AMF gửi `Authentication Reject (theo TS 24.501 §5.4.1.3.5)` và giải phóng kết nối.
  - Ca lỗi 2 (Lệch số đếm $SQN$): UE kiểm tra thấy $SQN \le SQN_{max}$ $\rightarrow$ UE sinh mã xác thực đồng bộ $AUTS = ConcSQN_{MS} \oplus f_5^*(K, RAND) \parallel f_1^*(K, SQN_{MS}, RAND, AMF)$, gửi `Authentication Failure (Cause: Synch failure)`. UDM dùng $f_5^*$ khôi phục $SQN_{MS}$, đồng bộ lại bộ đếm và sinh vector xác thực mới thành công.
- **Nghiệm thu đo được:**
  - Ca MAC failure: UE gửi đúng mã nguyên nhân 3GPP; AMF gửi `Authentication Reject`; không có bản tin SMC nào được phát ra.
  - Ca Synch failure: UDM khôi phục $SQN_{MS}$ khớp từng bit với giá trị của UE; lượt xác thực lại kế tiếp thành công $100\%$.
- **Lệnh test:** `pytest tests/test_t2_2b_auth_failures.py -v` (kỳ vọng: 4 passed)

---

### [T2.2c] [Story 2] Tính toán và Giải che Định danh SUCI Bằng ECIES Profile A
- **Phụ thuộc:** T0.1, T2.2a.
- **Lý do:** Đảm bảo việc che giấu định danh thuê bao trên giao diện vô tuyến sử dụng mã hóa đường cong elliptic (ECIES Profile A) thật theo TS 33.501 Phụ lục C.4.
- **Mô tả:** UE sử dụng khóa công khai của mạng lõi ($Curve25519$) để mã hóa SUPI thành SUCI. UDM sử dụng khóa bí mật tương ứng để giải mã (de-conceal) SUCI khôi phục lại SUPI. Kiểm thử trực tiếp với bộ vector thử chuẩn trong 3GPP TS 33.501 Annex C.4.
- **Nghiệm thu đo được:**
  - SUCI sinh ra từ UE giải mã tại UDM ra đúng SUPI `imsi-001010000000001`.
  - Khớp $100\%$ vector thử mã hóa và giải mã trong TS 33.501 Annex C.4.
- **Lệnh test:** `pytest tests/test_t2_2c_suci_ecies.py -v` (kỳ vọng: 3 passed)

---

### [T2.3] [Story 2] Kích hoạt Bảo mật NAS (NAS Security Mode Command / Complete)
- **Phụ thuộc:** T0.2c, T2.2a.
- **Lý do:** Toàn bộ các bản tin NAS sau bước này bắt buộc phải được bảo vệ toàn vẹn bằng khóa $K_{NASint}$ và mã hóa bằng $K_{NASenc}$.
- **Mô tả:** AMF phái sinh $K_{NASint}$ và $K_{NASenc}$ từ $K_{SEAF}$, gửi `Security Mode Command` (chọn thuật toán $128\text{-NIA2}$ toàn vẹn và $128\text{-NEA0}$ hoặc $128\text{-NEA2}$). UE kiểm tra MAC, thiết lập an ninh NAS, gửi `Security Mode Complete` đóng gói bản tin NAS bảo vệ chở số định danh thiết bị IMEISV. Nếu UE kiểm tra MAC thất bại, UE gửi `Security Mode Reject`.
- **Nghiệm thu đo được:**
  - MAC của bản tin NAS được tính đúng bằng AES-CMAC ($128\text{-NIA2}$).
  - Wireshark mổ xẻ thấy rõ bản tin `Security Mode Command` và `Security Mode Complete`.
  - Ca phủ định: sửa đổi 1 bit của SMC làm UE gửi `Security Mode Reject`.
- **Lệnh test:** `pytest tests/test_t2_3_nas_security.py -v` (kỳ vọng: 4 passed)

---

### [T2.4] [Story 2] Khởi tạo Ngữ cảnh Vô tuyến (InitialContextSetupRequest) và Bảo mật AS (AS SMC)
- **Phụ thuộc:** T0.2c, T2.3.
- **Lý do:** TS 38.331 §5.6.1.1 quy định mạng CHỈ ĐƯỢC truy vấn năng lực UE **sau khi bảo mật AS đã được kích hoạt thành công**.
- **Mô tả:** 
  - AMF gửi NGAP `InitialContextSetupRequest` tới gNB mang khóa an ninh $K_{gNB}$, GUAMI, Allowed NSSAI, và UE Security Capabilities.
  - gNB phái sinh khóa theo TS 33.501 Bảng A.8-1:
    - $K_{RRCint} = \text{KDF}(K_{gNB}, \text{0x69}, P0=\text{b'\x04'}, P1=\text{b'\x02'})[-16:]$
    - $K_{RRCenc} = \text{KDF}(K_{gNB}, \text{0x69}, P0=\text{b'\x03'}, P1=\text{b'\x02'})[-16:]$
  - gNB gửi RRC `SecurityModeCommand` (`nr-rrc.dl.dcch`) tới UE.
  - UE kích hoạt thực thể an ninh PDCP, tính MAC-I $128\text{-NIA2}$ với `COUNT` 32 bit, `BEARER` 5 bit (SRB1 là `0`), `DIRECTION = 1` và gửi phản hồi RRC `SecurityModeComplete` (`nr-rrc.ul.dcch`).
- **Nghiệm thu đo được:**
  - Khung NGAP `InitialContextSetupRequest` và RRC `SecurityModeCommand/Complete` đạt 0 malformed, 0 warning.
  - Sau bước này, toàn bộ bản tin RRC DCCH được gắn mã bảo vệ toàn vẹn MAC-I 4 byte.
- **Lệnh test:** `pytest tests/test_t2_4_as_security.py -v` (kỳ vọng: 4 passed)

---

### [T2.5a] [Story 2] Truy vấn và Báo cáo Năng lực Vô tuyến UE (UE Capability Transfer)
- **Phụ thuộc:** T2.4 (thực hiện sau khi AS Security đã kích hoạt thành công).
- **Lý do:** gNB thu thập thông tin năng lực phần cứng của UE (băng tần hỗ trợ, tổ hợp CA, tham số PDCP) và chuyển tiếp cho mạng lõi qua N2.
- **Mô tả:** 
  - gNB gửi RRC `UECapabilityEnquiry` (`nr-rrc.dl.dcch`) truy vấn năng lực RAT `nr` và `eutra-nr`.
  - UE phản hồi RRC `UECapabilityInformation` (`nr-rrc.ul.dcch`) khai báo: băng n41, n78, b1, b3, b8, b28, Power Class 3, MIMO layers, CA combinations.
  - gNB chuyển tiếp tới AMF bằng bản tin NGAP `UERadioCapabilityInfoIndication`.
- **Nghiệm thu đo được:**
  - Bản tin `UECapabilityInformation` được giải mã chi tiết trong Wireshark với cây phân cấp thông số chi tiết (supportedBandListNR, featureSets, pdcp-Parameters), 0 malformed, 0 warning.
  - `tshark -r trace.pcapng -Y "nr-rrc.ueCapabilityInformation_element"` khớp $100\%$ cấu trúc ASN.1.
- **Lệnh test:** `pytest tests/test_t2_5a_ue_capability.py -v` (kỳ vọng: 3 passed)

---

### [T2.5b] [Story 2] Chấp thuận Đăng ký (Registration Accept / Complete) và Hoàn tất Ngữ cảnh
- **Phụ thuộc:** T2.5a.
- **Lý do:** Hoàn tất toàn trình Story 2; chuyển trạng thái UE sang `5GMM-REGISTERED` và `RRC_CONNECTED`.
- **Mô tả:** 
  - gNB gửi RRC `RRCReconfiguration` mang cấu hình SRB2, measConfig và tải tin `dedicatedNAS-MessageList` chứa `Registration Accept` (cấp 5G-GUTI, TAI list, Allowed NSSAI, $T_{3512} = 50\text{ phút}$).
  - UE áp dụng cấu hình, gửi RRC `RRCReconfigurationComplete` tới gNB.
  - gNB gửi NGAP `InitialContextSetupResponse` báo cáo AMF ngữ cảnh đã hoàn tất.
  - UE gửi NAS `Registration Complete` tới AMF. AMF gửi `Configuration Update Command` (tùy chọn).
- **Nghiệm thu đo được:**
  - Toàn trình Story 1 + Story 2 chạy liên tục (trạng thái warm cache) hoàn thành trong thời gian $< 3.0\text{ giây}$.
  - Toàn bộ file trace pcapng đạt: `_ws.malformed == 0`, `_ws.expert.severity >= 6291456 == 0`, không có gói rơi về `data`.
  - Thứ tự bản tin trong trace khớp $100\%$ với TS 23.502 §4.2.2.2.2.
- **Lệnh test:** `pytest tests/test_t2_5b_registration_e2e.py -v` (kỳ vọng: 5 passed)

---

### [T2.6] [Story 2] Kiểm thử Kiến trúc Cốt lõi và Các Ca Biên (Edge Cases Verification)
- **Phụ thuộc:** T2.5b.
- **Lý do:** Kiểm tra các ràng buộc kiến trúc sống còn (2 UE đồng thời, thuê bao lạ, tắt đột ngột NF, reset sạch sẽ trạng thái giữa các lần chạy) ngay sau Story 2 để bảo đảm nền tảng vững chắc trước khi mở rộng sang PDU Session.
- **Mô tả:** 
  - **Ca 1 (2 UE đăng ký đồng thời):** UE#1 (`127.0.0.11`) và UE#2 (`127.0.0.12`) cùng chạy thủ tục đăng ký. Kiểm tra bộ cấp phát: C-RNTI, RAN-UE-NGAP-ID, AMF-UE-NGAP-ID, và 5G-GUTI hoàn toàn tách biệt, không trùng lặp.
  - **Ca 2 (Thuê bao lạ không có trong UDM):** UE gửi Registration Request với SUCI/SUPI không tồn tại trong UDM $\rightarrow$ UDM trả lỗi HTTP 404 cho AUSF $\rightarrow$ AMF gửi `Registration Reject (Cause #3: Illegal UE theo TS 24.501 §5.5.1.2.5)` tới UE trong vòng $\le 5\text{ s}$ SimClock; bản tin Reject từ mạng không chứa thêm định danh nhạy cảm ngoài những gì UE đã gửi.
  - **Ca 3 (Chạy lần thứ hai - Clean Reset):** Khởi chạy lại kịch bản; kiểm tra bộ nhớ, socket và đặc biệt là bộ đếm $SQN$ được reset đồng bộ để không phát sinh Synch failure ngoài ý muốn.
  - **Ca 4 (NF tắt đột ngột):** Tắt tiến trình AUSF hoặc UDM giữa lúc đang bắt tay; AMF ghi nhận timeout trong vòng $\le 5\text{ s}$ SimClock, trả lỗi có kiểm soát, không bị treo tiến trình (deadlock).
- **Nghiệm thu đo được:**
  - 2 UE đăng ký thành công đồng thời, mọi ID độc lập $100\%$.
  - Ca UE lạ nhận đúng bản tin Reject kèm mã Cause chuẩn 3GPP TS 24.501.
  - Chạy lặp lại 5 lần liên tiếp: kết quả thành công $100\%$ (5/5 lần chạy), không rò rỉ socket (không gặp lỗi Windows 10048).
- **Lệnh test:** `pytest tests/test_t2_6_edge_cases.py -v` (kỳ vọng: 6 passed)

---

## 6. Giai đoạn 4: Story 3 — Phiên Dữ liệu PDU Session và Mặt bằng Người dùng (User Plane)

### [T3.1] [Story 3] Giao diện N4 PFCP (Association & Session Establishment)
- **Phụ thuộc:** T2.6.
- **Lý do:** SMF và UPF phải thiết lập quan hệ kết hợp PFCP và quy tắc xử lý gói tin (PDR, FAR, QER, URR) trước khi kích hoạt đường hầm GTP-U.
- **Mô tả:** Xây dựng tiến trình SMF (`127.0.0.4`) và UPF (`127.0.0.7`) trao đổi qua UDP cổng 8805:
  - `PFCP Association Setup Request / Response`.
  - `PFCP Session Establishment Request / Response`: gán Node ID, F-SEID, quy tắc định tuyến PDR, hành động chuyển tiếp FAR (chứa TEID Uplink/Downlink), giới hạn tốc độ QER (5QI 9).
- **Nghiệm thu đo được:**
  - Bản tin PFCP đóng gói chuẩn cấu trúc TLV theo 3GPP TS 29.244.
  - Wireshark nhận diện đúng giao thức `pfcp` trên UDP 8805, 0 malformed, 0 warning.
- **Lệnh test:** `pytest tests/test_t3_1_pfcp_session.py -v` (kỳ vọng: 4 passed)

---

### [T3.2a] [Story 3] Thiết lập Phiên PDU Session và Kênh mang Vô tuyến DRB1
- **Phụ thuộc:** T3.1.
- **Lý do:** Thiết lập đường truyền báo hiệu điều khiển giữa UE, AMF, SMF và gNB để cấp địa chỉ IP cho thiết bị và cấu hình kênh mang dữ liệu vô tuyến.
- **Mô tả:** 
  - UE gửi `PDU Session Establishment Request` (5GSM) qua `UL NAS Transport`.
  - AMF gọi `POST /nsmf-pdusession/v1/sm-contexts` tới SMF; SMF tương tác PCF (`Npcf_SMPolicyControl`).
  - SMF gửi thông tin đường hầm qua `Namf_Communication_N1N2MessageTransfer`.
  - AMF gửi NGAP `PDUSessionResourceSetupRequest` tới gNB chở `PDU Session Establishment Accept` (cấp IP cho UE: `10.45.0.2`, DNS, QoS rules).
  - gNB gửi RRC `RRCReconfiguration` thiết lập DRB1 và ánh xạ SDAP (QFI 1); UE phản hồi `RRCReconfigurationComplete`.
  - gNB phản hồi NGAP `PDUSessionResourceSetupResponse` chứa TEID Downlink. SMF cập nhật UPF qua `Nsmf_PDUSession_UpdateSMContext` (Bước 15) và `PFCP Session Modification`.
- **Nghiệm thu đo được:**
  - UE nhận được địa chỉ IP `10.45.0.2` trong bản tin PDU Session Establishment Accept.
  - Kênh mang DRB1 được thiết lập; Wireshark giải mã chi tiết các trường cấu hình SDAP và GTP TEID hai chiều, 0 malformed.
- **Lệnh test:** `pytest tests/test_t3_2a_pdu_session_setup.py -v` (kỳ vọng: 5 passed)

---

### [T3.2b] [Story 3] Sửa đổi và Giải phóng Phiên PDU Session (Modification & Release)
- **Phụ thuộc:** T3.2a.
- **Lý do:** Hoàn thiện toàn bộ vòng đời quản lý phiên dữ liệu PDU Session theo TS 23.502 §4.3.3 và §4.3.4.
- **Mô tả:** 
  - Thủ tục Modification: SMF gửi `PDU Session Modification Command` thay đổi QoS; UE phản hồi `Complete`.
  - Thủ tục Release: UE hoặc mạng gửi `5GSM PDU Session Release Request` $\rightarrow$ SMF gọi `PFCP Session Deletion Request/Response` giải phóng tài nguyên UPF $\rightarrow$ NGAP `PDUSessionResourceReleaseCommand / Response` $\rightarrow$ RRCReconfiguration giải phóng DRB1 $\rightarrow$ `5GSM PDU Session Release Complete`.
- **Nghiệm thu đo được:**
  - Toàn bộ chuỗi bản tin N1, N2, N4 giải phóng phiên thực thi đúng thứ tự; tài nguyên đường hầm GTP-U được giải phóng hoàn toàn tại UPF và gNB (F-SEID và TEID bị xóa).
  - Trace pcapng đạt 0 malformed, 0 warning.
- **Lệnh test:** `pytest tests/test_t3_2b_pdu_session_release.py -v` (kỳ vọng: 4 passed)

---

### [T3.3] [Story 3] Truyền Dữ liệu Mặt bằng Người dùng qua GTP-U (N3 Ping Test)
- **Phụ thuộc:** T3.2a.
- **Lý do:** Chứng minh luồng dữ liệu người dùng (User Plane) hoạt động thông suốt hai chiều qua đường hầm GTP-U N3.
- **Mô tả:** Tiến trình UE gửi gói tin IP ICMP Echo Request (`10.45.0.2` $\rightarrow$ `8.8.8.8`). gNB đóng gói vào tiêu đề GTP-U (UDP cổng 2152) kèm GTP Extension Header PDU Session Container mang chỉ số `QFI = 1` theo TS 38.415. UPF nhận gói, gỡ vỏ GTP-U, sinh ICMP Echo Reply và đóng gói gửi ngược lại qua đường hầm GTP-U Downlink tới UE.
- **Nghiệm thu đo được:**
  - Gói tin ICMP Echo Request và Reply hiển thị trên sơ đồ tuần tự và trace pcapng.
  - tshark kiểm tra giao thức `gtp` trên cổng 2152, thấy rõ trường Extension Header QFI mang giá trị 1 theo TS 38.415, 0 malformed.
- **Lệnh test:** `pytest tests/test_t3_3_gtpu_ping.py -v` (kỳ vọng: 3 passed)

---

## 7. Giai đoạn 5: Story 4 — Trạng thái Nghỉ, Đánh thức và Phân trang (Idle, Inactive, Service Request & Paging)

### [T4.1] [Story 4] Giải phóng Ngữ cảnh Vô tuyến về CM-IDLE và Trạng thái RRC_INACTIVE
- **Phụ thuộc:** T3.2a.
- **Lý do:** Khi hết thời gian truyền dữ liệu (Inactivity Timer), mạng giải phóng kết nối vô tuyến để tiết kiệm năng lượng theo đúng quy trình TS 23.502 §4.2.6.
- **Mô tả:** 
  - Sau khoảng thời gian không có lưu lượng, gNB gửi NGAP `UEContextReleaseRequest (Cause: User Inactivity)` tới AMF.
  - AMF gửi NGAP `UEContextReleaseCommand` $\rightarrow$ gNB gửi RRC `RRCRelease` (`nr-rrc.dl.dcch`).
  - gNB gửi NGAP `UEContextReleaseComplete` tới AMF.
  - Sau khi nhận được `UEContextReleaseComplete`, AMF yêu cầu SMF vô hiệu hóa kết nối mặt bằng người dùng (`Nsmf_PDUSession_UpdateSMContext` deactivate và `PFCP Session Modification` với UPF).
  - Hỗ trợ 2 kịch bản:
    1. Về `CM-IDLE`: RRCRelease thông thường.
    2. Về `RRC_INACTIVE` (không giải phóng N2): RRCRelease mang cấu hình `suspendConfig` (I-RNTI, RNA update timer). Phục hồi kết nối nhanh bằng `RRCResumeRequest` $\rightarrow$ `RRCResume` $\rightarrow$ `RRCResumeComplete` hoặc gửi `rna-Update`.
- **Nghiệm thu đo được:**
  - FSM của UE và gNB chuyển trạng thái giữa CONNECTED, IDLE và INACTIVE đúng theo mô hình trạng thái TS 38.331.
  - Thủ tục RRCResume khôi phục thành công ngữ cảnh SRB/DRB mà không cần chạy lại quy trình đăng ký ban đầu.
- **Lệnh test:** `pytest tests/test_t4_1_idle_inactive.py -v` (kỳ vọng: 5 passed)

---

### [T4.2] [Story 4] Thủ tục Tìm gọi và Yêu cầu Dịch vụ (Paging & Service Request)
- **Phụ thuộc:** T4.1.
- **Lý do:** Khi có dữ liệu đường xuống tới UE đang ở trạng thái Idle, mạng phải tìm gọi (Paging) và UE gửi Service Request để thiết lập lại kết nối mặt bằng người dùng.
- **Mô tả:** 
  - Gói tin đường xuống tới UPF $\rightarrow$ UPF gửi `PFCP Session Report Request (Downlink Data Notification)` tới SMF.
  - SMF gọi `Namf_Communication_N1N2MessageTransfer` tới AMF.
  - AMF gửi NGAP `Paging` tới gNB $\rightarrow$ gNB phát RRC `Paging` trên kênh `nr-rrc.pcch`.
  - UE nhận bản tin Paging, thực hiện RACH với `establishmentCause: mt-Access`, gửi bản tin NAS `Service Request` (`Service type = mobile terminated services`).
  - Mạng tái kích hoạt kênh mang DRB1; gói tin dữ liệu bị đệm được chuyển giao thành công tới UE.
- **Nghiệm thu đo được:**
  - Bản tin RRC Paging hiển thị trên kênh PCCH với đúng UE-Identity (5G-S-TMSI).
  - Bản tin NAS Service Request mang đúng `Service type` theo chuẩn TS 24.501 §9.11.3.50.
  - Đường hầm GTP-U được khôi phục, gói tin ping Downlink tới UE thành công.
- **Lệnh test:** `pytest tests/test_t4_2_paging_service_request.py -v` (kỳ vọng: 4 passed)

---

## 8. Giai đoạn 6: Story 5 — Tính Di động và Chuyển giao Vô tuyến (Measurement & Handover)

### [T5.1a] [Story 5] Cấu hình Đo lường và Báo cáo Đo đạc Sự kiện A3
- **Phụ thuộc:** T0.5, T2.5b.
- **Lý do:** Báo cáo đo lường sự kiện A3 là điều kiện bắt buộc để trạm gNB phục vụ ra quyết định chuyển giao sang cell lân cận.
- **Mô tả:** gNB#1 cấu hình `measConfig` trong RRCReconfiguration (Sự kiện A3: Cell lân cận tốt hơn serving theo Offset, Hysteresis, Time-to-Trigger TTT = 320 ms). UE di chuyển từ vị trí phục vụ sang gần gNB#2; động cơ vô tuyến tính toán suy hao, áp bộ lọc L3 ($k=4$). Khi thỏa mãn điều kiện liên tục qua khoảng thời gian TTT, UE phát RRC `MeasurementReport` (`nr-rrc.ul.dcch`).
- **Nghiệm thu đo được:**
  - Sự kiện A3 chỉ kích hoạt khi $RSRP_{\text{lân cận}} - Hys > RSRP_{\text{phục vụ}} + Off$ duy trì đủ $320\text{ ms}$ SimClock.
  - Bản tin `MeasurementReport` được mã hóa UPER chuẩn, 0 malformed, 0 warning.
- **Lệnh test:** `pytest tests/test_t5_1a_measurement_a3.py -v` (kỳ vọng: 4 passed)

---

### [T5.1b] [Story 5] Bổ sung Toàn bộ Bộ Sự kiện Đo lường 3GPP (A1, A2, A4, A5, A6, B1, B2)
- **Phụ thuộc:** T5.1a.
- **Lý do:** Đáp ứng đầy đủ danh mục sự kiện đo đạc chuẩn theo 3GPP TS 38.331 §5.5.4 phục vụ quản lý di động đa tần và liên công nghệ.
- **Mô tả:** Triển khai logic phát sinh báo cáo đo đạc cho:
  - Event A1: Serving tốt hơn ngưỡng.
  - Event A2: Serving xấu hơn ngưỡng (kích hoạt đo inter-freq).
  - Event A4: Neighbor tốt hơn ngưỡng.
  - Event A5: Serving xấu hơn ngưỡng 1 VÀ Neighbor tốt hơn ngưỡng 2.
  - Event A6: Neighbor tốt hơn SCell.
  - Event B1 / B2: Sự kiện liên công nghệ (Inter-RAT tới trạm 4G LTE eNB).
- **Nghiệm thu đo được:**
  - 100% các sự kiện A1, A2, A4, A5, A6, B1, B2 được kích hoạt đúng điều kiện toán học ngưỡng tín hiệu theo từng kịch bản thay đổi khoảng cách cấu hình.
  - Mọi bản tin `MeasurementReport` xuất ra trace đều được tshark giải mã đúng loại event.
- **Lệnh test:** `pytest tests/test_t5_1b_measurement_events.py -v` (kỳ vọng: 7 passed)

---

### [T5.2] [Story 5] Chuyển giao Trực tiếp Qua Giao diện Xn (Xn Handover)
- **Phụ thuộc:** T5.1a, T3.2a.
- **Lý do:** Đảm bảo tính di động liên cell tốc độ cao giữa 2 trạm gNB không làm gián đoạn luồng dữ liệu người dùng.
- **Mô tả:** 
  - Khởi chạy gNB#2 (`127.0.0.3`). Kết nối Xn giữa gNB#1 và gNB#2 qua `TCP 38422` (xuất pcapng dạng SCTP PPID 61).
  - gNB#1 gửi `XnAP HandoverRequest` $\rightarrow$ gNB#2 phản hồi `HandoverRequestAcknowledge` chứa bản tin RRC `reconfigurationWithSync`.
  - gNB#1 chuyển tiếp tới UE $\rightarrow$ UE đồng bộ sang gNB#2 và gửi `RRCReconfigurationComplete`.
  - gNB#1 gửi `XnAP SNStatusTransfer` và chuyển tiếp dữ liệu đường hầm.
  - gNB#2 gửi NGAP `PathSwitchRequest` tới AMF $\rightarrow$ SMF cập nhật UPF sang gNB#2 qua `Nsmf_PDUSession_UpdateSMContext` và `PFCP Session Modification`.
  - AMF gửi NGAP `PathSwitchRequestAcknowledge` $\rightarrow$ gNB#2 gửi `XnAP UEContextRelease` giải phóng tài nguyên tại gNB#1.
- **Nghiệm thu đo được:**
  - Bản tin XnAP và NGAP mã hóa APER chuẩn, SCTP PPID 61 (XnAP) và 60 (NGAP).
  - Đường hầm GTP-U Downlink được chuyển từ gNB#1 sang gNB#2; gói ping tiếp tục thành công với tỷ lệ mất gói 0%.
- **Lệnh test:** `pytest tests/test_t5_2_xn_handover.py -v` (kỳ vọng: 5 passed)

---

### [T5.3a] [Story 5] Chuyển giao Qua Mạng lõi N2 (N2-based Handover)
- **Phụ thuộc:** T5.1a, T3.2a.
- **Lý do:** Cung cấp phương án chuyển giao khi giữa 2 trạm gNB không có liên kết giao diện Xn trực tiếp.
- **Mô tả:** Thực hiện kịch bản N2 Handover theo TS 23.502 §4.9.1.3:
  - gNB#1 gửi NGAP `HandoverRequired` tới AMF $\rightarrow$ AMF gửi NGAP `HandoverRequest` tới gNB#2.
  - gNB#2 phản hồi `HandoverRequestAcknowledge` $\rightarrow$ AMF gửi NGAP `HandoverCommand` tới gNB#1.
  - gNB#1 gửi RRCReconfiguration tới UE $\rightarrow$ UE kết nối gNB#2 $\rightarrow$ gNB#2 gửi NGAP `HandoverNotify`.
  - AMF điều phối giải phóng ngữ cảnh tại trạm nguồn qua NGAP `UEContextReleaseCommand`.
- **Nghiệm thu đo được:**
  - Chuỗi bản tin N2 Handover khớp $100\%$ thứ tự chuẩn 3GPP.
  - File trace pcapng đạt 0 malformed, 0 warning.
- **Lệnh test:** `pytest tests/test_t5_3a_n2_handover.py -v` (kỳ vọng: 4 passed)

---

### [T5.3b] [Story 5] Cập nhật Vùng Đăng ký (Periodic & Mobility Registration Update)
- **Phụ thuộc:** T2.5b.
- **Lý do:** Đảm bảo mạng luôn theo dõi được vùng định vị của UE theo chu kỳ hoặc khi di chuyển sang vùng TAI mới.
- **Mô tả:** 
  - Kịch bản 1 (Periodic Update): Khi timer chu kỳ $T_{3512}$ hết hạn, UE gửi NAS `Registration Request (Type: Periodic Registration Updating)`. AMF phản hồi `Registration Accept`.
  - Kịch bản 2 (Mobility Update): Khi UE chuyển sang cell có TAC mới nằm ngoài TAI List được cấp, UE gửi NAS `Registration Request (Type: Mobility Registration Updating)`. Mạng cấp TAI List mới trong `Registration Accept`.
- **Nghiệm thu đo được:**
  - Bản tin NAS mang đúng Registration Type theo TS 24.501 §9.11.3.7.
  - File trace pcapng đạt 0 malformed, 0 warning.
- **Lệnh test:** `pytest tests/test_t5_3b_registration_update.py -v` (kỳ vọng: 3 passed)

---

## 8b. Giai đoạn Story 9: Story 9 — Bản đồ Tương tác và Trực quan hóa Không gian (Interactive Simulation Map & Procedure Inspector)

### [T9.1] [Story 9] API Thế giới Mô phỏng và Điều khiển Đồng hồ Ảo (Simulation World API)
- **Phụ thuộc:** T0.2a, T0.5, T5.3b.
- **Lý do:** Cung cấp giao diện dịch vụ RESTful và WebSocket thời gian thực cho frontend web để quản lý vị trí không gian của các thực thể mạng và kiểm soát đồng hồ mô phỏng.
- **Mô tả:** Triển khai module `emu5g/web/` cung cấp API thế giới mô phỏng:
  - Máy chủ HTTP / WebSocket (dựa trên `aiohttp`) chỉ bind duy nhất vào địa chỉ loopback `127.0.0.1`.
  - Kiểm tra nghiêm ngặt `Origin` header (chỉ chấp nhận `localhost` hoặc `127.0.0.1`), từ chối mọi yêu cầu có Origin lạ (HTTP 403 / WS Close).
  - Phòng vệ giới hạn miền giá trị: Tọa độ $(x, y) \in [-50000, 50000]\text{ m}$, công suất $0 \le P_{tx} \le 60\text{ dBm}$, số lượng trạm $\le 50$, số lượng UE $\le 100$.
  - Quản lý trạm vô tuyến: Thêm, xóa, cập nhật vị trí $(x, y)$, PCI, băng tần (n78: 3.5 GHz, n41: 2.55 GHz, LTE: 1.8/2.1 GHz) và công suất phát.
  - Quản lý UE: Thêm UE (SUPI hợp lệ trong cơ sở dữ liệu `subscribers.json`), cập nhật tọa độ $(x, y)$, đặt vận tốc $(v_x, v_y)$ hoặc lộ trình waypoint; kết nối gửi thông điệp `UPDATE_POSITION` tới `AirProcess` để cập nhật mô hình suy hao kênh truyền (T0.5).
  - Điều khiển đồng hồ ảo: Chạy liên tục (run), tạm dừng (pause), hoặc tiến từng bước (step `+1 ms` hoặc `+10 ms`).
- **Nghiệm thu đo được:**
  - 100% các endpoint REST và kênh WebSocket phản hồi đúng mã trạng thái HTTP 200/400/403.
  - Các yêu cầu vượt miền giá trị hoặc Origin không hợp lệ bị từ chối dứt khoát.
- **Lệnh test:** `pytest tests/test_t9_1_simulation_api.py -v` (kỳ vọng: 6 passed)

---

### [T9.2] [Story 9] Giao diện Bản đồ Phẳng Không gian (Flat Meter Map UI)
- **Phụ thuộc:** T9.1.
- **Lý do:** Cung cấp trải nghiệm trực quan hóa vị trí thực tế của trạm và thuê bao, trực tiếp điều khiển di chuyển để quan sát các hiện tượng vô tuyến.
- **Mô tả:** Triển khai giao diện tĩnh tại `emu5g/web/static/` tuân thủ nguyên tắc cách ly mạng hoàn toàn:
  - Giao diện HTML/Canvas thuần túy, không tải bất kỳ tài nguyên hay CDN ngoại vi nào từ Internet (Offline First 100%).
  - Bản đồ phẳng theo hệ mét với gốc $(0,0)$ ở trung tâm, hỗ trợ thao tác kéo thả trạm và UE, cuộn chuột zoom và kéo bản đồ.
  - Điều khiển UE di chuyển tương tác bằng phím mũi tên / WASD hoặc vẽ đường đi đa điểm (waypoints).
  - Hiển thị lớp phủ RSRP Heatmap (cường độ sóng của cell phục vụ tốt nhất tại từng tọa độ) được tính toán từ phía server.
  - Màu sắc UE tự động đổi màu theo trạng thái thực tế: Xám (`RRC_IDLE` / `5GMM-DEREGISTERED`), Vàng (`RRC_INACTIVE`), Xanh lục (`RRC_CONNECTED` / `5GMM-REGISTERED`).
- **Nghiệm thu đo được:**
  - Tải trang tĩnh không phát sinh bất kỳ yêu cầu mạng nào ra bên ngoài localhost.
  - Kéo thả hoặc bấm phím cập nhật tức thì vị trí UE qua WebSocket tới server.
- **Lệnh test:** `pytest tests/test_t9_2_map_ui.py -v` (kỳ vọng: 4 passed)

---

### [T9.3] [Story 9] Bảng Thủ tục Mạng và Thanh tra Bản tin (Procedure Inspector)
- **Phụ thuộc:** T9.1, T0.3a.
- **Lý do:** Giúp người học liên kết trực tiếp giữa chuyển động không gian của UE với các thủ tục báo hiệu giao thức 3GPP đang diễn ra.
- **Mô tả:** 
  - Khi người dùng nhấp chọn một UE hoặc trạm trên bản đồ: Hiển thị danh sách các thủ tục theo dòng thời gian (Registration, PDU Session Establishment, Paging, Handover, Cell Reselection...) được lọc từ Central Trace Collector theo UE ID tương ứng.
  - Khi nhấp chọn một bản tin cụ thể trên dòng thời gian:
    1. Cây giải mã phân cấp (Decoded Tree) đầy đủ các tầng giao thức.
    2. Bảng định nghĩa và giải thích ý nghĩa tham số tiếng Việt tra cứu từ `data/explanations_5g.json` kèm trích dẫn điều mục chuẩn 3GPP.
    3. Khung mã nhị phân thô (Raw Hex Dump) tương ứng với bản tin.
    4. Sơ đồ trình tự trực quan (Sequence Diagram) tạo tự động qua hàm `generate_svg_diagram`.
- **Nghiệm thu đo được:**
  - Danh sách thủ tục hiển thị đúng thứ tự thời gian của thuê bao được chọn.
  - Độ phủ giải thích tiếng Việt tra cứu thành công $\ge 90\%$ các trường bắt buộc của bản tin được chọn.
- **Lệnh test:** `pytest tests/test_t9_3_procedure_inspector.py -v` (kỳ vọng: 5 passed)

---

### [T9.4] [Story 9] Kiểm thử Tích hợp Bản đồ Tương tác và Di chuyển Chuyển giao (Integration & Handover E2E)
- **Phụ thuộc:** T9.1, T9.2, T9.3, T5.2.
- **Lý do:** Xác thực toàn diện tính tương tác của bản đồ: điều khiển UE di chuyển qua lại giữa hai trạm kích hoạt chính xác chuỗi đo đạc A3 và chuyển giao Handover.
- **Mô tả:** 
  - Kịch bản tích hợp: Thiết lập 2 trạm gNB1 (PCI 1, vị trí $x=0, y=0$) và gNB2 (PCI 2, vị trí $x=1000, y=0$).
  - Đặt UE tại $x=100, y=0$ (thuộc vùng phủ sóng gNB1) hoàn tất Initial Registration.
  - Điều khiển UE di chuyển dần từ gNB1 sang gNB2: Tín hiệu gNB1 suy giảm trong khi gNB2 tăng dần.
  - Bảng thủ tục ghi nhận: Kích hoạt báo cáo đo lường Event A3 $\rightarrow$ Chuyển giao trực tiếp qua giao diện Xn (Xn Handover) sang gNB2 $\rightarrow$ Hoàn tất chuyển giao và luồng dữ liệu tiếp tục thông suốt.
  - Chụp ảnh giao diện web thực tế lưu vào hồ sơ nghiệm thu kèm lệnh chạy lại được độc lập.
- **Nghiệm thu đo được:**
  - Toàn bộ chuỗi thủ tục đo lường và chuyển giao hiển thị đúng thứ tự trên bảng thủ tục.
  - Ảnh chụp giao diện thực tế lưu trữ tại `docs/images/story9_map_inspector.png`.
- **Lệnh test:** `pytest tests/test_t9_4_interactive_map_e2e.py -v` (kỳ vọng: 4 passed)

---

## 9. Giai đoạn 7: Story 6 — Xử lý Sự cố, Bộ đếm Thời gian và Hủy Đăng ký (Failure & Deregistration)

### [T6.1a] [Story 6] Sự cố Mất Liên kết Vô tuyến (Radio Link Failure - RLF) và Tái lập RRC
- **Phụ thuộc:** T0.5, T1.1.
- **Lý do:** Kiểm tra khả năng tự phục hồi của thiết bị khi chất lượng sóng suy giảm đột ngột dẫn đến mất đồng bộ vô tuyến.
- **Mô tả:** UE di chuyển vào vùng mất sóng ($RSRP < -125\text{ dBm}$), tầng vật lý báo chỉ báo out-of-sync liên tiếp tới bộ đếm $N_{310} = 20$. UE kích hoạt timer $T_{310} = 2000\text{ ms}$. Khi $T_{310}$ hết hạn, UE công bố RLF, thực hiện tìm kiếm cell lân cận và gửi RRC `RRCReestablishmentRequest` (`nr-rrc.ul.ccch`) tới cell mới $\rightarrow$ nhận `RRCReestablishment` $\rightarrow$ gửi `RRCReestablishmentComplete`.
- **Nghiệm thu đo được:**
  - Bộ đếm $N_{310}$ ghi nhận đủ 20 chỉ báo out-of-sync và timer $T_{310}$ đếm ngược đủ $2000\text{ ms}$ SimClock trước khi kích hoạt RLF theo TS 38.331 §5.3.10.
  - Thủ tục tái lập RRC hoàn tất thành công, không làm rơi phiên dữ liệu.
- **Lệnh test:** `pytest tests/test_t6_1a_rlf_reestablishment.py -v` (kỳ vọng: 4 passed)

---

### [T6.1b] [Story 6] Từ chối Đăng ký với Các Mã Nguyên nhân Chuẩn 3GPP (Registration Reject Causes)
- **Phụ thuộc:** T2.2a.
- **Lý do:** Đáp ứng yêu cầu sư phạm: người học quan sát được các mã lỗi thực tế của mạng di động khi đăng ký thất bại.
- **Mô tả:** Mô phỏng các tình huống AMF gửi `Registration Reject` với các mã nguyên nhân chuẩn:
  - Mã #3: `Illegal UE` (Thiết bị đầu cuối không hợp lệ) $\rightarrow$ UE chuyển về trạng thái `5GMM-DEREGISTERED` theo TS 24.501 §5.5.1.2.5.
  - Mã #7: `5GS services not allowed` $\rightarrow$ UE chuyển về trạng thái `5GMM-DEREGISTERED`.
  - Mã #11: `PLMN not allowed` $\rightarrow$ UE chuyển về trạng thái `5GMM-DEREGISTERED.PLMN-SEARCH`.
- **Nghiệm thu đo được:**
  - Từng mã nguyên nhân hiển thị đúng mã số và chuỗi định danh trên cây giải mã kèm giải thích tiếng Việt tra từ từ điển dữ liệu.
  - File trace pcapng đạt 0 malformed, 0 warning.
- **Lệnh test:** `pytest tests/test_t6_1b_registration_reject_causes.py -v` (kỳ vọng: 3 passed)

---

### [T6.2a] [Story 6] Kiểm chứng Chi tiết Bộ đếm Thời gian và Cơ chế Phát lại (Timer Verification)
- **Phụ thuộc:** T0.2a (sử dụng SimClock để kiểm soát bước thời gian).
- **Lý do:** Khắc phục sai sót của PLAN cũ (không được quy định "mọi timer phát lại 4 lần"); mỗi timer 3GPP có quy định phát lại và xử lý hết hạn hoàn toàn khác nhau.
- **Mô tả:** Tiêm lỗi chặn bản tin để kiểm chứng quy tắc chuẩn hóa của từng timer:
  - Timer $T_{3550}$ (chờ Registration Complete từ UE): AMF gửi Registration Accept, chặn bản tin Complete $\rightarrow$ AMF phát lại Registration Accept định kỳ $6\text{ s}$ SimClock; hủy bỏ thủ tục ở lần hết hạn thứ 5 (đúng 4 lần phát lại) theo TS 24.501 §5.5.1.2.7.
  - Timer $T_{3560}$ (chờ NAS Security Mode Complete): AMF gửi SMC, chặn Complete $\rightarrow$ phát lại SMC định kỳ $6\text{ s}$; hủy bỏ ở lần hết hạn thứ 5 (đúng 4 lần phát lại) theo TS 24.501 §5.4.1.5.
  - Timer $T_{3510}$ (chờ Registration Accept phía UE): UE gửi Registration Request, chặn phản hồi $\rightarrow$ UE quản lý qua bộ đếm số lần thử (Registration Attempt Counter) lên tới tối đa 5 lần theo TS 24.501 §5.5.1.2.6.
  - Timer $T_{3512}$ (Periodic Registration): Timer chu kỳ ($54\text{ phút}$), không có cơ chế phát lại.
  - Timer $T_{3517}$ (Service Request): UE gửi Service Request, chặn phản hồi $\rightarrow$ timer hết hạn thì hủy thủ tục ngay, không phát lại.
- **Nghiệm thu đo được:**
  - $T_{3550}$ và $T_{3560}$ phát lại đúng 4 lần (tổng 5 lần hết hạn) rồi hủy bỏ phiên theo TS 24.501.
  - $T_{3510}$ tuân thủ đúng attempt counter 5.
  - Thời gian và số lần phát lại được đo lường bằng SimClock với sai số 0 ms.
- **Lệnh test:** `pytest tests/test_t6_2a_timers_retransmission.py -v` (kỳ vọng: 5 passed)

---

### [T6.2b] [Story 6] Thủ tục Hủy Đăng ký Mạng (Deregistration Procedures)
- **Phụ thuộc:** T2.5b.
- **Lý do:** Hoàn thiện vòng đời kết nối: giải phóng sạch sẽ ngữ cảnh an ninh và định danh thuê bao khi tắt máy hoặc mạng yêu cầu.
- **Mô tả:** 
  - Kịch bản 1 (UE-initiated Switch-off): UE tắt nguồn, gửi NAS `Deregistration Request (Switch off)`. AMF giải phóng ngữ cảnh ngay mà không cần gửi `Deregistration Accept`.
  - Kịch bản 2 (UE-initiated Normal): UE hủy đăng ký chủ động, gửi `Deregistration Request (Normal)`. AMF phản hồi `Deregistration Accept`.
  - Kịch bản 3 (Network-initiated): AMF gửi `Deregistration Request` tới UE; UE phản hồi `Deregistration Accept`.
- **Nghiệm thu đo được:**
  - 100% các kịch bản hủy đăng ký thực thi thành công; FSM chuyển về `5GMM-DEREGISTERED`.
  - File trace pcapng đạt 0 malformed, 0 warning.
- **Lệnh test:** `pytest tests/test_t6_2b_deregistration.py -v` (kỳ vọng: 4 passed)

---

## 10. Giai đoạn 8: Story 7 — Hệ thống 4G LTE Đối chiếu Đầy đủ

### [T7.1] [Story 7] Khởi tạo Cụm Tiến trình Mạng 4G LTE Độc lập
- **Phụ thuộc:** T0.3a.
- **Lý do:** Cung cấp cụm thực thể 4G LTE độc lập để người học đối chiếu trực tiếp kiến trúc EPC với 5GC.
- **Mô tả:** Xây dựng cụm tiến trình: eNB (`127.0.0.20`), MME (`127.0.0.21`), SGW (`127.0.0.22`), PGW (`127.0.0.23`), HSS (`127.0.0.24`), PCRF (`127.0.0.25`), P-CSCF (`127.0.0.26`). Các tiến trình bind vào đúng IP loopback riêng biệt, tránh xung đột socket.
- **Nghiệm thu đo được:**
  - Toàn bộ 7 tiến trình 4G khởi động thành công, lắng nghe trên các cổng socket quy định.
  - Không gặp lỗi Windows Error 10048 (`WSAEADDRINUSE`).
- **Lệnh test:** `pytest tests/test_t7_1_4g_init.py -v` (kỳ vọng: 3 passed)

---

### [T7.2a] [Story 7] Quảng bá LTE (L0), Kết nối RRC (L1) và Xác thực EPS-AKA (L2a)
- **Phụ thuộc:** T7.1, T0.1.
- **Lý do:** Thiết lập kết nối vô tuyến LTE và xác thực an ninh tầng mạng lõi EPC cho thiết bị.
- **Mô tả:** 
  - eNB phát MIB, SIB1..3, SIB6 (UTRA), SIB7 (GERAN) trên kênh BCCH. UE tính tiêu chuẩn S LTE.
  - UE thực hiện RACH Msg1..4, `RRCConnectionRequest` $\rightarrow$ `RRCConnectionSetup` $\rightarrow$ `RRCConnectionSetupComplete`.
  - UE gửi `Attach Request` lồng `PDN Connectivity Request`. eNB chuyển tiếp qua S1AP `InitialUEMessage` (PPID 18).
  - MME tương tác HSS qua giao thức Diameter S6a: `AIR / AIA` lấy vector EPS-AKA.
  - MME gửi `Authentication Request` (RAND, AUTN); UE tính Milenage và trả `Authentication Response` (RES).
  - MME gửi NAS `Security Mode Command` $\rightarrow$ UE gửi `Security Mode Complete`.
  - Hỗ trợ các nhánh lỗi: 4G Identity Req/Rsp, Auth Failure (MAC/Synch+AUTS), Auth Reject, SMC Reject.
- **Nghiệm thu đo được:**
  - Bản tin Diameter S6a, S1AP (PPID 18), LTE RRC, EPS NAS mã hóa chuẩn bằng `pycrate`.
  - File trace pcapng thỏa mãn 4 điều kiện tshark: 0 malformed, 0 warning, 0 data fallback.
- **Lệnh test:** `pytest tests/test_t7_2a_4g_auth.py -v` (kỳ vọng: 5 passed)

---

### [T7.2b] [Story 7] Hoàn tất Đính kèm 4G (Initial Attach) và Kênh mang Mặc định (Default Bearer)
- **Phụ thuộc:** T7.2a.
- **Lý do:** Hoàn tất kịch bản Attach toàn trình của 4G LTE. Khắc phục lỗi thứ tự của PLAN cũ: ESM Information bắt buộc phải đứng TRƯỚC Update Location (ULR/ULA).
- **Mô tả:** 
  - MME gửi `ESM Information Request` tới UE; UE phản hồi `ESM Information Response` (cung cấp APN).
  - Sau khi có APN, MME mới gửi S6a `Update-Location-Request (ULR)` tới HSS; HSS phản hồi `ULA`.
  - MME gửi GTPv2-C `Create Session Request` tới SGW/PGW (cổng UDP 2123); nhận `Create Session Response` (cấp IP cho UE).
  - MME gửi S1AP `InitialContextSetupRequest` tới eNB chở `Attach Accept` và `Activate Default EPS Bearer Context Request`.
  - eNB gửi RRC `SecurityModeCommand/Complete` (bảo mật AS LTE) $\rightarrow$ `UECapabilityEnquiry/Information` $\rightarrow$ `RRCConnectionReconfiguration` $\rightarrow$ `Attach Complete` $\rightarrow$ GTPv2-C `Modify Bearer Request/Response`.
- **Nghiệm thu đo được:**
  - Thứ tự bản tin trong trace: `ESM Information` đứng trước `ULR/ULA` $100\%$ theo đúng TS 23.401 §5.3.2.1.
  - UE nhận được IP và Default EPS Bearer được thiết lập thành công.
  - Trace pcapng đạt 0 malformed, 0 warning.
- **Lệnh test:** `pytest tests/test_t7_2b_4g_attach_complete.py -v` (kỳ vọng: 5 passed)

---

### [T7.3a] [Story 7] Trạng thái Nghỉ, Tìm gọi và Yêu cầu Dịch vụ 4G LTE (L3)
- **Phụ thuộc:** T7.2b.
- **Lý do:** Cung cấp tính năng quản lý kết nối ECM-IDLE và ECM-CONNECTED của mạng 4G để so sánh với 5G.
- **Mô tả:** 
  - eNB gửi S1AP `UEContextReleaseRequest` $\rightarrow$ MME gửi GTPv2-C `Release Access Bearers Request/Response` tới SGW $\rightarrow$ MME gửi S1AP `UEContextReleaseCommand` $\rightarrow$ eNB gửi `RRCConnectionRelease` đưa UE về `ECM-IDLE`.
  - Khi có dữ liệu: SGW gửi GTPv2-C `Downlink Data Notification (DDN)` $\rightarrow$ MME gửi S1AP `Paging` $\rightarrow$ eNB phát `LTE RRC Paging` $\rightarrow$ UE gửi NAS `Service Request` 4 byte khôi phục kết nối.
- **Nghiệm thu đo được:**
  - Bản tin Service Request 4 byte của LTE được tshark giải mã đúng cấu trúc theo TS 24.301 §8.2.25.
  - Đường truyền S1-U GTP-U được khôi phục thành công, 0 malformed.
- **Lệnh test:** `pytest tests/test_t7_3a_4g_idle_paging.py -v` (kỳ vọng: 4 passed)

---

### [T7.3b] [Story 7] Cập nhật Vùng Theo dõi và Tách mạng 4G (TAU & Detach - L4)
- **Phụ thuộc:** T7.2b.
- **Lý do:** Hoàn thiện cơ chế quản lý vị trí và hủy kết nối của thuê bao 4G LTE.
- **Mô tả:** 
  - Kịch bản TAU: Hỗ trợ cả 2 trường hợp:
    1. TAU không đổi MME: `Tracking Area Update Request` $\rightarrow$ `Accept` $\rightarrow$ `Complete`.
    2. TAU đổi MME: MME mới gửi GTPv2-C `S10 Context Request / Response / Acknowledge` lấy ngữ cảnh từ MME cũ.
  - Kịch bản Detach: Hỗ trợ UE tắt máy (`Detach Request Switch-off`), UE tách mạng thông thường (`Detach Request/Accept`), và Mạng chủ động tách mạng (`Network-initiated Detach`).
- **Nghiệm thu đo được:**
  - Bản tin GTPv2-C trên giao diện S10 (cổng 2123) trao đổi ngữ cảnh thành công giữa 2 MME.
  - File trace pcapng đạt 0 malformed, 0 warning.
- **Lệnh test:** `pytest tests/test_t7_3b_4g_tau_detach.py -v` (kỳ vọng: 4 passed)

---

### [T7.4] [Story 7] Đo đạc và Chuyển giao 4G (X2 & S1 Handover - L5)
- **Phụ thuộc:** T7.2b.
- **Lý do:** Hoàn thiện tính năng di động của 4G LTE. Khắc phục lỗi thứ tự S1 Handover của PLAN cũ.
- **Mô tả:** 
  - eNB cấu hình `measConfig` trong RRCConnectionReconfiguration; UE gửi `MeasurementReport LTE` (Event A3) kèm Measurement Gap pattern (gp0/gp1).
  - Chuyển giao X2: `X2AP HandoverRequest` $\rightarrow$ `RequestAcknowledge` $\rightarrow$ `RRCConnectionReconfiguration (mobilityControlInfo)` $\rightarrow$ `SNStatusTransfer` $\rightarrow$ S1AP `PathSwitchRequest/Acknowledge` $\rightarrow$ `X2AP UEContextRelease`.
  - Chuyển giao S1 (Thứ tự đúng TS 23.401 §5.5.1.2.2): `S1AP HandoverRequired` $\rightarrow$ `HandoverRequest` $\rightarrow$ `HandoverRequestAcknowledge` $\rightarrow$ `HandoverCommand` $\rightarrow$ `eNBStatusTransfer` $\rightarrow$ `MMEStatusTransfer` $\rightarrow$ `HandoverNotify`.
- **Nghiệm thu đo được:**
  - Thứ tự các bản tin S1AP Handover khớp $100\%$ TS 23.401 §5.5.1.2.2.
  - Bản tin X2AP (PPID 27) và S1AP (PPID 18) giải mã thành công trong tshark, 0 malformed.
- **Lệnh test:** `pytest tests/test_t7_4_4g_handover.py -v` (kỳ vọng: 5 passed)

---

### [T7.5] [Story 7] Dịch vụ Thoại VoLTE và Kênh mang Chuyên dụng QCI 1 (L6)
- **Phụ thuộc:** T7.2b.
- **Lý do:** Hoàn thiện kịch bản dịch vụ thoại chất lượng cao của mạng 4G LTE.
- **Mô tả:** 
  - Đăng ký IMS: SIP `REGISTER` $\rightarrow$ `401 Unauthorized` (IMS-AKA) $\rightarrow$ `REGISTER` $\rightarrow$ `200 OK`.
  - Thiết lập cuộc gọi: SIP `INVITE` $\rightarrow$ P-CSCF gọi Diameter Rx `AAR/AAA` tới PCRF $\rightarrow$ PCRF gọi Diameter Gx `RAR/RAA` tới PGW $\rightarrow$ PGW khởi tạo GTPv2-C `Create Bearer Request (QCI 1)` qua S11.
  - MME gửi S1AP `E-RABSetupRequest` tới eNB; eNB gửi RRCConnectionReconfiguration thiết lập Dedicated Bearer QCI 1 cho UE $\rightarrow$ phản hồi `E-RABSetupResponse`.
  - Luồng SIP hoàn tất: `183 Session Progress` $\rightarrow$ `PRACK` $\rightarrow$ `200 OK` $\rightarrow$ `UPDATE` $\rightarrow$ `200 OK` $\rightarrow$ `180 Ringing` $\rightarrow$ `200 OK` $\rightarrow$ `ACK`.
  - Kết thúc cuộc gọi: SIP `BYE` $\rightarrow$ `200 OK` $\rightarrow$ S1AP `E-RABReleaseCommand / Response` thu hồi kênh mang chuyên dụng QCI 1.
- **Nghiệm thu đo được:**
  - Toàn bộ luồng SIP (UDP 5060) và tương tác tầng mang E-RAB QCI 1 khớp $100\%$ file tham chiếu `docs/ref/ref_4g_volte.pcapng`.
  - File trace pcapng đạt 0 malformed, 0 warning.
- **Lệnh test:** `pytest tests/test_t7_5_volte_dedicated_bearer.py -v` (kỳ vọng: 6 passed)

---

## 11. Giai đoạn 9: Story 8 — Dịch vụ Thoại 5G VoNR và Chuyển về 4G (VoNR & EPS Fallback)

### [T8.1] [Story 8] Dịch vụ Thoại 5G VoNR và Thiết lập QoS Flow 5QI 1
- **Phụ thuộc:** T3.2a, T7.5.
- **Lý do:** Hoàn thiện tính năng dịch vụ thoại gốc trên mạng 5G SA (Voice over New Radio).
- **Mô tả:** UE đăng ký IMS trên nền mạng 5G qua kênh PDU Session IMS (DNN `ims`). Khi khởi tạo cuộc gọi SIP `INVITE`, SMF kích hoạt sửa đổi phiên (`PDU Session Modification Command`) thiết lập QoS Flow chuyên dụng mang chỉ số `5QI = 1`.
- **Nghiệm thu đo được:**
  - Bản tin SIP trao đổi qua giao diện N3; QoS Flow 5QI 1 được gán vào DRB tương ứng.
  - File trace pcapng đạt 0 malformed, 0 warning.
- **Lệnh test:** `pytest tests/test_t8_1_vonr_setup.py -v` (kỳ vọng: 4 passed)

---

### [T8.2] [Story 8] Chuyển về 4G Khi Gọi Thoại (EPS Fallback)
- **Phụ thuộc:** T8.1, T7.2b.
- **Lý do:** Đáp ứng tình huống mạng 5G không hỗ trợ hoặc không đủ điều kiện duy trì thoại VoNR, bắt buộc phải chuyển thiết bị về mạng 4G LTE để thực hiện cuộc gọi.
- **Mô tả:** Khi nhận yêu cầu thiết lập thoại nhưng gNB phát hiện chất lượng sóng hoặc cấu hình yêu cầu chuyển hướng:
  - Phương án 1 (EPS Fallback via Redirection): gNB gửi RRC `RRCRelease` chứa `redirectedCarrierInfo` chỉ định tần số EARFCN của mạng 4G. UE ngắt kết nối 5G, chuyển sang eNB và thực hiện kết nối cuộc gọi trên 4G.
  - Phương án 2 (EPS Fallback via Handover): gNB gửi NGAP `HandoverRequired` chỉ định cell đích E-UTRA.
- **Nghiệm thu đo được:**
  - Bản tin RRCRelease chứa đúng cấu hình chuyển hướng tần số LTE theo TS 38.331.
  - UE tái kết nối thành công sang trạm eNB 4G và thực hiện cuộc gọi thoại VoLTE không bị rớt.
- **Lệnh test:** `pytest tests/test_t8_2_eps_fallback.py -v` (kỳ vọng: 4 passed)

---

### [T8.3] [Story 8] Kiểm thử Tích hợp Toàn diện Toàn bộ Hệ thống (Final Acceptance Test)
- **Phụ thuộc:** Hoàn thành toàn bộ các task từ T0.0a đến T8.2.
- **Lý do:** Bàn giao sản phẩm hoàn chỉnh cho Reviewer Claude nghiệm thu toàn diện dự án Emu5G.
- **Mô tả:** Chạy toàn bộ testsuite tích hợp kiểm tra chéo:
  - Toàn bộ 285 bản tin trong `COVERAGE.md` đều có file trace pcapng kiểm chứng.
  - Chạy kịch bản tự động toàn trình: `python run.py --scenario all`.
  - Kiểm tra tiêu chuẩn Wireshark cho mọi file trace sinh ra: `_ws.malformed == 0`, `_ws.expert.severity >= 6291456 == 0`, không có gói rơi về `data`.
  - Kiểm tra độ phủ từ điển tiếng Việt đạt $\ge 90\%$ các trường bắt buộc.
- **Nghiệm thu đo được:**
  - Lệnh `pytest tests/ -v` đạt $100\%$ PASSED (không có test nào failed hoặc skipped).
  - Hệ thống chạy hoàn thành trên Windows 10 bằng 1 lệnh duy nhất, mã thoát exit code = 0.
- **Lệnh test:** `pytest tests/ -v` (kỳ vọng: toàn bộ test suite passed)
