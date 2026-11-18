"""Virtual Simulation Clock (SimClock & LocalClock) for Multi-Process Emu5G.

References:
- SPEC.md §5 mục 4: Simulation Time & Interactive Stepping (Virtual Clock) / NF tắt đột ngột.
- PLAN.md §8.1 - §8.3: SimClock Central Collector, LocalClock NF, and TICK/SEND_REQ/GRANT Protocol.
- 3GPP TS 24.501, TS 38.331: Telecom Protocol Timers (T300, T3510, T3550, T3560, etc.).

Constraints:
- Prohibit asyncio.sleep or time.time for 3GPP protocol timers (only used for tick intervals and test measurements).
- Central Collector is the single source of truth (Master SimClock).
- Network Functions maintain LocalClock, strictly advancing only upon receiving TICK {t_ms}.
- If Central Collector is disconnected or silent for > 3.0s real time, LocalClock emits a WARNING log
  and falls back to local monotonic time to allow graceful termination and resource release.
"""

from __future__ import annotations

import asyncio
import logging
import queue
import re
import socket
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger("emu5g.simclock")


class TimerHandle:
    """Handle for a scheduled simulation timer."""

    def __init__(
        self,
        expiry_sim_ms: int,
        callback: Callable[..., Any],
        seq: int = 0,
        args: tuple = (),
        kwargs: Optional[dict] = None,
    ):
        self.expiry_sim_ms = expiry_sim_ms
        self.callback = callback
        self.seq = seq
        self.args = args
        self.kwargs = kwargs or {}
        self.cancelled = False

    def cancel(self) -> None:
        """Cancel this timer."""
        self.cancelled = True

    def __repr__(self) -> str:
        return f"<TimerHandle expiry={self.expiry_sim_ms}ms seq={self.seq} cancelled={self.cancelled}>"


class SimClock:
    """Master simulation clock running inside Central Collector.

    Maintains virtual time in milliseconds (`now_ms`), manages scheduled timers,
    and supports pause, resume, and controlled step-advancement.
    """

    def __init__(self, initial_ms: int = 0) -> None:
        self._now_ms: int = initial_ms
        self._paused: bool = False
        self._seq: int = 0
        self._timers: List[TimerHandle] = []
        self._lock = threading.RLock()

    def now_ms(self) -> int:
        """Return current virtual simulation time in milliseconds."""
        with self._lock:
            return self._now_ms

    def is_paused(self) -> bool:
        """Return True if the clock is currently paused."""
        with self._lock:
            return self._paused

    def pause(self) -> None:
        """Pause simulation time advancement."""
        with self._lock:
            self._paused = True

    def resume(self) -> None:
        """Resume simulation time advancement."""
        with self._lock:
            self._paused = False

    def call_at(
        self,
        t_sim_ms: int,
        cb: Callable[..., Any],
        *args: Any,
        **kwargs: Any,
    ) -> TimerHandle:
        """Schedule a callback at virtual timestamp `t_sim_ms`.

        Timers with identical expiry timestamps are executed strictly in order
        of registration. Past timestamps are clamped to current virtual time
        to maintain strict monotonicity.
        """
        def safe_cb(*cb_args: Any, **cb_kwargs: Any) -> Any:
            try:
                return cb(*cb_args, **cb_kwargs)
            except Exception:
                logger.exception("SimClock timer callback error")

        with self._lock:
            t_sim_ms = max(self._now_ms, t_sim_ms)
            self._seq += 1
            handle = TimerHandle(
                expiry_sim_ms=t_sim_ms,
                callback=safe_cb,
                seq=self._seq,
                args=args,
                kwargs=kwargs,
            )
            self._timers.append(handle)
            self._timers.sort(key=lambda t: (t.expiry_sim_ms, t.seq))
            return handle

    def call_later(
        self,
        delay_ms: int,
        cb: Callable[..., Any],
        *args: Any,
        **kwargs: Any,
    ) -> TimerHandle:
        """Schedule a callback after `delay_ms` relative to current virtual time."""
        if delay_ms < 0:
            raise ValueError(f"delay_ms must be non-negative, got {delay_ms}")
        return self.call_at(self.now_ms() + delay_ms, cb, *args, **kwargs)

    def cancel(self, handle: TimerHandle) -> None:
        """Cancel a scheduled timer."""
        with self._lock:
            handle.cancel()

    def step(self, delta_ms: int = 1) -> None:
        """Advance virtual time by `delta_ms` even when paused (for stepping)."""
        with self._lock:
            was_paused = self._paused
            self._paused = False
            try:
                self.advance_by(delta_ms)
            finally:
                self._paused = was_paused

    def advance_to_next_timer(self) -> int:
        """Advance virtual time to the expiry of the nearest pending timer."""
        with self._lock:
            active = [t.expiry_sim_ms for t in self._timers if not t.cancelled]
            if not active:
                return self._now_ms
            nearest = min(active)
            delta = max(0, nearest - self._now_ms)
            if delta > 0:
                self.step(delta)
            return self._now_ms

    def advance_by(self, delta_ms: int) -> None:
        """Advance virtual time by `delta_ms` and fire due timers.

        If the clock is paused, virtual time does not advance and 0 timers fire.
        Callbacks that register new timers during advancement are properly executed
        in exact sorted order.
        """
        with self._lock:
            if delta_ms < 0:
                logger.warning("SimClock.advance_by called with negative delta_ms=%d; ignoring", delta_ms)
                return

            if self._paused:
                return

            target = self._now_ms + delta_ms
            while True:
                # Maintain stable sorted order (expiry_sim_ms, seq)
                self._timers.sort(key=lambda t: (t.expiry_sim_ms, t.seq))
                if not self._timers or self._timers[0].expiry_sim_ms > target:
                    break

                timer = self._timers.pop(0)
                if not timer.cancelled:
                    self._now_ms = timer.expiry_sim_ms
                    timer.callback(*timer.args, **timer.kwargs)

            self._now_ms = target


