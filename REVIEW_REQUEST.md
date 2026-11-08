# Hồ sơ nghiệm thu Review 24

Ngày thực hiện: 2026-11-08.
Dự án: Emu5G — Bộ giả lập báo hiệu 5G SA (và so sánh 4G LTE).
Nhánh: `main`.
Người thực hiện: session Claude (Sonnet 5.5), thay cho Antigravity ở các đợt trước.

Toàn bộ số liệu dưới đây do chính lần chạy này in ra, dán nguyên văn, không chép từ hồ sơ trước.

---

## 1. Danh sách Commit theo đúng thứ tự quy định tại Review 24 §5

| STT | Mã commit | Tiêu đề commit | Nội dung chính |
|---|---|---|---|
| 1 | `3f312ee` | `fix(rach): bo vong de quy MAC-RRC` | §4.1: `UeRachController._handle_incoming_message` (`emu5g/radio/air.py`) bỏ `RAR_MSG2`, `MSG4_RRC_SETUP`, `MSG4_RRC_REJECT` tới sai state và ghi `logger.debug`; chỉ loại bản tin khác mới gọi `on_other_message`. Thêm `test_22`–`test_28` trong `tests/test_t1_1_rach_rrc_setup.py` (đưa vào cả `ue.handle_incoming_message` lẫn `ue.rach_controller.handle_incoming_message`, và một test qua `AirProcess` thật). |
| 2 | `65833cf` | `fix(air): kiem thuc the gui DCCH` | §4.2: `AirProcess` chỉ nhận DL-DCCH từ `gnb`/`enb` và lấy `pci` theo thực thể gửi; chỉ nhận UL-DCCH từ `ue` và ghi đè `ue_id`, `pci` theo thực thể gửi. `GnbRrcConnController.handle_ul_dcch` so `ue_id` với chủ của C-RNTI. Thêm `test_29`–`test_31`. |
| 3 | `2b6e24d` | `test: Air bat buoc, bo send_callback` | §4.3: bỏ `send_callback` ở `UeRrcConnController` và `UeIdleController.start_rrc_setup`; gNB gửi qua Air không có `air_client` thì raise `ConnectionError`; hai chỗ `except RuntimeError: pass` thay bằng `logger.error` và `coro.close()`. Thêm `test_32`–`test_38` và sửa `test_5` của `test_t1_2` (xem §2, dòng "Hệ quả của kiểm `ue_id` tại gNB"). |
| 4 | *HEAD* | `docs: ho so nghiem thu Review 24` | §4.4: hồ sơ này. |

Ghi chú về lịch sử: commit 3 đã được `git commit --amend` một lần (chưa push) để gộp sửa `tests/test_t1_2_rrc_setup_complete.py`, sau khi bộ đột biến t20 báo V10 lọt (chi tiết ở §2). Không có lệnh nào khác viết lại lịch sử.

---

## 2. Bảng Giả định, Mâu thuẫn và Giải trình Kỹ thuật

