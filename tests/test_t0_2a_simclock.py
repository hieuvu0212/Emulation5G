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


@pytest.mark.slow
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
        tick_deadline = time.monotonic() + 1.0
        while server.clock.now_ms() < 500 and time.monotonic() < tick_deadline:
            time.sleep(0.01)

        # PAUSE master clock
        server.pause()
        pause_start = time.monotonic()

        # Maintain pause for at least 8.0 seconds of real time
        pause_deadline = pause_start + 8.05
        while time.monotonic() < pause_deadline:
            time.sleep(0.05)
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
@pytest.mark.slow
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
        assert server._pending_requests[0][1].startswith("Msg1_RRCSetupRequest")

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


# ==============================================================================
# Unit tests killing mutations E2..E5, E7, E9..E14 (Review 7 / T02-10) & P15..P19
# ==============================================================================

def test_e2_localclock_callback_exception_handled():
    """Kill E2: LocalClock catches callback exception and fires subsequent timer."""
    lc = LocalClock(timeout_s=100.0)
    ran = []

    def boom():
        raise RuntimeError("boom")

    lc.call_at(100, boom)
    lc.call_at(200, lambda: ran.append(2))
    lc.on_tick(300)
    assert ran == [2], f"Subsequent timer must execute even if earlier callback raised, ran={ran}"
    lc.close()


def test_e3_simclockserver_ticker_exception_handled():
    """Kill E3: SimClockServer ticker loop catches exception and keeps ticking."""
    port = get_free_port()
    server = SimClockServer(host="127.0.0.100", port=port, tick_interval_s=0.010)
    server.start()

    orig_advance = server.clock.advance_by
    called = [False]

    def flaky_advance(delta_ms: int) -> None:
        if not called[0]:
            called[0] = True
            raise RuntimeError("ticker advance error")
        return orig_advance(delta_ms)

    server.clock.advance_by = flaky_advance

    time.sleep(0.2)
    try:
        assert called[0] is True, "flaky_advance must have been called"
        assert server.clock.now_ms() >= 50, f"Clock should continue advancing, got {server.clock.now_ms()}"
        assert server._ticker_thread is not None and server._ticker_thread.is_alive(), "Ticker thread must stay alive"
    finally:
        server.stop()


def test_e4_simclockclient_malformed_tick_handled():
    """Kill E4: Malformed TICK does not crash client recv thread."""
    port = get_free_port()
    fake_server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    fake_server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    fake_server.bind(("127.0.0.100", port))
    fake_server.listen(1)

    client = SimClockClient(host="127.0.0.100", port=port, local_clock=LocalClock(timeout_s=100.0))
    client.start()
    conn, _ = fake_server.accept()

    try:
        conn.sendall(b"TICK abc\nTICK 200\n")
        time.sleep(0.1)
        assert client.local_clock.now_ms() == 200, f"Client should parse TICK 200, got {client.local_clock.now_ms()}"
        assert client._recv_thread is not None and client._recv_thread.is_alive(), "Recv thread must stay alive"
    finally:
        client.close()
        conn.close()
        fake_server.close()


def test_e5_simclockclient_max_line_limit():
    """Kill E5: Line > 1024 bytes without newline disconnects client."""
    port = get_free_port()
    fake_server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    fake_server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    fake_server.bind(("127.0.0.100", port))
    fake_server.listen(1)

    client = SimClockClient(host="127.0.0.100", port=port, local_clock=LocalClock(timeout_s=100.0))
    client.start()
    conn, _ = fake_server.accept()

    try:
        conn.sendall(b"X" * 2000)
        time.sleep(0.1)
        assert client._recv_thread is not None
        client._recv_thread.join(timeout=0.5)
        assert not client._recv_thread.is_alive(), "Recv thread should terminate on >1024 bytes without newline"
    finally:
        client.close()
        conn.close()
        fake_server.close()


def test_e7_step_mode_queues_when_not_paused():
    """Kill E7: step_mode=True holds SEND_REQ even when clock is not paused."""
    port = get_free_port()
    server = SimClockServer(host="127.0.0.100", port=port)
    server.step_mode = True  # Not paused, but step_mode is active!
    server.start()

    client = SimClockClient(host="127.0.0.100", port=port)
    client.start()
    time.sleep(0.05)

    try:
        ok = client.gate_send_sync("step_test", timeout=0.2)
        assert ok is False, "In step_mode=True, server must not automatically grant"
        with server._req_lock:
            assert len(server._pending_requests) == 1, "Request must be queued in pending_requests"
    finally:
        client.close()
        server.stop()


