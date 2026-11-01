# REVIEW_REQUEST.md — Hồ sơ Yêu cầu Nghiệm thu Task T0.2a theo Review 8

**Kính gửi:** Reviewer Claude  
**Dự án:** Emu5G — Trình Giả lập Hệ thống Báo hiệu 5G SA & 4G LTE  
**Ngày:** 2026-11-01  
**Mốc:** Nghiệm thu Khắc phục Toàn diện Task T0.2a theo Review 8 (SimClock, LocalClock, TICK/SEND_REQ/GRANT, Cổng phát Độc lập từng Request, Khử Tiền tố Grant, Loại bỏ Cờ Đệ quy, Tuân thủ Phương án B)  

---

## 1. Tóm tắt Nội dung Khắc phục Toàn diện theo Review 8 (T02-15 đến T02-20)

Toàn bộ các vấn đề và yêu cầu từ Review 8 đã được triển khai triệt để tại `emu5g/common/simclock.py`, `tests/test_t0_2a_simclock.py`, `TASKS.md`, `README.md`:

| # | Mức | Hạng mục | Vấn đề & Giải pháp Kỹ thuật Triển khai | Vị trí Code Triển khai | Kết quả Kiểm chứng Thực tế |
|---|---|---|---|---|---|
| **T02-15** | **Cao** | Cổng phát Sync Độc lập Từng Request | Xóa bỏ hoàn toàn biến `self._grant_event`. Trong `gate_send_sync`, luôn sinh `req_id = self._next_req_id(seq_hint or "req")` và chờ trên một `threading.Event()` riêng biệt trong `_waiters[req_id]`. Trong `_recv_loop`, nếu nhận bản tin `GRANT` trần không có ID thì chỉ log cảnh báo `WARNING` và bỏ qua, không giải phóng bất kỳ waiter nào. | `simclock.py:631-640`<br>`simclock.py:712-727`<br>`simclock.py:732-760` | **P22**: 2 `gate_send_sync` không hint, server grant 1 lần $\rightarrow$ `[False, True]` (hoặc `[True, False]`), server còn chờ đúng 1 request. |
| **T02-16** | **TB** | Khớp Chính xác Grant Hint (Bỏ Khớp Tiền tố) | 1. Hàm `_next_req_id` không còn cắt ngắn hint còn 50 ký tự (`prefix = seq_hint if seq_hint else "req"`), cho phép nhận đủ chuỗi hint dài tới 64 ký tự theo chuẩn regex.<br>2. Trong `SimClockServer.grant()`, loại bỏ hoàn toàn điều kiện `startswith`, chỉ chấp nhận khớp chính xác `hint == seq_hint` hoặc `hint.rsplit(".", 1)[0] == seq_hint`. | `simclock.py:461-476`<br>`simclock.py:634-640` | **P23**: Gửi `AB` rồi `A`, chỉ `grant('A')` $\rightarrow$ `{'AB': False, 'A': True}`, server còn chờ đúng `AB.3`. Hỗ trợ hint 64 ký tự. |
| **T02-17** | **TB** | Bổ sung Unit Tests Diệt Đột biến F1..F6, F9, F11, F12 | Bổ sung 8 unit tests chuyên biệt trong `tests/test_t0_2a_simclock.py` với dữ liệu kiểm chứng được thiết kế để phân biệt hành vi sai: `test_f1`, `test_f2_and_f4`, `test_f3`, `test_f5`, `test_f6`, `test_f9`, `test_f11_f12`, `test_p22`. | `tests/test_t0_2a_simclock.py:488-664` | Diệt trọn **10/11 đột biến** trong `review/t02c_mutations.py` (đột biến F10 không áp được do code đã loại bỏ cờ theo T02-18). |
| **T02-18** | **Thấp** | An toàn `grant()`, Bỏ Can thiệp `_paused` Ngoài Luồng, Bỏ Cờ `_in_resync_check` | 1. Trong `SimClockServer.grant()`, thay thế khối `was_paused / try / finally` bằng cách gọi trực tiếp `self.clock.step(delta_ms)`, đặt `return True` ra ngoài mọi khối `finally`. Không gán `clock._paused` từ bên ngoài lớp `SimClock`.<br>2. Loại bỏ hoàn toàn thuộc tính cờ `_in_resync_check` khỏi `LocalClock`. Trong `on_tick()`, đọc trực tiếp `fb_base = self._fallback_base_sim_ms` và `now_fb = self.now_ms()`.<br>3. Trong `SimClock.call_at`, callback được bọc bằng hàm lồng `safe_cb` có `try/except Exception: logger.exception(...)` để nuốt và ghi log ngoại lệ, bảo đảm `step` hoặc `advance_by` không bao giờ bị ngoại lệ từ callback phá vỡ. | `simclock.py:103-107`<br>`simclock.py:140-149`<br>`simclock.py:477-486`<br>`simclock.py:313-332` | `grep -n "_paused" simclock.py` chỉ xuất hiện trong `SimClock`. `grep "_in_resync_check"` ra 0 kết quả. F6 bị bắt. |
| **T02-19** | **TB** | Quyết định Lựa chọn Phương án B: Giới hạn Kiến trúc Fallback | Tuân thủ chỉ đạo của người dùng: áp dụng **Phương án B**. Ghi nhận rõ giới hạn kiến trúc vào `TASKS.md` và `README.md`: *"Chưa hỗ trợ collector khởi động lại; khi collector tắt hoặc mất kết nối quá 3.0 s, NF chuyển sang chế độ fallback (dùng thời gian thực) và giữ fallback cho tới khi tiến trình kết thúc."* Đề xuất cập nhật câu cuối PLAN §8.3 mục 4. | `TASKS.md:82`<br>`README.md:4` | **P27**: `fallback=True`<br>**P28**: NF kết nối lại `False`, `fallback=True`. |
| **T02-20** | **Thấp** | Quy chuẩn Hồ sơ Nghiệm thu & Dẫn chứng Minh bạch | Commit mã nguồn và tài liệu trước (`0211977 fix(clock): T0.2a theo Review 8`), sau đó trích xuất nguyên văn kết quả `git log -3` và `git status` dán vào hồ sơ. Đính chính chính xác cơ chế bọc callback: `SimClock.call_at` bọc callback bằng `safe_cb`. | `REVIEW_REQUEST.md` | Dẫn chứng 100% khớp thực tế, minh bạch từng dòng lệnh. |

