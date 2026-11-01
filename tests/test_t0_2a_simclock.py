"""Tests for Task T0.2a: Central Collector SimClock & LocalClock Protocol.

References:
- PLAN.md §8.2: Central SimClock Design (TimerHandle, SimClock).
- PLAN.md §8.3: Multi-Process TICK/SEND_REQ/GRANT Protocol, SimClockServer, LocalClock, and Fallback.
- 3GPP TS 24.501, TS 38.331: Telecom Protocol Timers (T300, T3510, T3550, T3560).

Test Matrix (mỗi test có số đo định lượng rõ ràng):
a. pause rồi advance 10 000 ms -> now_ms không đổi, 0 timer chạy;
b. resume, advance 10 000 ms -> timer 6000 ms chạy đúng 1 lần, tại now_ms == 6000;
c. 3 timer 300/100/200 ms -> chạy theo thứ tự 100, 200, 300; cancel một cái thì nó không chạy;
   kiểm tra thứ tự đăng ký khi cùng hạn và callback đăng ký thêm timer trong lúc advance;
d. 2 TIẾN TRÌNH thật (multiprocessing) + master qua TCP loopback: cả hai đặt timer 6000 ms,
   pause >= 8 s đồng hồ thật, resume -> cả hai báo timer chạy tại ts_sim_ms == 6000, 0 lần chạy trong lúc pause;
e. tắt master -> LocalClock in WARNING trong <= 3.5 s đồng hồ thật.
"""

from __future__ import annotations

import logging
import multiprocessing
import socket
import threading
import time
from typing import Any, List, Tuple

import pytest

from emu5g.common.simclock import (
    LocalClock,
    SimClock,
    SimClockClient,
    SimClockServer,
    TimerHandle,
)