def test_e9_seq_hint_regex_validation():
    """Kill E9: seq_hint regex validation raises ValueError on illegal characters."""
    client = SimClockClient(host="127.0.0.100", port=9999)
    client._running = True
    client._sock = socket.socket()
    try:
        with pytest.raises(ValueError):
            client.gate_send_sync("invalid hint with spaces")
        with pytest.raises(ValueError):
            client.gate_send_sync("a\nGRANT")
    finally:
        client.close()


def test_e10_fallback_bypasses_gate_send_sync():
    """Kill E10: fallback mode immediately returns True even when socket is connected."""
    port = get_free_port()
    server = SimClockServer(host="127.0.0.100", port=port)
    server.start()
    server.pause()

    client = SimClockClient(host="127.0.0.100", port=port)
    client.start()
    time.sleep(0.05)

    try:
        client.local_clock._trigger_fallback()
        assert client.local_clock.is_fallback_mode() is True
        t0 = time.monotonic()
        ok = client.gate_send_sync("fallback_bypass", timeout=1.0)
        assert ok is True, "gate_send_sync must return True in fallback mode"
        assert time.monotonic() - t0 < 0.1, "gate_send_sync must return immediately"
    finally:
        client.close()
        server.stop()


def test_e11_watchdog_does_not_arm_before_first_sync():
    """Kill E11: LocalClock watchdog does not trigger fallback before first TICK."""
    lc = LocalClock(timeout_s=0.08)
    time.sleep(0.18)
    try:
        assert lc.is_fallback_mode() is False, "Watchdog must not trigger fallback before first TICK"
    finally:
        lc.close()


def test_e12_fallback_executes_scheduled_timers():
    """Kill E12: Fallback mode fires scheduled protocol timers."""
    lc = LocalClock(timeout_s=0.05)
    lc.on_tick(100)
    time.sleep(0.12)
    assert lc.is_fallback_mode() is True

    fired = []
    lc.call_later(50, lambda: fired.append(lc.now_ms()))
    time.sleep(0.15)
    try:
        assert len(fired) == 1, f"Fallback timer should fire, got {fired}"
    finally:
        lc.close()


def test_e13_resynchronization_from_fallback():
    """Kill E13: LocalClock exits fallback mode upon receiving TICK."""
    lc = LocalClock(timeout_s=0.05)
    lc.on_tick(100)
    time.sleep(0.12)
    assert lc.is_fallback_mode() is True

    # Master resumes with TICK
    lc.on_tick(110)
    try:
        assert lc.is_fallback_mode() is False, "LocalClock must exit fallback mode upon TICK"
        assert lc.now_ms() >= 110, "Virtual time must not regress"
    finally:
        lc.close()


def test_e14_ticker_deadline_compensation_rate():
    """Kill E14: Ticker maintains ratio >= 0.98 of virtual to real time via deadline compensation."""
    port = get_free_port()
    server = SimClockServer(host="127.0.0.100", port=port, tick_interval_s=0.010)
    server.start()
    try:
        time.sleep(0.2)
        t_real_0 = time.monotonic()
        t_sim_0 = server.clock.now_ms()

        time.sleep(1.5)
        t_real_1 = time.monotonic()
        t_sim_1 = server.clock.now_ms()
    finally:
        server.stop()

    dt_real = t_real_1 - t_real_0
    dt_sim = (t_sim_1 - t_sim_0) / 1000.0
    ratio = dt_sim / dt_real
    assert ratio >= 0.98, f"Drift compensation ratio must be >= 0.98, got {ratio:.4f} (sim={dt_sim*1000:.1f}ms, real={dt_real:.3f}s)"