| Chủ đề / Module | Yêu cầu Review 24 | Triển khai và Giải pháp Kỹ thuật trong Emu5G | Vị trí Mã nguồn Liên quan |
|---|---|---|---|
| **Tuân thủ Git & Liêm chính** | Không sửa, không `git add` `REVIEW_LOG.md`, `review/`, `SPEC*`, `PLAN*`, `TASKS*`, `COVERAGE*`. Không push. Không `stash`, `reset --hard`, `checkout -- .`, `clean`. Không viết mã chỉ để probe in "đúng". | Mỗi commit chỉ `git add` đích danh file mình sửa. `git diff 31b797b HEAD --stat -- REVIEW_LOG.md review/ SPEC.md PLAN.md TASKS.md COVERAGE.md` rỗng (xem §4.13). `REVIEW_LOG.md` giữ 5484 dòng. Không có đoạn mã nào được thêm vào `emu5g/` chỉ để một probe in kết quả mong muốn; các chỗ probe vỡ vì API đổi được ghi ở dòng "Probe/yêu cầu của reviewer mâu thuẫn" bên dưới. | [`REVIEW_LOG.md`](file:///d:/InternViettel/Emu5G/REVIEW_LOG.md)<br>§4.13 hồ sơ này |
| **Vòng đệ quy MAC ↔ RRC (§4.1)** | Bản tin RACH tới sai state thì MAC bỏ, ghi `logger.debug`; chỉ loại bản tin khác mới gọi `on_other_message`. Không sửa bằng cờ hay giới hạn độ sâu; RRC không đọc/đặt state MAC. | Đầu `_handle_incoming_message` tra bảng `{RAR_MSG2: WAIT_RAR, MSG4_RRC_SETUP: WAIT_MSG4, MSG4_RRC_REJECT: WAIT_MSG4}`; sai state thì `logger.debug` rồi `return`. Nhánh `else` (loại bản tin khác) giữ nguyên gọi `on_other_message`. `emu5g/ue/rrc_conn.py` không đổi: RRC vẫn chuyển `RAR_MSG2`/`MSG4_*` xuống MAC, và MAC không bao giờ đẩy ngược bản tin RACH lên RRC. Không dùng cờ, không giới hạn độ sâu, RRC không đọc `rach_controller.state`. | [`emu5g/radio/air.py`](file:///d:/InternViettel/Emu5G/emu5g/radio/air.py)<br>[`tests/test_t1_1_rach_rrc_setup.py`](file:///d:/InternViettel/Emu5G/tests/test_t1_1_rach_rrc_setup.py) |
| **Thay đổi hành vi kèm theo của §4.1** | (Không nêu.) | Trước đây `MSG4_RRC_REJECT` không kiểm state: một RRCReject tới khi UE còn `WAIT_RAR` (`tc_rnti` còn `None`) hoặc đang `BACKOFF` làm MAC về `IDLE` và gọi `on_rach_failure("RRCReject")`. Nay RRCReject chỉ có hiệu lực ở `WAIT_MSG4`, đúng với bảng trên. `test_25` giữ hành vi này. `MSG4_RRC_SETUP` vốn đã đòi `WAIT_MSG4` (kiểm lại trong khóa `_lock`, vẫn giữ). | [`emu5g/radio/air.py`](file:///d:/InternViettel/Emu5G/emu5g/radio/air.py) |
| **Test qua `AirProcess` thật cho RAR trùng (§4.1)** | gNB gửi hai RAR giống nhau cho cùng một UE, UE vẫn tới `RRC_CONNECTED`, không `RecursionError` trong log (bắt bằng `caplog`). | `AirProcess._handle_rar_msg2` bỏ bản ghi PRACH ngay sau lần giao đầu (`_prach_records.pop`), nên gNB gửi lặp một RAR không tới UE lần hai. Cách duy nhất qua Air thật để UE nhận hai RAR là UE phát Msg1 hai lần cùng preamble, cùng slot (`test_28`: bọc `ua.send` gửi `PRACH_MSG1` hai lần). gNB thật trả hai RAR, Air giao cả hai cho UE (chờ `len(rar_seen) >= 2`), UE vẫn `RRC_CONNECTED`; `caplog` không có bản ghi ERROR nào và không có chữ "recursion". Chạy test này trên `air.py` của `31b797b` thì đỏ (§4.9). | [`tests/test_t1_1_rach_rrc_setup.py`](file:///d:/InternViettel/Emu5G/tests/test_t1_1_rach_rrc_setup.py) |
| **Kiểm thực thể gửi DCCH (§4.2)** | DL-DCCH chỉ từ `gnb`/`enb`, `pci` theo thực thể gửi, UE đích cùng `pci`. UL-DCCH chỉ từ `ue`, ghi đè `ue_id`, `pci`. gNB so `ue_id` với chủ C-RNTI, không dùng giá trị mặc định khi thiếu. | `air.py`: UL-DCCH từ thực thể không phải `ue` thì WARNING và bỏ; `msg["ue_id"] = sender_id`, `msg["pci"] = sender_info["pci"]`, chọn gNB theo `pci` đó. DL-DCCH từ thực thể không phải `gnb`/`enb` thì WARNING và bỏ; `msg["pci"] = sender_info["pci"]`; đích phải là thực thể kiểu `ue` cùng `pci`. gNB: `ctx_ue_id = ctx.get("ue_id")`; `ctx_ue_id is None` hoặc `msg.get("ue_id") != ctx_ue_id` thì WARNING, trả `None`; bỏ `f"ue_{c_rnti}"` mặc định. | [`emu5g/radio/air.py`](file:///d:/InternViettel/Emu5G/emu5g/radio/air.py)<br>[`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py) |
| **Hệ quả của kiểm `ue_id` tại gNB** | (Không nêu.) | Sau khi gNB kiểm `ue_id`, `test_5` trong `tests/test_t1_2_rrc_setup_complete.py` (gọi thẳng `handle_ul_dcch` không có `ue_id`) vẫn xanh nhưng vì lý do sai: bản tin bị bỏ ở kiểm `ue_id` trước khi tới kiểm 9000 byte, nên bộ đột biến t20 báo V10 (bỏ giới hạn 9000 byte) **lọt** ở lần chạy đầu của tôi. Tôi sửa `test_5` thêm `ue_id` vào các lời gọi và thêm một đối chứng (NAS 8900 byte vẫn nhận) để kiểm tra không chặn nhầm; chạy lại t20 ra 37/39 như Review 24 §2. | [`tests/test_t1_2_rrc_setup_complete.py`](file:///d:/InternViettel/Emu5G/tests/test_t1_2_rrc_setup_complete.py) |
| **Air bắt buộc, bỏ `send_callback`, gNB không có Air (§4.3)** | Bỏ `send_callback` ở `UeRrcConnController` và `start_rrc_setup`. gNB gửi qua Air không có `air_client` thì raise `ConnectionError`; đừng bắt `air_client` ở `__init__` nếu làm vỡ test (ghi lựa chọn). | Đã bỏ tham số và thuộc tính `send_callback` ở hai chỗ (P168 nay ra `TypeError`). gNB: thêm `_send_over_air` raise `ConnectionError` khi `air_client is None`; `send_dl_information_transfer` kiểm `air_client` ngay sau khi tra ngữ cảnh, **trước** khi PDCP tăng SN (`test_37` kiểm `tx_sn == 0`); `_handle_air_message` gửi RAR/Msg4 qua `_send_over_air`. **Lựa chọn:** không kiểm `air_client` ở `GnbRrcConnController.__init__`, vì `handle_msg3`, `handle_ul_dcch`, `_handle_msg1` được gọi trực tiếp không cần gửi (kiểm bằng `test_37`). Tham số `send_callback` của `GnbRrcConnController` (chỉ lưu, không gọi) **không nằm trong yêu cầu nên giữ nguyên**; nếu reviewer muốn bỏ như phía UE thì ghi vào đợt sau. | [`emu5g/ue/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/rrc_conn.py)<br>[`emu5g/ue/idle.py`](file:///d:/InternViettel/Emu5G/emu5g/ue/idle.py)<br>[`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py) |
| **N2 không có event loop (§4.3)** | Hai chỗ `except RuntimeError: pass` thay bằng `logger.error(...)` và `coro.close()`. | Cả hai chỗ (InitialUEMessage, UplinkNASTransport) nay `logger.error` kèm C-RNTI rồi `coro.close()`. `test_38` kiểm số bản ghi ERROR bằng 2 và `cr_frame is None` cho cả hai coroutine; cảnh báo `coroutine ... was never awaited` biến mất khỏi kết quả pytest. | [`emu5g/gnb/rrc_conn.py`](file:///d:/InternViettel/Emu5G/emu5g/gnb/rrc_conn.py) |
| **Ổn định của fixture hai UE (`test_29`–`test_31`)** | Test qua `AirProcess` thật, hai UE đã `RRC_CONNECTED` (mẫu P165/P166). | Bản đầu của fixture lặp `clock.on_tick` mỗi 2 ms thật như probe; chạy riêng 3 test này thì đỏ 3 lần trong 29 lần chạy (lỗi ở bước dựng mạng; nghi do RAR tới sau `ra-ResponseWindow` ảo vì độ trễ thật, tôi không tách riêng nguyên nhân). Đổi sang để đồng hồ ảo đứng yên (như `test_5`), hai UE dùng preamble 23 và 24 nên không tranh chấp; chạy lại 30 lần đều `3 passed`. | [`tests/test_t1_1_rach_rrc_setup.py`](file:///d:/InternViettel/Emu5G/tests/test_t1_1_rach_rrc_setup.py) |
| **Sửa lời khai sai của hồ sơ Review 23 (§4.4)** | Review 24 §4.4: hồ sơ trước khai tách `test_7` thành `test_7a`/`test_7b`, thực tế không có. | **Khai đúng sự thật:** không có `test_7a`, `test_7b`; `test_7_missing_mac_ce_or_ce_mismatch_prevents_connected` vẫn là một hàm, dùng hai UE (`ue1`, `ue2`) không gán tay `state`. Lời khai "tách thành 2 test" của hồ sơ Review 23 là sai; cách làm là đúng. | [`tests/test_t1_1_rach_rrc_setup.py`](file:///d:/InternViettel/Emu5G/tests/test_t1_1_rach_rrc_setup.py) |
| **`test_18` và X3 (§4.4)** | Hồ sơ trước khai `test_18` bắt X3 bằng cách gán `tc_rnti = None`; Review 24 nói X3 tương đương ở mọi state đạt được, và bỏ dòng gán tay thì được. | **Khai đúng:** `test_18` vẫn có dòng `ue.rach_controller.tc_rnti = None` (gán tay trạng thái MAC mà luồng thật không tới được). Tôi **không** bỏ dòng này đợt này vì t22 hiện báo X3 bị bắt nhờ đúng dòng đó; bỏ đi thì X3 lọt và con số đột biến đổi theo. Đây là điểm để reviewer quyết: coi X3 là đột biến tương đương (và bỏ dòng gán tay), hoặc giữ. Không có mã nào trong `emu5g/` phục vụ dòng này. | [`tests/test_t1_1_rach_rrc_setup.py`](file:///d:/InternViettel/Emu5G/tests/test_t1_1_rach_rrc_setup.py) |
| **Ba lần chạy đầy đủ (§4.4)** | Review 22 §5: cả `pytest tests` đầy đủ 3 lần lẫn `-m "not slow"` 3 lần. | Dán cả hai ở §4.1 và §4.2. Hồ sơ Review 23 chỉ dán `-m "not slow"`; khai sót đó là của hồ sơ trước. | §4.1, §4.2 |
| **X15 của t22 (§4.4)** | Reviewer rút lại lời trách; X15 là đột biến tương đương. | Ghi nhận. t22 lần này ra 17/18, X15 lọt, khớp lần Review 24 chạy. Không sửa gì. | §4.6 |
| **Probe/yêu cầu của reviewer mâu thuẫn** | Probe vỡ hoặc mâu thuẫn do API đổi thì ghi vào hồ sơ, không viết mã cho probe in "đúng". | **1. `review/t23_probes.py` dòng 111 (P161) mâu thuẫn với Review 24 §4.3:** probe tạo `GnbRrcConnController(cell_id="gnb1", clock=LocalClock(), pci=1)` **không có `air_client`** rồi gọi `g._handle_air_message({"msg_type": "PRACH_MSG1", ...})` và mong gNB trả RAR (probe chỉ đo "không còn `handle_msg1`"). Review 24 §4.3 Cách code yêu cầu gNB gửi qua Air không có `air_client` thì raise `ConnectionError` (và chỉ rõ `_handle_air_message` dòng 82, 86). Nên probe dừng bằng `ConnectionError: gNB gnb1: no air_client; cannot send RAR_MSG2` ở dòng 111, và P162–P164 không chạy. Tôi không giữ nhánh "gửi lặng lẽ khi thiếu `air_client`" cho probe. **Chỉ để thông tin**, tôi chạy một **bản sao** đặt ngoài `review/` (scratchpad của session) với đúng một thay đổi là bọc lời gọi dòng 111 bằng `try/except ConnectionError`: P161 `lớp có handle_msg1=False; đối tượng có handle_msg1=False; ... 0 lần`, P162 `(không có, không có)`, P163 `raise ValueError` / `raise ValueError` / `raise ConnectionError`, P164 `MAC state=IDLE`; xem §4.3. **2. `review/t24_probes.py` P168:** dòng 141 truyền `send_callback=called.append`; theo tiêu chí Review 24 §4.3 ("P168 `TypeError`") kết quả đúng là `TypeError`, nên probe dừng ở đó và dòng P169 (đọc `test_7a`/`test_7b`) không in; đó không phải lỗi mã mà là hệ quả của việc probe không bắt `TypeError`. Hồ sơ trả lời P169 ở dòng "Sửa lời khai sai" phía trên. | [`review/t23_probes.py`](file:///d:/InternViettel/Emu5G/review/t23_probes.py#L111)<br>[`review/t24_probes.py`](file:///d:/InternViettel/Emu5G/review/t24_probes.py#L141) |

---

## 3. Kiểm kê các Nhánh Đặc biệt

1. **`emu5g/radio/air.py` — `UeRachController._handle_incoming_message`:**
   - `RAR_MSG2` chỉ xử lý ở `WAIT_RAR`; `MSG4_RRC_SETUP`, `MSG4_RRC_REJECT` chỉ ở `WAIT_MSG4`; sai state thì `logger.debug` và `return` (không `WARNING`, không `on_other_message`).
   - `on_other_message` chỉ nhận loại bản tin khác (`BROADCAST`, `UNICAST`, loại lạ...).
2. **`emu5g/radio/air.py` — `AirProcess._handle_message`:**
   - `UL_DCCH_MESSAGE`: chỉ từ `ue`; `ue_id` và `pci` do Air ghi theo thực thể gửi.
   - `DL_DCCH`/`DL_DCCH_MESSAGE`: chỉ từ `gnb`/`enb`; `pci` do Air ghi theo trạm gửi; đích là `ue` cùng `pci`; thiếu hoặc lạ `ue_id` thì bỏ.
3. **`emu5g/gnb/rrc_conn.py`:**
   - `handle_ul_dcch` bỏ bản tin khi `ue_id` không phải chủ của C-RNTI hoặc ngữ cảnh không có `ue_id`.
   - `_send_over_air`, `send_dl_information_transfer` raise `ConnectionError` khi không có `air_client`.
   - Hai chỗ thiếu event loop cho N2: `logger.error` + `coro.close()`.
4. **`emu5g/ue/rrc_conn.py`, `emu5g/ue/idle.py`:** không còn `send_callback`.
5. **Tuyệt đối không có mã viết riêng cho probe.** Không thuộc tính, bí danh hay nhánh nào thêm vào `emu5g/` để một probe của reviewer in kết quả mong muốn.

---

## 4. Kết quả Đo kiểm NGUYÊN VĂN (Verbatim Output)

Mọi lệnh chạy tuần tự, không song song; môi trường `$env:PYTHONIOENCODING='utf-8'`; trình thông dịch `review\.venv\Scripts\python.exe`.

### 4.1 Ba (03) lần chạy `pytest tests` đầy đủ (gồm test `slow`)


#### Lần 1:
```
> review\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider --durations=5
302 passed in 70.47s (0:01:10)
```

#### Lần 2:
```
> review\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider --durations=5
302 passed in 68.46s (0:01:08)
```

#### Lần 3:
```
> review\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider --durations=5
302 passed in 72.63s (0:01:12)
```

### 4.2 Ba (03) lần chạy `pytest tests -m "not slow"`

#### Lần 1:
```
> review\.venv\Scripts\python.exe -m pytest tests -m "not slow" -q -p no:cacheprovider
299 passed, 3 deselected in 50.36s
```

#### Lần 2:
```
> review\.venv\Scripts\python.exe -m pytest tests -m "not slow" -q -p no:cacheprovider
299 passed, 3 deselected in 55.58s
```

#### Lần 3:
```
> review\.venv\Scripts\python.exe -m pytest tests -m "not slow" -q -p no:cacheprovider
299 passed, 3 deselected in 54.43s
```

---

### 4.3 Probes Review 24 và các probe cũ

#### `review\t24_probes.py` (P165–P168)

```
> review\.venv\Scripts\python.exe review\t24_probes.py
[mạng] (state, C-RNTI) ue_1=('RRC_CONNECTED', 10), ue_2=('RRC_CONNECTED', 11); NAS gNB đã chuyển lên AMF: [('InitialUE', 10), ('InitialUE', 11)]
[P165] UE ue_2 gửi DL_DCCH_MESSAGE (ue_id=ue_1, C-RNTI 10) qua Air -> NAS tới UeNas của ue_1: []; gNB pci 2 gửi DL-DCCH ghi pci=1 cho ue_1 -> [] (đúng: [] và []; AirProcess chỉ nhận DL-DCCH từ gnb/enb và lấy pci theo thực thể gửi, như RAR/Msg4/BROADCAST đã làm)
[P166] UE ue_2 gửi UL_DCCH_MESSAGE với C-RNTI 10 của ue_1 -> gNB chuyển lên AMF: [] (đúng: []; AirProcess ghi ue_id = thực thể gửi như với Msg3, gNB so ue_id đó với ngữ cảnh của C-RNTI)
[P167] GnbRrcConnController không air_client: send_dl_information_transfer -> raise ConnectionError (đúng: raise như phía UE; Review 23 §4.2 chỉ yêu cầu phía UE, đây là mục mới)
Traceback (most recent call last):
  File "D:\InternViettel\Emu5G\review\t24_probes.py", line 141, in <module>
    u = UeRrcConnController(ue_id="u168", clock=LocalClock(), pci=1, seed=4, air_client=FakeAir(), send_callback=called.append)
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: UeRrcConnController.__init__() got an unexpected keyword argument 'send_callback'
```

*Ghi nhận:* P165 ra `[]` và `[]`, P166 ra `[]`, P167 raise `ConnectionError`, P168 `TypeError` (probe không bắt `TypeError` nên dừng tại đó, P169 không in; xem dòng "Probe/yêu cầu của reviewer mâu thuẫn" ở §2).

#### `review\t24_probe_loop.py` (P170)

```
> review\.venv\Scripts\python.exe review\t24_probe_loop.py
[P170] RAR rồi RAR lần hai (UE đã WAIT_MSG4, vd RAR cho lần thử lại của UE khác) [rrc]: ['RAR_MSG2->ok(WAIT_MSG4/WAIT_MSG4)', 'RAR_MSG2->ok(WAIT_MSG4/WAIT_MSG4)']
[P170] Msg4 tới khi MAC còn WAIT_RAR [rrc]: ['MSG4_RRC_SETUP->ok(WAIT_RAR/WAIT_RAR)']
[P170] RAR rồi RAR lần hai (UE đã WAIT_MSG4, vd RAR cho lần thử lại của UE khác) [mac]: ['RAR_MSG2->ok(WAIT_MSG4/WAIT_MSG4)', 'RAR_MSG2->ok(WAIT_MSG4/WAIT_MSG4)']
[P170] Msg4 tới khi MAC còn WAIT_RAR [mac]: ['MSG4_RRC_SETUP->ok(WAIT_RAR/WAIT_RAR)']
[P170] (đúng: không RecursionError; bản tin RACH tới sai state thì MAC bỏ và ghi log, không đẩy lên RRC để RRC đẩy ngược lại. Trên Air thật, AirClient gọi MAC trước, nên nhánh [mac] là đường test_6 gặp)
```

*Ghi nhận:* không còn `RecursionError` ở cả bốn dòng ([rrc] và [mac], RAR hai lần và Msg4 khi `WAIT_RAR`).

#### `review\t23_probes.py`

```
> review\.venv\Scripts\python.exe review\t23_probes.py
[P159] chưa UE nào làm RACH (không ai có C-RNTI); gNB gửi DL-DCCH không ue_id cho C-RNTI 21, 12, 31 -> UE tên ue_1/ue_2 nhận: {'ue_1': [], 'ue_2': []}; UE tên alpha/beta nhận: {'alpha': [], 'beta': []} (đúng: không UE nào nhận, ở cả hai bộ tên; định tuyến không được phụ thuộc tên thực thể)
[P160] hai UE ['ue_1', 'ue_2'] tranh chấp rồi cùng RRC_CONNECTED; chủ C-RNTI={10: 'ue_1', 17: 'ue_2'}; AirProcess._crnti_to_ue=không có bảng; DL-DCCH không ue_id cho từng C-RNTI -> socket nhận: {'ue_1': [], 'ue_2': []} (đúng: mỗi C-RNTI chỉ tới socket của chủ nó)
[P160] hai UE ['alpha', 'beta'] tranh chấp rồi cùng RRC_CONNECTED; chủ C-RNTI={17: 'alpha', 10: 'beta'}; AirProcess._crnti_to_ue=không có bảng; DL-DCCH không ue_id cho từng C-RNTI -> socket nhận: {'alpha': [], 'beta': []} (đúng: mỗi C-RNTI chỉ tới socket của chủ nó)
Traceback (most recent call last):
  File "D:\InternViettel\Emu5G\review\t23_probes.py", line 111, in <module>
    g._handle_air_message({"msg_type": "PRACH_MSG1", "pci": 1, "preamble_index": 23, "slot": 7})
  File "D:\InternViettel\Emu5G\emu5g\gnb\rrc_conn.py", line 82, in _handle_air_message
    self._send_over_air(rar)
  File "D:\InternViettel\Emu5G\emu5g\gnb\rrc_conn.py", line 93, in _send_over_air
    raise ConnectionError(f"gNB {self.cell_id}: no air_client; cannot send {msg.get('msg_type')}")
ConnectionError: gNB gnb1: no air_client; cannot send RAR_MSG2
```

*Ghi nhận:* P159, P160 đúng; dừng ở P161 dòng 111 vì `ConnectionError` (mâu thuẫn với Review 24 §4.3, xem §2). Phần còn lại của file này, chạy trên **bản sao** ngoài `review/` có bọc đúng một lời gọi bằng `try/except ConnectionError` (chỉ để thông tin, không thay cho probe thật):

```
> review\.venv\Scripts\python.exe <scratchpad>\t23_probes_copy.py
[P159] chưa UE nào làm RACH (không ai có C-RNTI); gNB gửi DL-DCCH không ue_id cho C-RNTI 21, 12, 31 -> UE tên ue_1/ue_2 nhận: {'ue_1': [], 'ue_2': []}; UE tên alpha/beta nhận: {'alpha': [], 'beta': []} (đúng: không UE nào nhận, ở cả hai bộ tên; định tuyến không được phụ thuộc tên thực thể)
[P160] hai UE ['ue_1', 'ue_2'] tranh chấp rồi cùng RRC_CONNECTED; chủ C-RNTI={17: 'ue_1', 10: 'ue_2'}; AirProcess._crnti_to_ue=không có bảng; DL-DCCH không ue_id cho từng C-RNTI -> socket nhận: {'ue_1': [], 'ue_2': []} (đúng: mỗi C-RNTI chỉ tới socket của chủ nó)
[P160] hai UE ['alpha', 'beta'] tranh chấp rồi cùng RRC_CONNECTED; chủ C-RNTI={17: 'alpha', 10: 'beta'}; AirProcess._crnti_to_ue=không có bảng; DL-DCCH không ue_id cho từng C-RNTI -> socket nhận: {'alpha': [], 'beta': []} (đúng: mỗi C-RNTI chỉ tới socket của chủ nó)
[P161-bản sao] raise ConnectionError
[P161] GnbRrcConnController: lớp có handle_msg1=False; đối tượng có handle_msg1=False; _handle_air_message gọi thuộc tính handle_msg1 của đối tượng: 0 lần (đúng: không còn handle_msg1 ở cả lớp lẫn đối tượng; Review 22 §4.2 Cách code 1 'hàm riêng, không công khai handle_msg1'; hồ sơ §1 khai 'xóa')
[P162] qua UeIdleController.start_rrc_setup rồi đổi UeRachController thành (77, 3) -> UeRrcConnController đọc (không có, không có); UeRrcConnController tạo trực tiếp có ra_response_window_ms: False (đúng: không có bản chép; Review 22 §4.1 Cách code 2 'Ai cần tham số RACH thì đọc ue.rach_controller.<tên>')
[P163] tạo UeRrcConnController không air_client, không có gì nghe 38400 -> (state, có socket, nối tới) = raise ValueError; có tiến trình lạ nghe 127.0.0.1:38400 -> raise ValueError; AirClient.send khi chưa connect -> raise ConnectionError (đúng: raise ở cả hai; Review 22 §4.2 Cách code 2, 3 'Chưa connect thì raise', 'raise nếu None hoặc sock is None. Bỏ khối tự tạo AirClient')
[P164] sau RAR (RRC, MAC)=('WAIT_MSG4', 'WAIT_MSG4'); MAC reset -> ('WAIT_MSG4', 'IDLE'); RRC nhận Msg4 -> MAC state=IDLE (đúng: MAC giữ IDLE; tầng RRC không đặt state của UeRachController)
```


#### `review\t22_probes.py` (Review 22)

```
> review\.venv\Scripts\python.exe review\t22_probes.py
[P151] không có AirProcess: start_rrc_setup(send_callback=tx) -> raise TypeError; bản tin qua send_callback: [] (đúng: raise, không bản tin nào đi; Review 21 §4.2 Cách code 1 'nhận air_client đã connect', Cách code 4 'bỏ send_callback trong AirClient.send')
[P152] AirClient.sock=None, có send_callback -> send() giao cho callback: 0 bản tin (đúng: 0; Air là đường duy nhất)
[P153] emu5g/ue/rrc_conn.py nối hai hằng chuỗi: []; GnbRrcConnController.handle_msg1 còn: False (đúng: [] và False; Review 21 §4.2 Cách code 2, 5)
[P154] t0=0: hai UE preamble 23 slot cùng lúc qua AirProcess; sau Msg2 (state, TC-RNTI)=[('RRC_CONNECTED', 10), ('BACKOFF', 10)]; số Msg1 gNB nhận=4; cuối (state, C-RNTI, thua tranh chấp, số lần phát lại)=[('RRC_CONNECTED', 10, False, 0), ('RRC_CONNECTED', 12, True, 2)] (đúng: cùng TC-RNTI sau Msg2; một UE thắng, UE kia thua, backoff theo BI rồi cả hai RRC_CONNECTED; Review 21 §4.2 Cách test)
[P154] t0=500: hai UE preamble 23 slot cùng lúc qua AirProcess; sau Msg2 (state, TC-RNTI)=[('BACKOFF', 10), ('RRC_CONNECTED', 10)]; số Msg1 gNB nhận=9; cuối (state, C-RNTI, thua tranh chấp, số lần phát lại)=[('RRC_CONNECTED', 17, True, 7), ('RRC_CONNECTED', 10, False, 0)] (đúng: cùng TC-RNTI sau Msg2; một UE thắng, UE kia thua, backoff theo BI rồi cả hai RRC_CONNECTED; Review 21 §4.2 Cách test)
[P155] AMF thật, UE im lặng 40 s giờ ảo: (t_ms, loại 5GMM) gNB nhận=[(0, '0x56'), (6000, '0x56'), (12000, '0x56'), (18000, '0x56'), (24000, '0x56')]; ngữ cảnh (state, t3560_count)=('5GMM-DEREGISTERED', 5); cảnh báo never awaited=[] (đúng: 0x56 năm lần ở ~0, 6000, 12000, 18000, 24000, rồi bỏ thủ tục; TS 24.501 §5.4.1.3.7 c; Review 21 §4.3 Cách test)
[P156] UeNas.send_ul_nas là coroutine, gọi từ luồng khác (luồng nhận Air) khi loop đang chạy -> số lần coroutine chạy: 1; cảnh báo: [] (đúng: 1, không cảnh báo; UeNas không giữ _loop nên rơi vào nhánh nuốt lỗi)
[P157] gNB gửi DL-DCCH (C-RNTI 11) không ghi ue_id -> UE nhận: {1: [], 2: []} (đúng: {1: [], 2: []} vì chưa UE nào làm RACH nên không ai có C-RNTI 11; không phát cho mọi UE; Review 23 sửa câu này, bản cũ ghi 'chỉ UE có C-RNTI 11' dễ hiểu lầm)
[P158] một UE qua AirProcess, Msg1 ở t=0: state sau 1.5 s thật = RRC_CONNECTED; (slot của Msg1 gNB nhận, slot trong RAR gNB gửi) = [(0, 0)] (đúng: RRC_CONNECTED ở mọi t; AirProcess khớp RAR theo (pci, slot, rapid), RAR của gNB phải mang slot của Msg1)
[P158] một UE qua AirProcess, Msg1 ở t=500: state sau 1.5 s thật = RRC_CONNECTED; (slot của Msg1 gNB nhận, slot trong RAR gNB gửi) = [(500, 500)] (đúng: RRC_CONNECTED ở mọi t; AirProcess khớp RAR theo (pci, slot, rapid), RAR của gNB phải mang slot của Msg1)
```

#### `review\t21_probes.py` (Review 21)

```
> review\.venv\Scripts\python.exe review\t21_probes.py
[P146] start_rrc_setup -> RRC_CONNECTED; lần gọi UeRachController/AirClient: {'start_rach': 1, '_transmit_msg1': 1, '_cancel_rar_window_timer': 2, '_handle_incoming_message': 2}; AirClient.sock=<object object at 0x000001F73FEECAE0>; bản tin qua send_callback: ['PRACH_MSG1', 'MSG3_RRC_SETUP_REQ', 'MSG4_RRC_SETUP', 'UL_DCCH_MESSAGE']; state của UeRachController=CONNECTED (đúng: RAR, Msg4 do UeRachController._handle_incoming_message xử lý qua AirClient đã connect tới AirProcess; UeRrcConnController không tự xử lý RAR_MSG2/MSG3, không gọi hàm riêng _transmit_msg1/_cancel_rar_window_timer của controller)
[P147] trong UeRrcConnController: [('msg_type == "RAR_MSG2"', 0), ('"MSG3_RRC_SETUP_REQ"', 0), ('def _start_backoff_retry', 0), ('def _on_rar_window_expired', 0), ('self.preamble_trans_max', 0), ('rach_controller._transmit_msg1', 0), ('rach_controller._cancel_rar_window_timer', 0), ('ra_response_window_ms', 0)] (đúng: 0 cho mọi mục; Review 20 §4.2 Cách code 1 'Xóa khối Msg1/RAR/Msg3/Msg4 ... _start_backoff_retry, _on_backoff_expired')
[P148] UeRrcConnController.ra_response_window_ms=không có, preamble_trans_max=không có; UeRachController (T0.2b) ra_response_window=10, preamble_trans_max=10 (đúng: một bộ tham số duy nhất, của UeRachController)
[P149] run_id mặc định (AMF lần 1, AMF lần 2, gNB, AmfAuth): ('24bdd5e2-727f-446a-be4b-85f513a654d6', 'a2fe7fdb-9066-4aba-8109-b8c4fb8332a2', 'c2513a95-bfe5-43c5-bb96-e2c3b0c9be04', '264a678f-816d-4bd3-bec5-835e7715b05f') (đúng: UUID mới cho mỗi lần chạy, PLAN §5; không gõ cứng)
[P150] AMF thật: Authentication Request đầu=1; sau 13 s giờ ảo (tick từ luồng khác như SimClock client), gNB nhận DL NAS (loại 5GMM): ['0x56', '0x56', '0x56'] (đúng: 0x56 ở t=0, 6000, 12000; TS 24.501 §5.4.1.3.7 b; P135 chỉ đúng với callback đồng bộ)
```

#### `review\t20_probes.py` (Review 20)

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
[P128] trace N2 của gNB (name, ts_sim_ms, run_id, src, l4.src): [('NGSetupRequest', 0, 'e310a7d6-1467-4f30-9f44-aed0756f55e3', 'gNB#1', '127.0.0.2:58092'), ('InitialUEMessage', 0, 'e310a7d6-1467-4f30-9f44-aed0756f55e3', 'gNB#1', '127.0.0.2:58092'), ('UplinkNASTransport', 0, 'e310a7d6-1467-4f30-9f44-aed0756f55e3', 'gNB#1', '127.0.0.2:58092')] (đúng: ts_sim_ms theo giờ ảo, run_id của lần chạy, src dạng gNB#1; PLAN §5)
[P129] AMF nhận InitialUEMessage (Registration Request), UDM/AUSF đang chạy -> số DownlinkNASTransport UE nhận trong 0.8 s: 1 (đúng sau T2.2a: 1 Authentication Request; AmfN2Server không gọi AmfAuthController)
[P130] UDM (RAND Test Set 1, SNN 5G:mnc001.mcc001.3gppnetwork.org): AMF trong AUTN=8000, MAC-A khớp tính độc lập=True, xresStar khớp=True, kausf khớp=True, SQN=000000000002 (đúng: 8000, True, True, True; TS 33.501 Annex A.2, A.4)
[P131] AUSF POST -> 201, Location=/nausf-auth/v1/ue-authentications/9a6faaf3-779d-4a32-8419-a4665fab76f0; hxresStar khớp=True; PUT -> AUTHENTICATION_SUCCESS, kseaf khớp=True; PUT lần 2 cùng ngữ cảnh -> HTTP 404 (đúng: 201, có Location, True, AUTHENTICATION_SUCCESS, True; xác nhận lần 2 không được trả lại K_SEAF)
[P132] USIM nhận AUTN MAC đúng nhưng AMF=0x0000 (bit tách = 0) -> NON_5G_AUTH_UNACCEPTABLE (đúng: không chấp nhận; TS 33.501 §6.1.3.2 bước 6: ME kiểm bit tách AMF; sai thì Authentication Failure cause #26 non-5G authentication unacceptable, TS 24.501 §5.4.1.3.7)
[P133] USIM SQN_MS=0x20, mạng gửi SQN=2^47 (nhảy 1.4e14) -> SYNCH_FAILURE (đúng: SYNCH_FAILURE khi SEQ - SEQ_MS > Δ, TS 33.102 Annex C.2.2; hướng dẫn T2.2b: 'không so <= thô', Δ ví dụ 2^28)
[P134] AMF nhận RES* sai -> handle_authentication_response=False; số NAS AMF gửi xuống UE (gồm Authentication Request)=2 (đúng: có thêm Authentication Reject (0x58), hướng dẫn T2.2a 'Ca biên'; REVIEW_REQUEST §2 ghi 'AMF gửi Authentication Reject')
[P135] UE1 Authentication Request ở t=0, UE2 ở t=1000; T3560 hết hạn ở: [6000, 7000, 12000, 13000, 18000, 19000, 24000, 25000]; tổng số NAS gửi trong 30 s: 10 (đúng: hết hạn ở 6000 và 7000, mỗi lần gửi lại Authentication Request, tối đa 4 lần mỗi UE; TS 24.501 §5.4.1.3.7 c)
[P136] UE báo Synch failure 5 lần liên tiếp (AUTS hợp lệ, SQN_MS=0) -> hành động AMF: ['RESYNCH_INITIATED', 'RESYNCH_INITIATED', 'AUTHENTICATION_REJECT', 'AUTHENTICATION_REJECT', 'AUTHENTICATION_REJECT'] (đúng: giới hạn số lần đồng bộ lại liên tiếp (ví dụ 2) rồi Authentication Reject; hướng dẫn T2.2b Bẫy bảo mật)
[P137] Registration Request SUCI Profile A -> AMF ctx.suci scheme_id=1, raw_hex='0100f1100000010123b; initiate_aka không override -> True, số NAS gửi=1 (đúng: True, 1; AMF chuyển SUCI Profile A cho AUSF/UDM, không gõ 'suci-0-001-01-0-0-0-')
[P138] AUTS hỏng 1 bit -> AUSF trả HTTP 403 (đúng: 403 từ UDM, AUSF chuyển lại)
[P139] vector C.4.3.1 tính lại độc lập (X25519, X9.63-KDF, AES-CTR, HMAC): {'pub': True, 'eph': True, 'z': True, 'ek': True, 'icb': True, 'mk': True, 'out': True}; scheme output dự án == vector: True; SIDF giải -> imsi-274012001002086 (đúng: mọi mục True, imsi-274012001002086)
[P140] tag sai 1 bit -> ValueError (SUCI MAC verification failed: integrity compromised); ciphertext sai 1 bit -> ValueError; số lần SIDF tạo AES khi tag sai: 0, sau đó với SUCI đúng: 1 (đúng: từ chối cả hai, 0 lần AES khi tag sai, 1 lần khi đúng; TS 33.501 C.3.3)
[P141] 100 lần SUCI Profile A cho MSIN 0000000001 -> SIDF giải đúng 100/100, số scheme output khác nhau 100 (đúng: 100/100, 100)
[P142] subscribers.yaml opc=cd63cb71954a9f4e48a5994e37a02baf; TS 35.208 Test Set 1: OP=cdc202d5..., OPc=cd63cb71954a9f4e48a5994e37a02baf (đúng: trường opc phải bằng OPc của Test Set 1 (cd63cb71...), không phải OP; hướng dẫn §0 mục 9 'chỉ dùng khóa thử của TS 35.208 Test Set 1')
```

#### `review\t20_tshark.py` (Review 20 (tshark))

```
> review\.venv\Scripts\python.exe review\t20_tshark.py
[P143] tshark NGAP (frame, ppid, crc, procCode, RAN id, AMF id, nRCellIdentity, msin, malformed, expert): ['1\t60\t1\t21\t\t\t\t\t\t', '2\t60\t1\t15\t7\t\t0x0000000123456789\t0000000001\t\t', '3\t60\t1\t4\t7\t1099511627775'] (đúng: ppid 60, CRC đúng, 21/15/4, RAN 7, AMF 1099511627775, cell 0x123456789, msin 0000000001, 0 malformed)
[P144] tshark luồng UE (frame, protocols, info, tx, selectedPLMN, malformed): ['1\texported_pdu:nr-rrc\tRRC Setup Request\t\t\t', '2\texported_pdu:nr-rrc:nas-5gs\tRRC Setup Complete, Registration request\t2\t1'] (đúng: RRCSetupComplete tx 2, selectedPLMN 1, 0 malformed; Registration request chỉ xuất hiện trong RRCSetupComplete, không thành khung riêng 'iface N1' vì UE chưa gửi nó trên N1)
[P145] tshark SBI (frame, ip.src, sport, ip.dst, dport, stream, info, time): ['1\t127.0.0.5\t58121\t127.0.0.8\t80\t0\tPOST /nausf-auth/v1/ue-authentications HTTP/1.1 , JSON (application/json)\t0.000000000', '2\t127.0.0.8\t58122\t127.0.0.9\t80\t1\tPOST /nudm-ueau/v1/imsi-001010000000001/security-information/generate-auth-data HTTP/1.1 , JSON (application/json)\t0.000000000', '3\t127.0.0.9\t80\t127.0.0.8\t58122\t1\tHTTP/1.1 200 OK , JSON (application/json)\t0.000000000', '4\t127.0.0.8\t80\t127.0.0.5\t58121\t0\tHTTP/1.1 201 Created , JSON (application/json)\t0.000000000'] (đúng: AMF->AUSF và AUSF->UDM dùng cổng nguồn tạm của client, response trả về đúng cổng đó và cùng tcp.stream; thời gian theo giờ ảo, đúng thứ tự: POST AUSF trước POST UDM, 200 UDM trước 201 AUSF)
[P145b] thứ tự sự kiện trace: [('POST ue-authentications', 'AMF', 0), ('POST generate-auth-data', 'AUSF', 0), ('HTTP/1.1 200 OK', 'UDM', 0), ('HTTP/1.1 201 Created', 'AUSF', 0)]
```

#### `review\t19_probes.py` (Review 19)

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

### 4.4 Đột biến Review 24 (`review\t24_mutations.py`)

```
> review\.venv\Scripts\python.exe review\t24_mutations.py
  [BẮT ĐƯỢC] Z1 UeRrcConnController nhận air_client chưa connect (bỏ kiểm sock) -> 1 failed, 43 passed in 10.95s  [test_32_ue_requires_connected_air_client]
  [BẮT ĐƯỢC] Z2 UeRrcConnController không raise khi thiếu air_client    -> 1 failed, 43 passed in 9.75s  [test_32_ue_requires_connected_air_client]
  [BẮT ĐƯỢC] Z3 AirClient.send chưa connect thì bỏ lặng lẽ              -> 1 failed, 44 passed in 9.82s  [test_33_air_client_send_before_connect_raises]
  [BẮT ĐƯỢC] Z4 AirProcess DL-DCCH bỏ so pci                            -> 1 failed, 40 passed in 7.66s  [test_29_air_dl_dcch_only_from_base_station_of_target_cell]
  [BẮT ĐƯỢC] Z5 AirProcess DL-DCCH bỏ so loại thực thể đích             -> 1 failed, 40 passed in 7.74s  [test_29_air_dl_dcch_only_from_base_station_of_target_cell]
  [BẮT ĐƯỢC] Z6 UL-DCCH (RRCSetupComplete) mang lại NAS rõ              -> 1 failed, 46 passed in 9.53s  [test_35_ul_dcch_messages_carry_only_pdcp_pdu]
  [BẮT ĐƯỢC] Z7 cả hai UL-DCCH (SetupComplete, ULInfoTransfer) mang lại NAS rõ -> 1 failed, 46 passed in 9.73s  [test_35_ul_dcch_messages_carry_only_pdcp_pdu]
  [BẮT ĐƯỢC] Z8 UE nhận DL-DCCH của C-RNTI khác                         -> 1 failed, 47 passed in 9.92s  [test_36_ue_discards_dl_dcch_for_other_c_rnti]
  [BẮT ĐƯỢC] Z9 gNB RAR lấy slot của Msg1 cộng 1                        -> 1 failed, 4 passed in 5.30s  [test_5_successful_4step_rach_rrc_connected_and_tshark]
  [BẮT ĐƯỢC] Z10 UE chuyển mọi bản tin không phải DCCH cho MAC          -> 1 failed, 33 passed in 6.09s  [test_27_other_message_types_do_not_loop_between_mac_and_rrc[BROADCAST-rrc]]
  Tổng: test bắt được 10/10 đột biến
```

*Ghi nhận:* Z1–Z10 bị bắt (10/10), gồm Z1–Z8 và Z10 mà Review 24 §3 báo lọt.

### 4.5 Đột biến Review 23 (`review\t23_mutations.py`)

```
> review\.venv\Scripts\python.exe review\t23_mutations.py
  [KHÔNG ÁP ĐƯỢC] Y1 (thử ngược) AirProcess bỏ đoán tên ue_{c_rnti % 10}
  [KHÔNG ÁP ĐƯỢC] Y2 (thử ngược) bỏ bí danh đối tượng handle_msg1
  [KHÔNG ÁP ĐƯỢC] Y3 (thử ngược) idle.py bỏ chép ra_response_window_ms/preamble_trans_max
  [KHÔNG ÁP ĐƯỢC] Y4 (thử ngược) RRC không ghi đè state của UeRachController
  [BẮT ĐƯỢC] Y5 RAR luôn slot 0 (lỗi Review 22)                         -> 1 failed, 4 passed in 5.35s  [test_5_successful_4step_rach_rrc_connected_and_tshark]
  [BẮT ĐƯỢC] Y6 gNB tự tính slot theo giờ của nó                        -> 1 failed, 18 passed in 8.88s  [test_19_gnb_uses_msg1_slot_not_local_time]
  [BẮT ĐƯỢC] Y7 AirProcess thiếu ue_id thì phát DL-DCCH cho mọi UE      -> 1 failed, 19 passed in 6.35s  [test_20_air_process_dl_dcch_without_ue_id_is_not_broadcast]
  [BẮT ĐƯỢC] Y8 UE chưa có C-RNTI vẫn nhận DL-DCCH                      -> 1 failed, 20 passed in 6.44s  [test_21_ue_without_c_rnti_discards_dl_dcch]
  [BẮT ĐƯỢC] Y9 gNB DL-DCCH bỏ ue_id                                    -> 1 failed, 15 passed in 6.13s  [test_16_two_ues_dl_information_transfer_isolation]
  [KHÔNG ÁP ĐƯỢC] Y10 AirProcess không ghi C-RNTI khi chuyển Msg4
  [BẮT ĐƯỢC] Y11 UE RRC không nhận bản tin khác từ UeRachController     -> 1 failed, 40 passed in 9.53s  [test_29_air_dl_dcch_only_from_base_station_of_target_cell]
  [BẮT ĐƯỢC] Y12 UeNas bỏ loop đã giữ                                   -> 1 failed, 7 passed in 5.07s  [test_8_ue_nas_coroutine_dispatch_from_background_thread]
  [BẮT ĐƯỢC] Y13 UeNas gọi coroutine từ luồng khác: bỏ coroutine        -> 1 failed, 7 passed in 5.31s  [test_8_ue_nas_coroutine_dispatch_from_background_thread]
  [KHÔNG ÁP ĐƯỢC] Y14 AirProcess ghi C-RNTI khi RAR cho UE đầu tiên thay vì cuối
  [BẮT ĐƯỢC] Y15 UeRachController không chuyển bản tin khác lên RRC     -> 1 failed, 31 passed in 6.78s  [test_26_stray_rach_message_not_sent_to_on_other_message[rrc]]
  [BẮT ĐƯỢC] Y16 T300 hết hạn không về RRC_IDLE                         -> 1 failed, 8 passed in 4.12s  [test_9_t300_timer_expiry_returns_to_idle]
  Tổng: test bắt được 10/16 đột biến (6 không áp được)
```

*Ghi nhận:* 10/16, 6 không áp được (mã đã xóa theo Review 23), khớp Review 24 §2.

### 4.6 Đột biến Review 22 (`review\t22_mutations.py`)

```
> review\.venv\Scripts\python.exe review\t22_mutations.py
  [BẮT ĐƯỢC] X1 RAR khác PCI vẫn nhận                                   -> 1 failed, 12 passed in 5.28s  [test_13_defensive_tc_rnti_and_pci_and_srb1]
  [BẮT ĐƯỢC] X2 RAR thiếu TC-RNTI vẫn nhận                              -> 1 failed, 16 passed in 5.64s  [test_17_rar_missing_tc_rnti_discarded]
  [BẮT ĐƯỢC] X3 Msg4 thiếu TC-RNTI vẫn nhận (P116)                      -> 1 failed, 17 passed in 5.42s  [test_18_msg4_missing_tc_rnti_discarded]
  [BẮT ĐƯỢC] X4 Msg4 TC-RNTI khác vẫn nhận                              -> 1 failed, 12 passed in 5.41s  [test_13_defensive_tc_rnti_and_pci_and_srb1]
  [BẮT ĐƯỢC] X5 UeRachController coi mọi CE khác rỗng là khớp           -> 1 failed, 5 passed in 9.08s  [test_6_contention_between_two_ues]
  [BẮT ĐƯỢC] X6 thua tranh chấp không backoff                           -> 1 failed, 5 passed in 7.58s  [test_6_contention_between_two_ues]
  [BẮT ĐƯỢC] X7 RRCReject bỏ waitTime trong PDU                         -> 1 failed, 7 passed in 3.71s  [test_8_rrc_reject_wait_time]
  [BẮT ĐƯỢC] X8 T300 hết hạn không reset UeRachController               -> 1 failed, 8 passed in 3.63s  [test_9_t300_timer_expiry_returns_to_idle]
  [BẮT ĐƯỢC] X9 AMF T3560 không gửi coroutine về loop                   -> 1 failed, 6 passed in 5.26s  [test_7_t3560_retransmissions_from_background_thread]
  [BẮT ĐƯỢC] X10 gNB TimeToWait timer không gửi về loop                 -> 1 failed, 6 passed in 6.72s  [test_7_ngsetup_failure_time_to_wait_retry_from_background_thread]
  [BẮT ĐƯỢC] X11 AMF client SBI bỏ IP nguồn 127.0.0.5                   -> 1 failed, 8 passed in 5.41s  [test_9_sbi_source_ips_ausf_and_udm]
  [BẮT ĐƯỢC] X12 AUSF client SBI bỏ IP nguồn 127.0.0.8                  -> 1 failed, 8 passed in 5.58s  [test_9_sbi_source_ips_ausf_and_udm]
  [BẮT ĐƯỢC] X13 AMF run_id gõ cứng r20                                 -> 1 failed, 7 passed in 7.19s  [test_8_amf_default_run_id_is_unique_uuid]
  [BẮT ĐƯỢC] X14 T3520 hết hạn không về DEREGISTERED                    -> 1 failed, 14 passed in 5.53s  [test_6_ue_nas_t3520_timer_lifecycle]
  [LỌT    ] X15 UE nhận RRCSetup không qua callback CE (bỏ verify_ce_callback) -> 53 passed in 10.17s
  [BẮT ĐƯỢC] X16 gNB bỏ BI trong RAR (luôn 0)                           -> 1 failed, 5 passed in 4.76s  [test_6_contention_between_two_ues]
  [BẮT ĐƯỢC] X17 (thay I1 t02f) Msg4 khác TC-RNTI vẫn nhận, test T0.2b  -> 1 failed, 14 passed in 3.68s  [test_ue_ignores_msg4_with_mismatched_tc_rnti]
  [BẮT ĐƯỢC] X18 (thay H8 t02e) UeRachController coi mọi Msg4 là thắng, test T0.2b -> 1 failed, 2 passed in 1.06s  [test_air_two_ue_rach_contention_and_backoff]
  Tổng: test bắt được 17/18 đột biến
```

*Ghi nhận:* 17/18, X15 lọt (đột biến tương đương theo Review 24 §4.4).

### 4.7 Đột biến Review 21 (`review\t21_mutations.py`)

```
> review\.venv\Scripts\python.exe review\t21_mutations.py
  [BẮT ĐƯỢC] W1 T3560 không bao giờ gửi lại                             -> 1 failed, 4 passed in 4.20s  [test_5_edge_case_t3560_timer_lifecycle]
  [BẮT ĐƯỢC] W2 USIM bỏ giới hạn Δ                                      -> 1 failed, 13 passed in 5.71s  [test_5_usim_separation_bit_and_sqn_checks]
  [BẮT ĐƯỢC] W3 bỏ giới hạn đồng bộ lại                                 -> 1 failed, 13 passed in 5.39s  [test_5_usim_separation_bit_and_sqn_checks]
  [BẮT ĐƯỢC] W4 AUSF giữ ngữ cảnh sau PUT                               -> 1 failed, 5 passed in 4.03s  [test_6_ausf_confirmation_single_use_context]
  [BẮT ĐƯỢC] W5 AMF bỏ so gNB trong UL NAS                              -> 1 failed, 5 passed in 6.54s  [test_6_r20_p124_to_p128_validation]
  [BẮT ĐƯỢC] W6 gNB không thử lại sau TimeToWait                        -> 1 failed, 5 passed in 5.74s  [test_6_r20_p124_to_p128_validation]
  [BẮT ĐƯỢC] W7 AMF bỏ kiểm PLMN NGSetup                                -> 1 failed, 3 passed in 3.93s  [test_4_defensive_and_edge_cases]
  [BẮT ĐƯỢC] W8 UE nhận Reject không vô hiệu USIM                       -> 1 failed, 19 passed in 11.53s  [test_2_e2e_mac_failure_causes_authentication_reject]
  [BẮT ĐƯỢC] W9 UE không chạy T3520                                     -> 1 failed, 14 passed in 5.47s  [test_6_ue_nas_t3520_timer_lifecycle]
  [BẮT ĐƯỢC] W10 gNB DLInformationTransfer bỏ PDCP                      -> 1 failed in 8.03s  [test_1_full_e2e_aka_success]
  [BẮT ĐƯỢC] W11 RES* sai: AMF không gửi Reject                         -> 1 failed, 3 passed in 3.91s  [test_4_edge_case_res_star_mismatch_reject]
  [BẮT ĐƯỢC] W12 USIM bỏ kiểm bit tách                                  -> 1 failed, 13 passed in 5.27s  [test_5_usim_separation_bit_and_sqn_checks]
  [BẮT ĐƯỢC] W13 (thay U1) UE bỏ kiểm CE trong Msg4                     -> 1 failed, 5 passed in 6.52s  [test_6_contention_between_two_ues]
  Tổng: test bắt được 13/13 đột biến
```

### 4.8 Đột biến Review 20 (`review\t20_mutations.py`)

```
> review\.venv\Scripts\python.exe review\t20_mutations.py
  [KHÔNG ÁP ĐƯỢC] V1 UE thua tranh chấp không gửi lại Msg1
  [KHÔNG ÁP ĐƯỢC] V2 backoff bỏ BI của RAR (luôn 0 ms)
  [BẮT ĐƯỢC] V3 UE không kiểm SRB1 trong RRCSetup                       -> 1 failed, 12 passed in 3.58s
  [BẮT ĐƯỢC] V4 SIB1 t300 bị bỏ, dùng ms1000                            -> 1 failed, 13 passed in 3.84s
  [BẮT ĐƯỢC] V5 collector đóng CE với RNTI type RA (2)                  -> 1 failed, 4 passed in 2.75s
  [BẮT ĐƯỢC] V6 RRCSetupComplete luôn tx=1                              -> 1 failed, 55 passed in 9.16s
  [BẮT ĐƯỢC] V7 registeredAMF có cả khi chưa có GUTI                    -> 1 failed, 2 passed in 3.92s
  [BẮT ĐƯỢC] V8 T3510 15 s -> 10 s                                      -> 1 failed, 3 passed in 2.29s
  [BẮT ĐƯỢC] V9 UE gửi RRCSetupComplete không qua PDCP                  -> 1 failed, 2 passed in 4.00s
  [BẮT ĐƯỢC] V10 gNB bỏ giới hạn 9000 byte dedicatedNAS                 -> 1 failed, 4 passed in 2.21s
  [BẮT ĐƯỢC] V11 Registration Request bỏ 128-5G-IA2                     -> 1 failed in 3.01s
  [BẮT ĐƯỢC] V12 Registration Request ngKSI 7 -> 0                      -> 1 failed, 5 passed in 2.44s
  [BẮT ĐƯỢC] V13 AMF bỏ kiểm TAC trong NGSetup                          -> 1 failed, 3 passed in 4.16s
  [BẮT ĐƯỢC] V14 AMF nhận N2 từ IP lạ                                   -> 1 failed, 3 passed in 5.12s
  [BẮT ĐƯỢC] V15 gNB gửi InitialUE trước khi NGSetup xong               -> 1 failed, 4 passed in 4.20s
  [BẮT ĐƯỢC] V16 bỏ giới hạn kích thước khung                           -> 1 failed, 3 passed in 4.25s
  [BẮT ĐƯỢC] V17 AMF nhận UL NAS với AMF-UE-NGAP-ID lạ                  -> 1 failed, 3 passed in 4.16s
  [BẮT ĐƯỢC] V18 InitialUE luôn mo-Data                                 -> 1 failed, 1 passed in 3.87s
  [BẮT ĐƯỢC] V19 HXRES* lấy 16 byte đầu (AUSF và AMF)                   -> 1 failed, 1 passed in 3.10s
  [BẮT ĐƯỢC] V20 AUSF bỏ so RES* với XRES*                              -> 1 failed, 3 passed in 3.72s
  [BẮT ĐƯỢC] V21 K_SEAF FC 0x6C -> 0x6D                                 -> 1 failed in 2.94s
  [BẮT ĐƯỢC] V22 SNN MNC 2 chữ số                                       -> 1 failed in 3.22s
  [BẮT ĐƯỢC] V23 UDM AMF field 8000 -> 0000 (bit tách 0)                -> 1 failed, 1 passed in 3.03s
  [BẮT ĐƯỢC] V24 T3560 6 s -> 60 s                                      -> 1 failed, 4 passed in 3.99s
  [BẮT ĐƯỢC] V25 Authentication Request giữ ngKSI 7                     -> 1 failed, 1 passed in 2.98s
  [BẮT ĐƯỢC] V26 USIM nhận SQN = SQN_MS (phát lại)                      -> 1 failed, 13 passed in 5.48s
  [BẮT ĐƯỢC] V27 AMF* = 8000 ở cả USIM và UDM                           -> 1 failed, 11 passed in 5.52s
  [BẮT ĐƯỢC] V28 AUTS dùng AK (f5) thay AK* (f5*) ở cả hai phía         -> 1 failed, 11 passed in 5.48s
  [BẮT ĐƯỢC] V29 UDM bỏ kiểm MAC-S                                      -> 1 failed, 12 passed in 5.58s
  [BẮT ĐƯỢC] V30 UDM không đặt SQN_HE = SQN_MS                          -> 1 failed, 11 passed in 5.39s
  [BẮT ĐƯỢC] V31 MAC failure với SUCI -> Identity Request               -> 1 failed, 10 passed in 5.48s
  [BẮT ĐƯỢC] V32 X9.63-KDF counter bắt đầu 0                            -> 1 failed, 15 passed in 5.37s
  [BẮT ĐƯỢC] V33 tag ECIES tính trên eph_pub || ciphertext (cả hai phía) -> 1 failed, 15 passed in 5.37s
  [BẮT ĐƯỢC] V34 SIDF bỏ kiểm tag                                       -> 1 failed, 16 passed in 5.37s
  [BẮT ĐƯỢC] V35 khóa tạm ECIES cố định                                 -> 1 failed, 15 passed in 5.42s
  [BẮT ĐƯỢC] V36 BCD số lẻ đệm 0 thay F                                 -> 1 failed, 15 passed in 5.28s
  [BẮT ĐƯỢC] V37 đóng cửa sổ không đánh giá lại (giữ mọi ứng viên)      -> 1 failed, 26 passed in 5.03s
  [BẮT ĐƯỢC] V38 cell trượt trong cửa sổ không bị xóa                   -> 1 failed, 25 passed in 4.87s
  [BẮT ĐƯỢC] V39 P115: bỏ cả xóa khi barred lẫn đánh giá lại            -> 1 failed, 25 passed in 4.87s
  Tổng: test bắt được 37/39 đột biến (2 không áp được)
```

*Ghi nhận:* 37/39, V1 và V2 không áp được; khớp Review 24 §2. Lần chạy đầu (trước khi sửa `test_t1_2::test_5`) ra 36/39 với V10 lọt; xem §2.

### 4.9 Đột biến mới của tôi cho §4.1 và §4.2 (kiểm tra test mới có giữ được hành vi)

Chạy trên bản sao trong thư mục tạm, không nằm trong `review/`, bằng một script ngắn của session (không commit). Bản `air.py` cũ (`31b797b`) thay cho bản mới, chỉ chạy `test_22`–`test_28`:

```
> (bản sao) git show 31b797b:emu5g/radio/air.py > emu5g/radio/air.py; pytest tests/test_t1_1_rach_rrc_setup.py -k "test_22 or ... or test_28"
FAILED tests/test_t1_1_rach_rrc_setup.py::test_22_second_rar_in_wait_msg4_is_dropped[rrc]
FAILED tests/test_t1_1_rach_rrc_setup.py::test_22_second_rar_in_wait_msg4_is_dropped[mac]
FAILED tests/test_t1_1_rach_rrc_setup.py::test_23_rar_in_backoff_is_dropped[rrc]
FAILED tests/test_t1_1_rach_rrc_setup.py::test_23_rar_in_backoff_is_dropped[mac]
FAILED tests/test_t1_1_rach_rrc_setup.py::test_24_rar_and_duplicate_msg4_when_rrc_connected_are_dropped[rrc]
FAILED tests/test_t1_1_rach_rrc_setup.py::test_24_rar_and_duplicate_msg4_when_rrc_connected_are_dropped[mac]
FAILED tests/test_t1_1_rach_rrc_setup.py::test_25_msg4_in_wait_rar_is_dropped[reject-rrc]
FAILED tests/test_t1_1_rach_rrc_setup.py::test_25_msg4_in_wait_rar_is_dropped[reject-mac]
FAILED tests/test_t1_1_rach_rrc_setup.py::test_26_stray_rach_message_not_sent_to_on_other_message[rrc]
FAILED tests/test_t1_1_rach_rrc_setup.py::test_26_stray_rach_message_not_sent_to_on_other_message[mac]
FAILED tests/test_t1_1_rach_rrc_setup.py::test_28_duplicate_rar_over_air_process_reaches_rrc_connected
11 failed, 8 passed, 31 deselected in 2.86s
```

Đột biến cho §4.2 (mỗi dòng một đột biến, chỉ chạy `tests/test_t1_1_rach_rrc_setup.py`), kết quả của lần chạy cuối:

```
CAUGHT DL no sender type | FAILED tests/test_t1_1_rach_rrc_setup.py::test_29_air_dl_dcch_only_from_base_station_of_target_cell ; 1 failed, 40 passed in 5.94s
CAUGHT DL pci from msg | FAILED tests/test_t1_1_rach_rrc_setup.py::test_29_air_dl_dcch_only_from_base_station_of_target_cell ; 1 failed, 40 passed in 6.47s
CAUGHT DL no pci compare | FAILED tests/test_t1_1_rach_rrc_setup.py::test_29_air_dl_dcch_only_from_base_station_of_target_cell ; 1 failed, 40 passed in 6.05s
CAUGHT DL no ue type | FAILED tests/test_t1_1_rach_rrc_setup.py::test_29_air_dl_dcch_only_from_base_station_of_target_cell ; 1 failed, 40 passed in 6.05s
CAUGHT UL no sender type | FAILED tests/test_t1_1_rach_rrc_setup.py::test_30_air_ul_dcch_only_from_ue_with_sender_identity ; 1 failed, 41 passed in 7.14s
CAUGHT UL no ue_id overwrite | FAILED tests/test_t1_1_rach_rrc_setup.py::test_30_air_ul_dcch_only_from_ue_with_sender_identity ; 1 failed, 41 passed in 8.66s
CAUGHT UL no pci overwrite | FAILED tests/test_t1_1_rach_rrc_setup.py::test_30_air_ul_dcch_only_from_ue_with_sender_identity ; 1 failed, 41 passed in 10.15s
CAUGHT gNB no ue_id check | FAILED tests/test_t1_1_rach_rrc_setup.py::test_30_air_ul_dcch_only_from_ue_with_sender_identity ; 1 failed, 41 passed in 7.79s
CAUGHT gNB missing ctx ue_id allowed | FAILED tests/test_t1_1_rach_rrc_setup.py::test_31_gnb_ul_dcch_requires_ue_id_to_match_c_rnti_owner ; 1 failed, 42 passed in 8.31s
```

---

### 4.10 Danh sách Mọi Lệnh Git Đã Chạy Trong Phiên Review 24

```bash
# 1. Commit 1: fix(rach): bo vong de quy MAC-RRC (§4.1)
git add emu5g/radio/air.py tests/test_t1_1_rach_rrc_setup.py
git commit -m "fix(rach): bo vong de quy MAC-RRC"

# 2. Commit 2: fix(air): kiem thuc the gui DCCH (§4.2)
git add emu5g/radio/air.py emu5g/gnb/rrc_conn.py tests/test_t1_1_rach_rrc_setup.py
git commit -m "fix(air): kiem thuc the gui DCCH"

# 3. Commit 3: test: Air bat buoc, bo send_callback (§4.3)
git add emu5g/gnb/rrc_conn.py emu5g/ue/idle.py emu5g/ue/rrc_conn.py tests/test_t1_1_rach_rrc_setup.py
git commit -m "test: Air bat buoc, bo send_callback"
git add tests/test_t1_2_rrc_setup_complete.py
git commit --amend --no-edit

# 4. Commit 4: docs: ho so nghiem thu Review 24 (§4.4)
git add REVIEW_REQUEST.md
git commit -m "docs: ho so nghiem thu Review 24"
```

*Cam kết tuân thủ:*
- Không chạy `git checkout -- .`, `git restore .`, `git reset --hard`, `git stash`, `git clean`. Một lần tôi đưa `tests/test_t1_2_rrc_setup_complete.py` về bản `HEAD` bằng `git show HEAD:<file> > <file>` sau khi một lần sửa bằng Python ghi nhầm xuống dòng và làm diff phình lên; sau đó áp lại sửa đúng cách. File chỉ khác `HEAD` ở đúng các dòng sửa.
- Không chỉnh sửa hay `git add` `review/`, `REVIEW_LOG.md`, `SPEC*`, `PLAN*`, `TASKS*`, `COVERAGE*`.
- Không `git push`. Dừng sau commit 4 để chờ Review 25.

---

### 4.11 Lịch sử Git Gần nhất (`git log --oneline -7`)

```
(commit 4, chính hồ sơ này, thêm vào ngay sau lệnh dưới)
> git log --oneline -7
2b6e24d test: Air bat buoc, bo send_callback
65833cf fix(air): kiem thuc the gui DCCH
3f312ee fix(rach): bo vong de quy MAC-RRC
31b797b docs(review): Review 23, 24 va script do t23, t24
74694aa docs: ho so nghiem thu Review 23
63240eb fix(rrc): T1.1 Air bat buoc, AirProcess khong doan UE
bfed140 fix: bo ma viet cho probe
```

---

### 4.12 Trạng thái Working Tree (`git status`)

```
> git status --short   (trước khi commit 4)
 M REVIEW_REQUEST.md

Sau commit 4: working tree sạch, nhánh main ahead origin, chưa push.
```

### 4.13 Toàn vẹn các file của reviewer

```
> git diff 31b797b HEAD --stat -- REVIEW_LOG.md review/ SPEC.md PLAN.md TASKS.md COVERAGE.md
(rỗng)

> (Get-Content REVIEW_LOG.md | Measure-Object -Line).Lines
5484
```

`REVIEW_LOG.md` còn nguyên 5484 dòng, đủ Review 1–24.
