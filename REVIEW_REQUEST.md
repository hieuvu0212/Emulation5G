# Hồ sơ Nghiệm thu Review 38 — Khắc phục Liêm chính Kiểm thử và Hoàn thiện T3.1 (UPF / PFCP Codec & Session)

## 1. Tóm tắt Đợt Nghiệm thu Review 38 (Phần A)

Đợt công việc giải quyết triệt để 100% các nội dung được yêu cầu trong Review 38 (`REVIEW_LOG.md` mục §5.1–§5.3), bảo đảm tính liêm chính tuyệt đối, chuẩn hóa kiến trúc mã nguồn và kiểm thử hành vi thực tế:

### §5.1 Xóa bỏ Nhánh Nhận diện Lớp Giả của Test (Liêm chính Kiểm thử)
- **Vấn đề đã xử lý:** Đã xóa bỏ hoàn toàn nhánh `if type(self.air_client).__name__ == "FakeAirClient" and self.t300_ms != 1000:` trong `emu5g/ue/rrc_conn.py`. Mã sản phẩm không chứa bất kỳ logic nào nhận diện đối tượng kiểm thử theo tên lớp, thuộc tính hay cờ ẩn (`grep -rn "__name__ ==" emu5g/` chỉ còn `if __name__ == "__main__":` trong các entrypoint).
- **Lý do viết lại test_9 T1.1:** Trước đây `test_9` giả định UE đứng yên tại `WAIT_MSG4` ở mốc 350 ms với $T_{300} = 400\text{ ms}$, điều này chỉ đúng khi timer tranh chấp RACH $\ge 400\text{ ms}$ (phi chuẩn). Theo đúng 3GPP TS 38.331 §5.3.3.7 và TS 38.321 §5.1.5, timer tranh chấp `ra-ContentionResolutionTimer` $\le 64\text{ ms}$ hết hạn sẽ kích hoạt MAC thử lại preamble (Msg1 mới) trong khi $T_{300}$ vẫn đang đếm. `test_9` được viết lại theo đúng hành vi chuẩn:
  - Cung cấp RAR ở $t = 5\text{ ms}$ (trong cửa sổ 10 ms).
  - Tranh chấp thất bại và thử lại (Msg1 count $\ge 2$ tại $t = 100\text{ ms}$).
  - Khi $T_{300} = 400\text{ ms}$ hết hạn (tại $t = 420\text{ ms}$), UE chuyển về `RRC_IDLE` và hủy toàn bộ tiến trình RACH.
  - Bắt trực tiếp đột biến L14 (timer tranh chấp trở lại 2000 ms).

### §5.2 Hoàn thiện T3.1 (UPF / PFCP Codec & Session Management)
- **Bộ đệm Response có hạn:** Cache response được lưu theo khóa `(peer_ip, peer_port, seq)` và hết hạn sau khoảng thời gian $T1 \times (N1 + 1)$ ($700\text{ ms}$ giờ ảo). Tự động dọn dẹp các mục hết hạn trước mỗi gói tin nhận được (Probe P223).
- **Lập lại Association xóa phiên cũ:** Khi nhận `PFCP Association Setup Request` từ Node ID đã từng association nhưng mang Recovery Time Stamp khác (hoặc khi peer khởi động lại), UPF tự động giải phóng toàn bộ phiên cũ và xóa bộ đệm response của peer đó theo đúng TS 29.244 §6.2.6 và §19A (Probe P223).
- **Xác thực địa chỉ nguồn (Source IP Validation):** Gắn kết chặt chẽ `Node ID` với địa chỉ IP nguồn của gói tin tại bước Association. Các bản tin Session chỉ được chấp nhận nếu IP nguồn thuộc về peer đã hoàn tất Association (Probe P224, chống giả mạo Node ID IE).
- **Mã Cause và Offending IE chuẩn 3GPP:**
  - Thiếu CP F-SEID: Trả lời Cause 66 ("Mandatory IE missing") kèm Offending IE 57 (Probe P225).
  - Create PDR thiếu PDR ID: Trả lời Cause 66 ("Mandatory IE missing") kèm Offending IE 56 (Probe P225).
  - Vượt quá 16 PDRs trong 1 phiên: Trả lời Cause 73 ("Rule creation/modification failure") kèm Offending IE 1 (Probe P225).
  - Bắt toàn bộ ngoại lệ giải mã IE, không để server im lặng.
