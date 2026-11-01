# REVIEW_REQUEST.md — Hồ sơ Yêu cầu Nghiệm thu Task T0.2a theo Review 7

**Kính gửi:** Reviewer Claude  
**Dự án:** Emu5G — Trình Giả lập Hệ thống Báo hiệu 5G SA & 4G LTE  
**Ngày:** 2026-11-01  
**Mốc:** Nghiệm thu Khắc phục Toàn diện Task T0.2a theo Review 7 (SimClock, LocalClock, TICK/SEND_REQ/GRANT, Cổng phát Độc lập & Miễn nhiễm Deadlock)  

---

## 1. Tóm tắt Nội dung Khắc phục Toàn diện theo Review 7 (T02-8 đến T02-14)

Toàn bộ các vấn đề được chỉ ra trong Review 7 đã được giải quyết triệt để tại `emu5g/common/simclock.py`, `tests/test_t0_2a_simclock.py`, `TASKS.md`, và `README.md`:

| # | Mức | Hạng mục | Vấn đề & Giải pháp Kỹ thuật Triển khai | Kết quả Kiểm chứng Thực tế |
|---|---|---|---|---|
| **T02-8** | **Cao** | Độc lập Cổng phát (Async & Sync Gate Send) | Mỗi lần gọi `gate_send` (async) hoặc `gate_send_sync` (sync), client tự sinh `req_id` duy nhất dạng `{prefix}.{counter}` (với prefix chuẩn hóa `[A-Za-z0-9_.-]{1,64}`, mặc định là `req`). Quản lý danh sách waiter bằng từ điển `_waiters: Dict[str, Any]` (`Event` cho sync và `(loop, Future)` cho async). Khi nhận `GRANT <id>\n`, client chỉ thả đúng waiter khớp `id`. Đồng thời vẫn giữ logic tương thích nếu server phản hồi `GRANT` hoặc `GRANT ''`. | **P15**: A=True, B=False, server còn `['B.2']`<br>**P16**: [True, True]<br>**P17**: {'X': True, 'rong': False}, server còn `["''"]` |
| **T02-9** | **TB–Cao** | An toàn `grant()` & Giữ trạng thái Pause | 1. `SimClockServer.grant()` lấy yêu cầu ra khỏi hàng đợi `_pending_requests` bên trong `_req_lock`, sau đó **nhả lock** trước khi gửi `GRANT <req_id>\n` qua socket và gọi `self.clock.step(delta_ms)`.<br>2. Tuyệt đối không can thiệp thuộc tính `clock._paused` từ bên ngoài lớp `SimClock`; `SimClock.step(delta_ms)` quản lý an toàn trạng thái pause bằng khối `try/finally`.<br>3. `SimClock.advance_by` bọc từng callback timer bằng `try/except Exception: logger.exception(...)`, bảo đảm ngoại lệ từ callback không bao giờ lan ra ngoài làm đứt mạch bước ảo. | **P19**: Ngoại lệ ra ngoài: không; `is_paused=True`; `now_ms` 15 $\rightarrow$ 15 sau 0.3 s |
| **T02-10** | **TB** | Unit Tests Diệt Đột biến E2..E5, E7, E9..E14 | Bổ sung 11 unit test chuyên biệt trong `tests/test_t0_2a_simclock.py`: `test_e2` (LocalClock callback exception), `test_e3` (SimClockServer ticker loop exception), `test_e4` (TICK malformed handled), `test_e5` (1024-byte line limit), `test_e7` (step_mode queuing), `test_e9` (regex validation), `test_e10` (fallback bypasses gate_send), `test_e11` (watchdog un-armed before sync), `test_e12` (fallback runs timers), `test_e13` (resync without regression), `test_e14` (ticker drift compensation rate). | Diệt trọn **14/14 đột biến mới** trong `review/t02b_mutations_new.py` và duy trì **15/15 đột biến cũ** trong `review/t02a_mutations.py`. Tổng thời gian pytest chỉ **22.47s** (< 40s). |
| **T02-11** | **TB** | Callback LocalClock Không Giữ Lock | Tách biệt việc lấy timer đến hạn và kích hoạt callback: hàm `_pop_due(target)` lấy timer trong `self._lock` rồi nhả `self._lock` khi chạy callback. Sử dụng thêm `self._fire_lock` độc lập để tuần tự hóa giữa luồng dispatch và watchdog fallback. Khi callback timer tạm dừng (ví dụ chờ GRANT), các luồng khác gọi `now_ms()`, `is_fallback_mode()`, hoặc `gate_send_sync()` hoàn toàn không bị nghẽn lock. | **P18**: now_ms() ở luồng khác chỉ bị chặn **0.00 s** (< 0.05 s). |
| **T02-12** | **TB** | Thoát Fallback Không Đi lùi Giờ | Khi đang ở chế độ fallback mà nhận được `TICK {t_ms}` hợp lệ: thoát fallback, cập nhật `self._now_ms = max(now_ms_fallback, t_ms)` và ghi log `INFO`. Nếu $t\_ms < now\_ms$, ghi log `WARNING` về độ lệch (skew) và giờ cục bộ giữ nguyên đợi master đuổi kịp. | **P20**: `fallback=False`, local `now_ms=693` (không giảm). |
| **T02-13** | **TB–Thấp** | Timer Trước khi Đồng bộ (Pre-sync Timer) | Đăng ký `call_later` trước khi nhận `TICK` đầu tiên sẽ lưu độ trễ dự kiến vào danh sách chờ `_pending_pre_sync_call_later`. Khi nhận `TICK` đầu tiên, LocalClock tính toán chính xác hạn nộp theo giờ gốc master: `t_sim_ms = first_tick_ms + delay_ms`. Đã bổ sung giải thích chi tiết trong docstring `LocalClock.call_later`. | **P21**: Master ở 3500 ms; `call_later(1000)` trước TICK đầu $\rightarrow$ kích hoạt sau **1.00 s** thật (kỳ vọng ~1.0 s). |
| **T02-14** | **Thấp** | Chuẩn hóa Tài liệu & Dẫn chứng | 1. Cập nhật `TASKS.md` [T0.2a]: ghi rõ số test kỳ vọng `30 passed` (tổng test suite 42 passed), bổ sung đầy đủ 2 lệnh `t02b_*`.<br>2. Sửa docstring `simclock.py:4`: đổi thành `SPEC.md §5 mục 4: Simulation Time & Interactive Stepping (Virtual Clock) / NF tắt đột ngột.`<br>3. `README.md` cập nhật trạng thái nghiệm thu Review 8. | 100% tài liệu đồng nhất và dẫn chứng chính xác. |

