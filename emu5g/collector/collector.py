"""Central Trace and Signaling Collector for Emu5G according to PLAN §1.1, §2.2, §5.

Listens on TCP 127.0.0.100:9999, validates TraceEvent v1 schema, assigns sequential
monotonic seq IDs, and encapsulates signaling traffic into standard Wireshark PCAPNG.
"""

import json
import logging
import os
import queue
import re
import socket
import threading
import time
from typing import Any, Dict, List, Optional, Union

from emu5g.collector.pcapng import PcapNGWriter

logger = logging.getLogger("emu5g.collector")

MAX_LINE_BYTES = 1024 * 1024         # 1 MiB per JSON line
MAX_RAW_PAYLOAD_BYTES = 64 * 1024    # 64 KiB max decoded raw_hex
MAX_CONCURRENT_CLIENTS = 64


class CollectorSecurityError(ValueError):
    """Raised when collector security constraints are violated."""
    pass


class CollectorServer:
    """Thread-safe multi-client Central Collector with PCAPNG export."""

    def __init__(
        self,
        host: str = "127.0.0.100",
        port: int = 9999,
        pcapng_path: Optional[str] = None,
        max_clients: int = MAX_CONCURRENT_CLIENTS,
    ):
        # Security: Bind address must be strictly 127.0.0.x
        if not host.startswith("127.0.0."):
            raise CollectorSecurityError(
                f"Security violation: Collector can only bind to loopback 127.0.0.x, got '{host}'"
            )

        self.host = host
        self.port = port
        self.max_clients = max_clients

        # Sanitize PCAPNG path (No directory traversal)
        if pcapng_path:
            norm = os.path.normpath(pcapng_path)
            if ".." in norm.split(os.sep):
                raise CollectorSecurityError(
                    f"Security violation: Directory traversal forbidden in pcapng_path: '{pcapng_path}'"
                )
            self.pcapng_path = os.path.abspath(norm)
        else:
            self.pcapng_path = None

        self._server_sock: Optional[socket.socket] = None
        self._running = False
        self._accept_thread: Optional[threading.Thread] = None
        self._writer_thread: Optional[threading.Thread] = None

        self._clients_lock = threading.Lock()
        self._clients: List[socket.socket] = []

        self._seq_lock = threading.Lock()
        self._next_seq = 1

        self._event_queue: queue.Queue = queue.Queue()
        self._events: List[Dict[str, Any]] = []
        self._writer: Optional[PcapNGWriter] = None

        self._listeners_lock = threading.Lock()
        self._listeners: List[Any] = []

    def start(self) -> None:
        """Start listening socket and background worker threads."""
        if self._running:
            return

        self._server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server_sock.bind((self.host, self.port))
        self._server_sock.listen(self.max_clients)

        self._running = True

        if self.pcapng_path:
            self._writer = PcapNGWriter(self.pcapng_path)

        # Dedicated PCAPNG writer thread
        self._writer_thread = threading.Thread(
            target=self._writer_loop,
            name="Collector-Writer",
            daemon=True,
        )
        self._writer_thread.start()

        # Connection accept thread
        self._accept_thread = threading.Thread(
            target=self._accept_loop,
            name="Collector-Accept",
            daemon=True,
        )
        self._accept_thread.start()
        logger.info("Collector listening on %s:%d (pcapng=%s)", self.host, self.port, self.pcapng_path)

    def _accept_loop(self) -> None:
        """Accept new NF trace client connections."""
        assert self._server_sock is not None
        while self._running:
            try:
                self._server_sock.settimeout(0.5)
                client_sock, addr = self._server_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            with self._clients_lock:
                if len(self._clients) >= self.max_clients:
                    logger.warning("Collector reached max clients (%d), rejecting %s", self.max_clients, addr)
                    try:
                        client_sock.close()
                    except Exception:
                        pass
                    continue
                self._clients.append(client_sock)

            th = threading.Thread(
                target=self._client_handler,
                args=(client_sock, addr),
                name=f"Collector-Client-{addr[1]}",
                daemon=True,
            )
            th.start()

    def _client_handler(self, sock: socket.socket, addr: Any) -> None:
        """Handle incoming streaming JSON lines from an NF connection."""
        buf = bytearray()
        discarding_oversized = False

        while self._running:
            try:
                data = sock.recv(4096)
                if not data:
                    break
            except (OSError, ConnectionResetError):
                break

            for byte in data:
                if discarding_oversized:
                    if byte == ord("\n"):
                        discarding_oversized = False
                        buf.clear()
                    continue

                if byte == ord("\n"):
                    line_bytes = bytes(buf).strip()
                    buf.clear()
                    if line_bytes:
                        self._process_line(line_bytes)
                else:
                    buf.append(byte)
                    if len(buf) > MAX_LINE_BYTES:
                        logger.warning(
                            "Oversized JSON line from %s (> %d bytes); discarding until newline",
                            addr,
                            MAX_LINE_BYTES,
                        )
                        discarding_oversized = True
                        buf.clear()

        with self._clients_lock:
            if sock in self._clients:
                self._clients.remove(sock)
        try:
            sock.close()
        except Exception:
            pass

    def _process_line(self, line_bytes: bytes) -> None:
        """Validate TraceEvent v1 schema, assign seq, and push to queue."""
        try:
            text = line_bytes.decode("utf-8")
            event = json.loads(text)
        except Exception as e:
            logger.warning("Malformed JSON rejected: %s (%s)", line_bytes[:100], e)
            return

        if not isinstance(event, dict):
            logger.warning("Rejected non-dict TraceEvent: %s", type(event))
            return

        # Schema Validation: TraceEvent v1
        required_fields = ["run_id", "ts_sim_ms", "src", "dst", "iface", "proto", "name", "raw_hex", "kind"]
        for field in required_fields:
            if field not in event:
                logger.warning("TraceEvent missing required field '%s'", field)
                return

        raw_hex = event.get("raw_hex", "")
        if not isinstance(raw_hex, str):
            logger.warning("raw_hex must be string")
            return

        # Even length hex verification
        if len(raw_hex) % 2 != 0:
            logger.warning("raw_hex has odd length (%d)", len(raw_hex))
            return

        # Max decoded payload size verification (64 KiB)
        if len(raw_hex) > (MAX_RAW_PAYLOAD_BYTES * 2):
            logger.warning("raw_hex payload exceeds 64 KiB limit (%d hex chars)", len(raw_hex))
            return

        # Validate hex characters
        if raw_hex and not re.match(r"^[0-9a-fA-F]*$", raw_hex):
            logger.warning("raw_hex contains invalid characters")
            return

        # Assign monotonic sequence number
        with self._seq_lock:
            seq = self._next_seq
            self._next_seq += 1

        event["seq"] = seq
        self._events.append(event)
        self._event_queue.put(event)

        # Notify registered listeners with event copy outside collector lock
        with self._listeners_lock:
            listeners = list(self._listeners)
        ev_copy = dict(event)
        for listener in listeners:
            try:
                listener(ev_copy)
            except Exception as e:
                logger.debug("Collector listener exception: %s", e)

    def add_listener(self, cb: Any) -> None:
        """Register a callback invoked when a new TraceEvent is processed."""
        with self._listeners_lock:
            if cb not in self._listeners:
                self._listeners.append(cb)

    def remove_listener(self, cb: Any) -> None:
        """Unregister a trace event listener callback."""
        with self._listeners_lock:
            if cb in self._listeners:
                self._listeners.remove(cb)

    def _writer_loop(self) -> None:
        """Dedicated thread consuming events and writing to PCAPNG file."""
        while self._running or not self._event_queue.empty():
            try:
                event = self._event_queue.get(timeout=0.05)
            except queue.Empty:
                continue

            if event is None:
                break

            if self._writer:
                try:
                    self._writer.write_event(event)
                except Exception:
                    logger.exception("Error writing event to PCAPNG")

    def get_events(self) -> List[Dict[str, Any]]:
        """Return list of received events ordered by seq."""
        with self._seq_lock:
            return list(self._events)

    def stop(self) -> None:
        """Stop collector and flush output files."""
        self._running = False

        if self._server_sock:
            try:
                self._server_sock.close()
            except Exception:
                pass
            self._server_sock = None

        with self._clients_lock:
            for s in self._clients:
                try:
                    s.close()
                except Exception:
                    pass
            self._clients.clear()

        # Signal writer thread to finish
        self._event_queue.put(None)
        if self._writer_thread and self._writer_thread.is_alive():
            self._writer_thread.join(timeout=1.0)

        if self._accept_thread and self._accept_thread.is_alive():
            self._accept_thread.join(timeout=0.5)

        if self._writer:
            self._writer.close()
            self._writer = None
        logger.info("Collector stopped.")