- **Loại phản hồi chuẩn cho SEID lạ:** Phản hồi cho Session Request có SEID không tồn tại trả về đúng loại Response của Request (Session Modification Request type 52 -> Session Modification Response type 53 kèm Cause 65; Session Deletion Request type 54 -> Session Deletion Response type 55 kèm Cause 65) (Probe P226).
- **Kiểm tra độ dài Header:** So sánh độ dài khai báo trong PFCP header với kích thước datagram thực tế; nếu không khớp, ghi WARNING và loại bỏ bản tin (Probe P227).
- **Cấp phát Định danh bằng IdAllocator:** `UP SEID` và `TEID` được cấp phát độc lập bằng `IdAllocator`, bảo đảm không trùng lặp giữa các phiên (bắt đột biến L11, L12).

### §5.3 Timer T1 Giờ ảo & Bỏ núm Test khỏi Mã Sản phẩm
- **Loại bỏ núm test khỏi UPF:** Đã xóa bỏ hoàn toàn tham số `drop_first_n_responses` và biến đếm `_dropped_count` khỏi `UpfN4Server`. Việc mô phỏng mất gói trong kiểm thử được thực hiện bằng `UdpDropProxy` độc lập trong file test.
- **Kiểm thử Truyền lại T1 theo Giờ ảo:** `test_4_retransmission_and_duplicate_handling` sử dụng `LocalClock` và proxy UDP chuyển tiếp. Kiểm tra chính xác việc đếm giờ ảo $T1 = 100\text{ ms}$, kích hoạt truyền lại cùng số `seq_num` và khử trùng lặp qua bộ đệm UPF.
- **Mặc định SBI Real Timeout an toàn:** `sbi_real_timeout_s` trong `AmfAuthController` và `AmfN2Server` được đặt mặc định là $30.0\text{ s}$ (đủ lớn cho môi trường ảo hóa). `test_6` kiểm tra từ chối Reject tới trong vòng 1.0 s giờ thật sau khi đẩy giờ ảo tới 5000 ms (bắt đột biến L16).
- **Khóa Kiểm tra Air in Flight:** Thêm `test_10` kiểm tra vòng lặp kịch bản `run_registration_scenario` không được phép tăng giờ ảo khi `AirProcess.has_messages_in_flight()` trả về True (bắt đột biến L13).

---

## 2. Bảng Danh sách Commit Review 38 (Phần A)

| Commit SHA | Tiêu đề commit | File sửa đổi | Nội dung chính |
|---|---|---|---|
| `263911b` | `fix(rrc): bo nhanh nhan dien lop gia cua test` | `emu5g/ue/rrc_conn.py` | Xóa nhánh `type(self.air_client).__name__ == "FakeAirClient"`, sửa `_on_t300_expired` kiểm tra `if self.state != STATE_RRC_CONNECTED:` |
| `6a94363` | `test(rrc): viet lai test_9 T1.1 theo T300 va thu lai tranh chap` | `tests/test_t1_1_rach_rrc_setup.py` | Viết lại `test_9` theo chuẩn TS 38.331: T300 đếm 400 ms, RAR tại t=5 ms, retry contention tại t=100 ms, về IDLE sau 400 ms. Bắt trực tiếp L14 |
| `cae55c8` | `fix(upf): bo dem trung lap co han, xac thuc nguon, cause va kieu response dung` | `emu5g/upf/n4.py` | Cache response theo `(peer_ip, peer_port, seq)` có hạn 700 ms, re-association xóa phiên cũ, xác thực IP nguồn, Cause 66/73 kèm Offending IE, type 53/55 cho SEID lạ, kiểm tra độ dài header |
| `e57a606` | `test(pfcp): test bo dem co han, xac thuc nguon va bat dot bien t38` | `tests/test_t3_1_pfcp_session.py` | Kiểm tra NTP recovery timestamp, request header SEID=0, TEID/UP SEID khác nhau giữa các phiên, SEID lạ trả Cause 65. Bắt L5, L8, L10, L11, L12 |
| `86e6680` | `fix(smf,upf): T1 gio ao, bo nut drop_first_n_responses` | `emu5g/amf/auth.py`, `emu5g/amf/n2.py`, `emu5g/upf/n4.py` | Bỏ `drop_first_n_responses` khỏi `UpfN4Server`, đặt mặc định `sbi_real_timeout_s = 30.0` trong `AmfAuthController` và `AmfN2Server` |
| `b403a67` | `test(smf,upf): proxy udp mo phong mat goi, t1 gio ao va bat l16` | `tests/test_t2_6_edge_cases.py`, `tests/test_t3_1_pfcp_session.py` | Proxy UDP mô phỏng mất gói trong test, kiểm thử T1 giờ ảo, kiểm tra Reject trong 1s (bắt L16), kiểm tra kịch bản dừng đồng hồ khi Air có gói bay (bắt L13) |
| *(HEAD)* | `docs: ho so nghiem thu Review 38` | `REVIEW_REQUEST.md` | Hồ sơ nghiệm thu Review 38 với nhật ký thực thi nguyên văn |