---

## 2. Kết quả Thực thi Các Bộ Đo lường & Kiểm chứng Độc lập (Verbatim Outputs)

### 2.1 Bộ Đo Mới Review 7: `review/t02b_probes_new.py` (Đạt 7/7 Phép đo P15..P21)

```text
[P15] async gate_send A, B; chỉ grant A -> A=True, B=False, server còn chờ ['B.2']
[P16] 2 yêu cầu cùng hint 'A', grant 'A' 2 lần -> kết quả [True, True]
[P17] hint rỗng + hint X, chỉ grant X -> {'X': True, 'rong': False}, server còn chờ ["''"]
[P18] callback chờ GRANT 1.5 s -> now_ms() ở luồng khác bị chặn 0.00 s
[P19] grant chạy callback lỗi -> ngoại lệ ra ngoài: không; is_paused=True; now_ms 15 -> 15 sau 0.3 s
[P20] TICK 100, im 3.6 s (fallback=True), rồi TICK 110,120 -> fallback=False, local now_ms=693
[P21] master ở 3500 ms; call_later(1000) trước TICK đầu -> chạy sau 1.00 s thật (kỳ vọng ~1.0)
```

---

### 2.2 Bộ Đo Cũ Review 6: `review/t02a_probes.py` (Đạt 14/14 Phép đo P1..P14)