class TraceClient:
    """NF Trace client sending events to Central Collector with auto-reconnect."""

    def __init__(
        self,
        host: str = "127.0.0.100",
        port: int = 9999,
        reconnect_delay_min: float = 0.05,
        reconnect_delay_max: float = 1.0,
    ):
        self.host = host
        self.port = port
        self.delay_min = reconnect_delay_min
        self.delay_max = reconnect_delay_max

        self._sock: Optional[socket.socket] = None
        self._running = False
        self._send_queue: queue.Queue = queue.Queue(maxsize=2000)
        self._worker_thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self.dropped_queue_full_count: int = 0

    def start(self) -> None:
        """Start client and background sending worker."""
        if self._running:
            return
        self._running = True
        self._connect()
        self._worker_thread = threading.Thread(
            target=self._send_loop,
            name="TraceClient-Worker",
            daemon=True,
        )
        self._worker_thread.start()

    def _connect(self) -> bool:
        """Attempt to connect to Central Collector."""
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(0.5)
            s.connect((self.host, self.port))
            s.settimeout(None)
            self._sock = s
            return True
        except (OSError, ConnectionRefusedError):
            self._sock = None
            return False

    def emit(self, event: Dict[str, Any]) -> bool:
        """Queue event for sending."""
        if not self._running:
            return False
        try:
            self._send_queue.put_nowait(event)
            return True
        except queue.Full:
            self.dropped_queue_full_count += 1
            logger.warning("TraceClient queue full; dropping event %s", event.get("name"))
            return False

    def emit_sync(self, event: Dict[str, Any]) -> bool:
        """Send event synchronously directly over socket if connected."""
        data = (json.dumps(event) + "\n").encode("utf-8")
        with self._lock:
            if not self._sock:
                if not self._connect():
                    return False
            try:
                assert self._sock is not None
                self._sock.sendall(data)
                return True
            except OSError:
                if self._sock:
                    try:
                        self._sock.close()
                    except Exception:
                        pass
                    self._sock = None
                return False

    def _send_loop(self) -> None:
        """Background thread sending queued events with auto-reconnection.

        Note: When reconnecting after socket failure, at most 1 in-flight
        event may be duplicated.
        """
        backoff = self.delay_min
        pending_event = None

        while self._running:
            if self._sock is None:
                if not self._connect():
                    time.sleep(backoff)
                    backoff = min(backoff * 1.5, self.delay_max)
                    continue
                backoff = self.delay_min

            if pending_event is not None:
                event = pending_event
            else:
                try:
                    event = self._send_queue.get(timeout=0.05)
                except queue.Empty:
                    continue

                if event is None:
                    break

            data = (json.dumps(event) + "\n").encode("utf-8")
            with self._lock:
                if self._sock is None:
                    pending_event = event
                    if not self._running:
                        break
                    continue
                try:
                    self._sock.sendall(data)
                    pending_event = None
                except OSError:
                    pending_event = event
                    if self._sock:
                        try:
                            self._sock.close()
                        except Exception:
                            pass
                        self._sock = None

    def close(self) -> None:
        """Close connection and stop client."""
        self._running = False
        self._send_queue.put(None)
        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=2.0)
        with self._lock:
            if self._sock:
                try:
                    self._sock.close()
                except Exception:
                    pass
                self._sock = None