class LocalClock:
    """Local simulation clock maintained by each Network Function (NF).

    Strictly advances only upon receiving `TICK {t_ms}` from Central Collector.
    Monitors last TICK arrival via `time.monotonic()`. If no TICK is received
    for > 3.0s real time, logs a WARNING and switches to monotonic fallback mode
    (PLAN.md §8.3 item 4).
    """

    FALLBACK_WARNING_MSG = (
        "WARNING: Central Collector disconnected for >3.0s (real time), "
        "switching to local monotonic fallback clock"
    )

    def __init__(self, timeout_s: float = 3.0) -> None:
        self._now_ms: int = 0
        self._seq: int = 0
        self._timers: List[TimerHandle] = []
        self._lock = threading.RLock()
        self._fire_lock = threading.Lock()

        self._last_tick_mono: float = time.monotonic()
        self._timeout_s: float = timeout_s
        self._synced: bool = False
        self._pending_pre_sync_call_later: List[Tuple[int, TimerHandle]] = []
        self._fallback_mode: bool = False
        self._fallback_base_sim_ms: int = 0
        self._fallback_start_mono: float = 0.0

        self._running: bool = True
        self._watchdog = threading.Thread(
            target=self._watchdog_loop,
            name="LocalClock-Watchdog",
            daemon=True,
        )
        self._watchdog.start()

    def now_ms(self) -> int:
        """Return current virtual simulation time in milliseconds.

        In normal mode, strictly equals last received TICK timestamp.
        In fallback mode, advances monotonically from base sim time.
        """
        with self._lock:
            if self._fallback_mode:
                elapsed_real_ms = int((time.monotonic() - self._fallback_start_mono) * 1000)
                return self._fallback_base_sim_ms + elapsed_real_ms
            return self._now_ms

    def now(self) -> float:
        """Return current virtual simulation time in seconds."""
        return self.now_ms() / 1000.0

    def is_fallback_mode(self) -> bool:
        """Return True if currently operating in monotonic fallback mode."""
        with self._lock:
            return self._fallback_mode

    def call_at(
        self,
        t_sim_ms: int,
        cb: Callable[..., Any],
        *args: Any,
        **kwargs: Any,
    ) -> TimerHandle:
        """Register a local protocol timer. Clamps past time to now_ms."""
        with self._lock:
            t_sim_ms = max(self._now_ms, t_sim_ms)
            self._seq += 1
            handle = TimerHandle(
                expiry_sim_ms=t_sim_ms,
                callback=cb,
                seq=self._seq,
                args=args,
                kwargs=kwargs,
            )
            self._timers.append(handle)
            self._timers.sort(key=lambda t: (t.expiry_sim_ms, t.seq))
            return handle

    def call_later(
        self,
        delay_ms: int,
        cb: Callable[..., Any],
        *args: Any,
        **kwargs: Any,
    ) -> TimerHandle:
        """Register a local protocol timer after `delay_ms` milliseconds.

        If called before the first TICK arrives (_synced is False), expiry is deferred
        and computed relative to the first received TICK timestamp (t_ms + delay_ms).
        """
        if delay_ms < 0:
            raise ValueError(f"delay_ms must be non-negative, got {delay_ms}")
        with self._lock:
            if not self._synced:
                self._seq += 1
                handle = TimerHandle(
                    expiry_sim_ms=0,
                    callback=cb,
                    seq=self._seq,
                    args=args,
                    kwargs=kwargs,
                )
                self._pending_pre_sync_call_later.append((delay_ms, handle))
                return handle
            return self.call_at(self.now_ms() + delay_ms, cb, *args, **kwargs)

    def cancel(self, handle: TimerHandle) -> None:
        """Cancel a scheduled local timer."""
        with self._lock:
            handle.cancel()

    def on_tick(self, t_ms: int) -> None:
        """Process incoming TICK from Central Collector.

        Updates last TICK timestamp and advances local clock to `t_ms`,
        firing due timers in chronological and registration order without holding lock.
        """
        with self._fire_lock, self._lock:
            first_sync = not self._synced
            self._synced = True

            if first_sync and self._pending_pre_sync_call_later:
                for delay_ms, handle in self._pending_pre_sync_call_later:
                    handle.expiry_sim_ms = t_ms + delay_ms
                    self._timers.append(handle)
                self._timers.sort(key=lambda t: (t.expiry_sim_ms, t.seq))
                self._pending_pre_sync_call_later.clear()

            if self._fallback_mode:
                now_fb = self.now_ms()
                self._fallback_mode = False
                skew_ms = now_fb - t_ms
                if skew_ms > 0:
                    logger.warning("LocalClock resync from fallback: master lag detected by %d ms", skew_ms)
                self._now_ms = max(now_fb, t_ms)
                logger.info("Central Collector reconnected, resynchronized (fallback_now=%d, master_tick=%d, new_now=%d)", now_fb, t_ms, self._now_ms)

            self._last_tick_mono = time.monotonic()
            if self._fallback_mode:
                return

            if t_ms > self._now_ms:
                target = t_ms
                while True:
                    self._timers.sort(key=lambda t: (t.expiry_sim_ms, t.seq))
                    if not self._timers or self._timers[0].expiry_sim_ms > target:
                        break

                    timer = self._timers.pop(0)
                    if not timer.cancelled:
                        self._now_ms = timer.expiry_sim_ms
                        self._lock.release()
                        try:
                            timer.callback(*timer.args, **timer.kwargs)
                        except Exception:
                            logger.exception("LocalClock timer callback error")
                        finally:
                            self._lock.acquire()

                self._now_ms = target

    def advance_by(self, delta_ms: int) -> None:
        """Advance local virtual time by delta_ms and fire due timers."""
        self.on_tick(self.now_ms() + delta_ms)

    def _trigger_fallback(self) -> None:
        """Trigger fallback to monotonic clock."""
        with self._lock:
            if self._fallback_mode:
                return
            self._fallback_mode = True
            self._fallback_start_mono = time.monotonic()
            self._fallback_base_sim_ms = self._now_ms
            logger.warning(self.FALLBACK_WARNING_MSG)
            if self._pending_pre_sync_call_later:
                for delay_ms, handle in self._pending_pre_sync_call_later:
                    handle.expiry_sim_ms = self._now_ms + delay_ms
                    self._timers.append(handle)
                self._timers.sort(key=lambda t: (t.expiry_sim_ms, t.seq))
                self._pending_pre_sync_call_later.clear()

    def _watchdog_loop(self) -> None:
        """Background thread monitoring collector heartbeat and firing fallback timers."""
        while self._running:
            time.sleep(0.02)
            with self._fire_lock, self._lock:
                if not self._running:
                    break
                if not self._fallback_mode:
                    if self._synced and time.monotonic() - self._last_tick_mono > self._timeout_s:
                        self._trigger_fallback()
                    elif not self._synced:
                        continue
                else:
                    curr_now = self.now_ms()
                    while True:
                        self._timers.sort(key=lambda t: (t.expiry_sim_ms, t.seq))
                        if not self._timers or self._timers[0].expiry_sim_ms > curr_now:
                            break
                        timer = self._timers.pop(0)
                        if not timer.cancelled:
                            self._now_ms = timer.expiry_sim_ms
                            self._lock.release()
                            try:
                                timer.callback(*timer.args, **timer.kwargs)
                            except Exception:
                                logger.exception("LocalClock fallback timer callback error")
                            finally:
                                self._lock.acquire()

    def close(self) -> None:
        """Stop watchdog thread and clean up resources."""
        self._running = False
        if self._watchdog.is_alive():
            self._watchdog.join(timeout=0.2)