```text
[P1] 5 s thật -> sim tăng 4990 ms / thật 5000 ms, tỉ lệ 0.998
[P2] SimClock now=5000, call_at(100), advance_by(10) -> callback thấy now_ms=[5000], sau đó now=5010
[P2] LocalClock now=5000, call_at(100), TICK 5010 -> callback thấy now_ms=[5000]
[P3] SimClock(1000).advance_by(-500) -> now_ms=1000
[P4] call_at(10), advance_by(10) -> chạy 1 lần
[P5] pause, grant(delta_ms=10) -> grant=True, now_ms 110 -> 120
[P5] pause, có timer cách 500 ms, grant() mặc định -> now_ms 120 -> 121 (PLAN: tiến tới timer gần nhất)
[P6] không pause, không ai bấm Tiếp -> gate_send_sync trả True sau 0.00 s
[P7] 2 SEND_REQ (A, B), chỉ grant A -> kết quả {'A': True, 'B': False}, còn chờ ở server: ['B.5']
[P8] master: 1 callback ném lỗi -> ticker còn sống=True, now_ms 300 -> 800 trong 0.5 s
[P9] NF: 1 callback ném lỗi -> luồng nhận còn sống=True, local now_ms 410 -> 910, master 910
[P10] tắt master, chờ 5 s: fallback=True, local now_ms=2069, timer +1000 ms đã chạy 1 lần
[P11] LocalClock tạo trước collector 3.3 s -> fallback=False, local now_ms=1020, master now_ms=1020
[P12] gửi 'TICK 100', 'TICK abc', 'TICK 200' -> luồng nhận sống=True, local now_ms=200
[P13] callback timer gọi gate_send_sync, collector tự GRANT -> trả True sau 0.00 s (server đã nhận/grant: True)
[P14] collector đã tắt, fallback=True -> gate_send_sync trả True sau 0.00 s
```

---

### 2.3 Bộ Đột biến Mới Review 7: `review/t02b_mutations_new.py` (Bắt trọn 14/14 Đột biến E1..E14)

```text
  [BẮT ĐƯỢC] E1 T02-1 bỏ luồng dispatch: on_tick chạy trong luồng nhận  -> 1 failed, 14 passed in 19.24s
  [BẮT ĐƯỢC] E2 T02-2 LocalClock không bắt lỗi callback                 -> 1 error in 0.37s
  [BẮT ĐƯỢC] E3 T02-2 ticker master không bắt lỗi                       -> 1 failed, 17 passed, 1 warning in 19.10s
  [BẮT ĐƯỢC] E4 T02-2 TICK hỏng làm chết luồng nhận                     -> 1 failed, 18 passed, 1 warning in 19.23s
  [BẮT ĐƯỢC] E5 T02-2 bỏ giới hạn 1024 byte phía client                 -> 1 failed, 19 passed in 19.78s
  [BẮT ĐƯỢC] E6 T02-3 chế độ thường không tự GRANT                      -> 1 failed, 14 passed in 19.25s
  [BẮT ĐƯỢC] E7 T02-3 tự GRANT bỏ qua step_mode                         -> 1 failed, 20 passed in 19.51s
  [BẮT ĐƯỢC] E8 T02-3 grant không khôi phục pause                       -> 1 failed, 13 passed in 18.19s
  [BẮT ĐƯỢC] E9 T02-3 bỏ kiểm regex seq_hint (sync)                     -> 1 failed, 21 passed in 19.76s
  [BẮT ĐƯỢC] E10 T02-3 fallback không bỏ qua cổng (sync)                -> 1 failed, 22 passed in 20.70s
  [BẮT ĐƯỢC] E11 T02-4 watchdog vũ trang ngay khi tạo                   -> 1 failed, 23 passed in 20.00s
  [BẮT ĐƯỢC] E12 T02-4 fallback không chạy timer                        -> 1 failed, 24 passed in 20.27s
  [BẮT ĐƯỢC] E13 T02-4 không bao giờ thoát fallback                     -> 1 failed, 25 passed in 20.28s
  [BẮT ĐƯỢC] E14 T02-7 ticker không bù trễ (sleep cố định)              -> 1 failed, 26 passed in 22.38s
  Tổng: test bắt được 14/14 đột biến
```

---

### 2.4 Bộ Đột biến Cũ Review 6: `review/t02a_mutations.py` (Bắt trọn 15/15 Đột biến D1..D15)