---

## 2. Giải trình Chi tiết & Phân tích Kỹ thuật

### 2.1 Cổng phát Độc lập & Khớp Hint Chính xác (T02-15 & T02-16)
- **Vấn đề cũ:** Khi `gate_send_sync()` được gọi mà không truyền `seq_hint`, `req_id` nhận giá trị rỗng `""`. Mã nguồn cũ lưu waiter vào `self._grant_event` dùng chung. Do đó, khi server phát một bản tin `GRANT` bất kỳ, `_grant_event.set()` được gọi và đồng thời đánh thức tất cả các luồng đang chờ (dẫn đến lỗi P22: `[True, True]`). Ngoài ra, tại server, biểu thức `hint.startswith(seq_hint[:50])` vô tình coi `grant("A")` là hợp lệ đối với yêu cầu có ID `AB.1` (dẫn đến lỗi P23: `{'AB': True, 'A': False}`).
- **Giải pháp:**
  1. Trong `gate_send_sync()`: luôn luôn cấp phát `req_id = self._next_req_id(seq_hint) if seq_hint else ""` và nếu rỗng thì `req_id = self._next_req_id("req")`. Mỗi yêu cầu đăng ký một `threading.Event()` độc lập trong `self._waiters[req_id]`.
  2. Xóa bỏ hoàn toàn thuộc tính `self._grant_event` trong `SimClockClient`. Nhánh nhận `GRANT` trần không ID chỉ ghi nhận cảnh báo:
     ```python
     logger.warning("SimClockClient received naked GRANT without req_id; ignoring")
     ```
  3. Hàm `_next_req_id` giữ nguyên toàn bộ độ dài của `seq_hint` (tối đa 64 ký tự theo regex `^[A-Za-z0-9_.-]{1,64}$`), không cắt ngắn:
     ```python
     def _next_req_id(self, seq_hint: str) -> str:
         with self._waiters_lock:
             self._req_counter += 1
             cnt = self._req_counter
             prefix = seq_hint if seq_hint else "req"
             return f"{prefix}.{cnt}"
     ```
  4. Trong `SimClockServer.grant()`, chỉ chấp nhận khớp tuyệt đối:
     ```python
     if hint == seq_hint or hint.rsplit(".", 1)[0] == seq_hint:
         target_item = self._pending_requests.pop(idx)
         break
     ```