class SimClockServer:
    """Central Collector TCP Master Clock Server.

    Listens on TCP socket (default 127.0.0.100:9999).
    Broadcasts TICK {t_ms}\\n at fixed rhythm (10 ms real = +10 ms sim).
    Handles client SEND_REQ and dispatches GRANT.
    """

    def __init__(
        self,
        host: str = "127.0.0.100",
        port: int = 9999,
        sim_clock: Optional[SimClock] = None,
        tick_interval_s: float = 0.010,
    ) -> None:
        self.host = host
        self.port = port
        self.clock = sim_clock or SimClock()
        self.tick_interval_s = tick_interval_s
        self.step_mode: bool = False

        self._running = False
        self._server_sock: Optional[socket.socket] = None
        self._clients: List[socket.socket] = []
        self._clients_lock = threading.Lock()

        self._pending_requests: List[Tuple[socket.socket, str]] = []
        self._req_lock = threading.Lock()

        self._accept_thread: Optional[threading.Thread] = None
        self._ticker_thread: Optional[threading.Thread] = None

    def start(self) -> None:
        """Start listening and ticking."""
        self._server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server_sock.bind((self.host, self.port))
        self._server_sock.listen(128)
        self._running = True

        self._accept_thread = threading.Thread(
            target=self._accept_loop,
            name="SimClockServer-Accept",
            daemon=True,
        )
        self._accept_thread.start()

        self._ticker_thread = threading.Thread(
            target=self._ticker_loop,
            name="SimClockServer-Ticker",
            daemon=True,
        )
        self._ticker_thread.start()

    def pause(self) -> None:
        """Pause simulation time."""
        self.clock.pause()

    def resume(self) -> None:
        """Resume simulation time."""
        self.clock.resume()

    def grant(self, seq_hint: Optional[str] = None, delta_ms: int = 1) -> bool:
        """Grant pending SEND_REQ and advance simulation time by `delta_ms`."""
        target_item: Optional[Tuple[socket.socket, str]] = None
        with self._req_lock:
            if seq_hint is None:
                if self._pending_requests:
                    target_item = self._pending_requests.pop(0)
            else:
                for idx, (sock, hint) in enumerate(self._pending_requests):
                    if (
                        hint == seq_hint
                        or hint.rsplit(".", 1)[0] == seq_hint
                    ):
                        target_item = self._pending_requests.pop(idx)
                        break

        if target_item is not None:
            client_sock, hint = target_item
            try:
                client_sock.sendall(f"GRANT {hint}\n".encode("utf-8"))
            except (OSError, BrokenPipeError):
                pass

            if delta_ms > 0:
                self.clock.step(delta_ms)
            return True
        return False

    def _accept_loop(self) -> None:
        """Accept incoming NF connections."""
        assert self._server_sock is not None
        while self._running:
            try:
                client_sock, _ = self._server_sock.accept()
                client_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                with self._clients_lock:
                    self._clients.append(client_sock)

                handler = threading.Thread(
                    target=self._client_handler,
                    args=(client_sock,),
                    daemon=True,
                )
                handler.start()
            except (OSError, ValueError):
                break

    def _client_handler(self, client_sock: socket.socket) -> None:
        """Handle incoming messages from an NF client."""
        buf = b""
        while self._running:
            try:
                data = client_sock.recv(4096)
                if not data:
                    break
                buf += data
                if len(buf) > 1024 and b"\n" not in buf:
                    logger.warning("SimClockServer: client exceeded 1024 bytes without newline; disconnecting")
                    break
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    msg = line.decode("utf-8", errors="replace").strip()
                    if msg.startswith("SEND_REQ"):
                        parts = msg.split(maxsplit=1)
                        hint = parts[1] if len(parts) > 1 else ""
                        if not self.clock.is_paused() and not self.step_mode:
                            try:
                                client_sock.sendall(f"GRANT {hint}\n".encode("utf-8"))
                            except (OSError, BrokenPipeError):
                                pass
                        else:
                            with self._req_lock:
                                self._pending_requests.append((client_sock, hint))
            except (OSError, ConnectionResetError):
                break

        with self._clients_lock:
            if client_sock in self._clients:
                self._clients.remove(client_sock)
        with self._req_lock:
            self._pending_requests = [
                (sock, h) for sock, h in self._pending_requests if sock != client_sock
            ]
        try:
            client_sock.close()
        except OSError:
            pass

    def _ticker_loop(self) -> None:
        """Periodic ticker broadcast with absolute deadline compensation."""
        next_deadline = time.monotonic()
        while self._running:
            next_deadline += self.tick_interval_s
            if self.clock.is_paused():
                # Heartbeat with unchanged simulation time so NFs know Collector is alive
                tick_msg = f"TICK {self.clock.now_ms()}\n".encode("utf-8")
            else:
                try:
                    self.clock.advance_by(10)
                except Exception:
                    logger.exception("SimClockServer ticker loop error")
                tick_msg = f"TICK {self.clock.now_ms()}\n".encode("utf-8")

            # Broadcast to all connected clients
            with self._clients_lock:
                dead = []
                for client in self._clients:
                    try:
                        client.sendall(tick_msg)
                    except (OSError, BrokenPipeError):
                        dead.append(client)
                for d in dead:
                    self._clients.remove(d)

            sleep_t = next_deadline - time.monotonic()
            if sleep_t > 0:
                time.sleep(sleep_t)
            else:
                if -sleep_t > 0.5:
                    next_deadline = time.monotonic()

    def stop(self) -> None:
        """Stop server, ticker, and close all sockets."""
        self._running = False
        if self._server_sock:
            try:
                self._server_sock.close()
            except OSError:
                pass
            self._server_sock = None

        with self._clients_lock:
            for client in self._clients:
                try:
                    client.close()
                except OSError:
                    pass
            self._clients.clear()

        if self._ticker_thread and self._ticker_thread.is_alive():
            self._ticker_thread.join(timeout=0.2)
        if self._accept_thread and self._accept_thread.is_alive():
            self._accept_thread.join(timeout=0.2)