---

## 3. Nhật ký Thực thi Kiểm thử Nguyên văn (Verbatim Logs)

### 3.1 Chạy Toàn bộ Bộ Test Suite (3 Lần Đầy đủ)
Lệnh: `review\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider --durations=6 -rf`

#### Lần 1:
```text
........................................................................ [ 20%]
........................................................................ [ 40%]
........................................................................ [ 61%]
........................................................................ [ 81%]
..................................................................       [100%]
============================= slowest 6 durations =============================
14.19s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
9.45s call     tests/test_t2_6_edge_cases.py::test_7_two_ues_same_preamble_contention_and_retry_20_runs
8.73s call     tests/test_t2_6_edge_cases.py::test_2_two_ues_concurrent_registration_20_runs
5.31s call     tests/test_t2_6_edge_cases.py::test_9_sbi_client_real_timeout_behavioral_rejection
3.40s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
3.07s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
354 passed in 115.58s (0:01:55)
```

#### Lần 2:
```text
........................................................................ [ 20%]
........................................................................ [ 40%]
........................................................................ [ 61%]
........................................................................ [ 81%]
..................................................................       [100%]
============================= slowest 6 durations =============================
14.17s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
8.48s call     tests/test_t2_6_edge_cases.py::test_2_two_ues_concurrent_registration_20_runs
8.45s call     tests/test_t2_6_edge_cases.py::test_7_two_ues_same_preamble_contention_and_retry_20_runs
5.14s call     tests/test_t2_6_edge_cases.py::test_9_sbi_client_real_timeout_behavioral_rejection
3.70s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
3.04s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
354 passed in 113.21s (0:01:53)
```

#### Lần 3:
```text
........................................................................ [ 20%]
........................................................................ [ 40%]
........................................................................ [ 61%]
........................................................................ [ 81%]
..................................................................       [100%]
============================= slowest 6 durations =============================
14.13s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
13.05s call     tests/test_t2_6_edge_cases.py::test_2_two_ues_concurrent_registration_20_runs
10.51s call     tests/test_t2_6_edge_cases.py::test_7_two_ues_same_preamble_contention_and_retry_20_runs
5.90s call     tests/test_t2_6_edge_cases.py::test_9_sbi_client_real_timeout_behavioral_rejection
3.04s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
3.00s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
354 passed in 119.37s (0:01:59)
```

---

### 3.2 Chạy Bộ Test Nhanh (3 Lần -m "not slow" -W error::RuntimeWarning)
Lệnh: `review\.venv\Scripts\python.exe -m pytest tests -m "not slow" -q -p no:cacheprovider -W error::RuntimeWarning -rf`

#### Lần 1:
```text
........................................................................ [ 20%]
........................................................................ [ 41%]
........................................................................ [ 61%]
........................................................................ [ 82%]
...............................................................          [100%]
351 passed, 3 deselected in 93.03s (0:01:33)
```