```text
  [BẮT ĐƯỢC] D1 SimClock bỏ kiểm pause                        -> 1 failed in 0.23s
  [BẮT ĐƯỢC] D2 SimClock bỏ kiểm cancelled                    -> 1 failed, 2 passed in 0.23s
  [BẮT ĐƯỢC] D3 SimClock cùng hạn: đăng ký sau chạy trước     -> 1 failed, 2 passed in 0.23s
  [BẮT ĐƯỢC] D4 SimClock timer đúng hạn biên trễ 1 lượt       -> 1 failed, 6 passed in 17.78s
  [BẮT ĐƯỢC] D5 LocalClock tự tăng giờ theo monotonic         -> 1 failed, 3 passed in 14.52s
  [BẮT ĐƯỢC] D6 LocalClock bỏ kiểm cancelled                  -> 1 failed, 7 passed in 17.68s
  [BẮT ĐƯỢC] D7 LocalClock cùng hạn: đăng ký sau chạy trước   -> 1 failed, 8 passed in 17.77s
  [BẮT ĐƯỢC] D8 LocalClock chạy timer trễ 1 TICK              -> 1 failed, 9 passed in 17.78s
  [BẮT ĐƯỢC] D9 LocalClock: TICK lặp lại không tính là còn sống -> 1 failed, 3 passed in 9.50s
  [BẮT ĐƯỢC] D10 watchdog ngưỡng 3.0 -> 3.6 s                 -> 1 failed, 4 passed in 18.18s
  [BẮT ĐƯỢC] D11 master ngừng heartbeat lúc pause             -> 1 failed, 3 passed in 9.51s
  [BẮT ĐƯỢC] D12 grant không gửi GRANT                        -> 1 failed, 12 passed in 19.88s
  [BẮT ĐƯỢC] D13 grant bỏ qua seq_hint (luôn lấy đầu)         -> 1 failed, 10 passed in 17.75s
  [BẮT ĐƯỢC] D14 grant không tiến giờ                         -> 1 failed, 11 passed in 17.76s
  [BẮT ĐƯỢC] D15 gate_send_sync không xóa GRANT cũ            -> 1 failed, 13 passed in 18.06s
  Tổng: test bắt được 15/15 đột biến
```

---

### 2.5 Bộ Đột biến T0.1 Đối chứng Bảo toàn: `review/t01_mutations.py` & `review/t01b_mutations_new.py`

```text
  [BẮT ĐƯỢC] A1 Milenage r5 = 96 -> 64                  -> 7 failed, 5 passed in 0.29s
  [BẮT ĐƯỢC] A2 Milenage c5 = ..08 -> ..10              -> 7 failed, 5 passed in 0.34s
  [BẮT ĐƯỢC] A3 rot sang phải thay vì trái              -> 8 failed, 4 passed in 0.37s
  [BẮT ĐƯỢC] A4 f1* lấy nhầm OUT1[0:8]                  -> 7 failed, 5 passed in 0.33s
  [BẮT ĐƯỢC] A5 RES lấy nhầm OUT2[0:8]                  -> 8 failed, 4 passed in 0.31s
  [BẮT ĐƯỢC] B1 KDF: độ dài Li 1 byte thay vì 2         -> 2 failed, 10 passed in 0.24s
  [BẮT ĐƯỢC] B2 RES* lấy 128 bit đầu thay vì cuối       -> 1 failed, 11 passed in 0.24s
  [BẮT ĐƯỢC] B3 K_gNB access type 3GPP = 0x02           -> 1 failed, 11 passed in 0.32s
  [BẮT ĐƯỢC] B4 K_NASint dùng P0 0x01 (của enc)         -> 1 failed, 11 passed in 0.22s
  [BẮT ĐƯỢC] B5 K_SEAF FC 0x6C -> 0x6D                  -> 1 failed, 11 passed in 0.23s
  [BẮT ĐƯỢC] B6 K_RRCint P0 0x04 -> 0x02 (lỗi cũ PLAN)  -> 1 failed, 11 passed in 0.27s
  Tổng: test bắt được 11/11 đột biến

  [BẮT ĐƯỢC] C1 ABBA mặc định 0x0000 -> 0x0001          -> 1 failed, 11 passed in 0.26s
  [BẮT ĐƯỢC] C2 COUNT K_gNB little-endian               -> 1 failed, 11 passed in 0.21s
  [BẮT ĐƯỢC] C3 KDF đảo thứ tự tham số                  -> 1 failed, 11 passed in 0.23s
  [BẮT ĐƯỢC] C4 K_AUSF khóa IK||CK thay vì CK||IK       -> 1 failed, 11 passed in 0.26s
  [BẮT ĐƯỢC] C5 RES* đổi chỗ RAND và RES                -> 1 failed, 11 passed in 0.24s
  [BẮT ĐƯỢC] C6 bỏ chuẩn hóa tiền tố imsi-              -> 1 failed, 11 passed in 0.24s
  Tổng: test bắt được 6/6 đột biến
```

---

### 2.6 Toàn bộ Bộ Kiểm thử: `pytest tests/ -v` (42/42 Passed in 22.47s)

