# Hồ sơ nghiệm thu Review 25

Ngày thực hiện: 2026-11-08.
Dự án: Emu5G — Bộ giả lập báo hiệu 5G SA (và so sánh 4G LTE).
Nhánh: `main`.
Người thực hiện: Antigravity (Gemini 3.8 Flash).

Toàn bộ số liệu dưới đây do chính lần chạy này in ra, dán nguyên văn, không chép từ hồ sơ trước.

---

## 1. Danh sách Commit theo đúng thứ tự quy định tại Review 25 §5

| STT | Mã commit | Tiêu đề commit | Nội dung chính |
|---|---|---|---|
| 1 | `fe1e7fc` | `fix(rrc): UE chi nhan DL-DCCH theo msg_type` | §4.1: `UeRrcConnController.handle_incoming_message` (`emu5g/ue/rrc_conn.py:264`) chỉ coi là DL-DCCH khi `msg_type in ("DL_DCCH", "DL_DCCH_MESSAGE")`, bỏ điều kiện `or msg.get("channel") == "nr-rrc.dl.dcch"`. Grep `"channel"` trong `emu5g/` xác nhận không còn chỗ nào phân loại bản tin vào theo `channel` (chỉ có `handle_broadcast_message` trong `UeIdleController` phân biệt MIB và SIB1 theo chuẩn 3GPP). Thêm test chặn UNICAST mang channel `nr-rrc.dl.dcch` trong `test_29`, `test_36` và `test_39_air_ue_ignores_unicast_with_dl_dcch_channel` trong `tests/test_t1_1_rach_rrc_setup.py`: UE gửi UNICAST mang channel `nr-rrc.dl.dcch` qua `AirProcess` thật tới UE khác thì `UeNas` của UE đích không nhận; DL-DCCH thật từ gNB vẫn nhận (P171). |
| 2 | `a639957` | `test: e14 do toc do, khong do tong` | §4.2: `tests/test_t0_2a_simclock.py:test_e14_ticker_deadline_compensation_rate` đo tốc độ thay vì đo tổng: lấy `(t_real_0, t_sim_0)` sau khi ticker chạy ổn định (0.2 s), lấy `(t_real_1, t_sim_1)` sau 1.5 s, so tỉ lệ của hiệu hai lần đọc `dt_sim / dt_real`. Giữ nguyên ngưỡng `0.98`. Bọc trong khối `try/finally` gọi `server.stop()`. Chạy riêng 20 lần liên tiếp đạt 20/20 xanh; chạy `review\t02b_mutations_new.py E14` xác nhận E14 vẫn bị bắt. |
| 3 | *HEAD* | `docs: ho so nghiem thu Review 25` | §5: hồ sơ nghiệm thu này. |

Ghi chú về lịch sử: Các commit đều là commit mới tạo, không amend, không rebase, không force push. Lịch sử khớp 100% với hồ sơ.

---

## 2. Bảng Giả định, Mâu thuẫn và Giải trình Kỹ thuật