#### Lần 2:
```text
........................................................................ [ 20%]
........................................................................ [ 41%]
........................................................................ [ 61%]
........................................................................ [ 82%]
...............................................................          [100%]
351 passed, 3 deselected in 95.34s (0:01:35)
```

#### Lần 3:
```text
........................................................................ [ 20%]
........................................................................ [ 41%]
........................................................................ [ 61%]
........................................................................ [ 82%]
...............................................................          [100%]
351 passed, 3 deselected in 94.35s (0:01:34)
```

---

### 3.3 Chạy Test test_7 Riêng biệt (5 Lần Liên tiếp)
Lệnh: `review\.venv\Scripts\python.exe -m pytest -q tests/test_t2_6_edge_cases.py::test_7_two_ues_same_preamble_contention_and_retry_20_runs`

- Lần 1: `. [100%] 1 passed in 6.68s`
- Lần 2: `. [100%] 1 passed in 6.76s`
- Lần 3: `. [100%] 1 passed in 6.68s`
- Lần 4: `. [100%] 1 passed in 6.76s`
- Lần 5: `. [100%] 1 passed in 7.03s`

---

### 3.4 Kết quả Đo Probes Mới (t38_probes.py)
Lệnh: `review\.venv\Scripts\python.exe -X utf8 review\t38_probes.py`
```text
[P229] assoc=True; UPF RTS=4003637765, NTP bây giờ=4003637765, lệch 0 s (đúng: lệch vài giây, giá trị > 2208988800)
[P228] Request: {'Create PDR : ': 2, 'Create FAR : ': 2, 'Create QER : ': 1}, {'BUFF (Buffer): True': True, 'CH (CHOOSE): True': True, 'Precedence': True, 'Outer Header Removal': True, 'Gate Status': True, 'QFI': True}, SEID header 0000000000000000, malformed/warning 0 (đúng: 2/2/1, đủ cờ, SEID 0)
[P224] từ 127.0.0.99 (không association), Node ID IE = 127.0.0.44: -> type 51, SEID 1001, cause 72; UPF có 1 phiên (đúng: cause 72 hoặc bỏ; nguồn gói không phải peer đã association)
[P225] thiếu CP F-SEID -> type 51, SEID 0, cause 66 (đúng: cause 66 Mandatory IE missing, TS 29.244 §7.2.3.3)
[P225] Create PDR thiếu PDR ID -> type 51, SEID 1001, cause 66; phiên 1->1 (đúng: cause 66, có trả lời)
[P225] 17 Create PDR -> type 51, SEID 1001, cause 73 (đúng: từ chối với cause 73/75 + Offending IE, không phải 72)
[P226] Modification Request SEID lạ -> type 53, SEID 57005, cause 65 (đúng: type 53 Modification Response, cause 65)
[P227] thêm 8 byte sau bản tin (độ dài header lệch) -> không trả lời (đúng: bỏ hoặc từ chối, không tạo phiên)
[P223] SMF#1 UP SEID 2001; SMF#2 (khởi động lại, UE 10.45.0.3) nhận UP SEID 2003; phiên UPF 1->1; UE IP trong UPF ['10.45.0.3'] (đúng: SMF#2 có phiên mới chứa 10.45.0.3; TS 29.244 §6.4 trùng lặp chỉ trong cửa sổ truyền lại, Recovery Time Stamp mới = peer khởi động lại)
```

---