class SimClockClient:
    """Network Function TCP Client for SimClock synchronization.

    Connects to Central Collector's SimClockServer.
    Listens for TICK broadcasts to drive LocalClock.
    Manages SEND_REQ / GRANT handshake for controlled transmission order.
    """

    def __init__(
        self,
        host: str = "127.0.0.100",
        port: int = 9999,
        local_clock: Optional[LocalClock] = None,
    ) -> None:
        self.host = host
        self.port = port
        self.local_clock = local_clock or LocalClock()

        self._sock: Optional[socket.socket] = None
        self._running = False
        self._recv_thread: Optional[threading.Thread] = None
        self._dispatch_thread: Optional[threading.Thread] = None
        self._tick_queue: queue.Queue[Optional[int]] = queue.Queue()

        self._req_counter: int = 0
        self._waiters: Dict[str, Any] = {}
        self._waiters_lock = threading.Lock()

    def _next_req_id(self, seq_hint: str) -> str:
        with self._waiters_lock:
            self._req_counter += 1
            n = self._req_counter
        prefix = seq_hint if seq_hint else "req"
        return f"{prefix}.{n}"

    def start(self, retry_limit: int = 20, retry_delay: float = 0.05) -> None:
        """Connect to SimClockServer."""
        last_err = None
        for _ in range(retry_limit):
            try:
                self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                self._sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                self._sock.connect((self.host, self.port))
                break
            except (ConnectionRefusedError, OSError) as e:
                last_err = e
                if self._sock:
                    self._sock.close()
                    self._sock = None
                time.sleep(retry_delay)
        else:
            raise ConnectionError(f"Could not connect to SimClockServer at {self.host}:{self.port}: {last_err}")

        self._running = True
        self._recv_thread = threading.Thread(
            target=self._recv_loop,
            name="SimClockClient-Recv",
            daemon=True,
        )
        self._recv_thread.start()

        self._dispatch_thread = threading.Thread(
            target=self._dispatch_loop,
            name="SimClockClient-Dispatch",
            daemon=True,
        )
        self._dispatch_thread.start()

    def _dispatch_loop(self) -> None:
        """Worker thread processing ticks and executing timer callbacks."""
        while self._running:
            try:
                t_ms = self._tick_queue.get(timeout=0.05)
            except queue.Empty:
                continue
            if t_ms is None:
                break
            try:
                self.local_clock.on_tick(t_ms)
            except Exception:
                logger.exception("Error executing on_tick in dispatch loop")

    def _recv_loop(self) -> None:
        """Receive TICK and GRANT messages from server with automatic reconnection."""
        buf = b""
        backoff = 0.1
        max_backoff = 1.0

        while self._running:
            # If socket is disconnected, try to reconnect
            while self._running and self._sock is None:
                end_time = time.monotonic() + backoff
                while self._running and time.monotonic() < end_time:
                    time.sleep(0.02)
                if not self._running:
                    break
                try:
                    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    s.settimeout(0.5)
                    s.connect((self.host, self.port))
                    s.settimeout(None)
                    self._sock = s
                    backoff = 0.1
                    buf = b""
                    logger.info("SimClockClient reconnected to server at %s:%d", self.host, self.port)
                    break
                except (OSError, ConnectionRefusedError):
                    backoff = min(backoff * 1.5, max_backoff)
                    try:
                        s.close()
                    except Exception:
                        pass

            if not self._running or self._sock is None:
                break

            try:
                data = self._sock.recv(4096)
                if not data:
                    try:
                        self._sock.close()
                    except Exception:
                        pass
                    self._sock = None
                    continue
                buf += data
                if len(buf) > 1024 and b"\n" not in buf:
                    logger.warning("SimClockClient: server sent >1024 bytes without newline; disconnecting")
                    try:
                        self._sock.close()
                    except Exception:
                        pass
                    self._sock = None
                    self._running = False
                    break
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    msg = line.decode("utf-8", errors="replace").strip()
                    if msg.startswith("TICK "):
                        parts = msg.split()
                        if len(parts) >= 2:
                            try:
                                t_ms = int(parts[1])
                                self._tick_queue.put(t_ms)
                            except (ValueError, IndexError):
                                logger.warning("SimClockClient malformed TICK: %s", msg[:80])
                    elif msg.startswith("GRANT"):
                        parts = msg.split(maxsplit=1)
                        grant_hint = parts[1] if len(parts) > 1 else ""
                        if grant_hint:
                            with self._waiters_lock:
                                waiter = self._waiters.get(grant_hint)
                            if waiter is not None:
                                if isinstance(waiter, threading.Event):
                                    waiter.set()
                                elif isinstance(waiter, tuple):
                                    w_loop, w_fut = waiter
                                    if not w_fut.done():
                                        w_loop.call_soon_threadsafe(
                                            lambda f=w_fut: f.set_result(None) if not f.done() else None
                                        )
                        else:
                            logger.warning("SimClockClient: received naked GRANT without req_id, ignoring")
            except (OSError, ConnectionResetError):
                if self._sock:
                    try:
                        self._sock.close()
                    except Exception:
                        pass
                    self._sock = None
                continue

    def gate_send_sync(self, seq_hint: str = "", timeout: Optional[float] = 10.0) -> bool:
        """Synchronously request permission to transmit and wait for GRANT."""
        if self.local_clock.is_fallback_mode() or not self._sock or not self._running:
            logger.warning("SimClockClient in fallback or disconnected; bypassing gate_send_sync (returning True)")
            return True

        if seq_hint and not re.match(r"^[A-Za-z0-9_.-]{1,64}$", seq_hint):
            raise ValueError(f"Invalid seq_hint: {seq_hint!r}. Must match ^[A-Za-z0-9_.-]{{1,64}}$")

        ev = threading.Event()
        req_id = self._next_req_id(seq_hint) if seq_hint else ""
        if not req_id:
            req_id = self._next_req_id("req")
        with self._waiters_lock:
            self._waiters[req_id] = ev

        req = f"SEND_REQ {req_id}\n".encode("utf-8")
        try:
            self._sock.sendall(req)
        except OSError:
            with self._waiters_lock:
                self._waiters.pop(req_id, None)
            return True if self.local_clock.is_fallback_mode() else False

        try:
            return ev.wait(timeout=timeout)
        finally:
            with self._waiters_lock:
                self._waiters.pop(req_id, None)

    async def gate_send(self, seq_hint: str = "", timeout: Optional[float] = 10.0) -> bool:
        """Asynchronously request permission to transmit and wait for GRANT."""
        if self.local_clock.is_fallback_mode() or not self._sock or not self._running:
            logger.warning("SimClockClient in fallback or disconnected; bypassing gate_send (returning True)")
            return True

        if seq_hint and not re.match(r"^[A-Za-z0-9_.-]{1,64}$", seq_hint):
            raise ValueError(f"Invalid seq_hint: {seq_hint!r}. Must match ^[A-Za-z0-9_.-]{{1,64}}$")

        loop = asyncio.get_running_loop()
        fut = loop.create_future()
        req_id = self._next_req_id(seq_hint) if seq_hint else self._next_req_id("req")
        with self._waiters_lock:
            self._waiters[req_id] = (loop, fut)

        req = f"SEND_REQ {req_id}\n".encode("utf-8")
        try:
            self._sock.sendall(req)
        except OSError:
            with self._waiters_lock:
                self._waiters.pop(req_id, None)
            return True if self.local_clock.is_fallback_mode() else False

        try:
            await asyncio.wait_for(fut, timeout=timeout)
            return True
        except asyncio.TimeoutError:
            return False
        finally:
            with self._waiters_lock:
                self._waiters.pop(req_id, None)

    def close(self) -> None:
        """Close connection and stop client."""
        self._running = False
        self._tick_queue.put(None)
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

        if self._recv_thread and self._recv_thread.is_alive():
            self._recv_thread.join(timeout=0.2)
        if self._dispatch_thread and self._dispatch_thread.is_alive():
            self._dispatch_thread.join(timeout=0.2)

        self.local_clock.close()