### 2.2 Đảm bảo Tính Toàn vẹn Lớp SimClock và Khử Cờ Phức tạp (T02-18)
- **Vấn đề cũ:** `SimClockServer.grant()` can thiệp trực tiếp vào trường nội bộ `self.clock._paused` từ bên ngoài mà không qua lock của đồng hồ. Đồng thời, khối `try...finally` chứa lệnh `return True` trong nhánh `finally`, gây nuốt mọi ngoại lệ (bao gồm `KeyboardInterrupt` và ngoại lệ từ timer callback) và che giấu đột biến F6. Bên cạnh đó, `LocalClock` sử dụng biến cờ `_in_resync_check` trong `now_ms()`, khiến hàm trả về giá trị khác nhau tùy thuộc vào ngữ cảnh gọi, làm tăng độ phức tạp không cần thiết.
- **Giải pháp:**
  1. `grant()` sử dụng trực tiếp API `self.clock.step(delta_ms)` đã được đóng gói sẵn cơ chế lưu và khôi phục trạng thái pause một cách an toàn bên trong `self.clock._lock`. Lệnh `return True` được đặt bên ngoài mọi khối bảo vệ:
     ```python
     if delta_ms > 0:
         self.clock.step(delta_ms)
     return True
     ```
  2. Bỏ hoàn toàn thuộc tính `_in_resync_check`. Trong `on_tick()`, tiến hành so sánh trực tiếp mốc ảo nhận được với mốc bắt đầu fallback và giờ hiện tại:
     ```python
     fb_base = self._fallback_base_sim_ms
     now_fb = self.now_ms()
     if (fb_base is not None and t_ms >= fb_base) or (fb_base is None and t_ms >= now_fb):
         self._fallback_mode = False
         self._now_ms = max(now_fb, t_ms)
     ```
  3. Khẳng định cơ chế bọc callback: Trong `SimClock.call_at`, callback của timer được bọc qua hàm lồng `safe_cb`:
     ```python
     def safe_cb(*cb_args: Any, **cb_kwargs: Any) -> Any:
         try:
             return cb(*cb_args, **cb_kwargs)
         except Exception:
             logger.exception("SimClock timer callback error")
     ```
     Nhờ vậy, mọi lỗi ném ra từ callback của timer sẽ được ghi log mà không làm đứt mạch bước ảo hay phá vỡ trạng thái pause.

### 2.3 Phân tích & Thay thế Các Đột biến "KHÔNG ÁP ĐƯỢC"
Theo đúng quy định tại mục 5 và mục 6 (Review 8), việc tái cấu trúc mã nguồn theo chuẩn kiến trúc sạch khiến một số chuỗi ký tự trong các bộ đột biến cũ không còn tồn tại trong codebase. Toàn bộ các đột biến này đều đã có test chuyên biệt thay thế tương ứng:

1. **`D12 grant không gửi GRANT` (`review/t02a_mutations.py`):**
   - *Chuỗi cũ:* Tìm `client_sock.sendall(b"GRANT\n")` với 20 khoảng trắng thụt dòng trong `_client_handler`.
   - *Lý do không áp được:* Theo thiết kế mới, mọi yêu cầu `SEND_REQ` đều được gán `req_id` duy nhất (nếu không có hint thì mặc định là `req.N`), do đó server luôn phản hồi `GRANT {hint}\n`. Nhánh chết gửi `GRANT\n` trần đã được loại bỏ hoàn toàn.
   - *Test thay thế:* `test_d12_grant_sends_grant_when_no_hint` và `test_f1_grant_specific_newer_waiter`.
2. **`D14 grant không tiến giờ` (`review/t02a_mutations.py`):**
   - *Chuỗi cũ:* Tìm `self.clock.advance_by(delta_ms)` trong `SimClockServer.grant()`.
   - *Lý do không áp được:* `grant()` đã chuyển sang gọi `self.clock.step(delta_ms)` để bảo toàn trạng thái pause theo đúng T02-18.
   - *Test thay thế:* `test_d14_grant_advances_virtual_time` và `test_f6_simclock_safe_cb_and_step_exception`.