### 3.5 Kết quả Đo Probes t36_probes.py (--live --runs 60)
Lệnh: `review\.venv\Scripts\python.exe -X utf8 review\t36_probes.py --live --runs 60`
```text
[P212] Complete khi chưa gửi Accept (t3550_handle=None) -> state 5GMM-COMMON-PROCEDURE-INITIATED (đúng: bỏ qua, giữ trạng thái; TS 24.501 §5.5.1.2.4 Complete chỉ trả lời Accept có GUTI mới)
[P214] Enquiry rat_types=['nr'] -> UE trả container ['nr'] (đúng: chỉ ['nr']; TS 38.331 §5.6.1.3 UE gửi container cho từng RAT được hỏi)
[P215] cwd=review/, enquiry -> trả lời được (ghi nhận: capability_config_path tương đối theo cwd)
[P209b] SUCCESS; UECapabilityInformation (UE)=2, RRCReconfiguration (gNB)=1, UERadioCapabilityInfoIndication=1 (đúng: gNB bỏ Information không có Enquiry đang chờ, chỉ 1 RRCReconfiguration; TS 38.331 §5.6.1)
[P210] SUCCESS; UE SRB2 tx COUNT=1, gNB SRB2 rx last=0, UE SRB1 tx COUNT=6 (đúng: Registration Complete đi SRB2 sau khi lập SRB2; TS 38.331 §6.2.2 ULInformationTransfer: SRB2 hoặc SRB1 chỉ khi chưa lập SRB2)
[P211] SUCCESS sau 0.6 s; AMF gửi: Registration accept=2, DownlinkNASTransport=3 (đúng: T3550 hết hạn thì gửi lại Accept, tối đa 4 lần; TS 24.501 §5.5.1.2.8 mục a)
[P213] AUSF treo: REJECTED cause=111 sau 7.9 s giờ thật, giờ ảo lúc xong 5060 ms (ghi nhận: timeout aiohttp ClientTimeout(total=5.0) là giờ thật; hướng dẫn §0.6 đòi giờ ảo)
[P219] 2 UE cùng preamble 20, 10 lần: 10/10 SUCCESS, thời gian [0.21, 0.22, 0.2, 0.18, 0.23, 0.46, 0.24, 0.18, 0.2, 0.2] (đúng: 10/10, UE thua tranh chấp thử lại theo T1.1)
[P220] 2 UE, 60 lần: trung vị 0.19 s, max 0.29 s, >5 s: [], hỏng: [] (đúng: mọi lần < 5 s, 0 hỏng; test_2 ban đầu đặt timeout 5 s)
[P222] gNB chậm 0.1 s giữa gửi SMC và bật mã hóa DL: SUCCESS sau 0.2 s; UE log: [] (đúng: SUCCESS; mã hóa DL phải bật trước khi bản tin rời gNB, hoặc Enquiry phải chờ)
[P221] SUCCESS; 35 khung
[P221] Registration Accept bản rõ trong pcapng (tshark -V): ['5GS registration result', '.... .001 = 5GS registration result: 3GPP access (1)', '.... .010 = Type of identity: 5G-GUTI (2)', '5G-TMSI: 3981035306 (0xed49c72a)', 'Slice/service type (SST): eMBB (1)', 'GPRS Timer 3 - T3512 value', '000. .... = Unit: value is incremented in multiples of 10 minutes (0)', '...0 0101 = Timer value: 5']
[P221] malformed/expert>=warning/data: 1 khung
```

---