def test_p15_async_gate_send_selective_grant():
    """P15: async gate_send(A) and gate_send(B), grant(A) only releases A."""
    import asyncio
    port = get_free_port()
    server = SimClockServer(host="127.0.0.100", port=port)
    server.start()
    server.pause()

    client = SimClockClient(host="127.0.0.100", port=port)
    client.start()
    time.sleep(0.05)

    async def run_async():
        ta = asyncio.create_task(client.gate_send("A", timeout=0.5))
        await asyncio.sleep(0.02)
        tb = asyncio.create_task(client.gate_send("B", timeout=0.3))

        t_wait = time.monotonic()
        while len(server._pending_requests) < 2 and time.monotonic() - t_wait < 1.0:
            await asyncio.sleep(0.02)

        server.grant("A")
        ra = await ta
        rb = await tb
        return ra, rb

    try:
        ra, rb = asyncio.run(run_async())
        assert ra is True, "A must be granted"
        assert rb is False, "B must NOT be released when granting A"
    finally:
        client.close()
        server.stop()


def test_p18_localclock_now_ms_unblocked_during_timer_callback():
    """P18: LocalClock now_ms() is unblocked (<0.05s) while timer callback is executing."""
    port = get_free_port()
    server = SimClockServer(host="127.0.0.100", port=port)
    server.step_mode = True
    server.start()

    client = SimClockClient(host="127.0.0.100", port=port, local_clock=LocalClock(timeout_s=3.0))
    client.start()
    time.sleep(0.05)

    try:
        client.local_clock.call_later(20, lambda: client.gate_send_sync("retx", timeout=1.0))
        t_wait = time.monotonic()
        while not server._pending_requests and time.monotonic() - t_wait < 1.0:
            time.sleep(0.02)

        t0 = time.monotonic()
        curr = client.local_clock.now_ms()
        dur = time.monotonic() - t0
        assert dur < 0.05, f"now_ms() took {dur:.4f}s; must be < 0.05s while callback is waiting"

        server.grant("retx")
    finally:
        client.close()
        server.stop()


def test_p19_grant_callback_exception_preserves_pause():
    """P19: Callback raising error during grant does not leak exception and clock stays paused."""
    port = get_free_port()
    server = SimClockServer(host="127.0.0.100", port=port)
    server.start()
    server.pause()

    client = SimClockClient(host="127.0.0.100", port=port)
    client.start()
    time.sleep(0.05)

    def boom():
        raise RuntimeError("boom")

    server.clock.call_later(1, boom)

    t_client = threading.Thread(target=lambda: client.gate_send_sync("m", timeout=1.0), daemon=True)
    t_client.start()

    t_wait = time.monotonic()
    while not server._pending_requests and time.monotonic() - t_wait < 1.0:
        time.sleep(0.02)

    try:
        server.grant("m", delta_ms=5)
    except Exception as e:
        pytest.fail(f"grant() leaked exception: {e}")

    t_client.join(timeout=1.0)
    assert server.clock.is_paused() is True, "Clock must remain paused after grant"
    sim_a = server.clock.now_ms()
    time.sleep(0.15)
    assert server.clock.now_ms() == sim_a, "Simulation time must not advance while paused"
    client.close()
    server.stop()


def test_f1_grant_specific_newer_waiter():
    """Kill F1: GRANT thả đúng waiter theo req_id, không lấy waiter cũ nhất bừa bãi."""
    import asyncio
    port = get_free_port()
    server = SimClockServer(host="127.0.0.100", port=port)
    server.start()
    server.pause()

    client = SimClockClient(host="127.0.0.100", port=port)
    client.start()
    time.sleep(0.05)

    async def run_test():
        ta = asyncio.create_task(client.gate_send("A", timeout=0.8))
        await asyncio.sleep(0.02)
        tb = asyncio.create_task(client.gate_send("B", timeout=0.8))

        t0 = time.monotonic()
        while len(server._pending_requests) < 2 and time.monotonic() - t0 < 1.0:
            await asyncio.sleep(0.02)

        # Grant B (the NEWER waiter), NOT A
        server.grant("B")

        done, pending = await asyncio.wait([ta, tb], timeout=0.15)
        assert tb in done, "B (newer waiter) must be released by grant('B')"
        assert ta in pending, "A (older waiter) must still be pending"

        server.grant("A")
        await asyncio.gather(ta, tb)

    try:
        asyncio.run(run_test())
    finally:
        client.close()
        server.stop()