def get_free_port(host: str = "127.0.0.100") -> int:
    """Find a free TCP port on host."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return s.getsockname()[1]


# ==============================================================================
# a. pause rồi advance 10 000 ms -> now_ms không đổi, 0 timer chạy
# ==============================================================================
def test_simclock_pause_then_advance():
    """Test a: pause rồi advance 10 000 ms -> now_ms không đổi, 0 timer chạy."""
    clock = SimClock(initial_ms=0)
    fired_times: List[int] = []

    def on_timer():
        fired_times.append(clock.now_ms())

    # Schedule timers at 2000 ms and 6000 ms
    clock.call_at(2000, on_timer)
    clock.call_at(6000, on_timer)

    # Pause clock
    clock.pause()
    assert clock.is_paused() is True

    # Advance by 10 000 ms
    clock.advance_by(10000)

    # Measured outcomes: now_ms unchanged, 0 timers fired
    assert clock.now_ms() == 0, f"now_ms changed while paused: got {clock.now_ms()}"
    assert len(fired_times) == 0, f"Timers fired while paused: {fired_times}"


# ==============================================================================
# b. resume, advance 10 000 ms -> timer 6000 ms chạy đúng 1 lần, tại now_ms == 6000
# ==============================================================================
def test_simclock_resume_then_advance():
    """Test b: resume, advance 10 000 ms -> timer 6000 ms chạy đúng 1 lần, tại now_ms == 6000."""
    clock = SimClock(initial_ms=0)
    fired_records: List[int] = []

    def on_timer():
        fired_records.append(clock.now_ms())

    # Schedule timer for 6000 ms
    clock.call_at(6000, on_timer)

    # Pause, verify no advance
    clock.pause()
    clock.advance_by(10000)
    assert clock.now_ms() == 0
    assert len(fired_records) == 0

    # Resume and advance by 10 000 ms
    clock.resume()
    assert clock.is_paused() is False
    clock.advance_by(10000)

    # Measured outcomes: timer 6000 ms fired exactly once, callback executed at now_ms == 6000
    assert len(fired_records) == 1, f"Timer should fire exactly once, fired {len(fired_records)}"
    assert fired_records[0] == 6000, f"Timer callback should execute at now_ms == 6000, got {fired_records[0]}"
    assert clock.now_ms() == 10000, f"Clock now_ms should be 10000, got {clock.now_ms()}"


# ==============================================================================
# c. 3 timer 300/100/200 ms -> chạy theo thứ tự 100, 200, 300; cancel một cái thì không chạy
# ==============================================================================
def test_simclock_ordering_tie_breaking_and_cancel():
    """Test c: 3 timer 300/100/200 ms -> thứ tự 100, 200, 300; cancel; tie-breaking & dynamic registration."""
    clock = SimClock(initial_ms=0)
    execution_order: List[Tuple[int, int]] = []

    # 1. Schedule 3 timers: 300, 100, 200 ms out of order
    h300 = clock.call_at(300, lambda: execution_order.append((300, clock.now_ms())))
    h100 = clock.call_at(100, lambda: execution_order.append((100, clock.now_ms())))
    h200 = clock.call_at(200, lambda: execution_order.append((200, clock.now_ms())))

    # Cancel timer 200 ms
    clock.cancel(h200)

    # Advance by 500 ms
    clock.advance_by(500)

    # Measured outcomes: 100 ran first at 100 ms, 300 ran second at 300 ms; 200 was cancelled
    assert execution_order == [(100, 100), (300, 300)], (
        f"Execution order mismatch: got {execution_order}, expected [(100, 100), (300, 300)]"
    )

    # 2. Test tie-breaking for timers with identical expiry (must run in registration order)
    clock_tie = SimClock(initial_ms=0)
    tie_order: List[str] = []
    clock_tie.call_at(500, lambda: tie_order.append("Timer_1_First"))
    clock_tie.call_at(500, lambda: tie_order.append("Timer_2_Second"))
    clock_tie.call_at(500, lambda: tie_order.append("Timer_3_Third"))
    clock_tie.advance_by(1000)
    assert tie_order == ["Timer_1_First", "Timer_2_Second", "Timer_3_Third"], (
        f"Tie-breaking order mismatch: got {tie_order}"
    )

    # 3. Test callback registering new timers during advance
    clock_dyn = SimClock(initial_ms=0)
    dyn_order: List[str] = []

    def on_100():
        dyn_order.append("T100")
        # Register a new timer for 150 ms (which is <= target 300 ms)
        clock_dyn.call_at(150, lambda: dyn_order.append("T150_dynamic"))

    clock_dyn.call_at(100, on_100)
    clock_dyn.call_at(200, lambda: dyn_order.append("T200"))
    clock_dyn.advance_by(300)
    assert dyn_order == ["T100", "T150_dynamic", "T200"], (
        f"Dynamic timer registration during advance failed: got {dyn_order}"
    )


# ==============================================================================
# d. 2 TIẾN TRÌNH thật (multiprocessing) + master qua TCP loopback
# ==============================================================================
def _worker_process_proc(
    worker_id: int,
    host: str,
    port: int,
    ready_event: Any,
    pause_active_event: Any,
    resume_event: Any,
    result_queue: Any,
):
    """Top-level worker function spawned as a separate real OS process."""
    client = SimClockClient(host=host, port=port)
    client.start()
    local_clock = client.local_clock

    fired_sim_times: List[int] = []

    def on_timer_6000():
        fired_sim_times.append(local_clock.now_ms())

    # Both processes schedule timer at 6000 ms
    local_clock.call_at(6000, on_timer_6000)

    # Signal parent that worker is connected and ready
    ready_event.set()

    # Wait until parent signals that pause period has been maintained
    pause_active_event.wait(timeout=20.0)
    fired_count_during_pause = len(fired_sim_times)

    # Wait until parent resumes and simulation reaches 6000 ms
    resume_event.wait(timeout=20.0)

    t_wait_start = time.monotonic()
    while not fired_sim_times and time.monotonic() - t_wait_start < 15.0:
        time.sleep(0.02)

    client.close()
    result_queue.put({
        "worker_id": worker_id,
        "fired": list(fired_sim_times),
        "fired_during_pause": fired_count_during_pause,
        "final_sim_ms": local_clock.now_ms(),
    })


def test_simclock_two_real_processes_pause_resume():
    """Test d: 2 TIẾN TRÌNH thật + master TCP loopback: đặt timer 6000 ms, pause >= 8s, resume."""
    host = "127.0.0.100"
    port = get_free_port(host)

    server = SimClockServer(host=host, port=port, tick_interval_s=0.010)
    server.start()

    ctx = multiprocessing.get_context("spawn")
    ready_evt1 = ctx.Event()
    ready_evt2 = ctx.Event()
    pause_active_evt = ctx.Event()
    resume_evt = ctx.Event()
    res_queue = ctx.Queue()

    p1 = ctx.Process(
        target=_worker_process_proc,
        args=(1, host, port, ready_evt1, pause_active_evt, resume_evt, res_queue),
        daemon=True,
    )
    p2 = ctx.Process(
        target=_worker_process_proc,
        args=(2, host, port, ready_evt2, pause_active_evt, resume_evt, res_queue),
        daemon=True,
    )

    try:
        p1.start()
        p2.start()

        # Wait for both workers to connect and schedule timer
        assert ready_evt1.wait(timeout=5.0), "Worker 1 failed to signal ready"
        assert ready_evt2.wait(timeout=5.0), "Worker 2 failed to signal ready"

        # Let the server tick briefly (~500 ms sim time)
        time.sleep(0.5)

        # PAUSE master clock
        server.pause()
        pause_start = time.monotonic()

        # Maintain pause for at least 8.0 seconds of real time
        time.sleep(8.2)
        pause_duration = time.monotonic() - pause_start

        # Signal workers to record their timer state during pause
        pause_active_evt.set()

        # RESUME master clock
        server.resume()
        resume_evt.set()

        # Collect results from both processes
        r1 = res_queue.get(timeout=15.0)
        r2 = res_queue.get(timeout=15.0)

        p1.join(timeout=3.0)
        p2.join(timeout=3.0)

        # Verify real time pause was >= 8.0 seconds
        assert pause_duration >= 8.0, f"Pause duration was {pause_duration:.2f}s, expected >= 8.0s"

        # Verify neither process fired timer during pause
        assert r1["fired_during_pause"] == 0, f"Worker 1 fired timer during pause: {r1}"
        assert r2["fired_during_pause"] == 0, f"Worker 2 fired timer during pause: {r2}"

        # Verify both processes fired timer at exactly sim time 6000 ms
        assert r1["fired"] == [6000], f"Worker 1 expected fired [6000], got {r1['fired']}"
        assert r2["fired"] == [6000], f"Worker 2 expected fired [6000], got {r2['fired']}"

    finally:
        server.stop()
        if p1.is_alive():
            p1.terminate()
        if p2.is_alive():
            p2.terminate()


# ==============================================================================
# e. tắt master -> LocalClock in WARNING trong <= 3.5 s đồng hồ thật
# ==============================================================================
def test_simclock_master_stop_triggers_warning_within_3_5s():
    """Test e: tắt master -> LocalClock in WARNING trong <= 3.5 s đồng hồ thật."""
    host = "127.0.0.100"
    port = get_free_port(host)

    server = SimClockServer(host=host, port=port, tick_interval_s=0.010)
    server.start()

    # Capture log warnings from emu5g.simclock
    simclock_logger = logging.getLogger("emu5g.simclock")
    simclock_logger.setLevel(logging.WARNING)

    captured_warnings: List[Tuple[float, str]] = []

    class WarningCaptureHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            if record.levelno >= logging.WARNING:
                captured_warnings.append((time.monotonic(), record.getMessage()))

    handler = WarningCaptureHandler()
    simclock_logger.addHandler(handler)

    client = SimClockClient(host=host, port=port, local_clock=LocalClock(timeout_s=3.0))
    client.start()

    try:
        # Wait until client receives at least one TICK
        t_wait = time.monotonic()
        while client.local_clock.now_ms() == 0 and time.monotonic() - t_wait < 2.0:
            time.sleep(0.02)
        assert client.local_clock.now_ms() > 0, "Client did not receive initial TICK"

        # STOP MASTER SERVER
        t_stopped = time.monotonic()
        server.stop()

        # Wait for warning to be emitted by LocalClock watchdog
        t_timeout = t_stopped + 4.5
        while not captured_warnings and time.monotonic() < t_timeout:
            time.sleep(0.02)

        # Measured outcomes
        assert len(captured_warnings) >= 1, "LocalClock failed to emit WARNING after master stopped"

        warn_time, warn_msg = captured_warnings[0]
        elapsed_s = warn_time - t_stopped

        # Verify warning text conforms to PLAN.md §8.3 item 4
        assert LocalClock.FALLBACK_WARNING_MSG in warn_msg, (
            f"Warning message mismatch: got {warn_msg}"
        )

        # Verify elapsed real time is <= 3.5 s (and >= 2.9 s since timeout_s = 3.0s)
        assert elapsed_s <= 3.5, f"WARNING took {elapsed_s:.3f}s to emit, expected <= 3.5s"
        assert elapsed_s >= 2.9, f"WARNING emitted too prematurely at {elapsed_s:.3f}s"

        # Verify LocalClock transitioned to fallback mode
        assert client.local_clock.is_fallback_mode() is True

    finally:
        client.close()
        simclock_logger.removeHandler(handler)
        server.stop()


# ==============================================================================
# Protocol: SEND_REQ and GRANT Test
# ==============================================================================
def test_simclock_gate_send_and_grant_protocol():
    """Verify TICK/SEND_REQ/GRANT interactive stepping protocol."""
    host = "127.0.0.100"
    port = get_free_port(host)

    server = SimClockServer(host=host, port=port, tick_interval_s=0.010)
    server.start()
    server.pause()  # Interactive stepping: hold requests until grant

    client = SimClockClient(host=host, port=port)
    client.start()

    try:
        # Wait for client to connect
        time.sleep(0.05)

        # Synchronously call gate_send in a background thread
        unblocked_event = threading.Event()

        def do_gate_send():
            ok = client.gate_send_sync(seq_hint="Msg1_RRCSetupRequest", timeout=5.0)
            if ok:
                unblocked_event.set()

        t_client = threading.Thread(target=do_gate_send, daemon=True)
        t_client.start()

        # Server sees SEND_REQ in pending requests
        t_wait = time.monotonic()
        while not server._pending_requests and time.monotonic() - t_wait < 2.0:
            time.sleep(0.02)
        assert len(server._pending_requests) == 1
        assert server._pending_requests[0][1] == "Msg1_RRCSetupRequest"

        # Client is currently blocked
        assert unblocked_event.is_set() is False

        # Collector grants permission
        granted = server.grant("Msg1_RRCSetupRequest", delta_ms=10)
        assert granted is True

        # Client unblocks
        assert unblocked_event.wait(timeout=2.0) is True

    finally:
        client.close()
        server.stop()


# ==============================================================================
# Unit tests killing mutations D4, D6, D7, D8, D13, D14, D15 (Review 6)
# ==============================================================================

def test_d4_simclock_exact_boundary():
    """Kill D4: SimClock timer đúng hạn biên trễ 1 lượt."""
    clock = SimClock(initial_ms=0)
    ran: List[int] = []
    clock.call_at(10000, lambda: ran.append(clock.now_ms()))
    clock.advance_by(10000)
    assert ran == [10000], f"Timer scheduled for 10000 should run when advanced to 10000, ran={ran}"
    assert clock.now_ms() == 10000


def test_d6_localclock_cancel():
    """Kill D6: LocalClock bỏ kiểm cancelled."""
    lc = LocalClock(timeout_s=100.0)
    ran: List[int] = []
    h = lc.call_at(100, lambda: ran.append(1))
    lc.cancel(h)
    lc.on_tick(200)
    assert len(ran) == 0, f"Cancelled timer must not run, ran={ran}"
    lc.close()


def test_d7_localclock_same_expiry_fifo_order():
    """Kill D7: LocalClock cùng hạn chạy theo thứ tự đăng ký."""
    lc = LocalClock(timeout_s=100.0)
    order: List[int] = []
    lc.call_at(100, lambda: order.append(1))
    lc.call_at(100, lambda: order.append(2))
    lc.call_at(100, lambda: order.append(3))
    lc.on_tick(150)
    assert order == [1, 2, 3], f"Timers with same expiry must run in FIFO registration order, got {order}"
    lc.close()


def test_d8_localclock_exact_boundary_tick():
    """Kill D8: LocalClock chạy timer trễ 1 TICK (on_tick 5990 vs 6000)."""
    lc = LocalClock(timeout_s=100.0)
    fired: List[int] = []
    lc.call_at(6000, lambda: fired.append(lc.now_ms()))

    lc.on_tick(5990)
    assert len(fired) == 0, f"Timer at 6000 must NOT fire at tick 5990, fired={fired}"

    lc.on_tick(6000)
    assert len(fired) == 1, f"Timer at 6000 MUST fire at tick 6000, fired={fired}"
    assert fired[0] == 6000
    lc.close()


def test_d13_grant_seq_hint_selective():
    """Kill D13: grant bỏ qua seq_hint (luôn lấy đầu)."""
    port = get_free_port()
    server = SimClockServer(host="127.0.0.100", port=port, sim_clock=SimClock())
    server.pause()

    dummy1 = socket.socket()
    dummy2 = socket.socket()
    try:
        with server._req_lock:
            server._pending_requests.append((dummy1, "hint_first"))
            server._pending_requests.append((dummy2, "hint_second"))

        # Grant specific second hint
        ok = server.grant(seq_hint="hint_second", delta_ms=0)
        assert ok is True

        with server._req_lock:
            assert len(server._pending_requests) == 1
            assert server._pending_requests[0][1] == "hint_first", (
                f"grant(hint_second) should leave hint_first in queue, but queue has: {server._pending_requests}"
            )
    finally:
        dummy1.close()
        dummy2.close()


def test_d14_grant_advances_virtual_time():
    """Kill D14: grant không tiến giờ."""
    port = get_free_port()
    server = SimClockServer(host="127.0.0.100", port=port, sim_clock=SimClock(0))
    server.pause()

    dummy = socket.socket()
    try:
        with server._req_lock:
            server._pending_requests.append((dummy, "test_hint"))

        assert server.clock.now_ms() == 0
        server.grant(seq_hint="test_hint", delta_ms=10)
        assert server.clock.now_ms() == 10, (
            f"grant(delta_ms=10) must advance clock to 10, got {server.clock.now_ms()}"
        )
    finally:
        dummy.close()


def test_d12_grant_sends_grant_when_no_hint():
    """Kill D12: grant không gửi GRANT khi không có hint."""
    port = get_free_port()
    server = SimClockServer(host="127.0.0.100", port=port)
    server.start()
    server.pause()

    client = SimClockClient(host="127.0.0.100", port=port)
    client.start()
    time.sleep(0.05)

    res = []

    def do_send():
        ok = client.gate_send_sync("", timeout=2.0)
        res.append(ok)

    t1 = threading.Thread(target=do_send)
    t1.start()
    time.sleep(0.05)
    assert server.grant(seq_hint=None) is True
    t1.join(timeout=3.0)
    assert res == [True], f"gate_send_sync without hint must receive GRANT, got {res}"
    client.close()
    server.stop()


def test_d15_gate_send_sync_clears_old_grant():
    """Kill D15: gate_send_sync không xóa GRANT cũ."""
    port = get_free_port()
    server = SimClockServer(host="127.0.0.100", port=port)
    server.start()
    server.pause()

    client = SimClockClient(host="127.0.0.100", port=port)
    client.start()
    time.sleep(0.05)

    try:
        # First send (no hint) is granted
        t1 = threading.Thread(target=lambda: client.gate_send_sync("", timeout=2.0))
        t1.start()
        time.sleep(0.05)
        assert server.grant(seq_hint=None) is True
        t1.join(timeout=2.0)

        # Second send (no hint) is NOT granted by server -> must timeout and return False
        res2 = client.gate_send_sync("", timeout=0.2)
        assert res2 is False, "Second gate_send_sync must return False when not granted"
    finally:
        client.close()
        server.stop()


def test_timer_callback_gate_send_sync_p13():
    """T02-1 / P13: Timer callback calls gate_send_sync without deadlock."""
    port = get_free_port()
    server = SimClockServer(host="127.0.0.100", port=port)
    server.start()

    client = SimClockClient(host="127.0.0.100", port=port, local_clock=LocalClock(timeout_s=3.0))
    client.start()
    time.sleep(0.05)

    result = {}

    def on_expiry():
        t0 = time.monotonic()
        ok = client.gate_send_sync("retx", timeout=2.0)
        result["ok"] = ok
        result["duration"] = time.monotonic() - t0

    client.local_clock.call_at(client.local_clock.now_ms() + 50, on_expiry)
    time.sleep(0.5)

    try:
        assert result.get("ok") is True, f"gate_send_sync from timer callback failed: {result}"
        assert result.get("duration", 99) < 0.5, f"gate_send_sync took too long: {result}"
    finally:
        client.close()
        server.stop()


def test_call_later_and_monotonic_bounds():
    """T02-5: call_later API and monotonic advance protection."""
    clock = SimClock(1000)
    seen = []
    clock.call_later(200, lambda: seen.append(clock.now_ms()))
    clock.advance_by(300)
    assert seen == [1200]
    assert clock.now_ms() == 1300

    # Negative delta does not regress clock
    clock.advance_by(-500)
    assert clock.now_ms() == 1300

    with pytest.raises(ValueError):
        clock.call_later(-50, lambda: None)