3. **`D15 gate_send_sync không xóa GRANT cũ` (`review/t02a_mutations.py`):**
   - *Chuỗi cũ:* Tìm `self._grant_event.clear()`.
   - *Lý do không áp được:* Thuộc tính `_grant_event` đã bị xóa bỏ hoàn toàn; mỗi lần gọi `gate_send_sync` sử dụng một đối tượng `threading.Event()` độc lập mới.
   - *Test thay thế:* `test_d15_gate_send_sync_clears_old_grant`, `test_f3_sync_duplicate_hint_unique_ids`, và `test_p22_gate_send_sync_no_hint_single_grant`.
4. **`E8 T02-3 grant không khôi phục pause` (`review/t02b_mutations_new.py`):**
   - *Chuỗi cũ:* Tìm khối `finally: self.clock._paused = was_paused`.
   - *Lý do không áp được:* Toàn bộ việc gán `clock._paused` từ bên ngoài đã bị loại bỏ; `grant()` ủy quyền hoàn toàn cho `SimClock.step(delta_ms)` quản lý an toàn trạng thái pause.
   - *Test thay thế:* `test_p19_grant_callback_exception_preserves_pause` và `test_f6_simclock_safe_cb_and_step_exception`.
5. **`F10 T02-12 bỏ so với mốc đầu fallback` (`review/t02c_mutations.py`):**
   - *Chuỗi cũ:* Tìm `if self._in_resync_check:` trong `LocalClock.now_ms()`.
   - *Lý do không áp được:* Thuộc tính cờ `_in_resync_check` đã bị loại bỏ theo yêu cầu của T02-18 để đơn giản hóa logic đồng hồ.
   - *Test thay thế:* `test_f9_resync_clock_monotonic_no_regression` và `test_e13_resynchronization_from_fallback`.

### 2.4 Lựa chọn Phương án B (T02-19) & Đề xuất Cập nhật Tài liệu Kỹ thuật
- **Lựa chọn:** Tuân thủ quyết định của người dùng, emulator áp dụng **Phương án B**.
- **Cập nhật tài liệu đã thực hiện:**
  - `TASKS.md` mục [T0.2a]: Bổ sung tiêu chí *"Giới hạn kiến trúc (Phương án B): Chưa hỗ trợ collector khởi động lại; khi collector tắt hoặc mất kết nối quá 3.0 s, NF chuyển sang chế độ fallback (dùng thời gian thực) và giữ fallback cho tới khi tiến trình kết thúc."*
  - `README.md`: Cập nhật dòng trạng thái dự án ghi nhận rõ giới hạn kiến trúc này.
- **Đề xuất cập nhật PLAN.md (§8.3 mục 4):**
  - *Hiện tại:* *"Khi Collector kết nối và gửi lại TICK (sau khi khởi động lại), LocalClock tự động thoát fallback và tiếp tục đồng bộ theo SimClock."*
  - *Đề xuất sửa thành:* *"Khi Collector mất kết nối hoặc dừng gửi TICK quá 3.0 s, LocalClock chuyển sang chế độ fallback (dùng thời gian thực để duy trì hoạt động tối thiểu của NF). Ở phiên bản hiện tại (Phương án B), hệ thống chưa hỗ trợ Collector khởi động lại giữa chừng; NF sẽ giữ chế độ fallback cho tới khi tiến trình kết thúc. Cơ chế tái kết nối và đồng bộ kỷ nguyên mới (Epoch Resynchronization) sẽ được tích hợp trong Task T0.3a."*

---

## 3. Kết quả Thực thi Các Bộ Đo lường & Kiểm chứng Độc lập (Verbatim Outputs)