def test_f2_and_f4_async_duplicate_hint_unique_ids():
    """Kill F2 and F4: req_id phải có số đếm tăng dần, không trùng nhau khi hint trùng."""
    import asyncio
    port = get_free_port()
    server = SimClockServer(host="127.0.0.100", port=port)
    server.start()
    server.pause()

    client = SimClockClient(host="127.0.0.100", port=port)
    client.start()
    time.sleep(0.05)

    async def run_test():
        t1 = asyncio.create_task(client.gate_send("msg", timeout=0.8))
        await asyncio.sleep(0.02)
        t2 = asyncio.create_task(client.gate_send("msg", timeout=0.8))

        t0 = time.monotonic()
        while len(server._pending_requests) < 2 and time.monotonic() - t0 < 1.0:
            await asyncio.sleep(0.02)

        assert len(server._pending_requests) == 2
        id1 = server._pending_requests[0][1]
        id2 = server._pending_requests[1][1]
        assert id1 != id2, f"Two identical hints must have unique req_ids, got id1={id1}, id2={id2}"
        assert id1 != "msg", "req_id must include counter, not just hint"
        assert id2 != "msg", "req_id must include counter, not just hint"

        server.grant()
        server.grant()
        await asyncio.gather(t1, t2)

    try:
        asyncio.run(run_test())
    finally:
        client.close()
        server.stop()


def test_f3_sync_duplicate_hint_unique_ids():
    """Kill F3: gate_send_sync req_id phải có số đếm, không được bằng seq_hint."""
    port = get_free_port()
    server = SimClockServer(host="127.0.0.100", port=port)
    server.start()
    server.pause()

    client = SimClockClient(host="127.0.0.100", port=port)
    client.start()
    time.sleep(0.05)

    t1 = threading.Thread(target=lambda: client.gate_send_sync("sync_hint", timeout=0.8), daemon=True)
    t2 = threading.Thread(target=lambda: client.gate_send_sync("sync_hint", timeout=0.8), daemon=True)
    t1.start()
    time.sleep(0.02)
    t2.start()

    t0 = time.monotonic()
    while len(server._pending_requests) < 2 and time.monotonic() - t0 < 1.0:
        time.sleep(0.02)

    assert len(server._pending_requests) == 2
    id1 = server._pending_requests[0][1]
    id2 = server._pending_requests[1][1]
    assert id1 != id2, f"Two sync requests must have unique req_ids, got id1={id1}, id2={id2}"
    assert id1 != "sync_hint", f"sync req_id must have counter, got {id1}"
    assert id2 != "sync_hint", f"sync req_id must have counter, got {id2}"

    server.grant()
    server.grant()
    t1.join(timeout=0.5)
    t2.join(timeout=0.5)
    client.close()
    server.stop()


def test_f5_grant_no_prefix_hijack():
    """Kill F5: grant('A') không được khớp nhầm 'AB'."""
    port = get_free_port()
    server = SimClockServer(host="127.0.0.100", port=port)
    server.start()
    server.pause()

    client = SimClockClient(host="127.0.0.100", port=port)
    client.start()
    time.sleep(0.05)

    res = {}
    def send_fn(h, to=0.8):
        res[h] = client.gate_send_sync(h, timeout=to)

    t_ab = threading.Thread(target=send_fn, args=("AB", 0.25), daemon=True)
    t_a = threading.Thread(target=send_fn, args=("A", 0.8), daemon=True)
    t_ab.start()
    time.sleep(0.03)
    t_a.start()

    t0 = time.monotonic()
    while len(server._pending_requests) < 2 and time.monotonic() - t0 < 1.0:
        time.sleep(0.02)

    assert len(server._pending_requests) == 2
    ok = server.grant("A")
    assert ok is True

    t_a.join(timeout=0.5)
    t_ab.join(timeout=0.6)

    assert res.get("A") is True, "A must be granted"
    assert res.get("AB") is False, "AB must NOT be granted when granting A"
    with server._req_lock:
        assert len(server._pending_requests) == 1
        assert server._pending_requests[0][1].startswith("AB.")

    # Test 64-char hint can be granted
    hint64 = "x" * 64
    t64 = threading.Thread(target=send_fn, args=(hint64, 0.8), daemon=True)
    t64.start()
    t0 = time.monotonic()
    while len(server._pending_requests) < 2 and time.monotonic() - t0 < 1.0:
        time.sleep(0.02)
    server.grant(hint64)
    t64.join(timeout=0.5)
    assert res.get(hint64) is True, "64-char hint must be granted successfully"

    server.grant("AB")
    client.close()
    server.stop()