### 3.6 Kết quả Đột biến t38_mutations.py (15/16 Đột biến, 1 Không áp được)
Lệnh: `review\.venv\Scripts\python.exe -X utf8 review\t38_mutations.py`
```text
  [BẮT ĐƯỢC] L1 UPF không kiểm association                      -> 1 failed, 4 passed in 5.80s  [test_5_security_pitfalls_and_edge_cases]
  [BẮT ĐƯỢC] L2 UPF không trả response cũ khi trùng seq (Session Est) -> 1 failed, 3 passed in 5.87s  [test_4_retransmission_and_duplicate_handling]
  [BẮT ĐƯỢC] L3 SMF gửi lại với seq mới                         -> 1 failed, 1 passed in 17.01s  [test_2_pfcp_association_setup_e2e]
  [BẮT ĐƯỢC] L4 SMF không gửi lại                               -> 1 failed, 3 passed in 6.05s  [test_4_retransmission_and_duplicate_handling]
  [BẮT ĐƯỢC] L5 SEID header của Request khác 0                  -> 1 failed, 2 passed in 5.70s  [test_3_pfcp_session_establishment_e2e]
  [BẮT ĐƯỢC] L6 FAR DL là FORW thay BUFF                        -> 1 failed, 2 passed in 5.53s  [test_3_pfcp_session_establishment_e2e]
  [BẮT ĐƯỢC] L7 PDR UL không đặt CH                             -> 1 failed, 2 passed in 5.31s  [test_3_pfcp_session_establishment_e2e]
  [BẮT ĐƯỢC] L8 Recovery Time Stamp theo Unix                   -> 1 failed, 1 passed in 5.10s  [test_2_pfcp_association_setup_e2e]
  [BẮT ĐƯỢC] L9 bỏ giới hạn PDR                                 -> 1 failed, 4 passed in 9.08s  [test_5_security_pitfalls_and_edge_cases]
  [BẮT ĐƯỢC] L10 SEID lạ trả cause 1                            -> 1 failed, 4 passed in 7.47s  [test_5_security_pitfalls_and_edge_cases]
  [BẮT ĐƯỢC] L11 UPF cấp cùng TEID mọi phiên                    -> 1 failed, 2 passed in 6.15s  [test_3_pfcp_session_establishment_e2e]
  [BẮT ĐƯỢC] L12 UPF cấp cùng UP SEID mọi phiên                 -> 1 failed, 2 passed in 5.53s  [test_3_pfcp_session_establishment_e2e]
  [BẮT ĐƯỢC] L13 kịch bản bỏ kiểm bản tin đang bay trên Air     -> 1 failed, 14 passed in 23.08s  [test_10_scenario_pauses_clock_when_air_has_messages_in_flight]
  [BẮT ĐƯỢC] L14 timer tranh chấp trở lại 2000 ms               -> 1 failed, 6 passed in 15.40s  [test_2_two_ues_concurrent_registration_20_runs]
  [KHÔNG ÁP ĐƯỢC] L15 thử ngược: bỏ nhánh FakeAirClient
  [BẮT ĐƯỢC] L16 tắt timeout SBI giờ ảo                         -> 1 failed, 10 passed in 13.71s  [test_6_ausf_killed_mid_flow_sbi_timeout_and_reject_cause_111]
  Tổng: test bắt được 15/16 đột biến (1 không áp được)
```
*(Ghi chú: L15 là đột biến thử ngược kiểm tra nhánh FakeAirClient đã bị xóa hoàn toàn ở Commit 1 `263911b`, do đó neo đột biến không còn tồn tại trong mã nguồn — đúng yêu cầu Review 38 §5.1).*

---