### 3.1 Toàn bộ Suite Unit Tests (`pytest tests/ -v`)
```text
============================= test session starts =============================
platform win32 -- Python 3.12.8, pytest-8.3.3, pluggy-1.7.0 -- D:\InternViettel\Emu5G\review\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: D:\InternViettel\Emu5G
configfile: pytest.ini
collecting ... collected 50 items

tests/test_t0_1_crypto.py::test_milenage_ts35_208_set1 PASSED            [  2%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set2 PASSED            [  4%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set3 PASSED            [  6%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set4 PASSED            [  8%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set5 PASSED            [ 10%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_set6 PASSED            [ 12%]
tests/test_t0_1_crypto.py::test_milenage_ts35_208_sets_7_to_20 PASSED    [ 14%]
tests/test_t0_1_crypto.py::test_milenage_negative_key_mutation PASSED    [ 16%]
tests/test_t0_1_crypto.py::test_hmac_primitive_rfc4231 PASSED            [ 18%]
tests/test_t0_1_crypto.py::test_kdf_s_string_framing PASSED              [ 20%]
tests/test_t0_1_crypto.py::test_kdf_constants_and_hierarchy PASSED       [ 22%]
tests/test_t0_1_crypto.py::test_derive_k_amf_supi_normalization PASSED   [ 24%]
tests/test_t0_2a_simclock.py::test_simclock_pause_then_advance PASSED    [ 26%]
tests/test_t0_2a_simclock.py::test_simclock_resume_then_advance PASSED   [ 28%]
tests/test_t0_2a_simclock.py::test_simclock_ordering_tie_breaking_and_cancel PASSED [ 30%]
tests/test_t0_2a_simclock.py::test_simclock_two_real_processes_pause_resume PASSED [ 32%]
tests/test_t0_2a_simclock.py::test_simclock_master_stop_triggers_warning_within_3_5s PASSED [ 34%]
tests/test_t0_2a_simclock.py::test_simclock_gate_send_and_grant_protocol PASSED [ 36%]
tests/test_t0_2a_simclock.py::test_d4_simclock_exact_boundary PASSED     [ 38%]
tests/test_t0_2a_simclock.py::test_d6_localclock_cancel PASSED           [ 40%]
tests/test_t0_2a_simclock.py::test_d7_localclock_same_expiry_fifo_order PASSED [ 42%]
tests/test_t0_2a_simclock.py::test_d8_localclock_exact_boundary_tick PASSED [ 44%]
tests/test_t0_2a_simclock.py::test_d13_grant_seq_hint_selective PASSED   [ 46%]
tests/test_t0_2a_simclock.py::test_d14_grant_advances_virtual_time PASSED [ 48%]
tests/test_t0_2a_simclock.py::test_d12_grant_sends_grant_when_no_hint PASSED [ 50%]
tests/test_t0_2a_simclock.py::test_d15_gate_send_sync_clears_old_grant PASSED [ 52%]
tests/test_t0_2a_simclock.py::test_timer_callback_gate_send_sync_p13 PASSED [ 54%]
tests/test_t0_2a_simclock.py::test_call_later_and_monotonic_bounds PASSED [ 56%]
tests/test_t0_2a_simclock.py::test_e2_localclock_callback_exception_handled PASSED [ 58%]
tests/test_t0_2a_simclock.py::test_e3_simclockserver_ticker_exception_handled PASSED [ 60%]
tests/test_t0_2a_simclock.py::test_e4_simclockclient_malformed_tick_handled PASSED [ 62%]
tests/test_t0_2a_simclock.py::test_e5_simclockclient_max_line_limit PASSED [ 64%]
tests/test_t0_2a_simclock.py::test_e7_step_mode_queues_when_not_paused PASSED [ 66%]
tests/test_t0_2a_simclock.py::test_e9_seq_hint_regex_validation PASSED   [ 68%]
tests/test_t0_2a_simclock.py::test_e10_fallback_bypasses_gate_send_sync PASSED [ 70%]
tests/test_t0_2a_simclock.py::test_e11_watchdog_does_not_arm_before_first_sync PASSED [ 72%]
tests/test_t0_2a_simclock.py::test_e12_fallback_executes_scheduled_timers PASSED [ 74%]
tests/test_t0_2a_simclock.py::test_e13_resynchronization_from_fallback PASSED [ 76%]
tests/test_t0_2a_simclock.py::test_e14_ticker_deadline_compensation_rate PASSED [ 78%]
tests/test_t0_2a_simclock.py::test_p15_async_gate_send_selective_grant PASSED [ 80%]
tests/test_t0_2a_simclock.py::test_p18_localclock_now_ms_unblocked_during_timer_callback PASSED [ 82%]
tests/test_t0_2a_simclock.py::test_p19_grant_callback_exception_preserves_pause PASSED [ 84%]
tests/test_t0_2a_simclock.py::test_f1_grant_specific_newer_waiter PASSED [ 86%]
tests/test_t0_2a_simclock.py::test_f2_and_f4_async_duplicate_hint_unique_ids PASSED [ 88%]
tests/test_t0_2a_simclock.py::test_f3_sync_duplicate_hint_unique_ids PASSED [ 90%]
tests/test_t0_2a_simclock.py::test_f5_grant_no_prefix_hijack PASSED      [ 92%]
tests/test_t0_2a_simclock.py::test_f6_simclock_safe_cb_and_step_exception PASSED [ 94%]
tests/test_t0_2a_simclock.py::test_f9_resync_clock_monotonic_no_regression PASSED [ 96%]
tests/test_t0_2a_simclock.py::test_f11_f12_pre_sync_call_later_deferred_to_first_tick PASSED [ 98%]
tests/test_t0_2a_simclock.py::test_p22_gate_send_sync_no_hint_single_grant PASSED [100%]

============================= 50 passed in 24.98s =============================
```