def test_f6_simclock_safe_cb_and_step_exception():
    """Kill F6: SimClock.call_at bọc safe_cb, callback lỗi không làm nổ grant và callback sau vẫn chạy."""
    clock = SimClock(10)
    clock.pause()
    port = get_free_port()
    server = SimClockServer(host="127.0.0.100", port=port, sim_clock=clock)
    server.start()

    records = []
    def bad_cb():
        records.append("bad")
        raise RuntimeError("boom")

    def good_cb():
        records.append("good")

    clock.call_at(11, bad_cb)
    clock.call_at(12, good_cb)

    dummy = socket.socket()
    try:
        with server._req_lock:
            server._pending_requests.append((dummy, "req.1"))

        ok = server.grant(delta_ms=5)
        assert ok is True
        assert records == ["bad", "good"], f"Both callbacks must execute, got {records}"
        assert clock.now_ms() == 15, f"Clock must reach 15, got {clock.now_ms()}"
    finally:
        dummy.close()
        server.stop()


def test_f9_resync_clock_monotonic_no_regression():
    """Kill F9: Thoát fallback giờ ảo không đi lùi về t_ms."""
    lc = LocalClock(timeout_s=0.1)
    lc.on_tick(100)
    time.sleep(0.35)
    assert lc.is_fallback_mode() is True
    fb_time = lc.now_ms()
    assert fb_time >= 300, f"Fallback time should be well ahead, got {fb_time}"

    lc.on_tick(110)
    assert lc.is_fallback_mode() is False
    curr = lc.now_ms()
    assert curr >= fb_time, f"LocalClock time regressed! curr={curr} < fb_time={fb_time}"
    assert curr >= 110
    lc.close()


def test_f11_f12_pre_sync_call_later_deferred_to_first_tick():
    """Kill F11 and F12: call_later trước TICK đầu phải hoãn và tính hạn từ t_ms đầu tiên."""
    lc = LocalClock(timeout_s=1.0)
    ran = []
    lc.call_later(1000, lambda: ran.append(lc.now_ms()))

    lc.on_tick(5000)
    assert ran == [], "Timer with 1000ms delay scheduled at TICK 5000 must NOT fire at 5000 (expiry 6000)"

    lc.on_tick(5990)
    assert ran == [], "Timer must NOT fire at TICK 5990"

    lc.on_tick(6000)
    assert ran == [6000], f"Timer must fire at TICK 6000, got {ran}"
    lc.close()


def test_p22_gate_send_sync_no_hint_single_grant():
    """P22 / T02-15: Two gate_send_sync() calls without hint, single grant releases only one."""
    port = get_free_port()
    server = SimClockServer(host="127.0.0.100", port=port)
    server.start()
    server.pause()

    client = SimClockClient(host="127.0.0.100", port=port)
    client.start()
    time.sleep(0.05)

    res = []
    def g():
        res.append(client.gate_send_sync(timeout=0.8))

    t1 = threading.Thread(target=g, daemon=True)
    t2 = threading.Thread(target=g, daemon=True)
    t1.start()
    time.sleep(0.03)
    t2.start()

    t0 = time.monotonic()
    while len(server._pending_requests) < 2 and time.monotonic() - t0 < 1.0:
        time.sleep(0.02)

    server.grant()
    t1.join(timeout=1.0)
    t2.join(timeout=1.0)

    assert sorted(res) == [False, True], f"Expected one True and one False, got {res}"
    with server._req_lock:
        assert len(server._pending_requests) == 1, f"Expected 1 remaining request in server, got {len(server._pending_requests)}"

    server.grant()
    client.close()
    server.stop()