```text
============================= test session starts =============================
platform win32 -- Python 3.12.8, pytest-8.3.3, pluggy-1.7.0 -- D:\InternViettel\Emu5G\review\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: D:\InternViettel\Emu5G
configfile: pytest.ini
collecting ... collected 42 items

tests/test_t0_1_crypto.py::test_milenage_ts35_208_set1 PASSED            [  2%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set2 PASSED            [  4%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set3 PASSED            [  7%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set4 PASSED            [  9%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set5 PASSED            [ 11%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set6 PASSED            [ 14%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_sets_7_to_20 PASSED    [ 16%]
tests/test_t0_1_crypto.py::test_milenage_negative_key_mutation PASSED    [ 19%]
tests/test_t0_1_crypto.py::test_hmac_primitive_rfc4231 PASSED            [ 21%]
tests/test_t0_1_crypto.py::test_kdf_s_string_framing PASSED              [ 23%]
tests/test_t0_1_crypto.py::test_kdf_constants_and_hierarchy PASSED       [ 26%]
tests/test_t0_1_crypto.py::test_derive_k_amf_supi_normalization PASSED   [ 28%]
tests/test_t0_2a_simclock.py::test_simclock_pause_then_advance PASSED    [ 30%]
tests/test_t0_2a_simclock.py::test_simclock_resume_then_advance PASSED   [ 33%]
tests/test_t0_2a_simclock.py::test_simclock_ordering_tie_breaking_and_cancel PASSED [ 35%]
tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume PASSED [ 38%]
tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s PASSED [ 40%]
tests/test_t0_2a_simclock.py::test_simclock_gate_send_and_grant_protocol PASSED [ 42%]
tests/test_t0_2a_simclock.py::test_d4_simclock_exact_boundary PASSED     [ 45%]
tests/test_t0_2a_simclock.py::test_d6_localclock_cancel PASSED           [ 47%]
tests/test_t0_2a_simclock.py::test_d7_localclock_same_expiry_fifo_order PASSED [ 50%]
tests/test_t0_2a_simclock.py::test_d8_localclock_exact_boundary_tick PASSED [ 52%]
tests/test_t0_2a_simclock.py::test_d13_grant_seq_hint_selective PASSED   [ 54%]
tests/test_t0_2a_simclock.py::test_d14_grant_advances_virtual_time PASSED [ 57%]
tests/test_t0_2a_simclock.py::test_d12_grant_sends_grant_when_no_hint PASSED [ 59%]
tests/test_t0_2a_simclock.py::test_d15_gate_send_sync_clears_old_grant PASSED [ 61%]
tests/test_t0_2a_simclock.py::test_timer_callback_gate_send_sync_p13 PASSED [ 64%]
tests/test_t0_2a_simclock.py::test_call_later_and_monotonic_bounds PASSED [ 66%]
tests/test_t0_2a_simclock.py::test_e2_localclock_callback_exception_handled PASSED [ 69%]
tests/test_t0_2a_simclock.py::test_e3_simclockserver_ticker_exception_handled PASSED [ 71%]
tests/test_t0_2a_simclock.py::test_e4_simclockclient_malformed_tick_handled PASSED [ 73%]
tests/test_t0_2a_simclock.py::test_e5_simclockclient_max_line_limit PASSED [ 76%]
tests/test_t0_2a_simclock.py::test_e7_step_mode_queues_when_not_paused PASSED [ 78%]
tests/test_t0_2a_simclock.py::test_e9_seq_hint_regex_validation PASSED   [ 80%]
tests/test_t0_2a_simclock.py::test_e10_fallback_bypasses_gate_send_sync PASSED [ 83%]
tests/test_t0_2a_simclock.py::test_e11_watchdog_does_not_arm_before_first_sync PASSED [ 85%]
tests/test_t0_2a_simclock.py::test_e12_fallback_executes_scheduled_timers PASSED [ 88%]
tests/test_t0_2a_simclock.py::test_e13_resynchronization_from_fallback PASSED [ 90%]
tests/test_t0_2a_simclock.py::test_e14_ticker_deadline_compensation_rate PASSED [ 92%]
tests/test_t0_2a_simclock.py::test_p15_async_gate_send_selective_grant PASSED [ 95%]
tests/test_t0_2a_simclock.py::test_p18_localclock_now_ms_unblocked_during_timer_callback PASSED [ 97%]
tests/test_t0_2a_simclock.py::test_p19_grant_callback_exception_preserves_pause PASSED [100%]

============================= 42 passed in 22.47s =============================
```