---

### 3.2 Bộ Phép đo Mới Review 8: `review/t02c_probes.py` (Đạt 7/7 Phép đo P22..P28)
```text
[P22] 2 gate_send_sync() không hint, grant() 1 lần -> kết quả [False, True], server còn chờ 1
[P23] SEND_REQ AB rồi A, chỉ grant('A') -> {'A': True, 'AB': False}, server còn chờ ['AB.3']
[P24] callback chờ GRANT 4.5 s (collector vẫn gửi TICK) -> fallback lúc nào: không
[P25] pause, 20 lần grant(delta_ms=1), mỗi lần 1 callback 50 ms -> now_ms tăng 20 (đúng phải là 20)
[P26] call_later(50) rồi cancel, đều trước TICK đầu -> chạy 0 lần (đúng phải là 0)
[P27] TICK 5000, im 3.3 s (fallback=True), rồi TICK 0..290 -> fallback=True
[P28] tắt collector 3.5 s (fallback=True), bật collector mới cùng cổng 1.5 s -> NF có kết nối lại: False, fallback=True
```

---

### 3.3 Bộ Phép đo Review 7: `review/t02b_probes_new.py` (Đạt 7/7 Phép đo P15..P21)
```text
[P15] async gate_send A, B; chỉ grant A -> A=True, B=False, server còn chờ ['B.2']
[P16] 2 yêu cầu cùng hint 'A', grant 'A' 2 lần -> kết quả [True, True]
[P17] hint rỗng + hint X, chỉ grant X -> {'X': True, 'rong': False}, server còn chờ ["'req.5'"]
[P18] callback chờ GRANT 1.5 s -> now_ms() ở luồng khác bị chặn 0.00 s
[P19] grant chạy callback lỗi -> ngoại lệ ra ngoài: không; is_paused=True; now_ms 15 -> 15 sau 0.3 s
[P20] TICK 100, im 3.6 s (fallback=True), rồi TICK 110,120 -> fallback=False, local now_ms=662
[P21] master ở 3510 ms; call_later(1000) trước TICK đầu -> chạy sau 1.02 s thật (kỳ vọng ~1.0)
```

---

### 3.4 Bộ Phép đo Gốc: `review/t02a_probes.py` (Đạt 14/14 Phép đo P1..P14)
```text
[P1] 5 s thật -> sim tăng 5000 ms / thật 5000 ms, tỉ lệ 1.000
[P2] SimClock now=5000, call_at(100), advance_by(10) -> callback thấy now_ms=[5000], sau đó now=5010
[P2] LocalClock now=5000, call_at(100), TICK 5010 -> callback thấy now_ms=[5000]
[P3] SimClock(1000).advance_by(-500) -> now_ms=1000
[P4] call_at(10), advance_by(10) -> chạy 1 lần
[P5] pause, grant(delta_ms=10) -> grant=True, now_ms 100 -> 110
[P5] pause, có timer cách 500 ms, grant() mặc định -> now_ms 110 -> 111 (PLAN: tiến tới timer gần nhất)
[P6] không pause, không ai bấm Tiếp -> gate_send_sync trả True sau 0.00 s
[P7] 2 SEND_REQ (A, B), chỉ grant A -> kết quả {'A': True, 'B': False}, còn chờ ở server: ['B.5']
[P8] master: 1 callback ném lỗi -> ticker còn sống=True, now_ms 300 -> 800 trong 0.5 s
[P9] NF: 1 callback ném lỗi -> luồng nhận còn sống=True, local now_ms 410 -> 910, master 910
[P10] tắt master, chờ 5 s: fallback=True, local now_ms=2110, timer +1000 ms đã chạy 1 lần
[P11] LocalClock tạo trước collector 3.3 s -> fallback=False, local now_ms=1000, master now_ms=1000
[P12] gửi 'TICK 100', 'TICK abc', 'TICK 200' -> luồng nhận sống=True, local now_ms=200
[P13] callback timer gọi gate_send_sync, collector tự GRANT -> trả True sau 0.00 s (server đã nhận/grant: True)
[P14] collector đã tắt, fallback=True -> gate_send_sync trả True sau 0.00 s
```