def test_g6_naked_grant_does_not_release_sync_waiters():
    """T02-21 / Kill G6: Fake server sends naked 'GRANT\\n', all sync waiters timeout and return False."""
    port = get_free_port()
    fake_server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    fake_server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    fake_server.bind(("127.0.0.100", port))
    fake_server.listen(1)

    client = SimClockClient(host="127.0.0.100", port=port, local_clock=LocalClock(timeout_s=100.0))
    client.start()
    conn, _ = fake_server.accept()

    res = []
    def waiter():
        res.append(client.gate_send_sync(seq_hint="req", timeout=0.25))

    t1 = threading.Thread(target=waiter, daemon=True)
    t2 = threading.Thread(target=waiter, daemon=True)
    t1.start()
    t2.start()

    # Read the two SEND_REQ lines from client
    time.sleep(0.05)
    # Server sends naked GRANT (without req_id)
    conn.sendall(b"GRANT\n")

    t1.join(timeout=0.6)
    t2.join(timeout=0.6)

    try:
        assert res == [False, False], f"Expected both waiters to timeout [False, False], got {res}"
    finally:
        client.close()
        conn.close()
        fake_server.close()


def test_g8_grant_exact_full_id_releases_later_request():
    """T02-22 / Kill G8: Granting exact full id of the second request releases second and leaves first."""
    port = get_free_port()
    server = SimClockServer(host="127.0.0.100", port=port)
    server.start()
    server.pause()

    client = SimClockClient(host="127.0.0.100", port=port)
    client.start()
    time.sleep(0.05)

    res = {}
    def waiter(name: str, to: float):
        res[name] = client.gate_send_sync(seq_hint="A", timeout=to)

    t1 = threading.Thread(target=waiter, args=("first", 0.3), daemon=True)
    t2 = threading.Thread(target=waiter, args=("second", 0.6), daemon=True)
    t1.start()
    time.sleep(0.03)
    t2.start()

    t0 = time.monotonic()
    while len(server._pending_requests) < 2 and time.monotonic() - t0 < 1.0:
        time.sleep(0.02)

    with server._req_lock:
        assert len(server._pending_requests) == 2
        id_second = server._pending_requests[1][1]

    # Grant specifically by full ID of the second request
    ok = server.grant(seq_hint=id_second)
    assert ok is True, f"server.grant({id_second}) must succeed"

    t1.join(timeout=0.8)
    t2.join(timeout=0.8)

    try:
        assert res.get("first") is False, f"First request should timeout (False), got {res.get('first')}"
        assert res.get("second") is True, f"Second request should be granted (True), got {res.get('second')}"
        with server._req_lock:
            assert len(server._pending_requests) == 1, "First request should still be pending at server"
    finally:
        server.grant()
        client.close()
        server.stop()


def test_d9_repeating_tick_during_pause_prevents_fallback():
    """Kill D9: repeated TICK with same or lower timestamp keeps LocalClock alive during pause (PLAN §8.3 mục 4)."""
    clock = LocalClock(timeout_s=0.25)
    try:
        # First tick syncs to 100 ms
        clock.on_tick(100)
        assert clock.now_ms() == 100
        assert not clock.is_fallback_mode()

        # Master is paused at 100 ms and sends heartbeat TICK 100 every 0.05 s for 0.75 s (> 3x timeout_s)
        for _ in range(15):
            time.sleep(0.05)
            clock.on_tick(100)
            assert not clock.is_fallback_mode(), (
                "LocalClock must not enter fallback while receiving repeated heartbeat TICKs during pause"
            )

        assert clock.now_ms() == 100

        # Part 2: After recovering from fallback where local time > master time
        # Let clock timeout into fallback mode
        time.sleep(0.35)
        assert clock.is_fallback_mode(), "LocalClock must enter fallback after timeout"
        fb_time = clock.now_ms()
        assert fb_time >= 100

        # Master reconnects with timestamp 50 ms (lower than local time)
        clock.on_tick(50)
        assert not clock.is_fallback_mode(), "LocalClock must exit fallback upon receiving master TICK"

        # Repeated lower ticks (50 ms) must keep LocalClock alive and prevent re-entering fallback
        for _ in range(7):  # 0.35 s > 0.25 s timeout_s
            time.sleep(0.05)
            clock.on_tick(50)
            assert not clock.is_fallback_mode(), (
                "Repeating lower ticks after resync must prevent clock from re-entering fallback"
            )
    finally:
        clock.close()