| Chủ đề / Module | Yêu cầu Review 25 | Triển khai và Giải pháp Kỹ thuật trong Emu5G | Vị trí Mã nguồn Liên quan |
|---|---|---|---|
| **Tuân thủ Git & Liêm chính** | Không sửa, không `git add` `REVIEW_LOG.md`, `review/`, `SPEC*`, `PLAN*`, `TASKS*`, `COVERAGE*`. Không push. Không `stash`, `reset --hard`, `checkout -- .`, `clean`. Không viết mã chỉ để probe in "đúng". | Mỗi commit chỉ `git add` đích danh file mình sửa. `git diff c407eba HEAD --stat -- REVIEW_LOG.md review/ SPEC.md PLAN.md TASKS.md COVERAGE.md` rỗng. Không có mã nào viết riêng để lừa probe; kết quả probe in ra tự nhiên từ luồng thực tế. | [`REVIEW_LOG.md`](file:///d:/InternViettel/Emu5G/REVIEW_LOG.md)<br>§4.11 hồ sơ này |
| **DL-DCCH giả qua UNICAST (§4.1)** | `emu5g/ue/rrc_conn.py:264` chỉ coi là DL-DCCH khi `msg_type in ("DL_DCCH", "DL_DCCH_MESSAGE")`; bỏ điều kiện `channel == "nr-rrc.dl.dcch"`. Grep `"channel"` trong `emu5g/`. Test qua `AirProcess` thật: UE gửi UNICAST mang channel `nr-rrc.dl.dcch` tới UE khác -> `UeNas` không nhận; DL-DCCH thật từ gNB vẫn nhận (P171). | Sửa `emu5g/ue/rrc_conn.py:264`: chỉ kiểm `msg_type in ("DL_DCCH", "DL_DCCH_MESSAGE")`. Kết quả grep `"channel"` trong `emu5g/`: duy nhất `UeIdleController.handle_broadcast_message` dùng trường `channel` để phân biệt MIB (`nr-rrc.bcch.bch`) và SIB1 (`nr-rrc.bcch.dl.sch`), đúng chuẩn 3GPP và các test T0.6/T0.7. Cập nhật `test_29`, `test_36` và thêm `test_39_air_ue_ignores_unicast_with_dl_dcch_channel` trong `tests/test_t1_1_rach_rrc_setup.py`. P171 ra `[]`. | [`emu5g/ue/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py)<br>[`tests/test_t1_1_rach_rrc_setup.py`](file:///d:/InternViettel/Emu5G/tests/test_t1_1_rach_rrc_setup.py) |
| **`test_e14` đo giờ thật, đo tốc độ sau khi ticker ổn định (§4.2)** | Đo tốc độ, không đo tổng: lấy `(t_real, t_sim)` sau khi ticker chạy ổn (sau 0.2 s), rồi lấy lại sau 1.5 s, so tỉ lệ của hiệu hai lần đo. Giữ ngưỡng 0.98. Chạy riêng 20 lần xanh; `review\t02b_mutations_new.py E14` vẫn bị bắt. | Sửa `tests/test_t0_2a_simclock.py:test_e14_ticker_deadline_compensation_rate`: ngủ 0.2 s sau `server.start()` rồi ghi nhận `(t_real_0, t_sim_0)`, sau 1.5 s ghi nhận `(t_real_1, t_sim_1)`. Tính `dt_real = t_real_1 - t_real_0`, `dt_sim = (t_sim_1 - t_sim_0) / 1000.0`. Tỉ lệ `ratio = dt_sim / dt_real >= 0.98`. Bọc trong `try/finally: server.stop()`. Chạy riêng 20 lần: 20/20 passed. Đột biến E14 (ticker sleep cố định không bù trễ) vẫn bị bắt. | [`tests/test_t0_2a_simclock.py`](file:///d:/InternViettel/Emu5G/tests/test_t0_2a_simclock.py) |
| **Trạng thái đột biến A1–A16 của Review 25** | `review/t25_mutations.py` chạy trên bản sao. | Kết quả chạy thực tế: test bắt được 15/16 đột biến (A2 lọt vì là đột biến tương đương do `air.py` đã tự kiểm `state != "WAIT_MSG4"` trong khóa, khớp Review 25 §3). | [`review/t25_mutations.py`](file:///d:/InternViettel/Emu5G/review/t25_mutations.py)<br>§4.4 hồ sơ này |

---

## 3. Kiểm kê các Nhánh Đặc biệt

1. **`emu5g/ue/rrc_conn.py` — `UeRrcConnController.handle_incoming_message`:**
   - Chỉ coi là DL-DCCH khi `msg_type in ("DL_DCCH", "DL_DCCH_MESSAGE")`. Bản tin `UNICAST` mang `channel: "nr-rrc.dl.dcch"` không được coi là DL-DCCH và không chuyển tới NAS.
2. **`tests/test_t0_2a_simclock.py` — `test_e14_ticker_deadline_compensation_rate`:**
   - Đo bù trễ hạn chót qua tốc độ vi sai sau khi luồng ticker đã ổn định (sau 0.2 s). Ngưỡng giữ nguyên `0.98`. Dọn dẹp tiến trình/luồng bằng `finally: server.stop()`.
3. **`tests/test_t1_1_rach_rrc_setup.py`:**
   - `test_29`: bổ sung ca kiểm tra UE khác gửi `UNICAST` mang `channel: "nr-rrc.dl.dcch"` không tới `UeNas` của UE đích.
   - `test_36`: bổ sung kiểm tra mức unit đối với bản tin `UNICAST` mang `channel: "nr-rrc.dl.dcch"`.
   - `test_39`: test chuyên biệt qua `AirProcess` thật cho ca P171.
4. **Tuyệt đối không có mã viết riêng cho probe:** Mọi xử lý đều tuân thủ kiến trúc phân tầng 3GPP; không can thiệp logic chỉ để probe in chữ mong muốn.

---

## 4. Kết quả Đo kiểm NGUYÊN VĂN (Verbatim Output)

Mọi lệnh chạy tuần tự, không song song; môi trường `$env:PYTHONIOENCODING='utf-8'`; trình thông dịch `review\.venv\Scripts\python.exe`.

### 4.1 Ba (03) lần chạy `pytest tests` đầy đủ (gồm test `slow`)

#### Lần 1:
```
> review\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider --durations=5
........................................................................ [ 23%]
........................................................................ [ 47%]
........................................................................ [ 71%]
........................................................................ [ 95%]
...............                                                          [100%]
============================= slowest 5 durations =============================
14.47s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
5.13s call     tests/test_t0_3a_collector_pcap.py::test_4_pcapng_six_tshark_conditions_and_coverage
3.09s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
1.94s call     tests/test_t2_1_ngap_setup_init.py::test_6_r20_p124_to_p128_validation
1.82s call     tests/test_t0_2c_pdcp.py::test_pdcp_1000_roundtrips_srb1_srb2_drb
303 passed in 73.15s (0:01:13)
```

#### Lần 2:
```
> review\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider --durations=5
........................................................................ [ 23%]
........................................................................ [ 47%]
........................................................................ [ 71%]
........................................................................ [ 95%]
...............                                                          [100%]
============================= slowest 5 durations =============================
14.16s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.07s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
1.98s call     tests/test_t2_1_ngap_setup_init.py::test_6_r20_p124_to_p128_validation
1.92s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
1.71s call     tests/test_t0_2a_simclock.py::test_e14_ticker_deadline_compensation_rate
303 passed in 68.75s (0:01:08)
```

#### Lần 3:
```
> review\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider --durations=5
........................................................................ [ 23%]
........................................................................ [ 47%]
........................................................................ [ 71%]
........................................................................ [ 95%]
...............                                                          [100%]
============================= slowest 5 durations =============================
14.17s call     tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume
3.07s call     tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s
2.34s call     tests/test_t0_7_r_criterion.py::test_8_spatial_movement_reselection_using_measure
1.85s call     tests/test_t2_1_ngap_setup_init.py::test_6_r20_p124_to_p128_validation
1.71s call     tests/test_t0_2a_simclock.py::test_e14_ticker_deadline_compensation_rate
303 passed in 73.10s (0:01:13)
```

---

### 4.2 Ba (03) lần chạy `pytest tests -m "not slow"`

#### Lần 1:
```
> review\.venv\Scripts\python.exe -m pytest tests -m "not slow" -q -p no:cacheprovider -W error::RuntimeWarning
........................................................................ [ 24%]
........................................................................ [ 48%]
........................................................................ [ 72%]
........................................................................ [ 96%]
............                                                             [100%]
300 passed, 3 deselected in 56.39s
```

#### Lần 2:
```
> review\.venv\Scripts\python.exe -m pytest tests -m "not slow" -q -p no:cacheprovider -W error::RuntimeWarning
........................................................................ [ 24%]
........................................................................ [ 48%]
........................................................................ [ 72%]
........................................................................ [ 96%]
............                                                             [100%]
300 passed, 3 deselected in 60.71s (0:01:00)
```

#### Lần 3:
```
> review\.venv\Scripts\python.exe -m pytest tests -m "not slow" -q -p no:cacheprovider -W error::RuntimeWarning
........................................................................ [ 24%]
........................................................................ [ 48%]
........................................................................ [ 72%]
........................................................................ [ 96%]
............                                                             [100%]
300 passed, 3 deselected in 51.08s
```

---

### 4.3 Probes Review 25 và các probe trước

#### `review\t25_probes.py` (P171–P173)

```
> review\.venv\Scripts\python.exe review\t25_probes.py
[mạng] (state, C-RNTI) ue_1=('RRC_CONNECTED', 10), ue_2=('RRC_CONNECTED', 11)
[P171] ue_2 gửi UNICAST (target ue_1, channel nr-rrc.dl.dcch, C-RNTI 10) -> NAS tới UeNas của ue_1: [] (đúng: []; Review 24 §4.2 chỉ cho DL-DCCH từ gNB/eNB; UE chỉ coi msg_type DL-DCCH là DL-DCCH, hoặc Air không chuyển UNICAST mang kênh RRC)
[P172] UL-DCCH giả từ ue_2 cho C-RNTI 10 + UL-DCCH thật của ue_1 -> gNB chuyển lên AMF: [('UplinkNAS', 10, b'~\x00THAT_UE1')] (đúng: chỉ ('UplinkNAS', 10, b'~\x00THAT_UE1'))
[P173] gNB không air_client: send_dl_information_transfer -> raise ConnectionError; PDCP tx_sn trước 0, sau 0 (đúng: raise, SN không đổi)
```

#### `review\t24_probes.py` (P165–P169)

```
> review\.venv\Scripts\python.exe review\t24_probes.py
[mạng] (state, C-RNTI) ue_1=('RRC_CONNECTED', 10), ue_2=('RRC_CONNECTED', 11); NAS gNB đã chuyển lên AMF: [('InitialUE', 10), ('InitialUE', 11)]
[P165] UE ue_2 gửi DL_DCCH_MESSAGE (ue_id=ue_1, C-RNTI 10) qua Air -> NAS tới UeNas của ue_1: []; gNB pci 2 gửi DL-DCCH ghi pci=1 cho ue_1 -> [] (đúng: [] và []; AirProcess chỉ nhận DL-DCCH từ gnb/enb và lấy pci theo thực thể gửi, như RAR/Msg4/BROADCAST đã làm)
[P166] UE ue_2 gửi UL_DCCH_MESSAGE với C-RNTI 10 của ue_1 -> gNB chuyển lên AMF: [] (đúng: []; AirProcess ghi ue_id = thực thể gửi như với Msg3, gNB so ue_id đó với ngữ cảnh của C-RNTI)
[P167] GnbRrcConnController không air_client: send_dl_information_transfer -> raise ConnectionError (đúng: raise như phía UE; Review 23 §4.2 chỉ yêu cầu phía UE, đây là mục mới)
[P168] UeRrcConnController(..., send_callback=...) -> TypeError (UeRrcConnController.__init__() got an unexpected keyword argument 'send_callback') (đúng: TypeError; nhận rồi bỏ lặng lẽ làm người gọi tưởng bản tin đi qua callback)
[P169] test_t1_1 có test_7a: False; test_7b: False; test_7 cũ: True (hồ sơ §2 khai 'tách thành 2 test riêng biệt test_7a_... và test_7b_...')
```

#### `review\t24_probe_loop.py` (P170)

```
> review\.venv\Scripts\python.exe review\t24_probe_loop.py
[P170] RAR rồi RAR lần hai (UE đã WAIT_MSG4, vd RAR cho lần thử lại của UE khác) [rrc]: ['RAR_MSG2->ok(WAIT_MSG4/WAIT_MSG4)', 'RAR_MSG2->ok(WAIT_MSG4/WAIT_MSG4)']
[P170] Msg4 tới khi MAC còn WAIT_RAR [rrc]: ['MSG4_RRC_SETUP->ok(WAIT_RAR/WAIT_RAR)']
[P170] RAR rồi RAR lần hai (UE đã WAIT_MSG4, vd RAR cho lần thử lại của UE khác) [mac]: ['RAR_MSG2->ok(WAIT_MSG4/WAIT_MSG4)', 'RAR_MSG2->ok(WAIT_MSG4/WAIT_MSG4)']
[P170] Msg4 tới khi MAC còn WAIT_RAR [mac]: ['MSG4_RRC_SETUP->ok(WAIT_RAR/WAIT_RAR)']
[P170] (đúng: không RecursionError; bản tin RACH tới sai state thì MAC bỏ và ghi log, không đẩy lên RRC để RRC đẩy ngược lại. Trên Air thật, AirClient gọi MAC trước, nên nhánh [mac] là đường test_6 gặp)
```

#### `review\t23_probes.py` (P159–P164)

```
> review\.venv\Scripts\python.exe review\t23_probes.py
[P159] chưa UE nào làm RACH (không ai có C-RNTI); gNB gửi DL-DCCH không ue_id cho C-RNTI 21, 12, 31 -> UE tên ue_1/ue_2 nhận: {'ue_1': [], 'ue_2': []}; UE tên alpha/beta nhận: {'alpha': [], 'beta': []} (đúng: không UE nào nhận, ở cả hai bộ tên; định tuyến không được phụ thuộc tên thực thể)
[P160] hai UE ['ue_1', 'ue_2'] tranh chấp rồi cùng RRC_CONNECTED; chủ C-RNTI={10: 'ue_1', 13: 'ue_2'}; AirProcess._crnti_to_ue=không có bảng; DL-DCCH không ue_id cho từng C-RNTI -> socket nhận: {'ue_1': [], 'ue_2': []} (đúng: mỗi C-RNTI chỉ tới socket của chủ nó)
[P160] hai UE ['alpha', 'beta'] tranh chấp rồi cùng RRC_CONNECTED; chủ C-RNTI={17: 'alpha', 10: 'beta'}; AirProcess._crnti_to_ue=không có bảng; DL-DCCH không ue_id cho từng C-RNTI -> socket nhận: {'alpha': [], 'beta': []} (đúng: mỗi C-RNTI chỉ tới socket của chủ nó)
[P161] GnbRrcConnController: lớp có handle_msg1=False; đối tượng có handle_msg1=False; _handle_air_message gọi thuộc tính handle_msg1 của đối tượng: 0 lần (đúng: không còn handle_msg1 ở cả lớp lẫn đối tượng; Review 22 §4.2 Cách code 1 'hàm riêng, không công khai handle_msg1'; hồ sơ §1 khai 'xóa')
[P162] qua UeIdleController.start_rrc_setup rồi đổi UeRachController thành (77, 3) -> UeRrcConnController đọc (không có, không có); UeRrcConnController tạo trực tiếp có ra_response_window_ms: False (đúng: không có bản chép; Review 22 §4.1 Cách code 2 'Ai cần tham số RACH thì đọc ue.rach_controller.<tên>')
[P163] tạo UeRrcConnController không air_client, không có gì nghe 38400 -> (state, có socket, nối tới) = raise ValueError; có tiến trình lạ nghe 127.0.0.1:38400 -> raise ValueError; AirClient.send khi chưa connect -> raise ConnectionError (đúng: raise ở cả hai; Review 22 §4.2 Cách code 2, 3 'Chưa connect thì raise', 'raise nếu None hoặc sock is None. Bỏ khối tự tạo AirClient')
[P164] sau RAR (RRC, MAC)=('WAIT_MSG4', 'WAIT_MSG4'); MAC reset -> ('WAIT_MSG4', 'IDLE'); RRC nhận Msg4 -> MAC state=IDLE (đúng: MAC giữ IDLE; tầng RRC không đặt state của UeRachController)
```

#### `review\t22_probes.py` (P151–P158)

```
> review\.venv\Scripts\python.exe review\t22_probes.py
[P151] không có AirProcess: start_rrc_setup(send_callback=tx) -> raise TypeError; bản tin qua send_callback: [] (đúng: raise, không bản tin nào đi; Review 21 §4.2 Cách code 1 'nhận air_client đã connect', Cách code 4 'bỏ send_callback trong AirClient.send')
[P152] AirClient.sock=None, có send_callback -> send() giao cho callback: 0 bản tin (đúng: 0; Air là đường duy nhất)
[P153] emu5g/ue/rrc_conn.py nối hai hằng chuỗi: []; GnbRrcConnController.handle_msg1 còn: False (đúng: [] và False; Review 21 §4.2 Cách code 2, 5)
[P154] t0=0: hai UE preamble 23 slot cùng lúc qua AirProcess; sau Msg2 (state, TC-RNTI)=[('RRC_CONNECTED', 10), ('BACKOFF', 10)]; số Msg1 gNB nhận=4; cuối (state, C-RNTI, thua tranh chấp, số lần phát lại)=[('RRC_CONNECTED', 10, False, 0), ('RRC_CONNECTED', 12, True, 2)] (đúng: cùng TC-RNTI sau Msg2; một UE thắng, UE kia thua, backoff theo BI rồi cả hai RRC_CONNECTED; Review 21 §4.2 Cách test)
[P154] t0=500: hai UE preamble 23 slot cùng lúc qua AirProcess; sau Msg2 (state, TC-RNTI)=[('WAIT_MSG4', 10), ('WAIT_MSG4', 10)]; số Msg1 gNB nhận=4; cuối (state, C-RNTI, thua tranh chấp, số lần phát lại)=[('RRC_CONNECTED', 10, False, 0), ('RRC_CONNECTED', 12, True, 2)] (đúng: cùng TC-RNTI sau Msg2; một UE thắng, UE kia thua, backoff theo BI rồi cả hai RRC_CONNECTED; Review 21 §4.2 Cách test)
[P155] AMF thật, UE im lặng 40 s giờ ảo: (t_ms, loại 5GMM) gNB nhận=[(0, '0x56'), (6000, '0x56'), (12000, '0x56'), (18000, '0x56'), (24000, '0x56')]; ngữ cảnh (state, t3560_count)=('5GMM-DEREGISTERED', 5); cảnh báo never awaited=[] (đúng: 0x56 năm lần ở ~0, 6000, 12000, 18000, 24000, rồi bỏ thủ tục; TS 24.501 §5.4.1.3.7 c; Review 21 §4.3 Cách test)
[P156] UeNas.send_ul_nas là coroutine, gọi từ luồng khác (luồng nhận Air) khi loop đang chạy -> số lần coroutine chạy: 1; cảnh báo: [] (đúng: 1, không cảnh báo; UeNas không giữ _loop nên rơi vào nhánh nuốt lỗi)
[P157] gNB gửi DL-DCCH (C-RNTI 11) không ghi ue_id -> UE nhận: {1: [], 2: []} (đúng: {1: [], 2: []} vì chưa UE nào làm RACH nên không ai có C-RNTI 11; không phát cho mọi UE; Review 23 sửa câu này, bản cũ ghi 'chỉ UE có C-RNTI 11' dễ hiểu lầm)
[P158] một UE qua AirProcess, Msg1 ở t=0: state sau 1.5 s thật = RRC_CONNECTED; (slot của Msg1 gNB nhận, slot trong RAR gNB gửi) = [(0, 0)] (đúng: RRC_CONNECTED ở mọi t; AirProcess khớp RAR theo (pci, slot, rapid), RAR của gNB phải mang slot của Msg1)
[P158] một UE qua AirProcess, Msg1 ở t=500: state sau 1.5 s thật = RRC_CONNECTED; (slot của Msg1 gNB nhận, slot trong RAR gNB gửi) = [(500, 500)] (đúng: RRC_CONNECTED ở mọi t; AirProcess khớp RAR theo (pci, slot, rapid), RAR của gNB phải mang slot của Msg1)
```

#### `review\t21_probes.py` (P146–P150)

```
> review\.venv\Scripts\python.exe review\t21_probes.py
[P146] start_rrc_setup -> RRC_CONNECTED; lần gọi UeRachController/AirClient: {'start_rach': 1, '_transmit_msg1': 1, '_cancel_rar_window_timer': 2, '_handle_incoming_message': 2}; AirClient.sock=<object object at 0x000002EE1F5E0AE0>; bản tin qua send_callback: ['PRACH_MSG1', 'MSG3_RRC_SETUP_REQ', 'MSG4_RRC_SETUP', 'UL_DCCH_MESSAGE']; state của UeRachController=CONNECTED (đúng: RAR, Msg4 do UeRachController._handle_incoming_message xử lý qua AirClient đã connect tới AirProcess; UeRrcConnController không tự xử lý RAR_MSG2/MSG3, không gọi hàm riêng _transmit_msg1/_cancel_rar_window_timer của controller)
[P147] trong UeRrcConnController: [('msg_type == "RAR_MSG2"', 0), ('"MSG3_RRC_SETUP_REQ"', 0), ('def _start_backoff_retry', 0), ('def _on_rar_window_expired', 0), ('self.preamble_trans_max', 0), ('rach_controller._transmit_msg1', 0), ('rach_controller._cancel_rar_window_timer', 0), ('ra_response_window_ms', 0)] (đúng: 0 cho mọi mục; Review 20 §4.2 Cách code 1 'Xóa khối Msg1/RAR/Msg3/Msg4 ... _start_backoff_retry, _on_backoff_expired')
[P148] UeRrcConnController.ra_response_window_ms=không có, preamble_trans_max=không có; UeRachController (T0.2b) ra_response_window=10, preamble_trans_max=10 (đúng: một bộ tham số duy nhất, của UeRachController)
[P149] run_id mặc định (AMF lần 1, AMF lần 2, gNB, AmfAuth): ('82604c9c-ba9b-4540-8cae-99e729a1549e', '5b5ced5d-0452-4304-9656-740109af3a67', '4d7be9d6-3304-4797-8fdc-f2e1f27e4487', '49e90d06-690b-4c68-bd3d-62c5894a9558') (đúng: UUID mới cho mỗi lần chạy, PLAN §5; không gõ cứng)
[P150] AMF thật: Authentication Request đầu=1; sau 13 s giờ ảo (tick từ luồng khác như SimClock client), gNB nhận DL NAS (loại 5GMM): ['0x56', '0x56', '0x56'] (đúng: 0x56 ở t=0, 6000, 12000; TS 24.501 §5.4.1.3.7 b; P135 chỉ đúng với callback đồng bộ)
```

#### `review\t20_probes.py` (P117–P142)

```
> review\.venv\Scripts\python.exe review\t20_probes.py
[P117] UeIdleController.start_rrc_setup -> state=RRC_CONNECTED; số UeRachController tạo ra: 1; số AirClient tạo ra: 0; Msg1 do UeRrcConnController tự dựng dict 'PRACH_MSG1': False; số dòng rrc_conn.py dùng tên Air ngoài dòng import: 0 (đúng: luồng RRC đi qua UeRachController/AirClient của T0.2b, không có dict PRACH_MSG1 tự chế; Review 19 §5.1 mục 1)
[P118] Msg1 gửi ở t=0, không có RAR trong 5 s giờ ảo -> state=RA_PROBLEM, số Msg1 đã gửi=10 (đúng: hết ra-ResponseWindow thì phát lại Msg1, tới preambleTransMax thì RA_PROBLEM; TS 38.321 §5.1.4; UeRachController T0.2b đã có)
[P119] Msg4 mang CE của UE khác (thua tranh chấp) + RRCSetup thiếu SRB1 -> state ngay sau Msg4=BACKOFF; số Msg1 gửi lại trong 3 s=9 (đúng: MAC phân xử tranh chấp trước, thua thì backoff theo BI rồi gửi lại Msg1; PDU RRC của UE khác không được giao lên RRC; TS 38.321 §5.1.5)
[P120] RRCSetup tx=3 -> RRCSetupComplete tx=3, selectedPLMN=1, lần đầu (không GUTI) có registeredAMF: False, có ng-5G-S-TMSI: False; có GUTI -> registeredAMF={'plmn-Identity': {'mcc': [0, 0, 1], 'mnc': [0, 1]}, 'amf-Identifier': (65600, 24)}, ng-5G-S-TMSI-Value=('ng-5G-S-TMSI-Part2', (0, 9)) (đúng: tx=3, selectedPLMN=1, lần đầu không có cả hai trường; có GUTI thì có registeredAMF và ng-5G-S-TMSI-Value = ('ng-5G-S-TMSI-Part2', 9 bit) vì RRCSetup trả lời RRCSetupRequest; TS 38.331 §5.3.3.4)
[P121] Registration Request 7e004179000d0100f1100000000000000000102e04a0a00000 -> type=0x41, ngKSI=7, FOR=True, reg_type=1, SUCI={'scheme_id': 0, 'hnpkid': 0, 'routing_ind': '0000', 'msin': '0000000001'}, UE sec cap={'5G-EA0': True, '5G-EA1_128': False, '5G-EA2_128': True, '5G-IA0': True, '5G-IA1_128': False, '5G-IA2_128': True} (đúng: 0x41, ngKSI 7, FOR 1, initial, scheme 0, MSIN 0000000001, có 5G-EA0/128-5G-EA2/128-5G-IA2)
[P122] RRCSetupComplete ở t=0; sự kiện timer: [('T3510 started', 0), ('T3510 expired', 15000)]; fgmm_state=5GMM-REGISTERED-INITIATED (đúng: T3510 bắt đầu ở t=0, hết hạn ở t=15000)
[P123] gNB nhận UL-DCCH chỉ có raw_hex (bỏ qua PDCP SRB1, không MAC-I) -> None; hàng đợi NAS=0 (đúng: SRB1 chỉ nhận PDU PDCP; khi T2.4 bật integrity, đường tắt này cho RRC không bảo vệ đi qua; TS 38.323 §5.9)
[P124] gNB PLMN 999/99, TAC đúng -> NGSetup thành công: False (đúng: False, AMF trả NGSetupFailure cause misc unknown-PLMN-or-SNPN; TS 38.413 §8.7.1.4, hướng dẫn T2.1 mục 3)
[P125] TAC sai -> setup()=False; bản tin gNB gửi trong 3.5 s: ['NGSetupRequest', 'NGSetupRequest', 'NGSetupRequest'] (đúng: NGSetupFailure TimeToWait v1s -> gNB chờ 1 s rồi gửi lại NGSetupRequest; TS 38.413 §8.7.1.4)
[P126] 2 gNB, mỗi gNB 1 UE: RAN-UE-NGAP-ID 1, 1; AMF có 2 ngữ cảnh; ran_to_amf_map={(1, 1): 1, (2, 1): 2}; ngữ cảnh (amf_id, ran_id, gnb_id, supi, security_capabilities)=[(1, 1, 1, 'imsi-001010000000001', {'5G-EA0': True, '5G-EA1_128': False, '5G-EA2_128': True, '5G-IA0': True, '5G-IA1_128': False, '5G-IA2_128': True}), (2, 1, 2, 'imsi-001010000000002', {'5G-EA0': True, '5G-EA1_128': False, '5G-EA2_128': True, '5G-IA0': True, '5G-IA1_128': False, '5G-IA2_128': True})] (đúng: khóa ánh xạ gồm gNB thật; mỗi ngữ cảnh ghi đúng gnb_id 1 và 2; security_capabilities có 5G-EA0/EA2/IA2 như UE gửi)
[P127] UplinkNASTransport AMF-UE-NGAP-ID=1 đúng nhưng RAN-UE-NGAP-ID=999 lạ -> nas_ul_count trước [0, 0] sau [0, 0] (đúng: không nhận, ErrorIndication cause unknown-local-UE-NGAP-ID / inconsistent-remote-UE-NGAP-ID; hướng dẫn T2.1 Bẫy bảo mật)
[P128] trace N2 của gNB (name, ts_sim_ms, run_id, src, l4.src): [('NGSetupRequest', 0, '43d8ae00-12b6-47d0-9fa3-5ed3b5068e15', 'gNB#1', '127.0.0.2:59944'), ('InitialUEMessage', 0, '43d8ae00-12b6-47d0-9fa3-5ed3b5068e15', 'gNB#1', '127.0.0.2:59944'), ('UplinkNASTransport', 0, '43d8ae00-12b6-47d0-9fa3-5ed3b5068e15', 'gNB#1', '127.0.0.2:59944')] (đúng: ts_sim_ms theo giờ ảo, run_id của lần chạy, src dạng gNB#1; PLAN §5)
[P129] AMF nhận InitialUEMessage (Registration Request), UDM/AUSF đang chạy -> số DownlinkNASTransport UE nhận trong 0.8 s: 1 (đúng sau T2.2a: 1 Authentication Request; AmfN2Server không gọi AmfAuthController)
[P130] UDM (RAND Test Set 1, SNN 5G:mnc001.mcc001.3gppnetwork.org): AMF trong AUTN=8000, MAC-A khớp tính độc lập=True, xresStar khớp=True, kausf khớp=True, SQN=000000000002 (đúng: 8000, True, True, True; TS 33.501 Annex A.2, A.4)
[P131] AUSF POST -> 201, Location=/nausf-auth/v1/ue-authentications/4d85c6c6-ddfd-4a99-918a-abfbe59eae4a; hxresStar khớp=True; PUT -> AUTHENTICATION_SUCCESS, kseaf khớp=True; PUT lần 2 cùng ngữ cảnh -> HTTP 404 (đúng: 201, có Location, True, AUTHENTICATION_SUCCESS, True; xác nhận lần 2 không được trả lại K_SEAF)
[P132] USIM nhận AUTN MAC đúng nhưng AMF=0x0000 (bit tách = 0) -> NON_5G_AUTH_UNACCEPTABLE (đúng: không chấp nhận; TS 33.501 §6.1.3.2 bước 6: ME kiểm bit tách AMF; sai thì Authentication Failure cause #26 non-5G authentication unacceptable, TS 24.501 §5.4.1.3.7)
[P133] USIM SQN_MS=0x20, mạng gửi SQN=2^47 (nhảy 1.4e14) -> SYNCH_FAILURE (đúng: SYNCH_FAILURE khi SEQ - SEQ_MS > Δ, TS 33.102 Annex C.2.2; hướng dẫn T2.2b: 'không so <= thô', Δ ví dụ 2^28)
[P134] AMF nhận RES* sai -> handle_authentication_response=False; số NAS AMF gửi xuống UE (gồm Authentication Request)=2 (đúng: có thêm Authentication Reject (0x58), hướng dẫn T2.2a 'Ca biên'; REVIEW_REQUEST §2 ghi 'AMF gửi Authentication Reject')
[P135] UE1 Authentication Request ở t=0, UE2 ở t=1000; T3560 hết hạn ở: [6000, 7000, 12000, 13000, 18000, 19000, 24000, 25000]; tổng số NAS gửi trong 30 s: 10 (đúng: hết hạn ở 6000 và 7000, mỗi lần gửi lại Authentication Request, tối đa 4 lần mỗi UE; TS 24.501 §5.4.1.3.7 c)
[P136] UE báo Synch failure 5 lần liên tiếp (AUTS hợp lệ, SQN_MS=0) -> hành động AMF: ['RESYNCH_INITIATED', 'RESYNCH_INITIATED', 'AUTHENTICATION_REJECT', 'AUTHENTICATION_REJECT', 'AUTHENTICATION_REJECT'] (đúng: giới hạn số lần đồng bộ lại liên tiếp (ví dụ 2) rồi Authentication Reject; hướng dẫn T2.2b Bẫy bảo mật)
[P137] Registration Request SUCI Profile A -> AMF ctx.suci scheme_id=1, raw_hex='0100f110000001016a5; initiate_aka không override -> True, số NAS gửi=1 (đúng: True, 1; AMF chuyển SUCI Profile A cho AUSF/UDM, không gõ 'suci-0-001-01-0-0-0-')
[P138] AUTS hỏng 1 bit -> AUSF trả HTTP 403 (đúng: 403 từ UDM, AUSF chuyển lại)
[P139] vector C.4.3.1 tính lại độc lập (X25519, X9.63-KDF, AES-CTR, HMAC): {'pub': True, 'eph': True, 'z': True, 'ek': True, 'icb': True, 'mk': True, 'out': True}; scheme output dự án == vector: True; SIDF giải -> imsi-274012001002086 (đúng: mọi mục True, imsi-274012001002086)
[P140] tag sai 1 bit -> ValueError (SUCI MAC verification failed: integrity compromised); ciphertext sai 1 bit -> ValueError; số lần SIDF tạo AES khi tag sai: 0, sau đó với SUCI đúng: 1 (đúng: từ chối cả hai, 0 lần AES khi tag sai, 1 lần khi đúng; TS 33.501 C.3.3)
[P141] 100 lần SUCI Profile A cho MSIN 0000000001 -> SIDF giải đúng 100/100, số scheme output khác nhau 100 (đúng: 100/100, 100)
[P142] subscribers.yaml opc=cd63cb71954a9f4e48a5994e37a02baf; TS 35.208 Test Set 1: OP=cdc202d5..., OPc=cd63cb71954a9f4e48a5994e37a02baf (đúng: trường opc phải bằng OPc của Test Set 1 (cd63cb71...), không phải OP; hướng dẫn §0 mục 9 'chỉ dùng khóa thử của TS 35.208 Test Set 1')
```

#### `review\t20_tshark.py` (P143–P145)

```
> review\.venv\Scripts\python.exe review\t20_tshark.py
[P143] tshark NGAP (frame, ppid, crc, procCode, RAN id, AMF id, nRCellIdentity, msin, malformed, expert): ['1\t60\t1\t21\t\t\t\t\t\t', '2\t60\t1\t15\t7\t\t0x0000000123456789\t0000000001\t\t', '3\t60\t1\t4\t7\t1099511627775'] (đúng: ppid 60, CRC đúng, 21/15/4, RAN 7, AMF 1099511627775, cell 0x123456789, msin 0000000001, 0 malformed)
[P144] tshark luồng UE (frame, protocols, info, tx, selectedPLMN, malformed): ['1\texported_pdu:nr-rrc\tRRC Setup Request\t\t\t', '2\texported_pdu:nr-rrc:nas-5gs\tRRC Setup Complete, Registration request\t2\t1'] (đúng: RRCSetupComplete tx 2, selectedPLMN 1, 0 malformed; Registration request chỉ xuất hiện trong RRCSetupComplete, không thành khung riêng 'iface N1' vì UE chưa gửi nó trên N1)
[P145] tshark SBI (frame, ip.src, sport, ip.dst, dport, stream, info, time): ['1\t127.0.0.5\t59984\t127.0.0.8\t80\t0\tPOST /nausf-auth/v1/ue-authentications HTTP/1.1 , JSON (application/json)\t0.000000000', '2\t127.0.0.8\t59985\t127.0.0.9\t80\t1\tPOST /nudm-ueau/v1/imsi-001010000000001/security-information/generate-auth-data HTTP/1.1 , JSON (application/json)\t0.000000000', '3\t127.0.0.9\t80\t127.0.0.8\t59985\t1\tHTTP/1.1 200 OK , JSON (application/json)\t0.000000000', '4\t127.0.0.8\t80\t127.0.0.5\t59984\t0\tHTTP/1.1 201 Created , JSON (application/json)\t0.000000000'] (đúng: AMF->AUSF và AUSF->UDM dùng cổng nguồn tạm của client, response trả về đúng cổng đó và cùng tcp.stream; thời gian theo giờ ảo, đúng thứ tự: POST AUSF trước POST UDM, 200 UDM trước 201 AUSF)
[P145b] thứ tự sự kiện trace: [('POST ue-authentications', 'AMF', 0), ('POST generate-auth-data', 'AUSF', 0), ('HTTP/1.1 200 OK', 'UDM', 0), ('HTTP/1.1 201 Created', 'AUSF', 0)]
```

#### `review\t19_probes.py` (P109–P116)

```
> review\.venv\Scripts\python.exe review\t19_probes.py
[P109] SIB1 t300=ms400 -> UE dùng t300_ms=400 (đúng: 400, TS 38.331 §7.1.1; REVIEW_REQUEST §2 ghi 'UE trích xuất t300 từ SIB1')
[P110] UE#2 thua tranh chấp -> state=RA_PROBLEM; số bản tin UE#2 gửi thêm trong 5 s giờ ảo sau đó: 9 (đúng: backoff theo BI rồi gửi lại Msg1, TS 38.321 §5.1.5; Review 18 §5.5 'UE kia backoff rồi thử lại thành công')
[P111] RRCSetup chỉ có srb-Identity 2 (không có SRB1) -> state=RRC_IDLE, srb1_pdcp=không (đúng: không coi là thiết lập SRB1; TS 38.331 §5.3.5.6.3 RRCSetup cấu hình SRB1)
[P112] masterCellGroup = 5800b00110019c701061e0000001 -> {'cellGroupId': 0, 'rlc-BearerToAddModList': [{'logicalChannelIdentity': 1, 'servedRadioBearer': ('srb-Identity', 1), 'rlc-Config': ('am', {'ul-AM-RLC': {'sn-FieldLength': 'size12', 't-PollRetransmit': 'ms45', 'pollPDU': 'p4', 'pollByte': 'kB25', 'maxRetxThreshold': 't4'}, 'dl-AM-RLC': {'sn-FieldLength': 'size12', 't-Reassembly': 'ms35', 't-StatusProhibit': 'ms0'}}), 'mac-LogicalChannelConfig': {'ul-SpecificParameters': {'priority': 1, 'prioritisedBitRate': 'infinity', 'bucketSizeDuration': 'ms5', 'logicalChannelGroup': 0, 'schedulingRequestID': 0, 'logicalChannelSR-Mask': False, 'logicalChannelSR-DelayTimerApplied': False}}}], 'mac-CellGroupConfig': {'skipUplinkTxDynamic': False}, 'physicalCellGroupConfig': {'pdsch-HARQ-ACK-Codebook': 'dynamic'}} (đúng: có rlc-BearerToAddModList cho SRB1, mac-CellGroupConfig, physicalCellGroupConfig, spCellConfig: mô tả trường masterCellGroup của RRCSetup, TS 38.331 §6.2.2; Review 18 §5.5 mục 3 'tối thiểu cellGroupId 0 và rlc-BearerToAddModList cho SRB1')
[P113] air.py còn UeRachController: True; Msg3 của nó mang ue_identity chuỗi giả: False; emu5g/ue/rrc_conn.py import Air: True; test T1.1 dùng Air: True (đúng: một máy RACH duy nhất qua Air, Msg3/Msg4 mang PDU RRC thật; Review 18 §5.5 'Sửa: emu5g/radio/air.py hoặc nơi Msg3/Msg4 hiện mang dữ liệu giả')
[P114] sự kiện msg: [('RRCSetupRequest', 'nr-rrc'), ('UE Contention Resolution Identity', 'mac-nr'), ('RRCSetupComplete', 'nr-rrc')]; khung ghi [1, 1, 1]; tshark: ['1\texported_pdu:nr-rrc\tRRC Setup Request\t\t', '2\teth:ethertype:ip:udp:mac-nr:nr-rrc\tRRC Setup\t\t', '3\texported_pdu:nr-rrc:nas-5gs\tRRC Setup Complete, Registration request'] (đúng: MAC CE nằm trong MAC PDU DL-SCH có subheader LCID 62 và giải mã thành 'UE Contention Resolution Identity', 0 malformed)
[P115] gnb1 phù hợp ở t=0, phát MIB barred ở t=80 (trong cửa sổ 160 ms) -> sau cửa sổ: ('Any-Cell Selection', None) (đúng: không camp gnb1 vì đã barred)
[P116] Msg4 không có tc_rnti -> state=WAIT_MSG4 (đúng: Msg4 trên PDSCH địa chỉ hóa bằng TC-RNTI; thiếu TC-RNTI thì bỏ)
```

---

### 4.4 Đột biến Review 25 (`review\t25_mutations.py`)

```
> review\.venv\Scripts\python.exe review\t25_mutations.py
  [BẮT ĐƯỢC] A1 MAC xử lý RAR ở mọi state (bỏ RAR khỏi bảng state)      -> 1 failed, 21 passed in 5.89s  [test_22_second_rar_in_wait_msg4_is_dropped[rrc]]
  [LỌT    ] A2 MAC xử lý Msg4 RRCSetup ở mọi state                     -> 61 passed in 12.13s
  [BẮT ĐƯỢC] A3 MAC xử lý Msg4 RRCReject ở mọi state                    -> 1 failed, 25 passed in 6.57s  [test_24_rar_and_duplicate_msg4_when_rrc_connected_are_dropped[rrc]]
  [BẮT ĐƯỢC] A4 bản tin RACH sai state lại đẩy lên on_other_message (vòng cũ) -> 1 failed, 21 passed in 5.94s  [test_22_second_rar_in_wait_msg4_is_dropped[rrc]]
  [BẮT ĐƯỢC] A5 AirProcess UL-DCCH nhận từ mọi loại thực thể            -> 1 failed, 41 passed in 8.74s  [test_30_air_ul_dcch_only_from_ue_with_sender_identity]
  [BẮT ĐƯỢC] A6 AirProcess UL-DCCH giữ ue_id người gửi tự khai          -> 1 failed, 41 passed in 8.43s  [test_30_air_ul_dcch_only_from_ue_with_sender_identity]
  [BẮT ĐƯỢC] A7 AirProcess UL-DCCH lấy pci trong bản tin                -> 1 failed, 41 passed in 10.50s  [test_30_air_ul_dcch_only_from_ue_with_sender_identity]
  [BẮT ĐƯỢC] A8 AirProcess DL-DCCH nhận từ mọi loại thực thể            -> 1 failed, 40 passed in 7.35s  [test_29_air_dl_dcch_only_from_base_station_of_target_cell]
  [BẮT ĐƯỢC] A9 AirProcess DL-DCCH lấy pci trong bản tin                -> 1 failed, 40 passed in 7.59s  [test_29_air_dl_dcch_only_from_base_station_of_target_cell]
  [BẮT ĐƯỢC] A10 gNB UL-DCCH bỏ so ue_id với chủ C-RNTI                 -> 1 failed, 41 passed in 9.12s  [test_30_air_ul_dcch_only_from_ue_with_sender_identity]
  [BẮT ĐƯỢC] A11 gNB UL-DCCH thiếu ue_id thì cho qua                    -> 1 failed, 42 passed in 9.15s  [test_31_gnb_ul_dcch_requires_ue_id_to_match_c_rnti_owner]
  [BẮT ĐƯỢC] A12 gNB _send_over_air không air_client thì lặng lẽ bỏ     -> 1 failed, 48 passed in 9.09s  [test_37_gnb_without_air_client_raises_on_send]
  [BẮT ĐƯỢC] A13 gNB DLInformationTransfer bỏ raise sớm (PDCP tăng SN rồi mới raise) -> 1 failed, 48 passed in 9.63s  [test_37_gnb_without_air_client_raises_on_send]
  [BẮT ĐƯỢC] A14 gNB N2 không loop: bỏ coro.close() (cả hai chỗ)        -> 1 failed, 49 passed, 4 warnings in 9.58s  [test_38_gnb_n2_without_event_loop_logs_error_and_closes_coroutine]
  [BẮT ĐƯỢC] A15 gNB N2 không loop: bỏ logger.error (InitialUE)         -> 1 failed, 49 passed in 10.68s  [test_38_gnb_n2_without_event_loop_logs_error_and_closes_coroutine]
  [BẮT ĐƯỢC] A16 UE chuyển mọi bản tin không phải DCCH cho MAC (Z10 của Review 24) -> 1 failed, 33 passed in 6.15s  [test_27_other_message_types_do_not_loop_between_mac_and_rrc[BROADCAST-rrc]]
  Tổng: test bắt được 15/16 đột biến
```

*Ghi nhận:* 15/16 đột biến bị bắt. A2 lọt vì là đột biến tương đương (nhánh `MSG4_RRC_SETUP` tự kiểm `state != "WAIT_MSG4"` trong khóa của `air.py`), hoàn toàn khớp Review 25 §3.

---

### 4.5 Đột biến E14 (`review\t02b_mutations_new.py E14`)

```
> review\.venv\Scripts\python.exe review\t02b_mutations_new.py E14
  [BẮT ĐƯỢC] E1 T02-1 bỏ luồng dispatch: on_tick chạy trong luồng nhận  -> 1 failed, 14 passed in 19.74s
  [BẮT ĐƯỢC] E2 T02-2 LocalClock không bắt lỗi callback                 -> 1 error in 0.50s
  [BẮT ĐƯỢC] E3 T02-2 ticker master không bắt lỗi                       -> 1 failed, 17 passed, 1 warning in 19.09s
  [BẮT ĐƯỢC] E4 T02-2 TICK hỏng làm chết luồng nhận                     -> 1 failed, 18 passed, 1 warning in 19.31s
  [BẮT ĐƯỢC] E5 T02-2 bỏ giới hạn 1024 byte phía client                 -> 1 failed, 19 passed in 19.92s
  [BẮT ĐƯỢC] E6 T02-3 chế độ thường không tự GRANT                      -> 1 failed, 14 passed in 19.20s
  [BẮT ĐƯỢC] E7 T02-3 tự GRANT bỏ qua step_mode                         -> 1 failed, 20 passed in 19.39s
  [KHÔNG ÁP ĐƯỢC] E8 T02-3 grant không khôi phục pause
  [BẮT ĐƯỢC] E9 T02-3 bỏ kiểm regex seq_hint (sync)                     -> 1 failed, 21 passed in 19.53s
  [BẮT ĐƯỢC] E10 T02-3 fallback không bỏ qua cổng (sync)                -> 1 failed, 22 passed in 20.79s
  [BẮT ĐƯỢC] E11 T02-4 watchdog vũ trang ngay khi tạo                   -> 1 failed, 23 passed in 20.08s
  [BẮT ĐƯỢC] E12 T02-4 fallback không chạy timer                        -> 1 failed, 24 passed in 20.26s
  [KHÔNG ÁP ĐƯỢC] E13 T02-4 không bao giờ thoát fallback
  [BẮT ĐƯỢC] E14 T02-7 ticker không bù trễ (sleep cố định)              -> 1 failed, 26 passed in 22.75s
  Tổng: test bắt được 12/14 đột biến (2 không áp được)
```

*Ghi nhận:* E14 bị bắt (`1 failed, 26 passed in 22.75s`).

---

### 4.6 Chạy riêng 20 lần liên tiếp `test_e14`

```
> 1..20 | ForEach-Object { review\.venv\Scripts\python.exe -m pytest tests/test_t0_2a_simclock.py -k test_e14 -q -p no:cacheprovider }
.                                                                        [100%]
1 passed, 40 deselected in 2.24s
.                                                                        [100%]
1 passed, 40 deselected in 1.89s
.                                                                        [100%]
1 passed, 40 deselected in 1.81s
.                                                                        [100%]
1 passed, 40 deselected in 1.93s
.                                                                        [100%]
1 passed, 40 deselected in 1.82s
.                                                                        [100%]
1 passed, 40 deselected in 1.86s
.                                                                        [100%]
1 passed, 40 deselected in 1.85s
.                                                                        [100%]
1 passed, 40 deselected in 1.84s
.                                                                        [100%]
1 passed, 40 deselected in 1.81s
.                                                                        [100%]
1 passed, 40 deselected in 1.81s
.                                                                        [100%]
1 passed, 40 deselected in 1.85s
.                                                                        [100%]
1 passed, 40 deselected in 1.82s
.                                                                        [100%]
1 passed, 40 deselected in 1.81s
.                                                                        [100%]
1 passed, 40 deselected in 1.81s
.                                                                        [100%]
1 passed, 40 deselected in 1.87s
.                                                                        [100%]
1 passed, 40 deselected in 1.83s
.                                                                        [100%]
1 passed, 40 deselected in 1.83s
.                                                                        [100%]
1 passed, 40 deselected in 1.81s
.                                                                        [100%]
1 passed, 40 deselected in 1.91s
.                                                                        [100%]
1 passed, 40 deselected in 1.87s
Done 20 runs
```

*Ghi nhận:* 20/20 lần xanh liên tiếp, độ ổn định tuyệt đối.

---

### 4.7 Đột biến Review 24 (`review\t24_mutations.py`)

```
> review\.venv\Scripts\python.exe review\t24_mutations.py
  [BẮT ĐƯỢC] Z1 UeRrcConnController nhận air_client chưa connect (bỏ kiểm sock) -> 1 failed, 43 passed in 9.18s  [test_32_ue_requires_connected_air_client]
  [BẮT ĐƯỢC] Z2 UeRrcConnController không raise khi thiếu air_client    -> 1 failed, 43 passed in 9.73s  [test_32_ue_requires_connected_air_client]
  [BẮT ĐƯỢC] Z3 AirClient.send chưa connect thì bỏ lặng lẽ              -> 1 failed, 44 passed in 9.44s  [test_33_air_client_send_before_connect_raises]
  [BẮT ĐƯỢC] Z4 AirProcess DL-DCCH bỏ so pci                            -> 1 failed, 40 passed in 8.16s  [test_29_air_dl_dcch_only_from_base_station_of_target_cell]
  [BẮT ĐƯỢC] Z5 AirProcess DL-DCCH bỏ so loại thực thể đích             -> 1 failed, 40 passed in 7.04s  [test_29_air_dl_dcch_only_from_base_station_of_target_cell]
  [BẮT ĐƯỢC] Z6 UL-DCCH (RRCSetupComplete) mang lại NAS rõ              -> 1 failed, 46 passed in 9.56s  [test_35_ul_dcch_messages_carry_only_pdcp_pdu]
  [BẮT ĐƯỢC] Z7 cả hai UL-DCCH (SetupComplete, ULInfoTransfer) mang lại NAS rõ -> 1 failed, 46 passed in 9.14s  [test_35_ul_dcch_messages_carry_only_pdcp_pdu]
  [BẮT ĐƯỢC] Z8 UE nhận DL-DCCH của C-RNTI khác                         -> 1 failed, 47 passed in 8.86s  [test_36_ue_discards_dl_dcch_for_other_c_rnti]
  [BẮT ĐƯỢC] Z9 gNB RAR lấy slot của Msg1 cộng 1                        -> 1 failed, 4 passed in 4.59s  [test_5_successful_4step_rach_rrc_connected_and_tshark]
  [BẮT ĐƯỢC] Z10 UE chuyển mọi bản tin không phải DCCH cho MAC          -> 1 failed, 33 passed in 5.54s  [test_27_other_message_types_do_not_loop_between_mac_and_rrc[BROADCAST-rrc]]
  Tổng: test bắt được 10/10 đột biến
```

---

### 4.8 Đột biến Review 23 (`review\t23_mutations.py`)

```
> review\.venv\Scripts\python.exe review\t23_mutations.py
  [KHÔNG ÁP ĐƯỢC] Y1 (thử ngược) AirProcess bỏ đoán tên ue_{c_rnti % 10}
  [KHÔNG ÁP ĐƯỢC] Y2 (thử ngược) bỏ bí danh đối tượng handle_msg1
  [KHÔNG ÁP ĐƯỢC] Y3 (thử ngược) idle.py bỏ chép ra_response_window_ms/preamble_trans_max
  [KHÔNG ÁP ĐƯỢC] Y4 (thử ngược) RRC không ghi đè state của UeRachController
  [BẮT ĐƯỢC] Y5 RAR luôn slot 0 (lỗi Review 22)                         -> 1 failed, 4 passed in 4.64s  [test_5_successful_4step_rach_rrc_connected_and_tshark]
  [BẮT ĐƯỢC] Y6 gNB tự tính slot theo giờ của nó                        -> 1 failed, 18 passed in 8.75s  [test_19_gnb_uses_msg1_slot_not_local_time]
  [BẮT ĐƯỢC] Y7 AirProcess thiếu ue_id thì phát DL-DCCH cho mọi UE      -> 1 failed, 19 passed in 5.85s  [test_20_air_process_dl_dcch_without_ue_id_is_not_broadcast]
  [BẮT ĐƯỢC] Y8 UE chưa có C-RNTI vẫn nhận DL-DCCH                      -> 1 failed, 20 passed in 5.87s  [test_21_ue_without_c_rnti_discards_dl_dcch]
  [BẮT ĐƯỢC] Y9 gNB DL-DCCH bỏ ue_id                                    -> 1 failed, 15 passed in 5.15s  [test_16_two_ues_dl_information_transfer_isolation]
  [KHÔNG ÁP ĐƯỢC] Y10 AirProcess không ghi C-RNTI khi chuyển Msg4
  [BẮT ĐƯỢC] Y11 UE RRC không nhận bản tin khác từ UeRachController     -> 1 failed, 40 passed in 8.82s  [test_29_air_dl_dcch_only_from_base_station_of_target_cell]
  [BẮT ĐƯỢC] Y12 UeNas bỏ loop đã giữ                                   -> 1 failed, 7 passed in 4.56s  [test_8_ue_nas_coroutine_dispatch_from_background_thread]
  [BẮT ĐƯỢC] Y13 UeNas gọi coroutine từ luồng khác: bỏ coroutine        -> 1 failed, 7 passed in 4.85s  [test_8_ue_nas_coroutine_dispatch_from_background_thread]
  [KHÔNG ÁP ĐƯỢC] Y14 AirProcess ghi C-RNTI khi RAR cho UE đầu tiên thay vì cuối
  [BẮT ĐƯỢC] Y15 UeRachController không chuyển bản tin khác lên RRC     -> 1 failed, 31 passed in 6.14s  [test_26_stray_rach_message_not_sent_to_on_other_message[rrc]]
  [BẮT ĐƯỢC] Y16 T300 hết hạn không về RRC_IDLE                         -> 1 failed, 8 passed in 3.06s  [test_9_t300_timer_expiry_returns_to_idle]
  Tổng: test bắt được 10/16 đột biến (6 không áp được)
```

---

### 4.9 Đột biến Review 22 (`review\t22_mutations.py`)

```
> review\.venv\Scripts\python.exe review\t22_mutations.py
  [BẮT ĐƯỢC] X1 RAR khác PCI vẫn nhận                                   -> 1 failed, 12 passed in 4.38s  [test_13_defensive_tc_rnti_and_pci_and_srb1]
  [BẮT ĐƯỢC] X2 RAR thiếu TC-RNTI vẫn nhận                              -> 1 failed, 16 passed in 4.87s  [test_17_rar_missing_tc_rnti_discarded]
  [BẮT ĐƯỢC] X3 Msg4 thiếu TC-RNTI vẫn nhận (P116)                      -> 1 failed, 17 passed in 4.84s  [test_18_msg4_missing_tc_rnti_discarded]
  [BẮT ĐƯỢC] X4 Msg4 TC-RNTI khác vẫn nhận                              -> 1 failed, 12 passed in 5.08s  [test_13_defensive_tc_rnti_and_pci_and_srb1]
  [BẮT ĐƯỢC] X5 UeRachController coi mọi CE khác rỗng là khớp           -> 1 failed, 5 passed in 6.14s  [test_6_contention_between_two_ues]
  [BẮT ĐƯỢC] X6 thua tranh chấp không backoff                           -> 1 failed, 5 passed in 7.01s  [test_6_contention_between_two_ues]
  [BẮT ĐƯỢC] X7 RRCReject bỏ waitTime trong PDU                         -> 1 failed, 7 passed in 4.18s  [test_8_rrc_reject_wait_time]
  [BẮT ĐƯỢC] X8 T300 hết hạn không reset UeRachController               -> 1 failed, 8 passed in 3.45s  [test_9_t300_timer_expiry_returns_to_idle]
  [BẮT ĐƯỢC] X9 AMF T3560 không gửi coroutine về loop                   -> 1 failed, 6 passed in 4.50s  [test_7_t3560_retransmissions_from_background_thread]
  [BẮT ĐƯỢC] X10 gNB TimeToWait timer không gửi về loop                 -> 1 failed, 6 passed in 6.04s  [test_7_ngsetup_failure_time_to_wait_retry_from_background_thread]
  [BẮT ĐƯỢC] X11 AMF client SBI bỏ IP nguồn 127.0.0.5                   -> 1 failed, 8 passed in 4.57s  [test_9_sbi_source_ips_ausf_and_udm]
  [BẮT ĐƯỢC] X12 AUSF client SBI bỏ IP nguồn 127.0.0.8                  -> 1 failed, 8 passed in 6.13s  [test_9_sbi_source_ips_ausf_and_udm]
  [BẮT ĐƯỢC] X13 AMF run_id gõ cứng r20                                 -> 1 failed, 7 passed in 7.34s  [test_8_amf_default_run_id_is_unique_uuid]
  [BẮT ĐƯỢC] X14 T3520 hết hạn không về DEREGISTERED                    -> 1 failed, 14 passed in 5.07s  [test_6_ue_nas_t3520_timer_lifecycle]
  [LỌT    ] X15 UE nhận RRCSetup không qua callback CE (bỏ verify_ce_callback) -> 54 passed in 11.20s
  [BẮT ĐƯỢC] X16 gNB bỏ BI trong RAR (luôn 0)                           -> 1 failed, 5 passed in 4.37s  [test_6_contention_between_two_ues]
  [BẮT ĐƯỢC] X17 (thay I1 t02f) Msg4 khác TC-RNTI vẫn nhận, test T0.2b  -> 1 failed, 14 passed in 3.76s  [test_ue_ignores_msg4_with_mismatched_tc_rnti]
  [BẮT ĐƯỢC] X18 (thay H8 t02e) UeRachController coi mọi Msg4 là thắng, test T0.2b -> 1 failed, 2 passed in 1.05s  [test_air_two_ue_rach_contention_and_backoff]
  Tổng: test bắt được 17/18 đột biến
```

---

### 4.10 Danh sách Mọi Lệnh Git Đã Chạy Trong Phiên Review 25

```bash
# 1. Commit 1: fix(rrc): UE chi nhan DL-DCCH theo msg_type (§4.1)
git add emu5g/ue/rrc_conn.py tests/test_t1_1_rach_rrc_setup.py
git commit -m "fix(rrc): UE chi nhan DL-DCCH theo msg_type"

# 2. Commit 2: test: e14 do toc do, khong do tong (§4.2)
git add tests/test_t0_2a_simclock.py
git commit -m "test: e14 do toc do, khong do tong"

# 3. Commit 3: docs: ho so nghiem thu Review 25 (§5)
git add REVIEW_REQUEST.md
git commit -m "docs: ho so nghiem thu Review 25"
```

*Cam kết tuân thủ:*
- Không chạy `git checkout -- .`, `git restore .`, `git reset --hard`, `git stash`, `git clean`.
- Không amend commit, không force commit.
- Không chỉnh sửa hay `git add` `review/`, `REVIEW_LOG.md`, `SPEC*`, `PLAN*`, `TASKS*`, `COVERAGE*`.
- Không `git push`. Dừng sau commit 3 để chờ Review 26.

---

### 4.11 Lịch sử Git Gần nhất (`git log --oneline -7`)

```
(commit 3, chính hồ sơ này, thêm vào ngay sau lệnh dưới)
> git log --oneline -7
a639957 test: e14 do toc do, khong do tong
fe1e7fc fix(rrc): UE chi nhan DL-DCCH theo msg_type
c407eba docs(review): Review 25 va script do t25
e132674 docs: ho so nghiem thu Review 24
2b6e24d test: Air bat buoc, bo send_callback
65833cf fix(air): kiem thuc the gui DCCH
3f312ee fix(rach): bo vong de quy MAC-RRC
```

---

### 4.12 Trạng thái Working Tree (`git status`)

```
> git status --short   (trước khi commit 3)
 M REVIEW_REQUEST.md

Sau commit 3: working tree sạch, nhánh main ahead origin, chưa push.
```

---

### 4.13 Toàn vẹn các file của reviewer

```
> git diff c407eba HEAD --stat -- REVIEW_LOG.md review/ SPEC.md PLAN.md TASKS.md COVERAGE.md
(rỗng)
```