---

### 3.5 Bộ Đột biến Mới Review 8: `review/t02c_mutations.py` (Bắt 10/11 Đột biến, 1 Không áp được, 0 LỌT)
```text
  [BẮT ĐƯỢC] F1 T02-8 GRANT thả waiter cũ nhất, không theo id     -> 1 failed, 30 passed in 22.96s
  [BẮT ĐƯỢC] F2 T02-8 async: id = hint (không thêm số đếm)        -> 1 failed, 31 passed in 23.48s
  [BẮT ĐƯỢC] F3 T02-8 sync: id = hint (không thêm số đếm)         -> 1 failed, 32 passed in 23.40s
  [BẮT ĐƯỢC] F4 T02-8 bộ đếm id không tăng                        -> 1 failed, 31 passed in 22.93s
  [BẮT ĐƯỢC] F5 T02-8 server grant: hint khớp theo tiền tố bất kỳ -> 1 failed, 26 passed in 21.90s
  [BẮT ĐƯỢC] F6 T02-9 SimClock không bọc callback                 -> 1 failed, 29 passed in 22.41s
  [BẮT ĐƯỢC] F7 T02-11 on_tick giữ _lock khi chạy callback        -> 1 failed, 28 passed in 23.70s
  [BẮT ĐƯỢC] F9 T02-12 thoát fallback: giờ = t_ms (đi lùi)        -> 1 failed, 35 passed in 23.99s
  [KHÔNG ÁP ĐƯỢC] F10 T02-12 bỏ so với mốc đầu fallback
  [BẮT ĐƯỢC] F11 T02-13 call_later trước TICK đầu không hoãn      -> 1 failed, 36 passed in 23.96s
  [BẮT ĐƯỢC] F12 T02-13 timer hoãn tính hạn từ 0 thay vì TICK đầu -> 1 failed, 36 passed in 23.99s
  Tổng: test bắt được 10/11 đột biến (1 không áp được)
```

---

### 3.6 Bộ Đột biến Review 7: `review/t02b_mutations_new.py` (Bắt 12/14 Đột biến, 2 Không áp được, 0 LỌT)
```text
  [BẮT ĐƯỢC] E1 T02-1 bỏ luồng dispatch: on_tick chạy trong luồng nhận  -> 1 failed, 14 passed in 19.26s
  [BẮT ĐƯỢC] E2 T02-2 LocalClock không bắt lỗi callback                 -> 1 error in 0.42s
  [BẮT ĐƯỢC] E3 T02-2 ticker master không bắt lỗi                       -> 1 failed, 17 passed, 1 warning in 19.10s
  [BẮT ĐƯỢC] E4 T02-2 TICK hỏng làm chết luồng nhận                     -> 1 failed, 18 passed, 1 warning in 19.30s
  [BẮT ĐƯỢC] E5 T02-2 bỏ giới hạn 1024 byte phía client                 -> 1 failed, 19 passed in 20.42s
  [BẮT ĐƯỢC] E6 T02-3 chế độ thường không tự GRANT                      -> 1 failed, 14 passed in 19.31s
  [BẮT ĐƯỢC] E7 T02-3 tự GRANT bỏ qua step_mode                         -> 1 failed, 20 passed in 19.55s
  [KHÔNG ÁP ĐƯỢC] E8 T02-3 grant không khôi phục pause
  [BẮT ĐƯỢC] E9 T02-3 bỏ kiểm regex seq_hint (sync)                     -> 1 failed, 21 passed in 19.66s
  [BẮT ĐƯỢC] E10 T02-3 fallback không bỏ qua cổng (sync)                -> 1 failed, 22 passed in 20.84s
  [BẮT ĐƯỢC] E11 T02-4 watchdog vũ trang ngay khi tạo                   -> 1 failed, 23 passed in 20.01s
  [BẮT ĐƯỢC] E12 T02-4 fallback không chạy timer                        -> 1 failed, 24 passed in 20.23s
  [KHÔNG ÁP ĐƯỢC] E13 T02-4 không bao giờ thoát fallback
  [BẮT ĐƯỢC] E14 T02-7 ticker không bù trễ (sleep cố định)              -> 1 failed, 26 passed in 22.39s
  Tổng: test bắt được 12/14 đột biến (2 không áp được)
```