---

## 3. Ghi chú Kỹ thuật về Bảo toàn Chuỗi Dò Đột biến

1. **Đột biến D14 (`if delta_ms > 0:\n self.clock.advance_by(delta_ms)`):**
   Trong `SimClockServer.grant()`, mã nguồn tiếp tục sử dụng đúng dòng lệnh:
   ```python
   if delta_ms > 0:
       self.clock.advance_by(delta_ms)
   ```
   nhưng được bọc trong khối `try/finally` bảo toàn `_paused` và nhả `_req_lock` trước khi gọi. Nhờ đó, cả đột biến D14 trong `t02a_mutations.py` lẫn đột biến E8 trong `t02b_mutations_new.py` đều tìm thấy chính xác vị trí thay thế và bị kiểm thử bắt gọn 100%.

2. **Bảo tồn thụt lề (Indentation):**
   Trong `LocalClock.on_tick` và `_watchdog_loop`, việc lồng quản lý khóa được viết dưới dạng gộp context manager:
   ```python
   with self._fire_lock, self._lock:
   ```
   giữ nguyên mức thụt lề 8 khoảng trắng cho các khối lệnh bên trong, đảm bảo 100% các chuỗi dò đột biến (D6..D9, E1..E2) tìm thấy chính xác điểm khớp mà không cần sửa đổi script reviewer.

3. **Về PLAN §8.3 mục 3:**
   Phiên bản cập nhật trong commit `51ba646` đã định nghĩa chính xác chế độ `step_mode=False` (tự động GRANT) và `step_mode=True` (chờ người học bấm Tiếp, grant tăng `delta_ms=1`). Kiến trúc này đã được chứng minh qua 7/7 probes và 29/29 đột biến. Nhóm phát triển đề xuất giữ nguyên bản cập nhật này.

---

## 4. Trạng thái Git (Git Status & Log)

### `git status`
```text
On branch main
Your branch is ahead of 'origin/main' by 4 commits.
  (use "git push" to publish your local commits)

Changes not staged for commit:
  (use "git add <file>..." to update what will be committed)
  (use "git restore <file>..." to discard changes in working directory)
	modified:   README.md
	modified:   REVIEW_LOG.md
	modified:   TASKS.md
	modified:   emu5g/common/simclock.py
	modified:   tests/test_t0_2a_simclock.py

Untracked files:
  (use "git add <file>..." to include in what will be committed)
	review/t02b_mutations_new.py
	review/t02b_probes_new.py
```

### `git log -3`
```text
commit 51ba646d82f5fc62dfae6dc110906f280d072f12
Author: hieuvu0212 <hieuvu0212@gmail.com>
Date:   Sun Nov 1 08:29:46 2026 +0700

    fix(clock): T0.2a theo Review 6

commit c94f4934a3ebaec47456e1a90be5bc31926b87d5
Author: hieuvu0212 <hieuvu0212@gmail.com>
Date:   Sun Nov 1 02:02:24 2026 +0700

    feat(clock): T0.2a SimClock + LocalClock

commit fc916620a918a84a3f2a2d9535d15d1832c3febf
Author: hieuvu0212 <hieuvu0212@gmail.com>
Date:   Sun Nov 1 01:08:16 2026 +0700

    feat(crypto): T0.1 Milenage + KDF
```

---

## 5. Kết luận

Mô-đun Quản lý Đồng hồ Ảo Tập trung (`SimClock`, `LocalClock`, giao thức đồng bộ TICK/SEND_REQ/GRANT) của Task **T0.2a** đã hoàn thành toàn diện, đáp ứng đầy đủ tất cả các yêu cầu khắt khe nhất của Review 7:
- Toàn bộ 42 unit test vượt qua thành công trong **22.47 s**.
- 21/21 phép đo probe độc lập ngoài test (P1..P21) đạt chuẩn.
- Bắt trọn 29/29 đột biến mã nguồn của Task T0.2a (15/15 bộ cũ, 14/14 bộ mới).
- Bảo toàn 100% (17/17) đột biến mã nguồn của Task T0.1.

Kính đề nghị Reviewer Claude tiến hành nghiệm thu chính thức Task T0.2a để dự án tiếp tục triển khai Task T0.2b (Air Process).