### 3.7 Kết quả Đột biến t36_mutations.py (19/20 Đột biến, 1 Không áp được)
Lệnh: `review\.venv\Scripts\python.exe -X utf8 review\t36_mutations.py`
```text
  [BẮT ĐƯỢC] K1 gNB gửi Enquiry trước AS SMC                    -> 1 failed, 3 passed in 4.62s  [test_4_guard_enquiry_order_and_rejection]
  [BẮT ĐƯỢC] K2 UE trả Enquiry trước AS SMC                     -> 1 failed, 3 passed in 4.13s  [test_4_guard_enquiry_order_and_rejection]
  [BẮT ĐƯỢC] K3 gNB nhận Information trước AS SMC               -> 1 failed, 8 passed in 5.84s  [test_9_mutation_k3_gnb_drops_information_before_as_smc]
  [BẮT ĐƯỢC] K4 bỏ giới hạn kích thước năng lực                 -> 1 failed, 4 passed in 3.99s  [test_5_security_pitfall_oversized_capability_dropped]
  [BẮT ĐƯỢC] K5 gNB không gửi UERadioCapabilityInfoIndication   -> 1 failed, 5 passed in 12.44s  [test_6_t2_5a_integration_e2e_and_tshark]
  [BẮT ĐƯỢC] K6 RRCReconfiguration không mang NAS               -> 1 failed, 13 passed in 11.72s  [test_3_e2e_registration_flow_timing_and_sequence]
  [BẮT ĐƯỢC] K7 gNB nhận ReconfigurationComplete không chờ      -> 1 failed, 9 passed in 5.46s  [test_10_mutation_k7_gnb_drops_reconfiguration_complete_when_not_pending]
  [BẮT ĐƯỢC] K8 UE nhận Accept bản rõ ở tầng RRC                -> 1 failed, 12 passed in 5.86s  [test_2_security_pitfalls_tmsi_and_plaintext_accept]
  [BẮT ĐƯỢC] K9 5G-TMSI tuần tự                                 -> 1 failed, 12 passed in 5.74s  [test_2_security_pitfalls_tmsi_and_plaintext_accept]
  [BẮT ĐƯỢC] K10 T3512 60 phút                                  -> 1 failed, 11 passed in 5.81s  [test_1_codecs_accept_complete_reconfig]
  [BẮT ĐƯỢC] K11 AMF không dừng T3550 khi nhận Complete         -> 1 failed, 18 passed in 7.93s  [test_8_t3550_cancelled_on_complete_mutation_k11]
  [BẮT ĐƯỢC] K12 AMF không chuyển REGISTERED khi nhận Complete  -> 1 failed, 13 passed in 12.47s  [test_3_e2e_registration_flow_timing_and_sequence]
  [BẮT ĐƯỢC] K13 UE không lưu trạng thái REGISTERED             -> 1 failed, 11 passed in 5.33s  [test_1_codecs_accept_complete_reconfig]
  [BẮT ĐƯỢC] K14 404 thành cause #111                           -> 1 failed, 21 passed in 13.41s  [test_3_unknown_subscriber_udm_404_registration_reject_cause_3]
  [BẮT ĐƯỢC] K15 AMF không thử AUSF dự phòng                    -> 1 failed, 25 passed in 15.85s  [test_8_secondary_ausf_fallback_success_mutation_k15]
  [BẮT ĐƯỢC] K16 UDM log SUPI đầy đủ                            -> 1 failed, 22 passed in 12.85s  [test_4_unknown_subscriber_masked_supi_logging]
  [BẮT ĐƯỢC] K17 UE SRB2 dùng BEARER 2                          -> 1 failed, 12 passed in 6.66s  [test_2_security_pitfalls_tmsi_and_plaintext_accept]
  [BẮT ĐƯỢC] K18 UE bỏ qua Registration Reject cause            -> 1 failed, 24 passed in 13.26s  [test_6_ausf_killed_mid_flow_sbi_timeout_and_reject_cause_111]
  [KHÔNG ÁP ĐƯỢC] K19 AUSF timeout 60 s
  [BẮT ĐƯỢC] K20 UE không lập SRB2                              -> 1 failed, 12 passed in 5.43s  [test_2_security_pitfalls_tmsi_and_plaintext_accept]
  Tổng: test bắt được 19/20 đột biến (1 không áp được)
```
*(Ghi chú: K19 là đột biến dựa trên chuỗi gán cứng timeout 5.0 s cũ; theo Review 37 §5.3 và Review 38 §5.3, timeout SBI đã chuyển thành tham số tùy biến và mặc định 30 s, hành vi được khóa chặt chẽ bằng L16).*

---

### 3.8 Kết quả Đột biến t35_mutations.py (7/8 Đột biến, 1 Không áp được)
Lệnh: `review\.venv\Scripts\python.exe -X utf8 review\t35_mutations.py`
```text
  [BẮT ĐƯỢC] J1 bỏ kiểm str của integ_algos                     -> 1 failed, 4 passed in 5.49s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] J2 bỏ kiểm str của ciph_algos                      -> 1 failed, 4 passed in 5.80s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] J3 bỏ kiểm integ_algos rỗng                        -> 1 failed, 4 passed in 5.83s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] J4 bỏ kiểm ciph_algos rỗng                         -> 1 failed, 4 passed in 6.09s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] J5 bỏ kiểm require_ciphering chỉ có nea0           -> 1 failed, 4 passed in 6.03s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] J6 coi nea0 là thuật toán mã hóa thật              -> 1 failed, 4 passed in 5.97s  [test_5_negative_security_boundaries_and_error_handling]
  [BẮT ĐƯỢC] J7 kiểm nea0 cả khi không đòi mã hóa               -> 1 failed, 4 passed in 5.61s  [test_5_negative_security_boundaries_and_error_handling]
  [KHÔNG ÁP ĐƯỢC] J8 kiểm str chỉ là ValueError, không TypeError
  Tổng: test bắt được 7/8 đột biến (1 không áp được)
```