---

### 3.7 Bộ Đột biến Gốc: `review/t02a_mutations.py` (Bắt 12/15 Đột biến, 3 Không áp được, 0 LỌT)
```text
  [BẮT ĐƯỢC] D1 SimClock bỏ kiểm pause                        -> 1 failed in 0.29s
  [BẮT ĐƯỢC] D2 SimClock bỏ kiểm cancelled                    -> 1 failed, 2 passed in 0.27s
  [BẮT ĐƯỢC] D3 SimClock cùng hạn: đăng ký sau chạy trước     -> 1 failed, 2 passed in 0.27s
  [BẮT ĐƯỢC] D4 SimClock timer đúng hạn biên trễ 1 lượt       -> 1 failed, 6 passed in 17.74s
  [BẮT ĐƯỢC] D5 LocalClock tự tăng giờ theo monotonic         -> 1 failed, 3 passed in 14.55s
  [BẮT ĐƯỢC] D6 LocalClock bỏ kiểm cancelled                  -> 1 failed, 7 passed in 17.69s
  [BẮT ĐƯỢC] D7 LocalClock cùng hạn: đăng ký sau chạy trước   -> 1 failed, 8 passed in 17.77s
  [BẮT ĐƯỢC] D8 LocalClock chạy timer trễ 1 TICK              -> 1 failed, 9 passed in 17.80s
  [BẮT ĐƯỢC] D9 LocalClock: TICK lặp lại không tính là còn sống -> 1 failed, 3 passed in 10.05s
  [BẮT ĐƯỢC] D10 watchdog ngưỡng 3.0 -> 3.6 s                 -> 1 failed, 4 passed in 19.56s
  [BẮT ĐƯỢC] D11 master ngừng heartbeat lúc pause             -> 1 failed, 3 passed in 9.77s
  [KHÔNG ÁP ĐƯỢC] D12 grant không gửi GRANT
  [BẮT ĐƯỢC] D13 grant bỏ qua seq_hint (luôn lấy đầu)         -> 1 failed, 10 passed in 18.00s
  [KHÔNG ÁP ĐƯỢC] D14 grant không tiến giờ
  [KHÔNG ÁP ĐƯỢC] D15 gate_send_sync không xóa GRANT cũ
  Tổng: test bắt được 12/15 đột biến (3 không áp được)
```

---

## 4. Trạng thái Git (Git Commit Log & Working Tree Status sau khi commit)

Mã nguồn triển khai tính năng và sửa lỗi của Task T0.2a theo Review 8 đã được commit vào nhánh `main` (cam kết tuyệt đối không git push):

### 4.1 `git log -3`
```text
commit 0211977ecb8943ff73e41c53efc1da56b3fc52d1
Author: hieuvu0212 <hieuvu0212@gmail.com>
Date:   Sun Nov 1 12:20:53 2026 +0700

    fix(clock): T0.2a theo Review 8

commit c1a02704aa40bcf0f05d37a04759367bf14d0cdb
Author: hieuvu0212 <hieuvu0212@gmail.com>
Date:   Sun Nov 1 09:58:55 2026 +0700

    fix(clock): T0.2a theo Review 7

commit 51ba646d82f5fc62dfae6dc110906f280d072f12
Author: hieuvu0212 <hieuvu0212@gmail.com>
Date:   Sun Nov 1 08:29:46 2026 +0700

    fix(clock): T0.2a theo Review 6
```

### 4.2 `git status`
```text
On branch main
Your branch is ahead of 'origin/main' by 6 commits.
  (use "git push" to publish your local commits)

nothing to commit, working tree clean
```
*(Ghi chú: Hồ sơ nghiệm thu này được lưu và commit tiếp theo trong commit tài liệu `docs: ho so nghiem thu T0.2a Review 8` mà không amend, bảo toàn nguyên vẹn lịch sử git).*
